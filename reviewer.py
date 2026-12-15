"""Review a diff against recalled team memory and return a verdict."""
import json
import logging
import os
import re
from pathlib import Path

import cognee
import litellm
from cognee import SearchType

from entire_adapter import get_intent

log = logging.getLogger(__name__)

DATA_DIR = Path(__file__).parent / "data"
DATASET = "starter"
VERDICTS = {"PASS", "FLAG", "BLOCK"}
SEVERITIES = ["INFO", "FLAG", "BLOCK"]  # ascending
MIN_EVIDENCE_CHARS = 8
UNCITED = "uncited"
NO_MEMORY_MSG = "No relevant team memory found"
SOURCE_RE = re.compile(r"\A\s*Source:\s*(\S[^\n]*?)\s*(?:\n|\Z)")

SYSTEM_PROMPT = """You are a code reviewer enforcing team standards and learning from past incidents and review comments.
You get a diff, optionally the author's intent, and optionally recalled team memory.
Respond with JSON only, in this shape:
{"verdict": "PASS" | "FLAG" | "BLOCK",
 "summary": "<one sentence>",
 "findings": [{"issue": "<what is wrong>", "severity": "FLAG" | "BLOCK", "evidence": "<verbatim quote copied exactly from the recalled team memory>"}]}
Rules:
- BLOCK for violations of a standard or a pattern tied to a past incident; FLAG for concerns worth a human look; PASS when there are none.
- Every finding's evidence MUST be a verbatim quote (exact words, no paraphrase) from the recalled team memory. Do not name sources; they are computed afterwards.
- Omit any concern that the recalled memory does not directly support.
- Return at most one finding per distinct source document, and prefer these kinds when supported:
  a rule finding quoting a standard (data/standards.md), a precedent finding quoting a past incident
  (data/incident_2026-03-retry-storm.md), and, only if relevant, a finding quoting a review comment (data/review_comments.md).
  Quote each one from its own chunk; never reuse one quote for two findings.
- PASS must have an empty findings list."""


QUERY_PROMPT = """You prepare search queries for a team-memory store (past incidents, coding standards, review comments).
You get a code diff and optionally the author's stated intent. Identify the risky patterns in the diff
(e.g. unbounded retries, missing timeouts, SQL built from strings, secrets in code, swallowed errors) in light of the intent,
then write 2 or 3 SHORT search queries (under 12 words each) that would retrieve relevant memory, for example:
"past incidents involving unbounded retries" and "standards for outbound call retries".
Mix incident-style and standards-style queries. Do not paste code into queries.
Respond with JSON only: {"queries": ["...", "..."]}"""

MAX_QUERIES = 3
INCIDENT_QUERY = "past incidents involving retry loops and their root cause"
MAX_QUERY_CHARS = 200


async def build_queries(diff_text: str, intent: str) -> list[str]:
    """Summarize the diff's risky patterns and the author's intent into 2-3 short recall queries."""
    user = (f"## Author intent\n{intent}\n\n" if intent else "") + f"## Diff\n{diff_text}"
    response = await litellm.acompletion(
        model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        api_key=os.getenv("LLM_API_KEY"),
        messages=[
            {"role": "system", "content": QUERY_PROMPT},
            {"role": "user", "content": user},
        ],
        response_format={"type": "json_object"},
    )
    try:
        raw = json.loads(response.choices[0].message.content).get("queries", [])
    except (json.JSONDecodeError, AttributeError):
        return [INCIDENT_QUERY]
    queries = [q.strip()[:MAX_QUERY_CHARS] for q in raw if isinstance(q, str) and q.strip()]
    queries = queries[:MAX_QUERIES]
    if INCIDENT_QUERY not in queries:
        queries.append(INCIDENT_QUERY)  # always retrieve incident chunks, whatever the LLM wrote
    return queries


def _chunk_text(entry) -> str | None:
    """Return the raw chunk text of a recall entry, or None for non-chunk entries (system markers, skills, ...)."""
    get = entry.get if isinstance(entry, dict) else lambda k, d=None: getattr(entry, k, d)
    if get("kind") != "chunk":
        return None
    raw = get("raw") or {}
    text = get("text") or (raw.get("text") if isinstance(raw, dict) else None)
    return str(text) if text else None


def _source_name(item: str) -> str:
    """Filename from an item's leading 'Source: <file>' header, or 'unknown source'."""
    m = SOURCE_RE.match(item)
    return os.path.basename(m.group(1)) if m else "unknown source"


async def recall_for_queries(queries: list[str]) -> tuple[str, list[str]]:
    """Retrieve raw chunks once per query; return (prompt text of chunks labeled by file, de-duplicated chunk texts)."""
    seen = set()
    items = []
    sections = []
    for query in queries:
        try:
            raw = await cognee.recall(query, SearchType.CHUNKS, datasets=[DATASET])
        except Exception as exc:
            log.warning("cognee.recall failed for query %r: %s", query, exc)
            continue
        results = []
        for r in raw or []:
            text = _chunk_text(r)
            if text and text not in seen:
                seen.add(text)
                results.append(text)
        items.extend(results)
        if results:
            chunks = "\n\n".join(f"[Chunk from {_source_name(t)}]\n{t}" for t in results)
            sections.append(f"### Query: {query}\n{chunks}")
    return "\n\n".join(sections), items


def _norm(text: str) -> str:
    return " ".join(str(text).split()).casefold()


def _source_path(item: str) -> str | None:
    """Return 'data/<file>' from an item's leading 'Source: <file>' line, if it names a real data file."""
    m = SOURCE_RE.match(item)
    if not m:
        return None
    name = os.path.basename(m.group(1))
    return f"data/{name}" if (DATA_DIR / name).is_file() else None


def _locate_in_data(evidence_norm: str) -> str | None:
    """Fallback for chunks without a Source header: the data file whose text contains the quote, if exactly one does."""
    hits = [
        f"data/{p.name}"
        for p in sorted(DATA_DIR.iterdir())
        if p.is_file() and evidence_norm in _norm(p.read_text(encoding="utf-8"))
    ]
    return hits[0] if len(hits) == 1 else None


def ground_findings(findings: list, items: list[str]) -> list[dict]:
    """Compute each finding's source from the recalled text; drop findings whose evidence is not a verbatim quote."""
    normalized = [(_norm(i), _source_path(i)) for i in items]
    grounded = []
    for f in findings:
        if not isinstance(f, dict):
            continue
        evidence = _norm(f.get("evidence") or "")
        if len(evidence) < MIN_EVIDENCE_CHARS:
            continue
        matches = [src for text, src in normalized if evidence in text]
        if not matches:
            continue  # not a verbatim quote of recalled memory
        severity = str(f.get("severity", "FLAG")).upper()
        if severity not in SEVERITIES:
            severity = "FLAG"
        source = next((m for m in matches if m), None) or _locate_in_data(evidence)
        if source is None:
            source = UNCITED
            severity = SEVERITIES[max(SEVERITIES.index(severity) - 1, 0)]
        grounded.append({**f, "source": source, "severity": severity})
    return _one_per_source(grounded)


def _one_per_source(findings: list[dict]) -> list[dict]:
    """Keep the most severe finding for each distinct source, most severe first."""
    best: dict[str, dict] = {}
    for f in findings:
        cur = best.get(f["source"])
        if cur is None or SEVERITIES.index(f["severity"]) > SEVERITIES.index(cur["severity"]):
            best[f["source"]] = f
    return sorted(best.values(), key=lambda f: -SEVERITIES.index(f["severity"]))


async def review(diff_text: str, checkpoint_id: str | None = None, use_memory: bool = True) -> dict:
    """Review a diff and return a dict with verdict, summary and findings."""
    parts = []
    intent = get_intent(checkpoint_id) if checkpoint_id else ""
    if intent:
        parts.append(f"## Author intent (Entire checkpoint {checkpoint_id})\n{intent}")
    items: list[str] = []
    if use_memory:
        queries = await build_queries(diff_text, intent)
        memory, items = await recall_for_queries(queries)
        if not items:
            print(NO_MEMORY_MSG)
            return {"verdict": "PASS", "summary": f"{NO_MEMORY_MSG}; no memory-backed findings.", "findings": []}
        parts.append(f"## Recalled team memory\n{memory}")
    else:
        parts.append("## Recalled team memory\n(memory disabled)")
    parts.append(f"## Diff\n{diff_text}")

    response = await litellm.acompletion(
        model=os.getenv("LLM_MODEL", "gpt-4o-mini"),
        api_key=os.getenv("LLM_API_KEY"),
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": "\n\n".join(parts)},
        ],
        response_format={"type": "json_object"},
    )
    result = json.loads(response.choices[0].message.content)
    raw_findings = result.get("findings")
    if not isinstance(raw_findings, list):
        raw_findings = []
    if use_memory:
        findings = ground_findings(raw_findings, items)
    else:  # baseline run: nothing to cite, so nothing can be grounded
        findings = [
            {**f, "source": UNCITED, "severity": "INFO"} for f in raw_findings if isinstance(f, dict)
        ]
    result["findings"] = findings
    # Verdict follows the surviving findings, not the LLM's claim.
    top = max((SEVERITIES.index(f["severity"]) for f in findings), default=-1)
    result["verdict"] = {-1: "PASS", 0: "PASS", 1: "FLAG", 2: "BLOCK"}[top]
    if findings and top == 0:
        result["verdict"] = "FLAG"
    return result
