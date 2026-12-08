# Free hosting

Run `gunicorn cloud_wsgi:application --workers 1 --threads 4 --timeout 180` from
this directory. Set `HUB_DATA_DIR` to a dedicated disposable cache directory and
provide the MySQL TLS connection settings and normal production hub settings.

`durable_runtime.py` persists the entire runtime tree to Aiven MySQL, using
chunked blobs and an atomic manifest transaction. A database advisory lock
serializes requests and deployment startup. SQLite databases are saved through
SQLite's backup API, including committed WAL data. Responses are buffered and
released only after persistence commits. Recovery verifies each file's checksum.
An unavailable database produces HTTP 503. `/health` checks the durable manifest
through a separate connection so long analyses cannot block the health probe.
Public source assets are served outside the persistence lock.

This deployment is intended for a low-traffic portfolio/demo: requests are
serialized, responses are buffered, and the runtime has a 100 MiB application
limit. It is not a high-throughput database architecture. Move the application
tables to a network database and uploads to object storage before scaling.
Static source assets remain in the Git checkout; keys remain in host environment
variables. Do not put source files or secrets inside `HUB_DATA_DIR`.

Render free instances can sleep. Aiven free databases can power off during
inactivity and must then be resumed in Aiven. No paid service is required by this
configuration. Verify provider limits in their dashboards before use.

The existing PythonAnywhere app remains available for rollback until all hosted
auth/project checks pass. Keep its WSGI and data backups before later retirement.
