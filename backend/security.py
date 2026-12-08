"""Small server-side identity boundary shared by every project."""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlparse

import requests

OWNER_EMAIL = 'info.punith@gmail.com'
EMAIL_RE = re.compile(r'^[a-z0-9.!#$%&\'*+/=?^_`{|}~-]+@[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?\.[a-z]{2,63}$')


def normalize_email(value):
    value = str(value or '').strip().lower()
    if len(value) > 254 or not EMAIL_RE.fullmatch(value):
        raise ValueError('Enter a valid email address.')
    return value


def digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


class Store:
    def __init__(self, path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.db() as db:
            db.executescript('''
            PRAGMA journal_mode=WAL;
            CREATE TABLE IF NOT EXISTS people(id INTEGER PRIMARY KEY, email TEXT UNIQUE NOT NULL,
                name TEXT NOT NULL DEFAULT '', is_admin INTEGER NOT NULL DEFAULT 0, disabled INTEGER NOT NULL DEFAULT 0);
            CREATE TABLE IF NOT EXISTS sessions(id TEXT PRIMARY KEY, csrf TEXT NOT NULL, user_id INTEGER,
                expires REAL NOT NULL, mode TEXT NOT NULL, FOREIGN KEY(user_id) REFERENCES people(id));
            CREATE TABLE IF NOT EXISTS challenges(id TEXT PRIMARY KEY, sid TEXT NOT NULL, email TEXT NOT NULL,
                purpose TEXT NOT NULL, code_hash TEXT NOT NULL, expires REAL NOT NULL, attempts INTEGER DEFAULT 0,
                used INTEGER DEFAULT 0, created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS rate_events(bucket TEXT NOT NULL, created REAL NOT NULL);
            CREATE INDEX IF NOT EXISTS rate_bucket ON rate_events(bucket,created);
            CREATE TABLE IF NOT EXISTS grants(sid TEXT NOT NULL, slug TEXT NOT NULL, expires REAL NOT NULL,
                PRIMARY KEY(sid,slug));
            CREATE TABLE IF NOT EXISTS projects(slug TEXT PRIMARY KEY,title TEXT NOT NULL, description TEXT NOT NULL,
                category TEXT NOT NULL, completion_date TEXT, contributors TEXT NOT NULL DEFAULT '[]',
                source_url TEXT, source_public INTEGER NOT NULL DEFAULT 0, state TEXT NOT NULL DEFAULT 'active');
            CREATE TABLE IF NOT EXISTS assignments(user_id INTEGER NOT NULL,slug TEXT NOT NULL,
                PRIMARY KEY(user_id,slug), FOREIGN KEY(user_id) REFERENCES people(id));
            CREATE TABLE IF NOT EXISTS settings(key TEXT PRIMARY KEY,value TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY,at REAL NOT NULL,actor INTEGER,
                action TEXT NOT NULL,details TEXT NOT NULL);
            CREATE TABLE IF NOT EXISTS reports(id TEXT PRIMARY KEY,user_id INTEGER NOT NULL,slug TEXT NOT NULL,
                title TEXT NOT NULL,data TEXT NOT NULL,created REAL NOT NULL);
            CREATE TABLE IF NOT EXISTS captcha_tokens(hash TEXT PRIMARY KEY,created REAL NOT NULL);
            ''')
            columns={row[1] for row in db.execute('PRAGMA table_info(people)')}
            if 'phone' not in columns:
                db.execute("ALTER TABLE people ADD COLUMN phone TEXT NOT NULL DEFAULT ''")
            if 'profile_completed' not in columns:
                db.execute('ALTER TABLE people ADD COLUMN profile_completed INTEGER NOT NULL DEFAULT 0')
                db.execute("UPDATE people SET profile_completed=1 WHERE trim(name)!=''")
            db.execute('INSERT OR IGNORE INTO people(email,name,is_admin) VALUES(?,?,1)', (OWNER_EMAIL,'Punith'))
            db.execute('UPDATE people SET is_admin=1,disabled=0 WHERE email=?', (OWNER_EMAIL,))
            # One transaction carries existing access and reports to canonical URLs.
            for old,new in (('imperium','callscope'),('ecoanalyzer','terralens')):
                if db.execute('SELECT 1 FROM projects WHERE slug=?',(old,)).fetchone():
                    if db.execute('SELECT 1 FROM projects WHERE slug=?',(new,)).fetchone():
                        raise RuntimeError('Project slug migration conflict; existing data was preserved.')
                    db.execute('UPDATE projects SET slug=? WHERE slug=?',(new,old))
                    for table in ('assignments','grants','reports'):
                        db.execute(f'UPDATE {table} SET slug=? WHERE slug=?',(new,old))
                    db.execute('UPDATE challenges SET purpose=? WHERE purpose=?',(new,old))
                    rows=db.execute('SELECT DISTINCT bucket FROM rate_events').fetchall()
                    for row in rows:
                        bucket=row[0]
                        if bucket.endswith(':'+old):
                            db.execute('UPDATE rate_events SET bucket=? WHERE bucket=?',(bucket[:-len(old)]+new,bucket))
            seed = [
                ('terralens','TerraLens','Explore vegetation, water, and land cover in uploaded images. Compare indices, inspect classifications, and download your results.','Earth & environment',None,'[]','https://github.com/Punith-0/Image-Processing-',1,'active'),
                ('callscope','CallScope','Review call transcripts against a rubric, inspect quoted evidence, and keep a human decision on every finding.','Conversation intelligence',None,'[]',None,0,'active'),
                ('signallab','SignalLab','Experiment with a traffic-light Q-learning agent. Explore the simulation, code, learning process, and classroom tools.','Reinforcement learning',None,'[]',None,0,'active'),
                ('next','The next idea','A new project is on the way.','On the horizon',None,'[]',None,0,'coming_soon'),
            ]
            db.executemany('INSERT OR IGNORE INTO projects VALUES(?,?,?,?,?,?,?,?,?)', seed)
            # Rename original defaults once, preserving later administrator customizations.
            if not db.execute("SELECT 1 FROM settings WHERE key='identity_v2'").fetchone():
                db.execute("UPDATE projects SET title='TerraLens' WHERE slug='terralens' AND title='EcoAnalyzer'")
                db.execute("UPDATE projects SET title='CallScope' WHERE slug='callscope' AND title='Imperium CBC'")
                db.execute("INSERT INTO settings VALUES('identity_v2','1')")
            db.execute('INSERT OR IGNORE INTO settings VALUES(?,?)',('profile',json.dumps({'name':'Punith','bio':'A space for projects, experiments, and ideas.','github':'https://github.com/Punith-0'})))

    @contextmanager
    def db(self, immediate=False):
        db = sqlite3.connect(self.path,timeout=10)
        db.row_factory = sqlite3.Row
        db.execute('PRAGMA foreign_keys=ON')
        try:
            if immediate:
                db.execute('BEGIN IMMEDIATE')
            yield db
            db.commit()
        except Exception:
            db.rollback()
            raise
        finally:
            db.close()

    def audit(self,db,actor,action,details):
        db.execute('INSERT INTO audit(at,actor,action,details) VALUES(?,?,?,?)',(time.time(),actor,action,json.dumps(details)))

    def session(self, raw, mode):
        if not raw:
            return None
        with self.db() as db:
            row = db.execute('SELECT s.*,p.email,p.name,p.phone,p.profile_completed,p.is_admin,p.disabled FROM sessions s LEFT JOIN people p ON p.id=s.user_id WHERE s.id=? AND s.mode=? AND s.expires>?',(digest(raw),mode,time.time())).fetchone()
            return dict(row) if row and not row['disabled'] else None

    def new_session(self,mode,user_id=None,old_sid=None):
        raw,csrf = secrets.token_urlsafe(32),secrets.token_urlsafe(32)
        with self.db(immediate=True) as db:
            if old_sid:
                db.execute('DELETE FROM grants WHERE sid=?',(old_sid,))
                db.execute('DELETE FROM sessions WHERE id=?',(old_sid,))
                db.execute('UPDATE challenges SET used=1 WHERE sid=?',(old_sid,))
            db.execute('INSERT INTO sessions VALUES(?,?,?,?,?)',(digest(raw),csrf,user_id,time.time()+8*3600,mode))
        return raw, self.session(raw,mode)

    def can_manage(self,user,slug):
        if user and user.get('is_admin'):
            return True
        if not user or not user.get('user_id'):
            return False
        with self.db() as db:
            return bool(db.execute('SELECT 1 FROM assignments WHERE user_id=? AND slug=?',(user['user_id'],slug)).fetchone())

    def granted(self,user,slug):
        if not user or not user.get('user_id'):
            return False
        with self.db() as db:
            return bool(db.execute("SELECT 1 FROM grants g JOIN projects p ON p.slug=g.slug WHERE g.sid=? AND g.slug=? AND g.expires>? AND p.state='active'",(user['id'],slug,time.time())).fetchone())

    def limit(self,buckets):
        now = time.time()
        with self.db(immediate=True) as db:
            db.execute('DELETE FROM rate_events WHERE created<?',(now-86400,))
            for bucket,maximum,window in buckets:
                count = db.execute('SELECT COUNT(*) FROM rate_events WHERE bucket=? AND created>?',(bucket,now-window)).fetchone()[0]
                if count>=maximum:
                    raise ValueError('Too many requests. Please wait before trying again.')
            db.executemany('INSERT INTO rate_events VALUES(?,?)',[(b[0],now) for b in buckets])


class Identity:
    def __init__(self,store,config):
        self.store,self.config=store,config

    def otp_hash(self,challenge,code):
        return hmac.new(self.config['SECRET_KEY'].encode(),(challenge+':'+code).encode(),hashlib.sha256).hexdigest()

    def captcha(self,token,remote_ip):
        if self.config['DEMO']:
            if token != 'local-preview':
                raise ValueError('Confirm the local preview checkbox.')
            return
        if not isinstance(token,str) or not token or len(token)>10000:
            raise ValueError('Please complete reCAPTCHA.')
        token_hash=digest(token)
        with self.store.db() as db:
            if db.execute('SELECT 1 FROM captcha_tokens WHERE hash=?',(token_hash,)).fetchone():
                raise ValueError('reCAPTCHA expired. Please try it again.')
        mode=self.config.get('RECAPTCHA_MODE','enterprise')
        try:
            if mode=='enterprise':
                project=self.config['RECAPTCHA_PROJECT_ID']
                response=requests.post(f'https://recaptchaenterprise.googleapis.com/v1/projects/{project}/assessments',params={'key':self.config['RECAPTCHA_API_KEY']},json={'event':{'token':token,'siteKey':self.config['RECAPTCHA_SITE_KEY'],'userIpAddress':remote_ip}},timeout=12)
                response.raise_for_status()
                props=response.json().get('tokenProperties',{})
                valid=props.get('valid') is True
                hostname=props.get('hostname')
                created=props.get('createTime','')
            else:
                response=requests.post('https://www.google.com/recaptcha/api/siteverify',data={'secret':self.config['RECAPTCHA_SECRET_KEY'],'response':token,'remoteip':remote_ip},timeout=12)
                response.raise_for_status()
                body=response.json()
                valid=body.get('success') is True
                hostname=body.get('hostname')
                created=body.get('challenge_ts','')
            from datetime import datetime
            stamp=datetime.fromisoformat(created.replace('Z','+00:00')).timestamp()
            if not valid or hostname!=urlparse(self.config['PUBLIC_ORIGIN']).hostname or not -30 <= time.time()-stamp <= 120:
                raise ValueError('reCAPTCHA could not be verified. Please try again.')
            with self.store.db(immediate=True) as db:
                db.execute('DELETE FROM captcha_tokens WHERE created<?',(time.time()-600,))
                try:
                    db.execute('INSERT INTO captcha_tokens VALUES(?,?)',(token_hash,time.time()))
                except sqlite3.IntegrityError:
                    raise ValueError('reCAPTCHA has already been used.')
        except (requests.RequestException, KeyError, TypeError, AttributeError):
            raise ValueError('reCAPTCHA service is unavailable. Please retry shortly.') from None

    def issue(self,user,email,purpose,remote_ip,captcha_token=None):
        email=normalize_email(email)
        self.store.limit([(f'ip:{remote_ip}',20,3600),(f'email:{email}',8,3600),(f'cooldown:{email}:{purpose}',1,30)])
        self.captcha(captcha_token,remote_ip)
        challenge=secrets.token_urlsafe(24)
        code=f'{secrets.randbelow(1000000):06d}'
        with self.store.db(immediate=True) as db:
            person=db.execute('SELECT disabled FROM people WHERE email=?',(email,)).fetchone()
            if person and person['disabled']:
                raise ValueError('This account is unavailable. Contact the hub owner.')
            db.execute('UPDATE challenges SET used=1 WHERE sid=? AND purpose=?',(user['id'],purpose))
            if purpose!='login':
                db.execute('DELETE FROM grants WHERE sid=? AND slug=?',(user['id'],purpose))
            db.execute('INSERT INTO challenges(id,sid,email,purpose,code_hash,expires,created) VALUES(?,?,?,?,?,?,?)',(challenge,user['id'],email,purpose,self.otp_hash(challenge,code),time.time()+300,time.time()))
        if not self.config['DEMO']:
            label='sign in to Punith’s Project Hub' if purpose=='login' else f'open {purpose} in Punith’s Project Hub'
            try:
                response=requests.post('https://api.brevo.com/v3/smtp/email',headers={'api-key':self.config['BREVO_API_KEY'],'accept':'application/json'},json={'sender':{'email':self.config['BREVO_SENDER_EMAIL'],'name':self.config.get('BREVO_SENDER_NAME','Punith Project Hub')},'to':[{'email':email}],'subject':'Your Project Hub verification code','textContent':f'Your code to {label} is {code}. It expires in 5 minutes and works once. If you did not request this, ignore this email.'},timeout=15)
                response.raise_for_status()
            except requests.RequestException:
                with self.store.db() as db:
                    db.execute('UPDATE challenges SET used=1 WHERE id=?',(challenge,))
                raise ValueError('Email could not be sent. Please retry shortly.') from None
        result={'challenge_id':challenge,'expires_in':300}
        if self.config['DEMO']:
            result['preview_code']=code
        return result

    def verify(self,user,challenge,code,purpose):
        if not isinstance(challenge,str) or not 1<=len(challenge)<=100:
            raise ValueError('Request a new verification code.')
        error=None
        result=None
        with self.store.db(immediate=True) as db:
            row=db.execute('SELECT * FROM challenges WHERE id=? AND sid=? AND purpose=?',(challenge,user['id'],purpose)).fetchone()
            if not row or row['used'] or row['expires']<time.time() or row['attempts']>=5:
                error='Code expired or already used. Request a new code.'
            else:
                db.execute('UPDATE challenges SET attempts=attempts+1 WHERE id=?',(challenge,))
                if not re.fullmatch(r'\d{6}',str(code)) or not hmac.compare_digest(row['code_hash'],self.otp_hash(challenge,str(code))):
                    error='That code is incorrect.'
                elif purpose!='login' and row['email']!=user.get('email'):
                    error='This code belongs to a different account.'
                else:
                    db.execute('UPDATE challenges SET used=1 WHERE id=?',(challenge,))
                    if purpose=='login':
                        db.execute('INSERT OR IGNORE INTO people(email) VALUES(?)',(row['email'],))
                        person=db.execute('SELECT * FROM people WHERE email=?',(row['email'],)).fetchone()
                        if person['disabled']:
                            error='This account is unavailable.'
                        else:
                            result=person['id']
                    else:
                        db.execute('INSERT OR REPLACE INTO grants VALUES(?,?,?)',(user['id'],purpose,time.time()+1800))
                        result=True
        if error:
            raise ValueError(error)
        return result

