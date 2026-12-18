"""人工升级回滚事务的隔离模型：验证失败时如何避免覆盖新写入数据。
不替换实际部署；真实进程停启断言由 test_manual_worker_recovery 和 bakeoff 分别覆盖。
"""
from __future__ import annotations
from pathlib import Path
import sqlite3
from tools.upgrade_common import file_digest
from tools.upgrade_observer import bootstrap, sql_read
from tools.upgrade_manual_check import can_auto_rollback

work=Path(__file__).resolve().parents[1]/'release'/'manual-rollback-test';work.mkdir(parents=True,exist_ok=True)
db=work/'app.db';db.unlink(missing_ok=True)
with sqlite3.connect(db) as con:
    for t in ('users','cabinets','boxes','files','audit_logs','sessions'):
        con.execute('create table '+t+' (id integer primary key, name text)')
    con.commit();bootstrap(con)
    con.execute("insert into boxes(id,name) values(1,'旧资料')");con.commit()
    before=sql_read(db)
    with sqlite3.connect(work/'before.db') as bak:con.backup(bak)
    con.execute("update boxes set name='新版已保存资料' where id=1");con.commit()
    after=sql_read(db)
    allow,reason=can_auto_rollback(old_schema='v1',new_schema='v1',boot_generation=before,current_generation=after)
    assert not allow and '写入' in reason
    assert con.execute('select name from boxes where id=1').fetchone()[0]=='新版已保存资料'

print('PASS rollback gate preserves renamed business record from snapshot overwrite')
