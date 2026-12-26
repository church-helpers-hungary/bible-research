#!/usr/bin/env python3
"""Fail when a relative link or image in a Markdown file points to nothing. Records written during
the work (docs/plans, docs/worklogs, docs/research, docs/history) may name files that were never
published, so they are not checked."""
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP = ("docs/plans/", "docs/worklogs/", "docs/research/", "docs/history/", "evaluation/experiments/results/")


def anchors(p: Path) -> set[str]:
    heads = re.findall(r"^#+ (.+)$", p.read_text(), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in heads}


bad = []
for md in sorted(ROOT.rglob("*.md")):
    rel = md.relative_to(ROOT).as_posix()
    if rel.startswith(SKIP) or "node_modules" in rel:
        continue
    text = md.read_text()
    for link in re.findall(r"\]\(([^)\s]+)\)", text) + re.findall(r'src="([^"]+)"', text):
        if re.match(r"[a-z]+:", link):
            continue
        path, _, frag = link.partition("#")
        target = (md.parent / path).resolve() if path else md
        if not target.exists():
            bad.append(f"{rel}: {link}")
        elif frag and target.suffix == ".md" and frag not in anchors(target):
            bad.append(f"{rel}: no heading for {link}")
print("\n".join(bad) or "links ok")
sys.exit(bool(bad))
