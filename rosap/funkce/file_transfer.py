"""Opt-in file transport. Only the previously reviewed Guest pilot can stage/update."""
import hashlib
import json
import os
import re
import ssl
import sqlite3
import stat
import tarfile
import tempfile
import time
import urllib.request
import uuid
import zipfile
from pathlib import Path
from urllib.parse import urlsplit, parse_qsl, urlencode, urlunsplit
from urllib.error import HTTPError, URLError
import yaml
from yaml_manager import StrictLoader
import remote_api as api
from operational_db import STORE

ROOT = Path('/data/rosap-transfers')
MAX = 32 * 1024 * 1024
EXPANDED = 128 * 1024 * 1024
HEX = re.compile(r'[a-f0-9]{64}\Z')
NAME = re.compile(r'[A-Za-z0-9][A-Za-z0-9_.-]{0,179}\Z')
VERSION = re.compile(r'[0-9]+\.[0-9]+\.[0-9]+(?:[.-][A-Za-z0-9]+)*\Z')
PROJECT = re.compile(r'[A-Za-z0-9_-]{1,80}\Z')


def require(ok, message):
    if not ok:
        raise ValueError(message)


def valid_name(n):
    return isinstance(n, str) and bool(NAME.fullmatch(n)) and n not in ('.', '..')


def valid_hash(h):
    return isinstance(h, str) and bool(HEX.fullmatch(h))


def directory(path, create=False):
    # Walk each component, reject symlinks. No arbitrary writable roots.
    require(path.is_absolute() and '..' not in path.parts, 'Neplatná cesta.')
    cur = Path('/')
    for part in path.parts[1:]:
        cur /= part
        if create and not cur.exists():
            cur.mkdir(mode=0o700, exist_ok=True)
        require(not cur.is_symlink() and cur.is_dir(), 'Adresář neexistuje nebo je odkazem.')
    return path


def relative_path(value):
    require(isinstance(value, str) and len(value)<=400, 'Neplatná cílová cesta.')
    parts = value.split('/') if value else []
    require(len(parts)<=12 and all(valid_name(p) for p in parts), 'Použijte relativní cestu bez odkazů a nadřazených adresářů.')
    return Path(*parts)


def base_for(c):
    require(valid_name(c['id']), 'Neplatná identita připojení.')
    return directory(ROOT / c['id'], True)


def source_path(c, value, identity, project=None):
    require(isinstance(value,str) and 0<len(value)<=1024 and '\\' not in value, 'Neplatná zdrojová cesta.')
    p=Path(value)
    prefix=(getattr(identity,'data',None) or {}).get('prefix','')
    roots=[base_for(c)]
    if isinstance(prefix,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,39}',prefix):
        roots.extend(Path(r)/(prefix+'_rosap_vyvoj') for r in ('/homeassistant','/config'))
        if isinstance(project,str) and re.fullmatch(r'[a-z][a-z0-9_]{0,39}',project):
            roots.extend(Path(r)/(prefix+'_'+project+'_vyvoj') for r in ('/homeassistant','/config'))
        if project=='rosap_guest':
            roots.extend(Path(r)/(prefix+'_guest_dashboard_editor') for r in ('/homeassistant','/config'))
    require(p.is_absolute() and '..' not in p.parts and any(p.is_relative_to(r) and p!=r for r in roots), 'Zdroj musí být v místním vývojovém adresáři nebo privátním úložišti tohoto připojení.')
    require(all(not x.startswith('.') for x in p.parts[1:]), 'Skryté soubory nejsou povoleny.')
    directory(p.parent)
    require(not p.is_symlink() and p.is_file() and valid_name(p.name), 'Neplatný zdrojový soubor.')
    require(p.name.endswith(('.zip','.tar','.tar.gz')), 'Povolen ZIP, TAR, TAR.GZ.')
    fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno()); require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=MAX,'Velikost archivu mimo limit.')
        raw=f.read(MAX+1)
    require(len(raw)==st.st_size, 'Soubor se během čtení změnil.')
    return p.name, raw


def validate_archive(name, raw):
    import io
    def member(n):
        parts=n.rstrip('/').split('/')
        require(len(n)<=512 and not n.startswith('/') and '\\' not in n and ':' not in n and not any(ord(ch)<32 for ch in n) and '..' not in parts, 'Nebezpečná cesta archivu.')
        require(not any(p.lower() in ('.git','.storage','.ssh','.env','secrets.yaml','options.json','remote-api.json','id_rsa','id_ed25519') or p.lower().endswith(('.sqlite','.sqlite3','.db','.rosapmail','.pem','.key','.p12','.pfx','.zip','.tar','.tar.gz','.tgz')) for p in parts), 'Archiv obsahuje chráněná provozní data nebo vnořený archiv.')
    total=0; count=0
    try:
        if name.endswith('.zip'):
            with zipfile.ZipFile(io.BytesIO(raw)) as z:
                for m in z.infolist():
                    count+=1; total+=m.file_size; member(m.filename)
                    require(count<=5000 and total<=EXPANDED and not m.flag_bits&1 and stat.S_IFMT(m.external_attr>>16) in (0,stat.S_IFREG,stat.S_IFDIR),'Nepovolený ZIP člen.')
        else:
            with tarfile.open(fileobj=io.BytesIO(raw),mode='r:*') as t:
                for m in t:
                    count+=1; total+=m.size; member(m.name)
                    require(count<=5000 and total<=EXPANDED and (m.isfile() or m.isdir()) and set(m.pax_headers)<= {'mtime','atime','ctime'},'Nepovolený TAR člen.')
        require(count>0,'Prázdný archiv.')
    except (tarfile.TarError,zipfile.BadZipFile,OSError,EOFError) as e:
        raise ValueError('Neplatný archiv.') from None


def request(c, module, operation=None, params=None, payload=None, content_type=None, limit=262144):
    u=urlsplit(api.modular_url(c['url'], c['location']))
    q=dict(parse_qsl(u.query)); q['module']=module
    if operation: q['operation']=operation
    q.update(params or {})
    url=urlunsplit(u._replace(query=urlencode(q)))
    h={'X-ROSAP-Token':c['key'],'X-ROSAP-Location':c['location'],'Accept':'application/octet-stream' if operation=='download' else 'application/json','User-Agent':'ROSAP-HA/0.1.32'}
    if content_type: h['Content-Type']=content_type
    req=urllib.request.Request(url,data=payload,headers=h)
    try:
        with urllib.request.build_opener(api.NoRedirect(),urllib.request.ProxyHandler({}),urllib.request.HTTPSHandler(context=ssl.create_default_context())).open(req,timeout=30) as r:
            require(r.status==200,'Neočekávaný HTTP stav.')
            chunks=[]; received=0; deadline=time.monotonic()+60
            while received<=limit:
                require(time.monotonic()<=deadline,'Vypršel časový limit přenosu.')
                chunk=r.read(min(65536,limit+1-received))
                if not chunk: break
                chunks.append(chunk); received+=len(chunk)
            raw=b''.join(chunks); headers=dict(r.headers.items())
        require(len(raw)<=limit,'Odpověď překročila limit.')
        return raw, {k.lower():v for k,v in headers.items()}
    except HTTPError as e:
        code=e.code; e.close(); raise ValueError('Vzdálené API: HTTP '+str(code)+'. Ověřte oprávnění a soubor.') from None
    except (URLError,TimeoutError,OSError):
        raise ValueError('Přenos HTTPS selhal. Zkontrolujte spojení a certifikát.') from None


def json_request(c,*args,**kwargs):
    raw,_=request(c,*args,**kwargs)
    try: v=json.loads(raw)
    except (ValueError,UnicodeError): raise ValueError('Neplatná JSON odpověď.') from None
    require(isinstance(v,dict) and v.get('schema_version')==1,'Neplatné schéma API.')
    return v


def manifest(c):
    m=json_request(c,'manifest')
    require(m.get('location_id')==c['location'] and isinstance(m.get('modules'),dict),'Neshoda identity API.')
    return m['modules']


def capability(modules,module,operation):
    x=modules.get(module,{})
    require(isinstance(x,dict) and x.get('enabled') is True and operation in x.get('operations',[]),'Operace není povolena vzdáleným API.')
    return x


def catalogue(c, modules):
    capability(modules,'distribution','list')
    v=json_request(c,'distribution','list')
    rows=v.get('files')
    require(v.get('module')=='distribution' and v.get('location_id')==c['location'] and isinstance(rows,list) and len(rows)<=100,'Neplatný katalog.')
    out=[]; ids=set()
    for r in rows:
        require(isinstance(r,dict),'Neplatný katalog.')
        ident=r.get('id'); size=r.get('size'); kind=r.get('kind')
        require(isinstance(ident,str) and (ident=='documentation' or re.fullmatch('[a-f0-9]{32}',ident)) and ident not in ids and kind in ('documentation','package') and valid_name(r.get('filename')) and valid_hash(r.get('sha256')) and type(size) is int and 0<size<=MAX and (kind!='documentation' or size<=1048576),'Neplatný soubor v katalogu.')
        ids.add(ident)
        row={k:r.get(k) for k in ('id','kind','project','project_name','version','filename','size','sha256')}
        for k in ('origin_location','origin_location_id','revision','channel','created_utc','approved_utc','access','required_base_version','original_name','metadata_updated_utc'):
            v=r.get(k); row[k]=v if isinstance(v,str) and len(v)<=200 else None
        ops=r.get('supported_operations',[])
        row['supported_operations']=[x for x in ('install','update','reinstall','rollback') if isinstance(ops,list) and x in ops] if kind=='package' else []
        row['platforms']=[x for x in r.get('platforms',[]) if isinstance(x,str) and len(x)<=80][:12] if isinstance(r.get('platforms'),list) else []
        out.append(row)
    return out


# Local opt-out only; the manifest and remote file grants remain authoritative.
AREAS=('download_packages','download_documentation','upload_source','upload_checkpoint')
def local_policy(c):
    p=c.get('transfer_areas',{})
    return {k:p.get(k,True) is True for k in AREAS} if isinstance(p,dict) else {k:False for k in AREAS}
def permissions(c,mods):
    d=mods.get('distribution',{}); u=mods.get('development_upload',{})
    down=d.get('enabled') is True and 'list' in d.get('operations',[]) and 'download' in d.get('operations',[])
    up=u.get('enabled') is True and 'upload' in u.get('operations',[])
    remote={'download_packages':down,'download_documentation':down,'upload_source':up and 'source' in u.get('kinds',[]),'upload_checkpoint':up and 'checkpoint' in u.get('kinds',[])}
    local=local_policy(c)
    return {'remote':remote,'local':local,'effective':{k:remote[k] and local[k] for k in AREAS}}
def area_for(row): return 'download_documentation' if row['kind']=='documentation' else 'download_packages'
def row_project(row): return 'rosap_ha' if row.get('kind')=='documentation' else row.get('project')
def profiles(c):
    result=dict(c.get('transfer_profiles',{})) if isinstance(c.get('transfer_profiles'),dict) else {}
    old=c.get('transfer',{})
    if isinstance(old,dict) and old.get('project') and old['project'] not in result: result[old['project']]=old
    return result

def event_project(e):
    meta=e.get('package') or {}
    return row_project(meta) if meta else e.get('project')

def store(c, row, raw, target):
    root=base_for(c); folder=root/'downloads'/relative_path(target)
    if row.get('kind')=='package': folder=folder/'packages'/row['sha256']
    dest=folder/row['filename']; relative_path(str(dest.relative_to(root)))
    directory(folder,True)
    if dest.exists() or dest.is_symlink():
        require(not dest.is_symlink() and dest.is_file(),'Nepovolený cílový soubor.')
        require(dest.stat().st_size<=MAX,'Původní soubor mimo limit.')
        old=dest.read_bytes(); old_hash=hashlib.sha256(old).hexdigest()
        if old_hash==row['sha256']: return str(dest),True
        require(row.get('kind')!='package','Stažený balíček má poškozený obsah; zachován pro kontrolu.')
        backup=directory(base_for(c)/'revisions'/relative_path(target),True)/(old_hash+'-'+dest.name[:100])
        if backup.exists() or backup.is_symlink():
            require(not backup.is_symlink() and backup.is_file() and backup.stat().st_size<=MAX and hashlib.sha256(backup.read_bytes()).hexdigest()==old_hash,'Záloha neodpovídá.')
        else: atomic_bytes(backup,old)
    atomic_bytes(dest,raw)
    return str(dest),False


def atomic_bytes(path,raw):
    fd,tmp=tempfile.mkstemp(dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as f: f.write(raw); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def multipart(fields,name,raw):
    boundary=uuid.uuid4().hex; parts=[]
    for k,v in fields.items():
        require(isinstance(v,str) and '\r' not in v and '\n' not in v,'Neplatné metadata.')
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="package"; filename="{name}"\r\nContent-Type: application/octet-stream\r\n\r\n'.encode()+raw+b'\r\n')
    parts.append(f'--{boundary}--\r\n'.encode())
    return b''.join(parts),'multipart/form-data; boundary='+boundary


def history():
    return STORE.read('transfer_history')

def record(c, action, start, result, error=None):
    event={'time':api.now(),'connection':c['name'],'action':action,'seconds':round(time.monotonic()-start,3),'ok':error is None,'error':error,'file':result.get('filename',''),'size':result.get('size',0),'sha256':result.get('sha256',''),'duplicate':result.get('duplicate',False),'source_url':c.get('url') if c.get('protocol')=='modular' else None,'source_location':c.get('location'),'target_location':result.get('target_location'),'connection_id':c['id'],'path':result.get('path'),'operation_result':result.get('operation_result'),'project':result.get('project'),'version':result.get('version'),'job_id':result.get('job_id'),'package':{k:result.get(k) for k in ('id','kind','project','project_name','version','origin_location','origin_location_id','revision','channel','created_utc','approved_utc','access','supported_operations','platforms','required_base_version','original_name','metadata_updated_utc')} if action=='files_download' and error is None else None}
    STORE.append('transfer_history',event)


def profile(data):
    if 'code' in data:
        code=data['code']; require(isinstance(code,str) and len(code)<=8192,'Limit konfigurace 8192 znaků.')
        try:
            require(not any(isinstance(t,(yaml.tokens.AnchorToken,yaml.tokens.AliasToken)) for t in yaml.scan(code)),'Kotvy YAML nejsou povoleny.')
            data=yaml.load(code,Loader=StrictLoader)
            require(isinstance(data,dict) and set(data)<= {'source','target','project','version','kind'},'Neznámé pole konfigurace přenosu.')
        except (yaml.YAMLError,RecursionError,ValueError): raise ValueError('Neplatný JSON/YAML nebo neznámé pole.') from None
    require(isinstance(data,dict),'Neplatná konfigurace.')
    out={k:data.get(k,'') for k in ('source','target','project','version','kind')}
    require(all(isinstance(v,str) and len(v)<=1024 for v in out.values()),'Neplatná konfigurace.')
    relative_path(out['target']); require(out['kind'] in ('','source','checkpoint'),'Neplatný typ.')
    require(not out['project'] or PROJECT.fullmatch(out['project']),'Neplatný projekt.')
    require(not out['version'] or len(out['version'])<=64 and VERSION.fullmatch(out['version']),'Neplatná verze.')
    return out


def export_runtime(c, kind, project):
    require(kind in ('source','checkpoint') and project=='rosap_ha','Export běžící aplikace je určen pro vlastní projekt.')
    root=Path(__file__).resolve().parents[1]
    selected=['server.py','Dockerfile','config.yaml','README.md','CHANGELOG.md','PRIVACY.md','icon.png','logo.png','funkce','grafika','rozhrani']
    version=re.search(r'^version:\s*[\"\']?([0-9.]+)',(root/'config.yaml').read_text(),re.M).group(1)
    dest=directory(base_for(c)/'exports',True)/f'rosap_ha_{version}_{kind}_{time.strftime("%Y%m%d_%H%M%S",time.gmtime())}_{uuid.uuid4().hex[:8]}.tar.gz'
    fd,temp=tempfile.mkstemp(dir=dest.parent); os.close(fd)
    try:
        with tarfile.open(temp,'w:gz',format=tarfile.USTAR_FORMAT) as t:
            def filt(m):
                require(m.isfile() or m.isdir(),'Nepovolený typ zdroje.')
                if any(p.startswith('.') or p=='__pycache__' for p in Path(m.name).parts) or m.name.endswith('.pyc'): return None
                m.uid=m.gid=0; m.uname=m.gname=''; return m
            for n in selected: t.add(root/n,arcname='rosap/'+n,filter=filt)
            import io
            raw=json.dumps({'project_id':project,'version':version,'archive_kind':kind,'description':'Runtime source snapshot; no operational data'}).encode()
            m=tarfile.TarInfo('rosap/rosap-archive.json'); m.size=len(raw); m.mode=0o600; t.addfile(m,io.BytesIO(raw))
        raw=Path(temp).read_bytes(); require(len(raw)<=MAX,'Archiv překročil limit.'); validate_archive(dest.name,raw); os.replace(temp,dest)
    finally:
        if os.path.exists(temp): os.unlink(temp)
    return {'filename':dest.name,'path':str(dest),'size':len(raw),'sha256':hashlib.sha256(raw).hexdigest(),'version':version,'kind':kind,'project':project}


def local_rows(c):
    root=base_for(c); rows=[]
    known={}
    for e in STORE.transfer_receipts(c['id']):
        path=e.get('path'); meta=e.get('package') or {}
        if not e.get('ok') or not path or not (meta or e.get('project')): continue
        # An installation request must not replace the original download receipt.
        if meta or not (known.get(path) or {}).get('package'): known[path]=e
        if meta.get('kind')=='documentation' and valid_hash(e.get('sha256')):
            try:
                relative=Path(path).relative_to(root/'downloads')
                backup=root/'revisions'/relative.parent/(e['sha256']+'-'+relative.name[:100])
                if backup.is_relative_to(root/'revisions'): known[str(backup)]=e
            except (ValueError,TypeError): pass
    for category in ('downloads','exports','revisions'):
        folder=root/category
        if not folder.exists(): continue
        directory(folder)
        for here,dirs,files in os.walk(folder,followlinks=False):
            d=Path(here)
            dirs[:]=sorted(x for x in dirs if valid_name(x) and not (d/x).is_symlink() and len((d/x).relative_to(root).parts)<=13)
            for name in sorted(files):
                f=d/name
                if f.is_symlink() or not f.is_file() or not valid_name(name): continue
                size=f.stat().st_size
                if not 0<size<=MAX or len(str(f.relative_to(root)))>400: continue
                row={'relative':str(f.relative_to(root)),'filename':name,'category':category,'size':size,'modified':f.stat().st_mtime}
                event=known.get(str(f))
                if event and valid_hash(event.get('sha256')):
                    row.update(package=event.get('package'),project=event_project(event),version=(event.get('package') or {}).get('version') or event.get('version'),sha256=event['sha256'],downloaded_at=event['time'],source_connection=event['connection'],source_location=event.get('source_location'),source_url=event.get('source_url'),target_location=event.get('target_location'),expected_size=event.get('size'),integrity='size_mismatch' if size!=event.get('size') else 'last_download_verified')
                rows.append(row)
                if len(rows)>1000: raise ValueError('Místní úložiště překročilo limit 1000 záznamů.')
    return sorted(rows,key=lambda x:x['modified'],reverse=True)


def local_read(data):
    c=next((x for x in api.services() if x['id']==data.get('id') and x.get('protocol')=='modular'),None)
    require(c is not None,'Připojení nenalezeno.')
    relative=data.get('relative'); require(isinstance(relative,str),'Neplatný soubor.')
    row=next((x for x in local_rows(c) if x['relative']==relative),None)
    require(row is not None,'Soubor nenalezen.')
    path=base_for(c)/relative_path(relative)
    directory(path.parent)
    fd=os.open(path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
    with os.fdopen(fd,'rb') as f:
        st=os.fstat(f.fileno()); require(stat.S_ISREG(st.st_mode) and 0<st.st_size<=MAX,'Neplatný soubor.')
        raw=f.read(MAX+1)
    require(len(raw)==st.st_size,'Soubor se změnil.')
    if row.get('sha256'): require(hashlib.sha256(raw).hexdigest()==row['sha256'],'Kontrolní součet místního souboru nesouhlasí.')
    return raw


def guest_plan(c,data):
    import guest_install as guest
    row=next((x for x in local_rows(c) if x['relative']==data.get('relative')),None)
    require(row is not None,'Místní soubor nenalezen.')
    meta=row.get('package') or {}
    out={'operation':'download_only','reason':'Pro tento balíček není dostupný ověřený instalační mechanismus.','installed_version':None}
    if meta.get('kind')!='package' or meta.get('project')!='rosap_guest' or meta.get('version')!=guest.VERSION or row.get('sha256')!=guest.SHA:
        return out,None
    require(c.get('enabled',True) and local_policy(c)['download_packages'],'Připojení nebo oblast balíčků je vypnuta.')
    fresh=next((r for r in catalogue(c,manifest(c)) if r['id']==meta.get('id') and r['sha256']==row['sha256']),None)
    require(fresh is not None and fresh.get('kind')=='package' and fresh.get('project')=='rosap_guest' and fresh.get('version')==guest.VERSION,'Balíček již není povolen nebo nesouhlasí identita.')
    require('update' in fresh['supported_operations'],'Vzdálený správce nepovolil aktualizaci.')
    raw=guest.check_blob(local_read({'id':c['id'],'relative':row['relative']}))
    with guest.LOCK:
        s=guest.preflight()
        require(not fresh.get('required_base_version') or fresh['required_base_version']==s['version'],'Nesouhlasí požadovaná výchozí verze.')
        declared={v.lower() for v in fresh.get('platforms',[])}
        require(not declared or bool(declared & {'homeassistant','home assistant','home-assistant','ha','homeassistant-'+s['arch'],s['arch']}),'Deklarovaná platforma není kompatibilní nebo rozpoznána.')
        if s['version']==guest.VERSION:
            return dict(out,installed_version=s['version'],reason='Stejná verze; tento pilot nepodporuje přeinstalaci.'),None
        require(s['version']=='0.1.14','Nepodporovaná výchozí verze.')
        require(not (guest.DATA/'update_requested.json').exists(),'Aktualizace již byla vyžádána; ověřte stav.')
        return {'operation':'update','installed_version':s['version'],'version':guest.VERSION,'staged':s['source_version']==guest.VERSION,'reason':'Ověřený pilot; vyžaduje samostatné potvrzení a HA zálohu.'},raw


def execute(action,data,identity):
    if action=='files_status':
        return {'connections':[{'id':c['id'],'name':c['name'],'location':c['location'],'profile':c.get('transfer',{}),'profiles':profiles(c),'areas':local_policy(c),'enabled':c.get('enabled',True)} for c in api.services() if c.get('protocol')=='modular'],'history':[e for e in history() if not data.get('workspace_project') or event_project(e)==data['workspace_project']][-200:]}
    require(action in ('files_profile','files_profile_project','files_policy','files_list','files_download','files_upload','files_export','files_local','files_install_plan','files_install_stage','files_install_update'),'Neznámá operace.')
    if not api.LOCK.acquire(False): raise ValueError('Jiný požadavek probíhá. Zkuste znovu.')
    start=time.monotonic(); result={}; c=None
    try:
        with api.STATE_LOCK:
            rows=api.services(); c=next((x for x in rows if x['id']==data.get('id') and x.get('protocol')=='modular'),None)
            require(c is not None,'Vyberte modulární připojení.')
            if action in ('files_list','files_download','files_upload'): require(c.get('enabled',True),'Připojení je vypnuté.')
            if action=='files_policy':
                area=data.get('areas'); require(isinstance(area,dict) and set(area)==set(AREAS) and all(type(v) is bool for v in area.values()),'Neplatná pravidla přenosů.')
                api.save(api.PATH,{'services':[dict(x,transfer_areas=area) if x['id']==c['id'] else x for x in rows]}); return {'areas':area}
            if action=='files_profile_project':
                p=profile(data); key=p['project']; require(bool(key),'Vyberte projekt.')
                saved=profiles(c); require(len(saved)<100 or key in saved,'Limit profilů.')
                require(data.get('remove') is True or not any(x['id']!=c['id'] and key in profiles(x) for x in rows),'Projekt je přiřazen k jinému připojení. Nejprve odeberte původní přiřazení.')
                if data.get('remove') is True: saved.pop(key,None)
                else: saved[key]=p
                # Replace only the old single-profile field; no dual active configurations.
                legacy=c.get('transfer',{}); legacy=legacy if isinstance(legacy,dict) and not legacy.get('project') else {}
                api.save(api.PATH,{'services':[dict(x,transfer=legacy,transfer_profiles=saved) if x['id']==c['id'] else x for x in rows]}); return {'profiles':saved}
            if action=='files_profile':
                p=profile(data); api.save(api.PATH,{'services':[dict(x,transfer=p) if x['id']==c['id'] else x for x in rows]}); return {'profile':p}
        if action=='files_local': return {'rows':local_rows(c)}
        if action in ('files_install_plan','files_install_stage','files_install_update'):
            import guest_install as guest, base64
            plan,raw=guest_plan(c,data)
            if action=='files_install_plan': return plan
            require(plan['operation']=='update' and raw is not None and data.get('confirmed') is True,'Vyžadováno explicitní potvrzení podporované aktualizace.')
            require(len(history())<10000,'Historie dosáhla limitu.')
            # Reuse the reviewed pilot, not a second installer. Stage and update stay separate.
            with guest.LOCK:
                guest.execute({'action':'pilot_upload','blob':base64.b64encode(raw).decode('ascii')})
                result=guest.execute({'action':'pilot_stage' if action=='files_install_stage' else 'pilot_update','confirm':guest.VERSION})
            record(c,action,start,{'filename':Path(data['relative']).name,'sha256':guest.SHA,'size':len(raw),'target_location':(getattr(identity,'data',None) or {}).get('location_name') or None,'path':str(base_for(c)/relative_path(data['relative'])),'operation_result':result.get('message'),'job_id':result.get('job_id'),'project':'rosap_guest','version':guest.VERSION})
            return result
        require(len(history())<10000 or action in ('files_profile','files_list'),'Historie dosáhla limitu; vyžaduje správu.')
        p=profile({k:data.get(k,'') for k in ('source','target','project','version','kind')})
        if action=='files_export':
            require(not data.get('workspace_project') or p['project']==data['workspace_project'],'Neshoda projektu.')
            result=export_runtime(c,p['kind'],p['project']); record(c,action,start,result); return result
        if action in ('files_download','files_upload'): history()
        mods=manifest(c)
        rights=permissions(c,mods); effective=rights['effective']
        if action=='files_list':
            d=mods.get('distribution',{}); u=mods.get('development_upload',{})
            files=catalogue(c,mods) if any(effective[k] for k in ('download_packages','download_documentation')) else []
            files=[r for r in files if effective[area_for(r)] and (not data.get('workspace_project') or row_project(r)==data['workspace_project'])]
            return {'files':files,'projects':u.get('projects',[]) if any(effective[k] for k in ('upload_source','upload_checkpoint')) else [],'download_enabled':any(effective[k] for k in ('download_packages','download_documentation')),'upload_enabled':any(effective[k] for k in ('upload_source','upload_checkpoint')),'permissions':rights}
        if action=='files_download':
            capability(mods,'distribution','download'); row=next((r for r in catalogue(c,mods) if r['id']==data.get('file_id') and r['sha256']==data.get('sha256')),None)
            require(row is not None,'Soubor byl změněn nebo již není povolen. Obnovte seznam.')
            require(effective[area_for(row)],'Oblast přenosu je místně nebo vzdáleně zakázána.')
            require(not data.get('workspace_project') or row_project(row)==data['workspace_project'],'Soubor nepatří vybranému projektu.')
            raw,h=request(c,'distribution','download',{'file_id':row['id'],'sha256':row['sha256']},limit=row['size'])
            require(len(raw)==row['size'] and h.get('x-rosap-sha256')==row['sha256'] and h.get('content-length')==str(row['size']) and hashlib.sha256(raw).hexdigest()==row['sha256'],'Neshoda velikosti nebo SHA-256.')
            path,duplicate=store(c,row,raw,p['target']); result=dict(row,path=path,duplicate=duplicate,target_location=(getattr(identity,'data',None) or {}).get('location_name') or None)
        else:
            u=capability(mods,'development_upload','upload')
            require(effective.get('upload_'+p['kind'],False),'Oblast nahrávání je zakázána.')
            require(not data.get('workspace_project') or p['project']==data['workspace_project'],'Neshoda projektu.')
            require(p['project'] in u.get('projects',[]) and p['kind'] in u.get('kinds',[]) and VERSION.fullmatch(p['version']),'Projekt, typ nebo verze nejsou povoleny.')
            require(data.get('confirmed') is True,'Potvrďte kontrolu citlivých údajů.')
            name,raw=source_path(c,p['source'],identity,p['project']); validate_archive(name,raw); digest=hashlib.sha256(raw).hexdigest()
            require(type(u.get('max_file_bytes')) is int and len(raw)<=u['max_file_bytes'],'Soubor překračuje limit serveru.')
            payload,ct=multipart({'app_project':p['project'],'archive_kind':p['kind'],'version':p['version'],'revision':'','sha256':digest},name,raw)
            v=json_request(c,'development_upload','upload',payload=payload,content_type=ct)
            require(v.get('module')=='development_upload' and v.get('stored') is True and v.get('sha256')==digest and v.get('size')==len(raw) and isinstance(v.get('id'),str) and re.fullmatch('[a-f0-9]{32}',v['id']) and type(v.get('duplicate')) is bool,'Server nepotvrdil integritu. Před opakováním ověřte evidenci.')
            result={'filename':name,'sha256':digest,'size':len(raw),'id':v['id'],'duplicate':v['duplicate'],'project':p['project'],'version':p['version']}
        record(c,action,start,result); return result
    except ValueError as e:
        if c and action in ('files_download','files_upload','files_export','files_install_stage','files_install_update'):
            if data.get('workspace_project') and isinstance(data['workspace_project'],str): result.setdefault('project',data['workspace_project'])
            try: record(c,action,start,result,str(e))
            except Exception: pass
        raise
    except (OSError,TypeError,KeyError,AttributeError,sqlite3.Error):
        if c and action in ('files_download','files_upload','files_export','files_install_stage','files_install_update'):
            if data.get('workspace_project') and isinstance(data['workspace_project'],str): result.setdefault('project',data['workspace_project'])
            try: record(c,action,start,result,'Místní úložiště nebo odpověď nedostupná.')
            except Exception: pass
        raise ValueError('Místní úložiště nebo odpověď nedostupná. Ověřte výsledek před opakováním.') from None
    finally: api.LOCK.release()


def render(view="synchronizace", project=None, configuration=False):
    if project is not None or configuration:
        from project_workspace import render_transfer
        return render_transfer(project,configuration)
    mode="packages" if view=="aplikace" else "transfer"
    html= '''<details class="rosap-local-banner" id="file-transfers"><summary>Distribuce a přenos souborů</summary><p>Ruční přenos přes uložené modulární HTTPS připojení. Bez automatické instalace a bez zápisu do konfigurace HA.</p><label>Připojení <select data-ft="connection"></select></label> <button type="button" data-ft-act="refresh">Obnovit připojení</button> <button type="button" data-ft-act="list">Načíst povolené soubory a projekty</button><p data-ft="status" role="status">Načtěte nabídku.</p><details class="rosap-local-banner"><summary>Stahování souborů</summary><label>Cílový podadresář v privátním úložišti <input data-ft="target" placeholder="documentation"></label><p>Kořen: /data/rosap-transfers/ID připojení/downloads/. Původní obsah se zálohuje při změně.</p><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>App / Projekt / soubor</th><th>Typ</th><th>Verze</th><th>Původ</th><th>Velikost</th><th>Akce</th></tr></thead><tbody data-ft="files"></tbody></table></div></details><details class="rosap-local-banner"><summary>Nahrávání zdrojů a checkpointů</summary><div class="ft-fields"><label>Zdrojová cesta <input data-ft="source" placeholder="Úplná cesta k archivu"></label><label>App / Projekt <select data-ft="project"></select></label><label>Verze <input data-ft="version" placeholder="0.0.1"></label><label>Typ <select data-ft="kind"><option value="source">Zdrojové kódy</option><option value="checkpoint">Checkpoint</option></select></label></div><p>Pouze archivy z privátního úložiště připojení nebo místního vývojového adresáře. Nahrání neznamená publikaci.</p><label><input type="checkbox" data-ft="confirm"> Ověřil jsem, že archiv neobsahuje klíče, hesla ani citlivé provozní údaje.</label><p><button type="button" data-ft-act="upload">Nahrát přes API</button> <button type="button" data-ft-act="export">Vytvořit archiv běžících zdrojů</button></p><p>Checkpoint je snímek zdrojů aplikace, nikoliv záloha provozních dat.</p></details><details class="rosap-local-banner"><summary>Nastavení cest a metadat (YAML / JSON)</summary><button type="button" data-ft-act="code">Načíst z formuláře</button><textarea data-ft="code" rows="6" spellcheck="false"></textarea><button type="button" data-ft-act="profile">Uložit nastavení z formuláře</button> <button type="button" data-ft-act="import">Uložit JSON/YAML</button><p>Jedno ruční nastavení pro každé připojení. Automatické přenosy nejsou aktivní.</p></details><details class="rosap-local-banner"><summary>Místní soubory a revize</summary><button type="button" data-ft-act="local">Načíst místní soubory</button><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Soubor</th><th>Typ</th><th>Velikost</th><th>Akce</th></tr></thead><tbody data-ft="local"></tbody></table></div></details><div data-ft="history-slot"></div><details class="rosap-local-banner" data-ft-history><summary>Historie přenosů</summary><button type="button" data-ft="history-pin" hidden>Připnout</button><div class="rosap-table-scroll"><table class="rosap-server-table"><thead><tr><th>Čas</th><th>Připojení</th><th>Operace</th><th>Soubor</th><th>Velikost</th><th>Čas (s)</th><th>Výsledek</th></tr></thead><tbody data-ft="history"></tbody></table></div></details><details class="rosap-local-banner" data-ft="more" hidden><summary>Další funkce (1)</summary></details></details>'''

    html=html.replace('id="file-transfers"','id="file-transfers" data-mode="'+mode+'" data-view="'+view+'"')
    if mode=='packages':
        html=html.replace('<summary>Distribuce a přenos souborů</summary>','<summary>Dostupné a stažené instalační balíčky</summary>')
        html=html.replace('Bez automatické instalace a bez zápisu do konfigurace HA.','Stažení a případná podporovaná instalace jsou samostatné operace.')
        html=html.replace('<summary>Stahování souborů</summary>','<summary>Dostupné instalační balíčky</summary>')
        html=html.replace('<details class="rosap-local-banner"><summary>Nahrávání zdrojů a checkpointů</summary>','<details class="rosap-local-banner" hidden><summary>Nahrávání zdrojů a checkpointů</summary>')
        html=html.replace('<details class="rosap-local-banner"><summary>Nastavení cest a metadat (YAML / JSON)</summary>','<details class="rosap-local-banner" hidden><summary>Nastavení cest a metadat (YAML / JSON)</summary>')
        html=html.replace('<summary>Místní soubory a revize</summary>','<summary>Stažené instalační balíčky</summary>')
        html=html.replace('<div data-ft="history-slot"></div>','<div data-ft="history-slot" hidden></div>').replace('data-ft-history>','data-ft-history hidden>')
        html=html.replace('<th>Soubor</th><th>Typ</th><th>Velikost</th><th>Akce</th>','<th>App / Projekt</th><th>Verze</th><th>Původ</th><th>Zdroj</th><th>Velikost</th><th>Stav souboru</th><th>Akce</th>')
    else:
        html=html.replace('<summary>Stahování souborů</summary>','<summary>Dokumentace – stahování</summary>')
    return html
