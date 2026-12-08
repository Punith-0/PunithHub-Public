"""Lock-coordinated one-way transition to direct MySQL hub metadata.

Deploy this router to ALL workers before publishing the migration ready marker.
Snapshot requests check that marker under the migration's distributed lock.
Legacy file-backed requests retain the original snapshot protection.
"""
import re


def needs_runtime_files(path):
    # Packaged assets still pass through the hub session/project grant gateway,
    # but never read or mutate runtime SQLite/model files. Do not serialize an
    # entire page's CSS/JS downloads behind snapshot restore/save operations.
    if path.startswith('/projects/signallab/app/static/'):
        return False
    return (path=='/health' or path=='/api/manage/logs'
        or path=='/projects/signallab/app' or path.startswith('/projects/signallab/app/')
        or path.startswith('/assets/collaborators/')
        or path=='/api/manage/collaborators/portrait'
        or bool(re.fullmatch(r'/api/manage/projects/[^/]+/portrait',path)))


class HybridRuntime:
    def __init__(self,runtime,factory,ready):
        self.runtime,self.factory,self.ready=runtime,factory,ready
        with runtime.transaction():
            self.relational=bool(ready())
            self.app=factory(self.relational)
        self.locked=runtime.wrap(self.under_lock)

    def under_lock(self,environ,start_response):
        if not self.relational and self.ready():
            app=self.factory(True)
            self.app=app
            self.relational=True
        return self.app(environ,start_response)

    def __call__(self,environ,start_response):
        def headers(status,values,exc_info=None):
            values=list(values)+[('X-Hub-Storage','mysql' if self.relational else 'snapshot'),('X-Hub-Cutover','1')]
            return start_response(status,values,exc_info)
        if not self.relational or needs_runtime_files(environ.get('PATH_INFO','')):
            return self.locked(environ,headers)
        return self.app(environ,headers)
