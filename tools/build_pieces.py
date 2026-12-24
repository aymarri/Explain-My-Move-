"""Rebuilds explain_my_move/web/pieces.svg from the artwork inside python-chess.

    python tools/build_pieces.py

The pieces were drawn by Colin M.L. Burnett and are licensed under the GPL.
"""

from pathlib import Path

import chess
import chess.svg

TARGET = Path(__file__).resolve().parent.parent / "explain_my_move" / "web" / "pieces.svg"


def main() -> None:
    parts = ['<svg xmlns="http://www.w3.org/2000/svg">']
    for symbol, drawing in chess.svg.PIECES.items():
        name = ("w" if symbol.isupper() else "b") + symbol.upper()
        parts.append(f'<symbol id="{name}" viewBox="0 0 45 45">{drawing}</symbol>')
    parts.append("</svg>\n")
    TARGET.write_text("\n".join(parts), encoding="utf-8")
    print(f"Wrote {len(chess.svg.PIECES)} pieces to {TARGET}")


if __name__ == "__main__":
    main()
