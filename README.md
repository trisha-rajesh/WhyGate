# WhyGate

Built for Agentic AI Hackathon 2.0, powered by Cognee and Entire. A memory-backed pull request reviewer for **Track 4: AI Code Review and Governance**.

WhyGate reads a PR diff together with the *intent* behind it, checks both against what your team already knows (past incidents, engineering standards, earlier review comments), and returns a verdict of **PASS**, **FLAG** or **BLOCK**. Every finding is backed by a citation quoted verbatim from your own records.

## The problem

AI-assisted code arrives in a pull request as a diff and nothing else. The reviewer can see *what* changed but not *why* it was written: what the author asked the agent for, what trade-offs were considered, what was ruled out. Without that context, risky changes look plausible and slip through. A reviewer who has never lived through the last outage also has no reason to notice that a new retry loop repeats the mistake that caused it.

Generic AI reviewers don't fix this. They have no memory of your incidents or standards, so their feedback is generic and can't be traced to anything you can verify.

## How it works

1. **Diff plus intent.** WhyGate takes the PR diff and, optionally, an [Entire](https://entire.io) checkpoint ID. The checkpoint supplies the author's intent: the AI session behind the change.
2. **Recall against memory.** Intent-derived queries are run against [Cognee](https://www.cognee.ai) memory containing past incidents, team standards and review comments. Retrieval returns raw chunks of those documents.
3. **Verdict.** An LLM judges the change and returns **PASS**, **FLAG** or **BLOCK** with a list of findings.
4. **Citations computed in code.** The model does not get to invent evidence. Each finding's citation is checked in code against the retrieved chunks, and only text that appears verbatim in them is shown as evidence. A finding with no verifiable source is labelled `none`.

## Datasets

The starter dataset lives in `data/` and is loaded into memory by `python memory_app.py load`:

| File | Contents |
| --- | --- |
| `data/incident_2026-03-retry-storm.md` | Post-incident note on a March 2026 retry storm |
| `data/standards.md` | Team engineering standards |
| `data/review_comments.md` | Past review comments |

To use your own history, replace or add files in `data/` and run `load` again.

## Setup

Requires **Python 3.12**.

```bash
python3.12 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root:

```
LLM_PROVIDER=<your provider>
LLM_API_KEY=<your API key>
```

**Never commit `.env`.** It holds your API key and is listed in `.gitignore`.

## Demo

Load the datasets into memory:

```bash
python memory_app.py load
```

Then, in a **fresh terminal** (activate the virtualenv again):

**1. Risky PR, with intent and memory → BLOCK**

```bash
python memory_app.py review samples/risky_pr.diff --checkpoint <checkpoint-id>
```

The diff matches the failure pattern from the retry-storm incident and violates the standards. WhyGate returns BLOCK and quotes the incident and standard verbatim.

**2. Safe PR → PASS**

```bash
python memory_app.py review samples/safe_pr.diff
```

No conflict with past incidents or standards, so the change passes.

**3. Same risky PR without memory → generic, uncited**

```bash
python memory_app.py review samples/risky_pr.diff --no-memory
```

With recall switched off, the review is generic and every finding shows `source: none`. This is the baseline that memory improves on.

## How we used Entire

Entire records the AI session behind each commit as a checkpoint, which is where WhyGate gets its author intent. One checkpoint also records a decision that shaped the design.

**Decision checkpoint: `<DECISION_CHECKPOINT_ID>`**

Our first reviewer recalled context through Cognee's synthesized answers: the memory layer returned a written summary of what it knew. That lost provenance. The summary paraphrased the incident and standards, so the reviewer could no longer point to the exact words in the source, and the citations were not verifiable.

We replaced synthesized recall with **raw-chunk retrieval**. The reviewer now retrieves the original text chunks, and citations are computed in code against them, so every quote is verbatim and traceable to a source file. This is the change in the commit "Reviewer: cite from raw chunks, not synthesized recall." The checkpoint preserves the session where we found the problem and made that call.

## Project layout

```
memory_app.py      CLI: load, ask, review
reviewer.py        Recall, verdict and citation logic
entire_adapter.py  Reads author intent from an Entire checkpoint
data/              Incident, standards and review-comment datasets
samples/           risky_pr.diff and safe_pr.diff for the demo
```
