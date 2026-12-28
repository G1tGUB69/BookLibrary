"""Read what a book file says about itself: metadata, first/last pages, cover.

Runs in worker processes (MuPDF is not thread safe, and a broken file must not
take the app down). Files are only ever opened for reading.
"""
import html
import io
import os
import posixpath
import re
import struct
import subprocess
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile

from . import isbn, names

IMAGES = (".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp")
AUDIO = (".mp3", ".m4a", ".m4b", ".ogg", ".flac")
_BAD_TITLE = re.compile(r"^(microsoft word|untitled|unknown|sans titre|title|document\d*|layout \d|.*\.(?:docx?|indd|pdf|qxd|qxp|p65|tex|dvi)$|\W*\d*\W*$)", re.I)
MAX_COVER = 40_000_000


def natural(s):
    return [int(x) if x.isdigit() else x.lower() for x in re.split(r"(\d+)", s)]


def save_cover(data, dest):
    """Write *data* as a JPEG thumbnail. Returns the share of near-white pixels, or None."""
    from PIL import Image
    try:
        im = Image.open(io.BytesIO(data) if isinstance(data, bytes) else data)
        im.draft("RGB", (900, 1200))
        im = im.convert("RGB")
        if im.width < 60 or im.height < 60:
            return None
        im.thumbnail((480, 720))
        tmp = f"{dest}.{os.getpid()}.tmp"
        im.save(tmp, "JPEG", quality=84)
        os.replace(tmp, dest)
        grey = im.convert("L").resize((40, 60)).histogram()
        return sum(grey[235:]) / 2400
    except Exception:
        return None


def clean_title(t):
    t = re.sub(r"\s+", " ", html.unescape(t or "").replace("\x00", "")).strip()
    return "" if len(t) < 3 or _BAD_TITLE.match(t) else t


def _pdf(path, out, dest):
    import pymupdf
    pymupdf.TOOLS.mupdf_display_errors(False)
    with pymupdf.open(path) as doc:
        if doc.needs_pass:
            return
        md = doc.metadata or {}
        out["title"] = clean_title(md.get("title"))
        out["authors"] = names.people(md.get("author") or "") if names.looks_like_people(md.get("author") or "") else []
        out["subjects"] = [k.strip() for k in re.split(r"[,;]", md.get("keywords") or "") if k.strip()][:15]
        n = out["pages"] = doc.page_count
        text = []
        for i in [*range(min(12, n)), *range(max(12, n - 3), n)]:
            try:
                text.append(doc[i].get_text())
            except Exception:
                pass
        out["text"] = "\n".join(text)
        if n:
            page = doc[0]
            zoom = 720 / max(page.rect.height, page.rect.width, 1)
            pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
            out["white"] = save_cover(pix.tobytes("png"), dest)


def _local(tag):
    return tag.rsplit("}", 1)[-1].lower() if isinstance(tag, str) else ""


def _strip_html(b):
    s = b.decode("utf-8", "replace")
    s = re.sub(r"(?is)<(script|style|head).*?</\1>", " ", s)
    return html.unescape(re.sub(r"<[^>]+>", " ", s))


def _epub(path, out, dest):
    with zipfile.ZipFile(path) as z:
        have = {n.lower(): n for n in z.namelist()}

        def read(name, limit=MAX_COVER):
            real = have.get(urllib.parse.unquote(name).lower())
            if not real or z.getinfo(real).file_size > limit:
                return b""
            return z.read(real)

        opf = next((e.get("full-path") for e in ET.fromstring(read("META-INF/container.xml")).iter()
                    if _local(e.tag) == "rootfile"), None)
        root = ET.fromstring(read(opf))
        base = posixpath.dirname(opf)
        items, spine, cover_id, ids = {}, [], None, []
        dc = {}
        for e in root.iter():
            t = _local(e.tag)
            if t == "item":
                items[e.get("id")] = (posixpath.normpath(posixpath.join(base, e.get("href") or "")),
                                      e.get("media-type") or "", e.get("properties") or "")
            elif t == "itemref":
                spine.append(e.get("idref"))
            elif t == "meta" and (e.get("name") or "").lower() == "cover":
                cover_id = e.get("content")
            elif e.text and e.text.strip():
                dc.setdefault(t, []).append(e.text.strip())
        out["title"] = clean_title((dc.get("title") or [""])[0])
        for a in dc.get("creator", []):
            out["authors"] += [p for p in names.people(a.replace("|", ",")) if p not in out["authors"]]
        out["publisher"] = (dc.get("publisher") or [""])[0]
        y = re.search(r"(1[6-9]|20)\d\d", " ".join(dc.get("date", [])))
        out["year"] = int(y.group()) if y else None
        out["language"] = (dc.get("language") or [""])[0][:2].lower()
        out["subjects"] = [p.strip() for s in dc.get("subject", []) for p in re.split(r"[;,/]", s) if p.strip()][:20]
        out["description"] = re.sub(r"\s+", " ", _strip_html(" ".join(dc.get("description", [])).encode())).strip()[:3000]
        for i in dc.get("identifier", []) + dc.get("source", []):
            ids += isbn.find(i, need_label=False)
        out["meta_isbns"] = ids
        docs = [items[i][0] for i in spine if i in items]
        text = [_strip_html(read(d, 3_000_000)) for d in dict.fromkeys(docs[:8] + docs[-3:])]
        out["text"] = "\n".join(x if len(x) < 40000 else x[:15000] + "\n" + x[-15000:] for x in text)

        pics = [v for v in items.values() if v[1].startswith("image/") and "svg" not in v[1]]
        cand = [v[0] for v in pics if "cover-image" in v[2]]
        if cover_id in items:
            cand.append(items[cover_id][0])
        if docs:
            m = re.search(rb'(?:src|xlink:href)\s*=\s*["\']([^"\']+\.(?:jpe?g|png|gif|webp))', read(docs[0], 3_000_000), re.I)
            if m:
                cand.append(posixpath.normpath(posixpath.join(posixpath.dirname(docs[0]), m.group(1).decode("utf-8", "replace"))))
        cand += [v[0] for v in pics if re.search(r"cover|couv", v[0], re.I)]
        for c in cand:
            white = save_cover(read(c), dest)
            if white is not None:
                out["white"] = 0.0
                break


def _mobi(path, out, dest):
    with open(path, "rb") as f:
        head = f.read(78)
        count = struct.unpack(">H", head[76:78])[0]
        table = f.read(8 * count)
        offs = [struct.unpack(">I", table[i * 8:i * 8 + 4])[0] for i in range(count)]

        def rec(i):
            f.seek(offs[i])
            return f.read(min((offs[i + 1] if i + 1 < count else os.path.getsize(path)) - offs[i], MAX_COVER))

        r0 = rec(0)
        if r0[16:20] != b"MOBI":
            return
        hlen = struct.unpack(">I", r0[20:24])[0]
        enc = "utf-8" if struct.unpack(">I", r0[28:32])[0] == 65001 else "cp1252"
        first_img = struct.unpack(">I", r0[108:112])[0]
        no, nl = struct.unpack(">II", r0[84:92])
        out["title"] = clean_title(r0[no:no + nl].decode(enc, "replace"))
        p = 16 + hlen
        if r0[p:p + 4] != b"EXTH":
            return
        n = struct.unpack(">I", r0[p + 8:p + 12])[0]
        p += 12
        cover = None
        for _ in range(n):
            kind, size = struct.unpack(">II", r0[p:p + 8])
            raw = r0[p + 8:p + size]
            p += max(size, 8)
            val = raw.decode(enc, "replace").strip()
            if kind == 100:
                out["authors"] += names.people(val)
            elif kind == 101:
                out["publisher"] = val
            elif kind == 103:
                out["description"] = re.sub(r"\s+", " ", _strip_html(val.encode())).strip()[:3000]
            elif kind == 104:
                out["meta_isbns"] = isbn.find(val, need_label=False)
            elif kind == 105:
                out["subjects"].append(val)
            elif kind == 106 and re.search(r"(1[6-9]|20)\d\d", val):
                out["year"] = int(re.search(r"(1[6-9]|20)\d\d", val).group())
            elif kind == 503:
                out["title"] = clean_title(val) or out["title"]
            elif kind == 524:
                out["language"] = val[:2].lower()
            elif kind == 201 and len(raw) == 4:
                cover = struct.unpack(">I", raw)[0]
        if cover is not None and cover != 0xFFFFFFFF and first_img + cover < count:
            if save_cover(rec(first_img + cover), dest) is not None:
                out["white"] = 0.0


def _docx(path, out, dest):
    with zipfile.ZipFile(path) as z:
        if "docProps/core.xml" in z.namelist():
            for e in ET.fromstring(z.read("docProps/core.xml")).iter():
                if _local(e.tag) == "title":
                    out["title"] = clean_title(e.text)
                elif _local(e.tag) == "creator" and names.looks_like_people(e.text or ""):
                    out["authors"] = names.people(e.text)


def _comic(path, out, dest):
    with open(path, "rb") as f:
        magic = f.read(4)
    if magic[:2] == b"PK":
        with zipfile.ZipFile(path) as z:
            pics = sorted((n for n in z.namelist() if n.lower().endswith(IMAGES)), key=natural)
            out["pages"] = len(pics)
            if pics and save_cover(z.read(pics[0]), dest) is not None:
                out["white"] = 0.0
        return
    # Windows ships bsdtar, which reads RAR archives.
    tar = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"), "System32", "tar.exe")
    opts = dict(capture_output=True, timeout=60, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    listing = subprocess.run([tar, "-tf", path], **opts).stdout.decode("utf-8", "replace").splitlines()
    pics = sorted((n for n in listing if n.lower().endswith(IMAGES)), key=natural)
    out["pages"] = len(pics)
    if pics:
        pattern = re.sub(r"([\[\]*?\\])", r"\\\1", pics[0])
        data = subprocess.run([tar, "-xOf", path, pattern], **opts).stdout
        if data and save_cover(data, dest) is not None:
            out["white"] = 0.0


def _folder(path, out, dest):
    files = sorted(os.listdir(path), key=natural)
    pics = [f for f in files if f.lower().endswith(IMAGES)]
    out["pages"] = len(pics)
    pics.sort(key=lambda f: not re.search(r"cover|couv|front|folder", f, re.I))
    if pics and save_cover(os.path.join(path, pics[0]), dest) is not None:
        out["white"] = 0.0


_READERS = {".pdf": _pdf, ".epub": _epub, ".mobi": _mobi, ".azw": _mobi, ".azw3": _mobi, ".docx": _docx,
            ".cbr": _comic, ".cbz": _comic, ".images": _folder, ".audio": _folder}


def extract(path, ext, dest):
    """Everything known offline about one file. Never raises."""
    out = dict(title="", authors=[], publisher="", year=None, language="", subjects=[], description="",
               meta_isbns=[], text="", pages=None, white=None, error="")
    try:
        if ext in _READERS:
            _READERS[ext](path, out, dest)
    except Exception as e:
        out["error"] = f"{type(e).__name__}: {e}"[:200]
    base = os.path.basename(path)
    stem = base if ext in (".images", ".audio") else os.path.splitext(base)[0]
    text = out.pop("text")
    found = isbn.find(stem, need_label=False) + out["meta_isbns"] + isbn.find(text)
    out["isbns"] = list(dict.fromkeys(found))[:12]
    out["name"] = names.parse(stem)
    out["stem"] = stem
    out["head"] = re.sub(r"\s+", " ", text)[:6000]
    out["language"] = out["language"] or guess_language(text)
    out["file_edition"] = out["name"]["edition"] or names.edition_in(text[:12000])
    return out


def guess_language(text):
    w = re.findall(r"[a-zà-ÿ]+", text.lower())[:6000]
    if len(w) < 60:
        return ""
    sets = {"en": {"the", "and", "of", "is", "that", "with", "this"}, "fr": {"le", "les", "et", "des", "est", "une", "dans", "du"},
            "es": {"el", "los", "y", "las", "una", "con", "del", "por"}, "de": {"der", "die", "und", "das", "ist", "nicht", "mit"}}
    score = {k: sum(x in v for x in w) for k, v in sets.items()}
    best = max(score, key=score.get)
    return best if score[best] > len(w) * 0.05 else ""
