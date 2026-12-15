import argparse
import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

import cognee  # noqa: E402  (must import after .env is loaded)

DATA_DIR = ROOT / "data"
SAMPLES_DIR = os.path.join(os.path.realpath(ROOT), "samples")
DATASET = "starter"


async def load():
    for path in sorted(DATA_DIR.iterdir()):
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8")
        await cognee.remember(f"Source: {path.name}\n\n{text}", dataset_name=DATASET)
        print(f"Loaded {path.name}")


async def ask(question):
    results = await cognee.recall(question)
    for result in results:
        print(result)


async def run_review(diff_path, checkpoint, use_memory):
    from reviewer import review

    # Only diffs stored in samples/ may be reviewed; use just the file name.
    safe_path = os.path.join(SAMPLES_DIR, os.path.basename(diff_path))
    if not os.path.isfile(safe_path):
        raise SystemExit(f"Diff not found in {SAMPLES_DIR}: {os.path.basename(diff_path)}")
    with open(safe_path, encoding="utf-8") as fh:
        diff_text = fh.read()
    result = await review(diff_text, checkpoint_id=checkpoint, use_memory=use_memory)
    print(f"Verdict: {result['verdict']}")
    print(result.get("summary", ""))
    for f in result["findings"]:
        print(f"- {f.get('issue')}  [source: {f.get('source', 'none')}]")
        if f.get("evidence"):
            print(f"    evidence: {f['evidence']}")


def main():
    parser = argparse.ArgumentParser(description="Cognee memory app")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("load", help="Load every file in data/ into memory")
    ask_parser = sub.add_parser("ask", help="Ask a question")
    ask_parser.add_argument("question", nargs="+", help="The question to ask")
    review_parser = sub.add_parser("review", help="Review a diff against memory")
    review_parser.add_argument("diff", help="Path to a diff file")
    review_parser.add_argument("--checkpoint", help="Entire checkpoint ID for author intent")
    review_parser.add_argument("--no-memory", action="store_true", help="Skip cognee recall")
    args = parser.parse_args()

    if args.command == "load":
        asyncio.run(load())
    elif args.command == "review":
        asyncio.run(run_review(args.diff, args.checkpoint, not args.no_memory))
    else:
        asyncio.run(ask(" ".join(args.question)))


if __name__ == "__main__":
    main()
