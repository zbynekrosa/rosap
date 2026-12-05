"""Explicit peer inventory and read-only HTTP monitoring."""
import ipaddress, json, os, re, time, http.client, yaml
from pathlib import Path
from threading import RLock, Thread, Event
from html import escape
from datetime import datetime, timezone

class PeerMonitor:
    def __init__(self, local, identity, storage='/data/peer_inventory.json', options='/data/options.json'):
        self.local, self.identity = local, identity
        self.path, self.options = Path(storage), Path(options)
        self.lock = RLock()
        self.wake = Event()
        self.rows = {}
        self.stamp = None
        self.peers = []
        if self.path.exists():
            self.peers = self.validate(json.loads(self.path.read_text()))
    def validate(self, data):
        if not isinstance(data, dict) or set(data) != {'servery'} or not isinstance(data['servery'], list) or len(data['servery']) > 32:
            raise ValueError('Očekáván seznam servery (max. 32).')
        result, names, ips = [], set(), set()
        own = (self.identity.data or {}) if self.identity else {}
        opts = json.loads(self.options.read_text()) if self.options.exists() else {}
        for p in data['servery']:
            if not isinstance(p, dict) or set(p) != {'nazev','prefix','adresa','sit','ha_port'}: raise ValueError('Neplatná pole serveru.')
            name, prefix, network, port = (p[k] for k in ('nazev','prefix','sit','ha_port'))
            if not isinstance(name,str) or not name.strip() or len(name)>80 or not isinstance(prefix,str) or not re.fullmatch('[a-z0-9_]{1,40}',prefix): raise ValueError('Neplatný název nebo prefix.')
            ip = ipaddress.IPv4Address(p['adresa'])
            if network not in ('tailscale','lan','vpn') or type(port) is not int or port != 8123: raise ValueError('Podporován IPv4 a HA port 8123.')
            allowed = ['100.64.0.0/10'] if network=='tailscale' else ['10.0.0.0/8','172.16.0.0/12','192.168.0.0/16']
            if not any(ip in ipaddress.ip_network(n) for n in allowed) or ip in ipaddress.ip_network('172.30.0.0/16'): raise ValueError('Nepovolená síťová adresa.')
            if prefix==own.get('prefix') or str(ip)==opts.get('tailscale_local_ip') or prefix in names or str(ip) in ips: raise ValueError('Vlastní nebo duplicitní server.')
            names.add(prefix); ips.add(str(ip)); result.append(dict(p, adresa=str(ip), nazev=name.strip()))
        return result
    def execute(self, data):
        with self.lock:
            if data.get('action')=='status': return {'rows':self.rows,'stamp':self.stamp}
            if data.get('action')=='measure': self.wake.set(); return {'queued':True}
            if data.get('action')=='read': return {'yaml':yaml.safe_dump({'servery':self.peers},allow_unicode=True,sort_keys=False)}
            if data.get('action')!='save': raise ValueError('Neplatná operace.')
            raw=data.get('text')
            if not isinstance(raw,str) or len(raw)>16000: raise ValueError('Neplatná konfigurace.')
            # Reject aliases and anchors, limit structure before loading.
            if any(isinstance(t,(yaml.tokens.AliasToken,yaml.tokens.AnchorToken)) for t in yaml.scan(raw)): raise ValueError('YAML aliasy nejsou povoleny.')
            peers=self.validate(yaml.safe_load(raw))
            self.path.parent.mkdir(parents=True,exist_ok=True)
            tmp=self.path.with_suffix('.tmp')
            with open(tmp,'w') as f: json.dump({'servery':peers},f,ensure_ascii=False); f.flush(); os.fsync(f.fileno())
            os.replace(tmp,self.path); self.peers=peers; self.rows={}; self.stamp=None
            self.wake.set()
            return {'saved':True}
    def collect(self):
        with self.lock: peers=list(self.peers)
        rows={}
        for p in peers:
            start=time.monotonic(); conn=http.client.HTTPConnection(p['adresa'],8123,timeout=3)
            try:
                conn.request('GET','/',headers={'Connection':'close'}); r=conn.getresponse(); rows[p['prefix']]=(str(r.status),round((time.monotonic()-start)*1000,1))
            except (OSError,http.client.HTTPException) as exc: rows[p['prefix']]=('Nedostupné: '+str(exc)[:180],None)
            finally: conn.close()
        with self.lock:
            if peers==self.peers: self.rows=rows; self.stamp=datetime.now(timezone.utc).isoformat(timespec='seconds')
    def start(self):
        def run():
            while True:
                try: self.collect()
                except Exception: print('ROSAP: chyba monitoringu',flush=True)
                self.wake.wait(60)
                self.wake.clear()
        Thread(target=run,daemon=True).start()
    def render(self):
        return '<section class="rosap-local-server" id="peer-live"><h3>Dostupnost serverů</h3><p>HTTP z této instalace; nikoli stav VPN trasy ani autorizace ROSAP.</p><p id="peer-stamp">Načítání měření…</p><button type="button" data-peer="measure">Změřit nyní</button><p id="peer-status" role="status"></p></section>'
    def banners(self):
        h=lambda x:escape(str(x),quote=True)
        with self.lock: peers=list(self.peers); rows=dict(self.rows)
        return ''.join(f'<section class="rosap-local-server"><h3>{h(p["nazev"])} – vzdálený server</h3><p>{h(p["adresa"])} · {h(p["sit"])} · {h(p["prefix"])}</p><p data-peer-result="{h(p["prefix"])}">Čeká na výsledek…</p><p>Výměna dat ROSAP: neaktivní</p></section>' for p in peers)
    def controls(self):
        return '''<details class="rosap-local-server"><summary>+ Přidat server / spravovat evidenci</summary><p><button type="button" data-peer="manual">Ručně</button> <button type="button" data-peer="yaml">YAML</button></p><div id="peer-discover" hidden>Automatické vyhledávání není dostupné; zadejte známou adresu ručně nebo v YAML.</div><div id="peer-manual"><label>Název <input id="peer-name"></label><label>Prefix <input id="peer-prefix"></label><label>IPv4 <input id="peer-ip"></label><label>Síť <select id="peer-net"><option>tailscale</option><option>lan</option><option>vpn</option></select></label><button type="button" data-peer="append">Přidat do YAML</button></div><div id="peer-yaml" hidden><p>Úplný seznam vzdálených serverů. Odebrání položky odstraní pouze evidenci.</p><textarea id="peer-text" rows="12" style="width:100%"></textarea><button type="button" data-peer="read">Načíst uložené</button><button type="button" data-peer="save">Uložit evidenci</button></div><p id="peer-msg" role="status"></p></details>'''
