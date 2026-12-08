import io
import json
from pathlib import Path
import sys
import time
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import create_app
from security import OWNER_EMAIL


@pytest.fixture
def hub(tmp_path):
    app=create_app({'TESTING':True,'DEMO':True,'DATA_DIR':str(tmp_path),'SECRET_KEY':'x'*48})
    return app


def user(app,email='reader@example.com'):
    client=app.test_client()
    info=client.get('/api/session').get_json()
    headers={'X-CSRF-Token':info['csrf']}
    sent=client.post('/api/auth/request',json={'email':email,'captcha_token':'local-preview'},headers=headers)
    assert sent.status_code==200,sent.get_json()
    d=sent.get_json()
    assert client.post('/api/auth/verify',json={'challenge_id':d['challenge_id'],'code':d['preview_code']},headers=headers).status_code==200
    info=client.get('/api/session').get_json()
    return client,{'X-CSRF-Token':info['csrf']},info['user']


def grant(client,headers,slug):
    response=client.post(f'/api/projects/{slug}/request',json={'captcha_token':'local-preview'},headers=headers)
    assert response.status_code==200,response.get_json()
    d=response.get_json()
    assert d['redirect']==f'/projects/{slug}' and 'challenge_id' not in d


def test_public_profile_and_direct_project_block(hub):
    c=hub.test_client()
    assert c.get('/').status_code==302
    assert c.get('/').headers['Location']=='/signin'
    assert c.get('/signin').status_code==200
    assert c.get('/api/catalog').status_code==200
    for path in ['/projects/terralens','/api/projects/callscope','/projects/signallab/app/','/projects/signallab/app/api/bootstrap','/projects/signallab/app/static/app.js']:
        assert c.get(path).status_code in (401,403)


def test_late_refresh_cannot_overwrite_rotated_login_cookie(hub):
    client=hub.test_client()
    before=client.get('/api/session').get_json()
    old_cookie=client.get_cookie('project_hub').value
    headers={'X-CSRF-Token':before['csrf']}
    issued=client.post('/api/auth/request',json={'email':OWNER_EMAIL,'captcha_token':'local-preview'},headers=headers).get_json()
    verified=client.post('/api/auth/verify',json={'challenge_id':issued['challenge_id'],'code':issued['preview_code']},headers=headers)
    assert verified.status_code==200
    late=hub.test_client();late.set_cookie('project_hub',old_cookie)
    response=late.get('/api/session',headers={'X-Hub-Session-Refresh':'1'})
    assert response.status_code==409 and 'Set-Cookie' not in response.headers
    assert client.get('/api/session').get_json()['user']['is_owner'] is True


def test_project_entry_requires_captcha_without_issuing_email_code(hub):
    client,headers,_=user(hub)
    assert client.post('/api/projects/terralens/request',json={},headers=headers).status_code==400
    store=hub.extensions['hub_store']
    with store.db() as db: before=db.execute('SELECT count(*) FROM challenges').fetchone()[0]
    response=client.post('/api/projects/terralens/request',json={'captcha_token':'local-preview'},headers=headers)
    assert response.get_json()=={'ok':True,'redirect':'/projects/terralens'}
    assert client.get('/projects/terralens').status_code==200
    assert client.get('/projects/callscope').status_code==403
    with store.db() as db: assert db.execute('SELECT count(*) FROM challenges').fetchone()[0]==before


def test_first_login_profile_name_required_phone_optional_and_private(hub):
    client,headers,_=user(hub,'new-profile@example.com')
    assert client.get('/api/session').get_json()['user']['needs_profile'] is True
    assert client.patch('/api/me/profile',json={'name':'','phone':''},headers=headers).status_code==400
    assert client.patch('/api/me/profile',json={'name':'New Person','phone':'not a phone'},headers=headers).status_code==400
    assert client.patch('/api/me/profile',json={'name':'New Person','phone':''},headers=headers).status_code==200
    info=client.get('/api/session').get_json()['user']
    assert info['name']=='New Person' and info['phone']=='' and info['needs_profile'] is False
    assert client.patch('/api/me/profile',json={'name':'New Person','phone':'+91 98765 43210'},headers=headers).status_code==200
    assert '98765' not in client.get('/api/catalog').get_data(as_text=True)
    assert hub.test_client().patch('/api/me/profile',json={'name':'Anonymous','phone':''}).status_code==403


def test_login_rotates_csrf_and_cannot_skip_project(hub):
    c,h,u=user(hub)
    assert c.get('/projects/terralens').status_code==403
    assert c.post('/api/projects/terralens/request',json={'captcha_token':'local-preview'}).status_code==403
    grant(c,h,'terralens')
    assert c.get('/projects/terralens').status_code==200
    assert c.get('/api/projects/callscope').status_code==403
    assert c.post('/api/projects/terralens/close',json={},headers=h).status_code==200
    assert c.get('/projects/terralens').status_code==403


def test_second_admin_full_control_and_owner_protection(hub):
    c,h,_=user(hub,OWNER_EMAIL)
    assert c.post('/api/manage/people',json={'email':'second@example.com','name':'Second'},headers=h).status_code==200
    people=c.get('/api/manage').get_json()['people']
    second=next(p for p in people if p['email']=='second@example.com')
    owner=next(p for p in people if p['is_owner'])
    assert c.patch(f'/api/manage/people/{second["id"]}',json={'is_admin':True},headers=h).status_code==200
    c2,h2,_=user(hub,'second@example.com')
    assert c2.get('/api/manage').status_code==200
    assert c2.patch('/api/manage/projects/callscope',json={'description':'Updated by second admin.'},headers=h2).status_code==200
    assert c2.patch(f'/api/manage/people/{owner["id"]}',json={'is_admin':False},headers=h2).status_code==400
    assert c2.patch(f'/api/manage/people/{owner["id"]}',json={'disabled':True},headers=h2).status_code==400


def test_contributor_cannot_escalate_or_edit_other_projects(hub):
    admin,h,_=user(hub,OWNER_EMAIL)
    c,ch,u=user(hub,'contributor@example.com')
    assert admin.patch(f'/api/manage/people/{u["id"]}',json={'assignments':['terralens']},headers=h).status_code==200
    assert c.get('/admin').status_code==200
    assert [p['slug'] for p in c.get('/api/manage').get_json()['projects']]==['terralens']
    assert c.patch('/api/manage/projects/terralens',json={'description':'Assigned change'},headers=ch).status_code==200
    assert c.patch('/api/manage/projects/callscope',json={'description':'Forbidden'},headers=ch).status_code==403
    assert c.patch('/api/manage/projects/terralens',json={'source_public':True},headers=ch).status_code==403
    assert c.patch(f'/api/manage/people/{u["id"]}',json={'is_admin':True},headers=ch).status_code==403
    assert admin.patch(f'/api/manage/people/{u["id"]}',json={'assignments':[]},headers=h).status_code==200
    assert c.patch('/api/manage/projects/terralens',json={'description':'Revoked'},headers=ch).status_code==403


def test_signallab_shared_session_and_direct_legacy_login_block(hub):
    c,h,u=user(hub)
    grant(c,h,'signallab')
    assert c.get('/projects/signallab/app/').status_code==200
    response=c.get('/projects/signallab/app/api/auth/status')
    assert response.status_code==200,response.get_data(as_text=True)
    assert c.post('/projects/signallab/app/api/auth/request',json={'email':OWNER_EMAIL},headers=h).status_code==403
    assert c.get('/projects/signallab/app/static/app.js').status_code==200
    simulated=c.post('/projects/signallab/app/api/simulate',json={'p_ns':.4,'p_ew':.2,'seed':42},headers=h)
    assert simulated.status_code==200,simulated.get_data(as_text=True)
    c.post('/api/auth/logout',json={},headers=h)
    assert c.get('/projects/signallab/app/static/app.js').status_code==403


def test_report_isolation_and_review(hub):
    c,h,_=user(hub)
    grant(c,h,'callscope')
    r=c.post('/api/projects/callscope/analyze',data={'transcript':(io.BytesIO(b'Agent: Hello.\nCustomer: My package is missing.\nAgent: I will investigate.'),'sample.txt'),'mode':'demo'},headers=h)
    assert r.status_code==200,r.get_data(as_text=True)
    rid=r.get_json()['report_ids'][0]
    assert c.patch(f'/api/projects/callscope/reports/{rid}',json={'finding_id':'issues:0','decision':'accepted','notes':'Checked'},headers=h).status_code==200
    assert c.patch(f'/api/projects/callscope/reports/{rid}',json={'status':'done'},headers=h).status_code==200
    assert c.patch(f'/api/projects/callscope/reports/{rid}',json={'finding_id':'issues:0','decision':'rejected'},headers=h).status_code==400
    assert c.get(f'/api/projects/callscope/reports/{rid}?format=csv').status_code==200
    other,oh,_=user(hub,'other@example.com')
    grant(other,oh,'callscope')
    assert other.get(f'/api/projects/callscope/reports/{rid}').status_code==404
    assert other.get('/api/projects/callscope/reports').get_json()['reports']==[]


def test_actual_tiff_and_png_processing(hub):
    import numpy as np
    from PIL import Image
    from rasterio.io import MemoryFile
    from rasterio.transform import from_origin
    c,h,_=user(hub)
    grant(c,h,'terralens')
    data=np.zeros((4,30,40),dtype=np.uint8)
    data[0]=60;data[1]=100;data[2]=40;data[3]=180
    with MemoryFile() as mem:
        with mem.open(driver='GTiff',height=30,width=40,count=4,dtype='uint8',transform=from_origin(0,1,.01,.01)) as ds:
            ds.write(data)
        contents=mem.read()
    r=c.post('/api/projects/terralens/analyze',data={'images':(io.BytesIO(contents),'test.tif'),'nir':'true','band_order':'rgb'},headers=h)
    assert r.status_code==200
    result=r.get_json()['results'][0]
    assert 'error' not in result,result
    assert result['mode']=='NIR'
    assert abs(result['metrics']['ndvi']-.5)<.001
    buf=io.BytesIO();Image.new('RGB',(40,30),(60,100,40)).save(buf,format='PNG')
    r=c.post('/api/projects/terralens/analyze',data={'images':(io.BytesIO(buf.getvalue()),'test.png')},headers=h)
    assert r.get_json()['results'][0]['result_png'].startswith('data:image/png;base64,')


def test_production_fails_closed_and_demo_is_loopback_only(tmp_path,hub):
    with pytest.raises(RuntimeError,match='configuration missing'):
        create_app({'DEMO':False,'SECRET_KEY':'','DATA_DIR':str(tmp_path),'PUBLIC_ORIGIN':''})
    assert hub.test_client().get('/api/session',environ_overrides={'REMOTE_ADDR':'10.0.0.2'}).status_code==403
    assert hub.test_client().get('/api/session',headers={'Host':'evil.example'}).status_code==400


def test_expiry_and_revocation_affect_project_and_module(hub):
    c,h,_=user(hub);grant(c,h,'signallab')
    store=hub.extensions['hub_store']
    with store.db() as db:db.execute('UPDATE grants SET expires=?',(time.time()-1,))
    assert c.get('/projects/signallab').status_code==403
    assert c.get('/projects/signallab/app/api/auth/status').status_code==403


def test_private_source_and_unknown_dates_not_exposed(hub):
    projects=hub.test_client().get('/api/catalog').get_json()['projects']
    assert all(p['completion_date'] is None for p in projects)
    assert all(p['contributors']==[] for p in projects)
    assert next(p for p in projects if p['slug']=='callscope')['source_url'] is None


def test_admin_can_create_upcoming_project_and_revoke_sessions(hub):
    c,h,_=user(hub,OWNER_EMAIL)
    r=c.post('/api/manage/projects',json={'slug':'future-tool','title':'Future tool','description':'Planned tool.'},headers=h)
    assert r.status_code==200
    assert c.patch('/api/manage/projects/future-tool',json={'state':'active'},headers=h).status_code==400
    member,mh,u=user(hub,'revoke@example.com')
    grant(member,mh,'terralens')
    assert c.post(f'/api/manage/people/{u["id"]}/revoke',json={},headers=h).status_code==200
    assert member.get('/projects/terralens').status_code==401


def test_malformed_input_is_rejected(hub):
    c,h,_=user(hub,OWNER_EMAIL)
    assert c.patch('/api/manage/profile',json=['wrong shape'],headers=h).status_code==400


def test_production_host_propagates_to_mounted_signallab(tmp_path):
    app=create_app({'TESTING':True,'DEMO':False,'DATA_DIR':str(tmp_path),
        'SECRET_KEY':'production-fixture-'+'x'*40,'PUBLIC_ORIGIN':'https://hub.example.com',
        'BREVO_API_KEY':'fixture-not-used','BREVO_SENDER_EMAIL':'mail@example.com',
        'RECAPTCHA_MODE':'enterprise','RECAPTCHA_SITE_KEY':'fixture-site',
        'RECAPTCHA_PROJECT_ID':'fixture-project','RECAPTCHA_API_KEY':'fixture-not-used'})
    store=app.extensions['hub_store']
    with store.db() as db:uid=db.execute('SELECT id FROM people WHERE email=?',(OWNER_EMAIL,)).fetchone()[0]
    token,who=store.new_session('email',uid)
    with store.db() as db:db.execute('INSERT INTO grants VALUES(?,?,?)',(who['id'],'signallab',time.time()+60))
    c=app.test_client();c.set_cookie('project_hub',token,domain='hub.example.com',secure=True)
    assert c.get('/projects/signallab/app/api/auth/status',base_url='https://hub.example.com').status_code==200
    assert c.get('/projects/signallab/app/api/auth/status',base_url='https://wrong.example.com').status_code==400


def test_legacy_project_urls_redirect(hub):
    c=hub.test_client()
    assert c.get('/projects/imperium').status_code==308
    assert c.get('/projects/imperium').headers['Location']=='/projects/callscope'
    assert c.get('/projects/ecoanalyzer').headers['Location']=='/projects/terralens'
    assert c.get('/api/projects/imperium/reports').headers['Location']=='/api/projects/callscope/reports'


def test_slug_migration_preserves_existing_data(hub):
    from security import Store
    c,h,u=user(hub);grant(c,h,'callscope')
    store=hub.extensions['hub_store']
    with store.db() as db:
        db.execute("INSERT INTO assignments VALUES(?,?)",(u['id'],'callscope'))
        db.execute("INSERT INTO reports VALUES(?,?,?,?,?,?)",('migration-report',u['id'],'callscope','Keep me','{}',time.time()))
        for table in ('projects','assignments','grants','reports'):
            db.execute(f"UPDATE {table} SET slug='imperium' WHERE slug='callscope'")
        db.execute("UPDATE challenges SET purpose='imperium' WHERE purpose='callscope'")
    Store(store.path)
    Store(store.path)  # Must be idempotent.
    with store.db() as db:
        assert db.execute("SELECT COUNT(*) FROM projects WHERE slug='imperium'").fetchone()[0]==0
        assert db.execute("SELECT title FROM reports WHERE id='migration-report' AND slug='callscope'").fetchone()[0]=='Keep me'
        assert db.execute("SELECT COUNT(*) FROM assignments WHERE user_id=? AND slug='callscope'",(u['id'],)).fetchone()[0]==1
        assert db.execute("SELECT COUNT(*) FROM grants WHERE slug='callscope'").fetchone()[0]==1



def test_collaborator_portrait_upload_and_profile(hub):
    from PIL import Image
    c,h,_=user(hub,OWNER_EMAIL)
    member,mh,_=user(hub,'portrait-reader@example.com')
    assert member.post('/api/manage/projects/terralens/portrait',headers=mh).status_code==403
    assert c.post('/api/manage/projects/terralens/portrait',data={'image':(io.BytesIO(b'not a photo'),'x.png')},headers=h).status_code==400
    raw=io.BytesIO();Image.new('RGB',(60,80),(170,100,60)).save(raw,format='PNG');raw.seek(0)
    response=c.post('/api/manage/projects/terralens/portrait',data={'image':(raw,'portrait.png')},headers=h)
    assert response.status_code==200
    photo=response.get_json()['photo']
    output=Image.open(io.BytesIO(c.get(photo).data))
    assert output.mode=='RGB' and output.size==(60,80)
    assert output.getpixel((30,40))==(170,100,60)
    profile={'name':'Test Collaborator','email':'public@example.com','github':'https://github.com/example','linkedin':'https://www.linkedin.com/in/example','photo':photo}
    assert c.patch('/api/manage/projects/terralens',json={'contributors':[json.dumps(profile)]},headers=h).status_code==200
    project=next(p for p in c.get('/api/catalog').get_json()['projects'] if p['slug']=='terralens')
    assert json.loads(project['contributors'][0])==profile
    profile['github']='javascript:alert(1)'
    assert c.patch('/api/manage/projects/terralens',json={'contributors':[json.dumps(profile)]},headers=h).status_code==400


def test_saved_collaborators_reuse_and_admin_access(hub):
    owner,oh,_=user(hub,OWNER_EMAIL)
    member,mh,person=user(hub,'library-member@example.com')
    assert member.get('/api/manage/collaborators').status_code==403
    assert member.post('/api/manage/collaborators',json={'name':'Denied'},headers=mh).status_code==403
    saved=owner.post('/api/manage/collaborators',json={'name':'Saved person','github':'https://github.com/example'},headers=oh)
    assert saved.status_code==200
    profile=saved.get_json()
    for slug in ('terralens','callscope'):
        assert owner.patch('/api/manage/projects/'+slug,json={'contributors':[json.dumps(profile)]},headers=oh).status_code==200
    assert owner.patch('/api/manage/collaborators/'+str(profile['profile_id']),json={'name':'Updated name','github':'https://github.com/example'},headers=oh).status_code==200
    projects=owner.get('/api/catalog').get_json()['projects']
    for project in projects:
        if project['slug'] in ('terralens','callscope'): assert json.loads(project['contributors'][0])['name']=='Updated name'
    assert owner.patch('/api/manage/people/'+str(person['id']),json={'name':'Project manager','is_admin':False,'disabled':False,'assignments':['terralens']},headers=oh).status_code==200
    assert member.get('/api/session').get_json()['user']['assignments']==['terralens']
    assert member.get('/api/manage/collaborators').status_code==200
    assert member.get('/api/manage/collaborators').get_json()['can_edit'] is False
    assert member.patch('/api/manage/projects/terralens',json={'contributors':[json.dumps(profile)]},headers=mh).status_code==200
    assert member.patch('/api/manage/projects/callscope',json={'title':'No access'},headers=mh).status_code==403
    assert owner.patch('/api/manage/people/'+str(person['id']),json={'name':'Hub manager','is_admin':True,'disabled':False,'assignments':[]},headers=oh).status_code==200
    assert member.get('/api/session').get_json()['user']['is_admin'] is True
    assert member.post('/api/manage/collaborators',json={'name':'Allowed'},headers=mh).status_code==200
