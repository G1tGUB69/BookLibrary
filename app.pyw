"""Book Library: start the local server and open it in the browser."""
import json
import multiprocessing
import os
import sys
import urllib.request
import webbrowser

HERE = os.path.dirname(os.path.abspath(__file__))
PORT = int(os.environ.get("BOOKLIBRARY_PORT", 8765))


def running(url):
    try:
        with urllib.request.urlopen(url + "api/ping", timeout=2) as r:
            return json.load(r).get("app") == "book-library"
    except (OSError, ValueError):
        return False


def message(text):
    import ctypes
    ctypes.windll.user32.MessageBoxW(0, text, "Book Library", 0x10)


def main():
    url, quiet = f"http://127.0.0.1:{PORT}/", "--no-browser" in sys.argv
    if running(url):
        webbrowser.open(url)
        return
    try:
        import PIL, pymupdf  # noqa: F401
    except ImportError:
        return message("Two Python packages are missing. In a terminal, run:\n\npy -m pip install --user pymupdf pillow")
    from blib.library import Library
    from blib.server import serve
    lib = Library(os.environ.get("BOOKLIBRARY_DATA") or os.path.join(HERE, "data"))
    try:
        server = serve(lib, PORT)
    except OSError as e:
        return message(f"Port {PORT} is not available:\n{e}")
    if lib.settings["scan_on_start"]:
        lib.start()
    if not quiet:
        webbrowser.open(url)
    try:
        server.serve_forever()
    finally:
        lib.stop.set()
        if lib.thread:
            lib.thread.join(20)


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
