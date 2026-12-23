# -*- coding: utf-8 -*-
"""自检脚本：抽样生成句子，检查所有单词是否都在词库中、统计长度分布。"""
import random
import re
import sys
import collections

sys.path.insert(0, ".")

from generator import generate
from gen_data import CURATED, LEVEL_ORDER
import lexicon


def tokens_of(text):
    return re.findall(r"[A-Za-z][A-Za-z'\-]*", text)


def main():
    rng = random.Random(42)
    missing = collections.Counter()
    examples = {}
    lengths = collections.defaultdict(list)
    for lv in LEVEL_ORDER:
        for ln in ("short", "medium", "long"):
            for _ in range(300):
                s = generate(lv, ln, rng)
                lengths[(lv, ln)].append(s["word_count"])
                for t in tokens_of(s["text"]):
                    if not lexicon.exists(t):
                        missing[t.lower()] += 1
                        examples.setdefault(t.lower(), s["text"])
    for c in CURATED:
        for t in tokens_of(c["text"]):
            if not lexicon.exists(t):
                missing[t.lower()] += 1
                examples.setdefault(t.lower(), "[CURATED] " + c["text"])
    print("missing count:", len(missing))
    for w, n in missing.most_common():
        print("  %-18s %4d  %s" % (w, n, examples[w][:110]))
    print("--- word count ranges ---")
    for k in sorted(lengths):
        v = lengths[k]
        print(k, "min", min(v), "max", max(v), "avg", round(sum(v) / len(v), 1))


if __name__ == "__main__":
    main()