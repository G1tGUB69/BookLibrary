"""Find copies of the same book, and delete the ones the user ticked.

This is the only module that changes anything in the book folders; the details page deletes through it too.
"""
import ctypes
import hashlib
import os
import re

from .names import edition_in, fold, tokens

_VOLUME = re.compile(r"(?:vol(?:ume)?|tome|part(?:ie)?|book|livre|issue|chap(?:ter)?|no?|#|t)[\s._]*(\d{1,3}|[ivx]{1,5})(?![a-z0-9])", re.I)
_FOLDERS = (".images", ".audio")


def volume(stem):
    """What tells volumes of a series apart: "Vol 1" and "Vol 2" are never duplicates."""
    s = re.sub(r"\b(1[6-9]|20)\d\d\b", " ", fold(stem))
    marked = tuple(sorted({m.lower() for m in _VOLUME.findall(s)}))
    return marked or tuple(re.findall(r"(?<!\d)\d{1,2}$", s.strip()))


def groups(rows):
    """rows: dicts with book, path, ext, size, mtime, fp, title, authors, isbn, status, year, edition."""
    rows = [r for r in rows if r["ext"] not in _FOLDERS]
    parent = list(range(len(rows)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first = {}
    for i, r in enumerate(rows):
        vol = volume(os.path.splitext(os.path.basename(r["path"]))[0])
        keys = [("fp", r["fp"]), ("book", r["book"], vol)]
        if r["isbn"] and r["status"] in ("isbn", "manual"):
            keys.append(("isbn", r["isbn"], vol))
        words = tuple(tokens(r["title"]))
        who = tokens(r["authors"][0])[-1:] if r["authors"] else []
        if words and (who or len(words) >= 3):
            keys.append(("title", words, *who, vol))
        for k in keys:
            if k in first:
                parent[find(i)] = find(first[k])
            else:
                first[k] = i
    out = {}
    for i, r in enumerate(rows):
        out.setdefault(find(i), []).append(r)
    result = []
    for g in out.values():
        if len(g) > 1:
            same = {}
            for r in g:
                same.setdefault(r["fp"], len(same) + 1)
            editions = {edition_in(os.path.basename(r["path"]).replace("_", " ")) for r in g}
            distinct = {r["fp"]: r["ext"] for r in g}
            kind = ("same" if len(same) == 1 else "editions" if len(editions) > 1
                    else "formats" if len(set(distinct.values())) == len(distinct) else "versions")
            result.append({"title": g[0]["title"], "authors": g[0]["authors"], "kind": kind,
                           "files": [{**{k: r[k] for k in ("book", "path", "root", "ext", "size", "mtime", "year", "edition", "isbn", "title")},
                                      "same": same[r["fp"]]} for r in g]})
    result.sort(key=lambda g: (["same", "versions", "editions", "formats"].index(g["kind"]), fold(g["title"])))
    return result


def _sample(path):
    """Hash of five 64 KB samples spread over the file, plus its size."""
    size = os.path.getsize(path)
    h = hashlib.sha256(str(size).encode())
    with open(path, "rb") as f:
        for i in range(5):
            f.seek(max(0, (size - 65536) * i // 4))
            h.update(f.read(65536))
    return h.digest()


def _remote(path):
    drive = os.path.splitdrive(path)[0]
    return drive.startswith("\\\\") or ctypes.windll.kernel32.GetDriveTypeW(drive + "\\") != 3


def _remove(path):
    """Delete one file; returns 'bin' when it can be restored, else 'gone'."""
    if not _remote(path):
        class Op(ctypes.Structure):
            _fields_ = [("hwnd", ctypes.c_void_p), ("func", ctypes.c_uint), ("src", ctypes.c_wchar_p), ("dst", ctypes.c_wchar_p),
                        ("flags", ctypes.c_ushort), ("aborted", ctypes.c_int), ("map", ctypes.c_void_p), ("title", ctypes.c_wchar_p)]
        # FO_DELETE; FOF_ALLOWUNDO | NOCONFIRMATION | SILENT | NOERRORUI | WANTNUKEWARNING
        op = Op(None, 3, path + "\0", None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, 0, None, None)
        code = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
        if code or op.aborted or os.path.exists(path):
            raise OSError(f"Windows could not move it to the Recycle Bin (code {code})")
        return "bin"
    os.remove(path)
    # Synology and similar NAS keep deleted files in "#recycle" at the top of the share, when enabled.
    drive, rest = os.path.splitdrive(path)
    return "bin" if os.path.exists(os.path.join(drive + "\\", "#recycle", rest.lstrip("\\/"))) else "gone"


def delete(found, paths):
    """Delete *paths*, always leaving at least one readable copy in every group of *found*.

    Checks everything before touching the first file. Returns a result per path.
    """
    want = set(paths)
    where = {f["path"]: g for g in found for f in g["files"]}
    if not want or not all(isinstance(p, str) and p in where for p in want):
        raise ValueError("These files are no longer listed as duplicates. Open the list again.")
    for g in {id(where[p]): where[p] for p in want}.values():
        keep = [f for f in g["files"] if f["path"] not in want]
        if not any(os.path.isfile(f["path"]) for f in keep):
            raise ValueError(f"At least one copy of “{g['title']}” must stay. Nothing was deleted.")
    results = []
    for p in paths:
        g = where[p]
        me = next(f for f in g["files"] if f["path"] == p)
        try:
            twins = [f["path"] for f in g["files"] if f["same"] == me["same"] and f["path"] not in want and os.path.isfile(f["path"])]
            # Offered as an identical copy: make sure the contents really agree first.
            if twins and _sample(p) != _sample(twins[0]):
                raise OSError("its contents differ from the copy being kept, so it was left alone")
            results.append({"path": p, "ok": True, "how": _remove(p)})
        except OSError as e:
            results.append({"path": p, "ok": False, "error": str(e)})
    return results
