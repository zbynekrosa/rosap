"""ROSAP - jednotna graficka evidence."""

from html import escape

from usporadani import LayoutManager


TYPE_LABELS = {
    "project": "Projekt",
    "ha_app": "App",
    "system": "Systém",
    "integration": "Integrace",
    "automation": "Automatizace",
    "other": "Ostatní",
}

STATE_LABELS = {
    "idea": "Nápad",
    "planned": "Plánováno",
    "development": "Vývoj",
    "testing": "Testování",
    "production": "V provozu",
    "paused": "Pozastaveno",
    "archived": "Archivováno",
}

MODE_LABELS = {
    "local": "Místní",
    "shared_selected": "Sdílený – vybrané",
    "shared_all": "Sdílený – všechny",
}

PERSPECTIVES = {
    "items": "Podle aplikací a projektů",
    "servers": "Podle serverů",
}

COLUMN_LABELS = {
    "name": "Název",
    "type": "Typ",
    "mode": "Režim",
    "state": "Stav",
}


def h(value):

    return escape(str(value), quote=True)


class EvidenceUI:

    def __init__(
        self,
        registry,
        layout=None,
    ):

        self.registry = registry

        self.layout = (
            layout
            if layout is not None
            else LayoutManager()
        )

    def ordered(
        self,
        group,
        records,
        device,
    ):

        indexed = {
            row["id"]: row
            for row in records
        }

        order = self.layout.resolve(
            group,
            list(indexed),
            device,
        )

        return [
            indexed[ident]
            for ident in order
        ]

    def columns(self, device):

        return self.layout.resolve(
            "rosap.evidence.columns",
            list(COLUMN_LABELS),
            device,
        )

    def item_row(self, item, device):

        values = {
            "name": item["name"],
            "type": TYPE_LABELS.get(
                item["item_type"],
                "Ostatní",
            ),
            "mode": MODE_LABELS.get(
                item["mode"],
                "Neznámý",
            ),
            "state": STATE_LABELS.get(
                item["state"],
                "Neznámý",
            ),
        }

        cells = []

        for column in self.columns(device):

            label = COLUMN_LABELS[column]

            cells.append(
                f'<span class="rosap-cell '
                f'rosap-cell-{column}" '
                f'data-label="{h(label)}">'
                f'{h(values[column])}'
                '</span>'
            )

        return (
            '<div class="rosap-evidence-row" '
            f'data-layout-item="{h(item["id"])}">'
            + "".join(cells)
            + '</div>'
        )

    def render_by_servers(self, device):

        servers = self.ordered(
            "rosap.evidence.servers",
            self.registry.by_servers(),
            device,
        )

        items = self.registry.by_items()

        output = []

        for server in servers:

            group = (
                "rosap.evidence.server."
                + server["id"]
            )

            assigned = self.ordered(
                group,
                server["items"],
                device,
            )

            rows = "".join(
                self.item_row(item, device)
                for item in assigned
            )

            if not rows:

                rows = (
                    '<p class="rosap-evidence-empty">'
                    'Žádné přiřazené položky.'
                    '</p>'
                )

            output.append(
                '<details class="rosap-evidence-group" '
                f'data-layout-item="{h(server["id"])}">'
                '<summary>'
                f'<strong>{h(server["name"])}</strong>'
                '<span class="rosap-count">'
                f'{len(assigned)}'
                '</span>'
                '</summary>'
                '<div class="rosap-evidence-content" '
                f'data-layout-group="{h(group)}">'
                f'{rows}'
                '</div>'
                '</details>'
            )

        unassigned = self.ordered(
            "rosap.evidence.unassigned",
            [
                item for item in items
                if not item["servers"]
            ],
            device,
        )

        if unassigned:

            rows = "".join(
                self.item_row(item, device)
                for item in unassigned
            )

            output.append(
                '<details class="rosap-evidence-group">'
                '<summary>'
                '<strong>Bez přiřazeného serveru</strong>'
                '<span class="rosap-count">'
                f'{len(unassigned)}'
                '</span>'
                '</summary>'
                '<div class="rosap-evidence-content" '
                'data-layout-group="rosap.evidence.unassigned">'
                f'{rows}'
                '</div>'
                '</details>'
            )

        if not output:

            output.append(
                '<p class="rosap-evidence-empty">'
                'Zatím nejsou evidovány žádné položky.'
                '</p>'
            )

        return (
            '<div data-layout-group="rosap.evidence.servers">'
            + "".join(output)
            + '</div>'
        )

    def render_by_items(self, device):

        items = self.ordered(
            "rosap.evidence.items",
            self.registry.by_items(),
            device,
        )

        output = []

        for item in items:

            group = (
                "rosap.evidence.item."
                + item["id"]
                + ".servers"
            )

            servers = self.ordered(
                group,
                item["servers"],
                device,
            )

            kind = TYPE_LABELS.get(
                item["item_type"],
                "Ostatní",
            )

            mode = MODE_LABELS.get(
                item["mode"],
                "Neznámý",
            )

            state = STATE_LABELS.get(
                item["state"],
                "Neznámý",
            )

            server_rows = "".join(
                '<div class="rosap-assigned-server" '
                f'data-layout-item="{h(server["id"])}">'
                f'{h(server["name"])}'
                '</div>'
                for server in servers
            )

            if not server_rows:
                server_rows = "Bez přiřazení"

            output.append(
                '<details class="rosap-evidence-group" '
                f'data-layout-item="{h(item["id"])}">'
                '<summary>'
                '<strong class="rosap-item-name">'
                f'{h(item["name"])}</strong>'
                '<span class="rosap-item-type">'
                f'{h(kind)}</span>'
                '<span class="rosap-count">'
                f'{len(servers)}'
                '</span>'
                '</summary>'
                '<div class="rosap-evidence-content">'
                '<div class="rosap-evidence-detail">'
                f'<span>Typ</span><strong>{h(kind)}</strong>'
                f'<span>Stav</span><strong>{h(state)}</strong>'
                f'<span>Režim</span><strong>{h(mode)}</strong>'
                '<span>Servery</span>'
                f'<div data-layout-group="{h(group)}">'
                f'{server_rows}'
                '</div>'
                '</div>'
                '</div>'
                '</details>'
            )

        if not output:

            output.append(
                '<p class="rosap-evidence-empty">'
                'Zatím nejsou evidovány žádné položky.'
                '</p>'
            )

        return (
            '<div data-layout-group="rosap.evidence.items">'
            + "".join(output)
            + '</div>'
        )

    def render(
        self,
        perspective=None,
        device="desktop",
    ):

        if device not in ("desktop", "mobile"):

            raise ValueError(
                "Neplatne zarizeni."
            )

        order = self.layout.resolve(
            "rosap.evidence.perspectives",
            list(PERSPECTIVES),
            device,
        )

        if perspective is None:

            perspective = order[0]

        if perspective not in PERSPECTIVES:

            raise ValueError(
                "Neplatny pohled."
            )

        tabs = []

        for ident in order:

            cls = (
                "active"
                if ident == perspective
                else ""
            )

            current = (
                ' aria-current="page"'
                if ident == perspective
                else ""
            )

            tabs.append(
                f'<a class="{cls}" '
                f'data-layout-item="{ident}" '
                f'href="?view=aplikace&amp;perspective={ident}"'
                f'{current}>'
                f'{h(PERSPECTIVES[ident])}'
                '</a>'
            )

        content = (
            self.render_by_items(device)
            if perspective == "items"
            else self.render_by_servers(device)
        )

        return (
            '<section class="rosap-evidence">'
            '<nav class="rosap-evidence-switch" '
            'data-layout-group="rosap.evidence.perspectives">'
            + "".join(tabs)
            + '</nav>'
            + content
            + '<p class="rosap-evidence-note">'
            'Přiřazení je evidenční. '
            'Neznamená potvrzenou instalaci, '
            'dostupnost ani synchronizaci.'
            '</p>'
            '</section>'
        )
