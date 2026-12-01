"""ROSAP - mistni identita instalace."""

from pathlib import Path
from datetime import datetime, timezone
from threading import RLock
import uuid
import json
import re
import os
import tempfile

LOCK = RLock()


class IdentityError(ValueError):
    pass


def validate_location(name, prefix):

    if not isinstance(name, str):
        raise IdentityError("Neplatny nazev lokality.")

    name = name.strip()

    if not 1 <= len(name) <= 100:
        raise IdentityError("Neplatna delka nazvu.")

    if any(ord(c) < 32 for c in name):
        raise IdentityError("Nepovolene znaky.")

    if not isinstance(prefix, str):
        raise IdentityError("Neplatny prefix.")

    if not re.fullmatch(
        r"[a-z][a-z0-9_]{0,39}", prefix
    ):
        raise IdentityError(
            "Prefix musi obsahovat mala pismena, "
            "cislice nebo podtrzitko."
        )

    return name, prefix


class InstallationIdentity:

    def __init__(self, storage="/data/lokalita"):

        self.storage = Path(storage)
        self.file = self.storage / "identita.json"

    def prepare(self):

        if self.storage.is_symlink():
            raise IdentityError("Symbolicky odkaz.")

        self.storage.mkdir(
            parents=True,
            exist_ok=True,
            mode=0o700,
        )

        if self.file.is_symlink():
            raise IdentityError("Symbolicky odkaz.")

    def validate(self, data):

        if not isinstance(data, dict):
            raise IdentityError("Neplatna identita.")

        required = {
            "schema_version",
            "installation_id",
            "created_at",
            "location_name",
            "prefix",
            "configured",
        }

        if set(data) != required:
            raise IdentityError("Neplatne parametry.")

        if type(data["schema_version"]) is not int:
            raise IdentityError("Neplatne schema.")

        if data["schema_version"] != 1:
            raise IdentityError("Nepodporovane schema.")

        try:
            ident = uuid.UUID(data["installation_id"])

            if ident.version != 4:
                raise ValueError()

            if str(ident) != data["installation_id"]:
                raise ValueError()

            created = datetime.fromisoformat(
                data["created_at"]
            )

            if created.tzinfo is None:
                raise ValueError()

        except (ValueError, TypeError, AttributeError):
            raise IdentityError("Neplatna identita.")

        if type(data["configured"]) is not bool:
            raise IdentityError("Neplatny stav.")

        if data["configured"]:
            validate_location(
                data["location_name"],
                data["prefix"],
            )
        elif (
            data["location_name"] is not None
            or data["prefix"] is not None
        ):
            raise IdentityError("Neplatny vychozi stav.")

        return data

    def write(self, data):

        self.validate(data)
        self.prepare()

        fd, tmp = tempfile.mkstemp(
            prefix=".identita-",
            dir=self.storage,
        )

        try:
            with os.fdopen(
                fd, "w", encoding="utf-8"
            ) as f:

                json.dump(
                    data,
                    f,
                    ensure_ascii=False,
                    indent=2,
                )

                f.write("\n")
                f.flush()
                os.fsync(f.fileno())

            os.replace(tmp, self.file)

            dirfd = os.open(
                self.storage, os.O_RDONLY
            )

            try:
                os.fsync(dirfd)
            finally:
                os.close(dirfd)

        finally:
            if os.path.exists(tmp):
                os.unlink(tmp)

    def read(self):

        with LOCK:
            self.prepare()

            if not self.file.exists():

                data = {
                    "schema_version": 1,
                    "installation_id": str(uuid.uuid4()),
                    "created_at": datetime.now(
                        timezone.utc
                    ).isoformat(),
                    "location_name": None,
                    "prefix": None,
                    "configured": False,
                }

                self.write(data)

                return data

            if not self.file.is_file():
                raise IdentityError("Neplatny soubor.")

            if self.file.stat().st_size > 16384:
                raise IdentityError("Soubor je prilis velky.")

            try:
                data = json.loads(
                    self.file.read_text(
                        encoding="utf-8"
                    )
                )

            except (ValueError, UnicodeError) as exc:
                raise IdentityError(
                    "Identita je poskozena."
                ) from exc

            return self.validate(data)

    def configure(self, name, prefix):

        name, prefix = validate_location(name, prefix)

        with LOCK:

            current = self.read()

            if current["configured"]:
                if current["prefix"] != prefix:
                    raise IdentityError(
                        "Zmena prefixu vyzaduje "
                        "samostatnou migraci adresaru."
                    )

            current["location_name"] = name
            current["prefix"] = prefix
            current["configured"] = True

            self.write(current)

            return current

    def development_directory(self):

        data = self.read()

        if not data["configured"]:
            return None

        return data["prefix"] + "_rosap_vyvoj"
