"""Local, content-addressed manuscript snapshots. No network or Git dependency."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path, PurePosixPath
import re
import sqlite3
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile, ZipInfo

STORE = ".figpreflight"
DB = "history.sqlite3"
SKIP = {STORE, ".git", ".hg", ".svn", ".venv", "__pycache__", "node_modules", ".DS_Store", "Thumbs.db", "desktop.ini"}
_WINDOWS_DEVICE_NAMES = {"CON", "PRN", "AUX", "NUL"} | {
    f"{prefix}{digit}" for prefix in ("COM", "LPT") for digit in "123456789¹²³"
}
_ANY_BASE = object()
TAG = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,63}\Z")


class HistoryError(ValueError):
    """An actionable project or snapshot error."""


def _safe_name(name):
    p = PurePosixPath(name)
    if (not p.parts or p.is_absolute() or p.as_posix() != name
            or any(x in SKIP or x == ".." or ":" in x or "\\" in x for x in p.parts)):
        raise HistoryError(f"Unsupported snapshot path: {name}")
    return p


def _scan(root):
    def failed(error):
        raise error

    for folder, dirs, files in os.walk(root, onerror=failed):
        base = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP and not (base / d).is_symlink()
                         and not _junction(base / d))
        for name in sorted(files):
            path = base / name
            if (name in SKIP or name.startswith(("~$", ".~lock.")) or name.endswith(".tmp")
                    or path.is_symlink() or not path.is_file()):
                continue
            rel = path.relative_to(root).as_posix()
            _safe_name(rel)
            yield rel, path


def _junction(path):
    if os.name != "nt":
        return False
    import stat
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


class Project:
    def __init__(self, root):
        self.root = Path(root).resolve()
        self.store = self.root / STORE
        self.db = self.store / DB

    @classmethod
    def find(cls, start):
        start = Path(start).resolve()
        for root in (start, *start.parents):
            project = cls(root)
            if project.db.is_file():
                return project
        raise HistoryError("No manuscript project found. Run 'figpreflight paper init' first.")

    @classmethod
    def init(cls, root):
        project = cls(root)
        if not project.root.is_dir():
            raise HistoryError("Choose an existing manuscript folder.")
        for parent in project.root.parents:
            if (parent / STORE / DB).is_file():
                raise HistoryError("This folder is already inside a manuscript project.")
        if project.store.is_symlink() or _junction(project.store) or project.db.is_symlink():
            raise HistoryError("The history store must not be a link.")
        project.store.mkdir(exist_ok=True)
        if not project.db.exists() and any(project.store.iterdir()):
            raise HistoryError(f"{STORE} already exists and is not a recognized history store.")
        with project.connect() as con:
            version = con.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                existing = con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchone()
                if existing:
                    raise HistoryError("The history store is not recognized.")
                con.executescript("""
                    BEGIN IMMEDIATE;
                    CREATE TABLE IF NOT EXISTS blobs (hash TEXT PRIMARY KEY, data BLOB NOT NULL);
                    CREATE TABLE IF NOT EXISTS versions (
                        seq INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, message TEXT NOT NULL,
                        date TEXT NOT NULL, manifest TEXT NOT NULL);
                    CREATE TABLE IF NOT EXISTS tags (
                        name TEXT PRIMARY KEY COLLATE NOCASE, version TEXT NOT NULL REFERENCES versions(id));
                    PRAGMA user_version=1;
                    COMMIT;
                """)
        return project

    @contextmanager
    def connect(self):
        if (self.store.is_symlink() or _junction(self.store) or self.db.is_symlink()):
            raise HistoryError("The history store must not be a link.")
        con = sqlite3.connect(self.db)
        con.row_factory = sqlite3.Row
        try:
            con.execute("PRAGMA foreign_keys=ON")
            if con.execute("PRAGMA user_version").fetchone()[0] not in (0, 1):
                raise HistoryError("This history needs a newer version of FigPreflight.")
            with con:
                yield con
        finally:
            con.close()

    @staticmethod
    def _latest(con):
        return con.execute("SELECT id,manifest FROM versions ORDER BY seq DESC LIMIT 1").fetchone()

    @staticmethod
    def _read_current(name, path):
        try:
            before = path.stat()
            data = path.read_bytes()
            after = path.stat()
        except FileNotFoundError as error:
            raise HistoryError(f"File disappeared while reading: {name}. Refresh and retry.") from error
        signature = lambda stat: (stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns)
        if signature(before) != signature(after) or len(data) != after.st_size:
            raise HistoryError(f"File changed while reading: {name}. Save and close it, then retry.")
        return data

    def pending(self):
        """Return the base revision and a file-level inventory of unsaved work."""
        with self.connect() as con:
            last = self._latest(con)
        old = json.loads(last["manifest"]) if last else {}
        current = dict(_scan(self.root))
        rows = []
        for name in sorted(old.keys() | current.keys()):
            if name not in old:
                rows.append(("A", name))
            elif name not in current:
                rows.append(("D", name))
            elif sha256(self._read_current(name, current[name])).hexdigest() != old[name]:
                rows.append(("M", name))
        return (last["id"] if last else None), tuple(rows)

    def save(self, message, names=None, *, expected_base=_ANY_BASE, expected_changes=None):
        """Save the whole folder, or copy only selected per-file changes into a new version."""
        message = message.strip()
        if not message:
            raise HistoryError("Enter a version note.")
        selection = None if names is None else sorted(set(names))
        if selection == []:
            raise HistoryError("Select at least one changed file.")
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            last = self._latest(con)
            if expected_base is not _ANY_BASE and (last["id"] if last else None) != expected_base:
                raise HistoryError("Another version was saved. Refresh the selection and retry.")
            old = json.loads(last["manifest"]) if last else {}
            current = dict(_scan(self.root))
            chosen = sorted(current) if selection is None else selection
            manifest = {} if selection is None else old.copy()
            for name in chosen:
                _safe_name(name)
                if name not in current:
                    if name not in old:
                        raise HistoryError(f"File not found in current files or latest version: {name}")
                    if expected_changes is not None and expected_changes.get(name) != "D":
                        raise HistoryError(f"File status changed: {name}. Refresh the selection and retry.")
                    manifest.pop(name, None)
                    continue
                data = self._read_current(name, current[name])
                key = sha256(data).hexdigest()
                action = "A" if name not in old else ("M" if old[name] != key else None)
                if expected_changes is not None and expected_changes.get(name) != action:
                    raise HistoryError(f"File status changed: {name}. Refresh the selection and retry.")
                manifest[name] = key
                con.execute("INSERT OR IGNORE INTO blobs VALUES (?,?)", (key, data))
            if not last and not manifest:
                raise HistoryError("There are no manuscript files to save.")
            if manifest == old:
                raise HistoryError("No files changed since the latest version.")
            for name in manifest:
                if any(parent.as_posix() in manifest for parent in PurePosixPath(name).parents):
                    raise HistoryError(f"File/folder conflict at {name}. Select both the old and new paths.")
            version = uuid4().hex
            stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
            con.execute("INSERT INTO versions(id,message,date,manifest) VALUES(?,?,?,?)",
                        (version, message, stamp, json.dumps(manifest, sort_keys=True)))
        return version

    def log(self):
        with self.connect() as con:
            return [dict(row) for row in con.execute("""
                SELECT id,message,date,(SELECT group_concat(name, ', ') FROM tags
                    WHERE version=versions.id) AS tags FROM versions ORDER BY seq DESC
            """)]

    @staticmethod
    def _resolve(con, ref):
        if ref == "latest":
            rows = con.execute("SELECT * FROM versions ORDER BY seq DESC LIMIT 1").fetchall()
        else:
            rows = con.execute(
                "SELECT versions.* FROM tags JOIN versions ON versions.id=tags.version WHERE tags.name=?",
                (ref,)).fetchall()
            if not rows and re.fullmatch(r"[a-fA-F0-9]{4,32}", ref):
                rows = con.execute("SELECT * FROM versions WHERE id LIKE ? LIMIT 2", (ref.lower() + "%",)).fetchall()
        if not rows:
            raise HistoryError(f"Version not found: {ref}")
        if len(rows) != 1:
            raise HistoryError(f"Ambiguous version: {ref}; provide more characters.")
        return rows[0]

    def tag(self, name, ref="latest"):
        if not TAG.fullmatch(name) or name.lower() in {"latest", "work"} or re.fullmatch(r"[a-fA-F0-9]{4,32}", name):
            raise HistoryError("Use a milestone like submission-v1 (letters, digits, dots, hyphens).")
        with self.connect() as con:
            version = self._resolve(con, ref)["id"]
            if con.execute("SELECT 1 FROM tags WHERE name=?", (name,)).fetchone():
                raise HistoryError(f"Milestone already exists: {name}")
            con.execute("INSERT INTO tags VALUES (?,?)", (name, version))

    @staticmethod
    def _blob(con, key):
        row = con.execute("SELECT data FROM blobs WHERE hash=?", (key,)).fetchone()
        if row is None or sha256(row["data"]).hexdigest() != key:
            raise HistoryError("Snapshot data is missing or damaged.")
        return row["data"]

    def revision_info(self, *refs):
        """Resolve aliases together and expose only version identifiers and times."""
        with self.connect() as con:
            con.execute("BEGIN")
            rows = (self._resolve(con, ref) for ref in refs)
            return tuple({"id": row["id"], "date": row["date"]} for row in rows)

    def files(self, ref):
        with self.connect() as con:
            return tuple(json.loads(self._resolve(con, ref)["manifest"]))

    def read(self, ref, name):
        _safe_name(name)
        with self.connect() as con:
            manifest = json.loads(self._resolve(con, ref)["manifest"])
            if name not in manifest:
                raise HistoryError(f"File not found in version {ref}: {name}")
            return self._blob(con, manifest[name])

    def changes(self, before="latest", after="work", detail=False):
        with self.connect() as con:
            a = json.loads(self._resolve(con, before)["manifest"])
            working = dict(_scan(self.root)) if after == "work" else {}
            b = ({n: sha256(p.read_bytes()).hexdigest() for n, p in working.items()} if after == "work"
                 else json.loads(self._resolve(con, after)["manifest"]))
            for name in sorted(a.keys() | b.keys()):
                if a.get(name) == b.get(name):
                    continue
                _safe_name(name)
                kind = "A" if name not in a else "D" if name not in b else "M"
                old = self._blob(con, a[name]) if detail and name in a else None
                new = ((working[name].read_bytes() if after == "work" else self._blob(con, b[name]))
                       if detail and name in b else None)
                if new is not None and sha256(new).hexdigest() != b[name]:
                    raise HistoryError(f"File changed while comparing: {name}. Retry after saving it.")
                yield kind, name, old, new

    def restore(self, ref, destination):
        destination = Path(destination).absolute()
        if destination.resolve().is_relative_to(self.root):
            raise HistoryError("Restore to a new folder outside the current manuscript project.")
        if destination.exists() or destination.is_symlink():
            raise HistoryError("Restore destination already exists. Choose a new folder.")
        with self.connect() as con:
            manifest = json.loads(self._resolve(con, ref)["manifest"])
            paths = [(_safe_name(name), key) for name, key in manifest.items()]
            destination.mkdir()
            for p, key in paths:
                path = destination.joinpath(*p.parts)
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("xb") as f:
                    f.write(self._blob(con, key))
        return destination

    def export_zip(self, ref, destination, names=None):
        """Export only selected files from a pinned version, never the workspace."""
        destination = Path(destination).absolute()
        if destination.suffix.lower() != ".zip":
            raise HistoryError("Choose a destination ending in .zip.")
        if destination.resolve().is_relative_to(self.root):
            raise HistoryError("Export the ZIP outside the manuscript project.")
        with self.connect() as con:
            row = self._resolve(con, ref)
            manifest = json.loads(row["manifest"])
            chosen = sorted(manifest) if names is None else sorted(set(names))
            if not chosen:
                raise HistoryError("Select at least one file to export.")
            # Validate before creating any output, including Windows extraction portability.
            paths = {}
            file_keys = set()
            for name in chosen:
                path = _safe_name(name)
                if name not in manifest:
                    raise HistoryError(f"File not found in version {ref}: {name}")
                for index, part in enumerate(path.parts, 1):
                    if (part.endswith((" ", ".")) or any(ord(c) < 32 or c in '<>"|?*' for c in part)
                            or part.split(".")[0].rstrip().upper() in _WINDOWS_DEVICE_NAMES):
                        raise HistoryError(f"File name is not portable on Windows: {name}")
                    prefix = "/".join(path.parts[:index])
                    key = prefix.casefold()
                    if paths.setdefault(key, prefix) != prefix or key in file_keys:
                        raise HistoryError(f"Case-insensitive path conflict: {name}")
                file_keys.add(name.casefold())
            stamp = datetime.fromisoformat(row["date"])
            date = tuple(stamp.utctimetuple()[:6])
            stream = destination.open("xb")
            try:
                with stream, ZipFile(stream, "w", allowZip64=True) as archive:
                    for name in chosen:
                        info = ZipInfo(name, date_time=date)
                        info.compress_type = ZIP_DEFLATED
                        info.create_system = 3
                        info.external_attr = 0o100644 << 16
                        archive.writestr(info, self._blob(con, manifest[name]))
            except Exception:
                destination.unlink(missing_ok=True)
                raise
        return destination

    def backup(self, path):
        path = Path(path).absolute()
        if path.resolve().is_relative_to(self.root):
            raise HistoryError("Back up the history to a location outside the manuscript project.")
        with path.open("xb"):
            pass
        try:
            with self.connect() as original, closing(sqlite3.connect(path)) as copy:
                original.backup(copy)
        except Exception:
            path.unlink(missing_ok=True)
            raise
        return path
