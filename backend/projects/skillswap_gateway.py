"""Forward only authenticated, granted requests to a fixed private Node service."""
import base64
import hashlib
import hmac
import json
import time
from urllib.parse import urlparse

import requests
from flask import Response, abort, g, jsonify, redirect, request


def install_skillswap(app, store, project_required):
    origin = app.config.get('SKILLSWAP_ORIGIN', '').rstrip('/')
    secret = app.config.get('SKILLSWAP_BRIDGE_SECRET', '')
    if not origin:
        return
    parsed = urlparse(origin)
    local = parsed.scheme == 'http' and parsed.hostname in ('127.0.0.1', 'localhost')
    remote = parsed.scheme == 'https' and parsed.hostname and parsed.hostname.endswith('.onrender.com') and parsed.port in (None,443)
    if not (local or remote) or parsed.path or parsed.query or parsed.fragment or parsed.username or parsed.password or len(secret) < 32:
        raise RuntimeError('SkillSwap requires a loopback or HTTPS Render origin and a private bridge secret.')
    with store.db() as db:
        db.execute("INSERT OR IGNORE INTO projects VALUES(?,?,?,?,?,?,?,?,?)", ('skillswap','SkillSwap','Learn by teaching. Discover campus skills, book peer sessions, and exchange learning credits.','Campus & community',None,'[]',None,0,'active'))

    @app.route('/projects/skillswap/app/', defaults={'path': ''}, methods=['GET','POST','PATCH','DELETE','PUT','OPTIONS'])
    @app.route('/projects/skillswap/app/<path:path>', methods=['GET','POST','PATCH','DELETE','PUT','OPTIONS'])
    def skillswap_proxy(path, management=False):
        if not management and not store.granted(g.user, 'skillswap'):
            abort(403, description='Open SkillSwap from the hub and verify project access.')
        if path in ('api/auth/request','api/auth/verify','api/auth/logout'):
            return jsonify(error='Sign-in and sign-out are managed by PunithHub.'), 403
        who=g.user
        identity={'email':who['email'],'name':who['name'],'sid':who['id'],'csrf':who['csrf'],'manager':bool(who['is_admin'] or store.can_manage(who,'skillswap')),'at':time.time()}
        encoded=base64.urlsafe_b64encode(json.dumps(identity,separators=(',',':')).encode()).decode().rstrip('=')
        target='/'+path
        if request.query_string:
            target+='?'+request.query_string.decode('ascii')
        payload=request.get_data()
        signature=hmac.new(secret.encode(), '\n'.join([request.method,target,hashlib.sha256(payload).hexdigest(),encoded]).encode(),hashlib.sha256).hexdigest()
        headers={'X-PunithHub-Identity':encoded,'X-PunithHub-Signature':signature}
        for name in ('Content-Type','X-CSRF-Token','Origin','Range'):
            if request.headers.get(name): headers[name]=request.headers[name]
        try:
            upstream=requests.request(request.method,origin+target,headers=headers,data=payload,timeout=25,allow_redirects=False)
        except requests.RequestException:
            return jsonify(error='SkillSwap is starting or unavailable. Please retry shortly.'),503
        if path=='api/github/import' and request.method=='POST' and upstream.status_code==200:
            if not who['is_admin']:
                abort(403)
            result=upstream.json()
            manifest=result['manifest']
            slug=manifest['slug']
            source='https://github.com/'+result['repo']
            key='github-import:'+slug
            with store.db(immediate=True) as db:
                existing=db.execute('SELECT slug FROM projects WHERE slug=?',(slug,)).fetchone()
                linked=db.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
                if existing and (not linked or json.loads(linked['value'])['repo']!=result['repo']):
                    return jsonify(error='This project URL name already belongs to another hub project. Choose a different manifest slug.'),409
                db.execute("INSERT INTO projects VALUES(?,?,?,?,?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET title=excluded.title,description=excluded.description,source_url=excluded.source_url",(slug,manifest['title'],manifest['description'],'GitHub import',None,'[]',source,1,'coming_soon'))
                db.execute('INSERT INTO settings VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',(key,json.dumps({'repo':result['repo'],'sha':result['sha']})))
                store.audit(db,who['user_id'],'github.import',{'slug':slug,'repo':result['repo'],'sha':result['sha']})
        response=Response(upstream.content,status=upstream.status_code,content_type=upstream.headers.get('Content-Type','text/plain'))
        if upstream.headers.get('Content-Disposition'):
            response.headers['Content-Disposition']=upstream.headers['Content-Disposition']
        for name in ('Accept-Ranges','Content-Range'):
            if upstream.headers.get(name):response.headers[name]=upstream.headers[name]
        location=upstream.headers.get('Location')
        if location and location.startswith('/') and not location.startswith('//'):
            response.headers['Location']='/projects/skillswap/app'+location
        return response

    @app.route('/api/manage/skillswap/<path:path>',methods=['GET','POST','PATCH'])
    def manage_skillswap(path):
        if not g.user or not g.user.get('user_id') or not store.can_manage(g.user,'skillswap'):
            abort(403)
        import re
        allowed=(request.method=='GET' and path=='reports') or (request.method=='POST' and path=='skills/bulk') or (request.method=='PATCH' and re.fullmatch(r'users/\d+',path))
        if not allowed:abort(404)
        return skillswap_proxy('api/admin/'+path,management=True)
