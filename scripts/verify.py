from pathlib import Path
import argparse
import json
import re
import subprocess
import sys
root = Path(__file__).resolve().parents[1]
parser = argparse.ArgumentParser()
parser.add_argument("--application", action="store_true")
args = parser.parse_args()
manifest = json.loads((root / "environment-manifest.json").read_text(encoding="utf-8"))
errors = []
for name in manifest["required_files"]:
    file = root / name
    if not file.is_file() or not file.stat().st_size:
        errors.append("Missing/empty: " + name)
json.loads((root / ".claude/settings.json").read_text(encoding="utf-8"))
for file in (root / ".claude/agents").glob("*.md"):
    text = file.read_text(encoding="utf-8")
    if not text.startswith("---\n") or len(text.split("---", 2)) < 3:
        errors.append("Invalid agent frontmatter: " + file.name)
        continue
    header = text.split("---", 2)[1]
    for key in ("name", "description", "tools", "model"):
        if not re.search("^" + key + r": .+", header, re.M):
            errors.append("Missing " + key + ": " + file.name)
if len(list((root / ".claude/agents").glob("*.md"))) != 9:
    errors.append("Expected nine agents")
if len(list((root / ".claude/commands").glob("*.md"))) != 10:
    errors.append("Expected ten commands")
fixtures = json.loads((root / "docs/acceptance-cases.json").read_text(encoding="utf-8"))
if not any(c.get("removed") == "" for c in fixtures["cases"]):
    errors.append("Missing empty-string witness fixture")
if errors:
    print("\n".join(errors))
    raise SystemExit(1)
print("PASS: required files, agent fields, JSON and acceptance fixture structure")
print("Not a Claude runtime or application correctness test.")
if args.application:
    if not (root / "pyproject.toml").exists():
        print("FAIL: application not implemented; pyproject.toml missing")
        raise SystemExit(2)
    for command in [
        [sys.executable, "-m", "ruff", "check", "."],
        [sys.executable, "-m", "ruff", "format", "--check", "."],
        [sys.executable, "-m", "mypy", "src"],
        [sys.executable, "-m", "pytest"],
        [sys.executable, "-m", "build"],
        [sys.executable, "-m", "pip", "check"],
    ]:
        print("RUN:", " ".join(command), flush=True)
        result = subprocess.run(command, cwd=root, check=False)
        if result.returncode:
            raise SystemExit(result.returncode)
