"""Local startup diagnostics; no telemetry or automatic installation."""
import os, platform, json, tempfile
from datetime import datetime, timezone
from pathlib import Path
from html import escape
from threading import RLock, Thread
from urllib.request import Request, build_opener
from mistni_server import NoRedirect
from lokality import validate_location
import yaml

class StartupCheck:
    def __init__(self, local, identity, version):
        self.local, self.identity = local, identity
        self.lock = RLock()
        self.rows = None
        self.running = False
        self.version = version
        self.checked = None
        self.history_file = Path("/data/startup_history.json")
        self.history = []
        self.history_error = False
        try:
            if self.history_file.exists():
                records = json.loads(self.history_file.read_text())
                if not isinstance(records, list) or not all(isinstance(r, dict) for r in records): raise ValueError()
                self.history = records[-30:]
        except (OSError, ValueError):
            self.history_error = True

    def record(self, rows):
        self.checked = datetime.now(timezone.utc).isoformat()
        required = ('Architektura', 'Supervisor API', 'Home Assistant Core', 'Lokální data', 'Konfigurace identity')
        states = {r['name']: r['state'] for r in rows}
        result = 'Kontrola prostředí úspěšná' if all(states.get(k) == 'OK' for k in required) else 'Kontrola vyžaduje pozornost'
        self.result = result
        if self.history_error: return
        previous = self.history[-1] if self.history else None
        if previous and previous.get('version') == self.version:
            record = dict(previous, checked=self.checked, result=result)
            history = self.history[:-1] + [record]
        else:
            record = dict(version=self.version, previous=previous.get('version') if previous else None, first_seen=self.checked, checked=self.checked, result=result)
            history = (self.history + [record])[-30:]
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', dir=self.history_file.parent, delete=False) as out:
                tmp = out.name
                json.dump(history, out, ensure_ascii=False)
                out.flush(); os.fsync(out.fileno())
            os.replace(tmp, self.history_file)
            self.history = history
        except OSError:
            self.history_error = True
        finally:
            if tmp and os.path.exists(tmp): os.unlink(tmp)

    def start(self):
        with self.lock:
            if self.running: return
            self.running = True
        Thread(target=self.collect, daemon=True).start()

    def collect(self):
        rows = []
        def add(name, state, detail): rows.append(dict(name=name,state=state,detail=detail))
        try:
            arch = platform.machine()
            add('Architektura', 'OK' if arch in ('aarch64','x86_64') else 'Chyba', arch)
            snap = self.local.snapshot()
            sup = snap.get('supervisor', {})
            add('Supervisor API', 'OK' if sup.get('available') else 'Nedostupné', 'Interní rozhraní; bez změn oprávnění.')
            core = snap.get('core', {})
            add('Home Assistant Core', 'OK' if core.get('available') else 'Nedostupné', str(core.get('data',{}).get('version','Neznámá verze'))+'; kompatibilita konkrétní integrace se ověřuje samostatně.')
            ok=False
            try:
                token=os.environ.get('SUPERVISOR_TOKEN','')
                if token:
                    req=Request('http://supervisor/core/api/',headers={'Authorization':'Bearer '+token})
                    with build_opener(NoRedirect()).open(req,timeout=3) as r: ok=r.status==200
            except Exception: pass
            add('HA Core REST API','OK' if ok else 'Nedostupné','Nepovinné pro základní rozhraní.')
            try:
                with tempfile.TemporaryFile(dir='/data') as f: f.write(b'ROSAP'); f.flush()
                add('Lokální data','OK','Zápis ověřen; dočasný soubor odstraněn.')
            except OSError: add('Lokální data','Chyba','Zápis selhal.')
            add('Konfigurace identity', 'Chyba' if not self.identity or self.identity.error else 'OK', 'Identita je dostupná; název a prefix lze nastavit samostatně.' if self.identity and not self.identity.error else 'Zkontrolujte konfiguraci a oprávnění.')
            ts=self.local.request('/addons/a0d7b954_tailscale/info',('state',))
            add('Tailscale','OK' if ts else 'Nepotvrzeno','Nepovinné; '+(str(ts.get('state','')) if ts else 'Není dostupné nebo chybí oprávnění.'))
            add('Soukromá distribuce','Volitelná','Nastavení v Aplikace a projekty; žádné automatické připojení.')
        except Exception:
            add('Diagnostika','Chyba','Kontrola nebyla dokončena.')
        finally:
            with self.lock:
                self.rows=rows
                try: self.record(rows)
                finally: self.running=False

    def config(self):
        d=(self.identity.data or {}) if self.identity else {}
        return {'location_name':d.get('location_name') or '', 'location_prefix':d.get('prefix') or ''}

    def execute(self, data):
        action=data.get('action')
        if action=='refresh': self.start()
        if action in ('status','refresh'):
            with self.lock: return {'rows':self.rows or [],'running':self.running,'config':self.config(),'version':self.version,'checked':self.checked,'result':getattr(self,'result',None),'history':self.history,'history_error':self.history_error}
        if action not in ('validate','save'): raise ValueError('Neznámá operace.')
        if not self.identity or self.identity.error: raise ValueError('Identita není dostupná; zkontrolujte konfiguraci HA.')
        raw=data.get('text')
        if raw is not None:
            if not isinstance(raw,str) or len(raw)>4096: raise ValueError('Neplatný kód.')
            if any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken,yaml.tokens.TagToken)) for t in yaml.scan(raw)): raise ValueError('YAML kotvy a tagy nejsou povoleny.')
            cfg=yaml.safe_load(raw)
        else: cfg=data.get('config')
        if not isinstance(cfg,dict) or set(cfg)!={'location_name','location_prefix'}: raise ValueError('Očekávány location_name a location_prefix.')
        name,prefix=validate_location(cfg['location_name'],cfg['location_prefix'])
        with self.lock:
            current=self.identity.identity.read()
            if current['configured'] and current['prefix']!=prefix: raise ValueError('Změna prefixu vyžaduje samostatnou migraci.')
            if action=='save':
                self.identity.registry.ensure_local_server(current['installation_id'],name,prefix)
                self.identity.data=self.identity.identity.configure(name,prefix)
        return {'config':{'location_name':name,'location_prefix':prefix},'message':'Uloženo místně.' if action=='save' else 'Konfigurace platná.'}

    def render(self):
        return '''<details open class="rosap-card rosap-form-panel" id="startup-check"><summary>Kontrola prostředí a první spuštění</summary><p>Kontrola při každém startu. Žádné automatické instalace ani restart HA.</p><div id="sc-version" role="status">Načítání stavu instalace…</div><div id="sc-rows">Čeká na načtení diagnostiky.</div><details><summary>Historie zjištěných verzí</summary><div id="sc-history"></div></details><button type="button" data-sc="refresh">Znovu ověřit</button><details><summary>Upravit identitu lokality</summary><button type="button" data-sc="manual">Ručně</button> <button type="button" data-sc="yaml">YAML / JSON</button><div id="sc-manual"><label>Název <input id="sc-name"></label><label>Prefix <input id="sc-prefix"></label></div><div id="sc-code" hidden><textarea id="sc-text" rows="5" style="width:100%"></textarea></div><button type="button" data-sc="validate">Validovat</button> <button type="button" data-sc="save">Uložit</button><p>Prefix po inicializaci nelze změnit bez migrace. Ostatní moduly nastavujte v jejich záložkách.</p></details><p id="sc-msg" role="status" aria-live="polite"></p></details>'''
