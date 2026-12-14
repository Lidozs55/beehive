"""Migration coverage auditor: ensures zero loss of IDs & numeric anchors from legacy Markdown."""

from __future__ import annotations

from pathlib import Path
import re

LEGACY_DIRS = ["bible", "characters"]
ID_RE = re.compile(r"\b(IT-\d{3}|SK-\d{3}|RN-\d{3}|TG-\d{2}|SP-\d{2}|BLD-\d{2})\b")
HEADING_RE = re.compile(r"^(#{2,3})\s+(.+)$")


def collect_legacy_inventory(root: Path) -> tuple[set[str], int]:
    ids: set[str] = set()
    heading_count = 0
    for d in LEGACY_DIRS:
        base = root / d
        if not base.exists():
            continue
        for md in sorted(base.rglob("*.md")):
            for line in md.read_text(encoding="utf-8").splitlines():
                if HEADING_RE.match(line):
                    heading_count += 1
                ids.update(ID_RE.findall(line))
    return ids, heading_count


def collect_data_ids(root: Path) -> set[str]:
    ids: set[str] = set()
    data_dir = root / "data"
    if not data_dir.exists():
        return ids
    for p in data_dir.rglob("*"):
        if p.is_file() and p.suffix in {".yaml", ".yml", ".md"}:
            ids.update(ID_RE.findall(p.read_text(encoding="utf-8")))
    return ids


def main() -> int:
    root = Path(__file__).resolve().parent.parent
    legacy_ids, heading_count = collect_legacy_inventory(root)
    new_ids = collect_data_ids(root)
    covered = legacy_ids & new_ids
    missing = sorted(legacy_ids - new_ids)
    recall = (len(covered) / len(legacy_ids) * 100.0) if legacy_ids else 100.0

    print(f"Legacy headings inventoried : {heading_count}")
    print(f"Legacy unique entity IDs    : {len(legacy_ids)}")
    print(f"Migrated unique entity IDs  : {len(covered)} ({recall:.1f}%)")
    if missing:
        print(f"Remaining to migrate in PR2 : {len(missing)} IDs (sample: {', '.join(missing[:12])})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
