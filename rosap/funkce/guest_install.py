"""Restricted pilot: only the reviewed ROSAP Guest 0.1.15 archive."""
import base64, hashlib, io, json, os, shutil, tarfile, tempfile, time
from pathlib import Path, PurePosixPath
from urllib.request import Request, build_opener, ProxyHandler
from urllib.error import URLError
from mistni_server import NoRedirect
from threading import RLock

SHA='3b9864bf3a9d27a0ab2034abc4154153fc1a8623f29f932e6eabd7805f6eaac6'
SLUG='guest_dashboard_rosap'
APP='local_'+SLUG
VERSION='0.1.15'
ROOT=Path('/local_apps')
DATA=Path('/data/guest_install')
PACKAGE=DATA/'guest.tar.gz'
LOCK=RLock()
LIMIT=256*1024

def api(path, body=None):
    token=os.environ.get('SUPERVISOR_TOKEN')
    if not token: raise ValueError('Chybí Supervisor API token.')
    req=Request('http://supervisor'+path, data=None if body is None else json.dumps(body).encode(),headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'},method='GET' if body is None else 'POST')
    try:
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=30) as response:
            result=json.loads(response.read(1048576))
    except (OSError,ValueError,URLError) as exc:
        raise ValueError('Supervisor API: požadavek selhal; stav ověřte před opakováním.') from exc
    if result.get('result')!='ok': raise ValueError('Supervisor API požadavek nepotvrdil.')
    return result.get('data') or {}

def check_blob(blob):
    if len(blob)>LIMIT or hashlib.sha256(blob).hexdigest()!=SHA: raise ValueError('Balíček není schválený ROSAP Guest 0.1.15 (SHA-256).')
    seen=set(); total=0
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as t:
        for m in t:
            p=PurePosixPath(m.name)
            if p.is_absolute() or '..' in p.parts or not p.parts or p.parts[0]!=SLUG or not (m.isfile() or m.isdir()) or p in seen or len(seen)>=100:
                raise ValueError('Nepovolená struktura archivu.')
            seen.add(p); total+=m.size
            if total>4*1024*1024: raise ValueError('Rozbalený archiv je příliš velký.')
    if not all(PurePosixPath(SLUG+'/'+f) in seen for f in ('config.yaml','Dockerfile','server.py')): raise ValueError('Neúplný archiv.')
    return blob

def unpack(blob, dest):
    check_blob(blob)
    with tarfile.open(fileobj=io.BytesIO(blob),mode='r:gz') as t:
        for m in t:
            p=dest.joinpath(*PurePosixPath(m.name).parts[1:])
            if m.isdir(): p.mkdir(parents=True,exist_ok=True)
            else:
                p.parent.mkdir(parents=True,exist_ok=True)
                with t.extractfile(m) as src,p.open('xb') as dst: shutil.copyfileobj(src,dst)

def current():
    info=api('/addons/'+APP+'/info')
    return str(info.get('version','')),str(info.get('state',''))

def preflight():
    if not any(line.split()[4] == str(ROOT) for line in Path('/proc/self/mountinfo').read_text().splitlines()) or not os.access(ROOT,os.W_OK): raise ValueError('Chybí zapisovatelný mount /local_apps.')
    # Verify actual write access, not only mode bits.
    with tempfile.TemporaryDirectory(prefix='.rosap-probe-',dir=ROOT): pass
    version,state=current()
    if version not in ('0.1.14',VERSION): raise ValueError('Pilot vyžaduje již nainstalovaný Guest 0.1.14 nebo 0.1.15.')
    target=ROOT/SLUG
    if target.is_symlink() or not target.is_dir() or any(p.is_symlink() for p in target.rglob('*')): raise ValueError('Neočekávaný adresář místní aplikace.')
    import yaml
    cfg=yaml.safe_load((target/'config.yaml').read_text())
    if cfg.get('slug')!=SLUG or str(cfg.get('version')) not in ('0.1.14',VERSION): raise ValueError('Nesouhlasí identita nebo verze zdrojů.')
    supervisor=api('/supervisor/info')
    if supervisor.get('healthy') is not True or supervisor.get('supported') is not True: raise ValueError('Supervisor není potvrzen jako zdravý a podporovaný.')
    arch=api('/info').get('arch')
    if arch not in ('aarch64','amd64'): raise ValueError('Nepodporovaná architektura nebo nezjištěná architektura.')
    if shutil.disk_usage(ROOT).free<512*1024*1024: raise ValueError('Méně než 512 MiB volného místa; instalaci neprovádím.')
    store=api('/store/addons/'+APP)
    if not store.get('installed'): raise ValueError('Katalog nepotvrdil existující lokální aplikaci.')
    return {'version':version,'state':state,'source_version':str(cfg['version']),'arch':arch}

def execute(data):
    with LOCK:
        DATA.mkdir(mode=0o700,parents=True,exist_ok=True)
        action=data.get('action')
        if action=='pilot_upload':
            try: blob=base64.b64decode(data.get('blob',''),validate=True)
            except (TypeError,ValueError): raise ValueError('Neplatný přenos archivu.')
            check_blob(blob)
            with tempfile.NamedTemporaryFile(dir=DATA,delete=False) as f: f.write(blob); tmp=Path(f.name)
            os.replace(tmp,PACKAGE)
            return {'message':'Archiv uložen; SHA-256 souhlasí. Zatím žádná instalace.','sha256':SHA,'size':len(blob),'path':str(PACKAGE)}
        if action=='pilot_downloaded':
            name=data.get('filename','')
            if not isinstance(name,str) or Path(name).name!=name or not name.endswith('.tar.gz'): raise ValueError('Neplatný název archivu.')
            p=Path('/data/private_sources/downloads')/name
            if not p.is_file() or p.is_symlink() or p.stat().st_size>LIMIT: raise ValueError('Stažený archiv nebyl nalezen.')
            blob=check_blob(p.read_bytes())
            with tempfile.NamedTemporaryFile(dir=DATA,delete=False) as f: f.write(blob); tmp=Path(f.name)
            os.replace(tmp,PACKAGE)
            return {'message':'Stažený archiv ověřen a připraven; zatím bez instalace.','sha256':SHA}
        if action=='pilot_check':
            if not PACKAGE.is_file(): raise ValueError('Nejprve nahrajte nebo vyberte stažený archiv.')
            check_blob(PACKAGE.read_bytes()); s=preflight()
            return {'message':f"Guest {s['version']} ({s['state']}), zdroj {s['source_version']}, {s['arch']}; SHA-256 a základní podmínky OK. Dostupnost v katalogu se ověří po přípravě zdrojů.",'sha256':SHA,**s}
        if action=='pilot_stage':
            if (DATA/'update_requested.json').exists(): raise ValueError('Aktualizace již byla vyžádána; nejprve ověřte stav. Další pokus vyžaduje ruční kontrolu administrátorem.')
            if data.get('confirm')!=VERSION: raise ValueError('Chybí potvrzení přípravy zdrojů.')
            blob=check_blob(PACKAGE.read_bytes()); s=preflight()
            if s['version']==VERSION: raise ValueError('Verze již nainstalována.')
            target=ROOT/SLUG
            backup=DATA/('source_backup_'+str(time.time_ns()))
            shutil.copytree(target,backup)
            with tempfile.TemporaryDirectory(prefix='.rosap-stage-',dir=ROOT) as temp:
                tmp=Path(temp); new=tmp/'new'; new.mkdir(); unpack(blob,new)
                old=tmp/'old'; target.rename(old)
                try: new.rename(target)
                except BaseException: old.rename(target); raise
            # Sources are staged even if catalog reload fails; backup remains available.
            try:
                api('/store/reload',{})
                info=api('/store/addons/'+APP)
                if str(info.get('version_latest'))!=VERSION or not info.get('installed'): raise ValueError('Katalog nepotvrdil novou verzi.')
                api('/store/addons/'+APP+'/availability')
            except ValueError as exc:
                raise ValueError('Zdroje připraveny, záloha '+str(backup)+'. Katalog/dostupnost nepotvrzeny; neaktualizuji.') from exc
            return {'message':'Zdroje připraveny, katalog a dostupnost ověřeny. Aktualizaci potvrďte samostatně.','path':str(backup)}
        if action=='pilot_update':
            if (DATA/'update_requested.json').exists(): raise ValueError('Aktualizace již byla vyžádána; nejprve ověřte stav. Další pokus vyžaduje ruční kontrolu administrátorem.')
            if data.get('confirm')!=VERSION: raise ValueError('Chybí potvrzení aktualizace.')
            blob=check_blob(PACKAGE.read_bytes()); s=preflight()
            if s['version']!= '0.1.14' or s['source_version']!=VERSION: raise ValueError('Nejprve připravte zdroje, nebo je již nainstalováno.')
            # Recompare all staged file contents against approved artifact.
            with tempfile.TemporaryDirectory(dir=DATA) as d:
                expected=Path(d); unpack(blob,expected)
                def files(root): return {str(p.relative_to(root)):hashlib.sha256(p.read_bytes()).hexdigest() for p in root.rglob('*') if p.is_file()}
                if files(expected)!=files(ROOT/SLUG): raise ValueError('Zdroje se změnily po přípravě.')
            info=api('/store/addons/'+APP)
            if str(info.get('version_latest'))!=VERSION or not info.get('installed'): raise ValueError('Katalog nepotvrdil přesnou verzi.')
            api('/store/addons/'+APP+'/availability')
            marker=DATA/'update_requested.json'
            with marker.open('x') as f: json.dump({'requested_at':time.time(),'version':VERSION,'job_id':None},f)
            job=api('/store/addons/'+APP+'/update',{'backup':True,'background':True})
            if job.get('job_id'):
                with tempfile.NamedTemporaryFile(mode='w',dir=DATA,delete=False) as f: json.dump({'requested_at':time.time(),'version':VERSION,'job_id':job['job_id']},f); tmp=Path(f.name)
                os.replace(tmp,marker)
            return {'message':'Supervisor přijal požadavek na aktualizaci s HA zálohou; výsledek ověřte tlačítkem Stav. Nejde o potvrzení dokončení.','job_id':job.get('job_id','')}
        if action=='pilot_status':
            v,s=current(); marker=DATA/'update_requested.json'; record=json.loads(marker.read_text()) if marker.exists() else {}
            return {'message':f'Nainstalovaná verze: {v}; stav: {s}.'+(' Požadavek na aktualizaci evidován; neopakovat bez ověření.' if record and v!=VERSION else ''),'version':v,'state':s,'job_id':record.get('job_id') or ''}
        raise ValueError('Neznámá operace pilotu.')
