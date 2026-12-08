"""Aiven-backed runtime files for a single-worker, low-traffic free deployment.

SQLite remains the application database. A MySQL advisory lock serializes startup
and requests across deploys; complete SQLite backups and uploaded files are
committed atomically to MySQL before an HTTP response is released. Local disk is
only a cache. This trades throughput for compatibility with the existing apps.
"""
from contextlib import contextmanager, closing
import hashlib
import os
from pathlib import Path, PurePosixPath
import sqlite3
import ssl
import threading

CHUNK = 512 * 1024
LIMIT = 100 * 1024 * 1024


class DurableRuntime:
    def __init__(self, root, connect, namespace='punithhub'):
        if not namespace.replace('_', '').isalnum() or len(namespace) > 40:
            raise ValueError('Invalid runtime namespace')
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.connect = connect
        self.namespace = namespace
        self.mutex = threading.RLock()
        self.known = {}
        self.loaded = False
        self.connection = None
        self.schema_ready = False

    def close(self):
        if self.connection is not None:
            self.connection.close()
            self.connection = None

    @classmethod
    def from_environment(cls):
        import pymysql
        context = ssl.create_default_context(cadata=os.environ['MYSQL_SSL_CA'].replace('\\n', '\n'))
        def connect():
            return pymysql.connect(host=os.environ['MYSQL_HOST'], port=int(os.environ['MYSQL_PORT']),
                user=os.environ['MYSQL_USER'], password=os.environ['MYSQL_PASSWORD'],
                database=os.environ['MYSQL_DATABASE'], ssl=context, autocommit=False,
                connect_timeout=15, read_timeout=180, write_timeout=180)
        return cls(os.environ['HUB_DATA_DIR'], connect)

    def path(self, name):
        part = PurePosixPath(name)
        if part.is_absolute() or not part.parts or any(x in ('', '.', '..') for x in part.parts) or '\\' in name:
            raise ValueError('Unsafe persisted runtime path')
        path = self.root.joinpath(*part.parts)
        if not path.resolve().is_relative_to(self.root):
            raise ValueError('Runtime path leaves cache directory')
        return path

    @contextmanager
    def transaction(self):
        with self.mutex:
            if self.connection is None:
                self.connection = self.connect()
            else:
                self.connection.ping(reconnect=True)
            db = self.connection
            locked = False
            try:
                with db.cursor() as c:
                    c.execute('SELECT GET_LOCK(%s, 150)', (self.namespace + '_runtime',))
                    if c.fetchone()[0] != 1:
                        raise RuntimeError('Persistent runtime is busy')
                    locked = True
                    if not self.schema_ready:
                        c.execute('''CREATE TABLE IF NOT EXISTS hub_runtime_files (
                        namespace VARCHAR(40) NOT NULL, name VARCHAR(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
                        digest CHAR(64) NOT NULL, size BIGINT NOT NULL, PRIMARY KEY(namespace,name))''')
                        c.execute('''CREATE TABLE IF NOT EXISTS hub_runtime_chunks (
                        namespace VARCHAR(40) NOT NULL, name VARCHAR(500) CHARACTER SET utf8mb4 COLLATE utf8mb4_bin NOT NULL,
                        part INT NOT NULL, content MEDIUMBLOB NOT NULL, PRIMARY KEY(namespace,name,part))''')
                        db.commit()
                        self.schema_ready = True
                self.restore(db)
                yield db
                self.save(db)
                db.commit()
            except BaseException:
                self.loaded = False
                try:
                    db.rollback()
                except Exception:
                    pass
                self.close()
                locked = False
                raise
            finally:
                if locked:
                    with db.cursor() as c:
                        c.execute('SELECT RELEASE_LOCK(%s)', (self.namespace + '_runtime',))

    def files(self):
        result = {}
        for p in self.root.rglob('*'):
            if p.is_symlink():
                raise ValueError('Symlinks are not permitted in persisted runtime files')
            if p.is_file() and not p.name.endswith(('-wal', '-shm', '-journal', '.runtime-tmp')):
                result[p.relative_to(self.root).as_posix()] = p
        return result

    def restore(self, db):
        with db.cursor() as c:
            c.execute('SELECT name,digest,size FROM hub_runtime_files WHERE namespace=%s', (self.namespace,))
            manifest = {name: (digest, size) for name, digest, size in c.fetchall()}
            if sum(size for _, size in manifest.values()) > LIMIT:
                raise RuntimeError('Runtime exceeds free-deployment storage limit')
            for name, (digest, size) in manifest.items():
                path = self.path(name)
                if self.loaded and self.known.get(name) == digest and path.is_file():
                    continue
                c.execute('SELECT content FROM hub_runtime_chunks WHERE namespace=%s AND name=%s ORDER BY part', (self.namespace, name))
                content = b''.join(bytes(row[0]) for row in c.fetchall())
                if len(content) != size or hashlib.sha256(content).hexdigest() != digest:
                    raise RuntimeError('Persistent runtime checksum mismatch')
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_name(path.name + '.runtime-tmp')
                temp.write_bytes(content)
                temp.replace(path)
                if path.suffix == '.sqlite3':
                    for suffix in ('-wal', '-shm', '-journal'):
                        path.with_name(path.name + suffix).unlink(missing_ok=True)
            # Only the dedicated cache root is reconciled. It never contains source or secrets.
            for name, path in self.files().items():
                if name not in manifest:
                    path.unlink()
            self.known = {name: digest for name, (digest, _) in manifest.items()}
            self.loaded = True

    def save(self, db):
        contents = {}
        for name, path in self.files().items():
            if path.suffix == '.sqlite3':
                with closing(sqlite3.connect(path)) as source, closing(sqlite3.connect(':memory:')) as snapshot:
                    source.backup(snapshot)
                    content = snapshot.serialize()
            else:
                content = path.read_bytes()
            contents[name] = content
        if sum(map(len, contents.values())) > LIMIT:
            raise RuntimeError('Runtime exceeds free-deployment storage limit')
        digests = {name: hashlib.sha256(content).hexdigest() for name, content in contents.items()}
        with db.cursor() as c:
            for name in self.known.keys() - contents.keys():
                c.execute('DELETE FROM hub_runtime_chunks WHERE namespace=%s AND name=%s', (self.namespace, name))
                c.execute('DELETE FROM hub_runtime_files WHERE namespace=%s AND name=%s', (self.namespace, name))
            for name, content in contents.items():
                if self.known.get(name) == digests[name]:
                    continue
                c.execute('DELETE FROM hub_runtime_chunks WHERE namespace=%s AND name=%s', (self.namespace, name))
                for part, offset in enumerate(range(0, len(content), CHUNK)):
                    c.execute('INSERT INTO hub_runtime_chunks VALUES(%s,%s,%s,%s)', (self.namespace, name, part, content[offset:offset+CHUNK]))
                c.execute('INSERT INTO hub_runtime_files VALUES(%s,%s,%s,%s) ON DUPLICATE KEY UPDATE digest=VALUES(digest),size=VALUES(size)',
                          (self.namespace, name, digests[name], len(content)))
        self.known = digests

    def wrap(self, app):
        def application(environ, start_response):
            status_headers = []
            chunks = []
            def capture(status, headers, exc_info=None):
                status_headers[:] = [status, headers, exc_info]
                return chunks.append
            try:
                if environ.get('PATH_INFO') == '/health':
                    # Health probes must not queue behind a long analysis/upload.
                    # A separate connection checks the durable manifest directly.
                    with closing(self.connect()) as db, db.cursor() as c:
                        c.execute('SELECT COUNT(*) FROM hub_runtime_files WHERE namespace=%s', (self.namespace,))
                        if not c.fetchone()[0]:
                            raise RuntimeError('Persistent runtime has not been initialized')
                    start_response('200 OK', [('Content-Type', 'application/json')])
                    return [b'{"ok":true}']
                with self.transaction():
                    response = app(environ, capture)
                    try:
                        for chunk in response:
                            chunks.append(chunk)
                    finally:
                        if hasattr(response, 'close'):
                            response.close()
                start_response(*status_headers)
                return chunks
            except Exception:
                import logging
                logging.getLogger(__name__).exception('Persistent runtime request failed')
                start_response('503 Service Unavailable', [('Content-Type', 'text/plain'), ('Retry-After', '10')])
                return [b'PunithHub storage is temporarily unavailable. Please retry shortly.']
        return application
