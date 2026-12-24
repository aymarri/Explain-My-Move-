"""Downloads the official Stockfish build for this computer.

The expected SHA-256 of every file is written down here. A download that does
not match, whether damaged or tampered with, is deleted and never run.
"""

from __future__ import annotations

import hashlib
import io
import platform
import shutil
import tarfile
import tempfile
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path

VERSION = "19"
_BASE = f"https://github.com/official-stockfish/Stockfish/releases/download/sf_{VERSION}/"
_FILES = {
    ("Windows", "x86"): (
        "stockfish-windows-x86-64-universal.zip",
        "3c8bf1f9ea66a09350a40df4f632288285ac206d99f33ab5842c408fc30b48a7",
    ),
    ("Windows", "arm"): (
        "stockfish-windows-arm64-universal.zip",
        "8372ad3f0d7276deb2c70f801f541ec7db463219fc6d9c7592864e542aa4f401",
    ),
    ("Darwin", "x86"): (
        "stockfish-macos-universal.tar.gz",
        "a1f0e3bcc5a6927a11fe6fc8e54a779754645f3c2bae2cf13420fd1957adaa77",
    ),
    ("Linux", "x86"): (
        "stockfish-linux-x86-64-universal.tar.gz",
        "9defc0d4e55d49c65a6d042f3e571a39fcea499ade6dbe741b53b8c65e03611f",
    ),
    ("Linux", "arm"): (
        "stockfish-linux-arm64-universal.tar.gz",
        "fe26cfd1d9db4c8af3d21e24d9ff34cacb31c1f940085a7583da11796f2bac01",
    ),
}
_FILES["Darwin", "arm"] = _FILES["Darwin", "x86"]


class InstallError(RuntimeError):
    """Stockfish could not be downloaded or did not pass its check."""


def file_for_this_computer(system: str = "", machine: str = "") -> tuple[str, str]:
    """Name and SHA-256 of the right download."""
    system = system or platform.system()
    machine = (machine or platform.machine()).lower()
    if machine in ("x86_64", "amd64"):
        family = "x86"
    elif machine in ("arm64", "aarch64"):
        family = "arm"
    else:
        family = machine
    try:
        return _FILES[system, family]
    except KeyError:
        raise InstallError(
            f"There is no ready-made Stockfish for {system} on {machine}. Install it yourself "
            "and choose the file in Settings."
        ) from None


def install_stockfish(
    folder: Path, progress: Callable[[int, int], None] = lambda done, total: None
) -> Path:
    """Downloads, checks and unpacks Stockfish into `folder`. Returns the program's path."""
    name, expected = file_for_this_computer()
    data = _download(_BASE + name, progress)
    return unpack(name, data, expected, folder)


def _download(url: str, progress: Callable[[int, int], None]) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "explain-my-move"})
    chunks, done = [], 0
    try:
        with urllib.request.urlopen(request, timeout=30) as reply:
            total = int(reply.headers.get("Content-Length") or 0)
            while chunk := reply.read(256 * 1024):
                chunks.append(chunk)
                done += len(chunk)
                progress(done, total)
    except (urllib.error.URLError, OSError) as error:
        raise InstallError(
            f"The download failed ({error}). Check your internet connection and try again."
        ) from error
    return b"".join(chunks)


def unpack(name: str, data: bytes, expected: str, folder: Path) -> Path:
    """Checks the archive, then replaces `folder` with its contents."""
    if hashlib.sha256(data).hexdigest() != expected:
        raise InstallError("The download did not match its checksum, so it was thrown away.")
    folder.parent.mkdir(parents=True, exist_ok=True)
    draft = Path(tempfile.mkdtemp(prefix="stockfish-", dir=folder.parent))
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                archive.extractall(draft)
        else:
            with tarfile.open(fileobj=io.BytesIO(data)) as archive:
                archive.extractall(draft, filter="data")
        stem = name.removesuffix(".zip").removesuffix(".tar.gz")
        wanted = {stem, stem + ".exe"}
        programs = [p for p in draft.rglob("stockfish*") if p.is_file() and p.name in wanted]
        if not programs:
            raise InstallError("The download did not contain the Stockfish program.")
        inside = programs[0].relative_to(draft)
        (draft / inside).chmod(0o755)
        if folder.exists():
            shutil.rmtree(folder)
        draft.replace(folder)
        return folder / inside
    except (OSError, tarfile.TarError, zipfile.BadZipFile) as error:
        raise InstallError(f"Stockfish could not be unpacked: {error}") from error
    finally:
        shutil.rmtree(draft, ignore_errors=True)
