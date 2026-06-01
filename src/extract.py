"""Stage 3 - turn OCR markdown into a structured questions JSON.

Rule-based first: every PYQ ends with a metadata code like (19/1/3a/20) =
year/paper/question-no/[words/]marks. Lines that have a question number but whose
code failed to parse (OCR noise) are sent to a Mistral chat model as a fallback.
"""
from __future__ import annotations

import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

from . import config

# (year / paper / qno / [words /] marks)  e.g. (19/1/3a/20) or (85/II/5b/200/20)
CODE_RE = re.compile(
    r"\(\s*(?P<yy>\d{2})\s*/\s*(?P<paper>I{1,3}|IV|[1-4])\s*/\s*"
    r"(?P<qno>[0-9]+\s*[A-Za-z]?(?:\s*\([a-z]\))?)\s*"
    r"/\s*(?:(?P<words>\d{2,4})\s*/\s*)?(?P<marks>\d{1,3})\s*\)"
)
# Start of a numbered question line, e.g. "12. Examine ..."
QNUM_RE = re.compile(r"(?m)^\s*(\d{1,3})\.\s+")
HEADING_RE = re.compile(r"(?m)^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$")
PAPER_MAP = {"1": "I", "2": "II", "3": "III", "4": "IV"}


def _year_from_yy(yy: str) -> int:
    # Corpus spans 1980-2025, so 2-digit 00-25 -> 2000s, 26-99 -> 1900s.
    n = int(yy)
    return 2000 + n if n <= 25 else 1900 + n


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def _parse_code(m: re.Match) -> dict:
    paper = m.group("paper")
    return {
        "year": _year_from_yy(m.group("yy")),
        "paper": PAPER_MAP.get(paper, paper),
        "question_no": _clean(m.group("qno")).replace(" ", ""),
        "word_limit": int(m.group("words")) if m.group("words") else None,
        "marks": int(m.group("marks")),
        "raw_code": _clean(m.group(0)),
    }


def _extract_page_rules(markdown: str, page_index: int) -> tuple[list[dict], list[str]]:
    """Return (questions, orphan_lines) for one page.

    A question spans from its "N." line to the trailing metadata code. Text before the
    last "N." in a segment is treated as topic context. Numbered lines with no parseable
    code in their vicinity are returned as orphans for the LLM fallback.
    """
    questions: list[dict] = []
    current_topic = None
    prev_end = 0

    for m in CODE_RE.finditer(markdown):
        segment = markdown[prev_end : m.start()]
        prev_end = m.end()

        # Update topic from any heading appearing in this segment.
        headings = HEADING_RE.findall(segment)
        if headings:
            current_topic = _clean(headings[-1])

        # The question begins at the last numbered-line start in the segment.
        starts = list(QNUM_RE.finditer(segment))
        q_text = segment[starts[-1].end():] if starts else segment
        q_text = _clean(q_text)
        if not q_text:
            continue

        q = {"question_text": q_text, "topic": current_topic,
             "source_page": page_index, "method": "rule"}
        q.update(_parse_code(m))
        questions.append(q)

    # Orphans: numbered lines on this page not adjacent to any parsed code.
    coded_spans = [(mm.start(), mm.end()) for mm in CODE_RE.finditer(markdown)]
    orphans = []
    for nm in QNUM_RE.finditer(markdown):
        line_end = markdown.find("\n", nm.start())
        line_end = len(markdown) if line_end == -1 else line_end
        if not any(s < line_end + 120 and e > nm.start() for s, e in coded_spans):
            orphans.append(_clean(markdown[nm.start():line_end]))
    return questions, orphans


def _llm_extract(client, model: str, lines: list[str]) -> list[dict]:
    """Ask a Mistral chat model to parse orphan question lines into structured records."""
    prompt = (
        "These are UPSC previous-year question lines from OCR where the trailing code "
        "(year/paper/question-no/marks) may be garbled. For EACH line that is a real exam "
        "question, return an object with: question_text (string, without the trailing code), "
        "year (4-digit int or null), paper ('I'/'II'/null), marks (int or null). "
        "The 2-digit year in the code maps as: 00-25 -> 2000-2025, 80-99 -> 1980-1999 "
        "(e.g. '19' -> 2019, '98' -> 1998). "
        "Skip lines that are not questions. Reply with JSON: {\"questions\": [...]}.\n\n"
        + "\n".join(lines)
    )
    resp = client.chat.complete(
        model=model,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0,
    )
    data = json.loads(resp.choices[0].message.content)
    out = []
    for q in data.get("questions", []):
        if not q.get("question_text"):
            continue
        out.append({
            "question_text": _clean(str(q["question_text"])),
            "year": q.get("year"),
            "paper": q.get("paper"),
            "question_no": None,
            "word_limit": None,
            "marks": q.get("marks"),
            "raw_code": None,
            "topic": None,
            "source_page": None,
            "method": "llm",
        })
    return out


def extract_questions(ocr_json_path: Path, output_dir: Path | None = None, use_llm: bool = True) -> Path:
    """Read an OCR JSON document and write `<stem>_questions.json`. Returns its path."""
    ocr_json_path = Path(ocr_json_path)
    doc = json.loads(ocr_json_path.read_text(encoding="utf-8"))
    output_dir = Path(output_dir or config.OUTPUT_DIR)
    output_dir.mkdir(parents=True, exist_ok=True)

    questions: list[dict] = []
    all_orphans: list[str] = []
    for page in doc.get("pages", []):
        qs, orphans = _extract_page_rules(page.get("markdown", "") or "", page.get("index"))
        questions.extend(qs)
        all_orphans.extend(orphans)

    llm_used = 0
    if use_llm and all_orphans:
        try:
            from mistralai import Mistral

            client = Mistral(api_key=config.require_api_key())
            chat_model = config.CHAT_MODEL
            # Batch orphans to keep requests bounded.
            for i in range(0, len(all_orphans), 40):
                recovered = _llm_extract(client, chat_model, all_orphans[i : i + 40])
                questions.extend(recovered)
                llm_used += len(recovered)
        except Exception as exc:  # fallback must never break the rule-based result
            print(f"[extract] LLM fallback skipped ({exc.__class__.__name__}: {exc})")

    # De-duplicate by normalised question text.
    seen, deduped = set(), []
    for q in questions:
        key = q["question_text"].lower()
        if key and key not in seen:
            seen.add(key)
            deduped.append(q)

    by_year = Counter(q["year"] for q in deduped if q.get("year"))
    result = {
        "source_file": doc.get("source_file"),
        "extracted_at": datetime.now(timezone.utc).isoformat(),
        "question_count": len(deduped),
        "counts": {
            "rule_based": sum(1 for q in deduped if q["method"] == "rule"),
            "llm_recovered": sum(1 for q in deduped if q["method"] == "llm"),
        },
        "by_year": dict(sorted(by_year.items())),
        "questions": deduped,
    }
    out_path = output_dir / f"{ocr_json_path.stem}_questions.json"
    out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path
