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

ROOT = Path(__file__).resolve().parent.parent

from yaml_manager import YamlManager, ConfigError, VIEWS
from ui_renderer import UIRenderer
from yaml_editor import YamlEditor
from mistni_server import LocalServer
from evidence import UnifiedRegistry
from evidence_ui import EvidenceUI
from usporadani import (
    LayoutManager, LayoutCatalog,
    LayoutAPI, LayoutError,
)
from autorizace import Authorization, AuthorizationError

VERSION = "0.1.7"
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

    local_server = LocalServer()
    local_server.start()

    editor = YamlEditor(manager)
    pages = PageSessions()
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

        def allowed(self):

            return (
                self.client_address[0] == allowed_ip
            )

        def send_data(
            self,
            body,
            status=200,
            mime="text/html; charset=utf-8",
            cache="no-store",
        ):

            if isinstance(body, str):
                body = body.encode("utf-8")

            self.send_response(status)

            self.send_header("Content-Type", mime)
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
                "connect-src 'self'; "
                "base-uri 'none'; "
                "form-action 'none'; "
                "object-src 'none'"
            )

            self.end_headers()
            self.wfile.write(body)

        def send_json(self, data, status=200):

            self.send_data(
                json.dumps(
                    data, ensure_ascii=False
                ),
                status,
                "application/json; charset=utf-8",
            )

        def do_GET(self):

            if not self.allowed():
                self.send_json(
                    {"error": "Pristup odmitnut."}, 403
                )
                return

            route = urlsplit(self.path)

            if route.path == "/api/auth/status":

                result = {
                    "trusted_ingress": True,
                    "identity_verified": False,
                    "administrator": False,
                    "write_enabled": False,
                }

                try:

                    identity = authorization.identify(
                        self.client_address[0],
                        self.headers,
                    )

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

            assets = {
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
                    identity = authorization.identify(
                        self.client_address[0],
                        self.headers,
                    )
                    identity_verified = True
                    administrator = identity.is_admin
                except AuthorizationError:
                    pass

                if enable_editor and administrator and view is not None:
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

                if view == "lokality_a_servery" and administrator:
                    content = content.replace(
                        '<p class="rosap-empty">Zobrazení zatím neobsahuje žádné karty.</p>',
                        "",
                        1,
                    )

                    content = content.replace(
                        "</main>",
                        local_server.render() + "</main>",
                        1,
                    )

                if token:

                    editor_html = '\n<details class="rosap-order-panel">\n    <summary>\n        Uspořádání rozhraní\n        <span class="rosap-order-state">Uzamčeno</span>\n    </summary>\n    <div class="rosap-order-content">\n        <button type="button" data-order="unlock">\n            Odemknout uspořádání\n        </button>\n        <div data-order="controls" hidden>\n            <label>\n                Skupina prvků\n                <select data-order="group"></select>\n            </label>\n            <label>\n                Platnost uspořádání\n                <select data-order="device">\n                    <option value="common">Společné</option>\n                    <option value="desktop">Počítač</option>\n                    <option value="mobile">Mobil</option>\n                </select>\n            </label>\n            <div data-order="list"></div>\n            <div class="rosap-order-actions">\n                <button type="button" data-order="save">\n                    Uložit\n                </button>\n                <button type="button" data-order="cancel">\n                    Zrušit\n                </button>\n                <button type="button" data-order="reset">\n                    Obnovit zděděné pořadí\n                </button>\n            </div>\n        </div>\n        <p data-order="message" role="status"></p>\n    </div>\n</details>\n' + editor.render(view)

                    content = content.replace(
                        "</main>",
                        editor_html + "</main>",
                        1,
                    )

                extra = ""

                if view == "diagnostika":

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
                    '<img src="assets/logo.png?v=0.1.7" '
                    'alt="ROSAP" '
                    'style="width:100%;height:auto">'
                    '</a>',
                    1,
                )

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
                    '<link rel="stylesheet" href="assets/layout.css?v=0.1.7">'
                    '<link rel="stylesheet" '
                    'href="assets/styl.css?v=0.1.7">'
                    '<link rel="stylesheet" '
                    'href="assets/evidence.css?v=0.1.7">'
                    + (
                        '<link rel="stylesheet" '
                        'href="assets/editor.css?v=0.1.7">'""
                    )
                    + 
                    '</head>'
                    f'<body data-device="{device}">'
                    + content +
                    (
                        '<script src="assets/editor.js?v=0.1.7" '
                        'defer></script>'
                        if enable_editor else ""
                    )
                    + '<script src="assets/layout.js?v=0.1.7" defer></script>'
                    + '<script src="assets/navigace.js?v=0.1.7" '
                    'defer></script>'
                    + '</body></html>'
                )

                self.send_data(page)

            except (ConfigError, OSError, ValueError):

                self.send_data(
                    "Konfiguraci nelze nacist.",
                    500,
                    "text/plain; charset=utf-8",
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

            if not self.allowed() or not enable_editor:

                self.send_json(
                    {"error": "Pristup odmitnut."}, 403
                )
                return

            route = urlsplit(self.path).path

            if route not in ("/api/editor", "/api/layout"):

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
                identity = authorization.require_admin(
                    self.client_address[0],
                    self.headers,
                )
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

                if route == "/api/layout":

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

    server = ThreadingHTTPServer(
        ("0.0.0.0", 8099),
        make_handler(
            manager,
            enable_editor=True,
            registry=UnifiedRegistry("/data/evidence"),
            layout=LayoutManager("/data/usporadani"),
        ),
    )

    print(
        "ROSAP " + VERSION + " - Ingress 8099",
        flush=True,
    )

    server.serve_forever()


if __name__ == "__main__":
    main()
