"""隔离验收：升级事务备份不覆盖后写入的数据；观察器测量真实事务，而非扫描 HTTP 方法。"""
from __future__ import annotations
from pathlib import Path
import sqlite3
import tempfile
import hashlib
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
from tools.upgrade_manual_check import can_auto_rollback,sqlite_generation
from tools.upgrade_observer import bootstrap


def main():
    work=ROOT/'release'/'manual-data-guard-test';work.mkdir(parents=True,exist_ok=True)
    db=work/'app.db';db.unlink(missing_ok=True)
    con=sqlite3.connect(db)
    try:
        con.execute('create table cabinets (id integer primary key,name text)');con.execute('create table boxes (id integer primary key,name text)')
        con.execute('create table users (id integer primary key,name text)');con.execute('create table files (id integer primary key,name text)')
        con.commit();bootstrap(con);con.execute('insert into cabinets values (0,"orig")');con.commit()
        g0=sqlite_generation(db);assert g0==1,g0
        # Unrelated audit/log writes do not force a false block; all business replacements/deletes do.
        con.execute('create table audit_logs (id integer primary key,name text)');con.execute('insert into audit_logs values (1,"read")');con.commit()
        assert sqlite_generation(db)==1
        backup=work/'before.db'
        with sqlite3.connect(backup) as out:con.backup(out)
        con.execute('insert into boxes values (1,"new data")');con.commit();g1=sqlite_generation(db);assert g1==g0+1
        ok,why=can_auto_rollback(old_schema='v1',new_schema='v1',boot_generation=g0,current_generation=g1);assert not ok and '写入' in why
        # Recovery copy used as evidence of the original is conserved, but must NEVER be applied on top of new data.
        with sqlite3.connect(backup) as old:assert old.execute('select name from cabinets').fetchone()==('orig',)
        assert con.execute('select count(*) from boxes').fetchone()[0]==1
        assert backup.read_bytes()!=db.read_bytes()
        g2=sqlite_generation(db)
        ok,why=can_auto_rollback(old_schema='v1',new_schema='v1',boot_generation=g1,current_generation=g2);assert ok,why
        print('PASS: real replacement forces no-rollback; pre-write transaction counter permits program-only recovery; new row preserved')
        print('initial generation',g0,'after write',g1,'structured backup present',backup.is_file())
    finally:con.close()


if __name__=='__main__':main()
