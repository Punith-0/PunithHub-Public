import pytest
from test_hub_routes import create_app

@pytest.mark.parametrize('origin',['https://punithhub-skillswap.onrender.com','http://127.0.0.1:8790'])
def test_allowed_gateway_origins(tmp_path,origin):
    app=create_app({'TESTING':True,'DEMO':True,'DATA_DIR':str(tmp_path),'SECRET_KEY':'x'*48,'ENABLE_SIGNALLAB':False,'SKILLSWAP_ORIGIN':origin,'SKILLSWAP_BRIDGE_SECRET':'s'*48})
    assert app.test_client().get('/projects/skillswap/app/').status_code==403

@pytest.mark.parametrize('origin',['http://example.com','https://example.com','https://good.onrender.com.evil.test','https://user:password@good.onrender.com','https://good.onrender.com/path','https://good.onrender.com?url=bad'])
def test_unsafe_gateway_origins(tmp_path,origin):
    with pytest.raises(RuntimeError):create_app({'TESTING':True,'DEMO':True,'DATA_DIR':str(tmp_path),'SECRET_KEY':'x'*48,'ENABLE_SIGNALLAB':False,'SKILLSWAP_ORIGIN':origin,'SKILLSWAP_BRIDGE_SECRET':'s'*48})
