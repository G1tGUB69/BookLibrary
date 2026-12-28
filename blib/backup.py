"""Save the whole library (database, covers, list) to one ZIP file, and load it back."""
import json
import os
import re
import sqlite3
import tempfile
import time
import zipfile

MAX_COVER = 5_000_000
_IMAGE = re.compile(r"images/[^/\\]*\[(\d+)\]\.jpg")


def image_name(book, title):
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\[\]]+', " ", title or "")
    return f"{re.sub(r' +', ' ', name).strip(' .')[:90].strip() or 'Book'} [{book}].jpg"


def save(lib, target):
    """Write the ZIP to *target*. The Google key is left out, since the file may be shared."""
    part = target + ".part"
    fd, snap = tempfile.mkstemp(suffix=".db", dir=lib.dir)
    os.close(fd)
    try:
        copy = sqlite3.connect(snap)
        with lib.lock:
            lib.db.backup(copy)
        titles = copy.execute("SELECT id,title FROM books WHERE cover>0").fetchall()
        copy.execute("PRAGMA journal_mode=DELETE")
        copy.close()
        with zipfile.ZipFile(part, "w", zipfile.ZIP_DEFLATED) as z:
            z.write(snap, "library.db")
            z.writestr("books.csv", "\ufeff" + lib.csv())
            z.writestr("settings.json", json.dumps({k: v for k, v in lib.settings.items() if k != "google_key"}, indent=1))
            for book, title in titles:
                try:
                    z.write(lib._cover(book), "images/" + image_name(book, title), zipfile.ZIP_STORED)
                except FileNotFoundError:
                    pass
        os.replace(part, target)
    finally:
        for p in (snap, part):
            if os.path.exists(p):
                os.remove(p)


def _rows(db, table, columns):
    return db.execute(f"SELECT {','.join(columns)} FROM {table}").fetchall()


def restore(lib, source):
    """Replace the library with a saved one. The present library is saved first; returns that file's path."""
    if lib.thread and lib.thread.is_alive():
        raise ValueError("A scan is running. Press Stop, then restore.")
    columns = {t: [r["name"] for r in lib.q(f"PRAGMA table_info({t})")] for t in ("books", "files")}
    fd, snap = tempfile.mkstemp(suffix=".db", dir=lib.dir)
    os.close(fd)
    try:
        # Read everything before changing anything: a bad file must leave the library as it was.
        try:
            with zipfile.ZipFile(source) as z:
                with z.open("library.db") as f, open(snap, "wb") as out:
                    while chunk := f.read(1 << 20):
                        out.write(chunk)
                db = sqlite3.connect(snap)
                try:
                    data = {t: _rows(db, t, c) for t, c in columns.items()}
                finally:
                    db.close()
                ids = {r[0] for r in data["books"]}
                images = [(int(m[1]), i) for i in z.infolist() if (m := _IMAGE.fullmatch(i.filename)) and i.file_size <= MAX_COVER]
                bad = z.testzip()
        except (zipfile.BadZipFile, KeyError, sqlite3.Error):
            raise ValueError("This is not a library saved by Book Library, or the file is damaged. Nothing was changed.") from None
        if bad:
            raise ValueError("The file is damaged. Nothing was changed.")
        os.makedirs(os.path.join(lib.dir, "backups"), exist_ok=True)
        before = os.path.join(lib.dir, "backups", time.strftime("before restore %Y-%m-%d %H%M%S.zip"))
        save(lib, before)
        with lib.lock:
            try:
                for t, c in columns.items():
                    lib.db.execute(f"DELETE FROM {t}")
                    lib.db.executemany(f"INSERT INTO {t}({','.join(c)}) VALUES({','.join('?' * len(c))})", data[t])
                lib.db.commit()
            except Exception:
                lib.db.rollback()
                raise
            with zipfile.ZipFile(source) as z:
                for book, item in images:
                    pic = z.read(item)
                    if book in ids and pic[:2] == b"\xff\xd8":
                        with open(lib._cover(book), "wb") as f:
                            f.write(pic)
            # New addresses, so the browser does not show covers it remembers from before.
            lib.db.execute("UPDATE books SET cover=? WHERE cover>0", (int(time.time() * 10),))
            lib.db.commit()
            lib.rev += 1
        return before
    finally:
        os.remove(snap)
