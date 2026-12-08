import base64
import io
import json
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET
import pytest
from test_hub_routes import hub, user, grant
from security import OWNER_EMAIL
from projects import github_import as importer
from projects.admin_tools import export_rows

MANIFEST={'version':1,'slug':'demo-notebook','title':'Demo notebook','description':'An isolated self-service import test.','runtime':'static','frontend':{'entry':'index.html'},'auth':'punithhub','database':{'engine':'managed-json'}}
def fake_github(path,token=None):
    if path.endswith('/commits/main'):return {'sha':'a'*40}
    if '/contents/' in path:
        assert path.endswith('?ref='+'a'*40),'All files must use one pinned commit'
        text=json.dumps(MANIFEST) if '/punithhub.json?' in path else '<!doctype html><html><body><h1>My app</h1><script>parent.postMessage({id:"1",type:"hub:me"},"*")</script></body></html>'
        return {'type':'file','encoding':'base64','size':len(text),'content':base64.b64encode(text.encode()).decode()}
    return {'default_branch':'main','private':False}

def test_self_service_import_grants_and_private_storage(hub,monkeypatch):
    monkeypatch.setattr(importer,'gh',fake_github)
    admin,h,_=user(hub,OWNER_EMAIL)
    r=admin.post('/api/manage/github/import',json={'repo':'Punith-0/notebook'},headers=h)
    assert r.status_code==200,r.get_json()
    assert next(p for p in admin.get('/api/catalog').get_json()['projects'] if p['slug']=='demo-notebook')['state']=='active'
    assert admin.get('/projects/demo-notebook').status_code==403
    grant(admin,h,'demo-notebook')
    assert admin.get('/projects/demo-notebook').location=='/projects/demo-notebook/imported'
    page=admin.get('/projects/demo-notebook/imported').get_data(as_text=True)
    assert 'sandbox="allow-scripts"' in page and 'allow-same-origin' not in page
    assert admin.get('/api/projects/demo-notebook/frontend').status_code==200
    url='/api/projects/demo-notebook/document'
    assert admin.put(url,json={'private':'owner note'},headers=h).status_code==200
    c,ch,_=user(hub,'second@tests.invalid');grant(c,ch,'demo-notebook')
    assert c.get(url).get_json()=={}
    assert c.put(url,json={'private':'member note'},headers=ch).status_code==200
    assert admin.get(url).get_json()=={'private':'owner note'}
    assert c.put(url,json={'large':'a'*66000},headers=ch).status_code==400
    assert c.post('/api/manage/github/import',json={'repo':'Punith-0/notebook'},headers=ch).status_code==403
    assert admin.post('/api/manage/github/import',json={'repo':'Punith-0/notebook'},headers=h).status_code==200

@pytest.mark.parametrize('change',[{'runtime':'node'},{'frontend':{'entry':'../secret.html'}},{'auth':'none'},{'database':{'engine':'mysql'}}])
def test_unsupported_manifest_is_rejected(change):
    with pytest.raises(ValueError):importer.validate_manifest({**MANIFEST,**change})

def test_frontend_dependencies_rejected():
    for html in ['<script src="main.js"></script>','<iframe src="https://example.com"></iframe>','<link href="/style.css">']:
        with pytest.raises(ValueError):importer.FrontendCheck().feed(html)

def test_bad_sync_preserves_existing_project(hub,monkeypatch):
    monkeypatch.setattr(importer,'gh',fake_github);c,h,_=user(hub,OWNER_EMAIL)
    assert c.post('/api/manage/github/import',json={'repo':'Punith-0/notebook'},headers=h).status_code==200
    def broken(*args,**kwargs):raise ValueError('Network failed')
    monkeypatch.setattr(importer,'gh',broken)
    assert c.post('/api/manage/github/import',json={'repo':'Punith-0/notebook'},headers=h).status_code==400
    grant(c,h,'demo-notebook');assert 'My app' in c.get('/api/projects/demo-notebook/frontend').get_json()['html']

def test_scoped_admin_and_log_exports(hub):
    admin,h,_=user(hub,OWNER_EMAIL);c,ch,u=user(hub,'scoped@tests.invalid')
    assert admin.patch('/api/manage/people/'+str(u['id']),json={'assignments':['terralens']},headers=h).status_code==200
    assert c.get('/projects/terralens/admin').status_code==200
    assert c.get('/projects/callscope/admin').status_code==403
    assert c.get('/api/manage/logs?app=all').status_code==403
    assert c.get('/api/manage/logs?app=callscope').status_code==403
    assert c.get('/api/manage/logs?app=terralens').status_code==200
    admin.patch('/api/manage/projects/terralens',json={'description':'A logged edit'},headers=h)
    d=admin.get('/api/manage/logs?app=terralens&action=project.updated').get_json()
    assert d['total']==1 and d['logs'][0]['app']=='terralens'
    assert admin.get('/api/manage/logs?start=bad').status_code==400
    assert admin.get('/api/manage/logs?format=csv').data.startswith(b'\xef\xbb\xbf')
    r=admin.get('/api/manage/logs?format=xlsx');assert r.status_code==200
    z=zipfile.ZipFile(io.BytesIO(r.data))
    for name in z.namelist():ET.fromstring(z.read(name))

def test_export_formula_injection_is_text():
    records=[{'app':'test','actor':'=HYPERLINK("bad")','details':'@SUM(1)'}]
    csv,_=export_rows(records,'csv');assert b"'=HYPERLINK" in csv and b"'@SUM" in csv
    xlsx,_=export_rows(records,'xlsx');sheet=zipfile.ZipFile(io.BytesIO(xlsx)).read('xl/worksheets/sheet1.xml');assert b'<f>' not in sheet and b't="inlineStr"' in sheet

def test_login_markup_and_theme_regression(hub):
    root=Path(__file__).resolve().parents[1]
    html=hub.test_client().get('/hub').get_data(as_text=True)
    assert 'Each project opens after a fresh email verification' not in html
    js=(root.parent/'frontend/static/app.js').read_text(encoding='utf-8')
    assert "$('#captcha-field').hidden=false" in js
    assert "email:$('#auth-email').value,captcha_token:token" in js
    css=(root.parent/'frontend/static/workspace-themes.css').read_text()
    assert '[data-hub-theme=classic] .project-emblem{width:130px' not in css
    assert '.hero-art .mini-icon .project-emblem{display:block;width:100%;height:100%' in css
