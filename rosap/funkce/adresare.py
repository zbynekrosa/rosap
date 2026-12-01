"""ROSAP - bezpecna sprava vyvojovych adresaru."""

from pathlib import Path
from threading import RLock
import re

LOCK = RLock()

DIRECTORIES = (
    "00_dokumentace",
    "01_zdrojove_kody",
    "01_zdrojove_kody/app",
    "01_zdrojove_kody/testovani",
    "02_dotazy",
    "03_diagnostika",
    "04_verze",
    "05_zalohy",
    "06_export_import",
    "07_graficky_manual",
    "07_graficky_manual/00_rosap",
)

GRAPHIC_DIRECTORIES = (
    "01_originaly",
    "02_loga",
    "03_ikony",
    "04_barvy_a_typografie",
    "05_pravidla_pouziti",
)


class DirectoryError(ValueError):
    pass


class DevelopmentDirectories:

    def __init__(self, base, identity):

        self.base = Path(base)
        self.identity = identity

    def root(self):

        name = self.identity.development_directory()

        if not name:
            raise DirectoryError(
                "Nejdrive nastavte lokalitu."
            )

        if not re.fullmatch(
            r"[a-z][a-z0-9_]{0,39}_rosap_vyvoj",
            name,
        ):
            raise DirectoryError(
                "Neplatny nazev adresare."
            )

        if not self.base.is_dir():
            raise DirectoryError(
                "Zakladni adresar neexistuje."
            )

        if self.base.is_symlink():
            raise DirectoryError(
                "Symbolicky odkaz."
            )

        root = self.base / name

        self.check_path(root)

        return root

    def check_path(self, path):

        path = Path(path)

        try:
            relative = path.relative_to(self.base)
        except ValueError as exc:
            raise DirectoryError(
                "Cesta mimo povoleny prostor."
            ) from exc

        current = self.base

        if current.is_symlink():
            raise DirectoryError(
                "Symbolicky odkaz."
            )

        for part in relative.parts:

            if part in ("", ".", ".."):
                raise DirectoryError(
                    "Nepovolena cesta."
                )

            current = current / part

            if current.is_symlink():
                raise DirectoryError(
                    "Symbolicky odkaz: " + str(current)
                )

            if current.exists() and not current.is_dir():
                raise DirectoryError(
                    "Cesta neni adresar: " + str(current)
                )

        try:
            path.resolve().relative_to(
                self.base.resolve()
            )
        except ValueError as exc:
            raise DirectoryError(
                "Cesta mimo povoleny prostor."
            ) from exc

        return path

    def required(self):

        root = self.root()

        paths = [root]

        for name in DIRECTORIES:
            paths.append(root / name)

        for name in GRAPHIC_DIRECTORIES:
            paths.append(
                root
                / "07_graficky_manual"
                / "00_rosap"
                / name
            )

        return paths

    def inspect(self):

        with LOCK:

            root = self.root()
            existing = []
            missing = []

            for path in self.required():

                self.check_path(path)

                name = str(path.relative_to(root))

                if path.is_dir():
                    existing.append(name)
                else:
                    missing.append(name)

            return {
                "root": str(root),
                "existing": existing,
                "missing": missing,
                "complete": not missing,
            }

    def ensure(self):

        with LOCK:

            root = self.root()
            paths = self.required()

            # Nejprve kontrola vsech cest.
            for path in paths:
                self.check_path(path)

            created = []
            preserved = []

            for path in paths:

                self.check_path(path)

                name = str(path.relative_to(root))

                if path.is_dir():
                    preserved.append(name)
                    continue

                path.mkdir(
                    parents=False,
                    exist_ok=False,
                    mode=0o700,
                )

                created.append(name)

            return {
                "root": str(root),
                "created": created,
                "preserved": preserved,
                "complete": self.inspect()["complete"],
            }

    def ensure_project_graphics(self, project_key):

        if not isinstance(project_key, str):
            raise DirectoryError(
                "Neplatne ID projektu."
            )

        if not re.fullmatch(
            r"[0-9]{2}_[a-z][a-z0-9_]{0,39}",
            project_key,
        ):
            raise DirectoryError(
                "Neplatne ID projektu."
            )

        if project_key.startswith("00_"):
            raise DirectoryError(
                "Rezervovane ID platformy."
            )

        with LOCK:

            root = self.root()

            base = (
                root
                / "07_graficky_manual"
                / project_key
            )

            paths = [base]

            paths.extend(
                base / name
                for name in GRAPHIC_DIRECTORIES
            )

            for path in paths:
                self.check_path(path)

            self.ensure()

            created = []

            for path in paths:

                self.check_path(path)

                if not path.exists():

                    path.mkdir(
                        parents=False,
                        exist_ok=False,
                        mode=0o700,
                    )

                    created.append(
                        str(path.relative_to(root))
                    )

            return {
                "project": project_key,
                "root": str(base),
                "created": created,
            }
