"""File and folder operations, fenced inside the user's home folder.

Rules built in (not left to the AI):
  * Paths must start with a known folder (documents/, desktop/, ...) or be a full path
    that is inside your user folder. '..' tricks are resolved and rejected.
  * AppData (where JARVIS keeps its own settings) and the top-level folders themselves
    cannot be renamed or moved.
  * Nothing is ever overwritten and nothing is deleted.
  * Every change is checked afterwards, and the result says what was actually found.
"""
import fnmatch
import os
import re
import shutil
import time
from pathlib import Path

from core import stop

KNOWN = {"documents": "Documents", "desktop": "Desktop", "downloads": "Downloads",
         "pictures": "Pictures", "music": "Music", "videos": "Videos"}
MAX_LIST = 60
MAX_FOUND = 30
MAX_READ_BYTES = 1_000_000
MAX_READ_CHARS = 4000
MAX_WRITE_CHARS = 100_000
SEARCH_SECONDS = 10
_SKIP_DIRS = {"appdata", "$recycle.bin", "node_modules", ".git", ".venv", "__pycache__"}
_BAD_CHARS = set('<>:"/\\|?*') | {chr(i) for i in range(32)}
_RESERVED = {"con", "prn", "aux", "nul", *(f"com{i}" for i in range(1, 10)), *(f"lpt{i}" for i in range(1, 10))}


class FileError(RuntimeError):
    pass


def check_name(name: str) -> str:
    """Validate a single file or folder name the way Windows would."""
    name = name.strip().strip('"')
    if not name or name in (".", ".."):
        raise FileError("That name is empty or not allowed.")
    bad = sorted({c for c in name if c in _BAD_CHARS})
    if bad:
        raise FileError(f"The name '{name}' contains characters Windows does not allow: {' '.join(bad)}")
    if name.endswith((".", " ")):
        raise FileError(f"The name '{name}' cannot end with a dot or space.")
    if name.split(".")[0].lower() in _RESERVED:
        raise FileError(f"'{name}' is a reserved Windows name.")
    if len(name) > 150:
        raise FileError("That name is too long.")
    return name


def _human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.0f} {unit}" if unit == "B" else f"{size:.1f} {unit}"
        size /= 1024
    return f"{size} B"


class FileSpace:
    def __init__(self, home: Path | None = None):
        self.home = (home or Path.home()).resolve()

    # ----- path handling -----
    def known_folder(self, key: str) -> Path:
        name = KNOWN[key]
        for base in (self.home, self.home / "OneDrive"):
            if (base / name).is_dir():
                return (base / name).resolve()
        return self.home / name

    def resolve(self, text: str) -> Path:
        raw = (text or "").strip().strip('"')
        if not raw:
            raise FileError("No path was given.")
        parts = [p for p in re.split(r"[\\/]+", raw) if p]
        if Path(raw).is_absolute():
            full = Path(raw)
        elif parts and parts[0].lower() in KNOWN:
            full = self.known_folder(parts[0].lower()).joinpath(*parts[1:])
        elif parts and parts[0] == "~":
            full = self.home.joinpath(*parts[1:])
        else:
            raise FileError(f"Start the path with a folder name such as documents/ or desktop/, "
                            f"or give a full path ('{raw}' is ambiguous).")
        if ".." in parts:
            full = Path(os.path.normpath(full))
        full = full.resolve()
        if not full.is_relative_to(self.home):
            raise FileError(f"'{raw}' is outside your user folder. JARVIS only touches files inside {self.home}.")
        if full == self.home:
            raise FileError("Please name a folder inside your user folder, such as documents/.")
        rel = full.relative_to(self.home).parts
        if rel and rel[0].lower() == "appdata":
            raise FileError("AppData is off limits: it holds settings for JARVIS and your other programs.")
        return full

    def _is_protected(self, path: Path) -> bool:
        return path == self.home or any(path == self.known_folder(k) for k in KNOWN)

    def _new_segments(self, text: str, full: Path) -> None:
        """Validate the names that will be newly created."""
        probe = full
        while not probe.exists() and probe != probe.parent:
            check_name(probe.name)
            probe = probe.parent

    # ----- operations (each returns a message, or raises FileError) -----
    def newfolder(self, path: str) -> str:
        full = self.resolve(path)
        if full.exists():
            raise FileError(f"'{full}' already exists.")
        self._new_segments(path, full)
        full.mkdir(parents=True)
        if not full.is_dir():
            raise FileError(f"Tried to create '{full}' but it is not there.")
        return f"Created folder {full}"

    def newfile(self, path: str, text: str = "") -> str:
        full = self.resolve(path)
        check_name(full.name)
        if len(text) > MAX_WRITE_CHARS:
            raise FileError(f"Refusing to write more than {MAX_WRITE_CHARS} characters at once.")
        if full.exists():
            raise FileError(f"'{full}' already exists. JARVIS never overwrites files.")
        if not full.parent.is_dir():
            raise FileError(f"The folder '{full.parent}' does not exist. Create it first with newfolder.")
        data = text.encode("utf-8")
        with open(full, "xb") as handle:
            handle.write(data)
        if not full.is_file() or full.stat().st_size != len(data):
            raise FileError(f"Wrote '{full}' but its size is not what was expected.")
        return f"Created {full} ({len(data)} byte(s))"

    def listfiles(self, path: str) -> str:
        full = self.resolve(path)
        if not full.is_dir():
            raise FileError(f"'{full}' is not a folder or does not exist.")
        entries = sorted(full.iterdir(), key=lambda p: (not p.is_dir(), p.name.lower()))
        lines = []
        for entry in entries[:MAX_LIST]:
            stop.check()
            if entry.is_dir():
                lines.append(f"  [folder] {entry.name}")
            else:
                try:
                    lines.append(f"  {entry.name}  ({_human(entry.stat().st_size)})")
                except OSError:
                    lines.append(f"  {entry.name}")
        more = f"\n  ... and {len(entries) - MAX_LIST} more" if len(entries) > MAX_LIST else ""
        return f"{full} has {len(entries)} item(s):\n" + ("\n".join(lines) if lines else "  (empty)") + more

    def findfile(self, pattern: str, folder: str = "") -> str:
        pattern = pattern.strip()
        if not pattern:
            raise FileError("Give a name or part of a name to look for.")
        root = self.home if folder.strip() in ("", "~") else self.resolve(folder)
        if not root.is_dir():
            raise FileError(f"'{root}' is not a folder.")
        wild = any(c in pattern for c in "*?[")
        needle = pattern.lower()
        found: list[Path] = []
        deadline = time.monotonic() + SEARCH_SECONDS
        complete = True
        for dirpath, dirnames, filenames in os.walk(root):
            stop.check()
            dirnames[:] = [d for d in dirnames if d.lower() not in _SKIP_DIRS]
            for name in dirnames + filenames:
                hit = fnmatch.fnmatch(name.lower(), needle) if wild else needle in name.lower()
                if hit:
                    found.append(Path(dirpath) / name)
            if len(found) >= MAX_FOUND or time.monotonic() > deadline:
                complete = False
                break
        if not found:
            note = "" if complete else " (the search stopped early; try a narrower folder)"
            return f"Nothing matching '{pattern}' found under {root}{note}"
        lines = "\n".join(f"  {p}" for p in found[:MAX_FOUND])
        note = "" if complete else "\n  (stopped early; there may be more. Try a narrower folder.)"
        return f"{len(found)} match(es) for '{pattern}' under {root}:\n{lines}{note}"

    def renamefile(self, path: str, newname: str) -> str:
        src = self.resolve(path)
        if not src.exists():
            raise FileError(f"'{src}' does not exist.")
        if self._is_protected(src):
            raise FileError(f"'{src.name}' is a main folder and cannot be renamed.")
        newname = check_name(newname)
        dest = src.with_name(newname)
        if dest.exists():
            raise FileError(f"'{dest}' already exists, so nothing was renamed.")
        src.rename(dest)
        if not dest.exists() or src.exists():
            raise FileError(f"Tried to rename '{src.name}' to '{newname}' but the result is not as expected.")
        return f"Renamed '{src.name}' to '{newname}' in {src.parent}"

    def _target(self, src_text: str, dest_text: str) -> tuple[Path, Path]:
        src = self.resolve(src_text)
        if not src.exists():
            raise FileError(f"'{src}' does not exist.")
        if self._is_protected(src):
            raise FileError(f"'{src.name}' is a main folder and cannot be moved or copied.")
        dest = self.resolve(dest_text)
        target = dest / src.name if dest.is_dir() else dest
        if dest.is_dir() is False:
            check_name(target.name)
            if not target.parent.is_dir():
                raise FileError(f"The folder '{target.parent}' does not exist.")
        if target.exists():
            raise FileError(f"'{target}' already exists. JARVIS never overwrites files.")
        if src.is_dir() and (target == src or target.is_relative_to(src)):
            raise FileError("A folder cannot be moved or copied into itself.")
        return src, target

    def movefile(self, source: str, dest: str) -> str:
        src, target = self._target(source, dest)
        shutil.move(str(src), str(target))
        if not target.exists() or src.exists():
            raise FileError(f"Tried to move '{src.name}' but the result is not as expected.")
        return f"Moved '{src.name}' to {target}"

    def copyfile(self, source: str, dest: str) -> str:
        src, target = self._target(source, dest)
        if src.is_dir():
            shutil.copytree(src, target)
        else:
            shutil.copy2(src, target)
        if not target.exists() or not src.exists():
            raise FileError(f"Tried to copy '{src.name}' but the result is not as expected.")
        if src.is_file() and target.stat().st_size != src.stat().st_size:
            raise FileError("The copy's size does not match the original, so it may be incomplete.")
        return f"Copied '{src.name}' to {target}"

    def readfile(self, path: str) -> str:
        full = self.resolve(path)
        if not full.is_file():
            raise FileError(f"'{full}' is not a file or does not exist.")
        size = full.stat().st_size
        if size > MAX_READ_BYTES:
            raise FileError(f"'{full.name}' is {_human(size)}; JARVIS only reads text files under 1 MB.")
        raw = full.read_bytes()
        if b"\x00" in raw[:4096]:
            raise FileError(f"'{full.name}' looks like a binary file, not text.")
        text = raw.decode("utf-8", errors="replace")
        shown = text[:MAX_READ_CHARS]
        more = f"\n... (showing the first {MAX_READ_CHARS} of {len(text)} characters)" if len(text) > MAX_READ_CHARS else ""
        return f"{full.name} ({_human(size)}):\n{shown}{more}"
