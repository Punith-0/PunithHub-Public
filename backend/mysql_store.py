"""Bounded MySQL connections and an explicit adapter for the hub's SQL subset.

SQLite remains supported for local previews. Production schema is explicit in
sql/hub_mysql.sql; unrecognised schema mutations fail rather than silently drift.
"""
from contextlib import contextmanager
import json
from pathlib import Path
import queue
import re
import sqlite3
import ssl
import threading
import time

import pymysql
from security import Store

ROOT = Path(__file__).resolve().parent
COLUMNS = json.loads((ROOT/'sql/hub_columns.json').read_text())
TABLES = set(COLUMNS) | {'rate_buckets', 'meta'}
TOKEN = re.compile(r"'(?:''|[^'])*'|`[^`]*`|\b[A-Za-z_][A-Za-z_0-9]*\b|\?|.", re.S)


class StorageBusy(RuntimeError):
    pass


class Pool:
    def __init__(self, connect, size=8, timeout=3):
        if not isinstance(size,int) or not 1<=size<=64 or timeout<=0:
            raise ValueError('Use 1 to 64 pooled connections and a positive timeout')
        self.connect, self.size, self.timeout = connect, size, timeout
        self.slots = queue.LifoQueue(size)
        for _ in range(size): self.slots.put(None)

    @contextmanager
    def connection(self):
        try: slot = self.slots.get(timeout=self.timeout)
        except queue.Empty: raise StorageBusy('Database is busy. Please retry shortly.') from None
        db = None
        try:
            if slot is not None:
                db, checked = slot
                if time.monotonic()-checked > 60:
                    try: db.ping(reconnect=False)
                    except pymysql.Error: db.close(); db=None
            if db is None:
                db = self.connect()
                with db.cursor() as c:
                    c.execute('SET SESSION TRANSACTION ISOLATION LEVEL READ COMMITTED')
                    c.execute('SET SESSION innodb_lock_wait_timeout=5')
            yield db
        except (pymysql.OperationalError,pymysql.InterfaceError):
            if db is not None: db.close(); db=None
            raise
        finally:
            if db is not None:
                try: db.rollback()
                except pymysql.Error: db.close(); db=None
            self.slots.put((db,time.monotonic()) if db is not None else None)

    def close(self):
        for _ in range(self.size):
            slot=self.slots.get(timeout=self.timeout)
            if slot:slot[0].close()
        for _ in range(self.size):self.slots.put(None)


def pool_from_config(config, size=8):
    ca=config.get('MYSQL_SSL_CA')
    context=ssl.create_default_context(cadata=ca.replace('\\n','\n')) if ca else None
    def connect():
        return pymysql.connect(host=config['MYSQL_HOST'],port=int(config['MYSQL_PORT']),
            user=config['MYSQL_USER'],password=config['MYSQL_PASSWORD'],database=config['MYSQL_DATABASE'],
            ssl=context,autocommit=False,charset='utf8mb4',connect_timeout=5,read_timeout=15,write_timeout=15)
    return Pool(connect,size)


class Row(dict):
    def __getitem__(self,key):
        return tuple(self.values())[key] if isinstance(key,int) else super().__getitem__(key)


class Result:
    def __init__(self, rows=(), lastrowid=None, rowcount=0):
        self.rows=list(rows); self.pos=0; self.lastrowid=lastrowid; self.rowcount=rowcount
    def fetchone(self):
        if self.pos==len(self.rows):return None
        row=self.rows[self.pos];self.pos+=1;return row
    def fetchall(self):
        rows=self.rows[self.pos:];self.pos=len(self.rows);return rows
    def __iter__(self):return iter(self.fetchall())


class Connection:
    def __init__(self, db, prefix, immediate=False):
        self.db,self.prefix,self.immediate=db,prefix,immediate

    def translate(self,sql):
        sql=sql.strip().rstrip(';')
        # Existing inserts without a column list retain their exact schema order.
        for table,columns in COLUMNS.items():
            sql=re.sub(r'(INSERT(?: OR IGNORE| OR REPLACE)? INTO '+table+r')\s+VALUES',
                lambda m:m[1]+' ('+','.join(columns)+') VALUES',sql,flags=re.I)
        ignore=bool(re.match(r'INSERT OR IGNORE',sql,re.I))
        sql=re.sub(r'^INSERT OR IGNORE', 'INSERT',sql,flags=re.I)
        sql=re.sub(r'^INSERT OR REPLACE', 'REPLACE',sql,flags=re.I)
        sql=re.sub(r'ON CONFLICT\([^)]*\) DO UPDATE SET', 'ON DUPLICATE KEY UPDATE',sql,flags=re.I)
        sql=re.sub(r'excluded\.([a-z_]+)',r'VALUES(\1)',sql,flags=re.I)
        if ignore:
            table=re.match(r'INSERT INTO (\w+)',sql,re.I)[1]
            key=COLUMNS[table][0]
            sql+=' ON DUPLICATE KEY UPDATE '+key+'='+key
        def token(match):
            t=match[0]
            if t.startswith("'"):return t.replace('%','%%')
            if t=='?':return '%s'
            if t.lower() in TABLES:return '`'+self.prefix+t.lower()+'`'
            if t in ('key','value','rowid'):return '`'+('_rowid' if t=='rowid' else t)+'`'
            return t
        sql=TOKEN.sub(token,sql)
        if self.immediate and sql.upper().startswith('SELECT ') and 'FOR UPDATE' not in sql.upper():
            sql+=' FOR UPDATE'
        return sql

    def execute(self,sql,args=()):
        if sql.strip().upper().startswith('PRAGMA TABLE_INFO('):
            table=re.search(r'\((\w+)\)',sql)[1]
            return Result([Row(cid=i,name=c) for i,c in enumerate(COLUMNS[table])])
        if re.match(r'\s*PRAGMA (journal_mode|foreign_keys)',sql,re.I):return Result()
        if re.match(r'\s*CREATE (TABLE|INDEX)',sql,re.I):
            # DDL has already been provisioned from the reviewed versioned schema.
            if not re.search(r'\b(?:'+ '|'.join(COLUMNS)+r')\b',sql):
                raise RuntimeError('Unknown hub schema declaration')
            return Result()
        query=self.translate(sql)
        try:
            with self.db.cursor() as c:
                c.execute(query,args)
                rows=[]
                if c.description:
                    names=[col[0] for col in c.description]
                    rows=[Row(zip(names,row)) for row in c.fetchall()]
                return Result(rows,c.lastrowid,c.rowcount)
        except pymysql.IntegrityError as e:
            raise sqlite3.IntegrityError('Database constraint rejected the change') from e

    def executemany(self,sql,rows):
        for args in rows:self.execute(sql,args)
    def executescript(self,script):
        for sql in script.split(';'):
            if sql.strip():self.execute(sql)


class MySQLStore(Store):
    retryable_errors=(StorageBusy,pymysql.OperationalError,pymysql.InterfaceError)
    def __init__(self,path,pool,prefix='ph_',initialize=False):
        if not re.fullmatch(r'[a-z][a-z0-9_]{1,28}_',prefix):raise ValueError('Invalid database namespace')
        self.pool,self.prefix=pool,prefix
        self.local=threading.local()
        if initialize:self.provision(pool,prefix,ready=True)
        with pool.connection() as db,db.cursor() as c:
            c.execute('SELECT value FROM `'+prefix+'meta` WHERE name=%s',('ready',))
            if not c.fetchone():raise RuntimeError('Hub relational migration must finish before enabling MySQL')
        super().__init__(path)

    @staticmethod
    def provision(pool,prefix,ready=False):
        if not re.fullmatch(r'[a-z][a-z0-9_]{1,28}_',prefix):raise ValueError('Invalid database namespace')
        with pool.connection() as db,db.cursor() as c:
            for sql in (ROOT/'sql/hub_mysql.sql').read_text().replace('__PREFIX__',prefix).split(';'):
                if sql.strip():c.execute(sql)
            if ready:c.execute('INSERT INTO `'+prefix+'meta` VALUES(%s,%s) ON DUPLICATE KEY UPDATE value=value',('ready','1'))
            db.commit()

    @contextmanager
    def db(self,immediate=False):
        # Helpers called inside another store transaction must share its lease.
        # Taking a second lease deadlocks when every worker holds one already.
        current=getattr(self.local,'connection',None)
        if current is not None:
            self.local.sequence+=1
            savepoint='hub_nested_'+str(self.local.sequence)
            with current.cursor() as c:c.execute('SAVEPOINT '+savepoint)
            try:
                yield Connection(current,self.prefix,immediate)
            except BaseException:
                with current.cursor() as c:c.execute('ROLLBACK TO SAVEPOINT '+savepoint)
                raise
            finally:
                with current.cursor() as c:c.execute('RELEASE SAVEPOINT '+savepoint)
            return
        with self.pool.connection() as db:
            self.local.connection=db
            self.local.sequence=0
            try:
                yield Connection(db,self.prefix,immediate)
                db.commit()
            except BaseException:
                db.rollback();raise
            finally:
                self.local.connection=None

    def limit(self,buckets):
        now=time.time()
        # Per-bucket row locks protect quotas across workers, without a global lock.
        with self.db(immediate=True) as db:
            for bucket,maximum,window in sorted(buckets):
                db.execute('INSERT INTO rate_buckets(bucket) VALUES(?) ON DUPLICATE KEY UPDATE bucket=bucket',(bucket,))
                db.execute('SELECT bucket FROM rate_buckets WHERE bucket=?',(bucket,)).fetchone()
                db.execute('DELETE FROM rate_events WHERE bucket=? AND created<?',(bucket,now-86400))
                count=db.execute('SELECT COUNT(*) FROM rate_events WHERE bucket=? AND created>?',(bucket,now-window)).fetchone()[0]
                if count>=maximum:raise ValueError('Too many requests. Please wait before trying again.')
            db.executemany('INSERT INTO rate_events VALUES(?,?)',[(b[0],now) for b in buckets])
