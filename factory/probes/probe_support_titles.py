"""S3-019/020/021: runs inside the stage-3 image. The ceo vectors with each executive
title's phrases in place of ceo's, and a differential against the editor's own rule.

    docker run --rm -v PROBES:/probe:ro -v VECTORS:/vectors.jsonl:ro -v SAMPLE:/c1:ro IMAGE \\
        python /probe/probe_support_titles.py
"""
import glob
import json
import re
import sys

from dossier.research.support import Company, supported_value

sys.path.append('/probe')
import appendixa as o  # noqa: E402
from stage3 import TITLE_PHRASES, TITLES, title_value  # noqa: E402

CEO = re.compile(r"chief executive officer|chief executive|\bCEO\b", re.I)


def swap(text, title):
    long, short = TITLE_PHRASES[title]
    return CEO.sub(lambda m: short if m.group(0).upper() == "CEO" else long, text)


rows = [json.loads(line) for line in open('/vectors.jsonl') if line.strip()]
used = bad = split = leaked = checks = 0
for i, r in enumerate(rows, 1):
    if "ceo" not in r["expected"]:
        continue
    used += 1
    company = Company(r["domain"])
    for title in TITLES:
        text = swap(r["excerpt"], title)
        want = r["expected"]["ceo"]
        mine = title_value(text, title, r["domain"])
        got = supported_value(text, title, company)
        checks += 1
        if got != mine:
            split += 1
            print("PRODUCT/ORACLE DIFFER", i, title, repr(got), repr(mine), repr(text))
        if got != want:
            bad += 1
            print("VECTOR", i, title, "want", repr(want), "product", repr(got), "oracle", repr(mine), repr(text))
        for other in [t for t in TITLES if t != title] + ["ceo"]:
            if CEO.search(r["excerpt"]) and supported_value(text, other, company) is not None \
                    and not re.search(r"\b(CEO|CFO|COO|CTO)\b.*\b(CEO|CFO|COO|CTO)\b", text):
                leaked += 1
                print("OTHER TITLE", i, title, "->", other, repr(text))
print(f"{used} ceo vectors x 3 titles = {checks} checks: {bad} differ from the substituted vector, "
      f"{split} product/oracle differences, {leaked} candidates for another title")
sentences = []
for path in glob.glob('/c1/*.json'):
    if path.endswith(('key.json', 'traits.json')):
        continue
    data = json.load(open(path))
    for p in data['pages']:
        for text in (p['text'], p.get('static_text') or ''):
            sentences += [(data['domain'], s) for s in o.sentences(text)]
extra = [(d, swap(s, t)) for d, s in sentences if CEO.search(s) for t in TITLES]
diff = judged = found = 0
for d, s in sentences + extra:
    company = Company(d)
    for title in TITLES:
        a, b = title_value(s, title, d), supported_value(s, title, company)
        judged += 1
        found += b is not None
        if a != b:
            diff += 1
            if diff <= 10:
                print("DIFF", d, title, "oracle", repr(a), "product", repr(b), repr(s[:200]))
print(f"differential: {len(sentences) + len(extra)} sentences x 3 titles = {judged} judgements, "
      f"{found} supported, {diff} differences")
sys.exit(1 if split or diff else 0)
