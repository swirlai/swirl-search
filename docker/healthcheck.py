'''
Container health check for the SWIRL image (see HEALTHCHECK in the Dockerfile).

Asks the health endpoint on the loopback address and exits 0 when it answers
200, 1 otherwise.

Django only answers a request whose Host header is in ALLOWED_HOSTS. The
check used to ask for http://127.0.0.1:8000/..., which sends "127.0.0.1" as
the host; a deployment that allows only its own name (the default allows only
"localhost") refused every check and the container stayed "unhealthy" while
serving normally. The check now connects to 127.0.0.1 but names a host the
deployment allows.

Standard library only, and no Django import: this runs every few seconds.
'''

import os
import sys
import urllib.request

URL = 'http://127.0.0.1:8000/swirl/sapi/health/backstage/'
ENV_FILE = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), '.env')
DEFAULT_HOST = 'localhost'


def allowed_hosts_setting(environ, env_file_text):
    '''The ALLOWED_HOSTS value as settings.py will see it: the process
    environment wins over the .env file.'''
    value = environ.get('ALLOWED_HOSTS')
    if value:
        return value
    for line in (env_file_text or '').splitlines():
        line = line.strip()
        if line.startswith('export '):
            line = line[len('export '):].lstrip()
        if line.startswith('ALLOWED_HOSTS='):
            return line.split('=', 1)[1].strip().strip('\'"')
    return ''


def host_to_name(setting):
    '''A host name that a deployment with this ALLOWED_HOSTS accepts.'''
    entries = [e.strip() for e in (setting or '').split(',') if e.strip()]
    for loopback in ('localhost', '127.0.0.1'):
        if loopback in entries:
            return loopback
    for entry in entries:
        if entry == '*':
            return DEFAULT_HOST
        if entry.startswith('.'):
            # ".example.com" allows example.com and every subdomain
            return entry[1:]
        return entry
    return DEFAULT_HOST


def main():
    try:
        with open(ENV_FILE) as handle:
            env_file_text = handle.read()
    except OSError:
        env_file_text = ''
    host = host_to_name(allowed_hosts_setting(os.environ, env_file_text))
    request = urllib.request.Request(URL, headers={'Host': host})
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            return 0 if response.status == 200 else 1
    except Exception:
        return 1


if __name__ == '__main__':
    sys.exit(main())
