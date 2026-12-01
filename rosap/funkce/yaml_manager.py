"""ROSAP - bezpecna sprava konfigurace zobrazeni."""

from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
import hashlib
import tempfile
import os
import re
import yaml

MAX_SIZE = 65536
LOCK = RLock()

VIEWS = frozenset({
    "prehled",
    "projekty",
    "aplikace",
    "lokality_a_servery",
    "domeny_a_webove_adresy",
    "repozitare",
    "vyvojove_prostredi",
    "synchronizace",
    "zabezpeceni",
    "zalohovani",
    "diagnostika",
    "nastaveni",
})

LAYERS = ("mistni", "sdilene", "vychozi")


class ConfigError(ValueError):
    pass


class StrictLoader(yaml.SafeLoader):
    def compose_node(self, parent, index):
        event = self.peek_event()

        if isinstance(event, yaml.AliasEvent):
            raise ConfigError("YAML aliasy nejsou povoleny.")

        if getattr(event, "anchor", None):
            raise ConfigError("YAML kotvy nejsou povoleny.")

        return super().compose_node(parent, index)

    def construct_mapping(self, node, deep=False):
        result = {}

        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)

            if not isinstance(key, str):
                raise ConfigError("Klic musi byt text.")

            if key in result:
                raise ConfigError("Duplicitni klic: " + key)

            result[key] = self.construct_object(
                value_node, deep=deep
            )

        return result


def digest(text):
    return hashlib.sha256(
        text.encode("utf-8")
    ).hexdigest()


def validate_view(view, text):
    if view not in VIEWS:
        raise ConfigError("Nezname zobrazeni.")

    if not isinstance(text, str):
        raise ConfigError("Konfigurace musi byt text.")

    if len(text.encode("utf-8")) > MAX_SIZE:
        raise ConfigError("YAML je prilis velky.")

    try:
        data = yaml.load(text, Loader=StrictLoader)
    except (yaml.YAMLError, RecursionError) as exc:
        raise ConfigError("Neplatny YAML.") from exc

    if not isinstance(data, dict):
        raise ConfigError("Ocekavana mapa YAML.")

    allowed = {
        "schema_version", "id", "title",
        "icon", "layout", "cards"
    }

    if set(data) != allowed:
        raise ConfigError(
            "Chybejici nebo nepovolene parametry."
        )

    if type(data["schema_version"]) is not int:
        raise ConfigError("Neplatna verze schematu.")

    if data["schema_version"] != 1:
        raise ConfigError("Nepodporovana verze schematu.")

    if data["id"] != view:
        raise ConfigError("ID zobrazeni nelze menit.")

    if not isinstance(data["title"], str):
        raise ConfigError("Neplatny nadpis.")

    if not 1 <= len(data["title"]) <= 120:
        raise ConfigError("Neplatna delka nadpisu.")

    if not isinstance(data["icon"], str):
        raise ConfigError("Neplatna ikona.")

    if not re.fullmatch(
        r"mdi:[a-z0-9-]{1,80}", data["icon"]
    ):
        raise ConfigError("Nepovoleny format ikony.")

    layout = data["layout"]

    if not isinstance(layout, dict):
        raise ConfigError("Neplatne rozlozeni.")

    if set(layout) != {"columns", "spacing"}:
        raise ConfigError("Nepovolene rozlozeni.")

    for key, minimum, maximum in (
        ("columns", 1, 4),
        ("spacing", 0, 40),
    ):
        value = layout[key]

        if type(value) is not int:
            raise ConfigError("Hodnota musi byt cislo.")

        if not minimum <= value <= maximum:
            raise ConfigError("Hodnota mimo rozsah.")

    cards = data["cards"]

    if not isinstance(cards, list) or len(cards) > 50:
        raise ConfigError("Neplatny seznam karet.")

    ids = set()

    for card in cards:
        if not isinstance(card, dict):
            raise ConfigError("Neplatna karta.")

        allowed_card = {
            "id", "type", "title", "icon",
            "visible", "color"
        }

        if set(card) - allowed_card:
            raise ConfigError("Nepovoleny parametr karty.")

        if not {"id", "type", "title"} <= set(card):
            raise ConfigError("Neuplna karta.")

        ident = card["id"]

        if not isinstance(ident, str):
            raise ConfigError("Neplatne ID karty.")

        if not re.fullmatch(r"[a-z0-9_]{1,64}", ident):
            raise ConfigError("Neplatne ID karty.")

        if ident in ids:
            raise ConfigError("Duplicitni ID karty.")

        ids.add(ident)

        if card["type"] not in ("status", "info"):
            raise ConfigError("Nepovoleny typ karty.")

        if not isinstance(card["title"], str):
            raise ConfigError("Neplatny nadpis karty.")

        if not 1 <= len(card["title"]) <= 120:
            raise ConfigError("Neplatna delka nadpisu.")

        if "visible" in card:
            if type(card["visible"]) is not bool:
                raise ConfigError("Neplatna viditelnost.")

        if "icon" in card:
            icon = card["icon"]

            if not isinstance(icon, str):
                raise ConfigError("Neplatna ikona.")

            if not re.fullmatch(
                r"mdi:[a-z0-9-]{1,80}", icon
            ):
                raise ConfigError("Nepovolena ikona.")

        if "color" in card:
            color = card["color"]

            if not isinstance(color, str):
                raise ConfigError("Neplatna barva.")

            if not re.fullmatch(
                r"#[0-9a-fA-F]{6}", color
            ):
                raise ConfigError("Pouzijte HEX barvu.")

    return data


class YamlManager:

    def __init__(
        self,
        defaults="/app/rozhrani",
        storage="/data/rozhrani"
    ):
        self.defaults = Path(defaults)
        self.storage = Path(storage)

    def prepare(self):
        for name in ("mistni", "sdilene", "zalohy"):
            path = self.storage / name

            if path.is_symlink():
                raise ConfigError("Symbolicky odkaz.")

            path.mkdir(
                parents=True,
                exist_ok=True,
                mode=0o700
            )

    def path(self, view, layer):
        if view not in VIEWS or layer not in LAYERS:
            raise ConfigError("Nepovolena cesta.")

        if layer == "vychozi":
            base = self.defaults
        else:
            base = self.storage / layer

        path = base / (view + ".yaml")

        if base.is_symlink() or path.is_symlink():
            raise ConfigError("Symbolicky odkaz.")

        return path

    def read(self, view):
        with LOCK:
            for layer in LAYERS:
                path = self.path(view, layer)

                if not path.exists():
                    continue

                if not path.is_file():
                    raise ConfigError("Neplatny soubor.")

                if path.stat().st_size > MAX_SIZE:
                    raise ConfigError("Soubor je prilis velky.")

                text = path.read_text(encoding="utf-8")

                return {
                    "view": view,
                    "layer": layer,
                    "text": text,
                    "revision": digest(text),
                    "data": validate_view(view, text),
                }

        raise ConfigError("Konfigurace nebyla nalezena.")

    def atomic_write(self, target, text):
        fd, tmp = tempfile.mkstemp(
            prefix=".rosap-",
            dir=target.parent
        )

        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                f.write(text)
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmp, target)

            dirfd = os.open(target.parent, os.O_RDONLY)

            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)

        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def save_local(self, view, text, revision):
        validate_view(view, text)

        with LOCK:
            self.prepare()
            current = self.read(view)

            if current["revision"] != revision:
                raise ConfigError(
                    "Konfigurace byla mezitim zmenena."
                )

            if current["text"] == text:
                return current

            stamp = datetime.now(timezone.utc).strftime(
                "%Y%m%dT%H%M%S_%fZ"
            )

            backup = (
                self.storage / "zalohy" /
                f"{view}_{current['layer']}_{stamp}.yaml"
            )

            with backup.open("x", encoding="utf-8") as f:
                f.write(current["text"])
                f.flush()
                os.fsync(f.fileno())

            os.chmod(backup, 0o600)

            target = self.path(view, "mistni")
            self.atomic_write(target, text)

            return self.read(view)
