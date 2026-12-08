"""Loopback-only HTTP benchmark. Never targets hosted services or sends email.

Requires uvicorn in the developer environment. Synthetic records use
the dedicated test_load_ namespace and are removed after the run. This is an
application benchmark, NOT evidence of Render/Aiven production capacity.
"""
import argparse
import asyncio
from collections import Counter
import json
import multiprocessing
from pathlib import Path
import secrets
import sys
import tempfile
import threading
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import uvicorn
from uvicorn.middleware.wsgi import WSGIMiddleware
from mysql_store import MySQLStore,pool_from_config,TABLES
from security import digest
from server import create_app

PREFIX='test_load_'


def serve(settings,config,pool_size,workers,port,ready,stop):
    pool=pool_from_config(settings,pool_size)
    config['STORE_FACTORY']=lambda path:MySQLStore(path,pool,PREFIX)
    app=create_app(config)
    def measured_app(environ,start_response):
        if environ.get('PATH_INFO')=='/__load_baseline':
            start_response('200 OK',[('Content-Type','application/json'),('Content-Length','17')])
            return [b'{"baseline":true}']
        return app(environ,start_response)
    server=uvicorn.Server(uvicorn.Config(WSGIMiddleware(measured_app,workers=workers),
        host='127.0.0.1',port=port,log_level='error',access_log=False,lifespan='off',backlog=8192))
    def control():
        while not server.started and not stop.is_set():time.sleep(.02)
        ready.set();stop.wait();server.should_exit=True
    threading.Thread(target=control,daemon=True).start()
    try:server.run()
    finally:pool.close()


def clear(pool):
    with pool.connection() as db,db.cursor() as cursor:
        cursor.execute('SET FOREIGN_KEY_CHECKS=0')
        try:
            for table in TABLES:cursor.execute('DELETE FROM `'+PREFIX+table+'`')
            db.commit()
        finally:cursor.execute('SET FOREIGN_KEY_CHECKS=1')


async def burst(port,users,workload):
    ready=asyncio.Event()
    active=peak=0
    async def visit(user):
        nonlocal active,peak
        await ready.wait()
        started=time.perf_counter()
        active+=1;peak=max(peak,active)
        writer=None
        try:
            async with asyncio.timeout(120):
                reader,writer=await asyncio.open_connection('127.0.0.1',port)
                path={'catalog':'/api/catalog','session':'/api/session','baseline':'/__load_baseline','login':'/api/auth/verify'}[workload]
                body=json.dumps({'challenge_id':user['challenge'],'code':'123456'}).encode() if workload=='login' else b''
                method='POST' if body else 'GET'
                headers=(f'{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:{port}\r\nConnection: close\r\n'
                    f'Cookie: project_hub={user["cookie"]}\r\nX-CSRF-Token: {user["csrf"]}\r\n'
                    f'Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n').encode()
                writer.write(headers+body);await writer.drain()
                header=await reader.readuntil(b'\r\n\r\n')
                status_code=int(header.split(b' ',2)[1])
                fields={line.split(b':',1)[0].lower():line.split(b':',1)[1].strip() for line in header.split(b'\r\n')[1:] if b':' in line}
                length=int(fields[b'content-length'])
                if length>2*1024*1024:raise ValueError('Unexpected large benchmark response')
                data=json.loads(await reader.readexactly(length))
                if workload=='login':valid=bool(data.get('ok')) and b'project_hub=' in fields.get(b'set-cookie',b'')
                elif workload=='baseline':valid=data.get('baseline')
                elif workload=='catalog':valid=bool(data.get('projects'))
                else:valid=data.get('user',{}).get('email')==user['email']
                status=str(status_code) if valid else 'invalid-response-'+str(status_code)
        except Exception as error:status=type(error).__name__
        finally:
            active-=1
            if writer:
                writer.close()
                await writer.wait_closed()
        return time.perf_counter()-started,status
    tasks=[asyncio.create_task(visit(user)) for user in users]
    started=time.perf_counter();ready.set()
    results=await asyncio.gather(*tasks)
    elapsed=time.perf_counter()-started
    latencies=sorted(row[0] for row in results)
    percentile=lambda q:round(latencies[min(len(latencies)-1,int(q*len(latencies)))],3)
    statuses=Counter(row[1] for row in results)
    return {'workload':workload,'users':len(users),'peak_client_requests_in_flight':peak,
        'elapsed_seconds':round(elapsed,3),'responses_per_second':round(len(results)/elapsed,2),
        'latency_seconds':{'p50':percentile(.5),'p95':percentile(.95),'p99':percentile(.99),'max':round(max(latencies),3)},
        'statuses':dict(statuses),'all_correct':statuses.get('200',0)==len(users)}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',required=True,type=Path)
    parser.add_argument('--users',type=int,default=5000)
    parser.add_argument('--workload',choices=['session','catalog','login','baseline'],default='session')
    parser.add_argument('--port',type=int,default=8896)
    parser.add_argument('--pool',type=int,default=8)
    parser.add_argument('--workers',type=int,default=32)
    parser.add_argument('--output',required=True,type=Path)
    args=parser.parse_args()
    settings=json.loads(args.config.read_text())
    if settings['MYSQL_HOST'] not in ('127.0.0.1','localhost'):parser.error('Only loopback MySQL is permitted')
    if not 1<=args.users<=5000:parser.error('Use 1 to 5000 synthetic users')
    pool=pool_from_config(settings,args.pool)
    MySQLStore.provision(pool,PREFIX)
    clear(pool)
    process=None;stop=multiprocessing.Event();ready=multiprocessing.Event()
    try:
        with tempfile.TemporaryDirectory(prefix='punith-capacity-') as folder:
            def factory(path):return MySQLStore(path,pool,PREFIX,initialize=True)
            config={'TESTING':False,'DEMO':True,'SECRET_KEY':secrets.token_hex(32),
                'DATA_DIR':folder,'ENABLE_SIGNALLAB':False,'SKILLSWAP_ORIGIN':''}
            app=create_app(dict(config,STORE_FACTORY=factory))
            store=app.extensions['hub_store'];identity=app.extensions['hub_identity']
            users=[];now=time.time()
            with store.db() as db:
                for n in range(args.users):
                    email=f'load-{n}@tests.invalid';raw=secrets.token_urlsafe(32);sid=digest(raw);csrf=secrets.token_urlsafe(32)
                    uid=db.execute('INSERT INTO people(email,name,profile_completed) VALUES(?,?,1)',(email,'Synthetic load user')).lastrowid
                    db.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',(sid,csrf,None if args.workload=='login' else uid,now+3600,'demo'))
                    challenge=secrets.token_hex(24)
                    if args.workload=='login':
                        db.execute('INSERT INTO challenges VALUES(?,?,?,?,?,?,?,?,?)',(challenge,sid,email,'login',identity.otp_hash(challenge,'123456'),now+1800,0,0,now))
                    users.append({'email':email,'cookie':raw,'csrf':csrf,'challenge':challenge})
            process=multiprocessing.Process(target=serve,args=(settings,config,args.pool,args.workers,args.port,ready,stop))
            process.start()
            if not ready.wait(timeout=20) or not process.is_alive():raise RuntimeError('Local benchmark server failed to start')
            result=asyncio.run(burst(args.port,users,args.workload))
            result.update(environment='local Windows loopback, MySQL; not hosted capacity',
                server='uvicorn WSGI benchmark adapter in separate process',workers=args.workers,db_pool=args.pool,
                excludes=['email delivery','Google OAuth provider','CAPTCHA provider','SkillSwap','AI analysis','Render/Aiven quotas'])
            args.output.parent.mkdir(parents=True,exist_ok=True)
            args.output.write_text(json.dumps(result,indent=2)+'\n')
            print(json.dumps(result,indent=2),flush=True)
    finally:
        stop.set()
        if process:process.join(timeout=150)
        if process and process.is_alive():raise RuntimeError('Server still active; do not clean its data until it stops')
        clear(pool);pool.close()


if __name__=='__main__':main()
