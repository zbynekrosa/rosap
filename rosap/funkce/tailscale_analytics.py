"""Local, read-only VPN reachability measurements; no VPN credentials."""
import ipaddress
import json
import time
import http.client
from pathlib import Path
from threading import Thread, RLock
from html import escape
from datetime import datetime, timezone

class TailscaleAnalytics:
    def __init__(self, local, identity, options='/data/options.json'):
        self.local = local
        self.identity = identity
        self.options = Path(options)
        self.lock = RLock()
        self.snapshot = None

    def collect(self):
        opts = json.loads(self.options.read_text()) if self.options.exists() else {}
        own = opts.get('tailscale_local_ip', '')
        rows = []
        for entry in opts.get('tailscale_peers', [])[:16]:
            name, sep, raw = entry.partition('=')
            try:
                ip = ipaddress.IPv4Address(raw.strip())
                if not sep or not name.strip() or ip not in ipaddress.IPv4Network('100.64.0.0/10') or str(ip) == own.strip():
                    raise ValueError()
            except ValueError:
                rows.append((name[:80], raw[:80], 'Neplatná konfigurace / vlastní IP', None))
                continue
            start = time.monotonic()
            conn = http.client.HTTPConnection(str(ip), 8123, timeout=3)
            try:
                conn.request('GET', '/', headers={'Connection':'close'})
                response = conn.getresponse()
                rows.append((name[:80], str(ip), 'HTTP '+str(response.status), round((time.monotonic()-start)*1000,1)))
            except (OSError, http.client.HTTPException):
                rows.append((name[:80], str(ip), 'Nedostupné', None))
            finally:
                conn.close()
        app = self.local.request('/addons/a0d7b954_tailscale/info', ('state','version'))
        with self.lock:
            self.snapshot = (own, app, rows, datetime.now(timezone.utc).isoformat(timespec='seconds'))

    def start(self):
        def worker():
            while True:
                try:
                    self.collect()
                except Exception:
                    with self.lock:
                        self.snapshot = None
                time.sleep(60)
        Thread(target=worker, daemon=True, name='rosap-vpn-analytics').start()

    def render(self):
        h = lambda v: escape(str(v), quote=True)
        with self.lock:
            snap = self.snapshot
        head = '<details class="rosap-local-server" open><summary>Tailscale – síťová analytika</summary>'
        if snap is None:
            return head+'<p>Čeká na první měření nebo konfigurace není dostupná.</p></details>'
        own, app, rows, stamp = snap
        app = app or {}
        result = head+f'<p>Místní VPN IP (konfigurace): {h(own or "Nenastavena")}</p><p>Tailscale aplikace: {h(app.get("state", "Neověřeno"))} · {h(app.get("version", "Neznámá verze"))}</p><p>Poslední měření (UTC): {h(stamp)}</p>'
        for name, ip, status, ms in rows:
            result += f'<div class="rosap-local-row"><span>{h(name)} · {h(ip)}</span><strong>{h(status)} · {h(str(ms)+" ms" if ms is not None else "—")}</strong></div>'
        if not rows:
            result += '<p>Žádné protistrany nenastaveny.</p>'
        return result+'<p>Odezva HTTP na portu 8123, nikoli ICMP ping. Typ VPN trasy (direct/DERP), přenosy a párování ROSAP: zatím neověřeno. Výsledky obnovíte načtením stránky.</p></details>'
