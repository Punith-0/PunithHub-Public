"""Opt-in relational test matrix; every test gets isolated prefixed local tables."""
import os
import json
import uuid
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))


@pytest.fixture(autouse=True)
def relational_test_backend(monkeypatch,request):
    filename=os.environ.get('HUB_MYSQL_TEST_CONFIG')
    if not filename:yield;return
    # These explicitly exercise legacy on-disk SQLite schema/snapshot behaviour.
    if request.node.name in ('test_slug_migration_preserves_existing_data',):
        pytest.skip('Legacy SQLite migration exercised by default matrix')
    from mysql_store import MySQLStore,pool_from_config,TABLES
    import server,security
    settings=json.loads(Path(filename).read_text())
    if settings['MYSQL_HOST'] not in ('127.0.0.1','localhost'):
        pytest.fail('Full regression matrix requires an isolated loopback MySQL server')
    pool=pool_from_config(settings,size=8)
    stores={}
    def factory(path):
        path=str(path)
        if path not in stores:
            prefix='test_capacity_'+str(len(stores))+'_'
            MySQLStore.provision(pool,prefix)
            with pool.connection() as db,db.cursor() as c:
                c.execute('SET FOREIGN_KEY_CHECKS=0')
                for table in TABLES:c.execute('DELETE FROM `'+prefix+table+'`')
                c.execute('SET FOREIGN_KEY_CHECKS=1');db.commit()
            stores[path]=prefix
            return MySQLStore(path,pool,prefix,initialize=True)
        return MySQLStore(path,pool,stores[path])
    monkeypatch.setattr(server,'Store',factory)
    monkeypatch.setattr(security,'Store',factory)
    yield
    with pool.connection() as db,db.cursor() as c:
        c.execute('SET FOREIGN_KEY_CHECKS=0')
        for prefix in stores.values():
            for table in TABLES:c.execute('DELETE FROM `'+prefix+table+'`')
        c.execute('SET FOREIGN_KEY_CHECKS=1');db.commit()
    pool.close()
