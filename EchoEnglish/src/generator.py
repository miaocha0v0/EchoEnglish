# -*- coding: utf-8 -*-
"""句子生成引擎：基于「情景语料模板」生成真实、自然、难度递进的英语句子。

- 语料来源：gen_scenes.py 中的情景模板（作者写好的真实句子骨架 + 语义匹配的变量槽）
  以及 gen_data.CURATED 精选句；
- 难度：B级(1) / A级(2) / 四级(3) / 六级(4) / 雅思(5)，每个等级使用专属句法结构，
  并从词数区间上进一步区分短句 / 中句 / 长句；
- 返回结构：text / zh / grammar{pattern, tense, notes, chunks} / level / tier / source / word_count。
"""
import random
import re

from gen_data import LEVELS, LEVEL_ORDER
from gen_scenes import TEMPLATES

# =====================================================================
# 每个等级 × 长度的词数区间（同一等级内短 < 中 < 长；难度越高整体越长）
# =====================================================================
TIER_RANGE_BY_GRADE = {
    1: {"short": (5, 10), "medium": (9, 15), "long": (14, 24)},
    2: {"short": (6, 10), "medium": (9, 16), "long": (12, 28)},
    3: {"short": (7, 13), "medium": (10, 22), "long": (14, 36)},
    4: {"short": (8, 16), "medium": (12, 26), "long": (18, 42)},
    5: {"short": (10, 17), "medium": (15, 28), "long": (18, 46)},
}

# 兼容旧代码
TIER_RANGE = {"short": (5, 10), "medium": (10, 17), "long": (17, 46)}

# =====================================================================
# 语法点说明（按时态/结构键自动附加到要点解析）
# =====================================================================
TENSE_NOTE = {
    "ps": "一般现在时表示经常性、习惯性的动作或客观事实。主语为第三人称单数时，实义动词要加 -s/-es；否定句和疑问句借助 do/does。",
    "pc": "现在进行时由 am/is/are + 现在分词（-ing）构成，表示此刻或现阶段正在进行的动作。",
    "pres_perf": "现在完成时由 have/has + 过去分词构成，表示过去发生的动作对现在造成的影响，或从过去持续到现在的动作。",
    "pres_perf_cont": "现在完成进行时由 have/has been + 现在分词构成，强调动作从过去一直持续到现在，并且可能还会继续。",
    "past": "一般过去时表示过去某个时间发生的动作或存在的状态，动词用过去式；否定句和疑问句借助 did。",
    "pcont": "过去进行时由 was/were + 现在分词构成，表示过去某一时刻或某一段时间正在进行的动作。",
    "past_perf": "过去完成时由 had + 过去分词构成，表示“过去的过去”，即发生在另一个过去动作之前的动作。",
    "will": "一般将来时由 will + 动词原形构成，表示将来要发生的动作或存在的状态。",
    "be_going_to": "be going to + 动词原形表示打算、计划要做的事，或有迹象表明将要发生的事。",
    "can": "can 是情态动词，后接动词原形，表示能力、许可或可能性。",
    "could": "could 是情态动词，后接动词原形，可表示过去的能力、委婉的请求或可能性；could not 表示“不能；没能”。",
    "should": "should 是情态动词，后接动词原形，表示建议、义务或推测，意为“应该”。",
    "must": "must 是情态动词，后接动词原形，表示“必须”或肯定的推测。",
    "may": "may 是情态动词，后接动词原形，表示许可或可能性，意为“可以；可能”。",
    "might": "might 是情态动词，后接动词原形，表示可能性（比 may 更不确定），意为“可能”。",
    "would": "would 是情态动词，后接动词原形，可表示过去将来、意愿或礼貌的请求。",
    "used_to": "used to + 动词原形表示“过去常常做某事”，暗示现在已不再这样。",
    "passive_past": "一般过去时的被动语态由 was/were + 过去分词构成，表示主语是过去动作的承受者。",
    "passive_pres": "一般现在时的被动语态由 am/is/are + 过去分词构成，表示经常性或客观存在的被动动作。",
    "passive_perf": "现在完成时的被动语态由 have/has been + 过去分词构成，表示已经被完成的被动动作。",
    "passive_modal": "含情态动词的被动语态由“情态动词 + be + 过去分词”构成，如 should be encouraged。",
    "if1": "if 引导的真实条件句遵循“主将从现”：主句用一般将来时或情态动词，if 从句用一般现在时。",
    "relative": "定语从句放在先行词之后，由 who / which / that 等引导；关系代词在从句中作主语时不能省略，作宾语时可以省略。",
    "nonrestrictive": "非限制性定语从句用逗号与主句隔开，对先行词作补充说明，不能用 that 引导。",
    "object_clause": "宾语从句要用陈述语序（引导词 + 主语 + 谓语），不能把助动词或 be 动词提到主语前面。",
    "so_that": "so + 形容词/副词 + that 从句，表示“如此……以至于……”，that 引导结果状语从句。",
    "not_until": "not ... until ... 表示“直到……才……”，主句谓语用否定形式。",
    "participle": "分词短语作状语时，其逻辑主语必须与主句主语一致；完成式 having done 表示该动作发生在主句动作之前。",
    "inversion": "否定词（never / not only / only + 状语等）位于句首时，主句要用部分倒装：把助动词、情态动词或 be 动词提到主语之前。",
    "subjunctive": "虚拟语气表示与事实相反或不可能实现的假设，谓语动词要用特定的过去形式（如 were / had done / would do）。",
    "cleft": "强调句型：It is/was + 被强调部分 + that/who + 句子其余部分；去掉 It is/was ... that 后，句子仍然完整。",
    "despite": "despite / in spite of 是介词短语，后接名词或动名词；although / though 是连词，后接句子。",
    "should_have": "should have + 过去分词表示“本应该做某事（但实际没做）”，含有责备或遗憾的语气。",
    "comparative": "“the + 比较级 ..., the + 比较级 ...”表示“越……就越……”。",
    "academic": "这是学术写作中常见的客观表达，语气正式、信息密度高，适合议论文和学术场景。",
}


def count_words(text):
    return len([w for w in text.replace(",", " ").split() if re.search(r"[A-Za-z]", w)])


def _cap_first(text):
    return text[:1].upper() + text[1:] if text else text


def _render_pair(tpl, rng):
    """同一组槽位取值同时渲染英文与中文，保证两句语义一一对应。"""
    slots = tpl.get("slots") or {}
    vals_en, vals_zh = {}, {}
    for name, pool in slots.items():
        en, zh = rng.choice(pool)
        vals_en[name] = en
        vals_zh[name] = zh
    en = _cap_first(tpl["en"].format(**vals_en).strip())
    zh = tpl["zh"].format(**vals_zh).strip()
    return en, zh


def _notes_for(tpl):
    notes = []
    base = TENSE_NOTE.get(tpl.get("tk") or "")
    if base:
        notes.append(base)
    for n in tpl.get("notes") or []:
        if n and n not in notes:
            notes.append(n)
    return notes


def _chunks_for(tpl):
    """搭配列表返回 [[英文, 中文], ...]，保持模板中给出的顺序。"""
    out, seen = [], set()
    for c in tpl.get("chunks") or []:
        en = (c[0] or "").strip()
        if en and en.lower() not in seen:
            seen.add(en.lower())
            out.append([en, c[1] if len(c) > 1 else ""])
    return out


def _wrap(tpl, text, zh, level_key, tier):
    return {
        "text": text, "zh": zh,
        "grammar": {
            "pattern": tpl.get("pattern", ""),
            "tense": tpl.get("tense", ""),
            "notes": _notes_for(tpl),
            "chunks": _chunks_for(tpl),
        },
        "level": level_key, "tier": tier,
        "source": "curated" if tpl.get("curated") else "scene",
        "word_count": count_words(text),
        "template_id": id(tpl),
    }


def generate(level_key="A", length="random", rng=None, avoid=None):
    """生成一个句子。length ∈ short/medium/long/random；avoid 可传最近已出现的句子文本集合。"""
    if rng is None:
        rng = random
    if level_key not in LEVELS:
        level_key = "A"
    grade = LEVELS[level_key]["grade"]
    if length not in ("short", "medium", "long"):
        tier = rng.choice(["short", "medium", "long"])
    else:
        tier = length
    lo, hi = TIER_RANGE_BY_GRADE[grade][tier]
    avoid_set = set(avoid or ())
    pool = [t for t in TEMPLATES if t["g"] == grade and t["tier"] == tier]
    if not pool:
        pool = [t for t in TEMPLATES if t["g"] == grade]
    if not pool:
        pool = list(TEMPLATES)

    best = None      # (字数偏离程度, item)
    attempts = 0
    seen_ok = 0
    while attempts < 200:
        attempts += 1
        tpl = rng.choice(pool)
        text, zh = _render_pair(tpl, rng)
        wc = count_words(text)
        dist = 0 if lo <= wc <= hi else min(abs(wc - lo), abs(wc - hi))
        if lo <= wc <= hi:
            if text in avoid_set and seen_ok < 90:
                seen_ok += 1
                continue
            return _wrap(tpl, text, zh, level_key, tier)
        if best is None or dist < best[0]:
            best = (dist, _wrap(tpl, text, zh, level_key, tier))
    if best is not None:
        return best[1]
    # 理论上不会到这里
    tpl = rng.choice(pool)
    text, zh = _render_pair(tpl, rng)
    return _wrap(tpl, text, zh, level_key, tier)


if __name__ == "__main__":
    r = random.Random(11)
    for lv in LEVEL_ORDER:
        print("=" * 20, lv, LEVELS[lv]["name"])
        for ln in ("short", "medium", "long"):
            for _ in range(3):
                s = generate(lv, ln, r)
                print(" [%s %d词] %s" % (ln, s["word_count"], s["text"]))
                print("        ", s["zh"])
                print("        句型:", s["grammar"]["pattern"], "| 时态:", s["grammar"]["tense"])