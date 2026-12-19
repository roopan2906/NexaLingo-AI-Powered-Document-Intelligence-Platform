"""Document classification.

Approach (documented in docs/model_documentation.md):
1. Zero-shot NLI classification (``ZERO_SHOT_MODEL``) when the model can be loaded.
2. Otherwise a transparent weighted-keyword scorer with structural cues (e.g. "Invoice No", "Abstract").
In both cases a prediction is only returned when confidence and margin pass thresholds; otherwise the
document is labelled ``Unknown`` with ``uncertain=true`` and the closest candidates are listed.
"""
import math
import re

from app.config import settings
from app.services import model_registry

CATEGORIES = [
    "Research Paper", "Business Report", "Resume", "Invoice", "Legal Document",
    "Academic Document", "Technical Documentation", "Financial Report", "Other",
]

# (pattern, weight) - patterns are searched case-insensitively on the first ~12k characters
RULES: dict[str, list[tuple[str, float]]] = {
    "Research Paper": [
        (r"\babstract\b", 3), (r"\bet al\b", 2.5), (r"\bmethodology\b", 1.5), (r"\bliterature review\b", 2), (r"\bdoi\b|arxiv", 2),
        (r"\bwe propose\b|\bwe present\b|\bin this paper\b", 2.5), (r"\bexperiment(?:s|al)?\b", 1), (r"\breferences\b", 1.5),
        (r"\bdataset\b", 1), (r"\bresults show\b|\boutperform", 1.5), (r"\bhypothesis\b", 1.5), (r"\[\d+\]", 1.5),
    ],
    "Business Report": [
        (r"\bexecutive summary\b", 3), (r"\bstakeholders?\b", 1.5), (r"\bquarter(?:ly)?\b|\bQ[1-4]\b", 1.5), (r"\bstrategy\b|\bstrategic\b", 1.5),
        (r"\bmarket (?:share|analysis|trends?)\b", 2), (r"\bkpis?\b", 2), (r"\brecommendations?\b", 1.5), (r"\bproject (?:plan|status|timeline)\b", 2),
        (r"\bmilestones?\b", 1.5), (r"\bobjectives?\b", 1), (r"\bcustomers?\b", 0.8), (r"\bnext steps\b|\baction items?\b", 1.5),
    ],
    "Resume": [
        (r"\bcurriculum vitae\b|\bresume\b|\brésumé\b", 4), (r"\bwork experience\b|\bprofessional experience\b|\bemployment history\b", 3.5),
        (r"\beducation\b", 1.5), (r"\bskills\b", 1.5), (r"\bobjective\b", 0.8), (r"\bcertifications?\b", 1.5), (r"\bb\.?tech\b|\bm\.?sc\b|\bbachelor|\bmaster of", 1.2),
        (r"\blinkedin\.com\b|\bgithub\.com\b", 2), (r"\breferences available\b", 2), (r"\binternship\b", 1.2), (r"\bresponsibilities\b", 0.8),
    ],
    "Invoice": [
        (r"\binvoice\b", 4), (r"\binvoice (?:no|number|#|date)\b", 3), (r"\bbill to\b|\bship to\b", 2.5), (r"\bsubtotal\b", 2.5), (r"\bamount due\b|\btotal due\b|\bbalance due\b", 3),
        (r"\bunit price\b|\bqty\b|\bquantity\b", 2), (r"\btax\b|\bvat\b|\bgst\b", 1.2), (r"\bpayment terms\b|\bdue date\b", 2), (r"\bpurchase order\b|\bp\.?o\.? ?(?:no|number)", 1.5),
    ],
    "Legal Document": [
        (r"\bhereinafter\b", 3), (r"\bwhereas\b", 3), (r"\bagreement\b", 1.5), (r"\bindemnif", 2.5), (r"\bgoverning law\b|\bjurisdiction\b", 2.5), (r"\bparty\b|\bparties\b", 1.2),
        (r"\bterminat(?:e|ion)\b", 1), (r"\bliabilit(?:y|ies)\b", 1.5), (r"\bconfidential(?:ity)?\b", 1.2), (r"\bhereby\b", 1.5), (r"\bplaintiff\b|\bdefendant\b|\bcourt\b", 2.5),
        (r"\bclause\b|\bsection \d+\b", 1), (r"\bwitness(?:eth)?\b", 1.5), (r"\bbreach\b", 1.2),
    ],
    "Academic Document": [
        (r"\bsyllabus\b", 3.5), (r"\bcourse (?:code|outline|objectives)\b", 3), (r"\bassignment\b", 2), (r"\bcredits?\b", 1.2), (r"\bsemester\b|\bterm paper\b", 2.5),
        (r"\bstudents?\b", 1.5), (r"\bprofessor\b|\bprof\.\b|\blecture\b", 1.5), (r"\bexamination\b|\bexam\b", 1.5), (r"\bthesis\b|\bdissertation\b", 3), (r"\buniversity\b|\bcollege\b", 1),
        (r"\bgrade\b|\bgpa\b|\btranscript\b", 2), (r"\bcurriculum\b", 1.5), (r"\blearning outcomes\b", 2.5),
    ],
    "Technical Documentation": [
        (r"\binstallation\b|\binstall(?:ing)?\b", 1.5), (r"\bapi\b", 1.8), (r"\bconfiguration\b|\bconfigure\b", 1.8), (r"\bendpoints?\b", 2), (r"\bparameters?\b", 1.2),
        (r"\bfunction\b|\bmethod\b|\bclass\b", 0.8), (r"\bcommand line\b|\bcli\b", 1.5), (r"\bversion \d+(?:\.\d+)+", 1.5), (r"\btroubleshooting\b", 2), (r"\bsdk\b|\bdocker\b|\bkubernetes\b", 1.8),
        (r"\buser guide\b|\bmanual\b|\breadme\b", 2.5), (r"\bgetting started\b", 2), (r"```|\$ \w+", 1.5), (r"\barchitecture\b", 1),
    ],
    "Financial Report": [
        (r"\bbalance sheet\b", 4), (r"\bincome statement\b|\bprofit and loss\b|\bp&l\b", 4), (r"\bcash flow\b", 3), (r"\brevenue\b", 1.8), (r"\bebitda\b", 3), (r"\bnet income\b|\bnet profit\b", 2.5),
        (r"\bassets\b|\bliabilities\b|\bequity\b", 1.5), (r"\bfiscal year\b|\bfy ?\d{2,4}\b", 2), (r"\bearnings per share\b|\beps\b", 2.5), (r"\bdividends?\b", 1.5), (r"\bannual report\b", 2.5),
        (r"\bauditor\b|\baudit(?:ed)?\b", 2), (r"\bgross margin\b|\boperating (?:income|expenses?)\b", 2),
    ],
}
MIN_SCORE = 6.0  # absolute evidence required by the rule engine
MIN_MARGIN = 0.12  # relative lead over the runner-up
ZS_MIN_CONF = 0.55


def classify(text: str) -> dict:
    sample = (text or "")[:12000]
    if len(sample.split()) < 15:
        return _result("Unknown", 0.0, True, [], "insufficient-text", "Not enough text to classify reliably.")
    rules = _rule_scores(sample)
    zs = _zero_shot(sample[:3000])
    if zs is not None:
        top = zs[0]
        uncertain = top["confidence"] < ZS_MIN_CONF
        return _result("Unknown" if uncertain else top["category"], top["confidence"], uncertain, zs[:3], f"zero-shot:{settings.zero_shot_model}")
    return rules


def _rule_scores(sample: str) -> dict:
    raw: dict[str, float] = {}
    for cat, rules in RULES.items():
        s = 0.0
        for pat, w in rules:
            n = len(re.findall(pat, sample, flags=re.I))
            if n:
                s += w * (1 + math.log(n))  # diminishing returns for repeated hits
        raw[cat] = s
    total = sum(raw.values())
    ranked = sorted(raw.items(), key=lambda kv: kv[1], reverse=True)
    top_cat, top = ranked[0]
    runner = ranked[1][1] if len(ranked) > 1 else 0
    share = top / total if total else 0
    margin = (top - runner) / top if top else 0
    # confidence blends evidence strength, share of total evidence, and margin
    strength = 1 - math.exp(-top / 10)
    confidence = round(min(0.97, 0.5 * strength + 0.3 * share + 0.2 * margin), 3)
    cands = [{"category": c, "confidence": round(min(0.97, (s / total) * (1 - math.exp(-s / 10)) if total else 0), 3)} for c, s in ranked[:3] if s > 0]
    uncertain = top < MIN_SCORE or margin < MIN_MARGIN
    note = "Keyword evidence was weak or ambiguous; no category was assigned." if uncertain else None
    return _result("Unknown" if uncertain else top_cat, confidence if not uncertain else min(confidence, 0.45), uncertain, cands, "keyword-rules", note)


def _zero_shot(sample: str) -> list[dict] | None:
    pipe = model_registry.load_zero_shot()
    if pipe is None:
        return None
    labels = [c for c in CATEGORIES]
    out = pipe(sample, candidate_labels=labels, hypothesis_template="This document is a {}.")
    return [{"category": l, "confidence": round(float(s), 3)} for l, s in zip(out["labels"], out["scores"])]


def _result(category, confidence, uncertain, candidates, method, note=None) -> dict:
    return {"category": category, "confidence": round(float(confidence), 3), "uncertain": uncertain, "candidates": candidates, "method": method, "note": note}
