"""Hub-owned public repository imports. Never installs or runs repository code on server."""
import base64
import json
import re
import secrets
import time
from html.parser import HTMLParser
from urllib.parse import quote, urlencode
import requests
from flask import abort, g, jsonify, redirect, render_template, request
from .project_installer import install_project_installer

class FrontendCheck(HTMLParser):
    def handle_starttag(self, tag, attrs):
        attrs=dict(attrs)
        if tag in ('iframe','object','embed','base') or (tag=='meta' and attrs.get('http-equiv','').lower()=='refresh'):
            raise ValueError('Frontend must be self-contained: embedded sites and redirects are unsupported.')
        for key in ('src','href','srcset','action'):
            value=attrs.get(key,'')
            if value and not value.startswith(('#','data:')):
                raise ValueError('Bundle frontend into one HTML file with inline JS/CSS and embedded images. External or relative assets are unsupported.')

def validate_manifest(m):
    if not isinstance(m,dict) or m.get('version')!=1 or m.get('runtime')!='static' or m.get('auth')!='punithhub' or m.get('database')!={'engine':'managed-json'}:
        raise ValueError('Direct launch requires version 1, runtime static, auth punithhub and database {"engine":"managed-json"}. Node/Python servers need a separate deployment integration.')
    if not re.fullmatch(r'[a-z][a-z0-9-]{2,39}',str(m.get('slug',''))):raise ValueError('Invalid URL name.')
    if m['slug'] in {'skillswap','callscope','terralens','signallab','next','imperium','ecoanalyzer'}: raise ValueError('This URL is reserved for a built-in project. Choose another slug.')
    for field,lo,hi in [('title',2,80),('description',15,300)]:
        if not isinstance(m.get(field),str) or not lo<=len(m[field])<=hi:raise ValueError('Invalid '+field)
    if not isinstance(m.get('frontend'),dict): raise ValueError('Frontend must specify an HTML entry path.')
    entry=m['frontend'].get('entry','')
    if not isinstance(entry,str) or not re.fullmatch(r'[a-zA-Z0-9_-]+(?:/[a-zA-Z0-9_-]+)*\.html',entry):raise ValueError('Use a repository-relative HTML entry path.')
    return m

def gh(path, token=None):
    headers={'Accept':'application/vnd.github+json','X-GitHub-Api-Version':'2022-11-28'}
    if token:headers['Authorization']='Bearer '+token
    try:
        r=requests.get('https://api.github.com'+path,headers=headers,timeout=20,allow_redirects=False)
        if r.status_code!=200:raise ValueError('GitHub could not read this repository/file. Check public visibility, path, connection, or API rate limit.')
        return r.json()
    except requests.RequestException:raise ValueError('GitHub is unavailable; your existing project was preserved.') from None

def file_at(repo,path,sha,token):
    f=gh('/repos/'+repo+'/contents/'+quote(path,safe='/')+'?ref='+sha,token)
    if f.get('type')!='file' or f.get('encoding')!='base64' or f.get('size',0)>900000:raise ValueError('Each imported file must be a regular file smaller than 900 KB.')
    return base64.b64decode(f['content']).decode('utf-8')

def install_github(app,store,admin_required,project_required):
    connections={}; states={}
    with store.db() as db:
        db.executescript('''CREATE TABLE IF NOT EXISTS github_frontends(slug TEXT PRIMARY KEY,repo TEXT NOT NULL,sha TEXT NOT NULL,html TEXT NOT NULL,updated REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS project_documents(slug TEXT NOT NULL,user_id INTEGER NOT NULL,data TEXT NOT NULL,updated REAL NOT NULL,PRIMARY KEY(slug,user_id));''')
    def account():
        with store.db() as db:profile=json.loads(db.execute("SELECT value FROM settings WHERE key='profile'").fetchone()[0])
        return profile.get('github','https://github.com/Punith-0').rstrip('/').split('/')[-1]
    def connection():
        for sid in list(connections):
            if connections[sid]['expires']<time.time():connections.pop(sid,None)
        return connections.get(g.user['id'],{})
    @app.get('/api/manage/github/status')
    @admin_required
    def status():
        with store.db() as db:imports=[dict(r) for r in db.execute('SELECT slug,repo,sha,updated FROM github_frontends')]
        return jsonify(login=connection().get('login'),account=account(),configured=bool(app.config.get('GITHUB_CLIENT_ID') and app.config.get('GITHUB_CLIENT_SECRET')),ai_configured=bool(app.config.get('GROQ_API_KEY') and app.config.get('GROQ_MODEL')),imports=imports)
    @app.post('/api/manage/github/connect')
    @admin_required
    def connect():
        if not app.config.get('GITHUB_CLIENT_ID') or not app.config.get('GITHUB_CLIENT_SECRET'):raise ValueError('Set GITHUB_CLIENT_ID and GITHUB_CLIENT_SECRET in the private hub environment. Public repository import works without OAuth.')
        for k in list(states):
            if states[k]['expires']<time.time():states.pop(k,None)
        state=secrets.token_urlsafe(32);states[state]={'sid':g.user['id'],'expires':time.time()+600}
        callback=(app.config.get('PUBLIC_ORIGIN') or request.host_url.rstrip('/'))+'/api/manage/github/callback'
        return jsonify(url='https://github.com/login/oauth/authorize?'+urlencode({'client_id':app.config['GITHUB_CLIENT_ID'],'redirect_uri':callback,'state':state,'scope':'read:user'}))
    @app.get('/api/manage/github/callback')
    @admin_required
    def callback():
        state=states.pop(request.args.get('state'),None)
        if not state or state['sid']!=g.user['id'] or state['expires']<time.time():abort(403)
        uri=(app.config.get('PUBLIC_ORIGIN') or request.host_url.rstrip('/'))+'/api/manage/github/callback'
        r=requests.post('https://github.com/login/oauth/access_token',json={'client_id':app.config['GITHUB_CLIENT_ID'],'client_secret':app.config['GITHUB_CLIENT_SECRET'],'code':request.args.get('code'),'redirect_uri':uri},headers={'Accept':'application/json'},timeout=20,allow_redirects=False)
        token=r.json().get('access_token')
        if not token:raise ValueError('GitHub authorization failed.')
        who=gh('/user',token)
        connections[g.user['id']]={'token':token,'login':who['login'],'expires':min(g.user['expires'],time.time()+3600)}
        return redirect('/admin?github=1')
    @app.delete('/api/manage/github/connection')
    @admin_required
    def disconnect():
        connections.pop(g.user['id'],None);return jsonify(ok=True)
    @app.get('/api/manage/github/repos')
    @admin_required
    def repos():
        c=connection();owner=c.get('login') or account();page=max(1,min(100,int(request.args.get('page','1'))))
        items=gh('/users/'+quote(owner,safe='')+'/repos?type=owner&sort=updated&per_page=30&page='+str(page),c.get('token'))
        return jsonify([{'name':r['full_name'],'description':r['description']} for r in items if not r['private']])
    @app.post('/api/manage/github/import')
    @admin_required
    def import_repo():
        repo=str((request.get_json() or {}).get('repo','')).strip().removeprefix('https://github.com/').rstrip('/')
        if not re.fullmatch(r'[\w.-]+/[\w.-]+',repo):raise ValueError('Use owner/repository or a GitHub repository URL.')
        c=connection();owner=c.get('login') or account();token=c.get('token')
        if repo.split('/')[0].lower()!=owner.lower():raise ValueError('Choose a repository owned by '+owner+'.')
        meta=gh('/repos/'+repo,token)
        if meta.get('private'):raise ValueError('Only public repositories are supported.')
        commit=gh('/repos/'+repo+'/commits/'+quote(meta['default_branch'],safe=''),token);sha=commit['sha']
        if not re.fullmatch('[0-9a-f]{40}',sha):raise ValueError('Invalid GitHub revision.')
        try:m=validate_manifest(json.loads(file_at(repo,'punithhub.json',sha,token)))
        except (json.JSONDecodeError,UnicodeDecodeError):raise ValueError('Invalid UTF-8 manifest.') from None
        html=file_at(repo,m['frontend']['entry'],sha,token)
        if '<html' not in html.lower() or '<script' not in html.lower() and '<body' not in html.lower():raise ValueError('Provide a complete HTML frontend.')
        FrontendCheck().feed(html)
        if re.search(r'@import|url\(\s*[\'"]?(?!data:|#)[^\s\)]+',html,re.I):raise ValueError('Inline styles must embed images/fonts; external CSS resources are unsupported.')
        with store.db(immediate=True) as db:
            old=db.execute('SELECT repo FROM github_frontends WHERE slug=?',(m['slug'],)).fetchone()
            existing=db.execute('SELECT slug FROM projects WHERE slug=?',(m['slug'],)).fetchone()
            if existing and (not old or old['repo'].lower()!=repo.lower()):raise ValueError('This URL belongs to another project. Change the manifest slug.')
            db.execute("INSERT INTO projects(slug,title,description,category,source_url,source_public,state) VALUES(?,?,?,'GitHub project',?,1,'active') ON CONFLICT(slug) DO UPDATE SET title=excluded.title,description=excluded.description,state='active'",(m['slug'],m['title'],m['description'],'https://github.com/'+repo))
            db.execute('INSERT INTO github_frontends VALUES(?,?,?,?,?) ON CONFLICT(slug) DO UPDATE SET sha=excluded.sha,html=excluded.html,updated=excluded.updated',(m['slug'],repo,sha,html,time.time()))
            store.audit(db,g.user['user_id'],'github.published',{'slug':m['slug'],'repo':repo,'sha':sha})
        return jsonify(ok=True,slug=m['slug'],sha=sha,message='Frontend published. The hub supplies OTP access and private per-user JSON storage. Re-import after pushing changes to sync.')
    @app.get('/projects/<slug>/imported')
    @project_required
    def frontend(slug):
        with store.db() as db:p=db.execute('SELECT p.title,f.html FROM github_frontends f JOIN projects p ON p.slug=f.slug WHERE f.slug=?',(slug,)).fetchone()
        if not p:abort(404)
        return render_template('imported.html',slug=slug,title=p['title'])
    @app.get('/api/projects/<slug>/frontend')
    @project_required
    def frontend_content(slug):
        with store.db() as db:p=db.execute('SELECT html FROM github_frontends WHERE slug=?',(slug,)).fetchone()
        if not p:abort(404)
        return jsonify(html=p['html'])
    @app.route('/api/projects/<slug>/document',methods=['GET','PUT'])
    @project_required
    def document(slug):
        with store.db() as db:
            if not db.execute('SELECT 1 FROM github_frontends WHERE slug=?',(slug,)).fetchone():abort(404)
            if request.method=='PUT':
                value=request.get_json();encoded=json.dumps(value)
                if len(encoded.encode())>65536:raise ValueError('Project storage limit is 64 KB per member.')
                db.execute('INSERT INTO project_documents VALUES(?,?,?,?) ON CONFLICT(slug,user_id) DO UPDATE SET data=excluded.data,updated=excluded.updated',(slug,g.user['user_id'],encoded,time.time()))
                return jsonify(ok=True)
            record=db.execute('SELECT data FROM project_documents WHERE slug=? AND user_id=?',(slug,g.user['user_id'])).fetchone()
            return jsonify(json.loads(record['data']) if record else {})

    install_project_installer(app,store,admin_required,account,connection,lambda path,token=None: gh(path,token),validate_manifest)
