"""SQLite 写观察器：真实 INSERT/UPDATE/DELETE 的事务计数。
不按 HTTP 方法猜测写库，不复制业务记录。未知计数或写入不可读时阻止自动旧库回退。
"""
from __future__ import annotations
from pathlib import Path
import sqlite3

COUNTER = '_ledger_write_generation_'
SCHEMA = 'CREATE TABLE IF NOT EXISTS ' + COUNTER + ' (k INTEGER PRIMARY KEY, generation INTEGER)'
INITIAL = 'INSERT OR IGNORE INTO ' + COUNTER + ' (k, generation) VALUES (1, 0)'

IGNORED = {'audit_logs', 'sessions', COUNTER, 'settings', 'sqlite_sequence'}
# Audit and token table writes do not mean a business record changed, but all real catalog/files operations are measured.
# User changes count as writes as well; no blanket exclusion of that table.
SYSTEM_TABLES = {'sqlite_master', 'sqlite_sequence'}
ELIGIBLE = lambda name: name not in IGNORED and name not in SYSTEM_TABLES and not name.startswith('sqlite_')
TRIGGERS = tuple(
    'CREATE TRIGGER IF NOT EXISTS _ledger_write_' + kind + '_' + table + ' AFTER ' + kind + ' ON "' + table + '" ' +
    ('BEGIN UPDATE ' + COUNTER + ' SET generation=COALESCE(generation,0)+1 WHERE k=1; END')
    for table in ('users','cabinets','boxes','files')
    for kind in ('INSERT','UPDATE','DELETE')
)


def sql_read(path: Path):
    if not path.is_file():
        return None
    try:
        with sqlite3.connect(f'file:{path.as_posix()}?mode=ro', uri=True, timeout=5) as conn:
            row = conn.execute('SELECT generation FROM ' + COUNTER + ' WHERE k=1').fetchone()
            return int(row[0]) if row and row[0] is not None else None
    except (sqlite3.Error, OSError):
        return None


def bootstrap(dbapi_connection):
    from sqlalchemy import inspect
    cur = dbapi_connection.cursor()
    try:
        names = {row[0] for row in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()}
        cur.execute(SCHEMA)
        cur.execute(INITIAL)
        for stmt in TRIGGERS:
            table = stmt.split(' ON "', 1)[1].split('"', 1)[0]
            if table in names:
                try:
                    cur.execute(stmt)
                except sqlite3.OperationalError as exc:
                    if 'no such table' not in str(exc):
                        raise
        if getattr(dbapi_connection, 'in_transaction', True):
            dbapi_connection.commit()
    finally:
        cur.close()


def install(engine):
    from sqlalchemy import event
    event.listen(engine, 'connect', lambda conn, _: bootstrap(conn))
    # Existing pooled connections were opened before the observer; call installation before first API request.
    with engine.begin() as conn:
        bootstrap(conn.connection.dbapi_connection)
