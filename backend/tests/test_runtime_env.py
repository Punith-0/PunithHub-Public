import os
from pathlib import Path
import sys
import pytest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from runtime_env import load_private_environment


def test_private_env_load_preserves_host_values_and_literal_secrets(tmp_path,monkeypatch):
    path=tmp_path/'private.env'
    path.write_text('HUB_TEST_EXISTING=file\nHUB_TEST_NEW="literal${VALUE}#secret"\n')
    monkeypatch.setenv('HUB_ENV_FILE',str(path))
    monkeypatch.setenv('HUB_TEST_EXISTING','host')
    monkeypatch.delenv('HUB_TEST_NEW',raising=False)
    try:
        load_private_environment()
        assert os.environ['HUB_TEST_EXISTING']=='host'
        assert os.environ['HUB_TEST_NEW']=='literal${VALUE}#secret'
    finally:
        os.environ.pop('HUB_TEST_NEW',None)


def test_explicit_missing_env_fails_without_exposing_path(monkeypatch,tmp_path):
    monkeypatch.setenv('HUB_ENV_FILE',str(tmp_path/'absent.env'))
    with pytest.raises(RuntimeError,match='private configuration file'):
        load_private_environment()
