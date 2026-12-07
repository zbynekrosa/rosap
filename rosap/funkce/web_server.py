"""ROSAP - webove rozhrani a ochrana pozadavku."""

from http.server import BaseHTTPRequestHandler
from http.server import ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from pathlib import Path
from threading import RLock
import json
import secrets
import time
import re
from html import escape

ROOT = Path(__file__).resolve().parent.parent

from yaml_manager import YamlManager, ConfigError, VIEWS, validate_view
import yaml
from ui_renderer import UIRenderer
from server_cards import render_servers
import logging
import ssl
from threading import Thread
from standalone import Standalone
from standalone_runtime import StandaloneRuntime
from yaml_editor import YamlEditor
from mistni_server import LocalServer
from tailscale_analytics import TailscaleAnalytics
from peer_monitor import PeerMonitor
from evidence import UnifiedRegistry
import operational_db
from identita_serveru import ServerIdentity
from evidence_ui import EvidenceUI
from usporadani import (
    LayoutManager, LayoutCatalog,
    LayoutAPI, LayoutError,
)
from autorizace import Authorization, AuthorizationError

VERSION = "0.1.36"
import overview
import mail_inventory
import mail_secure
import mail_web
import remote_api
import file_transfer
import project_workspace
import data_catalog
import mail_readiness
import private_sources
import guest_install
from startup_check import StartupCheck
INGRESS_IP = "172.30.32.2"
MAX_BODY = 524288
PAGE_TIMEOUT = 3600
MAX_PAGES = 256


class PageSessions:

    def __init__(self):
        self.items = {}
        self.lock = RLock()

    def cleanup(self):
        now = time.monotonic()

        for token in list(self.items):
            if self.items[token]["expires"] <= now:
                self.items.pop(token, None)

    def create(self, view, user_id):

        with self.lock:
            self.cleanup()

            if len(self.items) >= MAX_PAGES:
                oldest = min(
                    self.items,
                    key=lambda key: self.items[key]["expires"],
                )
                self.items.pop(oldest, None)

            token = secrets.token_urlsafe(32)

            self.items[token] = {
                "view": view,
                "user_id": user_id,
                "expires": time.monotonic() + PAGE_TIMEOUT,
            }

            return token

    def valid(self, token, view, user_id):

        with self.lock:
            self.cleanup()

            item = self.items.get(token)

            return bool(
                item and item["view"] == view
                and item["user_id"] == user_id
            )


def make_handler(
    manager,
    allowed_ip=INGRESS_IP,
    enable_editor=False,
    registry=None,
    layout=None,
    standalone=None,
):

    if registry is not None and layout is None:
        raise ValueError("Chybi spravce usporadani.")

    evidence_ui = (
        EvidenceUI(registry, layout)
        if registry is not None else None
    )

    renderer = UIRenderer(
        manager, layout, evidence_ui
    )

    layout_api = (
        LayoutAPI(
            layout,
            LayoutCatalog(manager, renderer, registry),
        )
        if layout is not None else None
    )

    server_identity = ServerIdentity(registry) if registry is not None else None
    if server_identity is not None:
        server_identity.prepare()

    local_server = LocalServer()
    local_server.start()
    startup_check = StartupCheck(local_server, server_identity, VERSION)
    startup_check.start()
    vpn = TailscaleAnalytics(local_server, server_identity)
    vpn.start()
    peers = PeerMonitor(local_server, server_identity)
    peers.start()

    editor = YamlEditor(manager)
    pages = PageSessions()
    backup_tickets = overview.Tickets()
    authorization = Authorization(
        trusted_ip=allowed_ip
    )

    class Handler(BaseHTTPRequestHandler):

        def setup(self):
            super().setup()
            self.connection.settimeout(15)

        def log_message(self, fmt, *args):
            print(
                "HTTP request",
                self.command,
                flush=True,
            )

        def is_standalone(self):
            return bool(getattr(self.server, 'rosap_standalone', False))

        def identify(self):
            if self.is_standalone():
                if standalone is None: raise AuthorizationError('Disabled')
                return standalone.identify(self.headers)
            return authorization.identify(self.client_address[0], self.headers)

        def require_admin(self):
            identity = self.identify()
            if not identity.is_admin: raise AuthorizationError('Admin required')
            return identity

        def allowed(self):
            if self.is_standalone():
                try: self.require_admin(); return True
                except AuthorizationError: return False


            return (
                self.client_address[0] == allowed_ip
            )

        def send_data(
            self,
            body,
            status=200,
            mime="text/html; charset=utf-8",
            cache="no-store",
            cookie=None,
        ):

            if isinstance(body, str):
                body = body.encode("utf-8")

            self.send_response(status)

            self.send_header("Content-Type", mime)
            if cookie: self.send_header("Set-Cookie", cookie)
            self.send_header(
                "Content-Length", str(len(body))
            )
            self.send_header(
                "Cache-Control", cache
            )
            self.send_header(
                "X-Content-Type-Options", "nosniff"
            )
            self.send_header(
                "Referrer-Policy", "no-referrer"
            )

            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; "
                "script-src 'self'; "
                "style-src 'self' 'unsafe-inline'; "
                "img-src 'self'; "
                "connect-src 'self'; manifest-src 'self'; worker-src 'self'; "
                "base-uri 'none'; "
                "form-action 'none'; "
                "object-src 'none'"
            )

            self.end_headers()
            self.wfile.write(body)

        def send_json(self, data, status=200, cookie=None):

            self.send_data(
                json.dumps(
                    data, ensure_ascii=False
                ),
                status,
                "application/json; charset=utf-8", cookie=cookie,
            )

        def do_GET(self):
            route = urlsplit(self.path)
            public = {'/assets/login-logo.png': ('login-logo.png','image/png'), '/manifest.json': ('manifest.json','application/manifest+json'), '/sw.js':('sw.js','application/javascript'), '/assets/pwa.js':('pwa.js','application/javascript'), '/assets/admins.js':('admins.js','application/javascript'), '/assets/icon-192.png':('icon-192.png','image/png'), '/assets/icon-512.png':('icon-512.png','image/png')}
            if self.is_standalone():
                if route.path in public:
                    file,mime=public[route.path]; self.send_data((ROOT/'grafika'/file).read_bytes(),mime=mime); return
                if not self.allowed():
                    if route.path not in ('/','/index.html'):
                        self.send_json({'error':'Přihlášení vyžadováno.'},401); return
                    self.send_data('<!doctype html><html lang="cs"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><link rel="manifest" href="manifest.json"><link rel="apple-touch-icon" href="assets/icon-192.png"><title>ROSAP – přihlášení</title><body style="font:16px system-ui;max-width:380px;margin:10vh auto;padding:20px"><h1><img src="assets/login-logo.png" alt="ROSAP HA" style="width:100%;height:auto;background:#000"></h1><form method="post" data-rosap-login><p><label>Uživatel <input name="name" autocomplete="username" required></label></p><p><label>Heslo <input name="password" type="password" autocomplete="current-password" required></label></p><button>Přihlásit</button><p role="status"></p></form><script src="assets/admins.js" defer></script><script src="assets/pwa.js" defer></script></body></html>'); return

            if not self.allowed():
                self.send_json(
                    {"error": "Pristup odmitnut."}, 403
                )
                return

            route = urlsplit(self.path)

            if route.path == "/api/auth/status":

                result = {
                    "trusted_ingress": not self.is_standalone(),
                    "identity_verified": False,
                    "administrator": False,
                    "write_enabled": False,
                }

                try:

                    identity = self.identify()

                    result["identity_verified"] = True

                    result["administrator"] = (
                        identity.is_admin
                    )
                    result["write_enabled"] = bool(
                        enable_editor and identity.is_admin
                    )

                except AuthorizationError:
                    pass

                self.send_json(result)

                return

            if route.path == '/api/backup-download':
                try:
                    if self.is_standalone() or not enable_editor: raise ValueError()
                    identity = self.require_admin()
                    ticket = parse_qs(route.query).get('ticket', [''])[0]
                    slug = backup_tickets.consume(identity.user_id, ticket)
                    if not any(b['slug']==slug and b['local'] for b in overview.backups()): raise ValueError()
                    upstream = overview.request('/backups/'+slug+'/download?location=.local', timeout=60)
                    if upstream.headers.get('Content-Type','').split(';')[0] not in ('application/x-tar','application/octet-stream','application/tar'):
                        upstream.close(); raise ValueError()
                except Exception:
                    self.send_json({'error':'Stažení místní zálohy není dostupné.'},403); return
                with upstream:
                    self.send_response(200)
                    self.send_header('Content-Type','application/octet-stream')
                    self.send_header('Content-Disposition','attachment; filename="ha-backup-'+slug+'.tar"')
                    self.send_header('Cache-Control','no-store')
                    self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Referrer-Policy','no-referrer')
                    length=upstream.headers.get('Content-Length','')
                    if length.isdigit(): self.send_header('Content-Length',length)
                    self.send_header('Connection','close')
                    self.end_headers(); self.close_connection=True
                    try:
                        self.connection.settimeout(60)
                        while True:
                            chunk=upstream.read(262144)
                            if not chunk: break
                            self.wfile.write(chunk)
                    except (OSError,ValueError): pass
                return

            assets = {
                '/assets/project_workspace.js': (ROOT/'grafika/project_workspace.js','application/javascript; charset=utf-8'),
                '/assets/overview.js': (ROOT/'grafika/overview.js','application/javascript; charset=utf-8'),
                "/assets/startup_check.js": (ROOT / "grafika/startup_check.js", "application/javascript; charset=utf-8"),
                "/assets/admins.js": (ROOT / "grafika/admins.js", "application/javascript; charset=utf-8"),
                "/assets/mail_inventory.js": (ROOT / "grafika/mail_inventory.js", "application/javascript; charset=utf-8"),
                "/assets/private_sources.js": (ROOT / "grafika/private_sources.js", "application/javascript; charset=utf-8"),
                "/assets/peer_monitor.js": (ROOT / "grafika/peer_monitor.js", "application/javascript; charset=utf-8"),
                "/assets/layout.js": (
                    ROOT / "grafika/usporadani.js",
                    "application/javascript; charset=utf-8",
                ),
                "/assets/layout.css": (
                    ROOT / "grafika/usporadani.css",
                    "text/css; charset=utf-8",
                ),
                "/assets/evidence.css": (
                    ROOT / "grafika/evidence.css",
                    "text/css; charset=utf-8",
                ),
                "/assets/navigace.js": (
                    ROOT / "grafika/navigace.js",
                    "application/javascript; charset=utf-8",
                ),
                "/assets/styl.css": (
                    ROOT / "grafika/styl.css",
                    "text/css; charset=utf-8",
                ),
                "/assets/editor.css": (
                    ROOT / "grafika/yaml_editor.css",
                    "text/css; charset=utf-8",
                ),
                "/assets/editor.js": (
                    ROOT / "grafika/yaml_editor.js",
                    "application/javascript; charset=utf-8",
                ),
                "/assets/logo.png": (
                    ROOT / "logo.png",
                    "image/png",
                ),
            }

            if route.path in assets:

                path, mime = assets[route.path]

                self.send_data(
                    path.read_bytes(),
                    mime=mime,
                    cache="private, max-age=3600",
                )
                return

            if route.path not in ("/", "/index.html"):

                self.send_json(
                    {"error": "Nenalezeno."}, 404
                )
                return

            query = parse_qs(route.query)

            device = query.get(
                "device", ["desktop"]
            )[0]

            if device not in ("desktop", "mobile"):
                self.send_json(
                    {"error": "Neplatne zarizeni."}, 400
                )
                return

            try:
                menu = renderer.menu_config()

                default_view = menu["layout"][device][
                    "default_view"
                ]

            except (ConfigError, OSError, ValueError):
                self.send_json(
                    {"error": "Menu nelze nacist."}, 500
                )
                return

            view = query.get(
                "view", [default_view]
            )[0]

            if view is not None and view not in VIEWS:
                self.send_json(
                    {"error": "Nezname zobrazeni."}, 400
                )
                return

            perspective = query.get(
                "perspective", [None]
            )[0]

            if perspective not in (
                None, "items", "servers"
            ):
                self.send_json(
                    {"error": "Neplatny pohled."}, 400
                )
                return

            try:

                token = ""

                identity_verified = False
                administrator = False

                try:
                    identity = self.identify()
                    identity_verified = True
                    administrator = identity.is_admin
                except AuthorizationError:
                    pass

                if enable_editor and administrator and view is not None and not (self.is_standalone() and view == "samostatna_aplikace"):
                    token = pages.create(
                        view, identity.user_id
                    )

                runtime = {
                    "platforma": "Spuštěna",
                    "verze": VERSION,
                }

                content = renderer.render_page(
                    view, runtime, device, perspective
                )

                if view == "prehled" and token and self.is_standalone():
                    content = content.replace("</main>", startup_check.render() + "</main>", 1)

                if view == "aplikace" and token:
                    if not self.is_standalone():
                        start = content.index('<main class="rosap-main">') + len('<main class="rosap-main">')
                        end = content.index('</main>', start)
                        selected = query.get('project', ['rosap_ha'])[0]
                        body = project_workspace.render(registry, server_identity, selected, device, VERSION, layout)
                        content = content[:start] + body + content[end:]
                    else:
                        content = content.replace("</main>", private_sources.render() + "</main>", 1)

                if view == "lokality_a_servery" and administrator:
                    config = manager.read(view)["data"]
                    body = render_servers(config, peers, server_identity, local_server, renderer, device)
                    start = content.index('<main class="rosap-main">') + len('<main class="rosap-main">')
                    end = content.index('</main>', start)
                    content = content[:start] + body + content[end:]

                if token and not self.is_standalone() and view in ('prehled','lokality_a_servery','nastaveni'):
                    start = content.index('<main class="rosap-main">') + len('<main class="rosap-main">')
                    if view == "prehled":
                        from panel_order import render_order
                        details = (server_identity.render() if server_identity else '') + local_server.render()
                        server_info='<details class="rosap-local-banner"><summary>Informace o serveru</summary>'+overview.server_summary(local_server, VERSION)+mail_inventory.identity_panel(view)+'<details><summary>Podrobné systémové údaje</summary>'+details+'</details></details>'
                        items={'summary':server_info, **overview.panels(), 'startup':startup_check.render().replace('Kontrola prostředí a první spuštění</summary>','Historie a diagnostika místního serveru</summary>',1), 'more':'<details class="rosap-local-banner"><summary>Další funkce</summary><p>Uspořádání banerů je dostupné v nastavení aplikace.</p><a href="?view=nastaveni&amp;device='+device+'">Uspořádání rozhraní</a></details>'}
                        prefix='<section class="rosap-overview" data-overview>'+render_order(layout,'rosap.overview.panels',items,device)+'</section>'
                    else:
                        prefix=mail_inventory.identity_panel(view)
                    content = content[:start] + prefix + content[start:]

                # Preserve existing routes; secondary functions remain opt-in in the UI.
                if token and view == "prehled":
                    if view == "aplikace":
                        links = [("nastaveni", "Nastavení aplikace"), ("repozitare", "Distribuční repozitáře"), ("vyvojove_prostredi", "Vývojové prostředí"), ("domeny_a_webove_adresy", "Domény a webové adresy"), ("diagnostika", "Diagnostika"), ("samostatna_aplikace", "Samostatný přístup"), ("zabezpeceni", "Zabezpečení"), ("zalohovani", "Nastavení záloh")]
                        if standalone is not None and getattr(standalone, 'active', False): links.append(("spravci", "Správci samostatného přístupu"))
                    elif view == "synchronizace": links = [("lokality_a_servery", "Servery a lokality")]
                    else: links = []
                    if links:
                        more = '<details class="rosap-local-banner"><summary>Další funkce</summary>' + ''.join('<p><a href="?view='+k+'&amp;device='+device+'">'+label+'</a></p>' for k,label in links)+'</details>'
                        content = content.replace('</main>',more+'</main>',1)
                    if view == "prehled":
                        content = content.replace('<main class="rosap-main">','<main class="rosap-main"><div class="rosap-settings-links"><span class="rosap-subtab active">Místní server</span><button type="button" disabled title="Vzdálené servery – budoucí API">+</button></div>',1)

                if view == 'synchronizace' and token and not self.is_standalone():
                    start = content.index('<main class="rosap-main">') + len('<main class="rosap-main">')
                    end = content.index('</main>',start)
                    content = content[:start] + project_workspace.distribution(device,registry,server_identity,layout) + content[end:]

                # One page title above all panels, including application subnavigation.
                if view:
                    import re
                    start = content.index('<main class="rosap-main">') + len('<main class="rosap-main">')
                    end = content.index('</main>', start)
                    body = content[start:end]
                    body = re.sub(r'<header class="rosap-view-header">.*?</header>', '', body, count=1, flags=re.S)
                    if view == 'lokality_a_servery':
                        body = re.sub(r'(<section class="rosap-view"[^>]*>)<h2>.*?</h2>', r'\1', body, count=1, flags=re.S)
                    if view == 'prehled' and token and not self.is_standalone():
                        body = body.replace('<p class="rosap-empty">Zobrazení zatím neobsahuje žádné karty.</p>', '')
                    title = escape({'nastaveni':'Nastavení ROSAP HA','synchronizace':'Distribuce','aplikace':'App / Projekty','diagnostika':'Diagnostika ROSAP HA'}.get(view,str(manager.read(view)['data']['title'])))
                    content = content[:start] + '<header class="rosap-page-heading"><h2>'+title+'</h2></header>' + body + content[end:]

                if token:

                    order_html = '\n<details class="rosap-order-panel">\n    <summary>\n        Uspořádání rozhraní\n        <span class="rosap-order-state">Uzamčeno</span>\n    </summary>\n    <div class="rosap-order-content">\n        <button type="button" data-order="unlock">\n            Odemknout uspořádání\n        </button>\n        <div data-order="controls" hidden>\n            <label>\n                Skupina prvků\n                <select data-order="group"></select>\n            </label>\n            <label>\n                Platnost uspořádání\n                <select data-order="device">\n                    <option value="common">Společné</option>\n                    <option value="desktop">Počítač</option>\n                    <option value="mobile">Mobil</option>\n                </select>\n            </label>\n            <div data-order="list"></div>\n            <div class="rosap-order-actions">\n                <button type="button" data-order="save">\n                    Uložit\n                </button>\n                <button type="button" data-order="cancel">\n                    Zrušit\n                </button>\n                <button type="button" data-order="reset">\n                    Obnovit zděděné pořadí\n                </button>\n            </div>\n        </div>\n        <p data-order="message" role="status"></p>\n    </div>\n</details>\n'
                    if view == 'nastaveni':
                        # Keep the existing protected layout editor; card controls its outer visibility.
                        inner = order_html[order_html.index('<div class="rosap-order-content">'):order_html.rindex('</details>')]
                        content = content.replace('rosap-order-placeholder', 'rosap-order-panel').replace('<!--ROSAP_LAYOUT_CONTROLS-->', '<span class="rosap-order-state">Uzamčeno</span>'+inner)
                    editor_html = editor.render(view)

                    content = content.replace(
                        "</main>",
                        editor_html + "</main>",
                        1,
                    )

                if view == 'samostatna_aplikace':
                    runtime_https = getattr(standalone, 'runtime', None)
                    status_html = runtime_https.render() if administrator and runtime_https else '<p>Diagnostika není dostupná.</p>'
                    content = content.replace('<!--ROSAP_STANDALONE_STATUS-->', status_html)
                if view == 'spravci':
                    admin_html = '<p>Vyžadováno oprávnění správce.</p>'
                    if administrator and standalone is not None:
                        active = bool(getattr(standalone, 'active', False))
                        admin_html = '<p>Samostatný HTTPS přístup: ' + ('aktivní' if active else 'vypnutý / nedostupný') + '</p><p>Účty jsou místní pro tuto instalaci. Nejsou to účty Home Assistantu.</p>'
                        admin_html += '<ul>' + ''.join('<li>'+escape(n)+' '+(' <button type="button" data-admin-delete="'+escape(n,quote=True)+'">Odebrat</button>' if not self.is_standalone() else '')+'</li>' for n in standalone.names())+'</ul>'
                        if not self.is_standalone():
                            admin_html += '<form method="post" data-rosap-admin><label>Jméno <input name="name" required maxlength="64" autocomplete="off"></label> <label>Nové heslo <input name="password" type="password" minlength="16" maxlength="256" required autocomplete="new-password"></label> <button>Vytvořit / změnit heslo</button><p role="status"></p></form>'
                        else: admin_html += '<p>Účty lze měnit pouze z HA Ingress.</p>'
                    content = content.replace('<!--ROSAP_ADMIN_ACCOUNTS-->',admin_html)
                content = content.replace('<!--ROSAP_LAYOUT_CONTROLS-->', '<p>Vyžadováno oprávnění správce.</p>')
                extra = ""

                if view in ("diagnostika", "nastaveni"):

                    identity_state = (
                        "OK" if identity_verified
                        else "Nepotvrzeno"
                    )

                    admin_state = (
                        "OK" if administrator
                        else "Nepotvrzeno"
                    )

                    extra += (
                        '<section class="rosap-auth-panel">'
                        '<h3>Diagnostika oprávnění</h3>'
                        '<p>Připojení přes Ingress: OK</p>'
                        f'<p>Identita uživatele: {identity_state}</p>'
                        f'<p>Oprávnění správce: {admin_state}</p>'
                        '<p>Zápis YAML: '
                        + (
                            'Povolen správci po odemknutí'
                            if token else 'Uzamčeno'
                        )
                        + '</p>'
                        '</section>'
                    )

                if view == "nastaveni":
                    content = content.replace("<!--ROSAP_REMOTE_API-->", ('<details class="rosap-local-banner" open><summary>Aktuální připojení</summary>'+remote_api.render(view)+'</details>' + file_transfer.render(view)) if token and not self.is_standalone() else "<p>Pouze správce HA Ingress.</p>", 1)
                    content = content.replace("<!--ROSAP_REMOTE_API-->", "")
                if view == "nastaveni":
                    for child in ("synchronizace", "diagnostika"):
                        marker = "<!--ROSAP_INLINE_EDITOR_" + child + "-->"
                        if marker in content:
                            child_html = ""
                            if token:
                                child_token = pages.create(child, identity.user_id)
                                child_html = editor.render(child).replace('data-view=', 'data-page-token="' + escape(child_token, quote=True) + '" data-view=', 1)
                            elif administrator:
                                child_html = editor.render_readonly(child)
                            content = content.replace(marker, child_html, 1)
                            content = content.replace(marker, "")
                    content = content.replace("<!--ROSAP_SETTINGS_DIAGNOSTICS-->", extra)
                    extra = ""

                if administrator and view is not None and not token:

                    extra += editor.render_readonly(view)

                if extra:

                    content = content.replace(
                        "</main>",
                        extra + "</main>",
                        1,
                    )

                content = content.replace(
                    '<div class="rosap-brand">ROSAP</div>',
                    '<a class="rosap-brand" '
                    f'href="?view=prehled&amp;device={device}" '
                    'aria-label="ROSAP - Prehled">'
                    '<img src="assets/logo.png?v=0.1.10.1" '
                    'alt="ROSAP" '
                    'style="width:100%;height:auto">'
                    '</a>',
                    1,
                )

                if token and not self.is_standalone():
                    # Above the main navigation on every admin Ingress view; snapshot only.
                    try: topology = project_workspace.diagram(server_identity, VERSION)
                    except Exception: topology = '<details class="rw-topology"><summary>Schéma propojení</summary><p>Stav spojení nedostupný.</p></details>'
                    content = content.replace('</header>', '</header>'+topology, 1)
                    content = content.replace('</header>' , '<a data-ra-summary href="?view=synchronizace&amp;device='+device+'" style="position:absolute;right:16px;top:50%;transform:translateY(-50%);color:#aaa;font-size:13px;text-decoration:none;background:#000;padding:4px 8px" aria-live="polite">API – načítání</a></header>', 1).replace('<header class="rosap-top-header">','<header class="rosap-top-header" style="position:relative">',1)

                page = (
                    '<!DOCTYPE html>' 
                    '<html lang="cs">'
                    '<head>'
                    '<meta charset="utf-8">'
                    '<meta name="viewport" '
                    'content="width=device-width,'
                    'initial-scale=1">'
                    '<meta name="rosap-page-token" '
                    f'content="{token}">'
                    '<title>ROSAP</title>'
                    + ('<link rel="manifest" href="manifest.json"><link rel="apple-touch-icon" href="assets/icon-192.png">' if self.is_standalone() else '') +
                    '<link rel="stylesheet" href="assets/layout.css?v=0.1.10.1">'
                    '<link rel="stylesheet" '
                    'href="assets/evidence.css?v=0.1.10.1">'
                    + (
                        '<link rel="stylesheet" '
                        'href="assets/editor.css?v=0.1.10.1">'""
                    )
                    + 
                    '<link rel="stylesheet" href="assets/styl.css?v=0.1.36">'
                    '</head>'
                    f'<body data-device="{device}">'
                    + content +
                    (
                        '<script src="assets/editor.js?v=0.1.28" '
                        'defer></script>'
                        if enable_editor else ""
                    )
                    + '<script src="assets/project_workspace.js?v=0.1.36" defer></script>'
                    + '<script src="assets/overview.js?v=0.1.36" defer></script>'
                    + '<script src="assets/startup_check.js?v=0.1.18" defer></script>'
                    + '<script src="assets/private_sources.js?v=0.1.36" defer></script>'
                    + '<script src="assets/mail_inventory.js?v=0.1.32b" defer></script>'
                    + '<script src="assets/peer_monitor.js?v=0.1.10.1" defer></script>'
                    + '<script src="assets/layout.js?v=0.1.10.1" defer></script>'
                    + '<script src="assets/navigace.js?v=0.1.18" '
                    'defer></script>'
                    + '<script src="assets/admins.js" defer></script>'
                    + ('<button type="button" data-rosap-logout>Odhlásit</button><script src="assets/pwa.js" defer></script>' if self.is_standalone() else '')
                    + '</body></html>'
                )

                self.send_data(page)

            except Exception:
                logging.exception("ROSAP: chyba vykreslovani")
                self.send_data(
                    '<h2>ROSAP – stránku nelze zobrazit</h2><p>Podrobnosti jsou v logu aplikace.</p><a href="?view=prehled">Přehled</a> | <a href="?view=nastaveni">Nastavení</a> | <a href="?view=lokality_a_servery">Servery</a>',
                    500,
                )

        def read_json(self):

            if self.headers.get("Transfer-Encoding"):
                raise ConfigError(
                    "Nepovoleny prenos."
                )

            if self.headers.get_content_type() != \
                    "application/json":
                raise ConfigError(
                    "Ocekavan JSON."
                )

            lengths = self.headers.get_all(
                "Content-Length", []
            )

            if len(lengths) != 1:
                raise ConfigError(
                    "Neplatna delka pozadavku."
                )

            if not re.fullmatch(r"[0-9]{1,6}", lengths[0]):
                raise ConfigError(
                    "Neplatna delka pozadavku."
                )

            size = int(lengths[0])

            if not 0 < size <= MAX_BODY:
                raise ConfigError(
                    "Nepovolena velikost pozadavku."
                )

            try:
                raw = self.rfile.read(size)

                if len(raw) != size:
                    raise ConfigError("Neuplny pozadavek.")

                data = json.loads(raw.decode("utf-8"))

            except (
                ValueError,
                UnicodeError,
                RecursionError,
            ) as exc:
                raise ConfigError(
                    "Neplatny JSON."
                ) from exc

            if not isinstance(data, dict):
                raise ConfigError(
                    "Neplatny pozadavek."
                )

            return data

        def do_POST(self):
            route = urlsplit(self.path).path
            if self.is_standalone() and route in ('/api/login','/api/logout'):
                if self.headers.get('Sec-Fetch-Site') in ('cross-site','same-site'):
                    self.send_json({'error':'Cizí web.'},403); return
                try:
                    data=self.read_json()
                    if route=='/api/login':
                        token=standalone.login(data.get('name'),data.get('password'))
                        if not token: self.send_json({'error':'Neplatné přihlášení nebo příliš mnoho pokusů.'},401); return
                        self.send_json({'ok':True},cookie='rosap_session='+token+'; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=28800'); return
                    standalone.logout(self.headers)
                    self.send_json({'ok':True},cookie='rosap_session=; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age=0'); return
                except (ConfigError,ValueError): self.send_json({'error':'Neplatný požadavek.'},400); return

            if not self.allowed() or not enable_editor:

                self.send_json(
                    {"error": "Pristup odmitnut."}, 403
                )
                return

            route = urlsplit(self.path).path

            if route not in ("/api/editor", "/api/layout", "/api/peers", "/api/admins", "/api/private-sources", "/api/startup-check", "/api/mail-inventory", "/api/overview", "/api/remote-api", "/api/project-workspace"):

                self.send_json(
                    {"error": "Nenalezeno."}, 404
                )
                return

            if self.headers.get(
                "Sec-Fetch-Site"
            ) == "cross-site":

                self.send_json(
                    {"error": "Cizi web."}, 403
                )
                return

            try:
                identity = self.require_admin()
            except AuthorizationError:
                self.send_json(
                    {"error": "Vyžadováno oprávnění správce."},
                    403,
                )
                return

            try:

                data = self.read_json()

                view = data.get("view")
                action = data.get("action")

                if not isinstance(view, str):
                    raise ConfigError(
                        "Neplatne zobrazeni."
                    )

                if view not in VIEWS:
                    raise ConfigError(
                        "Nezname zobrazeni."
                    )

                if self.is_standalone() and view == 'samostatna_aplikace':
                    self.send_json({'error':'Pouze správce HA Ingress.'},403); return
                page_headers = self.headers.get_all(
                    "X-ROSAP-Page", []
                )

                page = (
                    page_headers[0]
                    if len(page_headers) == 1 else ""
                )

                if not pages.valid(
                    page, view, identity.user_id
                ):

                    self.send_json(
                        {"error": "Neplatna relace stranky."},
                        403,
                    )
                    return

                if route == '/api/startup-check':
                    if self.is_standalone() or (view != 'prehled' and (view not in ('lokality_a_servery','aplikace','nastaveni') or action not in ('identity_status','validate','save'))):
                        self.send_json({'error':'Pouze správce HA Ingress.'},403); return
                    try: self.send_json(startup_check.execute(data))
                    except Exception: self.send_json({'error':'Kontrola nebo konfigurace selhala. Ověřte údaje a neměňte existující prefix.'},400)
                    return
                if route == '/api/remote-api':
                    if self.is_standalone() or (action != 'summary' and view not in ('nastaveni', 'synchronizace') and not (view=='aplikace' and action in ('files_status','files_list','files_download','files_local','files_local_read','files_install_plan','files_install_stage','files_install_update','files_upload','files_export'))):
                        self.send_json({'error':'Pouze místní správce HA Ingress.'},403); return
                    try:
                        if action == 'data_catalog':
                            self.send_json(data_catalog.remote(data.get('id')))
                        elif action == 'files_local_read':
                            self.send_data(file_transfer.local_read(data),mime='application/octet-stream')
                        else:
                            self.send_json(file_transfer.execute(action,data,server_identity) if isinstance(action,str) and action.startswith("files_") else remote_api.execute(action,data))
                    except ValueError as exc: self.send_json({'error':str(exc)},400)
                    except Exception: self.send_json({'error':'Operace API selhala.'},400)
                    return
                if route == '/api/project-workspace':
                    if self.is_standalone() or view != 'aplikace' or action != 'add':
                        self.send_json({'error':'Pouze místní správce HA Ingress.'},403); return
                    try:
                        item = project_workspace.register(registry,server_identity,data.get('project'),data.get('name'),data.get('kind'))
                        self.send_json({'project':item['technical_key'],'name':item['name']})
                    except ValueError as exc: self.send_json({'error':str(exc)},400)
                    except Exception: self.send_json({'error':'Uložení do evidence selhalo.'},400)
                    return
                if route == '/api/overview':
                    if self.is_standalone() or (view != 'prehled' and not (view=='aplikace' and action=='db_backup')):
                        self.send_json({'error':'Pouze místní správce HA Ingress.'},403); return
                    try:
                        if action == 'resources': result=overview.resources()
                        elif action == 'backups': result={'backups':overview.backups()}
                        elif action == 'db_backup': result={'filename':operational_db.STORE.backup()}
                        elif action == 'download': result={'ticket':backup_tickets.issue(identity.user_id,data.get('slug'))}
                        else: raise ValueError()
                        self.send_json(result)
                    except Exception: self.send_json({'error':'Údaje nebo záloha nejsou dostupné.'},400)
                    return
                if route == '/api/mail-inventory':
                    if view != 'aplikace' or self.is_standalone() or action not in ('read','preview_import','web_status','web_key','web_forget','web_list','web_download','web_upload','readiness','secure_export','secure_preview','secure_apply'):
                        self.send_json({'error':'Pouze místní správce HA Ingress.'},403); return
                    try:
                        self.send_json(mail_secure.execute(server_identity,action,data) if action.startswith('secure_') else mail_readiness.check(server_identity) if action == 'readiness' else mail_web.execute(server_identity,action,data) if action.startswith('web_') else mail_inventory.snapshot(server_identity) if action == 'read' else mail_inventory.preview_import(server_identity,data.get('inventory')))
                    except ValueError as exc: self.send_json({'error':str(exc)},400)
                    except Exception: self.send_json({'error':'Načtení evidence selhalo.'},400)
                    return
                if route == '/api/private-sources':
                    if view not in ('aplikace','synchronizace'):
                        self.send_json({'error':'Nepovoleno'},403); return
                    try:
                        if action in ('project_list','project_download','project_local_read'):
                            if self.is_standalone() or view!='aplikace':
                                self.send_json({'error':'Pouze místní správce HA Ingress.'},403); return
                            if action=='project_local_read': self.send_data(private_sources.direct_read(data),mime='application/octet-stream')
                            else: self.send_json(private_sources.execute(data))
                            return
                        if view=='synchronizace' and action not in ('list','parse','delete','validate','code','save','verify'):
                            self.send_json({'error':'Operace patří do podzáložky projektu.'},403); return
                        if isinstance(action,str) and action.startswith('pilot_'):
                            if self.is_standalone():
                                self.send_json({'error':'Instalace pouze přes HA Ingress.'},403); return
                            self.send_json(guest_install.execute(data))
                        else:
                            self.send_json(private_sources.execute(data))
                    except ValueError as exc:
                        self.send_json({'error':str(exc)},400)
                    except Exception:
                        self.send_json({'error':'Operace úložiště selhala.'},400)
                    return
                if route == '/api/admins':
                    if self.is_standalone() or view != 'spravci' or standalone is None:
                        self.send_json({'error':'Pouze správce HA Ingress.'},403); return
                    try: self.send_json(standalone.change(data))
                    except ValueError as exc: self.send_json({'error':str(exc)},400)
                    return
                if route == "/api/peers":
                    if view != "lokality_a_servery":
                        self.send_json({"error":"Nepovoleno"},403)
                        return
                    try:
                        self.send_json(peers.execute(data))
                    except Exception:
                        self.send_json({"error":"Neplatná konfigurace"},400)
                    return

                if route == "/api/layout":

                    if view != "nastaveni":
                        self.send_json({"error": "Uspořádání je dostupné pouze v nastavení ROSAP."}, 403)
                        return

                    if layout_api is None:
                        self.send_json(
                            {"error": "Uspořádání není dostupné."},
                            404,
                        )
                        return

                    try:

                        result = layout_api.execute(
                            data, view, page
                        )

                        self.send_json(result)

                    except LayoutError:

                        self.send_json(
                            {
                                "error":
                                "Požadavek odmítnut. "
                                "Zkontrolujte pořadí nebo "
                                "obnovte editační relaci."
                            },
                            400,
                        )

                    return

                token = data.get("token", "")

                if action == "unlock":

                    result = editor.unlock(
                        view, page
                    )

                elif action == "convert":
                    with editor.lock:
                        editor.get_session(token, view, page)
                        parsed = validate_view(view, data.get("text"))
                        target = data.get("format")
                        if target == "json":
                            converted = json.dumps(parsed, ensure_ascii=False, indent=2)
                        elif target == "yaml":
                            converted = yaml.safe_dump(parsed, allow_unicode=True, sort_keys=False)
                        else:
                            raise ConfigError("Neplatny format.")
                    result = {"text": converted}

                elif action == "validate":

                    result = editor.validate(
                        token,
                        view,
                        data.get("text"),
                        page,
                    )

                elif action == "save":

                    result = editor.save(
                        token,
                        view,
                        data.get("text"),
                        data.get("confirmation"),
                        page,
                    )

                    result = {
                        "saved": True,
                        "layer": result["layer"],
                        "revision": result["revision"],
                    }

                elif action == "cancel":

                    result = editor.cancel(
                        token,
                        view,
                        page,
                    )

                else:

                    raise ConfigError(
                        "Nepovolena operace."
                    )

                self.send_json(result)

            except ConfigError:

                self.send_json(
                    {
                        "error":
                        "Pozadavek odmitnut. "
                        "Zkontrolujte YAML nebo "
                        "obnovte editacni relaci."
                    },
                    400,
                )

            except (OSError, ValueError, TypeError):

                self.send_json(
                    {"error": "Operaci nelze dokoncit."},
                    500,
                )

    return Handler


def main():

    manager = YamlManager(
        defaults=ROOT / "rozhrani",
        storage="/data/rozhrani",
    )

    manager.prepare()
    try:
        operational_db.STORE.prepare()
    except (OSError, ValueError, __import__("sqlite3").Error):
        print("ROSAP HA: migrace SQLite selhala; původní data zachována. Provozní zápisy zastaveny.", flush=True)
        raise SystemExit(1) from None

    try:
        standalone = Standalone()
    except (OSError, ValueError, RuntimeError, __import__("sqlite3").Error):
        standalone = None
        print("ROSAP: standalone accounts unavailable; Ingress remains active", flush=True)
    handler = make_handler(
            manager,
            enable_editor=True,
            registry=UnifiedRegistry("/data/evidence"),
            layout=LayoutManager("/data/usporadani"),
            standalone=standalone,
        )
    server = ThreadingHTTPServer(("0.0.0.0",8099),handler)
    if standalone is not None:
        standalone.runtime = StandaloneRuntime(manager, standalone, handler)
        Thread(target=standalone.runtime.run, daemon=True).start()

    print(
        "ROSAP " + VERSION + " - Ingress 8099",
        flush=True,
    )

    remote_api.start_monitor()
    server.serve_forever()


if __name__ == "__main__":
    main()
