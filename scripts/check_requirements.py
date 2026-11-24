"""Check REQUIREMENTS.md: every evidence file and every named test must exist
for the days built so far (day number from .zlab-lab). Exit 1 if anything is missing."""
import ast
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def current_day():
    m = re.search(r"day=(\d+)", (ROOT / ".zlab-lab").read_text()) if (ROOT / ".zlab-lab").exists() else None
    return int(m.group(1)) if m else 6


def tests_defined():
    found = set()
    for f in (ROOT / "tests").glob("test_day*.py"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                for item in node.body:
                    if isinstance(item, ast.FunctionDef) and item.name.startswith("test_"):
                        found.add(f"{f.stem}.{node.name}.{item.name}")
    return found


def main():
    day = current_day()
    have = tests_defined()
    rows = [l for l in (ROOT / "REQUIREMENTS.md").read_text(encoding="utf-8").splitlines() if re.match(r"^\| R\d+", l)]
    bad = 0
    print(f"Requirement coverage check (days 1-{day})")
    for row in rows:
        cells = [c.strip() for c in row.strip("|").split("|")]
        rid, rday, req, ev, tests = cells[0], int(cells[1]), cells[2], cells[3], cells[4]
        if rday > day:
            print(f"  {rid} day {rday}  later     {req}")
            continue
        missing = [p for p in re.findall(r"`([^`]+)`", ev) if not (ROOT / p).exists()]
        missing += [t for t in re.findall(r"`([^`]+)`", tests) if t not in have]
        status = "OK" if not missing else "MISSING"
        bad += bool(missing)
        print(f"  {rid} day {rday}  {status:<9} {req}")
        for x in missing:
            print(f"         - not found: {x}")
    print("All requirements for the built days are covered." if not bad else f"{bad} requirement(s) incomplete.")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
