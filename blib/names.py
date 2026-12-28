"""Read title, authors, publisher, year and edition from a file name."""
import re
import unicodedata

_JUNK = re.compile(
    r"\(?\s*(?:z-lib(?:rary)?(?:\.\w+)?|z-library|libgen\.\w+|1lib\.\w+|b-ok\.\w+)\s*\)?|"
    r"\[(?:team [^\]]*|tpb|pdf|epub)\]|\((?:digital|the magicians-empire|ebook|epub|pdf|bbs|retail)\)|\bBBS\b|\bmantesh\b|\bthdlc\b|"
    r"[-_ ]+(?:pdf|jpe?g|epub)$", re.I)
_YEAR = re.compile(r"(?<!\d)(1[6-9]\d\d|20[0-4]\d)(?!\d)")
_EDITION = re.compile(
    r"[\[(]?\b(\d{1,2})\s?(?:st|nd|rd|th|e|[èe]me|[èe]re)\.?\s*(?:ed(?:ition|\.)?|[ée]d(?:ition|\.)?)(?![a-z])\.?[\])]?|"
    r"\b(first|second|third|fourth|fifth|sixth|seventh|revised)\s+edition\b", re.I)
_WORDS = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7}
# Words that show a segment is part of a title, not a person.
_NOT_NAME = set("""the a an of and for in on to with from your you how what why game games design designer level art arts
artbook book books guide theory practice concept volume vol manual handbook introduction intro advanced history video
development programming review documentation document doc part chapter slides edition complete official creation universe
method making learn le la les l un une des du et en pour dans sur jeu jeux histoire guide livre cours introduction
magazine world story stories studio press collection digest series reverse souls war""".split())
STOP = set("the a an of and for in on to with from by le la les l un une des du de d et en pour dans sur au aux is".split())


def fold(s):
    s = unicodedata.normalize("NFKD", s or "")
    return "".join(c for c in s if not unicodedata.combining(c)).lower()


def tokens(s, keep_stop=False):
    s = re.sub(r"\b([cf])\s?#", r"\1sharp ", re.sub(r"\bc\+\+", "cpp ", s or "", flags=re.I), flags=re.I)
    t = re.findall(r"[a-z0-9]+", re.sub(r"(?<=\d),(?=\d{3})", "", fold(s).replace("'s", "s").replace("\u2019s", "s")))
    return [x for x in t if keep_stop or x not in STOP]


def looks_like_people(seg):
    """True when every comma/&-separated part looks like a personal name."""
    parts = [p.strip() for p in re.split(r",|&|;|\band\b|\bet\b", seg) if p.strip()]
    if not parts or len(seg) > 160:
        return False
    if len(parts) == 2 and all(re.fullmatch(r"[A-ZÀ-Þ][\w'’\-]+(?: [A-Z]\.?)?", p) for p in parts):
        return not any(fold(p) in _NOT_NAME for p in parts)      # "Kremers, Rudolf"
    for p in parts:
        words = p.split()
        if not 2 <= len(words) <= 5:
            return False
        if any(fold(w).strip(".") in _NOT_NAME for w in words if len(w) > 2 or fold(w) in ("of", "to", "in")):
            return False
        if not (words[0][0].isupper() and words[-1][0].isupper()) or any(c.isdigit() for c in p):
            return False
    return True


def people(seg):
    seg = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", seg)
    parts = [re.sub(r"\s+", " ", p).strip(" .-") for p in re.split(r",|&|;|\band\b|\bet\b", seg)]
    parts = [p for p in parts if p]
    if len(parts) == 2 and all(" " not in p for p in parts):
        return [f"{parts[1]} {parts[0]}"]
    out = []
    for p in parts:
        if p not in out:
            out.append(p)
    return out


def edition_in(text):
    m = _EDITION.search(text or "")
    if not m:
        return ""
    if m.group(1):
        return m.group(1)
    word = m.group(2).lower()
    return str(_WORDS.get(word, word))


def parse(stem):
    """Return dict(title, authors, publisher, year, edition) guessed from a file name."""
    s = stem
    if " " not in s and s.count("-") + s.count("_") + s.count(".") >= 2:
        s = re.sub(r"[-_.]+", " ", s)
    s = re.sub(r"[. ]?eBook-EEn\b", "", s)
    if len(re.findall(r"\w\.(?=\w{2})", s)) >= 3:      # "The.Nature.of.Design - D. Orr"
        s = re.sub(r"(?<=\w)\.(?=\w)", " ", s)
    s = re.sub(r"_ ", ": ", s).replace("_", " ")
    r = dict(title="", authors=[], publisher="", year=None, edition=edition_in(s))
    s = _EDITION.sub(" ", s)
    for _ in range(2):
        s = _JUNK.sub(" ", s).strip()

    s = re.sub(r"\bet al\b\.?", "", s, flags=re.I)
    # "[eBookBB.com] Title", "(Series, 6) Title"
    lead = re.match(r"(?:\[[^\]]*\]|\([^)]*\))\s*(?=\S{2})", s)
    if lead:
        s = s[lead.end():]
    libgen = False
    for m in re.finditer(r"[(\[]([^()\[\]]*)[)\]]", s):
        inner = m.group(1).strip()
        y = _YEAR.search(inner)
        rest = _YEAR.sub("", inner).strip(" ,;-")
        if y:
            r["year"] = int(y.group(1))
            if rest and len(rest) < 60 and "," in inner:
                r["publisher"] = rest
                libgen = True
            s = s.replace(m.group(0), " ")
        elif looks_like_people(inner):
            r["authors"] = r["authors"] or people(inner)
            s = s.replace(m.group(0), " ")
    s = re.sub(r"\(\s*\)|\[\s*\]", " ", s)
    s = re.sub(r"\s+", " ", s).strip(" -,")

    segs = [x.strip(" -,") for x in re.split(r"\s+--?\s+|\s+[–—]\s+", s)]
    segs = [x for x in segs if x]
    if segs and re.fullmatch(r"que sais[- ]je ?\??", fold(segs[0])):
        r["publisher"] = r["publisher"] or "Presses universitaires de France"
        segs = segs[1:]
        if len(segs) > 1:
            # This collection writes "Last First, Last First".
            r["authors"] = [_swap(p) for p in segs.pop().split(",") if p.strip()]
    elif len(segs) > 1 and fold(segs[0]) == "artbook":
        pass                                        # "Artbook - Deus Ex": a game, not a person
    elif len(segs) > 1:
        if re.fullmatch(r"(1[6-9]|20)\d\d", segs[-1]):
            r["year"] = r["year"] or int(segs.pop())
        if len(segs) > 1 and looks_like_people(segs[-1]):
            r["authors"] = people(segs.pop())
        elif len(segs) > 1 and libgen and looks_like_people(segs[0]):
            r["authors"] = people(segs.pop(0))
    title = " - ".join(segs)
    m = re.match(r"(.+)\s+by\s+(.+)$", title)
    if m and not r["authors"]:
        who = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", m.group(2)).strip()
        if looks_like_people(who) or (len(who.split()) <= 9 and who[:1].isupper()
                                      and fold(who.split()[0]) not in _NOT_NAME):
            title, r["authors"] = m.group(1), people(who)
    title = re.sub(r"^(?:#|\d{1,2}\s*[-.]\s+)", "", title).strip(" -,_")
    if not r["year"]:
        y = _YEAR.findall(title)
        if y and not re.search(r"\d{4}\s*[-–]\s*\d{4}", title) and title.strip() != y[-1]:
            r["year"] = int(y[-1])
    r["title"] = re.sub(r"\s{2,}", " - ", title) or stem
    return r


def _swap(p):
    w = p.strip().split()
    return " ".join(w[1:] + w[:1]) if len(w) > 1 else p.strip()


def coverage(a, b):
    """Share of the words of *a* present in *b* (0..1)."""
    ta, tb = set(tokens(a)), set(tokens(b))
    if not ta:
        return 0.0
    glued = "".join(tokens(b, True))
    return sum(1 for t in ta if t in tb or (len(t) > 4 and t in glued)) / len(ta)
