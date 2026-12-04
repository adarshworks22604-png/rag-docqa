import re
from collections import defaultdict
from pathlib import Path

methods_by_q = defaultdict(set)
for line in Path("misses.txt").read_text(encoding="utf-8", errors="ignore").splitlines():
    m = re.match(r"\s*MISS \[(.+?)\] (.+)", line)
    if m:
        methods_by_q[m.group(2)].add(m.group(1))

core = {"vector", "keyword", "hybrid"}
common = [q for q, ms in methods_by_q.items() if core <= ms]
print(f"{len(common)} questions missed by vector, keyword and hybrid:\n")
for q in common:
    print("-", q)