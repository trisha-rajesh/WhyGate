"""Review a diff against recalled team memory and return a verdict."""
import json
import os

import cognee
import litellm

from entire_adapter import get_intent

VERDICTS = {"PASS", "FLAG", "BLOCK"}

SYSTEM_PROMPT = """You are a code reviewer enforcing team standards and learning from past incidents and review comments.
You get a diff, optionally the author's intent, and optionally recalled team memory.
Respond with JSON only, in this shape:
{"verdict": "PASS" | "FLAG" | "BLOCK",
 "summary": "<one sentence>",
 "findings": [{"issue": "<what is wrong>", "source": "<file name of the memory document supporting it, e.g. standards.md>", "evidence": "<short quote or rule number>"}]}
Rules:
- BLOCK for violations of a standard or a pattern tied to a past incident; FLAG for concerns worth a human look; PASS when there are none.
- Every finding MUST cite a source file taken from the "Source:" lines of the recalled memory. Never invent sources.
- If memory was not provided or does not support a concern, use source "none" and no more than FLAG.
- PASS must have an empty findings list."""


QUERY_PROMPT = """You prepare search queries for a team-memory store (past incidents, coding standards, review comments).
You get a code diff and optionally the author's stated intent. Identify the risky patterns in the diff
(e.g. unbounded retries, missing timeouts, SQL built from strings, secrets in code, swallowed errors) in light of the intent,
then write 2 or 3 SHORT search queries (under 12 words each) that would retrieve relevant memory, for example:
"past incidents involving unbounded retries" and "standards for outbound call retries".
Mix incident-style and standards-style queries. Do not paste code into queries.
Respond with JSON only: {"queries": ["...", "..."]}"""

MAX_QUERIES = 3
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
        return []
    queries = [q.strip()[:MAX_QUERY_CHARS] for q in raw if isinstance(q, str) and q.strip()]
    return queries[:MAX_QUERIES]


async def recall_for_queries(queries: list[str]) -> str:
    """Run cognee.recall once per query and return the de-duplicated results, grouped by query."""
    seen = set()
    sections = []
    for query in queries:
        results = []
        for r in await cognee.recall(query):
            text = str(r)
            if text not in seen:
                seen.add(text)
                results.append(text)
        if results:
            sections.append(f"### Query: {query}\n" + "\n\n".join(results))
    return "\n\n".join(sections) or "(nothing recalled)"


async def review(diff_text: str, checkpoint_id: str | None = None, use_memory: bool = True) -> dict:
    """Review a diff and return a dict with verdict, summary and findings."""
    parts = []
    intent = get_intent(checkpoint_id) if checkpoint_id else ""
    if intent:
        parts.append(f"## Author intent (Entire checkpoint {checkpoint_id})\n{intent}")
    if use_memory:
        queries = await build_queries(diff_text, intent)
        memory = await recall_for_queries(queries)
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
    if result.get("verdict") not in VERDICTS:
        result["verdict"] = "FLAG"
    result.setdefault("findings", [])
    return result
