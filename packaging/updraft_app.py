"""What the packaged app runs. `Updraft` alone starts the menu bar / tray app; `Updraft doctor`,
`Updraft set ...` and the rest work as with `python -m updraft`; `--fx` and `--mcp` start its helpers."""
import multiprocessing
import sys

from updraft.__main__ import main

if __name__ == "__main__":
    multiprocessing.freeze_support()
    sys.exit(main())
