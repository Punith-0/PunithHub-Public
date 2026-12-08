from urllib.parse import parse_qs, urlsplit
from types import SimpleNamespace
import pytest
import social_login
from test_hub_routes import hub
from security import OWNER_EMAIL


def start(app, provider='google'):
    app.config.update({f'LOGIN_{provider.upper()}_CLIENT_ID':'client',f'LOGIN_{provider.upper()}_CLIENT_SECRET':'secret'})
    client=app.test_client()
    info=client.get('/api/session').get_json()
    result=client.post(f'/api/auth/social/{provider}/start',json={},headers={'X-CSRF-Token':info['csrf']})
    assert result.status_code==200
    params=parse_qs(urlsplit(result.json['url']).query)
    assert params['code_challenge_method']==['S256']
    return client,params['state'][0]


def test_social_login_preserves_owner_and_rotates_session(hub,monkeypatch):
    client,state=start(hub)
    old=client.get_cookie('project_hub').value
    monkeypatch.setattr(social_login,'fetch_identity',lambda *args:('google-owner',OWNER_EMAIL,'New provider name'))
    result=client.get('/auth/google/callback',query_string={'state':state,'code':'code'})
    assert result.status_code==302 and result.location=='/'
    assert old!=client.get_cookie('project_hub').value
    person=client.get('/api/session').json['user']
    assert person['is_owner'] and person['is_admin'] and person['name']=='Punith'
    assert client.get('/').status_code==200
    assert client.get('/signin').location=='/'
    assert client.get('/auth/google/callback',query_string={'state':state,'code':'code'}).location=='/signin?error=social'


def test_state_binding_expiry_csrf_and_disabled_accounts(hub,monkeypatch):
    client,state=start(hub)
    other=hub.test_client();other.get('/api/session')
    assert other.get('/auth/google/callback',query_string={'state':state,'code':'code'}).location=='/signin?error=social'
    assert other.post('/api/auth/social/google/start',json={}).status_code==403
    store=hub.extensions['hub_store']
    with store.db() as db:
        db.execute("INSERT INTO people(email,disabled) VALUES('disabled@example.com',1)")
    monkeypatch.setattr(social_login,'fetch_identity',lambda *args:('blocked','disabled@example.com',''))
    assert client.get('/auth/google/callback',query_string={'state':state,'code':'code'}).location=='/signin?error=social'
    assert client.get('/api/session').json['user'] is None
    client,state=start(hub)
    with store.db() as db: db.execute('UPDATE login_states SET expires=0')
    assert client.get('/auth/google/callback',query_string={'state':state,'code':'code'}).location=='/signin?error=social'


def test_first_social_user_needs_profile_and_gets_no_admin(hub,monkeypatch):
    client,state=start(hub,'github')
    monkeypatch.setattr(social_login,'fetch_identity',lambda *args:('123','reader@example.com','Reader'))
    client.get('/auth/github/callback',query_string={'state':state,'code':'code'})
    person=client.get('/api/session').json['user']
    assert person['needs_profile'] and not person['is_admin']
    assert client.get('/projects/terralens').status_code==403


def test_unconfigured_providers_not_advertised(hub):
    c=hub.test_client();info=c.get('/api/session').json
    assert info['login_providers']==[]
    assert c.post('/api/auth/social/google/start',json={},headers={'X-CSRF-Token':info['csrf']}).status_code==404
    for path in ['/','/hub','/admin']:
        response=c.get(path)
        assert response.location=='/signin'
        assert 'Ideas in motion' not in response.get_data(as_text=True)


@pytest.mark.parametrize('provider',['google','github'])
def test_provider_verification_and_no_token_retention(provider,monkeypatch):
    def response(body): return SimpleNamespace(json=lambda:body,raise_for_status=lambda:None)
    calls=[]
    def post(url,**kwargs):
        calls.append(kwargs)
        return response({'access_token':'private-token'})
    monkeypatch.setattr(social_login.requests,'post',post)
    verified={'value':True}
    def get(url,**kwargs):
        assert kwargs['headers']['Authorization']=='Bearer private-token'
        if 'userinfo' in url: return response({'sub':'abc','email':'reader@gmail.com','email_verified':verified['value']})
        if url.endswith('/emails'): return response([{'email':'reader@gmail.com','primary':True,'verified':verified['value']}])
        return response({'id':123})
    monkeypatch.setattr(social_login.requests,'get',get)
    config={f'LOGIN_{provider.upper()}_CLIENT_ID':'client',f'LOGIN_{provider.upper()}_CLIENT_SECRET':'secret'}
    identity=social_login.fetch_identity(provider,config,'code','verifier','https://example.com/callback')
    assert identity[1]=='reader@gmail.com' and 'private-token' not in identity
    assert calls[0]['data']['code_verifier']=='verifier'
    verified['value']=False
    with pytest.raises(ValueError):social_login.fetch_identity(provider,config,'code','verifier','https://example.com/callback')
