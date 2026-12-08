"""Copy a consistent offline hub snapshot into an empty relational namespace.

The caller must hold the deployment's maintenance/runtime lock until cutover.
This module deliberately does not acquire credentials or modify live routing.
"""
from contextlib import closing
import hashlib
import json
import re
import sqlite3

from mysql_store import COLUMNS,MySQLStore


def fingerprint(rows):
    encoded=sorted(json.dumps(list(row),ensure_ascii=False,separators=(',',':')) for row in rows)
    return hashlib.sha256('\n'.join(encoded).encode()).hexdigest()


def migrate_snapshot(path,pool,prefix):
    if not re.fullmatch(r'[a-z][a-z0-9_]{1,28}_',prefix):raise ValueError('Invalid namespace')
    # Open read-only and use backup so WAL-backed source files are consistent.
    with closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as source,closing(sqlite3.connect(':memory:')) as snapshot:
        source.backup(snapshot)
        if snapshot.execute('PRAGMA integrity_check').fetchone()[0]!='ok':raise ValueError('Source integrity check failed')
        if snapshot.execute('PRAGMA foreign_key_check').fetchone():raise ValueError('Source contains broken references')
        data={}
        for table,columns in COLUMNS.items():
            available=[row[1] for row in snapshot.execute('PRAGMA table_info('+table+')')]
            if set(available)!=set(columns):raise ValueError('Source schema differs for '+table)
            data[table]=snapshot.execute('SELECT '+','.join('"'+c+'"' for c in columns)+' FROM '+table+' ORDER BY rowid').fetchall()
    MySQLStore.provision(pool,prefix,ready=False)
    report={}
    with pool.connection() as db,db.cursor() as cursor:
        try:
            for table in list(COLUMNS)+['meta','rate_buckets']:
                cursor.execute('SELECT COUNT(*) FROM `'+prefix+table+'`')
                if cursor.fetchone()[0]:raise ValueError('Migration target is not empty; refusing to overwrite '+table)
            for table,columns in COLUMNS.items():
                quoted=','.join('`'+c+'`' for c in columns)
                if data[table]:
                    cursor.executemany('INSERT INTO `'+prefix+table+'` ('+quoted+') VALUES ('+','.join(['%s']*len(columns))+')',data[table])
                cursor.execute('SELECT '+quoted+' FROM `'+prefix+table+'`')
                actual=cursor.fetchall()
                expected_digest=fingerprint(data[table])
                if len(actual)!=len(data[table]) or fingerprint(actual)!=expected_digest:
                    raise ValueError('Migration verification failed for '+table)
                report[table]={'rows':len(actual),'sha256':expected_digest}
            cursor.execute('INSERT INTO `'+prefix+'meta` VALUES (%s,%s)',('ready','1'))
            db.commit()
        except BaseException:
            db.rollback();raise
    return report
