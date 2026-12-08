"""Punith's Project Hub: one origin, one identity, native Python projects."""
from __future__ import annotations
import argparse
from datetime import date
from functools import wraps
import hmac
import io
import json
import os
from pathlib import Path
import re
import secrets
import time
from threading import Lock
from urllib.parse import urlparse

from flask import Flask, abort, g, jsonify, make_response, redirect, render_template, request
from werkzeug.exceptions import HTTPException
from security import Identity, Store, OWNER_EMAIL, digest, normalize_email
import social_login

ROOT=Path(__file__).resolve().parent


def create_app(test_config=None):
    frontend_dir = Path(__file__).resolve().parents[1] / 'frontend'
    app = Flask(__name__, static_folder=frontend_dir / 'static', static_url_path='/static', template_folder=frontend_dir / 'templates')
    app.config.update(DEMO=False, SECRET_KEY=os.environ.get('HUB_SECRET_KEY',''),
        PUBLIC_ORIGIN=os.environ.get('HUB_PUBLIC_ORIGIN',''),
        DATA_DIR=os.environ.get('HUB_DATA_DIR',str(ROOT/'instance'/'production')),
        MAX_CONTENT_LENGTH=25*1024*1024, SESSION_COOKIE_NAME='project_hub',
        ENABLE_SIGNALLAB=True, SKILLSWAP_ORIGIN=os.environ.get('HUB_SKILLSWAP_ORIGIN',''), SKILLSWAP_BRIDGE_SECRET=os.environ.get('HUB_SKILLSWAP_BRIDGE_SECRET',''))
    for key in ['LOGIN_GOOGLE_CLIENT_ID','LOGIN_GOOGLE_CLIENT_SECRET','LOGIN_GITHUB_CLIENT_ID','LOGIN_GITHUB_CLIENT_SECRET','GITHUB_CLIENT_ID','GITHUB_CLIENT_SECRET','BREVO_API_KEY','BREVO_SENDER_EMAIL','BREVO_SENDER_NAME','RECAPTCHA_MODE','RECAPTCHA_SITE_KEY','RECAPTCHA_PROJECT_ID','RECAPTCHA_API_KEY','RECAPTCHA_SECRET_KEY','GROQ_API_KEY','GROQ_MODEL']:
        app.config[key]=os.environ.get(key,'')
    app.config['RECAPTCHA_MODE']=app.config['RECAPTCHA_MODE'] or 'enterprise'
    if test_config:
        app.config.update(test_config)
    mode='demo' if app.config['DEMO'] else 'email'
    if app.config['DEMO']:
        app.config['SECRET_KEY']=app.config['SECRET_KEY'] or secrets.token_urlsafe(48)
        if not (test_config or {}).get('DATA_DIR'):
            app.config['DATA_DIR']=str(ROOT/'instance'/'demo')
    else:
        required=['SECRET_KEY','PUBLIC_ORIGIN','BREVO_API_KEY','BREVO_SENDER_EMAIL','RECAPTCHA_SITE_KEY']
        required += ['RECAPTCHA_PROJECT_ID','RECAPTCHA_API_KEY'] if app.config['RECAPTCHA_MODE']=='enterprise' else ['RECAPTCHA_SECRET_KEY']
        if app.config['RECAPTCHA_MODE'] not in ('enterprise','classic'):
            raise RuntimeError('RECAPTCHA_MODE must be enterprise or classic.')
        missing=[k for k in required if not app.config.get(k)]
        if missing:
            raise RuntimeError('Production configuration missing: '+', '.join(missing))
        if len(app.config['SECRET_KEY'])<32:
            raise RuntimeError('HUB_SECRET_KEY must contain at least 32 random characters.')
        origin=urlparse(app.config['PUBLIC_ORIGIN'])
        if origin.scheme!='https' or not origin.hostname or origin.path not in ('','/') or origin.query or origin.fragment:
            raise RuntimeError('HUB_PUBLIC_ORIGIN must be an HTTPS origin.')
        app.config['TRUSTED_HOSTS']=[origin.hostname]
    if app.config['DEMO']:
        app.config['TRUSTED_HOSTS']=['127.0.0.1','localhost','[::1]']
    factory=app.config.get('STORE_FACTORY',Store)
    store=factory(Path(app.config['DATA_DIR'])/'hub.sqlite3')
    retryable_storage_errors=getattr(store,'retryable_errors',())
    def storage_unavailable(error):
        g.storage_unavailable=True
        return jsonify(error='Storage is busy. Please retry shortly.'),503,{'Retry-After':'3'}
    for error_type in retryable_storage_errors:
        app.register_error_handler(error_type,storage_unavailable)
    with store.db() as db:
        db.execute('CREATE TABLE IF NOT EXISTS collaborator_library(id INTEGER PRIMARY KEY AUTOINCREMENT, data TEXT NOT NULL)')
    # Move existing public collaborator entries into the reusable library once.
    with store.db(immediate=True) as db:
        for project in db.execute('SELECT slug,contributors FROM projects').fetchall():
            linked=[]
            for raw in json.loads(project['contributors']):
                try: profile=json.loads(raw)
                except (ValueError,TypeError):
                    parts=raw.split('|');profile=dict(zip(('name','github','linkedin','email'),(x.strip() for x in parts)))
                if not isinstance(profile,dict) or profile.get('profile_id'):
                    linked.append(raw);continue
                profile={k:str(profile.get(k,'')) for k in ('name','email','github','linkedin','photo')}
                encoded=json.dumps(profile,sort_keys=True)
                existing=next((r for r in db.execute('SELECT id,data FROM collaborator_library') if json.loads(r['data'])==profile),None)
                saved_id=existing['id'] if existing else db.execute('INSERT INTO collaborator_library(data) VALUES(?)',(encoded,)).lastrowid
                linked.append(json.dumps(dict(profile,profile_id=saved_id)))
            if linked!=json.loads(project['contributors']): db.execute('UPDATE projects SET contributors=? WHERE slug=?',(json.dumps(linked),project['slug']))
    # Previous uploads only retained a dotted derivative, not the source photo.
    # Remove those legacy references once; preserve names, contacts, and links.
    with store.db() as db:
        if not db.execute("SELECT 1 FROM settings WHERE key='normal_collaborator_photos_v1'").fetchone():
            for row in db.execute('SELECT id,data FROM collaborator_library').fetchall():
                profile=json.loads(row['data'])
                if profile.get('photo','').startswith('/assets/collaborators/'):
                    profile['photo']=''
                    db.execute('UPDATE collaborator_library SET data=? WHERE id=?',(json.dumps(profile),row['id']))
            for row in db.execute('SELECT slug,contributors FROM projects').fetchall():
                changed=[]
                for entry in json.loads(row['contributors']):
                    try: profile=json.loads(entry)
                    except (ValueError,TypeError): changed.append(entry);continue
                    if isinstance(profile,dict) and profile.get('photo','').startswith('/assets/collaborators/'):
                        profile['photo']='';entry=json.dumps(profile)
                    changed.append(entry)
                db.execute('UPDATE projects SET contributors=? WHERE slug=?',(json.dumps(changed),row['slug']))
            db.execute("INSERT INTO settings VALUES('normal_collaborator_photos_v1','1')")
    # Process-memory only, scoped to an authenticated session; never serialized.
    groq_sessions={}
    groq_lock=Lock()
    def groq_session():
        with groq_lock:
            for sid in list(groq_sessions):
                if groq_sessions[sid]['expires']<=time.time():
                    del groq_sessions[sid]
            return groq_sessions.get(g.user['id'])
    identity=Identity(store,app.config)
    app.extensions.update(hub_store=store,hub_identity=identity)

    def current():
        return store.session(request.cookies.get(app.config['SESSION_COOKIE_NAME']),mode)

    def login_required(fn):
        @wraps(fn)
        def wrapped(*args,**kwargs):
            if not g.user or not g.user.get('user_id'):
                abort(401,description='Sign in to continue.')
            return fn(*args,**kwargs)
        return wrapped

    def admin_required(fn):
        @wraps(fn)
        @login_required
        def wrapped(*args,**kwargs):
            if not g.user['is_admin']:
                abort(403,description='Administrator access is required.')
            return fn(*args,**kwargs)
        return wrapped

    def project_required(fn):
        @wraps(fn)
        @login_required
        def wrapped(slug,*args,**kwargs):
            if not store.granted(g.user,slug):
                abort(403,description='Verify your email to open this project.')
            return fn(slug,*args,**kwargs)
        return wrapped

    def csrf():
        supplied=request.headers.get('X-CSRF-Token','')
        if not g.user or not hmac.compare_digest(supplied,g.user['csrf']):
            abort(403,description='This form expired. Refresh the page and try again.')

    @app.before_request
    def before():
        if app.config['DEMO'] and request.remote_addr not in ('127.0.0.1','::1'):
            abort(403,description='Local preview is available only on this computer.')
        g.user=current()
        g.new_cookie=None
        if request.method not in ('GET','HEAD','OPTIONS'):
            if request.headers.get('Sec-Fetch-Site')=='cross-site':
                abort(403)
            origin=request.headers.get('Origin')
            expected=request.host_url.rstrip('/') if app.config['DEMO'] else app.config['PUBLIC_ORIGIN'].rstrip('/')
            if origin and origin!=expected:
                abort(403)
            csrf()
            if request.is_json and not request.path.startswith('/projects/signallab/app') and not isinstance(request.get_json(),dict):
                raise ValueError('Send a JSON object.')
        # Keep bookmarks working; 308 preserves method/body for old API clients.
        match=re.match(r'^(/(?:api/(?:projects|manage/projects)|projects)/)(imperium|ecoanalyzer)(/.*)?$',request.path)
        if match:
            renamed={'imperium':'callscope','ecoanalyzer':'terralens'}[match.group(2)]
            target=match.group(1)+renamed+(match.group(3) or '')
            if request.query_string:
                target+='?'+request.query_string.decode('ascii',errors='replace')
            return redirect(target,code=308)


    @app.after_request
    def after(response):
        if request.method not in ('GET','HEAD','OPTIONS') and getattr(g,'user',None) and not getattr(g,'storage_unavailable',False):
            match=re.search(r'/(?:projects|manage/projects)/([a-z0-9-]+)',request.path)
            slug=match.group(1) if match else 'hub'
            try:
                with store.db() as db:
                    store.audit(db,g.user.get('user_id'),'request.'+request.method,{'slug':slug,'path':request.path,'status':response.status_code})
            except retryable_storage_errors:
                # A secondary request-log outage must not tell clients to retry
                # a mutation that has already committed successfully.
                app.logger.error('Secondary request audit unavailable: %s %s',request.method,request.path)
        response.headers['Cache-Control']='no-store'
        response.headers['X-Content-Type-Options']='nosniff'
        response.headers['Referrer-Policy']='same-origin'
        response.headers['X-Frame-Options']='DENY'
        response.headers['Permissions-Policy']='camera=(), microphone=(), geolocation=()'
        response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' https://www.google.com https://www.gstatic.com https://www.recaptcha.net; frame-src https://www.google.com https://recaptcha.google.com https://www.recaptcha.net; connect-src 'self' https://www.google.com https://recaptchaenterprise.googleapis.com; img-src 'self' data:; style-src 'self' 'unsafe-inline'; font-src 'self'; object-src 'none'; base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
        if request.path.endswith('/imported'):
            response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self' 'unsafe-inline'; frame-src 'self' about:; connect-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'"
        if '/api/media/' in request.path:
            response.headers['Content-Security-Policy']="sandbox; default-src 'none'"
        if not app.config['DEMO']:
            response.headers['Strict-Transport-Security']='max-age=31536000'
        if getattr(g,'new_cookie',None):
            response.set_cookie(app.config['SESSION_COOKIE_NAME'],g.new_cookie,max_age=8*3600,httponly=True,secure=not app.config['DEMO'],samesite='Lax',path='/')
        return response

    @app.errorhandler(HTTPException)
    def http_error(error):
        if request.path.startswith('/api/'):
            return jsonify(error=error.description),error.code
        return render_template('error.html',message=error.description,code=error.code),error.code

    @app.errorhandler(ValueError)
    def bad_input(error):
        return jsonify(error=str(error)),400

    def public_project(row,db):
        p=dict(row)
        p.pop('_rowid',None)
        p['contributors']=json.loads(p['contributors'])
        resolved=[]
        if not hasattr(g,'catalog_collaborators'):
            g.catalog_collaborators={r['id']:r['data'] for r in db.execute('SELECT id,data FROM collaborator_library')}
            g.catalog_assignments=set()
            if g.user and g.user.get('user_id') and not g.user.get('is_admin'):
                g.catalog_assignments={r[0] for r in db.execute('SELECT slug FROM assignments WHERE user_id=?',(g.user['user_id'],))}
        for entry in p['contributors']:
            try: item=json.loads(entry)
            except (ValueError,TypeError): item=None
            if isinstance(item,dict) and item.get('profile_id'):
                saved=g.catalog_collaborators.get(item['profile_id'])
                if saved:
                    item={**json.loads(saved),'profile_id':item['profile_id']};entry=json.dumps(item)
            resolved.append(entry)
        p['contributors']=resolved
        if not p['source_public']:
            p['source_url']=None
        p['can_manage']=bool(g.user and (g.user.get('is_admin') or p['slug'] in g.catalog_assignments))
        return p

    social_login.register(app,store,mode)

    @app.get('/signin')
    def sign_in_page():
        if g.user and g.user.get('user_id'):
            return redirect('/')
        return render_template('signin.html',page='signin')

    @app.get('/privacy')
    def privacy_page():
        return render_template('privacy.html')

    @app.get('/google31c71c6fdf917450.html')
    def google_ownership_file():
        return 'google-site-verification: google31c71c6fdf917450.html',200,{'Content-Type':'text/html; charset=utf-8'}

    @app.get('/api/session')
    def session_info():
        if not g.user:
            if request.headers.get('X-Hub-Session-Refresh')=='1':
                # A late refresh from the pre-login session must never replace
                # the newly rotated authenticated cookie with an anonymous one.
                return jsonify(error='The session changed. Refresh access again.'),409
            g.new_cookie,g.user=store.new_session(mode)
        person=None
        if g.user.get('user_id'):
            with store.db() as db:
                assignments=[r[0] for r in db.execute('SELECT slug FROM assignments WHERE user_id=?',(g.user['user_id'],))]
            person={'id':g.user['user_id'],'email':g.user['email'],'name':g.user['name'],'phone':g.user['phone'],'needs_profile':not bool(g.user['profile_completed']),'is_admin':bool(g.user['is_admin']),'is_owner':g.user['email']==OWNER_EMAIL,'assignments':assignments}
        return jsonify(login_providers=social_login.enabled(app.config),user=person,csrf=g.user['csrf'],demo=app.config['DEMO'],recaptcha={'site_key':app.config['RECAPTCHA_SITE_KEY'],'mode':app.config['RECAPTCHA_MODE']},ai_available=True, ai_server_configured=bool(app.config.get('GROQ_API_KEY') and app.config.get('GROQ_MODEL')))

    @app.get('/api/catalog')
    def catalog():
        with store.db() as db:
            profile=json.loads(db.execute("SELECT value FROM settings WHERE key='profile'").fetchone()[0])
            projects=[public_project(p,db) for p in db.execute("SELECT * FROM projects WHERE state!='hidden' ORDER BY rowid")]
        return jsonify(profile=profile,projects=projects)

    @app.patch('/api/me/profile')
    @login_required
    def save_my_profile():
        data=request.get_json() or {}
        if set(data)-{'name','phone'}:
            raise ValueError('Only your name and optional phone can be updated here.')
        name=data.get('name','');phone=data.get('phone','')
        if not isinstance(name,str) or not name.strip() or len(name.strip())>100:
            raise ValueError('Enter your name, up to 100 characters.')
        if not isinstance(phone,str) or (phone.strip() and (not re.fullmatch(r'[+0-9 () .-]{7,30}',phone.strip()) or not 7<=sum(ch.isdigit() for ch in phone)<=15)):
            raise ValueError('Enter a valid phone number, or leave it blank.')
        with store.db() as db:
            db.execute('UPDATE people SET name=?,phone=?,profile_completed=1 WHERE id=?',(name.strip(),phone.strip(),g.user['user_id']))
            store.audit(db,g.user['user_id'],'profile.completed',{'phone_provided':bool(phone.strip())})
        return jsonify(ok=True,name=name.strip(),phone=phone.strip())

    @app.post('/api/auth/request')
    def request_login():
        return jsonify(identity.issue(g.user,(request.get_json() or {}).get('email'),'login',request.remote_addr,(request.get_json() or {}).get('captcha_token')))

    @app.post('/api/auth/verify')
    def verify_login():
        data=request.get_json() or {}
        uid=identity.verify(g.user,data.get('challenge_id'),data.get('code'),'login')
        g.new_cookie,g.user=store.new_session(mode,uid,g.user['id'])
        return jsonify(ok=True,redirect='/')

    @app.post('/api/auth/logout')
    def logout():
        with groq_lock:
            groq_sessions.pop(g.user["id"],None)
        g.new_cookie,g.user=store.new_session(mode,old_sid=g.user['id'])
        return jsonify(ok=True)

    @app.post('/api/projects/<slug>/request')
    @login_required
    def request_project(slug):
        with store.db() as db:
            p=db.execute("SELECT 1 FROM projects WHERE slug=? AND state='active'",(slug,)).fetchone()
        if not p:
            abort(404)
        store.limit([(f"project-open:{g.user['user_id']}",60,3600)])
        identity.captcha((request.get_json() or {}).get('captcha_token'),request.remote_addr)
        with store.db(immediate=True) as db:
            db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,?)',(g.user['id'],slug,time.time()+1800))
            store.audit(db,g.user['user_id'],'project.open',{'slug':slug,'verification':'captcha'})
        return jsonify(ok=True,redirect=f'/projects/{slug}')

    @app.post('/api/projects/<slug>/verify')
    @login_required
    def verify_project(slug):
        with store.db() as db:
            if not db.execute("SELECT 1 FROM projects WHERE slug=? AND state='active'",(slug,)).fetchone():
                abort(404)
        data=request.get_json() or {}
        identity.verify(g.user,data.get('challenge_id'),data.get('code'),slug)
        return jsonify(ok=True,redirect=f'/projects/{slug}')

    @app.post('/api/projects/<slug>/close')
    @login_required
    def close_project(slug):
        with store.db() as db:
            db.execute('DELETE FROM grants WHERE sid=? AND slug=?',(g.user['id'],slug))
        return jsonify(ok=True)

    @app.get('/')
    @app.get('/hub')
    @app.get('/admin')
    def index():
        if not g.user or not g.user.get('user_id'):
            return redirect('/signin')
        if request.path=='/admin':
            if not g.user or not g.user.get('user_id'):
                return redirect('/hub')
            with store.db() as db:
                assigned=db.execute('SELECT 1 FROM assignments WHERE user_id=?',(g.user['user_id'],)).fetchone()
            if not g.user.get('is_admin') and not assigned:
                return redirect('/hub')
        return render_template('index.html',page=request.path.strip('/') or 'home')

    @app.get('/projects/<slug>')
    @project_required
    def project_page(slug):
        with store.db() as db:
            if db.execute('SELECT 1 FROM github_frontends WHERE slug=?',(slug,)).fetchone():
                return redirect('/projects/'+slug+'/imported')
        if slug=='skillswap' and app.config.get('SKILLSWAP_ORIGIN'):
            return redirect('/projects/skillswap/app/')
        return render_template('project.html',slug=slug)

    @app.get('/api/projects/<slug>')
    @project_required
    def project_data(slug):
        with store.db() as db:
            return jsonify(public_project(db.execute('SELECT * FROM projects WHERE slug=?',(slug,)).fetchone(),db))

    @app.route('/api/projects/<slug>/groq-key',methods=['GET','POST','DELETE'])
    @project_required
    def configure_groq(slug):
        if slug!='callscope':
            abort(404)
        if request.method=='POST':
            data=request.get_json() or {}
            key=str(data.get('api_key','')).strip()
            model=str(data.get('model','openai/gpt-oss-20b'))
            if not key or len(key)>512 or any(ord(c)<33 or ord(c)>126 for c in key):
                raise ValueError('Enter a valid Groq API key.')
            if model not in ('openai/gpt-oss-20b','openai/gpt-oss-120b'):
                raise ValueError('Choose a supported Groq model.')
            with groq_lock:
                groq_sessions[g.user['id']]={'key':key,'model':model,'expires':min(time.time()+3600,g.user['expires'])}
        if request.method=='DELETE':
            with groq_lock:
                groq_sessions.pop(g.user['id'],None)
        saved=groq_session()
        return jsonify(configured=bool(saved),model=saved['model'] if saved else None,expires=saved['expires'] if saved else None)

    @app.post('/api/projects/<slug>/prepare')
    @project_required
    def prepare_transcripts(slug):
        if slug!='callscope':
            abort(404)
        store.limit([(f'prepare:{g.user["user_id"]}',30,600)])
        from projects.imperium import load_conversations
        upload=request.files.get('transcript')
        if not upload:
            raise ValueError('Choose a transcript dataset.')
        calls=load_conversations(upload.read(),upload.filename)
        return jsonify(conversations=[c.model_dump() for c in calls],count=len(calls))

    @app.post('/api/projects/<slug>/analyze')
    @project_required
    def analyze(slug):
        store.limit([(f'analyze:{g.user["user_id"]}:{slug}',20,600)])
        if slug=='terralens':
            from projects.ecoanalyzer import analyze_images
            files=request.files.getlist('images')
            if not files:
                raise ValueError('Choose at least one image.')
            return jsonify(analyze_images([(f.filename,f.read()) for f in files],nir=request.form.get('nir')=='true',band_order=request.form.get('band_order','rgb')))
        if slug=='callscope':
            from projects.imperium import analyze_transcripts
            f=request.files.get('transcript')
            if not f:
                raise ValueError('Choose a transcript file.')
            requested=request.form.get('mode','demo')
            if requested not in ('demo','ai'):
                raise ValueError('Choose keyword or AI analysis.')
            # A supplied key is request-scoped only: never store it in sessions, reports or logs.
            provider_key, provider_model = '', ''
            if requested=='ai':
                if request.form.get('consent')!='true':
                    raise ValueError('Confirm consent before sending this transcript to Groq.')
                source=request.form.get('key_source','server')
                if source not in ('personal','server','session'):
                    raise ValueError('Choose your own key or the configured server key.')
                if source=='personal':
                    provider_key=request.form.get('groq_api_key','').strip()
                    provider_model=request.form.get('groq_model','openai/gpt-oss-20b').strip()
                    if not provider_key or len(provider_key)>512 or any(ord(c)<33 or ord(c)>126 for c in provider_key):
                        raise ValueError('Enter a valid Groq API key in the password field.')
                elif source=='session':
                    saved=groq_session()
                    if not saved:
                        raise ValueError('Configure your Groq key again: this session key has expired or was cleared.')
                    provider_key,provider_model=saved['key'],saved['model']
                else:
                    provider_key=app.config.get('GROQ_API_KEY','')
                    provider_model=app.config.get('GROQ_MODEL','')
                if not provider_key or not provider_model:
                    raise ValueError('No server AI key is configured. Choose Use my own Groq key.')
                if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._/-]{0,127}',provider_model):
                    raise ValueError('Enter a valid Groq model ID.')
            data=f.read()
            # Bound synchronous work on a small host. Nothing is silently truncated.
            from projects.imperium import load_conversations
            calls=load_conversations(data,f.filename)
            if len(calls)>10:
                raise ValueError('Load this dataset into the conversation queue, then analyze a selected conversation.')
            result=analyze_transcripts(data,f.filename,mode=requested,api_key=provider_key,model=provider_model,criteria_json=request.form.get('criteria') or None,confirm_complete=request.form.get('complete')=='true')
            ids=[]
            with store.db() as db:
                for report in result['reports']:
                    rid=secrets.token_urlsafe(18)
                    title=str(report.get('conversation_id') or f.filename)[:200]
                    db.execute('INSERT INTO reports VALUES(?,?,?,?,?,?)',(rid,g.user['user_id'],slug,title,json.dumps(report),time.time()))
                    ids.append(rid)
            result['report_ids']=ids
            return jsonify(result)
        abort(404)

    @app.get('/api/projects/<slug>/criteria')
    @project_required
    def criteria(slug):
        if slug!='callscope':
            abort(404)
        from projects.imperium import default_criteria
        return jsonify(criteria=[c.model_dump() for c in default_criteria()])

    @app.get('/api/projects/<slug>/reports')
    @project_required
    def reports(slug):
        with store.db() as db:
            items=[dict(r) for r in db.execute('SELECT id,title,created FROM reports WHERE user_id=? AND slug=? ORDER BY created DESC LIMIT 100',(g.user['user_id'],slug))]
        return jsonify(reports=items)

    @app.route('/api/projects/<slug>/reports/<rid>',methods=['GET','PATCH','DELETE'])
    @project_required
    def report(slug,rid):
        with store.db(immediate=request.method!='GET') as db:
            row=db.execute('SELECT * FROM reports WHERE id=? AND user_id=? AND slug=?',(rid,g.user['user_id'],slug)).fetchone()
            if not row:
                abort(404)
            data=json.loads(row['data'])
            if request.method=='PATCH':
                from projects.imperium import set_review, mark_review
                change=request.get_json() or {}
                if 'finding_id' in change:
                    set_review(data,change['finding_id'],change.get('decision'),change.get('notes',''))
                else:
                    mark_review(data,change.get('status'),change.get('notes',''))
                db.execute('UPDATE reports SET data=? WHERE id=?',(json.dumps(data),rid))
            if request.method=='DELETE':
                db.execute('DELETE FROM reports WHERE id=?',(rid,))
                return jsonify(ok=True)
        if request.args.get('format')=='csv':
            from projects.imperium import report_csv
            response=make_response(report_csv(data))
            response.headers['Content-Type']='text/csv; charset=utf-8'
            response.headers['Content-Disposition']='attachment; filename=callscope-review.csv'
            return response
        return jsonify(data)

    @app.get('/api/manage')
    @login_required
    def manage():
        with store.db() as db:
            projects=[public_project(p,db) for p in db.execute('SELECT * FROM projects ORDER BY rowid')]
            projects=[p for p in projects if p['can_manage']]
            if not g.user['is_admin'] and not projects:
                abort(403)
            people=[]
            audit=[]
            if g.user['is_admin']:
                for p in db.execute('SELECT * FROM people ORDER BY id'):
                    item=dict(p)
                    item['assignments']=[r[0] for r in db.execute('SELECT slug FROM assignments WHERE user_id=?',(p['id'],))]
                    item['is_owner']=p['email']==OWNER_EMAIL
                    people.append(item)
                audit=[dict(a) for a in db.execute('SELECT a.at,a.action,a.details,p.email FROM audit a LEFT JOIN people p ON p.id=a.actor ORDER BY a.id DESC LIMIT 30')]
        return jsonify(projects=projects,people=people,audit=audit)

    @app.get('/api/manage/collaborators')
    @login_required
    def list_collaborators():
        with store.db() as db:
            if not g.user['is_admin'] and not any(store.can_manage(g.user,p[0]) for p in db.execute('SELECT slug FROM projects')): abort(403)
            return jsonify(profiles=[dict(json.loads(r['data']),profile_id=r['id']) for r in db.execute('SELECT * FROM collaborator_library ORDER BY id DESC')],can_edit=bool(g.user['is_admin']))

    @app.post('/api/manage/collaborators')
    @app.patch('/api/manage/collaborators/<int:profile_id>')
    @admin_required
    def save_collaborator(profile_id=None):
        p=request.get_json() or {}
        if set(p)-{'name','email','github','linkedin','photo'} or any(not isinstance(v,str) for v in p.values()): raise ValueError('Invalid profile fields.')
        p={k:p.get(k,'').strip() for k in ('name','email','github','linkedin','photo')}
        if not 1<=len(p['name'])<=100: raise ValueError('Add a name up to 100 characters.')
        if p['email'] and (len(p['email'])>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',p['email'])): raise ValueError('Add a valid public email.')
        for field,hosts in [('github',{'github.com'}),('linkedin',{'linkedin.com','www.linkedin.com'})]:
            if p[field]:
                url=urlparse(p[field])
                if url.scheme!='https' or url.hostname not in hosts or url.username or url.password or len(p[field])>254: raise ValueError('Use a valid '+field+' URL.')
        if p['photo'] and not re.fullmatch(r'/assets/collaborators/[a-f0-9]{32}\.png',p['photo']): raise ValueError('Upload a portrait first.')
        with store.db(immediate=True) as db:
            if profile_id is None:
                profile_id=db.execute('INSERT INTO collaborator_library(data) VALUES(?)',(json.dumps(p),)).lastrowid
            else:
                if not db.execute('SELECT 1 FROM collaborator_library WHERE id=?',(profile_id,)).fetchone(): abort(404)
                db.execute('UPDATE collaborator_library SET data=? WHERE id=?',(json.dumps(p),profile_id))
            store.audit(db,g.user['user_id'],'collaborator.saved',{'profile_id':profile_id})
        return jsonify(**p,profile_id=profile_id)

    @app.post('/api/manage/collaborators/portrait',defaults={'slug':None})
    @app.post('/api/manage/projects/<slug>/portrait')
    @login_required
    def collaborator_portrait(slug):
        if (slug is None and not g.user['is_admin']) or (slug is not None and not store.can_manage(g.user,slug)): abort(403)
        from PIL import Image, ImageOps
        upload=request.files.get('image')
        if not upload: raise ValueError('Choose a PNG or JPEG portrait.')
        raw=upload.read(5*1024*1024+1)
        if len(raw)>5*1024*1024: raise ValueError('Use a photo up to 5 MB.')
        try:
            with Image.open(io.BytesIO(raw)) as source:
                if source.format not in ('PNG','JPEG') or source.width*source.height>20000000:
                    raise ValueError('Use a PNG/JPEG up to 20 megapixels.')
                photo=ImageOps.exif_transpose(source).convert('RGB')
                photo.thumbnail((1200,1200))
        except (OSError,Image.DecompressionBombError):
            raise ValueError('This photo could not be decoded.') from None
        folder=Path(app.config['DATA_DIR'])/'collaborator-portraits';folder.mkdir(parents=True,exist_ok=True)
        filename=secrets.token_hex(16)+'.png';photo.save(folder/filename)
        return jsonify(photo='/assets/collaborators/'+filename)

    @app.get('/assets/collaborators/<filename>')
    def collaborator_image(filename):
        from flask import send_file
        if not re.fullmatch(r'[a-f0-9]{32}\.png',filename): abort(404)
        path=Path(app.config['DATA_DIR'])/'collaborator-portraits'/filename
        if not path.is_file(): abort(404)
        return send_file(path,mimetype='image/png',max_age=86400)

    @app.patch('/api/manage/projects/<slug>')
    @login_required
    def manage_project(slug):
        if not store.can_manage(g.user,slug):
            abort(403)
        data=request.get_json() or {}
        allowed={'title','description','completion_date','contributors'}
        if g.user['is_admin']:
            allowed|={'source_url','source_public','state','category'}
        if set(data)-allowed:
            abort(403,description='You cannot change these project settings.')
        with store.db(immediate=True) as db:
            old=db.execute('SELECT * FROM projects WHERE slug=?',(slug,)).fetchone()
            if not old:
                abort(404)
            updates=dict(old)
            updates.update(data)
            for key,maximum in [('title',80),('description',3000),('category',80)]:
                if not isinstance(updates[key],str) or not updates[key].strip() or len(updates[key])>maximum:
                    raise ValueError(f'Provide a valid {key} (up to {maximum} characters).')
            completed=updates['completion_date'] or None
            if completed:
                try:
                    actual=date.fromisoformat(completed)
                except (TypeError,ValueError):
                    raise ValueError('Completion date must be an actual YYYY-MM-DD date.') from None
                if actual>date.today():
                    raise ValueError('Completion date cannot be in the future.')
            contributors=data.get('contributors',json.loads(old['contributors']))
            if not isinstance(contributors,list) or len(contributors)>30 or any(not isinstance(x,str) or not x.strip() or len(x)>1800 for x in contributors):
                raise ValueError('Add up to 30 contributor names.')
            for entry in contributors:
                if not entry.lstrip().startswith('{'): continue
                try: profile=json.loads(entry)
                except (TypeError,ValueError): raise ValueError('Invalid collaborator profile.') from None
                if not isinstance(profile,dict) or set(profile)-{'name','email','github','linkedin','photo','profile_id'}:
                    raise ValueError('Invalid collaborator profile fields.')
                if profile.get('profile_id'):
                    if not isinstance(profile['profile_id'],int) or not db.execute('SELECT 1 FROM collaborator_library WHERE id=?',(profile['profile_id'],)).fetchone(): raise ValueError('Choose a saved collaborator.')
                if any(not isinstance(v,str) for k,v in profile.items() if k!='profile_id') or not profile.get('name','').strip() or len(profile['name'])>100:
                    raise ValueError('Add a valid collaborator name.')
                for field,hosts in [('github',{'github.com'}),('linkedin',{'linkedin.com','www.linkedin.com'})]:
                    value=profile.get(field,'')
                    if value:
                        url=urlparse(value)
                        if url.scheme!='https' or url.hostname not in hosts or url.username or url.password or len(value)>254:
                            raise ValueError('Use a valid HTTPS '+field+' profile URL.')
                if profile.get('email') and (len(profile['email'])>254 or not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',profile['email'])):
                    raise ValueError('Add a valid public email.')
                if profile.get('photo') and not re.fullmatch(r'/assets/collaborators/[a-f0-9]{32}\.png',profile['photo']):
                    raise ValueError('Upload a collaborator portrait first.')
            imported=db.execute('SELECT 1 FROM github_frontends WHERE slug=?',(slug,)).fetchone()
            if updates['state'] not in ('active','hidden','coming_soon') or (slug not in ('terralens','callscope','signallab','skillswap') and not imported and updates['state']=='active'):
                raise ValueError('Choose a valid project status.')
            source=updates['source_url'] or None
            if source and not re.fullmatch(r'https://github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+/?',source):
                raise ValueError('Source must be a GitHub repository URL.')
            # A source is displayed only when a global admin confirms public visibility.
            public=bool(updates['source_public'] and source)
            db.execute('UPDATE projects SET title=?,description=?,category=?,completion_date=?,contributors=?,source_url=?,source_public=?,state=? WHERE slug=?',(updates['title'].strip(),updates['description'].strip(),updates['category'].strip(),completed,json.dumps(contributors),source,int(public),updates['state'],slug))
            store.audit(db,g.user['user_id'],'project.updated',{'slug':slug,'fields':list(data)})
        return jsonify(ok=True)

    @app.post('/api/manage/projects')
    @admin_required
    def add_project():
        data=request.get_json() or {}
        slug=str(data.get('slug','')).strip().lower()
        title=str(data.get('title','')).strip()
        description=str(data.get('description','')).strip()
        if not re.fullmatch(r'[a-z][a-z0-9-]{1,39}',slug) or not 1<=len(title)<=80 or not 1<=len(description)<=3000:
            raise ValueError('Add a short slug, title, and description.')
        with store.db(immediate=True) as db:
            if db.execute('SELECT 1 FROM projects WHERE slug=?',(slug,)).fetchone():
                raise ValueError('That project slug already exists.')
            db.execute("INSERT INTO projects(slug,title,description,category,state) VALUES(?,?,?,'On the horizon','coming_soon')",(slug,title,description))
            store.audit(db,g.user['user_id'],'project.added',{'slug':slug})
        return jsonify(ok=True)

    @app.post('/api/manage/people')
    @admin_required
    def add_person():
        data=request.get_json() or {}
        email=normalize_email(data.get('email'))
        name=str(data.get('name','')).strip()[:100]
        with store.db(immediate=True) as db:
            db.execute('INSERT OR IGNORE INTO people(email,name) VALUES(?,?)',(email,name))
            store.audit(db,g.user['user_id'],'person.added',{'email':email})
        return jsonify(ok=True)

    @app.patch('/api/manage/people/<int:uid>')
    @admin_required
    def edit_person(uid):
        data=request.get_json() or {}
        if set(data)-{'name','is_admin','disabled','assignments'}:
            raise ValueError('Unknown person setting.')
        with store.db(immediate=True) as db:
            person=db.execute('SELECT * FROM people WHERE id=?',(uid,)).fetchone()
            if not person:
                abort(404)
            if person['email']==OWNER_EMAIL and (data.get('disabled') or data.get('is_admin') is False):
                raise ValueError('The owner account cannot be disabled or demoted.')
            name=data.get('name',person['name'])
            if not isinstance(name,str) or len(name)>100:
                raise ValueError('Name must be 100 characters or fewer.')
            for flag in ('is_admin','disabled'):
                if flag in data and type(data[flag]) is not bool:
                    raise ValueError(f'{flag} must be true or false.')
            if 'assignments' in data:
                assignments=data['assignments']
                valid={r[0] for r in db.execute('SELECT slug FROM projects')}
                if not isinstance(assignments,list) or any(not isinstance(s,str) or s not in valid for s in assignments):
                    raise ValueError('Choose valid assigned projects.')
                db.execute('DELETE FROM assignments WHERE user_id=?',(uid,))
                db.executemany('INSERT OR IGNORE INTO assignments VALUES(?,?)',[(uid,s) for s in assignments])
            db.execute('UPDATE people SET name=?,is_admin=?,disabled=? WHERE id=?',(name,int(data.get('is_admin',person['is_admin'])),int(data.get('disabled',person['disabled'])),uid))
            # All role changes take effect immediately on the next request; disabled users lose sessions too.
            if data.get('disabled'):
                db.execute('DELETE FROM grants WHERE sid IN (SELECT id FROM sessions WHERE user_id=?)',(uid,))
                db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            store.audit(db,g.user['user_id'],'person.updated',{'email':person['email'],'changes':data})
        return jsonify(ok=True)

    @app.patch('/api/manage/profile')
    @admin_required
    def edit_profile():
        data=request.get_json() or {}
        if set(data)-{'name','bio','github'}:
            raise ValueError('Unknown profile setting.')
        if not isinstance(data.get('name'),str) or not 1<=len(data['name'])<=100 or not isinstance(data.get('bio'),str) or len(data['bio'])>1500:
            raise ValueError('Add a name and a bio of up to 1,500 characters.')
        if data.get('github') and not re.fullmatch(r'https://github\.com/[A-Za-z0-9-]+/?',data['github']):
            raise ValueError('Use a GitHub profile URL.')
        with store.db() as db:
            db.execute("UPDATE settings SET value=? WHERE key='profile'",(json.dumps(data),))
            store.audit(db,g.user['user_id'],'profile.updated',{})
        return jsonify(ok=True)

    @app.post('/api/manage/people/<int:uid>/revoke')
    @admin_required
    def revoke_sessions(uid):
        with store.db(immediate=True) as db:
            person=db.execute('SELECT email FROM people WHERE id=?',(uid,)).fetchone()
            if not person:
                abort(404)
            db.execute('DELETE FROM grants WHERE sid IN (SELECT id FROM sessions WHERE user_id=?)',(uid,))
            db.execute('DELETE FROM sessions WHERE user_id=?',(uid,))
            db.execute('UPDATE challenges SET used=1 WHERE email=?',(person['email'],))
            store.audit(db,g.user['user_id'],'sessions.revoked',{'email':person['email']})
        return jsonify(ok=True)

    from projects.github_import import install_github
    from projects.admin_tools import install_admin_tools
    install_github(app,store,admin_required,project_required)
    install_admin_tools(app,store,login_required)
    from projects.skillswap_gateway import install_skillswap
    install_skillswap(app,store,project_required)

    # Dispatch SignalLab only after validating the very same session and grant.
    if app.config['ENABLE_SIGNALLAB']:
        from projects.signallab_adapter import create_signallab_app
        legacy=create_signallab_app(Path(app.config['DATA_DIR'])/'signallab.sqlite3',Path(app.config['DATA_DIR'])/'models',app.config['SECRET_KEY'].encode(),demo_mode=app.config['DEMO'],trusted_hosts=app.config['TRUSTED_HOSTS'])
        original_wsgi=app.wsgi_app
        prefix='/projects/signallab/app'
        def dispatch(environ,start_response):
            path=environ.get('PATH_INFO','')
            if path==prefix or path.startswith(prefix+'/'):
                with app.request_context(environ):
                    # before_request enforces trusted host, loopback and CSRF before delegation.
                    try:
                        request.host
                        before()
                        if not store.granted(g.user,'signallab'):
                            response=jsonify(error='Open SignalLab from the hub and verify your email.')
                            response.status_code=403
                            return after(response)(environ,start_response)
                        who=g.user
                        environ['hub.user']={'id':who['user_id'],'email':who['email'],'name':who['name'],'is_admin':bool(who['is_admin']),'can_manage':store.can_manage(who,'signallab')}
                        environ['hub.csrf']=who['csrf']
                        environ['hub.verified_with']=mode
                        environ['SCRIPT_NAME']=environ.get('SCRIPT_NAME','')+prefix
                        environ['PATH_INFO']=path[len(prefix):] or '/'
                    except HTTPException as exc:
                        return exc(environ,start_response)
                return legacy(environ,start_response)
            return original_wsgi(environ,start_response)
        app.wsgi_app=dispatch
    return app


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--demo',action='store_true',help='Isolated loopback preview with visible test codes; never deploy this mode.')
    parser.add_argument('--port',type=int,default=8787)
    args=parser.parse_args()
    if not args.demo:
        from runtime_env import load_private_environment
        load_private_environment()
    application=create_app({'DEMO':args.demo})
    from waitress import serve
    print(f"Project Hub {'LOCAL PREVIEW' if args.demo else 'EMAIL MODE'}: http://127.0.0.1:{args.port}",flush=True)
    serve(application,host='127.0.0.1',port=args.port,threads=4)


