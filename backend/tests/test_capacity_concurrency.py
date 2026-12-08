"""Concurrent correctness, using isolated data and mocked delivery providers."""
from concurrent.futures import ThreadPoolExecutor
import threading
import time

import pytest
from test_security import identity_env
from test_hub_routes import hub, user


def race(count, function):
    barrier=threading.Barrier(count)
    def run(_):
        barrier.wait(timeout=10)
        return function()
    with ThreadPoolExecutor(max_workers=count) as workers:
        return list(workers.map(run,range(count)))


def test_one_otp_has_exactly_one_concurrent_winner(identity_env):
    e=identity_env
    challenge,code=e.issue()
    def attempt():
        try:
            e.identity.verify(e.anonymous,challenge,code,'login')
            return True
        except ValueError:return False
    assert sum(race(16,attempt))==1


def test_rate_limit_is_atomic_between_workers(identity_env):
    def attempt():
        try:
            identity_env.store.limit([('concurrent-test',5,60)])
            return True
        except ValueError:return False
    assert sum(race(24,attempt))==5


def test_concurrent_catalog_does_not_exhaust_nested_pool(hub):
    client,_,_=user(hub)
    cookie=client.get_cookie('project_hub').value
    def read():
        with hub.test_client() as client:
            client.set_cookie('project_hub',cookie)
            response=client.get('/api/catalog')
            assert response.status_code==200
            return len(response.get_json()['projects'])
    assert all(race(24,read))


def test_pool_exhaustion_is_bounded():
    from mysql_store import Pool,StorageBusy
    class Connection:
        def cursor(self):return self
        def __enter__(self):return self
        def __exit__(self,*args):pass
        def execute(self,*args):pass
        def rollback(self):pass
        def close(self):pass
    pool=Pool(Connection,size=1,timeout=.05)
    with pool.connection():
        started=time.monotonic()
        with pytest.raises(StorageBusy):
            with pool.connection():pass
        assert time.monotonic()-started<1
    with pool.connection():pass
    pool.close()


def test_storage_pressure_returns_retryable_response(hub,monkeypatch):
    from mysql_store import StorageBusy
    store=hub.extensions['hub_store']
    if not hasattr(store,'pool'):pytest.skip('Relational pool only')
    def busy(*args):raise StorageBusy('Do not expose connection details')
    monkeypatch.setattr(store,'session',busy)
    client=hub.test_client();client.set_cookie('project_hub','test-cookie')
    response=client.get('/api/session')
    assert response.status_code==503
    assert response.headers['Retry-After']=='3'
    assert 'connection details' not in response.get_data(as_text=True)
