"""Local installation identity and registry integration; no peer authorization."""
import json
import sqlite3
from pathlib import Path
from html import escape
from lokality import InstallationIdentity, IdentityError
from evidence import EvidenceError

class ServerIdentity:
    def __init__(self, registry, storage='/data/lokalita', options='/data/options.json'):
        self.registry = registry
        self.identity = InstallationIdentity(storage)
        self.options = Path(options)
        self.data = None
        self.error = False

    def prepare(self):
        try:
            data = self.identity.read()
            self.data = data
            opts = json.loads(self.options.read_text(encoding='utf-8')) if self.options.exists() else {}
            name, prefix = opts.get('location_name', ''), opts.get('location_prefix', '')
            if (name or prefix) and not data['configured']:
                data = self.identity.configure(name, prefix)
                self.data = data
            if data['configured']:
                self.registry.ensure_local_server(data['installation_id'], data['location_name'], data['prefix'])
        except (OSError, ValueError, TypeError, AttributeError, RuntimeError, sqlite3.Error):
            self.error = True
            print('ROSAP: local identity setup failed; pairing disabled.', flush=True)

    def render(self):
        d = self.data or {}
        h = lambda value: escape(str(value), quote=True)
        status = ('Chyba identity nebo evidence – párování zakázáno' if self.error else
                  'Místní server evidován' if d.get('configured') else
                  'Nastavte název a prefix lokality v konfiguraci aplikace')
        return ('<details class="rosap-local-banner"><summary>Identita instalace</summary>'
                f'<p>Lokalita: {h(d.get("location_name") or "Nenastavena")}</p>'
                f'<p>Prefix: {h(d.get("prefix") or "Nenastaven")}</p>'
                f'<p>Stav: {h(status)}</p>'
                f'<p>UUID: {h(d.get("installation_id") or "Nedostupné")}</p>'
                '<p>Párování a vzdálená oprávnění: vypnuto.</p></details>')
