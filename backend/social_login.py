"""Server-side social sign-in, independent of the admin repository importer."""
import base64
import hashlib
import secrets
import time
from urllib.parse import urlencode

import requests
from flask import abort, g, jsonify, redirect, request
from security import digest, normalize_email

PROVIDERS = {
    'google': ('https://accounts.google.com/o/oauth2/v2/auth', 'https://oauth2.googleapis.com/token', 'openid email profile'),
    'github': ('https://github.com/login/oauth/authorize', 'https://github.com/login/oauth/access_token', 'read:user user:email'),
}


def enabled(config):
    return [p for p in PROVIDERS if all(config.get(f'LOGIN_{p.upper()}_{k}') for k in ('CLIENT_ID', 'CLIENT_SECRET'))]


def fetch_identity(provider, config, code, verifier, callback):
    prefix = 'LOGIN_' + provider.upper() + '_'
    try:
        response = requests.post(PROVIDERS[provider][1], data={
            'client_id': config[prefix + 'CLIENT_ID'], 'client_secret': config[prefix + 'CLIENT_SECRET'],
            'code': code, 'code_verifier': verifier, 'redirect_uri': callback, 'grant_type': 'authorization_code',
        }, headers={'Accept': 'application/json'}, timeout=10, allow_redirects=False)
        response.raise_for_status()
        token = response.json().get('access_token')
        if not isinstance(token, str) or not token:
            raise ValueError('Provider did not authorize sign-in.')
        headers = {'Authorization': 'Bearer ' + token, 'Accept': 'application/json'}
        def get(url):
            result = requests.get(url, headers=headers, timeout=10, allow_redirects=False)
            result.raise_for_status()
            return result.json()
        if provider == 'google':
            # The access token comes directly from our code exchange, never the browser.
            profile = get('https://openidconnect.googleapis.com/v1/userinfo')
            email = normalize_email(profile.get('email'))
            if profile.get('email_verified') is not True:
                raise ValueError('Use an account with a verified email address.')
            # Google is not authoritative for arbitrary third-party email addresses.
            if not (email.endswith('@gmail.com') or profile.get('hd')):
                raise ValueError('For this Google email address, please use email-code sign-in.')
            subject = profile.get('sub')
        else:
            profile = get('https://api.github.com/user')
            emails = get('https://api.github.com/user/emails')
            verified = next((e for e in emails if e.get('primary') is True and e.get('verified') is True), None)
            if not verified:
                raise ValueError('Verify your primary GitHub email before signing in.')
            email = normalize_email(verified.get('email'))
            subject = str(profile.get('id') or '')
        if not isinstance(subject, str) or not subject or len(subject) > 255:
            raise ValueError('Provider identity could not be verified.')
        return subject, email, str(profile.get('name') or '')[:100]
    except (requests.RequestException, KeyError, TypeError, AttributeError):
        raise ValueError('Sign-in provider is unavailable. Try again or use an email code.') from None


def register(app, store, mode):
    with store.db() as db:
        db.executescript('''
        CREATE TABLE IF NOT EXISTS login_states (
          hash TEXT PRIMARY KEY, sid TEXT NOT NULL, provider TEXT NOT NULL,
          verifier TEXT NOT NULL, expires REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS social_identities (
          provider TEXT NOT NULL, subject TEXT NOT NULL, user_id INTEGER NOT NULL,
          PRIMARY KEY(provider,subject), FOREIGN KEY(user_id) REFERENCES people(id));
        ''')

    def callback_url(provider):
        origin = app.config['PUBLIC_ORIGIN'].rstrip('/')
        if app.config['DEMO']:
            origin = request.host_url.rstrip('/')
        return origin + '/auth/' + provider + '/callback'

    @app.post('/api/auth/social/<provider>/start')
    def social_login_start(provider):
        if provider not in enabled(app.config):
            abort(404)
        store.limit([(f"social:{g.user['id']}", 10, 300)])
        state, verifier = secrets.token_urlsafe(32), secrets.token_urlsafe(48)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b'=').decode()
        with store.db(immediate=True) as db:
            db.execute('DELETE FROM login_states WHERE expires<? OR sid=?', (time.time(), g.user['id']))
            db.execute('INSERT INTO login_states VALUES(?,?,?,?,?)', (digest(state), g.user['id'], provider, verifier, time.time()+300))
        return jsonify(url=PROVIDERS[provider][0]+'?'+urlencode({
            'client_id': app.config['LOGIN_'+provider.upper()+'_CLIENT_ID'],
            'redirect_uri': callback_url(provider), 'response_type': 'code',
            'scope': PROVIDERS[provider][2], 'state': state,
            'code_challenge': challenge, 'code_challenge_method': 'S256',
        }))

    @app.get('/auth/<provider>/callback')
    def social_login_callback(provider):
        if provider not in enabled(app.config):
            abort(404)
        try:
            state = request.args.get('state', '')
            if not g.user or not state or len(state) > 200:
                raise ValueError('Sign-in expired. Please try again.')
            with store.db(immediate=True) as db:
                flow = db.execute('SELECT * FROM login_states WHERE hash=? AND sid=? AND provider=? AND expires>?',
                    (digest(state), g.user['id'], provider, time.time())).fetchone()
                if flow:
                    db.execute('DELETE FROM login_states WHERE hash=?', (digest(state),))
            if not flow:
                raise ValueError('Sign-in expired. Please try again.')
            code = request.args.get('code', '')
            if request.args.get('error') or not code or len(code) > 4096:
                raise ValueError('Sign-in cancelled. Try again or use an email code.')
            subject, email, name = fetch_identity(provider, app.config, code, flow['verifier'], callback_url(provider))
            with store.db(immediate=True) as db:
                person = db.execute('SELECT p.* FROM social_identities s JOIN people p ON p.id=s.user_id WHERE s.provider=? AND s.subject=?', (provider, subject)).fetchone()
                if not person:
                    db.execute('INSERT OR IGNORE INTO people(email,name) VALUES(?,?)', (email, name))
                    person = db.execute('SELECT * FROM people WHERE email=?', (email,)).fetchone()
                    if not person['disabled']:
                        db.execute('INSERT INTO social_identities VALUES(?,?,?)', (provider, subject, person['id']))
                if person['disabled']:
                    raise ValueError('This account is unavailable. Contact the hub owner.')
                store.audit(db, person['id'], 'login.social', {'provider': provider})
            g.new_cookie, g.user = store.new_session(mode, person['id'], g.user['id'])
            return redirect('/')
        except ValueError:
            # Provider descriptions/tokens never enter URLs, HTML, or logs.
            return redirect('/signin?error=social')
