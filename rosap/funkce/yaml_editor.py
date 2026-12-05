"""ROSAP - spolecny editor konfigurace zobrazeni."""

from html import escape
from threading import RLock
import secrets
import time
import hashlib
import hmac

from yaml_manager import (
    VIEWS,
    ConfigError,
    validate_view,
)

EDIT_TIMEOUT = 600
MAX_SESSIONS = 128


def html(value):
    return escape(str(value), quote=True)


class YamlEditor:

    def __init__(self, manager):
        self.manager = manager
        self.sessions = {}
        self.lock = RLock()

    def cleanup(self):
        now = time.monotonic()

        for token in list(self.sessions):
            if self.sessions[token]["expires"] <= now:
                self.sessions.pop(token, None)

    def render(self, view):

        if view not in VIEWS:
            raise ConfigError("Nezname zobrazeni.")

        config = self.manager.read(view)

        return (
            '<details class="rosap-yaml-editor" '
            f'data-view="{html(view)}">'

            '<summary>'
            f'<span>{"Konfigurace YAML / JSON" if view == "nastaveni" else "Pokročilá konfigurace rozložení záložky (YAML / JSON)"}</span>'
            '<span class="rosap-editor-state">'
            'Uzamčeno'
            '</span>'
            '</summary>'

            '<div class="rosap-editor-content">'

            f'<h3>{html(view)}.yaml</h3>'

            '<p>Aktivní vrstva: '
            f'{html(config["layer"])}</p>'

            + ('<p role="alert">Neplatná konfigurace ve vrstvě: ' + html(", ".join(config["warnings"])) + '. Použita platná náhradní vrstva.</p>' if config.get("warnings") else '') +
            '<p>Vlastní změny se ukládají '
            'pouze do místní konfigurace.</p>'

            '<textarea class="rosap-yaml-text" '
            'readonly spellcheck="false" '
            'aria-label="Konfigurace YAML / JSON">'
            f'{html(config["text"])}'
            '</textarea>'

            '<label class="rosap-editor-unlock">'
            '<input type="checkbox" '
            'class="rosap-unlock-checkbox">'
            ' Odemknout editor'
            '</label>'

            '<div class="rosap-editor-actions">'
            '<button type="button" data-action="to-json" disabled>Do JSON</button>'
            '<button type="button" data-action="to-yaml" disabled>Do YAML</button>'

            '<button type="button" '
            'data-action="copy">'
            'Kopírovat kód'
            '</button>'

            '<button type="button" '
            'data-action="validate" disabled>'
            'Zkontrolovat kód'
            '</button>'

            '<button type="button" '
            'data-action="save" disabled>'
            'Uložit změny'
            '</button>'

            '<button type="button" '
            'data-action="cancel" disabled>'
            'Zrušit změny'
            '</button>'

            '</div>'

            '<div class="rosap-editor-message" '
            'role="status" aria-live="polite"></div>'

            '</div>'
            '</details>'
        )


    def render_readonly(self, view):

        config = self.manager.read(view)

        layers = {
            "mistni": "Místní",
            "sdilene": "Sdílená",
            "vychozi": "Výchozí",
        }

        layer = layers.get(
            config["layer"],
            config["layer"],
        )

        return (
            '<details class="rosap-yaml-editor">'
            '<summary>'
            f'<span>{"Konfigurace YAML / JSON" if view == "nastaveni" else "Pokročilá konfigurace rozložení záložky (YAML / JSON)"}</span>'
            '<span class="rosap-editor-state">'
            'Uzamčeno'
            '</span>'
            '</summary>'

            '<div class="rosap-editor-content">'

            f'<h3>{html(view)}.yaml</h3>'
            f'<p>Aktivní vrstva: {html(layer)}</p>'

            '<div class="rosap-editor-actions">'
            '<button type="button" data-rosap-copy-yaml>'
            'Kopírovat kód</button>'
            '<button type="button" disabled>'
            'Odemknout</button>'
            '</div>'

            '<textarea class="rosap-yaml-text" '
            'readonly spellcheck="false" '
            'aria-label="Konfigurace YAML / JSON">'
            f'{html(config["text"])}'
            '</textarea>'

            '<p class="rosap-editor-note">'
            'Pouze pro čtení. '
            'Ukládání zatím není aktivní.'
            '</p>'

            '<div class="rosap-editor-message" '
            'role="status" aria-live="polite"></div>'

            '</div>'
            '</details>'
        )

    def unlock(self, view, admin_session):

        if view not in VIEWS:
            raise ConfigError("Nezname zobrazeni.")

        if not isinstance(admin_session, str):
            raise ConfigError("Neplatna relace.")

        if not admin_session:
            raise ConfigError("Chybi relace.")

        with self.lock:
            self.cleanup()

            if len(self.sessions) >= MAX_SESSIONS:
                raise ConfigError(
                    "Prilis mnoho aktivnich editoru."
                )

            config = self.manager.read(view)

            token = secrets.token_urlsafe(32)

            self.sessions[token] = {
                "view": view,
                "owner": admin_session,
                "revision": config["revision"],
                "expires": (
                    time.monotonic() + EDIT_TIMEOUT
                ),
                "validated": None,
                "confirmation": None,
            }

            return {
                "token": token,
                "revision": config["revision"],
                "text": config["text"],
                "expires_in": EDIT_TIMEOUT,
            }

    def get_session(self, token, view, admin_session):

        self.cleanup()

        if not isinstance(token, str):
            raise ConfigError("Neplatny token.")

        if not isinstance(admin_session, str):
            raise ConfigError("Neplatna relace.")

        session = self.sessions.get(token)

        if session is None:
            raise ConfigError(
                "Editor je uzamcen nebo vyprsel."
            )

        if session["view"] != view:
            raise ConfigError("Jine zobrazeni.")

        if not hmac.compare_digest(
            session["owner"].encode("utf-8"),
            admin_session.encode("utf-8"),
        ):
            raise ConfigError("Cizi relace.")

        return session

    def validate(
        self, token, view, text, admin_session
    ):

        with self.lock:

            session = self.get_session(
                token, view, admin_session
            )

            session["validated"] = None
            session["confirmation"] = None

            validate_view(view, text)

            current = self.manager.read(view)

            if current["revision"] != session["revision"]:
                raise ConfigError(
                    "Konfigurace byla mezitim zmenena."
                )

            digest = hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest()

            confirmation = secrets.token_urlsafe(32)

            session["validated"] = digest
            session["confirmation"] = confirmation

            return {
                "valid": True,
                "confirmation": confirmation,
            }

    def save(
        self,
        token,
        view,
        text,
        confirmation,
        admin_session,
    ):

        with self.lock:

            session = self.get_session(
                token, view, admin_session
            )

            expected = session["confirmation"]

            if not isinstance(confirmation, str):
                raise ConfigError(
                    "Chybi potvrzeni ulozeni."
                )

            if not expected or not hmac.compare_digest(
                expected.encode("utf-8"),
                confirmation.encode("utf-8"),
            ):
                raise ConfigError(
                    "Neplatne potvrzeni ulozeni."
                )

            validate_view(view, text)

            digest = hashlib.sha256(
                text.encode("utf-8")
            ).hexdigest()

            if session["validated"] != digest:
                raise ConfigError(
                    "YAML se po kontrole zmenil."
                )

            session["confirmation"] = None
            session["validated"] = None

            result = self.manager.save_local(
                view,
                text,
                session["revision"],
            )

            self.sessions.pop(token, None)

            return result

    def cancel(self, token, view, admin_session):

        with self.lock:

            self.get_session(
                token, view, admin_session
            )

            self.sessions.pop(token, None)

            return {"locked": True}
