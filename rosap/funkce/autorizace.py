"""ROSAP - autorizace uzivatelu Home Assistant."""

from dataclasses import dataclass
import re


INGRESS_IP = "172.30.32.2"

ADMIN_GROUP = "system-admin"

USER_HEADER = "X-Remote-User-Id"

GROUP_HEADER = "X-Remote-User-Groups"


class AuthorizationError(PermissionError):
    pass


@dataclass(frozen=True)
class Identity:

    user_id: str
    groups: tuple

    @property
    def is_admin(self):

        return ADMIN_GROUP in self.groups


class Authorization:

    def __init__(
        self,
        trusted_ip=INGRESS_IP,
    ):

        self.trusted_ip = trusted_ip

    def trusted_proxy(self, address):

        return address == self.trusted_ip

    def header(self, headers, name):

        values = headers.get_all(
            name, []
        )

        if len(values) != 1:

            raise AuthorizationError(
                "Chybejici nebo duplicitni hlavicka."
            )

        value = values[0].strip()

        if not value or len(value) > 1024:

            raise AuthorizationError(
                "Neplatna hlavicka."
            )

        if any(ord(c) < 32 for c in value):

            raise AuthorizationError(
                "Nepovolene znaky."
            )

        return value

    def identify(self, address, headers):

        if not self.trusted_proxy(address):

            raise AuthorizationError(
                "Pozadavek mimo duveryhodny Ingress."
            )

        user_id = self.header(
            headers,
            USER_HEADER,
        )

        if not re.fullmatch(
            r"[a-f0-9]{32}",
            user_id,
        ):

            raise AuthorizationError(
                "Neplatna identita uzivatele."
            )

        raw_groups = self.header(
            headers,
            GROUP_HEADER,
        )

        groups = tuple(
            value.strip()
            for value in raw_groups.split(",")
            if value.strip()
        )

        if not groups or len(groups) > 32:

            raise AuthorizationError(
                "Neplatne skupiny uzivatele."
            )

        for group in groups:

            if not re.fullmatch(
                r"[a-zA-Z0-9_-]{1,128}",
                group,
            ):

                raise AuthorizationError(
                    "Neplatna skupina."
                )

        return Identity(
            user_id=user_id,
            groups=groups,
        )

    def require_admin(
        self,
        address,
        headers,
    ):

        identity = self.identify(
            address,
            headers,
        )

        if not identity.is_admin:

            raise AuthorizationError(
                "Vyzadovano opravneni spravce."
            )

        return identity

    def require_same_user(
        self,
        address,
        headers,
        expected_user,
    ):

        identity = self.require_admin(
            address,
            headers,
        )

        if identity.user_id != expected_user:

            raise AuthorizationError(
                "Relace patri jinemu uzivateli."
            )

        return identity
