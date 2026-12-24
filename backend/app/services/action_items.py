"""Rule-based extraction of tasks, owners and deadlines.

Everything returned is *extracted* verbatim from a sentence in the document. ``basis`` is
``extracted`` when the task, owner and deadline all come from that single sentence; fields that were
not stated are ``null`` - nothing is invented. ``inferred`` is only used when a deadline/owner was
taken from the immediately preceding/following sentence, and is flagged as such.
"""
import re

from app.services.entity_extractor import RE_DATE, RE_TITLE_PERSON
from app.utils.text import clean_excerpt, split_sentences

_NAME = r"(?:[A-Z][a-z]+(?:\s[A-Z][a-z]+){0,2}|@\w+)"
RE_ASSIGNEE_LABEL = re.compile(rf"\b(?:assigned to|owner|assignee|responsible|owned by|lead)\s*[:\-]\s*({_NAME})")
RE_NAME_VERB = re.compile(rf"\b({_NAME})\s+(?:will|shall|must|needs? to|is to|is responsible for|has to|should|to be (?:done|completed) by)\b")
RE_BY_NAME = re.compile(rf"\b(?:to be (?:completed|done|delivered|handled|submitted|reviewed) by|handled by|led by)\s+({_NAME})")
RE_DEADLINE = re.compile(rf"\b(?:by|before|until|due(?: on| by)?|no later than|deadline(?: is| of)?|on or before)\s*:?\s*((?:{RE_DATE.pattern})|(?:end of (?:the )?(?:day|week|month|quarter|year))|(?:next (?:week|month|quarter|monday|tuesday|wednesday|thursday|friday))|(?:tomorrow)|(?:this (?:friday|week|month)))", re.I)
RE_TASK_CUE = re.compile(
    r"\b(?:must|shall|will|needs? to|need to|should|is required to|are required to|has to|have to|to be (?:completed|done|submitted|delivered|reviewed)|action item|todo|to-do|follow[- ]up|please (?:submit|send|review|complete|prepare|ensure)|responsible for|assigned to|ensure that|deliver|submit|prepare|complete|review|schedule|finalize|finalise|update)\b",
    re.I,
)
RE_MILESTONE = re.compile(r"\b(?:milestone|phase \d+|go-live|launch|release|kick-?off|deliverable|beta|prototype|sign-?off|handover|deployment|rollout)\b", re.I)
RE_FOLLOWUP = re.compile(r"\b(?:follow[- ]?up|circle back|revisit|next meeting|check in|touch base|reconvene)\b", re.I)
RE_RESP = re.compile(r"\b(?:is responsible for|are responsible for|responsibilit(?:y|ies)|accountable for|in charge of)\b", re.I)
NOT_NAMES = {"The", "This", "That", "We", "They", "It", "He", "She", "You", "All", "Each", "Team", "Please", "Staff", "Management", "Everyone", "Company", "Users", "Customers", "Client", "Section"}


def extract_action_items(pages: list[tuple[int, str]], limit: int = 200) -> list[dict]:
    items: list[dict] = []
    for page, text in pages:
        sents = split_sentences(text)
        for i, s in enumerate(sents):
            if len(s) < 12 or len(s) > 500:
                continue
            deadline_m = RE_DEADLINE.search(s)
            dates = RE_DATE.findall(s)
            cue = RE_TASK_CUE.search(s)
            is_milestone = bool(RE_MILESTONE.search(s) and (dates or deadline_m))
            is_follow = bool(RE_FOLLOWUP.search(s))
            if not (cue or is_milestone or is_follow) or (not cue and not is_milestone and not is_follow):
                continue
            # A bare "will/should" without a deadline, owner or explicit cue is too weak to call a task.
            owner = _owner(s)
            strong = bool(re.search(r"action item|todo|to-do|follow[- ]?up|must|shall|needs? to|need to|required to|responsible for|assigned to|please|has to|have to|to be (?:completed|done|submitted|delivered|reviewed)", s, re.I))
            if not (strong or deadline_m or owner or is_milestone):
                continue
            deadline, basis, notes = None, "extracted", []
            if deadline_m:
                deadline = deadline_m.group(1).strip()
            elif dates and (is_milestone or strong):
                deadline = dates[0] if isinstance(dates[0], str) else dates[0][0]
                notes.append("Date mentioned in the same sentence; it may not be a deadline.")
                basis = "inferred"
            if not owner:
                for j, where in ((i - 1, "preceding"), (i + 1, "following")):
                    if 0 <= j < len(sents):
                        adj = RE_ASSIGNEE_LABEL.search(sents[j])
                        if adj and adj.group(1) not in NOT_NAMES:
                            owner, basis = adj.group(1), "inferred"
                            notes.append(f"Assignee taken from the {where} sentence.")
                            break
            kind = "milestone" if is_milestone and not deadline_m and not strong else "follow_up" if is_follow else "responsibility" if RE_RESP.search(s) else "task"
            if deadline_m and kind == "task":
                kind = "task"
            items.append(
                {
                    "type": kind, "task": clean_excerpt(s, 300), "assignee": owner, "deadline": deadline,
                    "page": page, "source_text": clean_excerpt(s, 300), "basis": basis, "notes": notes,
                }
            )
            if len(items) >= limit:
                return items
    return items


def _owner(sentence: str) -> str | None:
    for rx in (RE_ASSIGNEE_LABEL, RE_BY_NAME, RE_NAME_VERB):
        m = rx.search(sentence)
        if m:
            name = m.group(1).strip()
            if name.split()[0] not in NOT_NAMES:
                return name
    m = RE_TITLE_PERSON.search(sentence)
    return m.group(1) if m else None


def extract_dates(pages: list[tuple[int, str]]) -> list[dict]:
    out: dict[str, dict] = {}
    for page, text in pages:
        for m in RE_DATE.finditer(text):
            d = out.setdefault(m.group().strip(), {"date": m.group().strip(), "pages": set(), "context": clean_excerpt(text[max(0, m.start() - 80) : m.end() + 80], 180)})
            d["pages"].add(page)
    return [{"date": v["date"], "pages": sorted(v["pages"]), "context": v["context"]} for v in out.values()]
