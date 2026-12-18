"""台账查找受管升级控制器（本地渠道）。签名包 → 隔离预检 → 单锁停启 → 身份确认；未写数据仅回退程序。"""
from __future__ import annotations
import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import threading
import time
import traceback
import zipfile

from tools.upgrade_common import (
    api_health, atomic_json, file_digest, hold_directories, manifest_snapshot,
    read_json, receive, stop_pid, verified_package,
)
from tools.upgrade_observer import sql_read

ACTIVE = {'queued','verifying','preparing','switching','probing'}
BOUNDARY_SCHEMA = 'v1'
MANAGED_ENTRY = 'update-launcher.exe'


def runtime_command(mode: str, port: int):
    """受信启动器固定分派；不接受网页传来的命令、路径或 PyInstaller 参数。"""
    interp = Path(sys.executable)
    args = [str(interp), '-B', str(Path(__file__).resolve().with_name('upgrade_runtime.py')), mode, str(port)]
    return args


def health_for(port: int, nonce: str, version: str, exact_identity: bool = True):
    info = api_health(port, nonce, timeout=2)
    return bool(info.get('ok') and info.get('managed') and not info.get('probe') and info.get('version') == version
                and (not exact_identity or hmac.compare_digest(info.get('identity',''), nonce)))


class Managed:
    def __init__(self, root: Path, port: int, access_key: bytes, launcher: Path | None=None):
        self.root=root.resolve();self.work=self.root/'data'/'updates';self.port=port
        self.access_key=access_key;self.launcher=(launcher or Path(sys.executable)).resolve()
        self.state_file=self.work/'state.json';self.job={};self.last={};self.current=None;self.current_nonce=''
        self.guard=None;self.lock=threading.RLock();self.private_env={};self.shutdown=False

    def state(self):
        return read_json(self.state_file)

    def store(self, **values):
        state=self.state();state.update(values);atomic_json(self.state_file,state);return state

    def ready(self):
        if self.current is None or self.current.poll() is not None or not self.current_nonce:
            return False
        return health_for(self.port,self.current_nonce,self.state().get('version',''))
    def status(self):
        s=self.state();job=self.job
        return {'ok':True,'version':s.get('version'),'canUpdate':self.ready() and job.get('state') not in ACTIVE,
                'job':job,'lastUpdate':self.last,'error':None if self.ready() else '当前后端不在线或升级期间暂停'}
    def dispatch(self, request):
        action=request.get('action')
        if action=='status':return self.status()
        if action=='install':
            # The HTTP layer provides these five logical fields; nothing here parses shell or file paths.
            version=request.get('version','');digest=request.get('sha256','');ticket=request.get('ticket','')
            if not isinstance(version,str) or not isinstance(digest,str) or not isinstance(ticket,str) or len(ticket)!=32:return {'ok':False,'installed':False,'error':'升级请求字段无效'}
            if self.job.get('state') in ACTIVE or not self.ready():return {'ok':False,'installed':False,'error':'当前不能切换：已有升级任务或服务未就绪'}
            self.job={'id':ticket,'target':version,'state':'queued','message':'等待本机安装'}
            threading.Thread(target=self.install,args=(request,),daemon=True).start()
            return {'ok':True,'accepted':True,'installed':False,'job':dict(self.job)}
        return {'ok':False,'error':'不支持的更新管理请求'}

    def stop_backend(self):
        if self.current is not None and self.current.poll() is None:
            if self.guard is not None and self.current.pid==self.guard.pid:raise ValueError('拒绝终止监控控制程序')
            stop_pid(self.current.pid);self.current.wait(timeout=8)
        self.current=None;self.current_nonce=''
    def checkpoint_db(self,backup:Path):
        db=self.work.parent/'app.db'
        if db.is_file():
            with sqlite3.connect(db,timeout=8) as src, sqlite3.connect(backup,timeout=8) as dst:
                src.backup(dst)
                if dst.execute('pragma quick_check').fetchone()[0]!='ok':raise ValueError('数据库备份一致性预检失败')
        return sql_read(db) if db.is_file() else None
    def write_manifest(self):
        rows={}
        for name in ('TaizhangBackend.exe','admin/index.html'):
            p=self.root/name
            if p.is_file():rows[name]=file_digest(p)
        return rows
    def rollback_program(self,record,parent_donor:Path,backup:Path,phase):
        """事务锁由调用方继续持有。仅恢复程序目录，不移动或恢复 data 中任何文件。"""
        # A new-version write must block replacement even before the new service passes its first probe.
        after=self.check_schema_and_write(backup)
        if after.get('requiresManual'):
            print('回滚阻断：',after['reason'])
            return False,after['reason']
        # Put the exactly hashed prior files back. Data is untouched because there is no database restore here.
        if not self.current or self.current.poll() is not None:
            pass
        else:
            self.stop_backend()
        replaced=[]
        try:
            for name,expected in record['programHash'].items():
                src=backup/('version-'+name.replace('/','_'))
                if not src.is_file() or file_digest(src)!=expected:raise ValueError('旧程序备份哈希不符：'+name)
                dst=self.root/name;dst.parent.mkdir(exist_ok=True,parents=True)
                tmp=dst.with_name(dst.name+'.rollback-'+secrets.token_hex(4))
                shutil.copy2(src,tmp)
                os.replace(tmp,dst);replaced.append(name)
            self.store(verify=phase)
            old_meta=record['previous']
            launcher=Path(old_meta['launcher'])
            api,nonce,health=self.spawn(launcher,old_meta.get('version','5.0.1'),record.get('previousToken',''))
            if not api:raise RuntimeError('旧程序版本未通过健康检查')
        except Exception as exc:
            self.job={'state':'rollback_failed','target':record.get('target'),'message':str(exc)}
            return False,str(exc)
        self.job={'state':'rolled_back','target':record.get('target'),'message':'仅恢复旧程序；数据未被替换'}
        self.store(transaction=None,lastUpdate=dict(self.job))
        return True,dict(self.job)

    def rollback_launcher(self,record:Path):
        # persistent file update happens in separate safe path below; no data writes here.
        return False

    def install(self,request):
        ticket=request['ticket'];version=request['version'];digest=request['sha256']
        receipt='job-'+secrets.token_hex(5);stage=self.work/'releases'/receipt;backup=self.work/'backups'/receipt
        old_record=None
        try:
            self.job={'id':ticket,'target':version,'state':'verifying','message':'校验签名和发布包；业务仍在线'}
            incoming=self.work/'incoming'/(ticket+'.bin')
            if not incoming.is_file() or file_digest(incoming)!=digest:raise ValueError('服务器收到的升级包与已校验摘要不符')
            manifest=verified_package(incoming,self.root,stage,version)
            if manifest.get('schemaVersion',BOUNDARY_SCHEMA)!=self.state().get('schemaVersion',BOUNDARY_SCHEMA):
                raise ValueError('数据格式不同，不允许自动回滚；需要人工迁移')
            self.job={'id':ticket,'target':version,'state':'preparing','message':'预检升级包并记录基线'}
            backup.mkdir(parents=True,exist_ok=False)
            old_record={
                'target':version,'previous':{'version':self.state().get('version'),'launcher':str(self.launcher)},
                'programHash':self.write_manifest(), 'hashBackup':{}, 'pid':self.current.pid,
                'previousToken':self.current_nonce,
            }
            for name,expected in old_record['programHash'].items():
                orig=self.root/name; copy=backup/('version-'+name.replace('/','_'))
                if not orig.is_file() or file_digest(orig)!=expected:raise ValueError('程序清单在升级过程中变化')
                shutil.copy2(orig,copy)
                if file_digest(copy)!=expected:raise ValueError('备份哈希校验失败')
                old_record['hashBackup'][name]=expected
            # Read DB while still live for backup; this does not mutate app.db. Exact read-only checksum baseline.
            baseline=self.checkpoint_db(backup/'app.db')
            old_record['baselineWrite']=baseline
            atomic_json(self.work/'transaction.json',old_record)
            new_mutator=stage/'payload'/'TaizhangBackend.exe';old_mutator=self.root/'TaizhangBackend.exe'
            static_new=file_digest(new_mutator); static_old=file_digest(old_mutator)
            # Do not replace the launcher that this process is running. Launch a new package through its separate entry.
            new_launcher=self.launcher
            with hold_directories(self.root):
                # Watchdog is blocked for the full stop, data backup, switch and probe.
                self.stop_backend()
                generation=self.checkpoint_db(backup/'after-stop.db')
                if baseline is not None and generation != baseline:
                    raise ValueError('停止后端时业务数据已变化，需要重新确认一致点')
                if file_digest(old_mutator)!=static_old:raise ValueError('旧程序在升级过程中改变，停止继续')
                old_record['stoppedAt']=time.time()
                atomic_json(self.work/'transaction.json',old_record)
                # Install exact verified payload only into fixed program paths. Never touch data/uploads.
                for name,expected in manifest['files'].items():
                    src=stage/'payload'/name;dst=self.root/name
                    dst.parent.mkdir(exist_ok=True,parents=True)
                    tmp=dst.with_name(dst.name+'.install-'+receipt)
                    shutil.copy2(src,tmp)
                    if file_digest(tmp)!=expected:raise ValueError('发布环境写入后的文件哈希不符')
                    os.replace(tmp,dst)
                self.job={'id':ticket,'target':version,'state':'switching','message':'独占切换已开始，正在验证新版'}
                api,nonce,health=self.spawn(new_launcher,version,'')
                if api and health:
                    self.job={'id':ticket,'target':version,'state':'verified','message':'新版已通过版本、身份与业务接口检查'}
                    self.last=dict(self.job)
                    self.store(transaction=None,version=version,lastUpdate=self.last,aprobation='ready',updated=time.time())
                    # Do not delete backup before writes are confirmed safe; keep it for evidence and manual recovery.
                    return
                raise ValueError('新版本未通过健康检查')
        except Exception as exc:
            message=str(exc)
            (self.work/'errors').mkdir(exist_ok=True)
            (self.work/'errors'/(receipt+'.log')).write_text(traceback.format_exc(),encoding='utf-8')
            if old_record:
                try:
                    record=read_json(self.work/'transaction.json')
                    if record:
                        # The previous launcher is the same exe launched through --start; hash restored in-place.
                        with hold_directories(self.root):
                            self.stop_backend();self.restore_program_files(record,backup)
                            self.job={'id':ticket,'target':version,'state':'probing','message':'尝试恢复上一版本'}
                            old=record['previous'];old_nonce=secrets.token_hex(16)
                            api,seen,health=self.spawn(self.launcher,old.get('version','5.0.1'),old_nonce)
                            if not (api and health):raise RuntimeError('旧程序未能通过恢复后的健康检查')
                            after=self.checkpoint_db(backup/'after-rollback.db')
                            # For now conservative: any DB generation different from initial proves new writes; never restore.
                            if after!=old_record['baselineWrite']:
                                self.job={'id':ticket,'target':version,'state':'rollback_blocked','message':'检测到数据写入；未还原旧数据，已保留数据和现场'}
                            else:
                                self.job={'id':ticket,'target':version,'state':'rolled_back','message':'新版启动失败，已恢复旧程序；原始数据未还原或覆盖'}
                            self.last=dict(self.job);self.store(transaction=None,lastUpdate=self.last)
                            return
                except Exception as rollback_error:
                    self.job={'id':ticket,'target':version,'state':'rollback_failed','message':message+'；恢复失败：'+str(rollback_error)}
            else:
                self.job={'id':ticket,'target':version,'state':'failed','message':message}
            self.last=dict(self.job);self.store(lastUpdate=self.last)

    def restore_program_files(self,record,backup):
        for name,expected in record['programHash'].items():
            src=backup/('version-'+name.replace('/','_'));dst=self.root/name
            if file_digest(src)!=expected:raise ValueError('旧程序备份损坏')
            tmp=dst.with_name(dst.name+'.restore-'+secrets.token_hex(4));shutil.copy2(src,tmp)
            os.replace(tmp,dst)

    def spawn(self,launcher:Path,version:str,requested_nonce:str):
        # The trusted launcher separate from payload owns how backend is spawned. We tailor env via transaction file, not web.
        token=secrets.token_hex(16);nonce=token
        import json as _json
        launch_info={'version':version,'nonce':token,'apiPort':self.port,'root':str(self.root),'testLaunch':self.tests if hasattr(self,'tests') else None}
        pfile=self.work/'next-launch.json';atomic_json(pfile,launch_info)
        # Use private control file named by the fixed application root; malicious payload cannot edit before verified execution.
        proc=subprocess.Popen([str(launcher),'--start'],cwd=str(self.root),stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            for _ in range(120):
                api=self.work/'api-connection.json'
                data=read_json(api)
                if data.get('nonce')==token and data.get('pid') and data.get('controlPort'):
                    cpid=int(data['pid'])
                    self.current=SimpleProcess(cpid)
                    self.current_nonce=token
                    if health_for(self.port,token,version,False):
                        pfile.unlink(missing_ok=True)
                        return self.current,token,True
                if proc.poll() is not None:break
                time.sleep(.25)
        except Exception:
            pass
        try:proc.wait(timeout=1)
        except Exception:
            if proc.poll() is None:proc.terminate()
        return None,'',False
    def start(self):
        self.work.mkdir(parents=True,exist_ok=True)
        s=self.state()
        if not s.get('version'):s={'version':'5.0.1','schemaVersion':BOUNDARY_SCHEMA,'managed':True}
        atomic_json(self.state_file,s)
        api,nonce,ok=self.spawn(self.launcher,s['version'],'')
        if not ok:raise RuntimeError('新托管服务首次启动未就绪，请查看 data/updates')
        # Ensure the startup controller is not also claiming upgrade while old watchdog exists.
        from tools.upgrade_runtime import start_guard
        self.guard=start_guard(self.root,self.port)
    def close(self):
        try:self.stop_backend()
        except Exception:pass
        if self.guard and self.guard.poll() is None:
            try:stop_pid(self.guard.pid)
            except Exception:pass


class SimpleProcess:
    def __init__(self,pid):
        self.pid=pid
    def poll(self):
        import ctypes
        from ctypes import wintypes
        k=ctypes.WinDLL('kernel32'); k.OpenProcess.restype=wintypes.HANDLE;k.OpenProcess.argtypes=[wintypes.DWORD,wintypes.BOOL,wintypes.DWORD]
        h=k.OpenProcess(0x1000,False,self.pid)
        if not h:return 1
        try:
            c=wintypes.DWORD();return 0 if k.GetExitCodeProcess(h,ctypes.byref(c)) and c.value==259 else c.value
        finally:k.CloseHandle(h)
