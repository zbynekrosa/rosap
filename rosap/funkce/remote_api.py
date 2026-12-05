"""Opt-in bounded HTTPS test client. No automatic jobs or remote code execution."""
import hashlib, json, os, re, ssl, tempfile, time, urllib.request
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from threading import Lock
from html import escape
PATH=Path('/data/remote-api.json')
LOCK=Lock()
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

def endpoint(value):
    if not isinstance(value,str) or len(value)>2048 or any(ord(c)<33 or ord(c)>126 for c in value): raise ValueError('Neplatná URL.')
    u=urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.fragment or u.port not in (None,443): raise ValueError('Vyžadována HTTPS URL bez hesla a fragmentu, port 443.')
    return value

def save(path,data):
    fd,p=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'w') as f: json.dump(data,f)
        os.replace(p,path)
    finally:
        if os.path.exists(p): os.unlink(p)

def config():
    try: return json.loads(PATH.read_text())
    except (OSError,ValueError): return {}

def execute(action,data):
    if not LOCK.acquire(False): raise ValueError('Jiný požadavek již probíhá.')
    try:
        cfg=config()
        if action=='status': return {'url':cfg.get('url',''),'configured':bool(cfg.get('key'))}
        if action=='forget': PATH.unlink(missing_ok=True); return {'configured':False}
        if action=='save':
            url=endpoint(data.get('url')); key=data.get('key')
            if not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key): raise ValueError('Zadejte platný testovací klíč (64 hex znaků).')
            save(PATH,{'url':url,'key':key}); return {'configured':True}
        if action not in ('get','post'): raise ValueError('Neznámá akce.')
        if not cfg.get('key'): raise ValueError('Nejprve uložte připojení.')
        url=endpoint(cfg['url']); u=urlsplit(url); payload=None
        if action=='get':
            n=data.get('limit',10)
            if type(n) is not int or not 1<=n<=100: raise ValueError('Dávka 1–100.')
            q=[(k,v) for k,v in parse_qsl(u.query) if k not in ('limit','offset')]+[('limit',n),('offset',0)]
            url=urlunsplit(u._replace(query=urlencode(q)))
        else: payload=b'{"test":true,"records":[{"id":1},{"id":2},{"id":3}]}'
        req=urllib.request.Request(url,data=payload,headers={'X-ROSAP-Test-Token':cfg['key'],'Accept':'application/json','Content-Type':'application/json'})
        start=time.monotonic()
        try:
            with urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context())).open(req,timeout=10) as r:
                raw=r.read(262145); status=r.status
            if len(raw)>262144: raise ValueError('Odpověď překročila limit.')
            result=json.loads(raw)
            if result.get('test') is not True: raise ValueError('Neplatná testovací odpověď.')
            if action=='get':
                rows=result.get('records'); count=len(rows) if isinstance(rows,list) else -1
                if count!=n or result.get('count')!=count or any(not isinstance(x,dict) or x.get('id')!=i for i,x in enumerate(rows,1)): raise ValueError('Nesouhlasí záznamy.')
            else:
                count=result.get('received')
                if count!=3 or result.get('stored') is not False or result.get('sha256')!=hashlib.sha256(payload).hexdigest(): raise ValueError('Nesouhlasí potvrzení přenosu.')
            return {'http':status,'count':count,'bytes':len(raw),'seconds':round(time.monotonic()-start,3)}
        except (OSError,ValueError,TypeError,AttributeError): raise ValueError('Test selhal: ověřte URL, klíč, certifikát a odpověď serveru.') from None
    finally: LOCK.release()

def render():
    return '''<div id="remote-api"><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Typ</th><th>HTTPS URL</th><th>Klíč</th><th>Dávka</th><th>Stav</th><th>Akce</th></tr></thead><tbody><tr><td>API TEST</td><td><input data-ra="url" type="url" autocomplete="off" aria-label="HTTPS URL"></td><td><input data-ra="key" type="password" autocomplete="new-password" aria-label="Klíč"></td><td><select data-ra="limit"><option>1</option><option selected>10</option><option>100</option></select></td><td data-ra="status">—</td><td><select data-ra="action"><option value="">Akce</option><option value="save">Uložit</option><option value="get">Test čtení</option><option value="post">Test odeslání</option><option value="forget">Odebrat připojení</option></select></td></tr></tbody></table></div><p data-ra="result" role="status">Pouze ruční test syntetických dat, bez automatické synchronizace.</p></div>'''
