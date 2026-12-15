'''
DS-5804: the image's health check asked for http://127.0.0.1:8000/..., a host
name a default deployment (ALLOWED_HOSTS=localhost) refuses, so the container
was reported "unhealthy" while it served normally. The check now names a host
the deployment allows.
'''
import importlib.util
from pathlib import Path

import pytest
from django.test import Client, override_settings

REPO = Path(__file__).resolve().parents[2]


def _load():
    spec = importlib.util.spec_from_file_location('image_healthcheck', REPO / 'docker' / 'healthcheck.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


hc = _load()


@pytest.mark.parametrize('setting, expected', [
    ('localhost', 'localhost'),
    ('localhost,127.0.0.1,swirl', 'localhost'),
    ('search.example.com,127.0.0.1', '127.0.0.1'),
    ('search.example.com', 'search.example.com'),
    (' search.example.com , other.example.com ', 'search.example.com'),
    ('.example.com', 'example.com'),
    ('*', 'localhost'),
    ('', 'localhost'),
])
def test_names_a_host_the_deployment_allows(setting, expected):
    assert hc.host_to_name(setting) == expected


def test_process_environment_wins_over_the_env_file():
    assert hc.allowed_hosts_setting({'ALLOWED_HOSTS': 'a.example.com'}, 'ALLOWED_HOSTS=b.example.com\n') == 'a.example.com'


@pytest.mark.parametrize('text, expected', [
    ('SECRET=x\nALLOWED_HOSTS=localhost\nPROTOCOL=http\n', 'localhost'),
    ("ALLOWED_HOSTS='a.example.com,b.example.com'\n", 'a.example.com,b.example.com'),
    ('export ALLOWED_HOSTS="a.example.com"\n', 'a.example.com'),
    ('# ALLOWED_HOSTS=commented.example.com\n', ''),
    ('', ''),
])
def test_reads_the_setting_from_the_env_file(text, expected):
    assert hc.allowed_hosts_setting({}, text) == expected


@pytest.mark.django_db
@pytest.mark.parametrize('setting', ['localhost', 'search.example.com', '.example.com'])
def test_django_accepts_the_host_the_check_names(setting):
    '''The point of it all: whatever ALLOWED_HOSTS is, the host the check
    names gets past Django's host check (the old fixed 127.0.0.1 did not).'''
    hosts = setting.split(',')
    with override_settings(ALLOWED_HOSTS=hosts):
        client = Client()
        named = client.get('/swirl/sapi/health/backstage/', HTTP_HOST=hc.host_to_name(setting))
        assert named.status_code != 400
        old = client.get('/swirl/sapi/health/backstage/', HTTP_HOST='127.0.0.1:8000')
        assert old.status_code == 400


def test_the_image_runs_this_check():
    dockerfile = (REPO / 'Dockerfile').read_text()
    assert 'CMD python /app/docker/healthcheck.py' in dockerfile
    assert "urlopen('http://127.0.0.1:8000" not in dockerfile
