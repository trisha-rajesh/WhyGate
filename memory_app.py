import argparse
import asyncio
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).parent
load_dotenv(ROOT / ".env")

import cognee  # noqa: E402  (must import after .env is loaded)

DATA_DIR = ROOT / "data"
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


def main():
    parser = argparse.ArgumentParser(description="Cognee memory app")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("load", help="Load every file in data/ into memory")
    ask_parser = sub.add_parser("ask", help="Ask a question")
    ask_parser.add_argument("question", nargs="+", help="The question to ask")
    args = parser.parse_args()

    if args.command == "load":
        asyncio.run(load())
    else:
        asyncio.run(ask(" ".join(args.question)))


if __name__ == "__main__":
    main()
