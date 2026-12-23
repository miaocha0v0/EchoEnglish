# -*- coding: utf-8 -*-
"""词库聚合与索引：把词条、变形、音标、释义、搭配统一成查询接口。"""
import re

from lex_nouns import NOUNS
from lex_other import VERBS, ADJS, ADVERBS, FUNCS, EXTRA_ALIASES

GRADE_LABEL = {1: "B级", 2: "A级", 3: "CET-4", 4: "CET-6", 5: "IELTS"}


def regular_verb_forms(w):
    """按规则生成规则动词的第三人称单数、过去式、过去分词、现在分词。"""
    low = w.lower()
    # 第三人称单数
    if low.endswith(("s", "x", "z", "ch", "sh", "o")):
        s3 = w + "es"
    elif low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        s3 = w[:-1] + "ies"
    else:
        s3 = w + "s"
    # 过去式 / 过去分词
    if low.endswith("e"):
        past = w + "d"
    elif low.endswith("y") and len(low) > 1 and low[-2] not in "aeiou":
        past = w[:-1] + "ied"
    else:
        past = w + "ed"
    # 现在分词
    if low.endswith("ie"):
        ing = w[:-2] + "ying"
    elif low.endswith("e") and not low.endswith(("ee", "ye", "oe")):
        ing = w[:-1] + "ing"
    else:
        ing = w + "ing"
    return s3, past, past, ing


def verb_forms(entry):
    s3, past, pp, ing = regular_verb_forms(entry["w"])
    return {
        "s3": entry.get("s3") or s3,
        "past": entry.get("past") or past,
        "pp": entry.get("pp") or pp,
        "ing": entry.get("ing") or ing,
    }


def noun_forms(entry):
    return {"pl": entry.get("pl")}


def adj_forms(entry):
    w = entry["w"]
    return {
        "comp": entry.get("comp") or ("more " + w),
        "sup": entry.get("sup") or ("most " + w),
    }


# 补充专有名词 / 常见专名
PROPER = [
    {"w": "Tom", "p": "/tɒm/", "zh": "汤姆（男子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Jack", "p": "/dʒæk/", "zh": "杰克（男子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Mary", "p": "/ˈmeəri/", "zh": "玛丽（女子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Lily", "p": "/ˈlɪli/", "zh": "莉莉（女子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Lucy", "p": "/ˈluːsi/", "zh": "露西（女子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Mike", "p": "/maɪk/", "zh": "迈克（男子名）", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "English", "p": "/ˈɪŋɡlɪʃ/", "zh": "英语；英语的；英国的", "grade": 1, "kind": "name", "note": "作“英语”讲时不可数。", "collocs": [("spoken English", "英语口语"), ("in English", "用英语")]},
    {"w": "Chinese", "p": "/ˌtʃaɪˈniːz/", "zh": "汉语；中国人；中国的", "grade": 1, "kind": "name", "note": "复数形式与原形相同：two Chinese 两个中国人。", "collocs": []},
    {"w": "China", "p": "/ˈtʃaɪnə/", "zh": "中国", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Beijing", "p": "/ˌbeɪˈdʒɪŋ/", "zh": "北京", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "Great Wall", "p": "/ˌɡreɪt ˈwɔːl/", "zh": "长城", "grade": 1, "kind": "name", "note": "", "collocs": []},
    {"w": "AI", "p": "/ˌeɪ ˈaɪ/", "zh": "人工智能（artificial intelligence 的缩写）", "grade": 4, "kind": "name", "note": "", "collocs": []},
]

# 合并并按单词分组（同一个词可能兼有多种词性：answer n./v. 等）
ALL = NOUNS + VERBS + ADJS + ADVERBS + FUNCS + PROPER

ALL_BY_KEY = {}
for _e in ALL:
    _k = _e["w"].lower()
    ALL_BY_KEY.setdefault(_k, [])
    # 同一词性同一条目不重复添加
    if not any(x["kind"] == _e["kind"] and x.get("zh") == _e.get("zh") for x in ALL_BY_KEY[_k]):
        ALL_BY_KEY[_k].append(_e)

ENTRIES = {_k: _v[0] for _k, _v in ALL_BY_KEY.items()}       # 主词条
VERB_MAP = {_e["w"].lower(): _e for _e in VERBS}             # 动词专用（生成器变形用）
NOUN_MAP = {_e["w"].lower(): _e for _e in NOUNS}

# 索引：所有变形 -> (entry, 变形标签)
INDEX = {}


def _put(form, entry, label=""):
    if not form:
        return
    k = form.lower()
    if k not in INDEX:
        INDEX[k] = (entry, label)


for _k, _elist in ALL_BY_KEY.items():
    for _e in _elist:
        _put(_e["w"], _e, "")
        if _e["kind"] == "n":
            _f = noun_forms(_e)
            if _f["pl"]:
                _put(_f["pl"], _e, "复数")
        elif _e["kind"] == "v":
            _f = verb_forms(_e)
            _put(_f["s3"], _e, "第三人称单数")
            _put(_f["past"], _e, "过去式")
            _put(_f["pp"], _e, "过去分词")
            _put(_f["ing"], _e, "现在分词")
        elif _e["kind"] == "adj":
            _f = adj_forms(_e)
            if _e.get("comp"):
                _put(_e["comp"], _e, "比较级")
            if _e.get("sup"):
                _put(_e["sup"], _e, "最高级")

# 手动补充的别名（优先级低于自动索引）
for _form, (_lemma, _label) in EXTRA_ALIASES.items():
    if _form.lower() not in INDEX and _lemma.lower() in ENTRIES:
        INDEX[_form.lower()] = (ENTRIES[_lemma.lower()], _label)


def norm_token(tok):
    """去掉标点，返回 (小写查询键, 是否所有格)。"""
    t = tok.strip()
    if not t:
        return "", False
    possessive = False
    if re.search(r"[A-Za-z]'s$", t) or re.search(r"s'$", t):
        possessive = True
        t = re.sub(r"'s$", "", t)
        t = re.sub(r"s'$", "s", t)
    t = t.strip("'\"“”‘’.,!?;:()[]{}—–-…")
    return t.lower(), possessive


def _clean_zh(entry):
    zh = entry.get("zh", "")
    return zh


def lookup(token):
    """查询一个单词/变形，返回展示用记录字典（同一单词的多种词性会合并）；找不到返回 None。"""
    key, possessive = norm_token(token)
    if not key:
        return None
    hit = INDEX.get(key)
    if not hit:
        return None
    entry, label = hit
    lemma_key = entry["w"].lower()
    group = ALL_BY_KEY.get(lemma_key, [entry])
    primary = group[0]

    pos_map = {"n": "n.", "v": "v.", "adj": "adj.", "adv": "", "name": ""}
    senses = []
    forms = []
    notes = []
    collocs = []
    seen_c = set()
    for e in group:
        kind = e["kind"]
        zh = _clean_zh(e)
        pos = pos_map.get(kind, "")
        s = (pos + " " + zh) if kind in ("n", "v", "adj") else zh
        if s not in senses:
            senses.append(s)
        if e.get("note") and e["note"] not in notes:
            notes.append(e["note"])
        for c in e.get("collocs", []):
            if c[0] not in seen_c:
                seen_c.add(c[0])
                collocs.append(c)
        if kind == "n":
            pl = e.get("pl")
            if pl:
                forms.append(("复数", pl))
        elif kind == "v":
            f = verb_forms(e)
            if (e.get("w"), "v") not in [(x[0], x[1]) for x in forms]:
                forms.append((e["w"], "v", f))
        elif kind == "adj" and (e.get("comp") or e.get("sup")):
            f = adj_forms(e)
            forms.append(("比较级", f["comp"]))
            forms.append(("最高级", f["sup"]))

    # 把动词变形整理成展示文本（仅保留 (标签, 文本) 二元组）
    display_forms = [f for f in forms if len(f) == 2 and isinstance(f[1], str)]
    verb_groups = [f[2] for f in forms if len(f) == 3]
    if not verb_groups and len(group) == 1 and primary["kind"] == "v":
        f = verb_forms(primary)
        verb_groups = [f]
    if len(group) == 1 and verb_groups:
        f = verb_groups[0]
        display_forms = [("第三人称单数", f["s3"]), ("过去式", f["past"]),
                         ("过去分词", f["pp"]), ("现在分词", f["ing"])]
    elif verb_groups:
        for f in verb_groups:
            display_forms.append(("动词变形", "三单 %s · 过去式 %s · 过去分词 %s · 现在分词 %s" % (f["s3"], f["past"], f["pp"], f["ing"])))

    primary = group[0]
    grade_num = min(e.get("grade", 1) for e in group)
    # 若命中的是变形，展示词形标签
    match_label = label
    return {
        "word": primary["w"],
        "key": lemma_key,
        "phonetic": primary.get("p", ""),
        "senses": senses,
        "sense": "；".join(senses),
        "kind": primary["kind"],
        "kinds": [e["kind"] for e in group],
        "grade": GRADE_LABEL.get(grade_num, ""),
        "forms": display_forms,
        "form_label": match_label,
        "match_forms": match_label,
        "note": "  ".join(notes),
        "collocs": collocs,
        "possessive": possessive,
        "lemma": lemma_key,
        "token": token,
    }


def exists(token):
    key, _ = norm_token(token)
    return key in INDEX


def stats():
    return {"entries": len(ENTRIES), "index": len(INDEX)}


if __name__ == "__main__":
    print(stats())
    for w in ["studied", "children", "looking", "better", "teacher's", "TV", "energy", "took", "was"]:
        r = lookup(w)
        print(w, "->", (r["word"], r["match_forms"], r["sense"]) if r else None)