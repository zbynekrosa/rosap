"""Opt-in bounded HTTPS test client. Bounded test API monitoring; no remote code execution."""
import hashlib, json, os, re, ssl, tempfile, time, urllib.request
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from threading import Lock, RLock, Event, Thread
from urllib.error import HTTPError, URLError
import socket, uuid, datetime
import yaml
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

STATE_LOCK=RLock()
HISTORY_PATH=PATH.with_name('remote-api-history.json')
STATES={}
NEXT={}
WAKE=Event()
MAX_SERVICES=20

def services():
    cfg=config()
    if isinstance(cfg.get('services'),list): return cfg['services']
    if cfg.get('url') and cfg.get('key'):
        return [dict(cfg,id='legacy',name='API TEST',interval=60,enabled=True,notify=False)]
    return []

def history():
    try:
        v=json.loads(HISTORY_PATH.read_text()); return v[-200:] if isinstance(v,list) else []
    except (OSError,ValueError): return []

def now(): return datetime.datetime.now(datetime.timezone.utc).isoformat(timespec='seconds')

def public_row(c):
    s=STATES.get(c['id'],{})
    state='inactive' if not c.get('enabled',True) else s.get('state','unknown')
    if state in ('online','warning') and time.monotonic()-s.get('mono',0)>max(180,3*c.get('interval',60)): state='unknown'
    return {**{k:c.get(k) for k in ('id','name','url','limit','interval','enabled','notify','protocol','location')},'configured':True,'state':state,**{k:s.get(k) for k in ('http','seconds','checked','message','failures')}}

def snapshot(include_rows=True):
    with STATE_LOCK:
        rows=[public_row(c) for c in services()]
        summary={k:sum(r['state']==k for r in rows) for k in ('online','warning','offline','unknown','inactive')}
        summary['total']=len(rows)
        return {'summary':summary,**({'rows':rows,'history':history()} if include_rows else {})}

def notification(c,state):
    if not c.get('notify'): return
    token=os.environ.get('SUPERVISOR_TOKEN')
    if not token:
        with STATE_LOCK:
            if c['id'] in STATES: STATES[c['id']]['message'] += ' | Oznámení HA není dostupné.'
        return
    payload={'notification_id':'rosap_api_'+c['id'],'title':'ROSAP HA – API','message':c['name']+(' – spojení obnoveno.' if state=='online' else ' – spojení nedostupné (3 chyby).')}
    try:
        req=urllib.request.Request('http://supervisor/core/api/services/persistent_notification/create',data=json.dumps(payload).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
        with urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({})).open(req,timeout=5) as r: r.read(4096)
    except Exception:
        with STATE_LOCK:
            if c['id'] in STATES: STATES[c['id']]['message'] += ' | Oznámení HA se nepodařilo doručit.'

def record(c,d,action):
    notify=None
    with STATE_LOCK:
        if c not in services(): return
        prev=STATES.get(c['id'],{}); failures=0 if d['ok'] else prev.get('failures',0)+1
        alerted=prev.get('alerted')
        if alerted is None:
            last=next((x for x in reversed(history()) if x.get('id')==c['id']),{})
            alerted=last.get('state')=='offline'
        state='online' if d['ok'] else 'offline' if failures>=3 else 'warning'
        message=(('Manifest ověřen' if c.get('protocol')=='modular' else action.upper()+': '+str(d['count'])+' záznamů')+' | '+str(d['bytes'])+' B') if d['ok'] else d.get('error','Chyba')
        transition=(state=='offline' and not alerted) or (state=='online' and alerted)
        if transition:
            alerted=state=='offline'; notify=state
            events=history(); events.append({'time':now(),'id':c['id'],'name':c['name'],'state':state,'message':message})
            try: save(HISTORY_PATH,events[-200:])
            except OSError: pass
        STATES[c['id']]={'state':state,'failures':failures,'alerted':alerted,'checked':now(),'mono':time.monotonic(),'http':d.get('http'),'seconds':d.get('seconds'),'message':message}
    if notify: notification(c,notify)

def request(c,action,data):
    cfg=c
    url=endpoint(cfg['url']); u=urlsplit(url); payload=None
    modular=cfg.get('protocol')=='modular'
    if modular and action!='get': raise ValueError('Modulární API podporuje pouze GET manifest.')
    n=data.get('limit',cfg.get('limit',10))
    if type(n) is not int or not 1<=n<=100: raise ValueError('Dávka 1–100.')
    if modular:
        pass
    elif action=='get':
        q=[(k,v) for k,v in parse_qsl(u.query) if k not in ('limit','offset')]+[('limit',n),('offset',0)]
        url=urlunsplit(u._replace(query=urlencode(q)))
    else: payload=json.dumps({'test':True,'records':[{'id':i} for i in range(1,n+1)]},separators=(',',':')).encode('utf-8')
    req=urllib.request.Request(url,data=payload,headers={**({'X-ROSAP-Token':cfg['key'],'X-ROSAP-Location':cfg['location']} if modular else {'X-ROSAP-Test-Token':cfg['key']}),'Accept':'application/json','Content-Type':'application/json','User-Agent':'ROSAP-HA/0.1.32'})
    start=time.monotonic(); status=None
    def failure(message, code=None):
        return {'ok':False,'http':code if code is not None else status,'seconds':round(time.monotonic()-start,3),'error':message}
    try:
        with urllib.request.build_opener(NoRedirect(),urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context())).open(req,timeout=10) as r:
            status=r.status
            raw=r.read(262145)
        if len(raw)>262144: raise ValueError('Odpověď překročila limit.')
        result=json.loads(raw)
        if modular:
            if status!=200 or not isinstance(result,dict) or result.get('schema_version')!=1 or result.get('location_id')!=cfg['location'] or not isinstance(result.get('modules'),dict): raise ValueError('Neplatný manifest nebo identita lokality.')
            return {'ok':True,'http':status,'count':len(result['modules']),'bytes':len(raw),'seconds':round(time.monotonic()-start,3),'protocol':'modular'}
        if not isinstance(result,dict) or result.get('test') is not True: raise ValueError('Neplatná testovací odpověď.')
        if action=='get':
            rows=result.get('records'); count=len(rows) if isinstance(rows,list) else -1
            if count!=n or result.get('count')!=count or any(not isinstance(x,dict) or x.get('id')!=i for i,x in enumerate(rows,1)): raise ValueError('Nesouhlasí záznamy.')
        else:
            count=result.get('received')
            if count!=n or result.get('stored') is not False or result.get('sha256')!=hashlib.sha256(payload).hexdigest(): raise ValueError('Nesouhlasí potvrzení přenosu.')
        return {'ok':True,'http':status,'count':count,'bytes':len(raw),'seconds':round(time.monotonic()-start,3)}
    except HTTPError as exc:
        code=exc.code
        exc.close()
        return failure({401:'Neplatná autorizace.',403:'Přístup zamítnut: klíč nebo ochrana webu.',404:'API nenalezeno.',429:'Příliš mnoho požadavků.'}.get(code,'Přesměrování odmítnuto.' if 300<=code<400 else 'Vzdálený server vrátil HTTP chybu.'),code)
    except URLError as exc:
        reason=exc.reason
        if isinstance(reason,ssl.SSLCertVerificationError): return failure('Certifikát HTTPS nelze ověřit.')
        if isinstance(reason,ssl.SSLError): return failure('Chyba TLS.')
        if isinstance(reason,socket.gaierror): return failure('DNS: nelze přeložit adresu.')
        if isinstance(reason,TimeoutError): return failure('Vypršel časový limit připojení.')
        return failure('Síťové spojení se nepodařilo navázat.')
    except TimeoutError: return failure('Vypršel časový limit odpovědi.')
    except json.JSONDecodeError: return failure('Odpověď není platný JSON.')
    except UnicodeError: return failure('Odpověď má neplatné kódování.')
    except ValueError as exc:
        safe={'Neplatný manifest nebo identita lokality.','Odpověď překročila limit.','Neplatná testovací odpověď.','Nesouhlasí záznamy.','Nesouhlasí potvrzení přenosu.'}
        return failure(str(exc) if str(exc) in safe else 'Neplatná odpověď nebo požadavek.')
    except (OSError,TypeError,AttributeError): return failure('Chyba při čtení nebo kontrole odpovědi.')

def modular_url(value,location):
    url=endpoint(value); u=urlsplit(url); q=parse_qsl(u.query,keep_blank_values=True)
    if not u.path.endswith('/admin-post.php') or len(q)!=len(dict(q)) or dict(q).get('action')!='rosap_modular_api' or dict(q).get('module','manifest')!='manifest' or dict(q).get('rosap_location',location)!=location or set(dict(q))-{'action','module','rosap_location'}:
        raise ValueError('Použijte úplnou URL modulárního manifestu z ROSAP Web.')
    return url

def import_code(raw):
    if not isinstance(raw,str) or not raw.strip() or len(raw)>8192: raise ValueError('Vložte připojovací JSON/YAML do 8192 znaků.')
    try:
        # Reject aliases and anchors before safe parsing to avoid expansion.
        if any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken)) for t in yaml.scan(raw)): raise ValueError()
        v=yaml.safe_load(raw)
        if not isinstance(v,dict) or v.get('method')!='GET' or not isinstance(v.get('headers'),dict): raise ValueError()
        h=v['headers']; location=h['X-ROSAP-Location']; key=h['X-ROSAP-Token']
        if not isinstance(location,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,80}',location) or not isinstance(key,str) or not re.fullmatch('[0-9a-f]{64}',key): raise ValueError()
        interval=v.get('interval_sec',60)
        if type(interval) is not int or not 60<=interval<=3600: raise ValueError()
        return dict(url=modular_url(v['url'],location),location=location,key=key,protocol='modular',interval=interval)
    except (ValueError,TypeError,KeyError,yaml.YAMLError,RecursionError): raise ValueError('Neplatný připojovací JSON/YAML ROSAP Web.') from None

def execute(action,data):
    if action=='summary': return snapshot(False)
    if action=='status': return snapshot()
    if action=='import':
        data={**import_code(data.get('code')), 'name':'ROSAP Web','enabled':True,'notify':False,'limit':10}
        action='save'
    ident=data.get('id')
    with STATE_LOCK:
        rows=services(); cfg=next((x for x in rows if x['id']==ident),None)
        if action=='forget':
            if cfg is None: raise ValueError('Připojení nenalezeno.')
            save(PATH,{'services':[x for x in rows if x['id']!=ident]}); STATES.pop(ident,None); NEXT.pop(ident,None); WAKE.set(); return snapshot()
        if action=='save':
            if ident and cfg is None: raise ValueError('Připojení nenalezeno.')
            if cfg is None and len(rows)>=MAX_SERVICES: raise ValueError('Nejvýše 20 připojení.')
            protocol=data.get('protocol',cfg.get('protocol','test') if cfg else 'modular')
            if protocol not in ('test','modular'): raise ValueError('Neplatný typ API.')
            location=data.get('location',cfg.get('location','') if cfg else '')
            if protocol=='modular' and (not isinstance(location,str) or not re.fullmatch('[a-zA-Z0-9_-]{1,80}',location)): raise ValueError('Zadejte identifikátor lokality z ROSAP Web.')
            if protocol=='test': location=''
            url=modular_url(data.get('url'),location) if protocol=='modular' else endpoint(data.get('url')); key=data.get('key','').strip() if isinstance(data.get('key',''),str) else ''
            if not key and cfg and url==cfg['url'] and protocol==cfg.get('protocol','test') and location==cfg.get('location',''): key=cfg['key']
            if not re.fullmatch('[0-9a-f]{64}',key): raise ValueError('Zadejte platný API klíč (64 hex znaků).')
            name=data.get('name','').strip() if isinstance(data.get('name'),str) else ''
            limit=data.get('limit',10); interval=data.get('interval',60)
            if not name or len(name)>80: raise ValueError('Název 1–80 znaků.')
            if type(limit) is not int or not 1<=limit<=100: raise ValueError('Dávka 1–100.')
            if type(interval) is not int or not 60<=interval<=3600: raise ValueError('Interval 60–3600 s.')
            if type(data.get('enabled')) is not bool or type(data.get('notify')) is not bool: raise ValueError('Neplatné nastavení monitoringu.')
            ident=ident or uuid.uuid4().hex
            new=dict(transfer=cfg.get('transfer',{}) if cfg and url==cfg['url'] and location==cfg.get('location') and protocol==cfg.get('protocol') else {},id=ident,name=name,url=url,key=key,protocol=protocol,location=location,limit=limit,interval=interval,enabled=data['enabled'],notify=data['notify'])
            save(PATH,{'services':[x for x in rows if x['id']!=ident]+[new]}); STATES.pop(ident,None); NEXT.pop(ident,None); WAKE.set(); return snapshot()
        if action not in ('get','post') or cfg is None: raise ValueError('Nejprve uložte připojení.')
    if not LOCK.acquire(False): raise ValueError('Jiný požadavek již probíhá. Zkuste znovu.')
    try:
        d=request(cfg,action,data); record(cfg,d,action)
        with STATE_LOCK: NEXT[ident]=time.monotonic()+cfg.get('interval',60)
        return {**d,**snapshot()}
    finally: LOCK.release()

def monitor_once():
    if not LOCK.acquire(False): return
    try:
        with STATE_LOCK:
            due=[c for c in services() if c.get('enabled',True) and NEXT.get(c['id'],0)<=time.monotonic()]
            c=min(due,key=lambda x:NEXT.get(x['id'],0)) if due else None
        if c:
            try: d=request(c,'get',{'limit':1})
            except Exception: d={'ok':False,'error':'Kontrola připojení selhala.'}
            record(c,d,'get')
            with STATE_LOCK: NEXT[c['id']]=time.monotonic()+c.get('interval',60)
    finally: LOCK.release()

def worker():
    while True:
        try: monitor_once()
        except Exception: pass
        WAKE.wait(2); WAKE.clear()

def start_monitor(): Thread(target=worker,daemon=True,name='rosap-api-monitor').start()

def render(view='nastaveni'):
    return '''<div id="remote-api" data-view="'''+escape(view,quote=True)+'''"><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Název</th><th>HTTPS URL</th><th>Klíč</th><th>Typ / lokalita</th><th>Interval (s)</th><th>Monitoring</th><th>Ozn. HA</th><th>HTTP</th><th>Odezva</th><th>Posl. kontrola</th><th>Stav</th><th>Akce</th></tr></thead><tbody data-ra="rows"></tbody></table></div><button type="button" data-ra="add">Připojit ručně</button> <button type="button" data-ra="import-open">Připojit JSON / YAML</button><div data-ra="import-panel" hidden><label>Připojovací kód z ROSAP Web<br><textarea data-ra="code" rows="6" maxlength="8192" autocomplete="off" spellcheck="false" style="width:100%"></textarea></label><button type="button" data-ra="import-save">Uložit připojení</button> <button type="button" data-ra="import-cancel">Zrušit</button></div><span data-ra="counts" style="margin-left:12px"></span><p data-ra="result" role="status">Modulární API: manifest a volitelné přenosy souborů. Starší TEST: 1 syntetický záznam.</p><details class="rosap-local-banner"><summary>Historie výpadků a obnovení</summary><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Čas</th><th>API</th><th>Stav</th><th>Výsledek</th></tr></thead><tbody data-ra="history"></tbody></table></div></details></div>'''
