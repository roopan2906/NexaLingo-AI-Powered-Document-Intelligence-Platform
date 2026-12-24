"""Shared text utilities: sentence splitting, tokenization, heading detection."""
import re
from collections import Counter

STOPWORDS = set(
    """a about above after again against all also am an and any are as at be because been before being below between both but by
can could did do does doing down during each few for from further had has have having he her here hers herself him himself his how
i if in into is it its itself just me more most my myself no nor not now of off on once only or other our ours ourselves out over own
same she should so some such than that the their theirs them themselves then there these they this those through to too under until up
very was we were what when where which while who whom why will with would you your yours yourself yourselves may might must shall
us etc via per within without upon among across however therefore thus eg ie one two three also using used use""".split()
)

_ABBREV_RE = re.compile(r"\b(Mr|Mrs|Ms|Dr|Prof|Sr|Jr|St|vs|etc|Inc|Ltd|Co|No|Fig|Corp|approx)\.")
_SENT_SPLIT = re.compile(
    r"(?<=[.!?])[\"')\]]*\s+(?=[\"'(\[]*[A-Z0-9\u0900-\u097F\u0B80-\u0BFF\u3040-\u30FF\u4E00-\u9FFF])|(?<=[。！？।])"
)
_WORD = re.compile(r"[^\W_]+(?:['’\-][^\W_]+)*", re.UNICODE)


def split_sentences(text: str) -> list[str]:
    return [t for t, _ in analyze_text(text)]


def analyze_text(text: str) -> list[tuple[str, bool]]:
    """Split text into sentences, marking which ones are section headings: [(sentence, is_heading)].

    Strong heading cues (numbering, ALL CAPS, well-known names) are always accepted. Weak cues (Title Case
    lines, single capitalised words) only count when the previous line ended a sentence, so that
    hard-wrapped PDF lines are never mistaken for headings.
    """
    text = re.sub(r"[ \t]+", " ", text or "")
    parts: list[tuple[str, bool]] = []
    for block in re.split(r"\n\s*\n", text):
        lines = [ln.strip() for ln in block.split("\n") if ln.strip()]
        buf: list[str] = []
        prev_end = True
        for ln in lines:
            head = is_heading(ln, weak=prev_end or not buf)
            if head:
                if buf:
                    parts.extend((x, False) for x in _split_block(" ".join(buf)))
                    buf = []
                parts.append((ln, True))
                prev_end = True
            else:
                buf.append(ln)
                prev_end = ln.endswith((".", "!", "?", ":", ";", '"', "”", "。", "।"))
        if buf:
            parts.extend((x, False) for x in _split_block(" ".join(buf)))
    return [(t.strip(), h) for t, h in parts if t and t.strip()]


def _split_block(block: str) -> list[str]:
    protected = _ABBREV_RE.sub(lambda m: m.group(1) + "\u2024", block)
    protected = re.sub(r"(?<=\b[A-Za-z])\.(?=[A-Za-z]\.)|(?<=\d)\.(?=\d)", "\u2024", protected)
    return [s.replace("\u2024", ".") for s in _SENT_SPLIT.split(protected) if s and s.strip()]


def tokenize(text: str) -> list[str]:
    return [w.lower() for w in _WORD.findall(text or "")]


def content_tokens(text: str) -> list[str]:
    return [stem(w) for w in tokenize(text) if w not in STOPWORDS and len(w) > 1 and not w.isdigit()]


def stem(w: str) -> str:
    """Very light suffix stripping (English only; other scripts pass through)."""
    if not w.isascii() or len(w) <= 4:
        return w
    for suf in ("ations", "ation", "ingly", "ings", "ing", "edly", "ies", "ied", "ed", "es", "ly", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 3:
            base = w[: -len(suf)]
            return base + "y" if suf in ("ies", "ied") else base
    return w


def word_count(text: str) -> int:
    return len(_WORD.findall(text or ""))


_HEADING_NUM = re.compile(r"^(?:\d+(?:\.\d+)*[.)]?|[IVXLC]+[.)]|[A-Z][.)])\s+\S")
_KNOWN_HEADINGS = {
    "abstract", "introduction", "background", "methodology", "methods", "method", "results", "discussion", "conclusion",
    "conclusions", "references", "summary", "overview", "objectives", "objective", "findings", "recommendations",
    "executive summary", "literature review", "acknowledgements", "appendix", "scope", "challenges", "next steps", "action items",
}


def is_heading(line: str, weak: bool = True) -> bool:
    line = line.strip()
    if not line or len(line) > 90 or len(line.split()) > 12:
        return False
    if line.endswith((".", ",", ";", ":", "?", "!")) and not _HEADING_NUM.match(line):
        return False
    bare = re.sub(r"^(?:\d+(?:\.\d+)*[.)]?|[IVXLC]+[.)])\s*", "", line).strip(" :").lower()
    if bare in _KNOWN_HEADINGS:
        return True
    letters = [c for c in line if c.isalpha()]
    if len(letters) < 3:
        return False
    if line[0].isdigit() and _HEADING_NUM.match(line) and len(line.split()) <= 10:
        rest = re.sub(r"^\d+(?:\.\d+)*[.)]?\s*", "", line)
        return bool(rest) and rest[0].isupper() and not rest.endswith(".")
    if line.isupper() and len(line.split()) <= 8 and len(letters) >= 4:
        return True
    if not weak:
        return False
    words = line.split()
    title_case = all(w[:1].isupper() for w in words if w[:1].isalpha())
    if len(words) == 1:
        return title_case and len(line) >= 4 and line.isalpha()
    return 2 <= len(words) <= 6 and title_case and len(line) > 3


def top_terms(text: str, n: int = 10) -> list[tuple[str, int]]:
    return Counter(content_tokens(text)).most_common(n)


def clean_excerpt(text: str, limit: int = 400) -> str:
    text = re.sub(r"\s+", " ", text or "").strip()
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"
