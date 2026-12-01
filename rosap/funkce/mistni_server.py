
"""ROSAP - automaticke nacteni mistniho serveru."""

import os
import json
import time
from urllib.request import Request, build_opener
from urllib.request import HTTPRedirectHandler
from threading import RLock


class NoRedirect(HTTPRedirectHandler):

    def redirect_request(self, *args, **kwargs):
        return None


class LocalServer:

    ENDPOINTS = {
        "system": (
            "/info",
            ("homeassistant", "supervisor",
             "hassos", "hostname", "machine",
             "arch", "operating_system"),
        ),
        "core": (
            "/core/info",
            ("version", "version_latest",
             "machine", "arch"),
        ),
        "host": (
            "/host/info",
            ("hostname", "operating_system",
             "kernel", "arch", "disk_total",
             "disk_used", "disk_free"),
        ),
        "supervisor": (
            "/supervisor/info",
            ("version", "version_latest",
             "healthy", "supported", "arch"),
        ),
        "os": (
            "/os/info",
            ("version", "version_latest", "board"),
        ),
        "app": (
            "/addons/self/info",
            ("name", "slug", "version", "state"),
        ),
    }

    def __init__(self):
        self.lock = RLock()
        self.cached = None
        self.updated = 0

    def request(self, path, fields):

        token = os.environ.get(
            "SUPERVISOR_TOKEN", ""
        )

        if not token:
            return None

        request = Request(
            "http://supervisor" + path,
            headers={
                "Authorization": "Bearer " + token,
                "Accept": "application/json",
            },
            method="GET",
        )

        try:
            opener = build_opener(NoRedirect())

            with opener.open(
                request, timeout=2
            ) as response:
                raw = response.read(1048577)

            if len(raw) > 1048576:
                return None

            result = json.loads(raw)

            if result.get("result") != "ok":
                return None

            data = result.get("data")

            if not isinstance(data, dict):
                return None

            return {
                field: data[field]
                for field in fields
                if field in data
                and type(data[field]) in (
                    str, int, float, bool
                )
            }

        except Exception:
            return None

    def snapshot(self):

        with self.lock:

            now = time.monotonic()

            if (
                self.cached is not None
                and now - self.updated < 60
            ):
                return self.cached

            result = {}

            for name, spec in self.ENDPOINTS.items():

                data = self.request(*spec)

                result[name] = {
                    "available": data is not None,
                    "data": data or {},
                }

            self.cached = result
            self.updated = time.monotonic()

            return result


    def start(self):

        from threading import Thread

        def worker():

            while True:

                try:
                    self.snapshot()
                except Exception:
                    pass

                time.sleep(60)

        Thread(
            target=worker,
            daemon=True,
            name="rosap-local-server",
        ).start()

    def render(self):

        from html import escape

        snapshot = self.cached

        if snapshot is None:

            return (
                '<section class="rosap-local-server">'
                '<h3>Aktuální server</h3>'
                '<p>Načítání systémových údajů. '
                'Obnovte stránku.</p>'
                '</section>'
            )

        def h(value):
            return escape(str(value), quote=True)

        def data(name):
            return snapshot.get(name, {}).get("data", {})

        system = data("system")
        core = data("core")
        host = data("host")
        supervisor = data("supervisor")
        os_info = data("os")
        app = data("app")

        rows = [
            ("Název hostitele",
             host.get("hostname") or system.get("hostname")),

            ("Platforma",
             host.get("operating_system") or
             system.get("operating_system")),

            ("Hardware",
             core.get("machine") or system.get("machine")),

            ("Architektura",
             core.get("arch") or system.get("arch")),

            ("Home Assistant Core",
             core.get("version") or system.get("homeassistant")),

            ("Home Assistant OS",
             os_info.get("version") or system.get("hassos")),

            ("Supervisor",
             supervisor.get("version") or system.get("supervisor")),

            ("ROSAP",
             app.get("version")),

            ("Stav aplikace",
             app.get("state")),
        ]

        available = any(
            section.get("available")
            for section in snapshot.values()
        )

        status = (
            "Systémové údaje načteny"
            if available
            else "Systémové údaje nedostupné"
        )

        fields = "".join(
            '<div class="rosap-local-row">'
            f'<span>{h(label)}</span>'
            f'<strong>{h(value if value is not None else "Nedostupné")}</strong>'
            '</div>'
            for label, value in rows
        )

        diagnostics = "".join(
            f'<p>{h(name)}: '
            + (
                "OK" if section.get("available")
                else "Nedostupné"
            )
            + '</p>'
            for name, section in snapshot.items()
        )

        return (
            '<section class="rosap-local-server">'
            '<h3>Aktuální server</h3>'
            f'<p>{status}</p>'
            '<details open>'
            '<summary>Systémové informace</summary>'
            f'{fields}'
            '</details>'
            '<details>'
            '<summary>Instalované aplikace</summary>'
            '<p>Úplný seznam zatím není připojen.</p>'
            '</details>'
            '<details>'
            '<summary>Integrace</summary>'
            '<p>Načítání integrací zatím není připojeno.</p>'
            '</details>'
            '<details>'
            '<summary>Diagnostika načítání</summary>'
            f'{diagnostics}'
            '</details>'
            '</section>'
        )
