"""Find, validate and convert ISBNs."""
import re

_DASH = "\u2010\u2011\u2012\u2013\u2014\u2212\u00ad"
_CAND = re.compile(r"(?<![\d])(97[89][\s\-.]{0,2}(?:\d[\s\-.]{0,2}){9}\d|(?:\d[\s\-.]{0,2}){9}[\dXx])(?![\d])")


def valid13(s):
    return (len(s) == 13 and s.isdigit() and s[:3] in ("978", "979")
            and sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(s)) % 10 == 0)


def valid10(s):
    if not re.fullmatch(r"\d{9}[\dX]", s) or len(set(s)) == 1:
        return False
    return sum((10 if c == "X" else int(c)) * (10 - i) for i, c in enumerate(s)) % 11 == 0


def to13(raw):
    """Return a valid ISBN-13 for any ISBN-10/13 spelling, or None."""
    s = re.sub(r"[^0-9Xx]", "", raw or "").upper()
    if valid13(s):
        return s
    if valid10(s):
        body = "978" + s[:9]
        total = sum(int(c) * (3 if i % 2 else 1) for i, c in enumerate(body))
        return body + str((10 - total % 10) % 10)
    return None


def find(text, need_label=True):
    """All ISBN-13s in *text*, in order.

    A bare 10-digit number passes the ISBN-10 checksum one time in eleven, so
    ISBN-10s count only close after the word "ISBN" unless need_label is False.
    """
    for d in _DASH:
        text = text.replace(d, "-")
    out = []
    for m in _CAND.finditer(text):
        raw = re.sub(r"[^0-9Xx]", "", m.group(1))
        if len(raw) == 10 and need_label and not re.search(
                r"[I1l]SBN", text[max(0, m.start() - 60):m.start()], re.I):
            continue
        n = to13(raw)
        if n and n not in out:
            out.append(n)
    return out
