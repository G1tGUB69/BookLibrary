"""Turn folders, catalogue subjects and titles into tidy categories and tags."""
import json
import os
import re

from .names import fold

with open(os.path.join(os.path.dirname(__file__), "topics.json"), encoding="utf-8") as _f:
    TOPICS = json.load(_f)
_FOLDERS = {fold(k): v for k, v in TOPICS["folders"].items()}
_WORDS = [(tag, re.compile(r"(?<![a-z0-9])(?:" + "|".join(re.escape(k) for k in keys) + r")(?![a-z0-9])"))
          for tag, keys in TOPICS["keywords"].items()]
_NOISE = re.compile(
    r"^(general|reference|other|books?|ebook|electronic books?|livres? numeriques?|fiction|nonfiction|non fiction|textbooks?|"
    r"accessible book|protected daisy|in library|overdrive|popular works|ouvrages? de vulgarisation|professional|"
    r"handbooks|manuals|handbooks, manuals.*|guides?|manuels.*|etc\.?|essais|anecdotes|dictionaries|dictionnaires|"
    r"long now.*|new york times.*|nyt.*|open.?library.*|unknown|n/a|miscellanea|vie et moeurs|"
    r"congresses|congres|bibliography|case studies|research|general & miscellaneous|lcsh|science/mathematics|design & construction)$")


def categories(rel_paths):
    """Subject names from the top folder of each copy (and mapped sub-folders)."""
    out = []
    for p in rel_paths:
        parts = re.split(r"[\\/]", p)[:-1]
        for i, part in enumerate(parts):
            name = _FOLDERS.get(fold(part))
            if name is None and i == 0:
                name = re.sub(r"[_#]+", " ", part).strip().capitalize()
            if name and name not in out:
                out.append(name)
            if name is not None and i == 0 and name:
                continue
    # Files at the root of the library have no folder to go by.
    return out or ["Unsorted"]


def clean(subject):
    """One catalogue subject -> zero or more tidy tags."""
    out = []
    for part in re.split(r"\s*(?:--|/|;|>)\s*|,\s+(?=[a-z])", subject):
        t = re.sub(r"\([^)]*\)", "", part)
        t = re.sub(r"\s+", " ", t).strip(" .,:'\"").lower()
        f = fold(t).replace("’", "'")
        f = re.sub(r"[-_]", " ", f) if "-" not in t.strip("-") else f
        if not (3 <= len(t) <= 34) or len(t.split()) > 4 or re.search(r"\d{3}|\.(?:org|com|net)\b|^details$|[=:@{}\[\]]|https?", t) or _NOISE.match(f):
            continue
        t = TOPICS["aliases"].get(f, t)
        if t and t not in out:
            out.append(t)
    return out


def build(subjects, title, description="", folders=(), limit=14):
    """Tags for one book, the most reliable first."""
    text = fold(" | ".join([title, *subjects])).replace("’", "'").replace("-", " ")
    out = [tag for tag, rx in _WORDS if rx.search(text)]
    # A description mentions many things in passing: use it only when there is nothing else.
    if not out and description:
        f = fold(description[:600]).replace("-", " ")
        out = [tag for tag, rx in _WORDS if rx.search(f)][:3]
    for s in subjects:
        for t in clean(s):
            if t not in out:
                out.append(t)
    for f in folders:
        t = f.lower()
        if t != "unsorted" and t not in out:
            out.append(t)
            limit += 1
    keep = [f.lower() for f in folders]
    return list(dict.fromkeys(out[:limit - len(keep)] + [t for t in out if t in keep]))
