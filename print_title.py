from pathlib import Path

NOTE_PATH = Path(__file__).parent / "data" / "incident_2026-03-retry-storm.md"


def get_title(path):
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("# "):
            return line[2:].strip()
    raise ValueError(f"No '# ' title found in {path}")


if __name__ == "__main__":
    print(get_title(NOTE_PATH))
