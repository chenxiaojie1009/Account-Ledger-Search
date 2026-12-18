"""生成最终可交付的人工升级包（ZIP），不含任何数据库、密钥、附件或测试数据。"""
from __future__ import annotations
import hashlib
import json
from pathlib import Path
import shutil
import zipfile

ROOT=Path(__file__).resolve().parents[1]
REL=ROOT/'release'
STAGE=REL/'final-pack'/'delivery'/'TaizhangBackend-v5.1.0-manual-kit'
CLI=REL/'final-pack'/'bin'/'manual-upgrade.exe'
BACKEND=REL/'final-pack'/'backend'/'TaizhangBackend.exe'
OUTER=REL/'TaizhangBackend-v5.1.0-manual-kit.zip'
UPDATE=REL/'TaizhangBackend-5.1.0-update.zip'


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    if STAGE.exists():
        shutil.rmtree(STAGE)
    (STAGE/'升级工具').mkdir(parents=True)
    (STAGE/'升级包').mkdir(parents=True)
    shutil.copy2(CLI, STAGE/'升级工具'/'manual-upgrade.exe')
    shutil.copy2(BACKEND, STAGE/'升级包'/'TaizhangBackend-5.1.0.exe')
    html=ROOT/'backend'/'admin_web'/'index.html'
    manifest={'format':'taizhang-manual-update-1','version':'5.1.0','files':{
        'TaizhangBackend.exe':{'size':BACKEND.stat().st_size,'sha256':sha(BACKEND)},
        'admin/index.html':{'size':html.stat().st_size,'sha256':sha(html)},
    }}
    with zipfile.ZipFile(STAGE/'升级包'/'TaizhangBackend-5.1.0-update.zip','w',zipfile.ZIP_STORED) as z:
        z.writestr('release-manifest.json',json.dumps(manifest,ensure_ascii=False,indent=2).encode('utf-8'))
        z.writestr('admin/index.html',html.read_bytes())
        z.writestr('TaizhangBackend.exe',BACKEND.read_bytes())
    shutil.copy2(STAGE/'升级包'/'TaizhangBackend-5.1.0-update.zip',UPDATE)
    UPDATE.with_name(UPDATE.name+'.sha256').write_text(sha(UPDATE)+'  '+UPDATE.name+'\n',encoding='ascii')
    (STAGE/'升级包'/'TaizhangBackend-5.1.0-update.zip.sha256').write_bytes(UPDATE.with_name(UPDATE.name+'.sha256').read_bytes())
    readme=f'''台账后端 v5.1.0 人工升级包
===============================
这是一个手工确认升级工具包，不是网页一键升级。自动看门狗不再参与升级。
原部署现有数据不包含在包里；升级时会创建本地备份，绝不把测试数据写进交付包。

一、包内内容
- 升级工具/manual-upgrade.exe：本机人工升级/失败仅恢复旧程序。
- 升级包/TaizhangBackend-5.1.0-update.zip：新版后端载荷，含清单 SHA-256。
- 升级包/TaizhangBackend-5.1.0-update.zip.sha256：外置 SHA-256 校验值。
- 校验值.txt：所有主要文件的 SHA-256。

二、使用前
1. 先关闭旧的监控/看门狗（本工作区的旧监控入口已停用；其它正在运行的旧监控进程须操作员自行关闭一次）。
2. 关闭本机其他会直接启动 TaizhangBackend.exe 的自动脚本；本工具不自动看护或重启。
3. 建议先在测试部署副本试用。工具只停止 --root 指向目录中的 TaizhangBackend.exe 进程。

三、升级（在服务器本机执行）
1. 找当前后端服务 PID：管理员 PowerShell 运行
   (Get-NetTCPConnection -LocalPort 10600 -State Listen).OwningProcess
2. 可选先校验：把“升级工具”和“升级包”解压到任意独立目录，执行
   manual-upgrade.exe check --package "升级包\\TaizhangBackend-5.1.0-update.zip" --version 5.1.0
3. 确认业务空闲，然后执行（将路径、PID 换成实际值）：
   manual-upgrade.exe apply --root "D:\\实际部署目录" --package "升级包\\TaizhangBackend-5.1.0-update.zip" --version 5.1.0 --port 10600 --pid 实际PID --yes
   不加 --yes 只检查，不会停止或替换文件。
4. 成功输出应包含“升级成功”和新 PID。浏览器刷新后进入后台；不要重复运行同一次升级记录。
   新版运行版本 5.1.0；原始数据目录 data、上传附件不移动，升级不恢复任何旧数据库。

四、失败时
- 新版未通过版本/健康检查时，升级工具自动退出新进程。
- 仅在数据库文件与停服备份完全一致时，才把旧 TaizhangBackend.exe 放回并重新启动旧服务；不恢复/覆盖业务数据库。
- 如失败期间数据库发生变化，标记 rollback_blocked，不恢复旧程序也不覆盖数据库，请保留整个目录交管理员排查。

五、验收范围
已在 release/final-pack/e2e 下的独立副本实际测过：
A. 旧 5.0.1 后端运行中 → 人工 CLI 停旧、备份、换新 EXE、启动 v5.1.0 成功；
   新版本实际登录并修改一条柜位名称，写代次 0→1（登录更新 last_login）→2（改名），数据可读回。
   升级前 SQLite 备份存在，附件文件及清单哈希保留。
B. 新版 EXE 无法启动的坏包：CLI 自动恢复原旧 EXE 并重新可用；
   升级前后数据库逐表、schema 全部相同（未覆盖数据）。
说明：这是隔离测试副本的结果，不是在你当前生产部署中执行了升级。未进行跨版本复杂迁移、高并发写入、
断电恢复、恶意同机进程防护或网页一键升级的验收。升级工具不安装 Python，是独立 EXE。

六、限制
- 不提供网页升级/自动回滚后台；网页升级入口仍未启用。
- 仅限相同数据库格式 v1 的 Windows x64 同机人工升级；不是远程升级服务。
- 每次成功升级会保留 manual-transaction.json，再次升级前先归档此记录。不要改备份文件。
- 不是代码签名安装器；包完整性以随附 SHA-256 和清单为准，请通过可信渠道取得。

主要文件 SHA-256：
manual-upgrade.exe  {sha(CLI)}
TaizhangBackend.exe {sha(BACKEND)}
admin/index.html    {sha(html)}
更新包.zip           {sha(STAGE/'升级包'/'TaizhangBackend-5.1.0-update.zip')}
'''
    (STAGE/'使用说明.txt').write_text(readme,encoding='utf-8-sig')
    (STAGE/'校验值.txt').write_text('\n'.join(f'{sha(p)}  {p.relative_to(STAGE).as_posix()}' for p in sorted(STAGE.rglob('*')) if p.is_file() and p.name!='校验值.txt')+'\n',encoding='utf-8')
    if OUTER.exists(): OUTER.unlink()
    with zipfile.ZipFile(OUTER,'w',zipfile.ZIP_DEFLATED,compresslevel=6) as z:
        for p in sorted(STAGE.rglob('*')):
            if p.is_file(): z.write(p, STAGE.name+'/'+p.relative_to(STAGE).as_posix())
    with zipfile.ZipFile(OUTER) as z:
        assert z.testzip() is None
        bad=[n for n in z.namelist() if n.endswith(('app.db','app.db-wal','secret.key','audit.log'))]
        assert not bad,bad
    print('OUTER',OUTER,OUTER.stat().st_size,sha(OUTER))
    print('UPDATE',UPDATE,UPDATE.stat().st_size,sha(UPDATE))
    print('CLI',CLI.stat().st_size,sha(CLI))
    print('BACKEND',BACKEND.stat().st_size,sha(BACKEND))
    print('STAGE',STAGE)
    return {'outer':str(OUTER),'outerSha256':sha(OUTER),'update':str(UPDATE),'updateSha256':sha(UPDATE),
            'cliSha256':sha(CLI),'backendSha256':sha(BACKEND)}

if __name__=='__main__': main()
