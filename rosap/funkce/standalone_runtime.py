"""Local YAML-controlled HTTPS listener; optional own Supervisor port mapping."""
import ssl, time, socket, os, subprocess, tempfile, shutil, json
from urllib.request import Request, urlopen
from pathlib import Path
from threading import RLock, Thread
from http.server import ThreadingHTTPServer
from html import escape
from yaml_manager import validate_view

VIEW = 'samostatna_aplikace'
PORT = 8449

def local_config(manager):
    p = manager.path(VIEW, 'mistni')
    if not p.exists(): p = manager.path(VIEW, 'vychozi')
    if p.stat().st_size > 65536: raise ValueError('Konfigurace je příliš velká.')
    return validate_view(VIEW, p.read_text(encoding='utf-8'))[VIEW]

def check_tls(config, root=Path('/ssl')):
    paths = [root / Path(config['https'][k]).name for k in ('certfile','keyfile')]
    for p in paths:
        if not p.is_file(): raise ValueError('Chybí soubor: '+p.name)
        if not p.resolve().is_relative_to(root.resolve()): raise ValueError('Soubor je mimo adresář certifikátů.')
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    ctx.load_cert_chain(str(paths[0]),str(paths[1]))
    cert = ssl._ssl._test_decode_cert(str(paths[0]))
    now = time.time()
    if not ssl.cert_time_to_seconds(cert['notBefore']) <= now < ssl.cert_time_to_seconds(cert['notAfter']):
        raise ValueError('Certifikát není časově platný.')
    return ctx, cert

def internal_tls(config, root):
    root = Path(root)
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(root, 0o700)
    cfg = {'https': {'certfile': str(root / 'internal-cert.pem'), 'keyfile': str(root / 'internal-key.pem')}}
    try:
        ctx, cert = check_tls(cfg, root)
        if ssl.cert_time_to_seconds(cert['notAfter']) - time.time() > 14*86400:
            return ctx, cert, cfg
    except (ValueError, OSError):
        pass
    tmp = Path(tempfile.mkdtemp(dir=root))
    try:
        subprocess.run(['openssl','req','-x509','-newkey','rsa:2048','-nodes','-sha256','-days','90','-subj','/CN=rosap-internal','-keyout',str(tmp/'internal-key.pem'),'-out',str(tmp/'internal-cert.pem')], check=True, timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        os.chmod(tmp/'internal-key.pem',0o600)
        os.chmod(tmp/'internal-cert.pem',0o600)
        for name in ('internal-key.pem','internal-cert.pem'):
            os.replace(tmp/name,root/name)
    finally:
        shutil.rmtree(tmp,ignore_errors=True)
    ctx, cert = check_tls(cfg, root)
    return ctx, cert, cfg

def supervisor_request(path, payload=None):
    token = os.environ.get('SUPERVISOR_TOKEN')
    if not token:
        raise ValueError('Supervisor token není dostupný.')
    req = Request('http://supervisor'+path, data=None if payload is None else json.dumps(payload).encode(), headers={'Authorization':'Bearer '+token,'Content-Type':'application/json'})
    with urlopen(req, timeout=4) as response:
        obj=json.load(response)
    if obj.get('result') != 'ok':
        raise ValueError('Supervisor požadavek odmítl.')
    return obj.get('data')

def mapping_status(cfg, active, request=supervisor_request):
    info=request('/addons/self/info')
    network=info.get('network')
    if not isinstance(network,dict) or '8449/tcp' not in network:
        return 'Port není v dostupné definici Supervisoru.'
    current=network['8449/tcp']
    if current is not None:
        return f'Hostitelský port {current}; skutečná dostupnost není ověřena.'
    if not (active and cfg.get('mapovani_portu',False)):
        return 'Zakázáno. Pro povolení nastavte mapovani_portu: true (zpřístupní port i v LAN).'
    request('/addons/self/options', {'network':{**network,'8449/tcp':PORT}})
    return 'Mapování uloženo. Restartujte pouze ROSAP v HA, pokud není port dostupný. Neověřeno z klienta.'

class TLSHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    def process_request_thread(self, request, client_address):
        try:
            request.settimeout(8)
            request = self.context.wrap_socket(request, server_side=True)
        except (OSError, ssl.SSLError):
            request.close(); return
        super().process_request_thread(request, client_address)

class StandaloneRuntime:
    def __init__(self, manager, accounts, handler):
        self.manager=manager; self.accounts=accounts; self.handler=handler
        self.lock=RLock(); self.server=None; self.applied=None; self.status={}
    def stop(self):
        if self.server:
            self.server.shutdown(); self.server.server_close(); self.server=None
        if self.accounts is not None:
            self.accounts.active=False
            with self.accounts.lock: self.accounts.sessions.clear()
        self.applied=None
    def refresh(self):
        with self.lock:
            state={'Stav HTTPS':'Vypnuto','Certifikát':'Neověřeno','Port kontejneru':str(PORT),'Mapování portu HA':'Nutno ověřit v nastavení aplikace; není měřeno.'}
            try:
                cfg=local_config(self.manager)
                names=self.accounts.names() if self.accounts is not None else []
                state['Správci']=str(len(names))
                if not cfg['enabled'] and self.server: self.stop()
                if not self.server:
                    with socket.socket() as probe:
                        try: probe.bind(('0.0.0.0',PORT)); state['Port kontejneru']='8449 – volný při kontrole'
                        except OSError: state['Port kontejneru']='8449 – obsazený / nedostupný'
                mode=cfg['https'].get('mode','custom')
                state['Režim HTTPS']=mode
                if mode == 'tailscale':
                    state['Tailscale']='Vyžaduje soukromou službu HTTPS a povolení přístupu v Tailnet.'
                    if not cfg['enabled']:
                        state['Certifikát']='Interní certifikát se vytvoří automaticky po zapnutí.'
                        try: state['Mapování portu HA']=mapping_status(cfg, False)
                        except Exception: state['Mapování portu HA']='Kontrola Supervisoru nedostupná.'
                        self.status=state; return
                    if not names: raise ValueError('Nejprve vytvořte správce.')
                    ctx, cert, tls_cfg=internal_tls(cfg, self.accounts.path.parent / 'tls')
                    state['Proxy cíl']='https+insecure://127.0.0.1:8449 (pokud hostitelský port je 8449)'
                else:
                    ctx, cert=check_tls(cfg)
                    tls_cfg=cfg
                state['Certifikát']='Časově platný, odpovídající klíč'
                state['Platnost do']=cert['notAfter']
                state['DNS / IP certifikátu']=', '.join(v for k,v in cert.get('subjectAltName',()) if k in ('DNS','IP Address')) or 'SAN nenalezen'
                fingerprint=(cfg, tuple((Path(tls_cfg['https'][k]).stat().st_mtime_ns, Path(tls_cfg['https'][k]).stat().st_size) for k in ('certfile','keyfile')))
                if not cfg['enabled']:
                    if self.server: self.stop()
                    with socket.socket() as s:
                        try: s.bind(('0.0.0.0',PORT)); state['Port kontejneru']='8449 – volný při kontrole'
                        except OSError: state['Port kontejneru']='8449 – obsazený / nedostupný'
                elif not names: raise ValueError('Nejprve vytvořte správce.')
                else:
                    if self.server and self.applied != fingerprint: self.stop()
                    if self.server is None:
                        server=TLSHTTPServer(('0.0.0.0',PORT),self.handler)
                        server.context=ctx; server.rosap_standalone=True
                        Thread(target=server.serve_forever,daemon=True).start()
                        self.server=server; self.applied=fingerprint; self.accounts.active=True
                    state['Stav HTTPS']='Aktivní v kontejneru'
                    state['Port kontejneru']='8449 – naslouchá'
                state['Důvěra klienta']='Řetězec důvěry, shoda názvu a dostupnost z klienta nejsou ověřeny.'
            except Exception as exc:
                if self.server: self.stop()
                state['Stav HTTPS']='Neaktivní'
                state['Diagnostika']=str(exc) if isinstance(exc,(ValueError,OSError)) else type(exc).__name__
            try:
                state['Mapování portu HA']=mapping_status(cfg, bool(self.server))
            except Exception as exc:
                state['Mapování portu HA']='Kontrola nebo zápis neúspěšný: '+type(exc).__name__
            self.status=state
    def run(self):
        while True:
            self.refresh(); time.sleep(5)
    def render(self):
        with self.lock:
            return '<p>Konfigurace níže je místní. HTTPS port kontejneru je pevně 8449.</p>'+''.join('<p><strong>'+escape(k)+':</strong> '+escape(v)+'</p>' for k,v in self.status.items())+'<p><a href="https://login.tailscale.com/admin/dns" target="_blank" rel="noopener noreferrer">Tailscale DNS / HTTPS</a> · <a href="https://login.tailscale.com/admin/services" target="_blank" rel="noopener noreferrer">Tailscale Services</a></p><p>Po uložení se stav aktualizuje do několika sekund; obnovte stránku. Pro přístup použijte jméno z certifikátu a port namapovaný v HA.</p>'
