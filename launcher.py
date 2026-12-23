"""PyInstaller entry point; keep multiprocessing bootstrap before GUI creation."""
import multiprocessing

if __name__ == "__main__":
    multiprocessing.freeze_support()
    from whistle.__main__ import main

    raise SystemExit(main())
