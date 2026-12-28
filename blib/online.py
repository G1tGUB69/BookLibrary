"""Look books up in Open Library, the BnF catalogue and (with a key) Google Books."""
import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

from . import isbn, names
from .names import coverage, fold, tokens

AGENT = "BookLibrary/1.0 (personal book catalogue)"
_LANG = {"eng": "en", "fre": "fr", "fra": "fr", "spa": "es", "ger": "de", "deu": "de", "ita": "it", "jpn": "ja", "por": "pt"}


class Offline(Exception):
    """The service could not be reached; the book should be tried again later."""


class _Limiter:
    def __init__(self, gap):
        self.gap, self.next, self.lock = gap, 0.0, threading.Lock()

    def wait(self):
        with self.lock:
            now = time.monotonic()
            at = max(now, self.next)
            self.next = at + self.gap
        time.sleep(max(0, at - now))


_limits = {"openlibrary.org": _Limiter(1.0), "catalogue.bnf.fr": _Limiter(0.5), "www.googleapis.com": _Limiter(0.7),
           "covers.openlibrary.org": _Limiter(0.4)}


def fetch(url, tries=3):
    """GET *url*; bytes, None for 'not there', Offline when the service keeps failing."""
    host = urllib.parse.urlsplit(url).hostname
    last = ""
    for n in range(tries):
        _limits[host].wait()
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read(12_000_000)
        except urllib.error.HTTPError as e:
            if e.code in (400, 404):
                return None
            last = f"HTTP {e.code}"
            if e.code in (401, 403):
                break
        except OSError as e:
            last = str(e)
        if n < tries - 1:
            time.sleep(3 * (n + 1))
    raise Offline(f"{host}: {last}")


def _json(url):
    data = fetch(url)
    try:
        return json.loads(data) if data else {}
    except ValueError:
        return {}


def _year(s):
    m = re.search(r"(1[5-9]|20)\d\d", s or "")
    return int(m.group()) if m else None


def _broken(r):
    return bool(re.search("\ufffd|\u00ef\u00bf\u00bd|\u00c3[\u0080-\u00bf]", r["title"] + "".join(r["authors"])))


def _record(**kw):
    r = dict(title="", subtitle="", authors=[], publisher="", date="", year=None, edition="", isbn="",
             language="", subjects=[], description="", cover="", source="")
    r.update(kw)
    r["authors"] = [a for a in r["authors"] if not re.match(r"que sais[- ]je", fold(a))]
    return r


# ---------------------------------------------------------------- Open Library
_ready = {}     # ISBN -> list of records, filled by prefetch()


def is_french(info):
    return info.get("language") == "fr" or any(i.startswith("9782") for i in info.get("isbns", []))


def prefetch(infos):
    """Ask Open Library about the ISBNs of many books at once, instead of one request per book."""
    _ready.clear()
    ids = list(dict.fromkeys(i for x in infos if not is_french(x) for i in x.get("isbns", [])))
    for n in range(0, len(ids), 50):
        part = ids[n:n + 50]
        got = _ol_isbns(part)
        for i in part:
            _ready[i] = [r for r in got if r["isbn"] == i]


def ol_by_isbn(isbns):
    out = [dict(r) for i in isbns for r in _ready.get(i, [])]
    missing = [i for i in isbns if i not in _ready]
    return out + (_ol_isbns(missing) if missing else [])


def _ol_isbns(isbns):
    q = urllib.parse.urlencode({"bibkeys": ",".join("ISBN:" + i for i in isbns), "jscmd": "details", "format": "json"})
    data = _json("https://openlibrary.org/api/books?" + q)
    out = []
    for i in isbns:
        d = (data.get("ISBN:" + i) or {}).get("details")
        if not d or not d.get("title"):
            continue
        desc = d.get("description") or ""
        covers = [c for c in d.get("covers") or [] if isinstance(c, int) and c > 0]
        lang = [(x.get("key") or "").rsplit("/", 1)[-1] for x in d.get("languages") or []]
        out.append(_record(
            title=d["title"], subtitle=d.get("subtitle") or "",
            authors=[a["name"] for a in d.get("authors") or [] if a.get("name")],
            publisher=(d.get("publishers") or [""])[0], date=d.get("publish_date") or "", year=_year(d.get("publish_date")),
            edition=d.get("edition_name") or "", isbn=i, language=_LANG.get(lang[0], "") if lang else "",
            subjects=list(d.get("subjects") or []), description=desc.get("value", "") if isinstance(desc, dict) else desc,
            cover=f"https://covers.openlibrary.org/b/id/{covers[0]}-L.jpg" if covers else "", source="Open Library"))
    return out


_FIELDS = ("title,subtitle,author_name,first_publish_year,subject,cover_i,language,editions,editions.title,editions.subtitle,"
           "editions.isbn,editions.publisher,editions.publish_date,editions.cover_i,editions.language")


def ol_search(limit=6, **params):
    data = _json("https://openlibrary.org/search.json?" + urllib.parse.urlencode(
        {**params, "limit": limit, "fields": _FIELDS}))
    out = []
    for w in data.get("docs") or []:
        e = ((w.get("editions") or {}).get("docs") or [{}])[0]
        date = (e.get("publish_date") or [""])[0]
        ids = [x for x in (isbn.to13(i) for i in e.get("isbn") or []) if x]
        cover = e.get("cover_i") or w.get("cover_i")
        lang = e.get("language") or w.get("language") or []
        out.append(_record(
            title=e.get("title") or w.get("title") or "", subtitle=e.get("subtitle") or "",
            authors=list(dict.fromkeys(w.get("author_name") or []))[:6],
            publisher=(e.get("publisher") or [""])[0], date=date or str(w.get("first_publish_year") or ""),
            year=_year(date) or w.get("first_publish_year"), isbn=ids[0] if ids else "",
            language=_LANG.get(lang[0], "") if len(lang) == 1 else "", subjects=(w.get("subject") or [])[:40],
            cover=f"https://covers.openlibrary.org/b/id/{cover}-L.jpg" if cover else "", source="Open Library"))
    return out


# ------------------------------------------------------------------------ BnF
def bnf_query(cql, limit=5):
    data = fetch("https://catalogue.bnf.fr/api/SRU?" + urllib.parse.urlencode(
        {"version": "1.2", "operation": "searchRetrieve", "query": cql, "recordSchema": "unimarcxchange",
         "maximumRecords": limit}))
    return parse_bnf(data) if data else []


def parse_bnf(data):
    try:
        root = ET.fromstring(data)
    except ET.ParseError:
        return []
    out = []
    for rec in root.iter():
        if not (rec.tag.endswith("}record") and any(c.tag.endswith("}datafield") for c in rec)):
            continue
        f = {}
        for df in rec:
            if df.tag.endswith("}datafield"):
                f.setdefault(df.get("tag"), []).append(
                    [(s.get("code"), re.sub(r"[\x80-\x9f]", "", (s.text or "")).strip()) for s in df])

        def sub(tag, code, first=True):
            v = [t for row in f.get(tag, []) for c, t in row if c == code and t]
            return (v[0] if v else "") if first else v

        authors = []
        for tag in ("700", "701"):
            for row in f.get(tag, []):
                d = dict(reversed(row))
                n = f"{d.get('b', '')} {d.get('a', '')}".strip()
                if n and n not in authors:
                    authors.append(n)
        subjects = []
        for tag in ("606", "610"):
            for row in f.get(tag, []):
                subjects += [t for c, t in row if c in "ax" and t]
        ids = [isbn.to13(x) for x in sub("010", "a", False)]
        date = sub("210", "d") or sub("214", "d") or sub("219", "d")
        date = re.sub(r"^(?:DL|impr\.|cop\.|C|©|P)\s*", "", date.strip("[]() "))
        if sub("200", "a"):
            out.append(_record(
                title=sub("200", "a"), subtitle=sub("200", "e"), authors=authors,
                publisher=sub("210", "c") or sub("214", "c") or sub("219", "c"), date=date, year=_year(date),
                edition=sub("205", "a"), isbn=next((i for i in ids if i), ""), language=_LANG.get(sub("101", "a"), ""),
                subjects=list(dict.fromkeys(subjects)), description=sub("330", "a"), source="BnF"))
    return out


# --------------------------------------------------------------- Google Books
def google(q, key, limit=5):
    if not key:
        return []
    data = _json("https://www.googleapis.com/books/v1/volumes?" + urllib.parse.urlencode(
        {"q": q, "maxResults": limit, "key": key}))
    out = []
    for it in data.get("items") or []:
        v = it.get("volumeInfo") or {}
        ids = [isbn.to13(x.get("identifier")) for x in v.get("industryIdentifiers") or []]
        out.append(_record(
            title=v.get("title") or "", subtitle=v.get("subtitle") or "", authors=v.get("authors") or [],
            publisher=v.get("publisher") or "", date=v.get("publishedDate") or "", year=_year(v.get("publishedDate")),
            isbn=next((i for i in ids if i), ""), language=(v.get("language") or "")[:2],
            subjects=[p.strip() for c in v.get("categories") or [] for p in c.split("/")],
            description=v.get("description") or "", source="Google Books"))
    return out


# ------------------------------------------------------------------- matching
def title_score(rec, titles):
    """How well a record's title fits any of our guesses (0..1), both directions."""
    main = re.split(r"\s*[:;(]\s*", rec["title"])[0]
    full = f"{rec['title']} {rec['subtitle']}"
    best = 0.0
    for t in titles:
        if not tokens(t):
            continue
        # Every word of the catalogue's main title should be in ours, and ours in the full title.
        best = max(best, min(coverage(main, t), coverage(t, full)),
                   min(coverage(main, t), coverage(re.split(r"\s+-\s+|\s*:\s*", t)[0], full)) - 0.1)
    return max(best, 0.0)


def _glued(rec, stem):
    """"medievallego.pdf" names the book "Medieval LEGO"."""
    t = "".join(tokens(rec["title"]))
    return len(t) >= 8 and t in "".join(tokens(stem))


def author_score(rec, text):
    """1 if a surname of the record is in *text*, 0 if none is, 0.5 when unknown."""
    if not rec["authors"]:
        return 0.5
    have = set(tokens(text, True))
    for a in rec["authors"]:
        a = re.sub(r"\([^)]*\)", "", a)
        last = [t for t in tokens(a.split(",")[0] if "," in a else a) if len(t) > 1]
        if last and (last[-1] in have):
            return 1.0
    return 0.0


def _guesses(info):
    return [t for t in dict.fromkeys([info["name"]["title"], info["title"], info["stem"]]) if t]


def _known_authors(info):
    return info["name"]["authors"] or info["authors"]


def lookup_isbn(ids, key="", french=False):
    recs = []
    for i in ids[:4]:
        if french or i.startswith(("9782", "97910")):
            recs += bnf_query(f'bib.isbn adj "{i}"', 1)
    if not recs:
        recs = ol_by_isbn(ids)
    if not recs and key:
        for i in ids[:3]:
            recs += google("isbn:" + i, key, 1)
    return recs


def _words(s, most):
    # Without "a", "the", "le"...: catalogues often leave them out of titles.
    return " ".join((tokens(s) or tokens(s, True))[:most]).replace("cpp", "c++").replace("csharp", "c#")


def _cql(s):
    return _words(s, 10)


def search(title, author="", key="", french=False):
    """Candidates for a title, best sources first."""
    short = re.split(r"\s+-\s+|\s*:\s*", title)[0]
    out = []
    variants = [title] + ([short] if short != title and len(tokens(short)) >= 2 else [])
    surname = (tokens(author) or [""])[-1]
    if french:
        for t in variants:
            q = f'bib.title all "{_cql(t)}"' + (f' and bib.author all "{surname}"' if surname else "")
            out += bnf_query(q + ' and bib.doctype any "a"')
            if out:
                break
    for t in variants:
        if len(out) >= 3 and french:
            break
        p = {"title": _words(t, 12)}
        if surname:
            p["author"] = surname
        got = ol_search(**p)
        out += got
        if got:
            break
    if key and not out:
        out += google(f"intitle:{short}" + (f" inauthor:{surname}" if surname else ""), key)
    return out


def identify(info, key=""):
    """Return (status, record or None).

    isbn  : ISBN read in the file, and the catalogue's title agrees with the file
    title : found by title and author (the edition may differ)
    check : ISBN read in the file, but it is unknown or belongs to another title, and no title match
    none  : nothing convincing
    """
    guesses, everything = _guesses(info), f"{info['stem']} {' '.join(info['authors'])}"
    ids = info["isbns"]
    french = is_french(info)
    doubtful = None
    if ids:
        recs = lookup_isbn(ids, key, french)
        scored = []
        for r in recs:
            t = title_score(r, guesses)
            a = author_score(r, everything)
            in_text = coverage(r["title"], info["head"]) if len(tokens(r["title"])) > 1 else 0
            # The BnF describes French editions better; some Open Library records have broken accents.
            bonus = (0.1 if french and r["source"] == "BnF" else 0) - (0.3 if _broken(r) else 0)
            scored.append((t + 0.3 * a + bonus, t, a, in_text, -ids.index(r["isbn"]) if r["isbn"] in ids else -99, r))
        scored.sort(key=lambda x: (round(x[0], 2), x[4]), reverse=True)
        if scored:
            _, t, a, in_text, _, best = scored[0]
            if _glued(best, info["stem"]) or t >= 0.6 or (t >= 0.34 and a == 1) or (in_text >= 0.99 and a == 1):
                return "isbn", _merge(best, [s[5] for s in scored if s[5]["isbn"] == best["isbn"]])
            doubtful = best
    title, who = info["name"]["title"], (_known_authors(info) or [""])[0]
    tried = []
    for t in dict.fromkeys([title, info["title"]]):
        # A one-word title without an author matches far too many books.
        if not t or not tokens(t) or (len(tokens(t)) < 2 and not who):
            continue
        cands = search(t, who, key, french)
        if not cands and who and len(tokens(t)) >= 3:
            cands = search(t, "", key, french)
        tried += cands
        if cands:
            break
    segments = []
    if not any(title_score(r, guesses) >= 0.8 and author_score(r, everything) for r in tried):
        # "Author - Title" and "Title - Author" look alike: search all the words and let the authors decide.
        words = tokens(re.sub(r"[(\[].*?[)\]]", " ", info["stem"]))
        if len(words) >= 3:
            segments = [x for x in re.split(r"\s+-\s+|\s+by\s+|_ ", info["stem"]) if len(tokens(x)) >= 2]
            tried += ol_search(q=" ".join(words[:9]))
    good = []
    # A short title without an author is accepted only when it can mean one book.
    exact = {tuple(tokens(" ".join(r["authors"][:1]))[-1:]) for r in tried if title_score(r, guesses) >= 0.95}
    for r in tried:
        t, a = title_score(r, guesses), author_score(r, everything + " " + info["head"][:3000])
        if t < 0.8 and a == 1 and author_score(r, info["stem"]) == 1:
            t = max(t, title_score(r, segments))
        distinct = len(tokens(title)) >= 4 or (len(tokens(title)) == 3 and len(exact) == 1)
        if t >= 0.8 and (a == 1 or (a != 0 and distinct) or (distinct and not who and t >= 0.95)):
            want = info["name"]["year"]
            near = 0 if not want or not r["year"] else (0.2 if want == r["year"] else -min(abs(want - r["year"]), 20) / 100)
            good.append((t + 0.3 * a + near + (0.05 if r["isbn"] else 0) + (0.05 if r["cover"] else 0), r))
    if good:
        best = max(good, key=lambda x: x[0])[1]
        if ids and not doubtful:
            # The catalogues do not know the file's own ISBN: keep it, and use the match for the rest.
            best = {**best, "isbn": ids[0]}
        return "title", best
    if ids:
        return "check", ({**_record(isbn=doubtful["isbn"]), "suggest": doubtful} if doubtful else _record(isbn=ids[0]))
    return "none", None


def _merge(best, others):
    r = dict(best)
    for o in others:
        for k, v in o.items():
            if not r.get(k) and v:
                r[k] = v
        if o is not best:
            r["subjects"] = list(dict.fromkeys(r["subjects"] + o["subjects"]))
    return r


def candidates(text, key=""):
    """For the 'find the right book' dialog: an ISBN, or free words."""
    n = isbn.to13(text) if re.fullmatch(r"[\dXx\s\-.]{10,20}", text.strip()) else None
    if n:
        return lookup_isbn([n], key, True)
    out, errors = [], []
    for f in (lambda: ol_search(limit=8, q=text), lambda: bnf_query(f'bib.anywhere all "{_cql(text)}" and bib.doctype any "a"', 6),
              lambda: google(text, key, 6)):
        try:
            out += f()
        except Offline as e:
            errors.append(str(e))
    if not out and errors:
        raise Offline("; ".join(errors))
    return out
