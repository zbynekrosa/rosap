"""ROSAP - vykreslovani rozhrani podle YAML."""

from html import escape
from pathlib import Path

from yaml_manager import (
    VIEWS, validate_view,
    StrictLoader, ConfigError
)
import yaml



def text(value):
    return escape(str(value), quote=True)


class UIRenderer:

    def __init__(
        self, manager, layout=None, evidence_ui=None
    ):
        self.manager = manager
        self.layout = layout
        self.evidence_ui = evidence_ui

    def ordered(self, group, records, device):

        if self.layout is None:
            return records

        indexed = {
            item["id"]: item for item in records
        }

        order = self.layout.resolve(
            group, list(indexed), device
        )

        return [indexed[ident] for ident in order]

    def render_card(self, card, runtime=None):

        if not card.get("visible", True):
            return ""

        runtime = runtime or {}

        ident = card["id"]
        title = text(card["title"])
        color = text(card.get("color", "#315a60"))
        icon = text(card.get("icon", ""))

        state = runtime.get(
            ident, "Zatím nenakonfigurováno"
        )

        state = text(state)

        return (
            f'<article class="rosap-card" '
            f'data-card="{text(ident)}" '
            f'data-layout-item="{text(ident)}" '
            f'style="--card-color:{color}">'
            f'<span class="rosap-icon" '
            f'data-icon="{icon}"></span>'
            f'<h3>{title}</h3>'
            f'<p>{state}</p>'
            f'</article>'
        )

    def render_view(
        self, view, runtime=None,
        device="desktop", perspective=None
    ):

        if view not in VIEWS:
            raise ValueError("Nezname zobrazeni.")

        config = self.manager.read(view)

        data = config["data"]

        title = text(data["title"])
        columns = data["layout"]["columns"]
        spacing = data["layout"]["spacing"]

        if (
            view in ("aplikace", "projekty")
            and self.evidence_ui is not None
        ):
            content = self.evidence_ui.render(
                perspective, device
            )

            return (
                f'<section class="rosap-view" '
                f'data-view="{text(view)}">'
                '<header class="rosap-view-header">'
                '<h2>Aplikace a projekty</h2>'
                '</header>'
                f'{content}'
                '</section>'
            )

        ordered_cards = self.ordered(
            "rosap.view." + view + ".cards",
            data["cards"],
            device,
        )

        cards = "".join(
            self.render_card(card, runtime)
            for card in ordered_cards
        )

        if not cards:
            cards = (
                '<p class="rosap-empty">'
                'Zobrazení zatím neobsahuje žádné karty.'
                '</p>'
            )

        return (
            f'<section class="rosap-view" '
            f'data-view="{text(view)}">'
            f'<header class="rosap-view-header">'
            f'<h2>{title}</h2>'
            f'</header>'
            f'<div class="rosap-grid" '
            f'data-layout-group="rosap.view.{text(view)}.cards" '
            f'style="--columns:{columns};'
            f'--spacing:{spacing}px">'
            f'{cards}'
            f'</div>'
            f'</section>'
        )

    def menu_config(self):

        path = self.manager.defaults / "menu.yaml"

        if path.is_symlink() or not path.is_file():
            raise ConfigError("Neplatny soubor menu.")

        if path.stat().st_size > 65536:
            raise ConfigError("Menu je prilis velke.")

        try:
            menu = yaml.load(
                path.read_text(encoding="utf-8"),
                Loader=StrictLoader,
            )
        except (yaml.YAMLError, RecursionError) as exc:
            raise ConfigError("Neplatny YAML menu.") from exc

        if not isinstance(menu, dict):
            raise ConfigError("Neplatne menu.")

        if set(menu) != {
            "schema_version", "layout", "items"
        }:
            raise ConfigError("Neplatne parametry menu.")

        if type(menu["schema_version"]) is not int:
            raise ConfigError("Neplatne schema menu.")

        if menu["schema_version"] != 3:
            raise ConfigError("Nepodporovane schema menu.")

        layout = menu["layout"]

        if not isinstance(layout, dict):
            raise ConfigError("Neplatne rozlozeni.")

        if set(layout) != {
            "desktop", "mobile", "breakpoint",
            "gap", "border"
        }:
            raise ConfigError("Neplatne rozlozeni.")

        for device in ("desktop", "mobile"):

            data = layout[device]

            if not isinstance(data, dict):
                raise ConfigError("Neplatne rozlozeni.")

            if set(data) != {
                "columns", "shape", "default_view"
            }:
                raise ConfigError("Neplatne parametry.")

            if type(data["columns"]) is not int:
                raise ConfigError("Neplatny pocet sloupcu.")

            if not 1 <= data["columns"] <= 4:
                raise ConfigError("Neplatny pocet sloupcu.")

            if data["shape"] not in ("tabs", "square"):
                raise ConfigError("Neplatny tvar.")

            default = data["default_view"]

            if default is not None:

                if not isinstance(default, str):
                    raise ConfigError("Neplatne zobrazeni.")

                if default not in VIEWS:
                    raise ConfigError("Neplatne zobrazeni.")

        if type(layout["breakpoint"]) is not int:
            raise ConfigError("Neplatny breakpoint.")

        if not 480 <= layout["breakpoint"] <= 1000:
            raise ConfigError("Neplatny breakpoint.")

        if type(layout["gap"]) is not int:
            raise ConfigError("Neplatna mezera.")

        if not 0 <= layout["gap"] <= 24:
            raise ConfigError("Neplatna mezera.")

        if type(layout["border"]) is not bool:
            raise ConfigError("Neplatne oramovani.")

        entries = menu["items"]

        if not isinstance(entries, list):
            raise ConfigError("Neplatne polozky menu.")

        if len(entries) != 4:
            raise ConfigError("Ocekavany ctyri zalozky.")

        seen = set()

        for entry in entries:

            if not isinstance(entry, dict):
                raise ConfigError("Neplatna polozka.")

            if set(entry) != {
                "id", "title", "icon", "children"
            }:
                raise ConfigError("Neplatne parametry.")

            ident = entry["id"]

            if not isinstance(ident, str):
                raise ConfigError("Neplatne ID.")

            if ident not in VIEWS or ident in seen:
                raise ConfigError("Neplatne ID.")

            seen.add(ident)

            if not isinstance(entry["title"], str):
                raise ConfigError("Neplatny nazev.")

            if not 1 <= len(entry["title"]) <= 120:
                raise ConfigError("Neplatny nazev.")

            if entry["icon"] not in (
                "dashboard", "server", "layers", "settings"
            ):
                raise ConfigError("Neplatna ikona.")

            children = entry["children"]

            if not isinstance(children, list):
                raise ConfigError("Neplatne podrizene sekce.")

            for child in children:

                if not isinstance(child, str):
                    raise ConfigError("Neplatne ID.")

                if child not in VIEWS or child in seen:
                    raise ConfigError("Duplicitni ID.")

                seen.add(child)

        if seen != VIEWS:
            raise ConfigError("Chybejici zobrazeni.")

        return menu

    def navigation_icon(self, name):

        icons = {
            "dashboard": (
                '<rect x="3" y="3" width="7" height="7" rx="1"/>'
                '<rect x="14" y="3" width="7" height="7" rx="1"/>'
                '<rect x="3" y="14" width="7" height="7" rx="1"/>'
                '<rect x="14" y="14" width="7" height="7" rx="1"/>'
            ),
            "server": (
                '<rect x="3" y="3" width="18" height="7" rx="2"/>'
                '<rect x="3" y="14" width="18" height="7" rx="2"/>'
                '<path d="M7 6.5h.01M7 17.5h.01"/>'
            ),
            "layers": (
                '<path d="M12 3 2 9l10 6 10-6-10-6Z"/>'
                '<path d="m2 13 10 6 10-6"/>'
                '<path d="m2 17 10 6 10-6"/>'
            ),
            "settings": (
                '<circle cx="12" cy="12" r="3"/>'
                '<path d="M12 2v3M12 19v3'
                'M2 12h3M19 12h3'
                'M5 5l2 2M17 17l2 2'
                'M5 19l2-2M17 7l2-2"/>'
                '<circle cx="12" cy="12" r="7"/>'
            ),
        }

        return (
            '<svg viewBox="0 0 24 24" '
            'fill="none" stroke="currentColor" '
            'stroke-width="1.7" '
            'stroke-linecap="round" '
            'stroke-linejoin="round" '
            'aria-hidden="true">'
            + icons[name]
            + '</svg>'
        )

    def render_navigation(
        self, active, device="desktop"
    ):

        menu = self.menu_config()

        entries = self.ordered(
            "rosap.main_navigation",
            menu["items"],
            device,
        )
        layout = menu["layout"]

        items = []
        subnav = []
        subnav_group = ''

        for entry in entries:

            ident = entry["id"]
            children = entry["children"]

            selected = (
                ident == active or active in children
            )

            css = (
                "rosap-tab active"
                if selected
                else "rosap-tab"
            )

            current = (
                ' aria-current="page"'
                if selected else ""
            )

            icon = self.navigation_icon(
                entry["icon"]
            )

            items.append(
                f'<a class="{css}" '
                f'data-layout-item="{ident}" '
                f'href="?view={ident}&amp;device={device}"'
                f'{current}>'
                f'{icon}'
                f'<span>{text(entry["title"])}</span>'
                '</a>'
            )

            if (
                selected
                and children
                and ident != "aplikace"
            ):

                subnav_group = 'rosap.navigation.' + ident
                ordered_children = [ident] + children

                if self.layout is not None:
                    ordered_children = self.layout.resolve(
                        "rosap.navigation." + ident,
                        ordered_children,
                        device,
                    )

                for child in ordered_children:

                    config = self.manager.read(child)

                    title = text(config["data"]["title"])

                    cls = (
                        "rosap-subtab active"
                        if child == active
                        else "rosap-subtab"
                    )

                    subnav.append(
                        f'<a class="{cls}" '
                        f'data-layout-item="{child}" '
                        f'href="?view={child}&amp;device={device}">'
                        f'{title}</a>'
                    )

        border = (
            "1px" if layout["border"] else "0"
        )

        desktop = layout["desktop"]["columns"]
        mobile = layout["mobile"]["columns"]
        gap = layout["gap"]

        return (
            '<nav class="rosap-navigation" '
            'data-layout-group="rosap.main_navigation" '
            f'style="--desktop-columns:{desktop};'
            f'--mobile-columns:{mobile};'
            f'--tab-gap:{gap}px;'
            f'--tab-border:{border}">'
            + "".join(items)
            + '</nav>'
            + (
                '<nav class="rosap-subnavigation" '
                f'data-layout-group="{text(subnav_group)}">'
                + "".join(subnav)
                + '</nav>'
                if subnav else ""
            )
        )


    def render_page(
        self, view, runtime=None,
        device="desktop", perspective=None
    ):

        if device not in ("desktop", "mobile"):
            raise ValueError("Neplatne zarizeni.")

        navigation = self.render_navigation(
            view, device
        )

        content = ""
        main_tag = '<main class="rosap-main" hidden>'

        if view is not None:

            main_tag = '<main class="rosap-main">'

            content = self.render_view(
                view, runtime, device, perspective
            )

        return (
            '<div class="rosap-shell rosap-top-layout">'
            '<header class="rosap-top-header">'
            '<div class="rosap-brand">ROSAP</div>'
            '</header>'
            + navigation
            + main_tag
            + content
            + '</main></div>'
        )
