"""Free Render entry point, with all runtime state persisted to Aiven over TLS."""
from runtime_env import load_private_environment
load_private_environment()
from durable_runtime import DurableRuntime
from server import create_app
from werkzeug.middleware.shared_data import SharedDataMiddleware
from pathlib import Path
import os
from mysql_store import MySQLStore,pool_from_config
from hybrid_runtime import HybridRuntime

runtime = DurableRuntime.from_environment()
pool=pool_from_config(os.environ,size=int(os.environ.get('HUB_DB_POOL_SIZE','8')))
with runtime.transaction():
    MySQLStore.provision(pool,'ph_',ready=False)

def ready():
    with pool.connection() as db,db.cursor() as c:
        c.execute('SELECT value FROM ph_meta WHERE name=%s',('ready',))
        row=c.fetchone()
        return bool(row and row[0]=='1')

def factory(relational):
    if relational:
        return create_app({'STORE_FACTORY':lambda path:MySQLStore(path,pool,'ph_')})
    return create_app()

router=HybridRuntime(runtime,factory,ready)
application = SharedDataMiddleware(router, {
    '/static': str(Path(__file__).resolve().parents[1] / 'frontend' / 'static')
}, cache=False)
