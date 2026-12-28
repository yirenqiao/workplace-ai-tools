"""Makes stratadb/words/sudachi_ja.json from the synonym dictionary of SudachiDict (Apache-2.0, Works Applications Co., Ltd.).

    python scripts/make_synonyms.py synonyms.txt
    (https://github.com/WorksApplications/SudachiDict/blob/develop/src/main/text/synonyms.txt)

Kept: nouns only, and only words that stand in exactly one group (a word with two meanings would join two groups).
"""
import csv
import json
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path

groups = defaultdict(list)
for row in csv.reader(open(sys.argv[1], encoding="utf-8")):
    if len(row) < 9 or row[1] != "1" or row[2] == "2":          # 1 = noun; 2 = must not be used for expansion
        continue
    word = unicodedata.normalize("NFKC", row[8]).lower().replace(" ", "")
    if len(word) > 1:
        groups[row[0]].append(word)
seen = defaultdict(set)
for g, words in groups.items():
    for w in words:
        seen[w].add(g)
out = []
for g, words in groups.items():
    keep = list(dict.fromkeys(w for w in words if len(seen[w]) == 1))
    if len(keep) > 1:
        out.append(keep)
path = Path(__file__).resolve().parents[1] / "stratadb/words/sudachi_ja.json"
path.parent.mkdir(exist_ok=True)
path.write_text("[\n" + ",\n".join(json.dumps(x, ensure_ascii=False, separators=(",", ":")) for x in out) + "\n]\n", encoding="utf-8")
print(len(out), "groups", path.stat().st_size // 1024, "KB")
