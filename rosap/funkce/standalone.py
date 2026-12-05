"""Local standalone administrator accounts; no Home Assistant account modification."""
import hashlib, hmac, json, os, re, secrets, sqlite3, time
from threading import RLock
from pathlib import Path
from http.cookies import SimpleCookie
from autorizace import Identity, AuthorizationError

class Standalone:
    def __init__(self, path='/data/standalone/accounts.db'):
        self.path=Path(path); self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.lock=RLock(); self.sessions={}; self.attempts=[]
        with self.db() as db:
            db.execute('CREATE TABLE IF NOT EXISTS admins (name TEXT PRIMARY KEY, salt TEXT NOT NULL, digest TEXT NOT NULL, uid TEXT NOT NULL)')
        os.chmod(self.path, 0o600)
    def db(self):
        return sqlite3.connect(self.path, timeout=5)
    @staticmethod
    def digest(password,salt):
        return hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt), n=2**15,r=8,p=1,maxmem=64*1024*1024).hex()
    def names(self):
        with self.db() as db: return [r[0] for r in db.execute('SELECT name FROM admins ORDER BY name')]
    def change(self, data):
        name=data.get('name',''); action=data.get('action')
        if not isinstance(name,str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,64}',name): raise ValueError('Neplatné jméno (1–64 znaků, bez mezer).')
        with self.lock, self.db() as db:
            if action=='delete': db.execute('DELETE FROM admins WHERE name=?',(name,))
            elif action=='save':
                password=data.get('password','')
                if not isinstance(password,str) or not 16<=len(password)<=256: raise ValueError('Heslo musí mít 16–256 znaků.')
                salt=secrets.token_hex(16); digest=self.digest(password,salt)
                db.execute('INSERT INTO admins VALUES (?,?,?,?) ON CONFLICT(name) DO UPDATE SET salt=excluded.salt,digest=excluded.digest',(name,salt,digest,secrets.token_hex(16)))
            else: raise ValueError('Neplatná operace.')
            self.sessions={k:v for k,v in self.sessions.items() if v[0]!=name}
        return {'ok':True,'names':self.names()}
    def login(self,name,password):
        if not isinstance(name,str) or not isinstance(password,str) or len(name)>64 or len(password)>256: return None
        with self.lock:
            now=time.monotonic(); self.attempts=[t for t in self.attempts if now-t<60]
            if len(self.attempts)>=10: return None
            self.attempts.append(now)
            with self.db() as db: row=db.execute('SELECT salt,digest,uid FROM admins WHERE name=?',(name,)).fetchone()
            digest=self.digest(password,row[0] if row else '0'*32)
            if not row or not hmac.compare_digest(digest,row[1]): return None
            self.sessions={k:v for k,v in self.sessions.items() if v[2]>now}
            if len(self.sessions)>=128: self.sessions.pop(next(iter(self.sessions)))
            token=secrets.token_urlsafe(32); self.sessions[token]=(name,row[2],now+8*3600); return token
    def token(self,headers):
        try:
            c=SimpleCookie(); c.load(headers.get('Cookie','')); return c['rosap_session'].value
        except (KeyError,ValueError): return ''
    def identify(self,headers):
        with self.lock:
            v=self.sessions.get(self.token(headers))
            if not v or v[2]<=time.monotonic(): raise AuthorizationError('Přihlášení vyžadováno.')
            return Identity(v[1],('system-admin',))
    def logout(self,headers):
        with self.lock: self.sessions.pop(self.token(headers),None)
