"""Book Library: start the local server and open it in the browser."""
import json
import multiprocessing
import os
import subprocess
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


def message(text, style=0x10):
    import ctypes
    return ctypes.windll.user32.MessageBoxW(0, text, "Book Library", style)


def missing_packages():
    try:
        import PIL, pymupdf  # noqa: F401
    except ImportError as e:
        return str(e)
    return ""


def install_packages():
    """Offer to install what requirements.txt lists, in a visible window. True when it worked."""
    if message("Book Library needs two free Python packages, PyMuPDF and Pillow, to read books and covers.\n\n"
               "Download and install them now? It takes about a minute.", 0x24) != 6:     # question, Yes = 6
        return False
    python = os.path.join(os.path.dirname(sys.executable), "python.exe")
    done = subprocess.run([python, "-m", "pip", "install", "--disable-pip-version-check", "--no-warn-script-location",
                           "-r", os.path.join(HERE, "requirements.txt")], creationflags=subprocess.CREATE_NEW_CONSOLE)
    # Check in a new Python: this one does not see a package folder created since it started.
    if done.returncode == 0 and subprocess.run([python, "-c", "import PIL, pymupdf"], creationflags=subprocess.CREATE_NO_WINDOW).returncode == 0:
        return True
    message("The packages could not be installed. Check your internet connection, or run this in a terminal to see why:\n\n"
            f'"{python}" -m pip install -r "{os.path.join(HERE, "requirements.txt")}"')
    return False


def main():
    url, quiet = f"http://127.0.0.1:{PORT}/", "--no-browser" in sys.argv
    if running(url):
        webbrowser.open(url)
        return
    if missing_packages():
        if install_packages():
            subprocess.Popen([sys.executable, *sys.argv])     # start again, now with the packages
        return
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
