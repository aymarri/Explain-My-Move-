# Builds the app so that it runs without Python:
#
#     pip install . pyinstaller
#     pyinstaller packaging/ExplainMyMove.spec
#
# On Windows the result is the folder dist/ExplainMyMove, with Stockfish inside.
# packaging/ExplainMyMove.iss turns that folder into an installer. A folder starts
# faster than one big file, which has to unpack itself every time.
#
# On macOS and Linux the result is one file, dist/ExplainMyMove. There the app
# offers to download Stockfish the first time it starts.

import shutil
import sys
from importlib import metadata
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files

from explain_my_move import __version__

NAME = "ExplainMyMove"
ON_WINDOWS = sys.platform == "win32"


def with_stockfish():
    """Stockfish with its licence and source code, which the GPL asks for."""
    from explain_my_move.install import install_stockfish

    folder = Path(workpath) / "stockfish"
    program = install_stockfish(folder)
    shutil.rmtree(program.parent / "wiki", ignore_errors=True)
    return [(str(program.parent), "stockfish")]


def licences():
    """One text file with the licence of every package that is built in."""
    texts = [(Path(SPECPATH).parent / "LICENSE").read_text(encoding="utf-8")]
    for package in sorted(metadata.distributions(), key=lambda d: d.metadata["Name"].lower()):
        name = package.metadata["Name"]
        if name.lower() in ("pip", "setuptools", "wheel", "pyinstaller", "explain-my-move"):
            continue
        for file in package.files or []:
            if file.name.upper().startswith(("LICENSE", "LICENCE", "COPYING", "NOTICE")):
                text = file.locate().read_text(encoding="utf-8", errors="replace")
                texts.append(f"{name} {package.version}\n\n{text}")
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if python.is_file():
        texts.append(f"Python\n\n{python.read_text(encoding='utf-8', errors='replace')}")
    result = Path(workpath) / "LICENSES.txt"
    result.write_text(("\n\n" + "=" * 78 + "\n\n").join(texts), encoding="utf-8")
    return [(str(result), ".")]


def version_info():
    """What Windows shows under Properties > Details, and in Task Manager."""
    from PyInstaller.utils.win32.versioninfo import (
        FixedFileInfo,
        StringFileInfo,
        StringStruct,
        StringTable,
        VarFileInfo,
        VarStruct,
        VSVersionInfo,
    )

    numbers = (*(int(part) for part in __version__.split(".")), 0)
    words = {
        "CompanyName": "Ammar",
        "FileDescription": "Explain My Move",
        "FileVersion": __version__,
        "InternalName": NAME,
        "LegalCopyright": "GPL-3.0-or-later",
        "OriginalFilename": f"{NAME}.exe",
        "ProductName": "Explain My Move",
        "ProductVersion": __version__,
    }
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[
            StringFileInfo([StringTable("040904B0", [StringStruct(*w) for w in words.items()])]),
            VarFileInfo([VarStruct("Translation", [0x0409, 1200])]),
        ],
    )


Path(workpath).mkdir(parents=True, exist_ok=True)
analysis = Analysis(
    ["launch.py"],
    datas=collect_data_files("explain_my_move")
    + licences()
    + (with_stockfish() if ON_WINDOWS else []),
    excludes=["tkinter", "pytest"],
)
code = PYZ(analysis.pure)
if ON_WINDOWS:
    program = EXE(
        code,
        analysis.scripts,
        exclude_binaries=True,
        name=NAME,
        icon="icon.ico",
        console=False,
        version=version_info(),
    )
    COLLECT(program, analysis.binaries, analysis.datas, name=NAME)
else:
    EXE(
        code,
        analysis.scripts,
        analysis.binaries,
        analysis.datas,
        name=NAME,
        console=False,
    )
