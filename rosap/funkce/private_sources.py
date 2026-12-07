"""Administrator-managed HTTPS sources; no installation or extraction."""
import hashlib
import http.client
import ipaddress
import json
import os
import re
import socket
import ssl
import tempfile
from pathlib import Path
from threading import RLock
from urllib.parse import urlsplit
import yaml

ROOT = Path('/data/private_sources')
LOCK = RLock()
LIMIT = 32 * 1024 * 1024
FIELDS = {'name', 'url', 'authentication', 'sha256', 'filename', 'project', 'version'}


def clean(data):
    if not isinstance(data, dict) or set(data) - FIELDS:
        raise ValueError('Nepovolená konfigurace.')
    if any(not isinstance(v, str) for v in data.values()):
        raise ValueError('Hodnoty musí být text.')
    d = {k: data.get(k, '').strip() for k in FIELDS}
    if not re.fullmatch(r'[\w .-]{1,80}', d['name']):
        raise ValueError('Neplatný název.')
    u = urlsplit(d['url'])
    if len(d['url']) > 2048 or u.scheme != 'https' or not u.hostname or u.username or u.password or u.fragment or u.port not in (None, 443) or any(ord(c)<33 or ord(c)>126 for c in d['url']):
        raise ValueError('Použijte HTTPS URL bez přihlašovacích údajů, port 443.')
    if d['authentication'] not in ('none','bearer','rosap_token'):
        raise ValueError('Nepodporovaná autentizace.')
    if not re.fullmatch(r'[a-fA-F0-9]{64}', d['sha256']):
        raise ValueError('Zadejte očekávaný SHA-256.')
    d['sha256'] = d['sha256'].lower()
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,150}\.(zip|tar\.gz)', d['filename']):
        raise ValueError('Zadejte název ZIP nebo TAR.GZ.')
    if d['project'] and not re.fullmatch(r'[a-z][a-z0-9_]{0,39}',d['project']): raise ValueError('Neplatný identifikátor projektu.')
    if d['version'] and (len(d['version'])>64 or not re.fullmatch(r'[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9]+)*',d['version'])): raise ValueError('Neplatná verze balíčku.')
    if bool(d['project']) != bool(d['version']): raise ValueError('Pro přiřazení vyplňte projekt i verzi.')
    return d


def parse_code(raw):
    if not isinstance(raw,str) or len(raw)>8192:
        raise ValueError('Konfigurace je příliš dlouhá.')
    if any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken,yaml.tokens.TagToken)) for t in yaml.scan(raw)):
        raise ValueError('YAML aliasy, kotvy a tagy nejsou povoleny.')
    return clean(yaml.safe_load(raw))


def prepare():
    ROOT.mkdir(mode=0o700,parents=True,exist_ok=True)
    (ROOT/'downloads').mkdir(mode=0o700,exist_ok=True)


def load():
    p=ROOT/'sources.json'
    return json.loads(p.read_text()) if p.exists() else {}


def save(items):
    fd, tmp=tempfile.mkstemp(dir=ROOT)
    try:
        with os.fdopen(fd,'w') as f: json.dump(items,f,ensure_ascii=False)
        os.replace(tmp,ROOT/'sources.json')
    finally:
        Path(tmp).unlink(missing_ok=True)


class PinnedHTTPS(http.client.HTTPSConnection):
    def connect(self):
        addresses=socket.getaddrinfo(self.host,443,type=socket.SOCK_STREAM)
        if not addresses or any(not ipaddress.ip_address(a[4][0]).is_global for a in addresses):
            raise ValueError('Pilot podporuje pouze veřejně směrovatelné HTTPS servery.')
        family, typ, proto, _, addr=addresses[0]
        sock=socket.socket(family,typ,proto)
        sock.settimeout(8)
        try:
            sock.connect(addr)
            self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except BaseException:
            sock.close(); raise


def timestamp():
    from datetime import datetime, timezone
    return datetime.now(timezone.utc).isoformat()


def transfer(d,secret,download,destination=None):
    u=urlsplit(d['url']); headers={'Accept-Encoding':'identity'}
    if d['authentication']!='none':
        if not secret: raise ValueError('Chybí přístupový klíč.')
        headers['Authorization' if d['authentication']=='bearer' else 'X-ROSAP-Token']=('Bearer ' if d['authentication']=='bearer' else '')+secret
    conn=PinnedHTTPS(u.hostname,443,timeout=8,context=ssl.create_default_context())
    tmp=None
    try:
        path=u.path or '/'
        if u.query: path+='?'+u.query
        conn.request('GET',path,headers=headers)
        r=conn.getresponse()
        if r.status!=200: raise ValueError('Server odmítl požadavek (HTTP %d).'%r.status)
        if r.getheader('Content-Encoding','identity').lower()!='identity': raise ValueError('Nepodporované kódování odpovědi.')
        length=r.getheader('Content-Length')
        if length and (not length.isdecimal() or int(length)>LIMIT): raise ValueError('Nepovolená velikost souboru.')
        if not download: return {'message':'HTTPS spojení ověřeno; obsah zatím neověřen.', 'http_status':200, 'authentication':d['authentication'], 'verified_at':timestamp()}
        dest=destination if destination is not None else ROOT/'downloads'/d['filename']
        if dest.exists(): raise ValueError('Soubor již existuje; nepřepisuji.')
        fd,tmp=tempfile.mkstemp(dir=dest.parent)
        h=hashlib.sha256(); size=0
        import time
        deadline=time.monotonic()+120
        with os.fdopen(fd,'wb') as f:
            while True:
                if time.monotonic()>deadline: raise ValueError('Časový limit stahování.')
                b=r.read1(65536)
                if not b: break
                size+=len(b)
                if size>LIMIT: raise ValueError('Soubor překročil 32 MiB.')
                h.update(b); f.write(b)
        if not size or (length and size!=int(length)) or h.hexdigest()!=d['sha256']: raise ValueError('Nesouhlasí velikost nebo SHA-256.')
        with open(tmp,'rb') as f: magic=f.read(4)
        if (d['filename'].endswith('.zip') and magic[:2]!=b'PK') or (d['filename'].endswith('.tar.gz') and magic[:2]!=b'\x1f\x8b'): raise ValueError('Soubor neodpovídá formátu.')
        if destination is not None:
            from file_transfer import validate_archive
            validate_archive(d['filename'],Path(tmp).read_bytes())
        os.link(tmp,dest)
        return {'message':'Balíček stažen; SHA-256 souhlasí.', 'size':size, 'sha256':h.hexdigest(), 'path':str(dest), 'http_status':200, 'authentication':d['authentication'], 'verified_at':timestamp()}
    finally:
        conn.close()
        if tmp: Path(tmp).unlink(missing_ok=True)


def direct_path(cfg,create=False):
    from file_transfer import directory
    parent=ROOT/'downloads'/cfg['project']/cfg['sha256']
    if create: directory(parent,True)
    return parent/cfg['filename']

def direct_receipts(project):
    from file_transfer import history, directory, valid_name, valid_hash
    seen={}
    for e in history():
        if e.get('action')!='files_direct_download' or e.get('project')!=project or not e.get('ok') or not valid_hash(e.get('sha256')) or not valid_name(e.get('file')) or not e.get('path'): continue
        p=Path(e['path'])
        try:
            if not p.is_relative_to(ROOT/'downloads') or p.name!=e['file']: continue
            directory(p.parent)
            if not p.is_file() or p.is_symlink() or p.stat().st_size!=e['size']: continue
        except (ValueError,OSError,TypeError): continue
        seen[(e['connection'],e['sha256'],e['file'])]=e
    return seen

def direct_catalog(items,project):
    if not isinstance(project,str) or not re.fullmatch(r'[a-z][a-z0-9_]{0,39}',project): raise ValueError('Neplatný projekt.')
    out=[]; receipts=direct_receipts(project)
    for value in items.values():
        cfg=value['config']
        if cfg.get('project')!=project or not cfg.get('version'): continue
        cfg=clean(cfg); key=(cfg['name'],cfg['sha256'],cfg['filename']); receipt=receipts.pop(key,None)
        out.append({k:cfg[k] for k in ('name','filename','version','sha256','authentication','project')}|{'configured':True,'stored':bool(receipt),'path':receipt.get('path') if receipt else None})
    for (name,sha,filename),e in receipts.items():
        out.append({'name':name,'filename':filename,'version':e.get('version'),'sha256':sha,'project':project,'configured':False,'stored':True,'path':e.get('path')})
    return out

def direct_read(data):
    from file_transfer import require, directory
    project=data.get('project'); name=data.get('name'); sha=data.get('sha256'); filename=data.get('filename')
    require(isinstance(project,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,39}',project) and all(isinstance(v,str) for v in (name,sha,filename)),'Neplatný soubor.')
    e=direct_receipts(project).get((name,sha,filename)); require(e is not None,'Soubor není v evidenci tohoto projektu.')
    p=Path(e['path']); directory(p.parent); require(p.is_file() and not p.is_symlink() and 0<p.stat().st_size<=LIMIT,'Neplatný místní soubor.')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f: raw=f.read(LIMIT+1)
    require(len(raw)==e['size'] and hashlib.sha256(raw).hexdigest()==sha,'Kontrolní součet nesouhlasí.')
    return raw


def project_download(items,data):
    import time
    from file_transfer import record, history, require, validate_archive, directory
    start=time.monotonic()
    name=data.get('name'); project=data.get('project')
    require(isinstance(name,str) and name in items,'Zdroj nenalezen.')
    cfg=clean(items[name]['config']); require(cfg['project'] and cfg['project']==project and cfg['version'],'Zdroj není přiřazen tomuto projektu.')
    require(data.get('sha256')==cfg['sha256'] and data.get('version')==cfg['version'],'Zdroj se změnil; obnovte seznam.')
    require(data.get('confirmed') is True,'Potvrďte stažení.')
    require(len(history())<10000,'Historie dosáhla limitu.')
    dest=direct_path(cfg,True)
    c={'id':'direct-'+hashlib.sha256(name.encode()).hexdigest()[:32],'name':name,'protocol':'direct','location':None}
    try:
        if dest.exists() or dest.is_symlink():
            require(not dest.is_symlink() and dest.is_file() and 0<dest.stat().st_size<=LIMIT,'Neplatný místní soubor.')
            raw=dest.read_bytes(); require(hashlib.sha256(raw).hexdigest()==cfg['sha256'],'Místní soubor má jiný SHA-256; zachován pro kontrolu.')
            validate_archive(cfg['filename'],raw)
            result={'message':'Shodný soubor – bez nové kopie.','size':len(raw),'sha256':cfg['sha256'],'path':str(dest),'duplicate':True}
        else:
            # Reuse a verified legacy copy if it exists; no second active copy is created.
            legacy=ROOT/'downloads'/cfg['filename']
            if legacy.is_file() and not legacy.is_symlink() and 0<legacy.stat().st_size<=LIMIT and hashlib.sha256(legacy.read_bytes()).hexdigest()==cfg['sha256']:
                validate_archive(cfg['filename'],legacy.read_bytes())
                result={'message':'Shodný existující archiv – bez nové kopie.','size':legacy.stat().st_size,'sha256':cfg['sha256'],'path':str(legacy),'duplicate':True}
            else: result=transfer(cfg,items[name].get('secret',''),True,dest)
        result.update(filename=cfg['filename'],project=project,version=cfg['version'])
        record(c,'files_direct_download',start,result); return result
    except (ValueError,OSError) as exc:
        try: record(c,'files_direct_download',start,{'project':project,'version':cfg['version'],'filename':cfg['filename']},'Přímé stažení se nepodařilo.')
        except Exception: pass
        if isinstance(exc,ValueError): raise
        raise ValueError('Přímé HTTPS stažení se nepodařilo.') from None


def execute(data):
    with LOCK:
        prepare(); items=load(); action=data.get('action')
        if action=='list': return {'sources':[v['config'] for v in items.values()]}
        if action=='project_list': return {'sources':direct_catalog(items,data.get('project'))}
        if action=='project_download': return project_download(items,data)
        if action=='parse':
            d=parse_code(data.get('text')); return {'config':d}
        if action=='delete':
            items.pop(data.get('name'),None); save(items); return {'message':'Konfigurace odstraněna.'}
        d=clean(data.get('config'))
        if action=='validate': return {'message':'Konfigurace je platná.'}
        if action=='code': return {'text':json.dumps(d,ensure_ascii=False,indent=2) if data.get('format')=='json' else yaml.safe_dump(d,allow_unicode=True,sort_keys=False)}
        secret=data.get('secret','')
        if not isinstance(secret,str) or len(secret)>4096 or any(ord(c)<33 or ord(c)>126 for c in secret): raise ValueError('Neplatný klíč.')
        old=items.get(d['name'],{})
        if not secret and old.get('config',{}).get('url')==d['url'] and old.get('config',{}).get('authentication')==d['authentication']: secret=old.get('secret','')
        if d['authentication']=='none': secret=''
        if action=='save':
            if d['authentication']!='none' and not secret: raise ValueError('Chybí přístupový klíč.')
            if len(items)>=50 and d['name'] not in items: raise ValueError('Maximum 50 zdrojů.')
            items[d['name']]={'config':d,'secret':secret}; save(items); return {'message':'Uloženo místně.'}
        if action in ('verify','download'): return transfer(d,secret,action=='download')
        raise ValueError('Neznámá operace.')


def render(mode="legacy"):
    html= '''<details class="rosap-card" id="private-sources"><summary>Distribuční zdroje – veřejné / privátní</summary>
<p>HTTPS · ověření a stažení. Klíče zůstávají místně. Pilot aktualizace pouze ROSAP Guest 0.1.15 přes HA Ingress.</p>
<div id="ps-status" role="status" aria-live="polite" tabindex="-1">Načítám uložené zdroje…</div>
<div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Název</th><th>App / Projekt</th><th>Verze</th><th>Stav</th><th>Akce</th></tr></thead><tbody id="ps-list"></tbody></table></div>
<button type="button" data-ps="new">Přidat zdroj</button>
<details id="ps-editor" hidden><summary>Nastavení zdroje – ručně / YAML / JSON</summary>
<div><button type="button" data-ps="manual">Ručně</button><button type="button" data-ps="yaml">YAML zdroje</button><button type="button" data-ps="json">JSON zdroje</button></div>
<div id="ps-manual"><p><label>Název <input id="ps-name" maxlength="80"></label></p><p><label>Úplná HTTPS URL balíčku <input id="ps-url" type="url"></label></p><p><label>Autentizace <select id="ps-authentication"><option value="none">Bez klíče</option><option value="bearer">Bearer</option><option value="rosap_token">X-ROSAP-Token</option></select></label></p><p><label>App / Projekt <input id="ps-project" placeholder="muj_projekt"></label></p><p><label>Verze <input id="ps-version" placeholder="0.0.1"></label></p><p><label>Název souboru <input id="ps-filename" placeholder="package.tar.gz"></label></p><p><label>Očekávaný SHA-256 <input id="ps-sha256"></label></p></div>
<div id="ps-code" hidden><p>Konfigurace tohoto zdroje, nikoli rozložení záložky. Klíč vložte samostatně.</p><textarea id="ps-text" rows="9" style="width:100%" aria-label="Konfigurace soukromého zdroje"></textarea><button type="button" data-ps="parse">Použít kód</button></div>
<p><label>Klíč (prázdný ponechá uložený pro stejný název, URL a autentizaci) <input id="ps-secret" type="password" autocomplete="new-password"></label></p>
<button type="button" data-ps="validate">Validovat</button><button type="button" data-ps="save">Uložit</button><button type="button" data-ps="verify">Ověřit</button><button type="button" data-ps="download">Stáhnout</button><button type="button" data-ps="cancel">Zavřít</button></details>
<details><summary>Nahrát místní archiv / aktualizovat ROSAP Guest</summary>
<p>Pilot pouze pro ROSAP Guest 0.1.14 → 0.1.15. Žádná automatická instalace závislostí ani restart HA.</p>
<label>Archiv <input id="ps-pilot-file" type="file" accept=".tar.gz"></label><button type="button" data-ps="pilot_upload">Nahrát a ověřit</button>
<p><label>Název již staženého archivu <input id="ps-pilot-filename" placeholder="package.tar.gz"></label><button type="button" data-ps="pilot_downloaded">Použít stažený</button></p>
<div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Aplikace</th><th>Nainstalováno</th><th>Cílová verze</th><th>Stav</th><th>Akce</th></tr></thead><tbody><tr><td>ROSAP Guest</td><td id="ps-pilot-installed">Neověřeno</td><td>0.1.15</td><td id="ps-pilot-state">Zatím neověřeno</td><td><select id="ps-pilot-action" aria-label="Akce ROSAP Guest"><option value="">Akce</option><option value="pilot_check">Ověřit podmínky</option><option value="pilot_stage">Připravit zdroje</option><option value="pilot_update">Aktualizovat s HA zálohou</option><option value="pilot_status">Ověřit stav</option></select></td></tr></tbody></table></div></details>
<h3>Výsledek poslední operace</h3><div id="ps-result" aria-live="polite">Zatím neprovedeno.</div></details>'''

    if mode=='configuration':
        start=html.index('<details><summary>Nahrát místní archiv')
        end=html.index('<h3>Výsledek poslední operace',start)
        html=(html[:start]+html[end:]).replace('id="private-sources"','id="private-sources" data-view="synchronizace" data-mode="config"',1)
        html=html.replace('HTTPS · ověření a stažení. Klíče zůstávají místně. Pilot aktualizace pouze ROSAP Guest 0.1.15 přes HA Ingress.','Přiřaďte přímou HTTPS adresu, projekt, verzi a očekávaný SHA-256. Klíče zůstávají místně. Stažení se provádí v podzáložce projektu.')
        html=html.replace('<button type="button" data-ps="download">Stáhnout</button>','')
    elif mode=='pilot':
        start=html.index('<details><summary>Nahrát místní archiv')
        end=html.index('<h3>Výsledek poslední operace',start)
        html='<details class="rosap-local-banner" id="private-sources" data-view="aplikace" data-mode="pilot"><summary>Místní instalační adaptér ROSAP Guest</summary><div id="ps-status" role="status" tabindex="-1">Ověřený pilot; zatím neprovedeno.</div>'+html[start:end]+html[end:]
    return html
