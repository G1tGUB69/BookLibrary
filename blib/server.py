"""Local web server: serves the interface and a small JSON API to this PC only."""
import json
import mimetypes
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from . import __version__, backup, online
from .library import BOOK_EXT

WEB = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "web")


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    lib = None

    def log_message(self, *a):
        pass

    def send(self, body, kind="application/json; charset=utf-8", code=200, **headers):
        if not isinstance(body, bytes):
            body = (body if isinstance(body, str) else json.dumps(body, ensure_ascii=False)).encode()
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in {"Cache-Control": "no-store", **{k.replace("_", "-"): v for k, v in headers.items()}}.items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def send_file(self, path, name):
        with open(path, "rb") as f:
            self.send_response(200)
            self.send_header("Content-Type", "application/zip")
            self.send_header("Content-Length", str(os.path.getsize(path)))
            self.send_header("Content-Disposition", f'attachment; filename="{name}"')
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            shutil.copyfileobj(f, self.wfile, 1 << 20)

    def temp(self):
        fd, path = tempfile.mkstemp(suffix=".zip", dir=self.lib.dir)
        os.close(fd)
        return path

    def fail(self, code, text):
        self.send({"error": text}, code=code)

    def local(self):
        """Refuse other websites: the Host must be this PC (stops DNS rebinding)."""
        port = self.server.server_address[1]
        return self.headers.get("Host") in (f"127.0.0.1:{port}", f"localhost:{port}")

    def do_GET(self):
        if not self.local():
            return self.fail(403, "Local use only")
        url = urllib.parse.urlsplit(self.path)
        p, lib = url.path, self.lib
        if p == "/api/ping":
            return self.send({"app": "book-library", "version": __version__})
        if p == "/api/books":
            return self.send({"rev": lib.rev, "books": lib.books()})
        if p == "/api/status":
            return self.send({"rev": lib.rev, **lib.progress})
        if p == "/api/settings":
            return self.send(lib.settings)
        if p == "/api/duplicates":
            return self.send(lib.duplicates())
        if p == "/api/export.csv":
            return self.send("\ufeff" + lib.csv(), "text/csv; charset=utf-8", Content_Disposition='attachment; filename="books.csv"')
        if p == "/api/backup.zip":
            path = self.temp()
            try:
                backup.save(lib, path)
                return self.send_file(path, time.strftime("Book Library %Y-%m-%d.zip"))
            finally:
                os.remove(path)
        if m := re.fullmatch(r"/api/book/(\d+)/cover.jpg", p):
            b = lib.get(int(m[1]))
            if not b or not b["cover"] or not os.path.exists(lib._cover(b["id"])):
                return self.fail(404, "No cover")
            with open(lib._cover(b["id"]), "rb") as f:
                name = urllib.parse.quote(re.sub(r" \[\d+\]", "", backup.image_name(b["id"], b["title"])))
                return self.send(f.read(), "image/jpeg", Content_Disposition=f"attachment; filename*=UTF-8''{name}")
        if m := re.fullmatch(r"/api/book/(\d+)", p):
            b = lib.get(int(m[1]))
            if not b:
                return self.fail(404, "No such book")
            info, rec = b.pop("info"), b.pop("record")
            return self.send({**b, "files": lib.files(b["id"]), "suggest": (rec or {}).get("suggest"),
                              "error": info.get("error", ""), "isbns": info.get("isbns", [])})
        if m := re.fullmatch(r"/cover/(\d+)", p):
            try:
                with open(os.path.join(lib.covers, m[1] + ".jpg"), "rb") as f:
                    return self.send(f.read(), "image/jpeg", Cache_Control="max-age=31536000")
            except OSError:
                return self.fail(404, "No cover")
        name = {"/": "index.html"}.get(p, p.lstrip("/"))
        if name in ("index.html", "app.js", "mindmap.js", "duplicates.js", "style.css"):
            with open(os.path.join(WEB, name), "rb") as f:
                return self.send(f.read(), (mimetypes.guess_type(name)[0] if not name.endswith(".js") else "text/javascript") + "; charset=utf-8")
        self.fail(404, "Not found")

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        if self.path == "/api/restore":
            return self.restore(size)
        raw = self.rfile.read(min(size, 2_000_000))
        # The custom header cannot be sent by another website without our consent.
        if not self.local() or self.headers.get("X-Book-Library") != "1":
            return self.fail(403, "Local use only")
        try:
            self.post(self.path, json.loads(raw or b"{}"))
        except online.Offline as e:
            self.fail(502, f"The online catalogue did not answer ({e}).")
        except (ValueError, OSError) as e:
            self.fail(400, str(e))

    def restore(self, size):
        if not self.local() or self.headers.get("X-Book-Library") != "1":
            self.close_connection = True
            return self.fail(403, "Local use only")
        path = self.temp()
        try:
            with open(path, "wb") as f:
                while size > 0 and (chunk := self.rfile.read(min(size, 1 << 20))):
                    f.write(chunk)
                    size -= len(chunk)
            self.send({"before": backup.restore(self.lib, path), "books": len(self.lib.books())})
        except (ValueError, OSError) as e:
            self.fail(400, str(e))
        finally:
            os.remove(path)

    def post(self, p, data):
        lib = self.lib
        if p == "/api/scan":
            return self.send({"started": lib.start(retry=bool(data.get("retry")))})
        if p == "/api/stop":
            lib.stop.set()
            return self.send({})
        if p == "/api/quit":
            lib.stop.set()
            self.send({})
            return threading.Thread(target=self.server.shutdown, daemon=True).start()
        if p == "/api/settings":
            lib.save_settings(data)
            return self.send(lib.settings)
        if p == "/api/search":
            return self.send(online.candidates(str(data.get("q", ""))[:200], lib.settings["google_key"]))
        if p == "/api/delete":
            return self.send(lib.delete_files(list(data.get("paths") or [])))
        m = re.fullmatch(r"/api/book/(\d+)/(edit|apply|open|reveal|delete)", p)
        if not m or not lib.get(int(m[1])):
            return self.fail(404, "Not found")
        book, action = int(m[1]), m[2]
        if action == "edit":
            lib.edit(book, data)
        elif action == "apply":
            lib.apply(book, data)
        elif action == "delete":
            return self.send(lib.delete_file(book, data.get("path")))
        else:
            # Only files the scanner recorded for this book can be opened.
            path = next((f["path"] for f in lib.files(book) if f["path"] == data.get("path")), None)
            if not path or not os.path.exists(path):
                raise ValueError("This file cannot be found. Is the drive connected?")
            if action == "open" and not os.path.isdir(path) and os.path.splitext(path)[1].lower() not in BOOK_EXT:
                raise ValueError("Only books can be opened from here.")
            if action == "open":
                os.startfile(path)
            else:
                subprocess.Popen(f'explorer /select,"{path}"')
        self.send({})


def serve(lib, port):
    handler = type("H", (Handler,), {"lib": lib})
    server = ThreadingHTTPServer(("127.0.0.1", port), handler)
    server.daemon_threads = True
    return server
