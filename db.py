import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from providers import PROVIDERS

DATA = Path(os.getenv("DATA_DIR", "/app/data")).resolve()
FILE = DATA / "openclaude.sqlite3"

@contextmanager
def db():
    con = sqlite3.connect(FILE, timeout=5)
    con.row_factory = sqlite3.Row
    try:
        with con:
            con.execute("PRAGMA foreign_keys=ON")
            yield con
    finally:
        con.close()

def initialize():
    os.umask(0o077)
    DATA.mkdir(parents=True, exist_ok=True)
    with db() as con:
        con.execute("PRAGMA journal_mode=WAL")
        version = con.execute("PRAGMA user_version").fetchone()[0]
        if version > 3:
            raise RuntimeError("Unsupported database schema")
        if version == 0:
            con.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE users(id INTEGER PRIMARY KEY, name TEXT, photo TEXT, created INTEGER NOT NULL,
              seen INTEGER NOT NULL, blocked INTEGER NOT NULL DEFAULT 0, daily INTEGER);
            CREATE TABLE replay(hash TEXT PRIMARY KEY, expires INTEGER NOT NULL);
            CREATE TABLE sessions(hash TEXT PRIMARY KEY, uid INTEGER REFERENCES users(id), expires INTEGER);
            CREATE TABLE tickets(hash TEXT PRIMARY KEY, uid INTEGER NOT NULL, expires INTEGER NOT NULL);
            CREATE TABLE history(uid INTEGER PRIMARY KEY REFERENCES users(id), revision INTEGER NOT NULL, data TEXT NOT NULL);
            CREATE TABLE settings(name TEXT PRIMARY KEY, value TEXT NOT NULL);
            CREATE TABLE provider(id TEXT PRIMARY KEY, name TEXT NOT NULL, base TEXT NOT NULL, adapter TEXT NOT NULL,
              list_path TEXT NOT NULL, auth TEXT NOT NULL DEFAULT 'bearer', enabled INTEGER NOT NULL DEFAULT 0,
              last_ok INTEGER, error TEXT);
            CREATE TABLE credential(id INTEGER PRIMARY KEY, provider TEXT NOT NULL REFERENCES provider(id),
              secret BLOB NOT NULL, suffix TEXT NOT NULL, state TEXT NOT NULL DEFAULT 'new',
              checked INTEGER, catalog TEXT NOT NULL DEFAULT '[]', cooldown INTEGER NOT NULL DEFAULT 0,
              UNIQUE(provider,suffix));
            CREATE TABLE model(id TEXT PRIMARY KEY, name TEXT NOT NULL, developer TEXT NOT NULL,
              description TEXT NOT NULL DEFAULT '', enabled INTEGER NOT NULL DEFAULT 1);
            CREATE TABLE route(id INTEGER PRIMARY KEY, model TEXT NOT NULL REFERENCES model(id),
              provider TEXT NOT NULL REFERENCES provider(id), api_id TEXT NOT NULL, enabled INTEGER NOT NULL DEFAULT 0,
              fallback INTEGER NOT NULL DEFAULT 0, images INTEGER NOT NULL DEFAULT 0, files INTEGER NOT NULL DEFAULT 0,
              reasoning INTEGER NOT NULL DEFAULT 0, stream INTEGER NOT NULL DEFAULT 1, context INTEGER,
              max_output INTEGER NOT NULL DEFAULT 1024, tier TEXT NOT NULL DEFAULT 'unknown', basis TEXT NOT NULL DEFAULT '',
              daily INTEGER, rpm INTEGER, tpm INTEGER, in_price INTEGER NOT NULL DEFAULT 0, out_price INTEGER NOT NULL DEFAULT 0,
              cooldown INTEGER NOT NULL DEFAULT 0, unavailable INTEGER NOT NULL DEFAULT 0, UNIQUE(provider,api_id));
            CREATE TABLE request_log(id INTEGER PRIMARY KEY, uid INTEGER NOT NULL, provider TEXT NOT NULL,
              model TEXT NOT NULL, route INTEGER NOT NULL, ts INTEGER NOT NULL, state TEXT NOT NULL,
              reserved INTEGER NOT NULL, cost INTEGER NOT NULL, input INTEGER, output INTEGER);
            CREATE INDEX request_time ON request_log(ts);
            CREATE TABLE error_log(id INTEGER PRIMARY KEY, ts INTEGER NOT NULL, provider TEXT NOT NULL, code TEXT NOT NULL);
            PRAGMA user_version=1;
            COMMIT;
            """)
        if version < 2:
            con.executescript("""
            BEGIN IMMEDIATE;
            ALTER TABLE sessions ADD COLUMN scope TEXT NOT NULL DEFAULT 'user';
            DELETE FROM sessions;
            ALTER TABLE provider ADD COLUMN verify_path TEXT NOT NULL DEFAULT '';
            ALTER TABLE route ADD COLUMN monthly INTEGER;
            ALTER TABLE users ADD COLUMN monthly INTEGER;
            CREATE INDEX requests_user_time ON request_log(uid,ts);
            CREATE INDEX requests_route_time ON request_log(route,ts);
            PRAGMA user_version=2;
            COMMIT;
            """)
        if version < 3:
            con.executescript("""
            BEGIN IMMEDIATE;
            CREATE TABLE route_access(route INTEGER REFERENCES route(id) ON DELETE CASCADE,
              credential INTEGER REFERENCES credential(id) ON DELETE CASCADE,
              PRIMARY KEY(route,credential));
            PRAGMA user_version=3;
            COMMIT;
            """)
        con.executemany("INSERT OR IGNORE INTO provider(id,name,base,adapter,list_path) VALUES(?,?,?,?,?)", PROVIDERS)

def setting(con, name, default):
    row = con.execute("SELECT value FROM settings WHERE name=?", (name,)).fetchone()
    return row[0] if row else default
