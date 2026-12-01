# PyInstaller entry point for the frgen sidecar.
import multiprocessing
import sys

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from frgen.cli import main
    sys.exit(main())
