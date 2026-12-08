import io
import json
from test_hub_routes import hub, user, grant
from projects import imperium


def stored_data(db):
    if hasattr(db, 'iterdump'):
        return '\n'.join(db.iterdump())
    from mysql_store import COLUMNS
    return repr([list(db.execute('SELECT * FROM '+table)) for table in COLUMNS])


def payload(**updates):
    data={'transcript':(io.BytesIO(b'Agent: Hello.\nCustomer: Thank you.'),'sample.txt'),
          'mode':'ai','consent':'true','complete':'true','key_source':'personal',
          'groq_api_key':'gsk_TEST_NOT_A_REAL_KEY','groq_model':'openai/gpt-oss-20b'}
    data.update(updates)
    return data


def test_personal_key_is_request_scoped_and_not_saved(hub, monkeypatch):
    calls=[]
    def fake_ai(call, criteria, key, model):
        calls.append((key,model))
        return imperium.Analysis(issues=[],quality_checks=[],sentiment=[],risk_flags=[])
    monkeypatch.setattr(imperium,'ai_analysis',fake_ai)
    c,h,_=user(hub);grant(c,h,'callscope')
    response=c.post('/api/projects/callscope/analyze',data=payload(),headers=h)
    assert response.status_code==200,response.get_json()
    assert calls==[('gsk_TEST_NOT_A_REAL_KEY','openai/gpt-oss-20b')]
    assert 'gsk_TEST' not in response.get_data(as_text=True)
    with hub.extensions['hub_store'].db() as db:
        assert 'gsk_TEST' not in stored_data(db)
    response=c.post('/api/projects/callscope/analyze',data=payload(groq_api_key=''),headers=h)
    assert response.status_code==400
    assert len(calls)==1


def test_personal_key_requires_consent_and_project_access(hub,monkeypatch):
    def forbidden(*args,**kwargs):
        raise AssertionError('Provider must not be contacted')
    monkeypatch.setattr(imperium,'ai_analysis',forbidden)
    c,h,_=user(hub)
    assert c.post('/api/projects/callscope/analyze',data=payload(),headers=h).status_code==403
    grant(c,h,'callscope')
    assert c.post('/api/projects/callscope/analyze',data=payload(consent='false'),headers=h).status_code==400
    assert c.post('/api/projects/callscope/analyze',data=payload(groq_api_key='bad\nkey'),headers=h).status_code==400


def test_server_key_is_used_only_when_selected(hub,monkeypatch):
    hub.config.update(GROQ_API_KEY='server-test-key',GROQ_MODEL='openai/gpt-oss-120b')
    keys=[]
    def fake_ai(call,criteria,key,model):
        keys.append((key,model))
        return imperium.Analysis(issues=[],quality_checks=[],sentiment=[],risk_flags=[])
    monkeypatch.setattr(imperium,'ai_analysis',fake_ai)
    c,h,_=user(hub);grant(c,h,'callscope')
    assert c.post('/api/projects/callscope/analyze',data=payload(key_source='server'),headers=h).status_code==200
    assert keys==[('server-test-key','openai/gpt-oss-120b')]
    assert c.post('/api/projects/callscope/analyze',data=payload(groq_api_key=''),headers=h).status_code==400


def test_groq_transport_never_echoes_provider_body(monkeypatch):
    seen={}
    def fake_post(url,**kwargs):
        seen.update(url=url,**kwargs)
        class Response:
            status_code=401
            text='private provider response and test-key'
        return Response()
    monkeypatch.setattr(imperium.requests,'post',fake_post)
    call=imperium.parse_transcripts(b'Agent: Hello','sample.txt')[0]
    import pytest
    with pytest.raises(imperium.AnalysisError,match='Invalid API key') as error:
        imperium.ai_analysis(call,imperium.default_criteria(),'test-key','openai/gpt-oss-20b')
    assert 'test-key' not in str(error.value)
    assert seen['url']=='https://api.groq.com/openai/v1/chat/completions'
    assert seen['json']['response_format']['json_schema']['strict'] is True


def test_session_key_is_private_clearable_and_removed_on_logout(hub,monkeypatch):
    seen=[]
    def fake_ai(call,criteria,key,model):
        seen.append(key)
        return imperium.Analysis(issues=[],quality_checks=[],sentiment=[],risk_flags=[])
    monkeypatch.setattr(imperium,'ai_analysis',fake_ai)
    c,h,_=user(hub);grant(c,h,'callscope')
    url='/api/projects/callscope/groq-key'
    saved=c.post(url,json={'api_key':'session-test-secret','model':'openai/gpt-oss-20b'},headers=h)
    assert saved.status_code==200
    assert saved.get_json()['configured'] is True
    assert 'session-test-secret' not in saved.get_data(as_text=True)
    other,oh,_=user(hub,'other@example.com');grant(other,oh,'callscope')
    assert other.get(url).get_json()['configured'] is False
    assert c.post('/api/projects/callscope/analyze',data=payload(key_source='session',groq_api_key=''),headers=h).status_code==200
    assert seen==['session-test-secret']
    with hub.extensions['hub_store'].db() as db:
        assert 'session-test-secret' not in stored_data(db)
    assert c.delete(url,headers=h).get_json()['configured'] is False
    assert c.post('/api/projects/callscope/analyze',data=payload(key_source='session'),headers=h).status_code==400
    c.post(url,json={'api_key':'session-test-secret'},headers=h)
    assert c.post('/api/auth/logout',json={},headers=h).status_code==200
    assert c.get(url).status_code in (401,403)


def test_large_dataset_loads_without_provider_calls(hub,monkeypatch):
    def forbidden(*args,**kwargs):
        raise AssertionError('Loading must not call AI')
    monkeypatch.setattr(imperium,'ai_analysis',forbidden)
    calls=[{'conversation_id':f'call-{i}','transcript':'Agent: Hello.\nCustomer: Thank you.'} for i in range(85)]
    c,h,_=user(hub);grant(c,h,'callscope')
    response=c.post('/api/projects/callscope/prepare',data={'transcript':(io.BytesIO(json.dumps(calls).encode()),'dataset.json')},headers=h)
    assert response.status_code==200
    assert response.get_json()['count']==85
    selected=response.get_json()['conversations'][84]
    result=c.post('/api/projects/callscope/analyze',data={'transcript':(io.BytesIO(json.dumps(selected).encode()),'selected.json'),'mode':'demo'},headers=h)
    assert result.status_code==200
    assert result.get_json()['conversation_count']==1
    assert result.get_json()['reports'][0]['conversation_id']=='call-84'
