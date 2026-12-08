import json
import os
from pathlib import Path

import pytest
from security import Store as SQLiteStore
from server import create_app


def test_all_destination_tables_support_required_primary_keys():
    schema=(Path(__file__).resolve().parents[1]/'sql/hub_mysql.sql').read_text()
    statements=[s for s in schema.split(';') if s.strip()]
    assert statements
    assert all('PRIMARY KEY' in statement for statement in statements)


@pytest.mark.skipif(not os.environ.get('HUB_MYSQL_TEST_CONFIG'),reason='Requires isolated local MySQL')
def test_snapshot_copy_preserves_identity_and_refuses_overwrite(tmp_path):
    from mysql_store import MySQLStore,pool_from_config,TABLES
    from relational_migration import migrate_snapshot
    settings=json.loads(Path(os.environ['HUB_MYSQL_TEST_CONFIG']).read_text())
    assert settings['MYSQL_HOST'] in ('127.0.0.1','localhost')
    pool=pool_from_config(settings,size=2);prefix='test_migration_'
    MySQLStore.provision(pool,prefix,ready=False)
    def clear():
        with pool.connection() as db,db.cursor() as c:
            c.execute('SET FOREIGN_KEY_CHECKS=0')
            try:
                for table in TABLES:c.execute('DELETE FROM `'+prefix+table+'`')
                db.commit()
            finally:c.execute('SET FOREIGN_KEY_CHECKS=1')
    clear()
    try:
        app=create_app({'TESTING':True,'DEMO':True,'DATA_DIR':str(tmp_path),'SECRET_KEY':'t'*48,'STORE_FACTORY':SQLiteStore,'ENABLE_SIGNALLAB':False})
        original=app.extensions['hub_store']
        with original.db() as db:
            uid=db.execute('INSERT INTO people(email,name,phone,profile_completed) VALUES(?,?,?,1)',('migration@tests.invalid','Synthetic person','1234567890')).lastrowid
            db.execute('INSERT INTO assignments VALUES(?,?)',(uid,'callscope'))
            db.execute('INSERT INTO collaborator_library(data) VALUES(?)',(json.dumps({'name':'Synthetic collaborator'}),))
        raw,user=original.new_session('demo',uid)
        report=migrate_snapshot(original.path,pool,prefix)
        copied=MySQLStore(tmp_path/'unused.sqlite3',pool,prefix)
        assert copied.session(raw,'demo')['name']=='Synthetic person'
        assert copied.can_manage(user,'callscope')
        assert report['collaborator_library']['rows']==1
        with pytest.raises(ValueError,match='not empty'):
            migrate_snapshot(original.path,pool,prefix)
        assert copied.session(raw,'demo')['phone']=='1234567890'
    finally:
        clear();pool.close()


@pytest.mark.skipif(not os.environ.get('HUB_MYSQL_TEST_CONFIG'),reason='Requires isolated local MySQL')
def test_real_runtime_cutover_preserves_pending_login_and_stops_sqlite_writes(tmp_path):
    from mysql_store import MySQLStore,pool_from_config,TABLES
    from relational_migration import migrate_snapshot
    from hybrid_runtime import HybridRuntime
    from durable_runtime import DurableRuntime
    from werkzeug.test import Client
    from werkzeug.wrappers import Response
    from contextlib import closing
    import sqlite3
    settings=json.loads(Path(os.environ['HUB_MYSQL_TEST_CONFIG']).read_text())
    assert settings['MYSQL_HOST'] in ('127.0.0.1','localhost')
    pool=pool_from_config(settings,size=4);prefix='test_cutover_'
    MySQLStore.provision(pool,prefix)
    runtime=DurableRuntime(tmp_path/'runtime',pool.connect,namespace='test_cutover')
    def clear():
        with pool.connection() as db,db.cursor() as c:
            c.execute('SET FOREIGN_KEY_CHECKS=0')
            try:
                for table in TABLES:c.execute('DELETE FROM `'+prefix+table+'`')
                db.commit()
            finally:c.execute('SET FOREIGN_KEY_CHECKS=1')
    clear()
    try:
        # Reconcile only this disposable namespace if a previous run was stopped.
        with runtime.transaction() as db,db.cursor() as c:
            c.execute('DELETE FROM hub_runtime_chunks WHERE namespace=%s',('test_cutover',))
            c.execute('DELETE FROM hub_runtime_files WHERE namespace=%s',('test_cutover',))
            db.commit()
        runtime.loaded=False
        def ready():
            with pool.connection() as db,db.cursor() as c:
                c.execute('SELECT value FROM `'+prefix+'meta` WHERE name=%s',('ready',))
                return bool(c.fetchone())
        def factory(relational):
            maker=(lambda path:MySQLStore(path,pool,prefix)) if relational else SQLiteStore
            return create_app({'TESTING':True,'DEMO':True,'DATA_DIR':str(runtime.root),
                'SECRET_KEY':'z'*48,'ENABLE_SIGNALLAB':False,'STORE_FACTORY':maker})
        router=HybridRuntime(runtime,factory,ready)
        client=Client(lambda env,start:router(dict(env,REMOTE_ADDR='127.0.0.1'),start),Response)
        response=client.get('/api/session')
        assert response.status_code==200,response.get_data(as_text=True)
        session=response.get_json();headers={'X-CSRF-Token':session['csrf']}
        pending=client.post('/api/auth/request',json={'email':'cutover@tests.invalid','captcha_token':'local-preview'},headers=headers).get_json()
        with runtime.transaction():
            migrate_snapshot(runtime.root/'hub.sqlite3',pool,prefix)
        response=client.post('/api/auth/verify',json={'challenge_id':pending['challenge_id'],'code':pending['preview_code']},headers=headers)
        assert response.status_code==200,response.get_data(as_text=True)
        assert response.headers['X-Hub-Storage']=='mysql'
        assert client.get('/api/session').get_json()['user']['email']=='cutover@tests.invalid'
        assert client.get('/api/catalog').status_code==200
        with closing(sqlite3.connect(runtime.root/'hub.sqlite3')) as source:
            assert source.execute('SELECT used FROM challenges WHERE id=?',(pending['challenge_id'],)).fetchone()[0]==0
        # A fresh worker uses the relational store and preserved session too.
        cold=HybridRuntime(runtime,factory,ready)
        assert cold.relational
    finally:
        runtime.close()
        with pool.connection() as db,db.cursor() as c:
            c.execute('DELETE FROM hub_runtime_chunks WHERE namespace=%s',('test_cutover',))
            c.execute('DELETE FROM hub_runtime_files WHERE namespace=%s',('test_cutover',));db.commit()
        clear();pool.close()
