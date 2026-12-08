"""Opt-in Aiven tests using a unique namespace and disposable cache directories."""
import json
import os
from pathlib import Path
import sqlite3
import ssl
import tempfile
import uuid
from contextlib import closing

import pytest

pytestmark = pytest.mark.skipif(not os.environ.get('HUB_STORAGE_TEST_CONFIG'), reason='Cloud storage integration is opt-in')


@pytest.fixture
def storage():
    import pymysql
    from durable_runtime import DurableRuntime
    settings = json.loads(Path(os.environ['HUB_STORAGE_TEST_CONFIG']).read_text())
    def connect():
        local = settings['MYSQL_HOST'] in ('127.0.0.1', 'localhost')
        tls = None if local else ssl.create_default_context(cadata=settings['MYSQL_SSL_CA'])
        return pymysql.connect(host=settings['MYSQL_HOST'], port=int(settings['MYSQL_PORT']),
            user=settings['MYSQL_USER'], password=settings['MYSQL_PASSWORD'], database=settings['MYSQL_DATABASE'],
            ssl=tls, autocommit=False)
    namespace = 'test_' + uuid.uuid4().hex[:16]
    with tempfile.TemporaryDirectory() as directory:
        runtime = DurableRuntime(Path(directory) / 'cache', connect, namespace)
        yield runtime
        runtime.close()
        db = connect()
        try:
            with db.cursor() as c:
                for table in ['hub_runtime_chunks', 'hub_runtime_files']:
                    c.execute('DELETE FROM ' + table + ' WHERE namespace=%s', (namespace,))
            db.commit()
        finally:
            db.close()


def test_cold_start_recovers_sqlite_wal_and_uploaded_file(storage):
    from durable_runtime import DurableRuntime
    with storage.transaction():
        with closing(sqlite3.connect(storage.root / 'hub.sqlite3')) as db:
            db.execute('PRAGMA journal_mode=WAL')
            db.execute('CREATE TABLE accounts(id INTEGER PRIMARY KEY, name TEXT)')
            db.execute('INSERT INTO accounts(name) VALUES(?)', ('owner',))
            db.commit()
        (storage.root / 'portrait.png').write_bytes(b'portrait-data')
    cold = DurableRuntime(storage.root.parent / 'cold', storage.connect, storage.namespace)
    with cold.transaction():
        with closing(sqlite3.connect(cold.root / 'hub.sqlite3')) as db:
            assert db.execute('SELECT name FROM accounts').fetchone()[0] == 'owner'
        assert (cold.root / 'portrait.png').read_bytes() == b'portrait-data'
    cold.close()


def test_failed_request_does_not_commit_files(storage):
    with storage.transaction():
        (storage.root / 'profile').write_bytes(b'original')
    with pytest.raises(RuntimeError):
        with storage.transaction():
            (storage.root / 'profile').write_bytes(b'failed-change')
            raise RuntimeError('Application failed')
    with storage.transaction():
        assert (storage.root / 'profile').read_bytes() == b'original'


def test_multiple_workers_observe_changes_and_deletions(storage):
    from durable_runtime import DurableRuntime
    other = DurableRuntime(storage.root.parent / 'other', storage.connect, storage.namespace)
    with storage.transaction():
        (storage.root / 'file').write_bytes(b'one')
    with other.transaction():
        assert (other.root / 'file').read_bytes() == b'one'
        (other.root / 'file').unlink()
    with storage.transaction():
        assert not (storage.root / 'file').exists()
    other.close()


def test_wsgi_response_released_after_successful_persistence(storage):
    def app(environ, start_response):
        start_response('200 OK', [('Content-Type', 'text/plain')])
        (storage.root / 'file').write_bytes(b'committed')
        return [b'OK']
    result = []
    assert storage.wrap(app)({}, lambda *args: result.append(args)) == [b'OK']
    assert result[0][0] == '200 OK'
    assert storage.known['file']


def test_path_escape_rejected(storage):
    for name in ['../secret', '/secret', 'a/../../secret', 'a\\secret']:
        with pytest.raises(ValueError):
            storage.path(name)


def test_health_does_not_wait_for_request_lock(storage):
    import threading
    with storage.transaction():
        (storage.root / 'ready').write_bytes(b'yes')
    finished = threading.Event()
    result = []
    with storage.mutex:
        def probe():
            result.extend(storage.wrap(None)({'PATH_INFO': '/health'}, lambda *args: None))
            finished.set()
        thread = threading.Thread(target=probe)
        thread.start()
        assert finished.wait(10), 'Health probe was blocked by the application lock'
    thread.join()
    assert result == [b'{"ok":true}']
