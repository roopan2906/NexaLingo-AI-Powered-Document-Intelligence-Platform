"""Entity extraction: regex (high precision) + NER model/heuristics (lower precision).

Methods, in order of reliability:
* ``regex``       - emails, phones, money, percentages, dates (deterministic patterns).
* ``spacy``       - spaCy statistical NER when the configured model package is installed.
* ``transformer`` - Hugging Face token-classification model when it can be loaded.
* ``heuristic``   - capitalisation/cue based fallback for PERSON/ORG/LOCATION/PRODUCT. LOW confidence.

Every item carries a confidence score and the method that produced it; none of these are guaranteed.
"""
import logging
import re
from collections import defaultdict
from dataclasses import dataclass, field

from app.config import settings
from app.services import model_registry
from app.utils.text import clean_excerpt

logger = logging.getLogger("nexalingo.entities")

CATEGORIES = ["PERSON", "ORGANIZATION", "LOCATION", "DATE", "EMAIL", "PHONE", "MONEY", "PERCENT", "PRODUCT", "TECHNICAL_TERM"]

MONTHS = "January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec"
RE_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
RE_PHONE = re.compile(r"(?<![\w/.,$€£-])(?:\+\d{1,3}[\s.\-]?)?(?:\(\d{1,4}\)[\s.\-]?)?\d{2,5}(?:[\s.\-]\d{2,5}){1,3}(?![\w/]|[.,]\d)")
_CUR = r"(?:USD|EUR|GBP|INR|JPY|CAD|AUD|CHF|Rs\.?|₹|\$|€|£|¥)"
RE_MONEY = re.compile(
    rf"(?:{_CUR}\s?\d[\d,]*(?:\.\d+)?(?:\s?(?:million|billion|thousand|crore|lakh|[kKmMbB]n?)\b)?)"
    rf"|(?:\b\d[\d,]*(?:\.\d+)?\s?(?:million|billion|thousand|crore|lakh)?\s?(?:USD|EUR|GBP|INR|JPY|dollars|euros|pounds|rupees)\b)",
    re.I,
)
RE_PERCENT = re.compile(r"\b\d+(?:\.\d+)?\s?(?:%|percent\b|per cent\b)", re.I)
RE_DATE = re.compile(
    rf"\b(?:\d{{1,2}}(?:st|nd|rd|th)?\s+(?:of\s+)?(?:{MONTHS})\.?,?\s+\d{{4}}"
    rf"|(?:{MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?,?\s+\d{{4}}"
    rf"|(?:{MONTHS})\.?\s+\d{{4}}"
    rf"|\d{{4}}-\d{{2}}-\d{{2}}"
    rf"|\d{{1,2}}[/.\-]\d{{1,2}}[/.\-]\d{{2,4}}"
    rf"|(?:Q[1-4]|H[12])\s?\d{{4}})\b",
    re.I,
)
ORG_SUFFIX = r"(?:Inc|Incorporated|Ltd|Limited|LLC|LLP|Corp|Corporation|Company|Co|Group|University|Institute|College|Bank|Foundation|Association|Technologies|Systems|Solutions|Laboratories|Labs|Agency|Department|Ministry|Council|Committee|Hospital|Partners|Industries|Holdings)"
RE_ORG = re.compile(rf"\b((?:[A-Z][\w&'\-]+\s+){{1,4}}{ORG_SUFFIX}\b\.?)")
RE_ORG_OF = re.compile(r"\b((?:University|Institute|Ministry|Department|Bank|Government|Council|Court) of (?:[A-Z][\w'\-]+(?:\s+(?:of|and|the)\s+|\s+))*[A-Z][\w'\-]+)")
RE_TITLE_PERSON = re.compile(r"\b(?:Mr|Mrs|Ms|Miss|Dr|Prof|Sir|Madam|Capt|Hon)\.?\s+((?:[A-Z][a-z'\-]+)(?:\s+[A-Z][a-z'\-]+){0,2})")
RE_PRODUCT = re.compile(r"\b((?:[A-Z][A-Za-z]+(?:[\-\s]?\d+(?:\.\d+)?[A-Za-z]*)|(?:i|e)[A-Z][a-z]+(?:\s\d+)?|[A-Z]{2,}[\-]\d+(?:\.\d+)?|[A-Z][a-z]+(?:[A-Z][a-z]+)+))\b")
RE_ACRONYM = re.compile(r"\b[A-Z]{2,6}\b")
RE_CAP_SEQ = re.compile(r"\b([A-Z][a-z]{1,}(?:[\-'][A-Z]?[a-z]+)?(?:\s+(?:[A-Z]\.\s+)?[A-Z][a-z]{1,}(?:[\-'][A-Z]?[a-z]+)?){1,2})\b")
RE_LOC_CUE = re.compile(r"\b(?:in|at|from|near|across|throughout|to)\s+((?:[A-Z][a-z]+)(?:[\s,]+(?:[A-Z][a-z]+))?)")

FIRST_NAMES = set(
    """james john robert michael william david richard joseph thomas charles mary patricia jennifer linda elizabeth barbara susan jessica sarah karen
    daniel matthew anthony mark donald steven paul andrew joshua kevin brian george edward ronald timothy jason jeffrey ryan jacob gary nicholas eric
    nancy lisa betty margaret sandra ashley kimberly emily donna michelle carol amanda melissa deborah stephanie rebecca laura helen anna maria
    raj ravi kumar priya anita arun suresh ramesh vijay ajay sanjay deepak amit rahul sunil anil rohit vikram karthik krishna lakshmi meena divya kavya
    ahmed mohammed ali omar fatima aisha wei li chen yuki hiroshi kenji akira sato tanaka jean pierre marie claire hans anna klaus peter sophie""".split()
)
GAZETTEER = set(
    """India China Japan Germany France Italy Spain Canada Australia Brazil Mexico Russia Singapore Malaysia Indonesia Thailand Vietnam Korea
    England Scotland Wales Ireland Netherlands Belgium Sweden Norway Denmark Finland Switzerland Austria Poland Portugal Greece Turkey Egypt
    Nigeria Kenya Ethiopia Ghana Argentina Chile Peru Colombia Pakistan Bangladesh Nepal Bhutan Srilanka Africa Asia Europe America
    Chennai Mumbai Delhi Bangalore Bengaluru Hyderabad Kolkata Pune Madurai Coimbatore Tamil Nadu Kerala Karnataka Maharashtra Gujarat Punjab
    London Paris Berlin Madrid Rome Tokyo Osaka Kyoto Beijing Shanghai Seoul Dubai Sydney Melbourne Toronto Vancouver Boston Chicago Seattle
    Austin Houston Dallas Denver Atlanta Miami Texas California Florida Ohio Virginia Washington Oregon Nevada Utah Zurich Geneva Vienna Amsterdam
    Brussels Stockholm Oslo Copenhagen Helsinki Dublin Lisbon Athens Istanbul Cairo Lagos Nairobi Johannesburg Moscow Singapore Jakarta Bangkok Hanoi""".split()
)
STOP_CAPS = set(
    """The This That These Those There Their They Then Thus When Where While With Within Without What Which Who Whom Why How Here However Therefore Moreover
    Furthermore Although Because Before After During Between Among Also Each Every Some Many Most Such Other Another Both Either Neither Our Your His Her Its
    Introduction Conclusion Abstract Summary Section Chapter Figure Table Appendix Page Results Methods Discussion Background Objectives Overview Please Note
    January February March April May June July August September October November December Monday Tuesday Wednesday Thursday Friday Saturday Sunday
    For From And But Not Are Was Were Has Have Had Will Would Can Could Should May Might Must Shall Dear Regards Sincerely Thank Thanks""".split()
)


@dataclass
class Entity:
    category: str
    text: str
    confidence: float
    method: str
    pages: set[int] = field(default_factory=set)
    occurrences: int = 0
    context: str = ""

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "text": self.text,
            "occurrences": self.occurrences,
            "pages": sorted(self.pages),
            "confidence": round(self.confidence, 2),
            "method": self.method,
            "context": self.context,
        }


class _Collector:
    def __init__(self):
        self.items: dict[tuple[str, str], Entity] = {}

    def add(self, category: str, text: str, conf: float, method: str, page: int, source: str, start: int):
        text = re.sub(r"\s+", " ", text).strip(" ,;:.\u00a0")
        if len(text) < 2 or len(text) > 200:
            return
        key = (category, text.lower())
        ent = self.items.get(key)
        if ent is None:
            ctx = clean_excerpt(source[max(0, start - 80) : start + len(text) + 80], 200)
            ent = self.items[key] = Entity(category, text, conf, method, context=ctx)
        elif conf > ent.confidence:
            ent.confidence, ent.method = conf, method
        ent.pages.add(page)
        ent.occurrences += 1


_spacy_nlp = None
_spacy_tried = False


def _get_spacy():
    global _spacy_nlp, _spacy_tried
    if _spacy_tried:
        return _spacy_nlp
    _spacy_tried = True
    try:
        import spacy

        _spacy_nlp = spacy.load(settings.spacy_model, disable=["lemmatizer"])
        _spacy_nlp.max_length = 2_000_000
    except Exception as exc:  # noqa: BLE001
        logger.info("spaCy model %s unavailable (%s); using heuristics", settings.spacy_model, exc.__class__.__name__)
        _spacy_nlp = None
    return _spacy_nlp


SPACY_MAP = {"PERSON": "PERSON", "ORG": "ORGANIZATION", "GPE": "LOCATION", "LOC": "LOCATION", "FAC": "LOCATION", "PRODUCT": "PRODUCT"}
HF_MAP = {"PER": "PERSON", "ORG": "ORGANIZATION", "LOC": "LOCATION", "MISC": None}


def extract_entities(pages: list[tuple[int, str]], keywords_for_terms: list[str] | None = None) -> tuple[list[dict], dict]:
    """pages: [(page_number, text)] -> (entity dicts, info about engines used)."""
    col = _Collector()
    engines = {"regex": True, "ner": "none"}

    for page, text in pages:
        _regex_pass(col, page, text)

    nlp = _get_spacy()
    ner_pipe = None if nlp is not None else model_registry.load_ner()
    if nlp is not None:
        engines["ner"] = f"spacy:{settings.spacy_model}"
        for page, text in pages:
            for doc in nlp.pipe([text[i : i + 100000] for i in range(0, len(text), 100000)]):
                for ent in doc.ents:
                    cat = SPACY_MAP.get(ent.label_)
                    if cat:
                        col.add(cat, ent.text, 0.75, "spacy", page, doc.text, ent.start_char)
    elif ner_pipe is not None:
        engines["ner"] = f"transformer:{settings.ner_model}"
        for page, text in pages:
            for i in range(0, len(text), 1500):
                seg = text[i : i + 1500]
                for r in ner_pipe(seg):
                    cat = HF_MAP.get(r.get("entity_group"))
                    if cat and float(r.get("score", 0)) >= 0.6:
                        col.add(cat, r["word"], float(r["score"]) * 0.9, "transformer", page, seg, r["start"])
    else:
        engines["ner"] = "heuristic"
        for page, text in pages:
            _heuristic_pass(col, page, text)

    for term in keywords_for_terms or []:
        pages_with = [p for p, t in pages if term.lower() in t.lower()]
        for p in pages_with[:1]:
            col.items.setdefault(("TECHNICAL_TERM", term.lower()), Entity("TECHNICAL_TERM", term, 0.5, "tf-idf", {p}, len(pages_with)))
        if pages_with:
            col.items[("TECHNICAL_TERM", term.lower())].pages = set(pages_with[:50])

    ents = sorted(col.items.values(), key=lambda e: (CATEGORIES.index(e.category) if e.category in CATEGORIES else 99, -e.occurrences, e.text.lower()))
    return [e.as_dict() for e in ents], engines


def _regex_pass(col: _Collector, page: int, text: str) -> None:
    taken: list[tuple[int, int]] = []

    def overlaps(s, e):
        return any(s < b and e > a for a, b in taken)

    for m in RE_EMAIL.finditer(text):
        col.add("EMAIL", m.group(), 0.99, "regex", page, text, m.start())
        taken.append(m.span())
    for m in RE_MONEY.finditer(text):
        col.add("MONEY", m.group(), 0.9, "regex", page, text, m.start())
        taken.append(m.span())
    for m in RE_PERCENT.finditer(text):
        col.add("PERCENT", m.group(), 0.95, "regex", page, text, m.start())
        taken.append(m.span())
    for m in RE_DATE.finditer(text):
        if not overlaps(*m.span()):
            col.add("DATE", m.group(), 0.85, "regex", page, text, m.start())
            taken.append(m.span())
    for m in RE_PHONE.finditer(text):
        if overlaps(*m.span()):
            continue
        digits = re.sub(r"\D", "", m.group())
        if 8 <= len(digits) <= 15 and not re.fullmatch(r"\d{4}[\s.\-]\d{2}[\s.\-]\d{2}", m.group()):
            col.add("PHONE", m.group().strip(), 0.7 if not m.group().strip().startswith("+") else 0.85, "regex", page, text, m.start())


def _heuristic_pass(col: _Collector, page: int, text: str) -> None:
    used: set[str] = set()
    for m in RE_ORG.finditer(text):
        name = m.group(1)
        first = name.split()[0]
        if first in STOP_CAPS:
            name = name[len(first) :].strip()
        col.add("ORGANIZATION", name, 0.55, "heuristic", page, text, m.start())
        used.add(name.lower())
    for m in RE_ORG_OF.finditer(text):
        col.add("ORGANIZATION", m.group(1), 0.5, "heuristic", page, text, m.start())
        used.add(m.group(1).lower())
    for m in RE_TITLE_PERSON.finditer(text):
        col.add("PERSON", m.group(1), 0.7, "heuristic", page, text, m.start(1))
        used.add(m.group(1).lower())
    for m in RE_PRODUCT.finditer(text):
        val = m.group(1)
        if val.split()[0] in STOP_CAPS or re.fullmatch(r"(?:Q[1-4]|H[12])\s?\d{4}", val) or any(val in u for u in used):
            continue
        if re.match(r"^(Page|Section|Figure|Table|Chapter|Article|Clause|Item|Version|Phase|Step|Day|Week)\b", val):
            continue
        col.add("PRODUCT", val, 0.4, "heuristic", page, text, m.start())
    for m in RE_CAP_SEQ.finditer(text):
        seq = m.group(1)
        words = seq.split()
        while words and words[0] in STOP_CAPS:
            words = words[1:]
        if len(words) < 1 or seq.lower() in used or any(seq.lower() in u or u in seq.lower() for u in used):
            continue
        seq = " ".join(words)
        if words and words[0].lower() in FIRST_NAMES and len(words) >= 2 and all(w not in STOP_CAPS for w in words):
            col.add("PERSON", seq, 0.55, "heuristic", page, text, m.start())
        elif all(w in GAZETTEER or w.title() in GAZETTEER for w in words):
            col.add("LOCATION", seq, 0.6, "heuristic", page, text, m.start())
    for m in RE_LOC_CUE.finditer(text):
        place = m.group(1).replace(",", "").strip()
        if place in GAZETTEER or all(w in GAZETTEER for w in place.split()):
            col.add("LOCATION", place, 0.6, "heuristic", page, text, m.start(1))
    for w in GAZETTEER:
        if w in text and re.search(rf"\b{re.escape(w)}\b", text):
            m = re.search(rf"\b{re.escape(w)}\b", text)
            col.add("LOCATION", w, 0.55, "heuristic", page, text, m.start())
