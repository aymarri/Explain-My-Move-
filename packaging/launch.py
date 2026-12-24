"""Starting point of the packaged app. PyInstaller needs a plain script."""

import sys

from explain_my_move.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
