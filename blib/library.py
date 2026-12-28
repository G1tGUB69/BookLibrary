"""The library: SQLite storage, scanning, and the background job that fills it."""
import csv
import html
import io
import json
import os
import sqlite3
import threading
import time
from concurrent.futures import ProcessPoolExecutor, ThreadPoolExecutor, as_completed, wait

from . import duplicates, extract, names, online, tags

BOOK_EXT = {".epub", ".pdf", ".mobi", ".azw3", ".azw", ".djvu", ".cbr", ".cbz", ".chm", ".doc", ".docx", ".rtf"}
PREFER = [".epub", ".pdf", ".azw3", ".mobi", ".azw", ".cbz", ".cbr", ".images", ".docx"]
SKIP_DIRS = {"#recycle", "@eadir", "$recycle.bin", "system volume information"}
DEFAULTS = {"folders": [r"\\gub_nas\2_BOOKS"], "google_key": "", "scan_on_start": True}
EDITABLE = ("title", "subtitle", "authors", "publisher", "date", "year", "edition", "isbn", "language", "description", "tags", "cats")
PERSONAL = {"tags", "cats"}     # the user's own filing: kept even when another catalogue record is chosen
_JSON = ("authors", "tags", "cats", "locked")
MIN_PICTURES, MIN_TRACKS = 20, 5

SCHEMA = """
CREATE TABLE IF NOT EXISTS books(
  id INTEGER PRIMARY KEY, title TEXT, subtitle TEXT DEFAULT '', authors TEXT DEFAULT '[]', publisher TEXT DEFAULT '',
  date TEXT DEFAULT '', year INTEGER, edition TEXT DEFAULT '', isbn TEXT DEFAULT '', language TEXT DEFAULT '',
  description TEXT DEFAULT '', tags TEXT DEFAULT '[]', cats TEXT DEFAULT '[]', pages INTEGER, cover INTEGER DEFAULT 0,
  status TEXT DEFAULT 'new', source TEXT DEFAULT '', stage INTEGER DEFAULT 0, locked TEXT DEFAULT '[]',
  info TEXT DEFAULT '{}', record TEXT DEFAULT '{}', added REAL);
CREATE TABLE IF NOT EXISTS files(
  path TEXT PRIMARY KEY, root TEXT, book INTEGER, ext TEXT, size INTEGER, mtime REAL, fp TEXT);
CREATE INDEX IF NOT EXISTS files_book ON files(book);
CREATE INDEX IF NOT EXISTS files_fp ON files(fp);
"""


def fingerprint(path, size):
    """Recognise copies and moved files by name and exact size.

    Reading even a few KB per file takes about a second each on a NAS. Copies under
    another name are joined later, when both turn out to have the same ISBN.
    """
    return f"{size}:{os.path.basename(path).lower()}"


def walk(root):
    """Yield (path, ext, size, mtime) for books, picture folders and audiobooks; collect unreadable folders."""
    found, failed = [], []

    def rec(d):
        try:
            entries = list(os.scandir(d))
        except OSError:
            failed.append(d)
            return
        pics = tracks = size = 0
        newest = 0.0
        for e in entries:
            low = e.name.lower()
            try:
                if e.is_dir(follow_symlinks=False):
                    if low not in SKIP_DIRS and not low.startswith("."):
                        rec(e.path)
                    continue
                ext = os.path.splitext(low)[1]
                if low.startswith(("~$", "._")):
                    continue
                if ext in BOOK_EXT:
                    st = e.stat()
                    found.append((e.path, ext, st.st_size, st.st_mtime))
                elif ext in extract.IMAGES or ext in extract.AUDIO:
                    st = e.stat()
                    size += st.st_size
                    newest = max(newest, st.st_mtime)
                    pics += ext in extract.IMAGES
                    tracks += ext in extract.AUDIO
            except OSError:
                failed.append(e.path)
        if d != root and pics >= MIN_PICTURES and pics > tracks:
            found.append((d, ".images", size, newest))
        elif d != root and tracks >= MIN_TRACKS:
            found.append((d, ".audio", size, newest))

    rec(root)
    return found, failed


class Library:
    def __init__(self, data_dir):
        self.dir = data_dir
        self.covers = os.path.join(data_dir, "covers")
        os.makedirs(self.covers, exist_ok=True)
        self.db = sqlite3.connect(os.path.join(data_dir, "library.db"), check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=NORMAL")
        self.db.executescript(SCHEMA)
        self.lock = threading.RLock()
        self.rev = 1
        self.stop = threading.Event()
        self.thread = None
        self.progress = dict(phase="idle", done=0, total=0, message="")
        self.settings = dict(DEFAULTS)
        try:
            with open(os.path.join(data_dir, "settings.json"), encoding="utf-8") as f:
                self.settings.update(json.load(f))
        except (OSError, ValueError):
            pass

    # ------------------------------------------------------------- storage
    def q(self, sql, *a):
        with self.lock:
            return self.db.execute(sql, a).fetchall()

    def run(self, sql, *a):
        with self.lock:
            cur = self.db.execute(sql, a)
            self.db.commit()
            self.rev += 1
            return cur.lastrowid

    def update(self, book, **kw):
        kw = {k: json.dumps(v, ensure_ascii=False) if isinstance(v, (list, dict)) else v for k, v in kw.items()}
        self.run(f"UPDATE books SET {','.join(k + '=?' for k in kw)} WHERE id=?", *kw.values(), book)

    def get(self, book):
        rows = self.q("SELECT * FROM books WHERE id=?", book)
        if not rows:
            return None
        b = dict(rows[0])
        for k in (*_JSON, "info", "record"):
            b[k] = json.loads(b[k] or "null")
        return b

    def files(self, book):
        return [dict(r) for r in self.q("SELECT path,root,ext,size,mtime FROM files WHERE book=? ORDER BY path", book)]

    def books(self):
        """Compact list for the browser, which does all filtering itself."""
        files = {}
        for r in self.q("SELECT book,path,root,ext,size FROM files ORDER BY path"):
            files.setdefault(r["book"], []).append(r)
        out = []
        for r in self.q("SELECT id,title,subtitle,authors,publisher,year,edition,isbn,language,tags,cats,cover,status,stage,added FROM books"):
            fs = files.get(r["id"])
            if not fs:
                continue
            b = dict(r)
            for k in ("authors", "tags", "cats"):
                b[k] = json.loads(b[k])
            b["ext"] = sorted({f["ext"][1:] for f in fs})
            b["copies"] = len(fs)
            b["size"] = sum(f["size"] for f in fs)
            b["paths"] = " ".join(os.path.relpath(f["path"], f["root"]) for f in fs)
            out.append(b)
        return out

    def save_settings(self, new):
        for k in DEFAULTS:
            if k in new and isinstance(new[k], type(DEFAULTS[k])):
                self.settings[k] = new[k]
        tmp = os.path.join(self.dir, "settings.json.tmp")
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.settings, f, indent=1)
        os.replace(tmp, tmp[:-4])

    def csv(self):
        buf = io.StringIO()
        w = csv.writer(buf, delimiter=";")
        w.writerow(["Title", "Subtitle", "Authors", "Publisher", "Date", "Year", "Edition", "ISBN", "Language", "Subjects",
                    "Tags", "Status", "Files"])

        def safe(v):  # a cell starting with = + - @ would run as a formula in Excel
            v = "" if v is None else str(v)
            return "'" + v if v[:1] in ("=", "+", "-", "@") else v
        for r in self.q("SELECT * FROM books ORDER BY title COLLATE NOCASE"):
            fs = self.files(r["id"])
            if fs:
                w.writerow([safe(v) for v in (r["title"], r["subtitle"], ", ".join(json.loads(r["authors"])), r["publisher"], r["date"],
                            r["year"], r["edition"], r["isbn"], r["language"], ", ".join(json.loads(r["cats"])),
                            ", ".join(json.loads(r["tags"])), r["status"], " | ".join(f["path"] for f in fs))])
        return buf.getvalue()

    # ------------------------------------------------------------ job control
    def start(self, lookup=True, retry=False):
        with self.lock:
            if self.thread and self.thread.is_alive():
                return False
            self.stop.clear()
            self.thread = threading.Thread(target=self._job, args=(lookup, retry), daemon=True)
            self.thread.start()
            return True

    def _set(self, phase, done=0, total=0, message=""):
        self.progress = dict(phase=phase, done=done, total=total, message=message)

    def _job(self, lookup, retry):
        notes = []
        try:
            for root in self.settings["folders"]:
                notes += self.scan(root)
            self.retag()
            if not self.stop.is_set():
                self.read_files()
            if retry:
                self.run("UPDATE books SET stage=1 WHERE stage=2 AND status IN ('none','check')")
            if lookup and not self.stop.is_set():
                notes += self.look_up()
            if self.stop.is_set():
                notes.append("Stopped. Scan again to carry on where it left off.")
        except Exception as e:
            notes.append(f"Unexpected error: {type(e).__name__}: {e}")
        self.rev += 1
        self._set("idle", message=" ".join(notes))

    # ------------------------------------------------------------------ scan
    def scan(self, root):
        self._set("Listing files", message=root)
        if not os.path.isdir(root):
            return [f"{root} cannot be reached; its books were kept as they are."]
        found, failed = walk(root)
        known = {r["path"]: r for r in self.q("SELECT * FROM files WHERE root=?", root)}
        todo = [f for f in found if f[0] not in known or known[f[0]]["size"] != f[2] or abs(known[f[0]]["mtime"] - f[3]) > 2]

        self._set("Adding new files", 0, len(todo))
        for n, f in enumerate(todo):
            if self.stop.is_set():
                break
            self._attach(root, *f, fingerprint(f[0], f[2]))
            self.progress["done"] = n + 1
        gone = set(known) - {f[0] for f in found}
        gone = [p for p in gone if not any(p == d or p.startswith(d.rstrip("\\/") + os.sep) for d in failed)]
        with self.lock:
            self.db.executemany("DELETE FROM files WHERE path=?", [(p,) for p in gone])
            self.db.commit()
        self._categories()
        self.rev += 1
        return [f"{len(failed)} folder(s) or file(s) could not be read."] if failed else []

    def _attach(self, root, path, ext, size, mtime, fp):
        with self.lock:
            old = self.q("SELECT book,fp FROM files WHERE path=?", path)
            same = self.q("SELECT book FROM files WHERE fp=? LIMIT 1", fp)
            if same:
                book = same[0]["book"]
            elif old:
                book = old[0]["book"]           # the file was changed in place: read it again
                self.db.execute("UPDATE books SET stage=0 WHERE id=?", (book,))
            else:
                # "Title.pdf" next to "Title.epub" is one book in two formats.
                stem = path if ext in (".images", ".audio") else os.path.splitext(path)[0]
                twins = [r["book"] for r in self.q("SELECT book,path,ext FROM files WHERE path>=? AND path<?", stem + ".", stem + "/")
                         if r["ext"] != ext and os.path.splitext(r["path"])[0] == stem and r["ext"] in BOOK_EXT] if ext in BOOK_EXT else []
                if twins:
                    book = twins[0]
                    self.db.execute("UPDATE books SET stage=0 WHERE id=? AND status!='manual'", (book,))
                else:
                    name = os.path.basename(stem)
                    n = names.parse(name)
                    book = self.db.execute("INSERT INTO books(title,authors,year,edition,publisher,added) VALUES(?,?,?,?,?,?)", (
                        n["title"], json.dumps(n["authors"], ensure_ascii=False), n["year"], n["edition"], n["publisher"], time.time())).lastrowid
            self.db.execute("INSERT OR REPLACE INTO files VALUES(?,?,?,?,?,?,?)", (path, root, book, ext, size, mtime, fp))
            self.db.commit()
            self.rev += 1

    def _categories(self):
        paths = {}
        for r in self.q("SELECT book,path,root FROM files"):
            paths.setdefault(r["book"], []).append(os.path.relpath(r["path"], r["root"]))
        with self.lock:
            edited = {r["id"] for r in self.q("SELECT id,locked FROM books") if "cats" in json.loads(r["locked"])}
            self.db.executemany("UPDATE books SET cats=? WHERE id=?",
                                [(json.dumps(tags.categories(p), ensure_ascii=False), b) for b, p in paths.items() if b not in edited])
            self.db.commit()

    def retag(self):
        """Rebuild tags from stored data, so changes to topics.json reach every book."""
        with self.lock:
            for r in self.q("SELECT id,title,subtitle,description,cats,tags,locked,info,record FROM books WHERE stage>0"):
                if "tags" in json.loads(r["locked"]):
                    continue
                new = json.dumps(self._tags(r["title"], r["subtitle"], r["description"], json.loads(r["cats"]),
                                            json.loads(r["info"]), json.loads(r["record"])), ensure_ascii=False)
                if new != r["tags"]:
                    self.db.execute("UPDATE books SET tags=? WHERE id=?", (new, r["id"]))
            self.db.commit()
            self.rev += 1

    @staticmethod
    def _tags(title, subtitle, description, cats, info, rec):
        return tags.build([*(rec.get("subjects") or []), *(info.get("subjects") or [])],
                          f"{title} {subtitle} {(info.get('name') or {}).get('title', '')}", description, cats)

    # ------------------------------------------------------------ read files
    def read_files(self, workers=5):
        todo = []
        for r in self.q("SELECT id FROM books WHERE stage=0 AND id IN (SELECT book FROM files)"):
            fs = self.files(r["id"])
            fs.sort(key=lambda f: PREFER.index(f["ext"]) if f["ext"] in PREFER else 99)
            todo.append((r["id"], fs[0]["path"], fs[0]["ext"]))
        total, done = len(todo), 0
        self._set("Reading books", 0, total)
        solo = []

        def batch(items, pool, limit):
            nonlocal done
            futures = {pool.submit(extract.extract, p, e, self._cover(b)): (b, p, e) for b, p, e in items}
            finished, _ = wait(futures, timeout=limit)
            ok = True
            for fut, item in futures.items():
                try:
                    if fut not in finished:
                        raise TimeoutError
                    info = fut.result()
                except Exception:
                    ok = False
                    yield item, None
                    continue
                done += 1
                self.progress["done"] = done
                yield item, info

        pool, size = ProcessPoolExecutor(workers), workers * 4
        try:
            for i in range(0, total, size):
                if self.stop.is_set():
                    return
                broken = False
                for item, info in batch(todo[i:i + size], pool, 240):
                    if info is None:
                        solo.append(item)
                        broken = True
                    else:
                        self._store_info(item[0], info)
                if broken:
                    self._kill(pool)
                    pool = ProcessPoolExecutor(workers)
        finally:
            self._kill(pool)
        # Files that hung or crashed a worker, or shared one that did: one by one.
        for item in solo:
            if self.stop.is_set():
                return
            one = ProcessPoolExecutor(1)
            for (b, p, e), info in batch([item], one, 90):
                if info is None:
                    stem = os.path.splitext(os.path.basename(p))[0]
                    info = extract.extract(p, "", "")
                    info.update(stem=stem, error="The file could not be read (damaged or too slow).")
                self._store_info(b, info)
            self._kill(one)

    @staticmethod
    def _kill(pool):
        procs = list((getattr(pool, "_processes", None) or {}).values())
        pool.shutdown(wait=False, cancel_futures=True)
        for p in procs:
            p.terminate()

    def _cover(self, book):
        return os.path.join(self.covers, f"{book}.jpg")

    def _store_info(self, book, info):
        self._fill(book, info, None, "new", 1)

    def _fill(self, book, info, rec, status, stage):
        """Combine what the file says with a catalogue record, never touching edited fields."""
        with self.lock:
            b = self.get(book)
            if not b:
                return
            rec, n = rec or {}, info.get("name") or {}
            full = bool(rec.get("title"))
            new = dict(
                title=rec.get("title") or self._best_title(info), subtitle=rec.get("subtitle", ""),
                authors=rec.get("authors") or n.get("authors") or info.get("authors") or [],
                publisher=rec.get("publisher") or n.get("publisher") or info.get("publisher") or "",
                date=rec.get("date") or str(n.get("year") or info.get("year") or ""),
                year=rec.get("year") or n.get("year") or info.get("year"),
                edition=(rec.get("edition") or info.get("file_edition")) if status == "isbn" else (info.get("file_edition") or rec.get("edition") or ""),
                isbn=rec.get("isbn") or (info.get("isbns") or [""])[0],
                language=rec.get("language") or info.get("language") or "",
                description=rec.get("description") or info.get("description") or "")
            new["tags"] = self._tags(new["title"], new["subtitle"], new["description"], b["cats"], info, rec)
            new = {k: v for k, v in new.items() if k not in b["locked"]}
            cover = b["cover"]
            if stage == 1:
                cover = int(time.time()) if info.get("white") is not None and os.path.exists(self._cover(book)) else 0
            self.update(book, **new, info=info, record=rec, pages=info.get("pages"), cover=cover,
                        status="manual" if b["status"] == "manual" and status != "manual" else status,
                        source=rec.get("source", "") if full else "", stage=stage)

    @staticmethod
    def _best_title(info):
        name, meta = (info.get("name") or {}).get("title", ""), html.unescape(info.get("title", ""))
        # The file name is what the owner sees; metadata only wins when it completes it.
        if meta and len(meta) > len(name) and len(meta) < 160 and names.coverage(name, meta) >= 0.9:
            return meta
        return name or meta or info.get("stem", "?")

    # --------------------------------------------------------------- look up
    def look_up(self):
        ids = [r["id"] for r in self.q("SELECT id FROM books WHERE stage=1 AND status!='manual' AND id IN (SELECT book FROM files) ORDER BY id")]
        # Books with an ISBN go through quickly in batches; title searches need several requests each.
        ids.sort(key=lambda i: not self.get(i)["info"].get("isbns"))
        self._set("Looking books up online", 0, len(ids))
        failures, last, streak = 0, "", 0

        def one(book):
            nonlocal streak
            if self.stop.is_set() or streak >= 12:
                return "skip"
            info = self.get(book)["info"]
            info["name"] = names.parse(info["stem"])
            status, rec = online.identify(info, self.settings["google_key"])
            if self.get(book)["status"] == "manual":
                return "ok"
            self._fill(book, info, rec, status, 2)
            white = info.get("white")
            if rec and rec.get("cover") and (white is None or white > 0.6):
                self.fetch_cover(book, rec["cover"])
            self._merge(book)
            return "ok"

        def results(pool):
            for n in range(0, len(ids), 100):
                part = ids[n:n + 100]
                try:
                    online.prefetch([self.get(i)["info"] for i in part])
                except online.Offline:
                    pass        # each book then asks for itself, and reports the failure
                yield from as_completed([pool.submit(one, i) for i in part])

        with ThreadPoolExecutor(6) as pool:
            for fut in results(pool):
                self.progress["done"] += 1
                try:
                    if fut.result() == "ok":
                        streak = 0
                except online.Offline as e:
                    failures, last, streak = failures + 1, str(e), streak + 1
                except Exception as e:
                    failures, last = failures + 1, f"{type(e).__name__}: {e}"
        if failures:
            return [f"{failures} book(s) could not be looked up ({last}). They will be tried again at the next scan."]
        return []

    def fetch_cover(self, book, url):
        if not url.startswith("https://covers.openlibrary.org/b/id/"):
            return False
        try:
            data = online.fetch(url)
        except online.Offline:
            return False
        if data and extract.save_cover(data, self._cover(book)) is not None:
            self.update(book, cover=int(time.time() * 10))
            return True
        return False

    def _merge(self, book):
        """Join copies of the same edition (say a PDF and an EPUB) into one entry."""
        with self.lock:
            b = self.get(book)
            if b["status"] != "isbn" or not b["isbn"]:
                return
            for r in self.q("SELECT id,title FROM books WHERE isbn=? AND status IN ('isbn','manual') AND id!=? AND id IN (SELECT book FROM files)", b["isbn"], book):
                other = self.get(r["id"])
                a, c = b["info"]["name"]["title"], other["info"].get("name", {}).get("title", "")
                if min(names.coverage(a, c), names.coverage(c, a)) >= 0.5:
                    for k in PERSONAL & set(b["locked"]):      # keep what the user added to this copy
                        self.edit(r["id"], {k: list(dict.fromkeys(other[k] + b[k]))})
                    self.run("UPDATE files SET book=? WHERE book=?", r["id"], book)
                    self.run("DELETE FROM books WHERE id=?", book)
                    self._categories()
                    return

    # ------------------------------------------------------------ duplicates
    def duplicates(self):
        rows = [dict(r) for r in self.q("""SELECT f.*, b.title,b.authors,b.isbn,b.status,b.year,b.edition
                                           FROM files f JOIN books b ON b.id=f.book ORDER BY f.path""")]
        for r in rows:
            r["authors"] = json.loads(r["authors"])
        return duplicates.groups(rows)

    def delete_files(self, paths):
        self._can_delete()
        results = duplicates.delete(self.duplicates(), paths)
        for r in results:
            if r["ok"]:
                self.run("DELETE FROM files WHERE path=?", r["path"])
        self._categories()
        return results

    def _can_delete(self):
        # Online lookups do not touch the files, so deleting is fine meanwhile.
        if self.thread and self.thread.is_alive() and not self.progress["phase"].startswith("Looking"):
            raise ValueError("Your folders are being read. Wait until that is done or press Stop, then delete.")

    def delete_file(self, book, path):
        """Delete one file of a book, even its only copy: the interface warns about that first."""
        self._can_delete()
        f = next((f for f in self.files(book) if f["path"] == path), None)
        if not f or f["ext"] not in BOOK_EXT:
            raise ValueError("This file does not belong to this book, or cannot be deleted from here.")
        if not os.path.isfile(path):
            raise ValueError("This file cannot be found. Is the drive connected?")
        how = duplicates._remove(path)
        self.run("DELETE FROM files WHERE path=?", path)
        self._categories()
        return {"how": how, "left": len(self.files(book))}

    # ------------------------------------------------------------- user edits
    def edit(self, book, values):
        b = self.get(book)
        new = {k: v for k, v in values.items() if k in EDITABLE and v != b[k]}
        for k, v in new.items():
            want = list if k in ("authors", "tags", "cats") else (int, type(None)) if k == "year" else str
            if not isinstance(v, want) or (want is list and not all(isinstance(x, str) for x in v)):
                raise ValueError(f"Bad value for {k}")
            if k == "cats" and not v:
                raise ValueError("A book needs at least one subject.")
        if new:
            self.update(book, **new, locked=sorted(set(b["locked"]) | set(new)))

    def apply(self, book, rec):
        """The user picked the right catalogue record: it replaces everything but the user's own tags and subjects."""
        clean = online._record()
        for k, v in clean.items():
            if k in rec and (isinstance(rec[k], type(v)) or (k == "year" and isinstance(rec[k], int))):
                clean[k] = rec[k]
        b = self.get(book)
        self.update(book, locked=sorted(PERSONAL & set(b["locked"])))
        self._fill(book, b["info"], clean, "manual", 2)
        white = b["info"].get("white")
        if clean["cover"] and (white is None or white > 0.6):
            self.fetch_cover(book, clean["cover"])
