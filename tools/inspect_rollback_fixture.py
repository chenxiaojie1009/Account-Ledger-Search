from pathlib import Path
import sqlite3,hashlib,json
parent=sorted(Path('release/final-pack/e2e').glob('rollback-*'),key=lambda p:p.stat().st_mtime)[-1]/'deploy'
tx=json.loads((parent/'data/updates/manual-transaction.json').read_text(encoding='utf-8'))
print({k:tx.get(k) for k in ['state','error','restoredPid','reason']})
print('root exe',hashlib.sha256((parent/'TaizhangBackend.exe').read_bytes()).hexdigest())
b=Path(tx['backup'])/'app.db';d=parent/'data/app.db'
print('sizes',b.stat().st_size,d.stat().st_size)
A=sqlite3.connect('file:'+b.as_posix()+'?mode=ro',uri=True);B=sqlite3.connect('file:'+d.as_posix()+'?mode=ro',uri=True)
tables=[r[0] for r in A.execute('select name from sqlite_master where type=? order by name',('table',))]
print('tables',tables)
for t in tables:
    q='select * from "'+t+'" order by rowid'
    print(t,'equal',list(A.execute(q))==list(B.execute(q)))
print('schema equal',A.execute('select type,name,sql from sqlite_master order by name').fetchall()==B.execute('select type,name,sql from sqlite_master order by name').fetchall())
print('audit last',B.execute('select time,action,detail from audit_logs order by id desc limit 2').fetchall())
