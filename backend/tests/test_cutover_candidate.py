from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import threading

from werkzeug.test import Client
from werkzeug.wrappers import Response
from hybrid_runtime import HybridRuntime,needs_runtime_files


class Runtime:
    def __init__(self):self.lock=threading.RLock();self.entries=0
    @contextmanager
    def transaction(self):
        with self.lock:
            self.entries+=1
            yield
    def wrap(self,app):
        def wrapped(environ,start):
            with self.transaction():return list(app(environ,start))
        return wrapped


def test_waiting_old_request_switches_before_it_can_write_old_storage():
    runtime=Runtime();state={'ready':False};writes=[]
    def factory(relational):
        def app(environ,start):
            writes.append('mysql' if relational else 'sqlite')
            return Response('ok')(environ,start)
        return app
    router=HybridRuntime(runtime,factory,lambda:state['ready'])
    assert Client(router,Response).get('/api/session').status_code==200
    with ThreadPoolExecutor(1) as workers:
        with runtime.transaction():
            queued=workers.submit(lambda:Client(router,Response).post('/api/me/profile'))
            # Simulate committing the checked migration while holding its lock.
            state['ready']=True
        assert queued.result(timeout=2).headers['X-Hub-Storage']=='mysql'
    assert writes==['sqlite','mysql']


def test_direct_login_is_not_blocked_by_legacy_runtime_lock():
    runtime=Runtime()
    router=HybridRuntime(runtime,lambda relational:Response('ok'),lambda:True)
    with ThreadPoolExecutor(1) as workers:
        with runtime.transaction():
            response=workers.submit(lambda:Client(router,Response).get('/api/session')).result(timeout=2)
            assert response.status_code==200
    before=runtime.entries
    assert Client(router,Response).get('/projects/signallab/app/').status_code==200
    assert runtime.entries==before+1


def test_file_routes_keep_snapshot_protection():
    for path in ['/api/manage/logs','/api/manage/collaborators/portrait',
            '/api/manage/projects/callscope/portrait','/assets/collaborators/a.png',
            '/projects/signallab/app','/projects/signallab/app/api/train','/health']:
        assert needs_runtime_files(path)
    for path in ['/api/session','/auth/google/callback','/api/catalog','/projects/skillswap/app/',
            '/projects/signallab/app/static/app.js','/projects/signallab/app/static/styles.css']:
        assert not needs_runtime_files(path)


def test_failed_app_construction_does_not_activate_partial_cutover():
    runtime=Runtime();state={'ready':False}
    def factory(relational):
        if relational:raise RuntimeError('Simulated initialization failure')
        return Response('old')
    router=HybridRuntime(runtime,factory,lambda:state['ready'])
    state['ready']=True
    import pytest
    with pytest.raises(RuntimeError):Client(router,Response).get('/api/session')
    assert not router.relational
