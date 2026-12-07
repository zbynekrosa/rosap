"""ROSAP - spolecny spravce poradi rozhrani."""

from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
import hashlib
import tempfile
import uuid
import re
import os
import yaml

from yaml_manager import StrictLoader, VIEWS


DEVICES = ("common", "desktop", "mobile")

LAYERS = ("shared", "local")

MAX_SIZE = 65536
MAX_ITEMS = 1000
MAX_GROUPS = 500


class LayoutError(ValueError):
    pass


def valid_key(value):

    if not isinstance(value, str):
        raise LayoutError("Neplatny identifikator.")

    if not re.fullmatch(
        r"[a-zA-Z0-9][a-zA-Z0-9_.-]{0,119}",
        value,
    ):
        raise LayoutError("Neplatny identifikator.")

    return value


def valid_order(value):

    if not isinstance(value, list):
        raise LayoutError("Poradi musi byt seznam.")

    if len(value) > MAX_ITEMS:
        raise LayoutError("Prilis mnoho polozek.")

    result = [valid_key(item) for item in value]

    if len(set(result)) != len(result):
        raise LayoutError("Duplicitni polozka.")

    return result


def empty_config():

    return {
        "schema_version": 1,
        "groups": {},
    }


def validate_config(data):

    if not isinstance(data, dict):
        raise LayoutError("Neplatna konfigurace.")

    if set(data) != {"schema_version", "groups"}:
        raise LayoutError("Neplatne parametry.")

    if (
        type(data["schema_version"]) is not int
        or data["schema_version"] != 1
    ):
        raise LayoutError("Neplatna verze schematu.")

    groups = data["groups"]

    if not isinstance(groups, dict):
        raise LayoutError("Neplatne skupiny.")

    if len(groups) > MAX_GROUPS:
        raise LayoutError("Prilis mnoho skupin.")

    for group, devices in groups.items():

        valid_key(group)

        if not isinstance(devices, dict):
            raise LayoutError("Neplatna skupina.")

        for device, order in devices.items():

            if device not in DEVICES:
                raise LayoutError("Neplatne zarizeni.")

            valid_order(order)

    return data


def revision(raw):

    return hashlib.sha256(raw).hexdigest()


class LayoutManager:

    def __init__(
        self,
        storage="/data/usporadani",
    ):

        self.storage = Path(storage)

        self.backups = self.storage / "zalohy"

        self.lock = RLock()

    def prepare(self):

        if not self.storage.is_absolute():
            raise LayoutError(
                "Ocekavana absolutni cesta."
            )

        if self.storage.is_symlink():
            raise LayoutError(
                "Symbolicky odkaz uloziste."
            )

        anchor = self.storage

        while not anchor.exists():

            if anchor.is_symlink():
                raise LayoutError(
                    "Symbolicky odkaz."
                )

            anchor = anchor.parent

        if not anchor.is_dir():
            raise LayoutError(
                "Neplatny nadrazeny adresar."
            )

        real_anchor = anchor.resolve(strict=True)

        relative = self.storage.relative_to(
            anchor
        )

        target = real_anchor

        for part in relative.parts:

            target = target / part

            if target.is_symlink():
                raise LayoutError(
                    "Symbolicky odkaz."
                )

            target.mkdir(
                exist_ok=True,
                mode=0o700,
            )

        self.storage = target

        self.backups = self.storage / "zalohy"

        if self.backups.is_symlink():
            raise LayoutError(
                "Symbolicky odkaz zaloh."
            )

        self.backups.mkdir(
            exist_ok=True,
            mode=0o700,
        )

        if not self.backups.is_dir():
            raise LayoutError(
                "Neplatny adresar zaloh."
            )

    def path(self, layer):

        if layer not in LAYERS:
            raise LayoutError("Neplatna vrstva.")

        return self.storage / f"{layer}.yaml"

    def read(self, layer="local"):

        with self.lock:

            self.prepare()

            path = self.path(layer)

            if path.is_symlink():
                raise LayoutError(
                    "Symbolicky odkaz."
                )

            if not path.exists():

                return {
                    "data": empty_config(),
                    "revision": revision(b""),
                    "raw": b"",
                }

            if not path.is_file():
                raise LayoutError(
                    "Neplatny konfiguracni soubor."
                )

            if path.stat().st_size > MAX_SIZE:
                raise LayoutError(
                    "Konfigurace je prilis velka."
                )

            with path.open("rb") as stream:
                raw = stream.read(MAX_SIZE + 1)

            if len(raw) > MAX_SIZE:
                raise LayoutError(
                    "Konfigurace je prilis velka."
                )

            try:

                data = yaml.load(
                    raw.decode("utf-8"),
                    Loader=StrictLoader,
                )

            except (
                yaml.YAMLError,
                UnicodeError,
                RecursionError,
            ) as exc:

                raise LayoutError(
                    "Neplatny YAML."
                ) from exc

            validate_config(data)

            return {
                "data": data,
                "revision": revision(raw),
                "raw": raw,
            }

    def atomic_write(self, target, raw):

        if target.is_symlink():
            raise LayoutError(
                "Symbolicky odkaz."
            )

        fd, tmp = tempfile.mkstemp(
            prefix=".rosap_",
            dir=target.parent,
        )

        try:

            with os.fdopen(fd, "wb") as stream:

                stream.write(raw)
                stream.flush()
                os.fsync(stream.fileno())

            os.replace(tmp, target)

            directory_fd = os.open(
                target.parent,
                os.O_RDONLY | os.O_DIRECTORY,
            )

            try:
                os.fsync(directory_fd)
            finally:
                os.close(directory_fd)

        finally:

            if os.path.exists(tmp):
                os.unlink(tmp)

    def commit(
        self,
        layer,
        data,
        previous,
    ):

        validate_config(data)

        raw = yaml.safe_dump(
            data,
            allow_unicode=True,
            sort_keys=False,
        ).encode("utf-8")

        if len(raw) > MAX_SIZE:
            raise LayoutError(
                "Konfigurace je prilis velka."
            )

        path = self.path(layer)

        if previous["raw"]:

            stamp = datetime.now(
                timezone.utc
            ).strftime("%Y%m%d_%H%M%S_%f")

            suffix = uuid.uuid4().hex[:8]

            backup = (
                self.backups
                / f"{layer}_{stamp}_{suffix}.yaml"
            )

            self.atomic_write(
                backup,
                previous["raw"],
            )

        self.atomic_write(path, raw)

        return self.read(layer)

    def resolve(
        self,
        group,
        available,
        device="desktop",
    ):

        valid_key(group)

        available = valid_order(available)

        if device not in DEVICES:
            raise LayoutError("Neplatne zarizeni.")

        with self.lock:

            local = self.read("local")["data"]

            shared = self.read("shared")["data"]

            selected = None

            for config in (local, shared):

                values = config["groups"].get(
                    group, {}
                )

                if device in values:

                    selected = values[device]
                    break

                if "common" in values:

                    selected = values["common"]
                    break

            if selected is None:

                return available.copy()

            result = [
                item for item in selected
                if item in available
            ]

            result.extend(
                item for item in available
                if item not in result
            )

            return result

    def save_order(
        self,
        group,
        order,
        available,
        expected_revision,
        device="common",
        layer="local",
    ):

        valid_key(group)

        order = valid_order(order)

        available = valid_order(available)

        if device not in DEVICES:
            raise LayoutError("Neplatne zarizeni.")

        if set(order) != set(available):
            raise LayoutError(
                "Poradi musi obsahovat vsechny "
                "povolene polozky."
            )

        with self.lock:

            previous = self.read(layer)

            if (
                previous["revision"]
                != expected_revision
            ):
                raise LayoutError(
                    "Nastaveni se mezitim zmenilo."
                )

            data = previous["data"]

            group_data = data["groups"].setdefault(
                group, {}
            )

            group_data[device] = order

            return self.commit(
                layer,
                data,
                previous,
            )

    def reset_order(
        self,
        group,
        expected_revision,
        device="common",
        layer="local",
    ):

        valid_key(group)

        if device not in DEVICES:
            raise LayoutError("Neplatne zarizeni.")

        with self.lock:

            previous = self.read(layer)

            if (
                previous["revision"]
                != expected_revision
            ):
                raise LayoutError(
                    "Nastaveni se mezitim zmenilo."
                )

            data = previous["data"]

            group_data = data["groups"].get(group)

            if group_data is None:
                return previous

            group_data.pop(device, None)

            if not group_data:
                data["groups"].pop(group)

            return self.commit(
                layer,
                data,
                previous,
            )

    def move(self, order, item, direction):

        order = valid_order(order)

        valid_key(item)

        if item not in order:
            raise LayoutError(
                "Polozka neexistuje."
            )

        if direction not in ("up", "down"):
            raise LayoutError(
                "Neplatny smer presunu."
            )

        position = order.index(item)

        target = position + (
            -1 if direction == "up" else 1
        )

        if 0 <= target < len(order):

            order[position], order[target] = (
                order[target],
                order[position],
            )

        return order


class LayoutCatalog:

    def __init__(
        self, manager, renderer, registry=None
    ):

        self.manager = manager
        self.renderer = renderer
        self.registry = registry

    def groups(self, view):
        if view == "nastaveni":
            groups = {}
            for source in ["nastaveni"] + sorted(VIEWS - {"nastaveni", "samostatna_aplikace", "vyvojove_prostredi", "zabezpeceni", "zalohovani"}):
                groups.update(self._groups_for_view(source))
            return groups
        return self._groups_for_view(view)

    def _groups_for_view(self, view):

        groups = {}

        def add(group, title, records):

            valid_key(group)

            items = [
                {
                    "id": valid_key(ident),
                    "label": str(label),
                }
                for ident, label in records
            ]

            valid_order([
                item["id"] for item in items
            ])

            if items:

                groups[group] = {
                    "id": group,
                    "title": title,
                    "items": items,
                }

        menu = self.renderer.menu_config()

        add(
            "rosap.main_navigation",
            "Hlavní navigace",
            [
                (entry["id"], entry["title"])
                for entry in self.renderer.main_navigation_items()
            ],
        )

        for entry in []:

            ident = entry["id"]
            children = entry["children"]

            if not children or ident == "aplikace":
                continue

            if view not in [ident] + children:
                continue

            add(
                "rosap.navigation." + ident,
                "Podnabídka – " + entry["title"],
                [
                    (
                        child,
                        {"synchronizace":"Synchronizace", "diagnostika":"Diagnostika ROSAP HA"}.get(child, self.manager.read(child)["data"]["title"]),
                    )
                    for child in [ident] + children
                ],
            )

        from panel_order import OVERVIEW, WORKSPACE_PANELS, DISTRIBUTION_LEFT, DISTRIBUTION_RIGHT
        cfg = self.manager.read(view)["data"]
        if view not in ("aplikace","synchronizace"):
            add("rosap.view."+view+".cards", "Bannery – "+("Nastavení ROSAP HA" if view=="nastaveni" else cfg["title"]), [(c["id"],c["title"]) for c in cfg["cards"] if c.get("visible",True) and c["type"]!="local_details" and not (view=="nastaveni" and c["type"]=="settings_sync")])
        if view == "prehled":
            add("rosap.overview.panels", "Přehled – rolovátka", OVERVIEW)
        if view == "aplikace":
            projects={"rosap_ha":"ROSAP HA"}
            if self.registry is not None:
                for item in self.registry.by_items():
                    if item['state']!='archived' and any(x['authorization']=='local' for x in item['servers']): projects[item['technical_key']]=item['name']
            add('rosap.workspace.tabs','Podzáložky místních App / Projektů',list(projects.items()))
            for key,name in projects.items(): add('rosap.workspace.panels.'+key,name+' – banery',WORKSPACE_PANELS)
        if view == 'synchronizace':
            add('rosap.distribution.connections','Distribuce – připojení',DISTRIBUTION_LEFT)
            add('rosap.distribution.transfers','Distribuce – přenosy',DISTRIBUTION_RIGHT)


        if view == "projekty":

            add(
                "rosap.evidence.perspectives",
                "Pohledy evidence",
                [
                    ("items", "Podle aplikací a projektů"),
                    ("servers", "Podle serverů"),
                ],
            )

            add(
                "rosap.evidence.columns",
                "Sloupce evidence",
                [
                    ("name", "Název"),
                    ("type", "Typ"),
                    ("mode", "Režim"),
                    ("state", "Stav"),
                ],
            )

            if self.registry is not None:

                servers = self.registry.by_servers()
                items = self.registry.by_items()

                add(
                    "rosap.evidence.servers",
                    "Seznam serverů",
                    [
                        (row["id"], row["name"])
                        for row in servers
                    ],
                )

                add(
                    "rosap.evidence.items",
                    "Seznam aplikací a projektů",
                    [
                        (row["id"], row["name"])
                        for row in items
                    ],
                )

                for server in servers:

                    add(
                        "rosap.evidence.server." + server["id"],
                        "Aplikace na serveru – " + server["name"],
                        [
                            (row["id"], row["name"])
                            for row in server["items"]
                        ],
                    )

                for item in items:

                    add(
                        "rosap.evidence.item."
                        + item["id"] + ".servers",
                        "Servery aplikace – " + item["name"],
                        [
                            (row["id"], row["name"])
                            for row in item["servers"]
                        ],
                    )

                add(
                    "rosap.evidence.unassigned",
                    "Položky bez přiřazení",
                    [
                        (row["id"], row["name"])
                        for row in items
                        if not row["servers"]
                    ],
                )

        return groups


class LayoutAPI:

    def __init__(self, layout, catalog):

        self.layout = layout
        self.catalog = catalog
        self.lock = RLock()
        self.sessions = {}

    def execute(self, data, view, page):

        import secrets
        import time

        action = data.get("action")

        with self.lock:

            now = time.monotonic()

            for key in list(self.sessions):

                if self.sessions[key]["expires"] <= now:
                    self.sessions.pop(key, None)

            if action == "unlock":

                if len(self.sessions) >= 128:
                    raise LayoutError(
                        "Prilis mnoho aktivnich relaci."
                    )

                token = secrets.token_urlsafe(32)

                self.sessions[token] = {
                    "page": page,
                    "view": view,
                    "expires": now + 600,
                }

                return {
                    "token": token,
                    "expires_in": 600,
                }

            token = data.get("token", "")

            if not isinstance(token, str):
                raise LayoutError("Neplatny token.")

            session = self.sessions.get(token)

            if (
                session is None
                or session["page"] != page
                or session["view"] != view
            ):
                raise LayoutError(
                    "Neplatna nebo ukoncena relace."
                )

            if action == "cancel":

                self.sessions.pop(token, None)

                return {"locked": True}

            with self.layout.lock:

                groups = self.catalog.groups(view)

                if action == "groups":

                    return {
                        "groups": list(groups.values()),
                    }

                group = valid_key(data.get("group"))

                if group not in groups:
                    raise LayoutError(
                        "Nepovolena skupina."
                    )

                device = data.get("device")

                if device not in DEVICES:
                    raise LayoutError(
                        "Neplatne zarizeni."
                    )

                available = [
                    item["id"]
                    for item in groups[group]["items"]
                ]

                current = self.layout.read("local")

                if action == "load":

                    return {
                        "group": groups[group],
                        "order": self.layout.resolve(
                            group, available, device
                        ),
                        "revision": current["revision"],
                        "local_override": (
                            device in current["data"]["groups"]
                            .get(group, {})
                        ),
                    }

                if action not in ("save", "reset"):
                    raise LayoutError(
                        "Nepovolena operace."
                    )

                expected = data.get("revision")

                if not isinstance(expected, str):
                    raise LayoutError(
                        "Neplatna revize."
                    )

                if data.get("confirmed") is not True:
                    raise LayoutError(
                        "Chybi potvrzeni."
                    )

                if action == "save":

                    result = self.layout.save_order(
                        group,
                        data.get("order"),
                        available,
                        expected,
                        device=device,
                        layer="local",
                    )

                else:

                    result = self.layout.reset_order(
                        group,
                        expected,
                        device=device,
                        layer="local",
                    )

                self.sessions.pop(token, None)

                return {
                    "saved": True,
                    "locked": True,
                    "revision": result["revision"],
                }
