# Builds one file that runs without Python:
#
#     pip install . pyinstaller
#     pyinstaller packaging/ExplainMyMove.spec
#
# The result is dist/ExplainMyMove (ExplainMyMove.exe on Windows). Stockfish is
# not included. The app offers to download it the first time it starts.

from PyInstaller.utils.hooks import collect_data_files

analysis = Analysis(
    ["launch.py"],
    datas=collect_data_files("explain_my_move"),
    excludes=["tkinter", "pytest"],
)
EXE(
    PYZ(analysis.pure),
    analysis.scripts,
    analysis.binaries,
    analysis.datas,
    name="ExplainMyMove",
    icon="icon.ico",
    console=False,
)
