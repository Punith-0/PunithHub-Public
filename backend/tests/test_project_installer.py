import base64
import json
import pytest
from test_hub_routes import hub, user, grant
from security import OWNER_EMAIL
from projects import github_import as importer
from projects import project_installer as installer
from projects.frontend_bundle import bundle_frontend


@pytest.fixture
def repository(monkeypatch):
    state={'sha':'a'*40,'files':{
        'dist/index.html':b'<!doctype html><html><head><link rel="stylesheet" href="/assets/app.css"></head><body><h1>Real project</h1><img src="/assets/logo.svg"><script type="module" src="/assets/app.js"></script></body></html>',
        'dist/assets/app.css':b'body { color: white; background: #123; }',
        'dist/assets/app.js':b'document.querySelector("h1").textContent="Working frontend";',
        'dist/assets/logo.svg':b'<svg xmlns="http://www.w3.org/2000/svg"></svg>',
        'README.md':b'An example notebook with saved notes.',
        'package.json':b'{"dependencies":{"react":"19"},"devDependencies":{"vite":"7"}}'}}
    def gh(path,token=None):
        if '/commits/' in path:return {'sha':state['sha']}
        if '/git/trees/' in path:return {'tree':[{'path':p,'type':'blob','mode':'100644'} for p in state['files']]}
        if '/contents/' in path:
            name=path.split('/contents/')[1].split('?')[0]
            assert path.endswith('?ref='+state['sha'])
            data=state['files'][name]
            return {'type':'file','encoding':'base64','size':len(data),'content':base64.b64encode(data).decode()}
        return {'default_branch':'main','private':False,'description':'My interactive notebook application.'}
    monkeypatch.setattr(importer,'gh',gh)
    return state


def inspect(c,h):
    r=c.post('/api/manage/github/inspect',json={'repo':'Punith-0/notebook'},headers=h)
    assert r.status_code==200,r.get_json()
    return r.get_json()


def publish(c,h,d):
    return c.post('/api/manage/github/publish',json={'draft_id':d['draft_id'],'reviewed':True},headers=h)


def test_inspect_publish_update_rollback_and_storage(hub,repository):
    c,h,_=user(hub,OWNER_EMAIL);d=inspect(c,h)
    assert d['ready'] and d['stack']==['react','vite']
    assert len(d['files'])==4 and 'data:image/svg+xml;base64,' in d['html']
    assert '/assets/app.js' not in d['html'] and 'Working frontend' in d['html']
    assert not any(p['slug']=='notebook' for p in c.get('/api/catalog').get_json()['projects'])
    assert publish(c,h,d).status_code==200
    assert publish(c,h,d).status_code==400
    grant(c,h,'notebook')
    c.put('/api/projects/notebook/document',json={'note':'keep me'},headers=h)
    repository['sha']='b'*40
    repository['files']['dist/assets/app.js']=b'document.querySelector("h1").textContent="Updated frontend";'
    assert publish(c,h,inspect(c,h)).status_code==200
    assert 'Updated frontend' in c.get('/api/projects/notebook/frontend').get_json()['html']
    versions=c.get('/api/manage/github/versions/notebook').get_json()['versions']
    assert versions[0]['sha']=='a'*40
    r=c.post('/api/manage/github/rollback/notebook',json={'version_id':versions[0]['id']},headers=h)
    assert r.status_code==200
    assert 'Working frontend' in c.get('/api/projects/notebook/frontend').get_json()['html']
    assert c.get('/api/projects/notebook/document').get_json()=={'note':'keep me'}


def test_failed_update_preserves_app_and_draft_permissions(hub,repository):
    c,h,_=user(hub,OWNER_EMAIL);d=inspect(c,h);assert publish(c,h,d).status_code==200
    repository['files']['dist/assets/app.js']=b'import {x} from "./chunk.js";'
    d=inspect(c,h);assert not d['ready']
    assert publish(c,h,d).status_code==400
    grant(c,h,'notebook');assert 'Working frontend' in c.get('/api/projects/notebook/frontend').get_json()['html']
    other,oh,_=user(hub,'not-admin@tests.invalid')
    for path,body in [('inspect',{'repo':'Punith-0/notebook'}),('publish',{'draft_id':d['draft_id'],'reviewed':True}),('generate',{'draft_id':d['draft_id']})]:
        assert other.post('/api/manage/github/'+path,json=body,headers=oh).status_code==403
    assert other.get('/api/manage/github/versions/notebook').status_code==403


def test_stale_preview_does_not_overwrite_newer_version(hub,repository):
    c,h,_=user(hub,OWNER_EMAIL);assert publish(c,h,inspect(c,h)).status_code==200
    d=inspect(c,h)
    # Simulate an administrator publishing another revision after inspection.
    import sqlite3
    with hub.extensions['hub_store'].db() as db:
        db.execute("UPDATE github_frontends SET sha=? WHERE slug='notebook'",('c'*40,))
    r=publish(c,h,d)
    assert r.status_code==400 and 'changed after inspection' in r.get_json()['error']
    with hub.extensions['hub_store'].db() as db:
        assert db.execute("SELECT sha FROM github_frontends WHERE slug='notebook'").fetchone()[0]=='c'*40


def test_ai_missing_frontend_and_secret_never_persisted(hub,repository,monkeypatch):
    repository['files']={'README.md':b'A personal task manager.','server.js':b'backend'}
    c,h,_=user(hub,OWNER_EMAIL);d=inspect(c,h);assert not d['ready']
    calls=[]
    class Response:
        status_code=200
        def json(self):return {'choices':[{'finish_reason':'stop','message':{'content':'<!doctype html><html><body><h1>Task manager</h1><button>Save task</button></body></html>'}}]}
    def post(url,**kwargs):calls.append(kwargs);return Response()
    monkeypatch.setattr(installer.requests,'post',post)
    payload={'draft_id':d['draft_id'],'prompt':'Build a task manager with saved tasks','context':'User reviewed documentation only','api_key':'gsk_private_test_value','model':'test-model','consent':True}
    r=c.post('/api/manage/github/generate',json=payload,headers=h)
    assert r.status_code==200,r.get_json()
    generated=r.get_json();assert generated['ready'] and generated['generated']
    assert 'gsk_' not in r.get_data(as_text=True)
    assert calls[0]['headers']['Authorization']=='Bearer gsk_private_test_value'
    assert 'User reviewed documentation only' in calls[0]['json']['messages'][1]['content']
    assert 'server.js' not in calls[0]['json']['messages'][1]['content']
    assert publish(c,h,generated).status_code==200
    from pathlib import Path
    for p in Path(hub.config['DATA_DIR']).glob('*.sqlite*'):
        assert b'gsk_private_test_value' not in p.read_bytes()


def test_ai_requires_consent_and_preserves_draft_on_failure(hub,repository,monkeypatch):
    c,h,_=user(hub,OWNER_EMAIL);d=inspect(c,h)
    payload={'draft_id':d['draft_id'],'prompt':'Build a task manager','context':'','api_key':'gsk_test','model':'test-model'}
    assert c.post('/api/manage/github/generate',json=payload,headers=h).status_code==400
    class BadResponse: status_code=429
    monkeypatch.setattr(installer.requests,'post',lambda *a,**k:BadResponse())
    payload['consent']=True
    r=c.post('/api/manage/github/generate',json=payload,headers=h)
    assert r.status_code==400 and 'quota' in r.get_json()['error']
    assert publish(c,h,d).status_code==200


@pytest.mark.parametrize('content',[
    '<script src="https://evil.example/app.js"></script>',
    '<img src="../../../secret.png">',
    '<script type="module">import("./chunk.js")</script>',
    '<iframe src="https://example.com"></iframe>',
    '<style>@import "theme.css";</style>',
])
def test_bundle_rejects_unsupported_dependencies(content):
    files={'index.html':('<html><body>'+content+'</body></html>').encode()}
    with pytest.raises(ValueError):bundle_frontend('index.html',lambda p:files[p])


def test_deferred_script_after_dom_and_react_important_literal():
    files={'index.html':b'<html><head><script defer src="app.js"></script></head><body><div id="root"></div></body></html>',
           'app.js':b'document.getElementById("root").style.setProperty("display","none","important");'}
    html,_=bundle_frontend('index.html',lambda p:files[p])
    assert html.index('<div')<html.index('setProperty')<html.index('</body>')


def test_draft_expiry_and_missing_review(hub,repository):
    import sqlite3
    c,h,_=user(hub,OWNER_EMAIL);d=inspect(c,h)
    assert c.post('/api/manage/github/publish',json={'draft_id':d['draft_id']},headers=h).status_code==400
    with hub.extensions['hub_store'].db() as db:
        db.execute('UPDATE import_drafts SET expires=0')
    assert publish(c,h,d).status_code==400


def test_reserved_project_slug_cannot_be_overwritten(hub,repository):
    c,h,_=user(hub,OWNER_EMAIL)
    repository['files']['punithhub.json']=json.dumps(dict(version=1,slug='skillswap',title='Collision',description='Cannot replace an existing app.',runtime='static',frontend={'entry':'dist/index.html'},auth='punithhub',database={'engine':'managed-json'})).encode()
    assert publish(c,h,inspect(c,h)).status_code==400
    assert not any(p['slug']=='skillswap' and p['title']=='Collision' for p in c.get('/api/catalog').get_json()['projects'])
