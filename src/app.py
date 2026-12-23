# -*- coding: utf-8 -*-
"""EchoEnglish · 听语英语 —— 桌面端英语听句学习应用（tkinter）。

核心：按难度（B级/A级/四级/六级/雅思）从情景语料中生成真实、自然、长短可选的英语句子，自动朗读；
新句子默认遮盖英文原文（可听、可重听），点「揭幕句子」或按 R 手动揭幕；揭幕后点击任意单词听发音、看音标/释义/词性/变形/用法/搭配；中文翻译默认直接显示，也可一键隐藏；
单词本与收藏本默认遮盖中文（释义、中文翻译、语法解析、短语中文），逐条独立点「👁 揭幕」查看，互不影响；
生词进单词本，句子与短语搭配进收藏本。
"""
import datetime
import json
import os
import random
import re
import sys
import time
import tkinter as tk
from collections import deque
from tkinter import filedialog, messagebox, ttk

from generator import generate
from gen_data import LEVEL_ORDER, LEVELS
import lexicon
from store import Store
from tts import SpeechManager, NEURAL_VOICES, NEURAL_VOICE_IDS, NEURAL_DEFAULT_VOICE

APP_NAME = "EchoEnglish"
APP_TITLE = "EchoEnglish · 听语英语"
APP_VERSION = "1.2.3"

# ---------------------------------------------------------------------------
# 主题
# ---------------------------------------------------------------------------
C = {
    "bg": "#0B1220",
    "sidebar": "#0E1829",
    "card": "#152238",
    "card2": "#1B2C47",
    "card3": "#233753",
    "border": "#263A57",
    "text": "#E9EFF8",
    "text2": "#B4C2D6",
    "muted": "#7E91AB",
    "accent": "#38BDF8",
    "accent2": "#7DD3FC",
    "accent_dark": "#08111F",
    "amber": "#FBBF24",
    "green": "#34D399",
    "red": "#F87171",
    "purple": "#A78BFA",
    "pink": "#F472B6",
}

UI = "Microsoft YaHei UI"
EN = "Segoe UI"

POS_COLOR = {"n.": C["accent"], "v.": C["green"], "adj.": C["amber"], "adv.": C["purple"]}

TIER_NAME = {"short": "短句", "medium": "中句", "long": "长句", "random": "长短随机"}
LENGTH_OPTIONS = [("random", "随机"), ("short", "短句"), ("medium", "中句"), ("long", "长句")]


# ---------------------------------------------------------------------------
# 小工具
# ---------------------------------------------------------------------------
def resource_path(rel):
    """兼容源码运行与 PyInstaller 打包后的资源路径。"""
    base = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
    return os.path.join(base, rel)


def _hover_bind(btn, normal_bg, hover_bg):
    def enter(_e):
        if str(btn["state"]) != "disabled":
            btn.configure(bg=hover_bg)

    def leave(_e):
        if str(btn["state"]) != "disabled":
            btn.configure(bg=normal_bg)

    btn.bind("<Enter>", enter, add="+")
    btn.bind("<Leave>", leave, add="+")


def make_btn(parent, text, command, kind="secondary", size=10, padx=14, pady=7, bold=True, width=None):
    """扁平风格按钮。kind: primary / secondary / ghost / success / danger / amber。"""
    palette = {
        "primary": (C["accent"], C["accent_dark"], "#7DD3FC", "#7DD3FC", C["accent_dark"]),
        "secondary": (C["card2"], C["text"], C["card3"], C["card3"], C["text"]),
        "ghost": (C["card"], C["text2"], C["card2"], C["card2"], C["text"]),
        "success": ("#123B33", C["green"], "#175046", "#175046", C["green"]),
        "danger": ("#3A1D24", C["red"], "#51262F", "#51262F", C["red"]),
        "amber": ("#3D2F10", C["amber"], "#54421A", "#54421A", C["amber"]),
    }
    bg, fg, abg, hbg, afg = palette.get(kind, palette["secondary"])
    b = tk.Button(
        parent, text=text, command=command,
        font=(UI, size, "bold" if bold else "normal"),
        bg=bg, fg=fg, activebackground=abg, activeforeground=afg,
        disabledforeground=C["muted"], relief="flat", bd=0, highlightthickness=0,
        padx=padx, pady=pady, cursor="hand2",
    )
    if width:
        b.configure(width=width)
    _hover_bind(b, bg, hbg)
    return b


def make_badge(parent, text, bg, fg, size=9, padx=8, pady=2):
    return tk.Label(parent, text=text, bg=bg, fg=fg, font=(UI, size, "bold"), padx=padx, pady=pady)


def card_frame(parent, **kw):
    kw.setdefault("bg", C["card"])
    return tk.Frame(parent, bg=kw.pop("bg"), highlightbackground=C["border"], highlightcolor=C["border"],
                    highlightthickness=1, bd=0, **kw)


def clear_children(widget):
    for ch in widget.winfo_children():
        ch.destroy()


def short_time(iso):
    try:
        dt = datetime.datetime.fromisoformat(iso)
        return dt.strftime("%m-%d %H:%M")
    except Exception:
        return iso[:16]


def strip_token(part):
    """去掉单词两端标点，保留内部连字符/撇号。"""
    return re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9]+$", "", part)


# ---------------------------------------------------------------------------
# 分段选择器
# ---------------------------------------------------------------------------
class Segmented(tk.Frame):
    def __init__(self, parent, options, value, on_change, bg=C["card"], size=10, padx=12, pady=6):
        super().__init__(parent, bg=bg)
        self.options = options
        self.value = value
        self.on_change = on_change
        self.buttons = {}
        for key, label in options:
            lbl = tk.Label(self, text=label, font=(UI, size, "bold"), padx=padx, pady=pady, cursor="hand2")
            lbl.pack(side="left", padx=(0, 6))
            lbl.bind("<Button-1>", lambda e, k=key: self._click(k))
            lbl.bind("<Enter>", lambda e, k=key: self._hover(k, True))
            lbl.bind("<Leave>", lambda e, k=key: self._hover(k, False))
            self.buttons[key] = lbl
        self.set(value)

    def _hover(self, key, on):
        if key == self.value:
            return
        self.buttons[key].configure(bg=C["card3"] if on else C["card2"])

    def _click(self, key):
        if key == self.value:
            return
        self.set(key)
        if self.on_change:
            self.on_change(key)

    def set(self, value):
        self.value = value
        for k, lbl in self.buttons.items():
            if k == value:
                lbl.configure(bg=C["accent"], fg=C["accent_dark"])
            else:
                lbl.configure(bg=C["card2"], fg=C["text2"])


# ---------------------------------------------------------------------------
# 可滚动容器
# ---------------------------------------------------------------------------
class ScrollFrame(tk.Frame):
    def __init__(self, parent, bg=C["card"]):
        super().__init__(parent, bg=bg)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vsb = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview, style="Echo.Vertical.TScrollbar")
        self.canvas.configure(yscrollcommand=self.vsb.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vsb.pack(side="right", fill="y")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._win = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(self._win, width=e.width))
        self.canvas.bind("<Enter>", self._bind_wheel)
        self.canvas.bind("<Leave>", self._unbind_wheel)

    def _bind_wheel(self, _e):
        self.canvas.bind_all("<MouseWheel>", self._on_wheel)

    def _unbind_wheel(self, _e):
        self.canvas.unbind_all("<MouseWheel>")

    def _on_wheel(self, e):
        first, last = self.canvas.yview()
        if first <= 0.0 and last >= 1.0:
            return
        self.canvas.yview_scroll(int(-1 * (e.delta / 120) * 3), "units")

    def scroll_top(self):
        self.canvas.yview_moveto(0.0)


# ---------------------------------------------------------------------------
# 可点击单词的句子文本
# ---------------------------------------------------------------------------
class ClickableSentence(tk.Text):
    def __init__(self, parent, on_word, font_size=22, bg=C["card"], fg=C["text"], height=3, selectable=True):
        super().__init__(
            parent, height=height, wrap="word", bg=bg, fg=fg, font=(EN, font_size, "bold"),
            relief="flat", bd=0, highlightthickness=0, padx=0, pady=0, spacing1=5, spacing3=7,
            insertwidth=0, cursor="arrow", selectbackground="#2B4B73", selectforeground=C["text"],
            undo=False,
        )
        self.on_word = on_word
        self._spans = {}
        self._active_tag = None
        self._hover_tag = None
        # 保持 normal 状态以保证单词标签的点击事件可用；用按键拦截阻止任何编辑
        self.tag_configure("hover", underline=True)
        self.tag_configure("active", background=C["amber"], foreground=C["accent_dark"])
        for seq in ("<Key>", "<<Paste>>", "<<Cut>>", "<<Clear>>"):
            self.bind(seq, lambda e: "break")
        if not selectable:
            self.bind("<Button-1>", lambda e: "break")

    def load(self, text, height=None, font_size=None):
        if height:
            self.configure(height=height)
        if font_size:
            self.configure(font=(EN, font_size, "bold"))
        self._spans = {}
        self._active_tag = None
        self._hover_tag = None
        self.delete("1.0", "end")
        parts = text.split(" ")
        for i, part in enumerate(parts):
            token = strip_token(part)
            tag = "w%d" % i
            if token and re.search(r"[A-Za-z]", token):
                self.insert("end", part, ("tok", tag))
                self.tag_bind(tag, "<Button-1>", lambda e, t=token, tg=tag: self._clicked(t, tg))
                self.tag_bind(tag, "<Enter>", lambda e, tg=tag: self._hover(tg, True))
                self.tag_bind(tag, "<Leave>", lambda e, tg=tag: self._hover(tg, False))
                self._spans[tag] = token
            else:
                self.insert("end", part, ("plain",))
            if i < len(parts) - 1:
                self.insert("end", " ")

    def _clicked(self, token, tag):
        self.set_active(tag)
        if self.on_word:
            self.on_word(token, tag)

    def _hover(self, tag, on):
        if self._active_tag == tag:
            return
        if on:
            self._hover_tag = tag
            self.tag_add("hover", *self._tag_range(tag))
        else:
            if self._hover_tag == tag:
                self.tag_remove("hover", *self._tag_range(tag))
                self._hover_tag = None

    def _tag_range(self, tag):
        ranges = self.tag_ranges(tag)
        if len(ranges) >= 2:
            return (ranges[0], ranges[1])
        return ("1.0", "1.0")

    def set_active(self, tag):
        if self._active_tag:
            self.tag_remove("active", *self._tag_range(self._active_tag))
        self._active_tag = tag
        if tag:
            self.tag_raise("active")
            self.tag_add("active", *self._tag_range(tag))

    def clear_active(self):
        if self._active_tag:
            self.tag_remove("active", *self._tag_range(self._active_tag))
            self._active_tag = None


# ---------------------------------------------------------------------------
# 单词卡内容（右侧面板、弹窗、收藏页共用）
# ---------------------------------------------------------------------------
def fill_word_detail(container, app, info, wrap=300, context_sentence="", context_level="", masked_zh=False):
    for ch in container.winfo_children():
        ch.destroy()
    if not info:
        tk.Label(container, text="词库暂未收录这个单词", bg=C["card"], fg=C["muted"],
                 font=(UI, 11)).pack(pady=30)
        return

    def unmask():
        fill_word_detail(container, app, info, wrap=wrap, context_sentence=context_sentence,
                         context_level=context_level, masked_zh=False)

    pad = tk.Frame(container, bg=C["card"])
    pad.pack(fill="x", padx=2, pady=2)

    # 顶部：单词 + 原型
    top = tk.Frame(pad, bg=C["card"])
    top.pack(fill="x")
    tk.Label(top, text=info["word"], bg=C["card"], fg=C["text"], font=(EN, 28, "bold")).pack(side="left")

    # 音标 + 朗读按钮
    ph = info.get("phonetic") or ""
    if ph:
        tk.Label(pad, text=ph, bg=C["card"], fg=C["accent2"], font=(EN, 13)).pack(anchor="w", pady=(0, 2))

    # 句中形式提示
    fl = info.get("form_label") or ""
    if fl:
        row = tk.Frame(pad, bg=C["card"])
        row.pack(anchor="w", pady=(2, 6))
        make_badge(row, "句中形式", "#3D2F10", C["amber"]).pack(side="left", padx=(0, 6))
        tk.Label(row, text="%s 是 %s 的%s" % (info.get("token", ""), info["word"], fl), bg=C["card"],
                 fg=C["amber"], font=(UI, 9)).pack(side="left")

    # 发音按钮
    btn_row = tk.Frame(pad, bg=C["card"])
    btn_row.pack(fill="x", pady=(6, 10))
    make_btn(btn_row, "🔊 听单词", lambda: app.speak_word(info["word"], slow=False), kind="primary",
             size=9, padx=10, pady=5).pack(side="left")
    make_btn(btn_row, "🐢 慢速", lambda: app.speak_word(info["word"], slow=True), kind="secondary",
             size=9, padx=10, pady=5).pack(side="left", padx=(6, 0))
    if info.get("possessive"):
        tk.Label(btn_row, text="所有格 's", bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(side="right")

    # 释义（按词性着色；单词本/收藏本场景默认遮盖中文）
    sec = tk.Frame(pad, bg=C["card"])
    sec.pack(fill="x", pady=(0, 4))
    tk.Label(sec, text="释义", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(0, 4))
    if masked_zh:
        mbox = tk.Frame(pad, bg=C["card2"])
        mbox.pack(fill="x", pady=3)
        mrow = tk.Frame(mbox, bg=C["card2"])
        mrow.pack(fill="x", padx=10, pady=8)
        tk.Label(mrow, text="🔒 中文释义已遮盖", bg=C["card2"], fg=C["text"], font=(UI, 11, "bold")).pack(side="left")
        make_btn(mrow, "👁 揭幕中文", unmask, kind="amber", size=9, padx=10, pady=4).pack(side="right")
        tk.Label(mbox, text="先根据发音和例句回忆意思，再揭幕核对。", bg=C["card2"], fg=C["muted"],
                 font=(UI, 9)).pack(anchor="w", padx=10, pady=(0, 8))
    else:
        for s in info.get("senses", []) or [info.get("sense", "")]:
            if not s:
                continue
            r = tk.Frame(pad, bg=C["card2"])
            r.pack(fill="x", pady=3)
            pos, _, rest = s.partition(" ")
            if pos in POS_COLOR:
                make_badge(r, pos, C["card3"], POS_COLOR[pos], size=9).pack(side="left", anchor="n", padx=(8, 6), pady=7)
                tk.Label(r, text=rest, bg=C["card2"], fg=C["text"], font=(UI, 11), wraplength=wrap - 62,
                         justify="left", anchor="w").pack(side="left", fill="x", expand=True, padx=(0, 8), pady=7)
            else:
                tk.Label(r, text=s, bg=C["card2"], fg=C["text"], font=(UI, 11), wraplength=wrap - 20,
                         justify="left", anchor="w").pack(fill="x", padx=10, pady=7)

    # 词形变化
    forms = info.get("forms", [])
    if forms:
        tk.Label(pad, text="词形变化", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(10, 4))
        for label, val in forms:
            r = tk.Frame(pad, bg=C["card"])
            r.pack(fill="x", pady=1)
            tk.Label(r, text=label, bg=C["card"], fg=C["muted"], font=(UI, 9), width=11, anchor="w").pack(side="left")
            tk.Label(r, text=val, bg=C["card"], fg=C["text"], font=(EN, 11, "bold"), wraplength=wrap - 100,
                     justify="left", anchor="w").pack(side="left", fill="x", expand=True)

    # 用法提示
    note = info.get("note") or ""
    if note:
        tk.Label(pad, text="用法提示", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(10, 4))
        if masked_zh:
            tk.Label(pad, text="🔒 用法提示已遮盖", bg=C["card2"], fg=C["muted"], font=(UI, 10), anchor="w").pack(
                fill="x", padx=10, pady=8)
        else:
            nf = tk.Frame(pad, bg=C["card2"])
            nf.pack(fill="x")
            tk.Label(nf, text="💡", bg=C["card2"], fg=C["amber"], font=(UI, 11)).pack(side="left", anchor="n", padx=(8, 4), pady=7)
            tk.Label(nf, text=note, bg=C["card2"], fg="#FDE68A", font=(UI, 10), wraplength=wrap - 50,
                     justify="left", anchor="w").pack(side="left", fill="x", expand=True, padx=(0, 8), pady=7)

    # 常用搭配
    collocs = info.get("collocs", [])
    if collocs:
        tk.Label(pad, text="常用搭配（点击听读音）", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(10, 4))
        for en, zh in collocs[:8]:
            r = tk.Frame(pad, bg=C["card2"])
            r.pack(fill="x", pady=2)
            en_l = tk.Label(r, text=en, bg=C["card2"], fg=C["accent2"], font=(EN, 11, "bold"), cursor="hand2",
                            anchor="w", justify="left", wraplength=wrap - 130)
            en_l.pack(side="left", padx=(10, 4), pady=6)
            en_l.bind("<Button-1>", lambda e, t=en: app.speak_phrase(t))
            tk.Label(r, text=("🔒 中文已遮盖" if masked_zh else zh), bg=C["card2"], fg=C["text2"], font=(UI, 10), anchor="w").pack(side="left", padx=(0, 4), pady=6)
            plus = tk.Label(r, text="＋收藏", bg=C["card2"], fg=C["muted"], font=(UI, 8), cursor="hand2")
            plus.pack(side="right", padx=(4, 8))
            plus.bind("<Button-1>", lambda e, t=en, z=zh: app.collect_phrase(t, z))

    # 单词本按钮
    word = info["word"]
    in_book = app.store.word_exists(word)

    def toggle_book():
        if app.store.word_exists(word):
            app.store.remove_word(word)
            app.toast("已从单词本移除：%s" % word)
        else:
            app.store.add_word(info, context_sentence, context_level)
            app.toast("已加入单词本：%s" % word)
        app.refresh_counts()
        app.refresh_wordbook_if_needed()
        fill_word_detail(container, app, info, wrap, context_sentence, context_level, masked_zh=masked_zh)

    bottom = tk.Frame(pad, bg=C["card"])
    bottom.pack(fill="x", pady=(14, 6))
    if in_book:
        make_btn(bottom, "✓ 已在单词本（点击移除）", toggle_book, kind="success", size=10, padx=12, pady=7).pack(fill="x")
    else:
        make_btn(bottom, "＋ 加入单词本", toggle_book, kind="primary", size=10, padx=12, pady=7).pack(fill="x")


# ---------------------------------------------------------------------------
# 单词详情弹窗
# ---------------------------------------------------------------------------
class WordPopup(tk.Toplevel):
    def __init__(self, app, info, context_sentence="", context_level="", masked_zh=False):
        super().__init__(app.root)
        self.app = app
        self.title("单词详情 · %s" % info["word"])
        self.configure(bg=C["card"])
        try:
            self.transient(app.root)
        except Exception:
            pass
        w, h = 480, 680
        x = app.root.winfo_rootx() + max(40, (app.root.winfo_width() - w) // 2)
        y = app.root.winfo_rooty() + max(40, (app.root.winfo_height() - h) // 2)
        self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        self.minsize(420, 480)
        try:
            self.iconbitmap(app.icon_path)
        except Exception:
            pass

        head = tk.Frame(self, bg=C["card"])
        head.pack(fill="x", padx=20, pady=(16, 4))
        tk.Label(head, text="单词详情", bg=C["card"], fg=C["text2"], font=(UI, 10, "bold")).pack(side="left")
        close = tk.Label(head, text="✕", bg=C["card"], fg=C["muted"], font=(UI, 12, "bold"), cursor="hand2")
        close.pack(side="right")
        close.bind("<Button-1>", lambda e: self.destroy())

        sf = ScrollFrame(self, bg=C["card"])
        sf.pack(fill="both", expand=True, padx=20, pady=(4, 14))
        fill_word_detail(sf.inner, app, info, wrap=400, context_sentence=context_sentence, context_level=context_level,
                         masked_zh=masked_zh)
        self.bind("<Escape>", lambda e: self.destroy())
        self.after(60, self._autoscroll)
        self.after(120, self.lift)
        self._sf = sf

    def _autoscroll(self):
        try:
            self.focus_set()
        except Exception:
            pass


# ---------------------------------------------------------------------------
# 主应用
# ---------------------------------------------------------------------------
class EchoApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.configure(bg=C["bg"])
        self._center(1240, 820)
        self.root.minsize(1080, 720)

        self.icon_path = resource_path("assets/app.ico")
        try:
            if os.path.exists(self.icon_path):
                self.root.iconbitmap(self.icon_path)
        except Exception:
            pass

        self.store = Store()
        # 语音缓存放在主程序数据目录（EchoEnglishData\audio_cache），同样跟随主程序位置
        cache_dir = os.path.join(os.path.dirname(self.store.path), "audio_cache")
        self.tts = SpeechManager(cache_dir)
        self._setup_ttk()

        # ---- 设置 ----
        self.s_rate = self._load_int("rate", 0)
        self.s_slow = self._load_int("slow_rate", -4)
        self.s_engine = self.store.get_setting("engine", "neural")
        if self.s_engine not in ("neural", "sapi"):
            self.s_engine = "neural"
        self.s_engine = self.tts.set_backend(self.s_engine)
        self.s_voice = self.store.get_setting("voice", "") or getattr(self.tts.sapi, "default_voice", "")
        self.s_nvoice = self.store.get_setting("voice_neural", "") or NEURAL_DEFAULT_VOICE
        if self.s_nvoice not in NEURAL_VOICE_IDS:
            self.s_nvoice = NEURAL_DEFAULT_VOICE
        self.tts.set_sapi_voice(self.s_voice)
        self.s_auto_read = self.store.get_setting("auto_read", "1") == "1"
        self.s_auto_reveal = self.store.get_setting("auto_reveal", "1") == "1"
        self.s_mask_sentence = self.store.get_setting("mask_sentence", "1") == "1"
        self.s_click_speak = self.store.get_setting("click_speak", "1") == "1"
        if not self.tts.available:
            self.s_auto_read = False

        self.level_key = "A"
        self.length_key = "random"
        self.current = None
        self.revealed = False
        self.masked = False
        # 单词本 / 收藏本默认逐条遮盖中文（每条独立揭幕），进入页面时重置
        self.words_zh_revealed_ids = set()
        self.fav_zh_revealed_ids = set()
        self._recent = deque(maxlen=40)
        self._toast_after = None
        self._last_status = ""
        self._popups = []

        # ---- 布局 ----
        self.sidebar = tk.Frame(self.root, bg=C["sidebar"], width=228)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.main = tk.Frame(self.root, bg=C["bg"])
        self.main.pack(side="left", fill="both", expand=True)
        self.main.pack_propagate(False)

        self._build_sidebar()

        self.pages = {}
        self.page_frames = {}
        self.active_page = None
        self._build_page_study()
        self._build_page_words()
        self._build_page_favorites()
        self._build_page_settings()

        self._toast = tk.Label(self.main, text="", bg=C["accent"], fg=C["accent_dark"], font=(UI, 10, "bold"),
                               padx=18, pady=8)
        self._toast_win = None

        self.show_page("study")
        self.refresh_counts()

        self.root.bind("<Escape>", lambda e: self.tts.stop())
        self.root.bind("<space>", self._key_space)
        self.root.bind("n", self._key_new)
        self.root.bind("N", self._key_new)
        self.root.bind("t", self._key_translate)
        self.root.bind("T", self._key_translate)
        self.root.bind("r", self._key_reveal_sentence)
        self.root.bind("R", self._key_reveal_sentence)
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)

        self.root.after(150, self._poll_tts)
        self.root.after(350, lambda: self.new_sentence(auto=True))

    # ------------------------------------------------------------------ 基础
    def _center(self, w, h):
        try:
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            x = max(0, (sw - w) // 2)
            y = max(0, (sh - h) // 2 - 20)
            self.root.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except Exception:
            self.root.geometry("%dx%d" % (w, h))

    def _load_int(self, key, default):
        try:
            return int(float(self.store.get_setting(key, str(default))))
        except Exception:
            return default

    def _engine_voice(self):
        """当前引擎对应的英文音色：AI 神经语音用神经音色 id，系统语音用 SAPI 音色名。"""
        if self.s_engine == "neural":
            return self.s_nvoice
        return self.s_voice or getattr(self.tts.sapi, "default_voice", "")

    def _setup_ttk(self):
        st = ttk.Style()
        try:
            st.theme_use("clam")
        except Exception:
            pass
        st.configure("Echo.Treeview", background=C["card"], fieldbackground=C["card"], foreground=C["text"],
                     rowheight=38, borderwidth=0, relief="flat", font=(UI, 10))
        st.map("Echo.Treeview", background=[("selected", "#20406B")], foreground=[("selected", "#FFFFFF")])
        st.configure("Echo.Treeview.Heading", background=C["card2"], foreground=C["text2"], relief="flat",
                     borderwidth=0, font=(UI, 10, "bold"), padding=(8, 8))
        st.map("Echo.Treeview.Heading", background=[("active", C["card3"])])
        st.configure("Echo.Vertical.TScrollbar", background=C["card3"], troughcolor=C["card"], bordercolor=C["card"],
                     darkcolor=C["card3"], lightcolor=C["card3"], arrowcolor=C["text2"], relief="flat", borderwidth=0)
        st.map("Echo.Vertical.TScrollbar", background=[("active", "#33507A")],
               arrowcolor=[("active", C["accent"])], bordercolor=[("active", C["card"])])
        # 去掉 Treeview 的白色外框
        try:
            st.layout("Echo.Treeview", [("Echo.Treeview.treearea", {"sticky": "nswe"})])
        except Exception:
            pass

    # ------------------------------------------------------------------ 侧边栏
    def _build_sidebar(self):
        sb = self.sidebar
        top = tk.Frame(sb, bg=C["sidebar"])
        top.pack(fill="x", padx=20, pady=(24, 8))
        logo_row = tk.Frame(top, bg=C["sidebar"])
        logo_row.pack(fill="x")
        self._logo_canvas = tk.Canvas(logo_row, width=36, height=36, bg=C["sidebar"], highlightthickness=0, bd=0)
        self._logo_canvas.pack(side="left", padx=(0, 10))
        self._draw_logo(self._logo_canvas)
        tk.Label(logo_row, text="EchoEnglish", bg=C["sidebar"], fg=C["text"], font=(EN, 16, "bold")).pack(side="left")
        tk.Label(top, text="听语英语 · 听得懂，才用得出", bg=C["sidebar"], fg=C["muted"], font=(UI, 9)).pack(anchor="w", pady=(8, 0))

        nav_wrap = tk.Frame(sb, bg=C["sidebar"])
        nav_wrap.pack(fill="x", padx=12, pady=(26, 0))
        self.nav_items = {}
        for key, icon, label in [
            ("study", "🎧", "听句学习"),
            ("words", "📒", "单词本"),
            ("favorites", "⭐", "收藏本"),
            ("settings", "⚙", "设置"),
        ]:
            self._make_nav_item(nav_wrap, key, icon, label)

        # 底部统计
        bottom = tk.Frame(sb, bg=C["sidebar"])
        bottom.pack(side="bottom", fill="x", padx=16, pady=18)
        stat_card = tk.Frame(bottom, bg="#13213A", highlightbackground=C["border"], highlightthickness=1)
        stat_card.pack(fill="x")
        tk.Label(stat_card, text="学习概览", bg="#13213A", fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", padx=14, pady=(12, 4))
        self.side_stats = {}
        for key, label in [("today", "今日已听"), ("streak", "连续学习"), ("words", "单词本"), ("favs", "收藏本")]:
            r = tk.Frame(stat_card, bg="#13213A")
            r.pack(fill="x", padx=14, pady=3)
            tk.Label(r, text=label, bg="#13213A", fg=C["text2"], font=(UI, 9)).pack(side="left")
            val = tk.Label(r, text="0", bg="#13213A", fg=C["accent2"], font=(EN, 11, "bold"))
            val.pack(side="right")
            self.side_stats[key] = val
        tk.Label(stat_card, text="", bg="#13213A").pack(pady=4)
        tk.Label(bottom, text="v%s · AI 神经语音 · 数据随程序" % APP_VERSION, bg=C["sidebar"], fg=C["muted"], font=(UI, 8)).pack(pady=(10, 0))

    def _draw_logo(self, cv):
        cv.create_oval(2, 2, 34, 34, fill=C["accent"], outline="")
        # 声波
        for i, h in enumerate([6, 12, 18, 12, 6]):
            x = 10 + i * 4
            cv.create_line(x, 18 - h / 2, x, 18 + h / 2, fill=C["accent_dark"], width=2, capstyle="round")

    def _make_nav_item(self, parent, key, icon, label):
        f = tk.Frame(parent, bg=C["sidebar"], cursor="hand2")
        f.pack(fill="x", pady=3)
        ind = tk.Frame(f, bg=C["sidebar"], width=4)
        ind.pack(side="left", fill="y")
        inner = tk.Frame(f, bg=C["sidebar"])
        inner.pack(side="left", fill="x", expand=True)
        ic = tk.Label(inner, text=icon, bg=C["sidebar"], fg=C["text2"], font=(UI, 12), width=3)
        ic.pack(side="left", padx=(8, 4), pady=11)
        lb = tk.Label(inner, text=label, bg=C["sidebar"], fg=C["text2"], font=(UI, 11, "bold"), anchor="w")
        lb.pack(side="left", fill="x", expand=True, pady=11)
        widgets = [f, ind, inner, ic, lb]
        for w in widgets:
            w.bind("<Button-1>", lambda e, k=key: self.show_page(k))
        self.nav_items[key] = {"frame": f, "ind": ind, "inner": inner, "icon": ic, "label": lb, "widgets": widgets}

    def _style_nav(self):
        for key, it in self.nav_items.items():
            active = (key == self.active_page)
            bg = "#182B48" if active else C["sidebar"]
            fg = C["text"] if active else C["text2"]
            for w in it["widgets"]:
                w.configure(bg=bg)
            it["ind"].configure(bg=C["accent"] if active else bg)
            it["icon"].configure(bg=bg, fg=C["accent"] if active else C["text2"])
            it["label"].configure(bg=bg, fg=fg)

    def refresh_counts(self):
        day = self.store.get_day()
        totals = self.store.get_totals()
        self.side_stats["today"].configure(text="%d 句" % day["sentences"])
        self.side_stats["streak"].configure(text="%d 天" % self.store.get_streak())
        self.side_stats["words"].configure(text="%d 词" % self.store.count_words())
        self.side_stats["favs"].configure(text="%d 条" % self.store.count_favorites())
        if hasattr(self, "words_count_lbl"):
            self.words_count_lbl.configure(text="共 %d 个单词" % self.store.count_words())
        if hasattr(self, "fav_count_lbl"):
            self.fav_count_lbl.configure(text="共 %d 条收藏" % self.store.count_favorites())
        if hasattr(self, "stat_labels"):
            self._update_settings_stats()
        _ = totals

    # ------------------------------------------------------------------ 页面切换
    def show_page(self, key):
        if key not in self.pages:
            return
        self._reset_page_zh(key)
        if self.active_page == key:
            # 仍然刷新数据
            self._refresh_page(key)
            return
        self.active_page = key
        for k, f in self.page_frames.items():
            if k == key:
                f.tkraise()
            else:
                f.lower()
        self._style_nav()
        self._refresh_page(key)

    def _reset_page_zh(self, key):
        """进入单词本 / 收藏本时，中文遮盖恢复为默认（所有条目都遮盖）。"""
        if key == "words":
            self.words_zh_revealed_ids.clear()
            self._sync_words_zh_btn()
        elif key == "favorites":
            self.fav_zh_revealed_ids.clear()
            self._sync_fav_zh_btn()

    def _refresh_page(self, key):
        if key == "words":
            self.refresh_wordbook()
        elif key == "favorites":
            self.refresh_favorites()
        elif key == "settings":
            self._update_settings_stats()
        elif key == "study":
            pass

    # ------------------------------------------------------------------ 通知
    def toast(self, text, ms=1800):
        try:
            self._toast.configure(text=text)
            self._toast.place(relx=0.5, rely=0.985, anchor="s")
            self._toast.lift()
        except Exception:
            return
        if self._toast_after:
            try:
                self.root.after_cancel(self._toast_after)
            except Exception:
                pass
        self._toast_after = self.root.after(ms, self._hide_toast)

    def _hide_toast(self):
        try:
            self._toast.place_forget()
        except Exception:
            pass
        self._toast_after = None

    # ================================================================== 页面 1：听句学习
    def _build_page_study(self):
        page = tk.Frame(self.main, bg=C["bg"])
        page.grid(row=0, column=0, sticky="nsew")
        self.main.grid_rowconfigure(0, weight=1)
        self.main.grid_columnconfigure(0, weight=1)
        self.pages["study"] = page
        self.page_frames["study"] = page
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)
        page.grid_columnconfigure(1, minsize=352)

        # ---------- 顶部栏 ----------
        top = tk.Frame(page, bg=C["bg"])
        top.grid(row=0, column=0, columnspan=2, sticky="ew", padx=26, pady=(20, 10))
        t_row = tk.Frame(top, bg=C["bg"])
        t_row.pack(fill="x")
        tk.Label(t_row, text="听句学习", bg=C["bg"], fg=C["text"], font=(UI, 20, "bold")).pack(side="left")
        tk.Label(t_row, text="  情景生成 · 自动朗读 · 点词查义", bg=C["bg"], fg=C["muted"], font=(UI, 10)).pack(side="left", pady=(8, 0))

        level_opts = [(k, LEVELS[k]["short"]) for k in LEVEL_ORDER]
        self.level_seg = Segmented(t_row, level_opts, self.level_key, self._on_level_change, bg=C["bg"], size=10, padx=13, pady=6)
        self.level_seg.pack(side="right")

        s_row = tk.Frame(top, bg=C["bg"])
        s_row.pack(fill="x", pady=(12, 0))
        tk.Label(s_row, text="长度", bg=C["bg"], fg=C["muted"], font=(UI, 9, "bold")).pack(side="left", padx=(2, 8))
        self.len_seg = Segmented(s_row, LENGTH_OPTIONS, self.length_key, self._on_length_change, bg=C["bg"], size=9, padx=10, pady=4)
        self.len_seg.pack(side="left")
        self.level_desc_lbl = tk.Label(s_row, text="", bg=C["bg"], fg=C["muted"], font=(UI, 9))
        self.level_desc_lbl.pack(side="right")
        self._update_level_desc()

        # ---------- 左列：句子卡 + 下方标签面板 ----------
        left = tk.Frame(page, bg=C["bg"])
        left.grid(row=1, column=0, sticky="nsew", padx=(26, 12), pady=(4, 22))
        left.grid_columnconfigure(0, weight=1)
        left.grid_rowconfigure(2, weight=1)

        # 操作按钮栏
        bar = tk.Frame(left, bg=C["bg"])
        bar.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.btn_speak = make_btn(bar, "🔊 朗读句子", lambda: self.speak_sentence(False), kind="primary", size=10, padx=14, pady=9)
        self.btn_speak.pack(side="left")
        make_btn(bar, "🐢 慢速朗读", lambda: self.speak_sentence(True), kind="secondary", size=9, padx=10, pady=9).pack(side="left", padx=(6, 0))
        make_btn(bar, "⏹ 停止", self.stop_speech, kind="secondary", size=9, padx=9, pady=9).pack(side="left", padx=(6, 0))
        make_btn(bar, "✨ 新句子", lambda: self.new_sentence(auto=True), kind="amber", size=9, padx=10, pady=9).pack(side="left", padx=(6, 0))
        self.btn_fav = make_btn(bar, "⭐ 收藏句子", self.toggle_favorite_sentence, kind="secondary", size=9, padx=10, pady=9)
        self.btn_fav.pack(side="left", padx=(6, 0))

        # 句子卡
        scard = card_frame(left)
        scard.grid(row=1, column=0, sticky="ew")
        scard.grid_columnconfigure(0, weight=1)

        meta = tk.Frame(scard, bg=C["card"])
        meta.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 2))
        self.meta_level = make_badge(meta, "A级", "#12354D", C["accent"])
        self.meta_level.pack(side="left")
        self.meta_len = make_badge(meta, "中句", C["card2"], C["text2"])
        self.meta_len.pack(side="left", padx=(6, 0))
        self.meta_tense = make_badge(meta, "一般现在时", C["card2"], C["text2"])
        self.meta_tense.pack(side="left", padx=(6, 0))
        self.meta_source = make_badge(meta, "情景语料", "#2A1F3D", C["purple"])
        self.meta_source.pack(side="left", padx=(6, 0))

        # 句子文本 + 遮盖层
        self.sentence_wrap = tk.Frame(scard, bg=C["card"])
        self.sentence_wrap.grid(row=1, column=0, sticky="ew", padx=22, pady=(10, 8))
        self.sentence_wrap.grid_columnconfigure(0, weight=1)
        self.sentence_text = ClickableSentence(self.sentence_wrap, self.on_sentence_word, font_size=23, height=3)
        self.sentence_text.grid(row=0, column=0, sticky="ew")

        self.mask_overlay = tk.Frame(self.sentence_wrap, bg=C["card2"], highlightthickness=1,
                                     highlightbackground=C["border"])
        mask_inner = tk.Frame(self.mask_overlay, bg=C["card2"])
        mask_inner.place(relx=0.5, rely=0.5, anchor="center")
        mask_row = tk.Frame(mask_inner, bg=C["card2"])
        mask_row.pack()
        tk.Label(mask_row, text="🔒 句子已遮盖", bg=C["card2"], fg=C["text"], font=(UI, 12, "bold")).pack(side="left")
        self.btn_unmask = make_btn(mask_row, "👁 揭幕句子", self.reveal_sentence, kind="amber", size=10, padx=14, pady=6)
        self.btn_unmask.pack(side="left", padx=(12, 0))
        tk.Label(mask_inner, text="先听一遍，再手动揭幕句子（空格重听 · R 揭幕）", bg=C["card2"], fg=C["muted"],
                 font=(UI, 9)).pack(pady=(6, 0))

        hint_row = tk.Frame(scard, bg=C["card"])
        hint_row.grid(row=2, column=0, sticky="ew", padx=22, pady=(0, 14))
        self.hint_tip = tk.Label(hint_row, text="💡 先听一遍，再手动揭幕", bg=C["card"], fg=C["muted"], font=(UI, 9))
        self.hint_tip.pack(side="left")
        self.play_status = tk.Label(hint_row, text="● 就绪", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold"))
        self.play_status.pack(side="right", padx=(10, 0))
        tk.Label(hint_row, text="空格重听 · N 新句 · R 揭幕 · T 中文", bg=C["card"], fg=C["muted"], font=(UI, 8)).pack(side="right")

        # 标签面板：中文翻译 / 语法解析 / 短语搭配
        tabs_card = card_frame(left)
        tabs_card.grid(row=2, column=0, sticky="nsew", pady=(12, 0))
        tabs_card.grid_rowconfigure(1, weight=1)
        tabs_card.grid_columnconfigure(0, weight=1)

        tabbar = tk.Frame(tabs_card, bg=C["card"])
        tabbar.grid(row=0, column=0, sticky="ew", padx=16, pady=(12, 0))
        self.tab_btns = {}
        self.tab_under = {}
        self.tab_names = [("trans", "中文翻译"), ("grammar", "语法解析"), ("chunks", "短语与搭配")]
        for key, label in self.tab_names:
            col = tk.Frame(tabbar, bg=C["card"], cursor="hand2")
            col.pack(side="left", padx=(0, 20))
            lb = tk.Label(col, text=label, bg=C["card"], fg=C["muted"], font=(UI, 11, "bold"))
            lb.pack(pady=(0, 6))
            under = tk.Frame(col, bg=C["card"], height=3)
            under.pack(fill="x")
            for w in (col, lb, under):
                w.bind("<Button-1>", lambda e, k=key: self._switch_tab(k))
            self.tab_btns[key] = (lb, under)
        self.btn_reveal = make_btn(tabbar, "👁 揭幕中文", lambda: self.toggle_reveal(), kind="secondary", size=9, padx=10, pady=4)
        self.btn_reveal.pack(side="right")

        sep = tk.Frame(tabs_card, bg=C["border"], height=1)
        sep.grid(row=0, column=0, sticky="sew", padx=0, pady=0)
        # 让分隔线位于标签文字下方：放在 tabbar 后面单独定位较麻烦，这里用 tabbar 自身的底部边框替代
        sep.destroy()

        body = tk.Frame(tabs_card, bg=C["card"])
        body.grid(row=1, column=0, sticky="nsew", padx=18, pady=(10, 14))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)

        # 中文翻译
        self.trans_body = tk.Frame(body, bg=C["card"])
        self.trans_body.grid(row=0, column=0, sticky="nsew")
        self.trans_body.grid_columnconfigure(0, weight=1)

        # 语法解析
        self.grammar_body = tk.Frame(body, bg=C["card"])
        self.grammar_body.grid(row=0, column=0, sticky="nsew")
        self.grammar_body.grid_rowconfigure(0, weight=1)
        self.grammar_body.grid_columnconfigure(0, weight=1)
        self.grammar_text = tk.Text(self.grammar_body, bg=C["card"], fg=C["text"], font=(UI, 11), wrap="word",
                                    relief="flat", bd=0, highlightthickness=0, padx=2, pady=2, spacing1=4, spacing3=4,
                                    cursor="arrow", height=8)
        self.grammar_text.grid(row=0, column=0, sticky="nsew")
        gsb = ttk.Scrollbar(self.grammar_body, orient="vertical", command=self.grammar_text.yview, style="Echo.Vertical.TScrollbar")
        gsb.grid(row=0, column=1, sticky="ns")
        self.grammar_text.configure(yscrollcommand=gsb.set, state="disabled")
        self.grammar_text.tag_configure("title", foreground=C["accent"], font=(UI, 10, "bold"))
        self.grammar_text.tag_configure("bullet", foreground=C["text2"], font=(UI, 11))

        # 短语与搭配
        self.chunks_body = tk.Frame(body, bg=C["card"])
        self.chunks_body.grid(row=0, column=0, sticky="nsew")

        self._tab_key = None
        self._switch_tab("trans")

        # ---------- 右列：单词卡片 ----------
        right = card_frame(page)
        right.grid(row=1, column=1, sticky="nsew", padx=(0, 26), pady=(4, 22))
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        rhead = tk.Frame(right, bg=C["card"])
        rhead.grid(row=0, column=0, sticky="ew", padx=18, pady=(14, 2))
        tk.Label(rhead, text="单词卡片", bg=C["card"], fg=C["text"], font=(UI, 12, "bold")).pack(side="left")
        tk.Label(rhead, text="点击句子里的单词", bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(side="right")
        self.word_sf = ScrollFrame(right, bg=C["card"])
        self.word_sf.grid(row=1, column=0, sticky="nsew", padx=(18, 6), pady=(4, 14))
        self.word_body = self.word_sf.inner
        self._show_word_placeholder()

    def _show_word_placeholder(self, text=None):
        clear_children(self.word_body)
        w = self.word_body
        box = tk.Frame(w, bg=C["card"])
        box.pack(fill="both", expand=True, pady=(46, 0))
        tk.Label(box, text="Aa", bg=C["card2"], fg=C["accent"], font=(EN, 30, "bold"), width=3, height=1).pack(pady=(0, 14))
        tk.Label(box, text=text or "点击句子中的任意单词\n听发音 · 看音标 · 查释义\n看词形变化 · 学用法搭配",
                 bg=C["card"], fg=C["muted"], font=(UI, 10), justify="center").pack()
        tk.Label(box, text="不认识的词，点「＋ 加入单词本」", bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(pady=(14, 0))

    def _update_level_desc(self):
        cfg = LEVELS[self.level_key]
        self.level_desc_lbl.configure(text="%s：%s" % (cfg["name"], cfg["desc"]))

    def _on_level_change(self, key):
        self.level_key = key
        self.level_seg.set(key)
        self._update_level_desc()
        self.new_sentence(auto=True)

    def _on_length_change(self, key):
        self.length_key = key
        self.len_seg.set(key)
        self.new_sentence(auto=True)

    # ---- 标签切换
    def _switch_tab(self, key):
        self._tab_key = key
        mapping = {"trans": self.trans_body, "grammar": self.grammar_body, "chunks": self.chunks_body}
        for k, frame in mapping.items():
            if k == key:
                frame.tkraise()
            lb, under = self.tab_btns[k]
            if k == key:
                lb.configure(fg=C["text"])
                under.configure(bg=C["accent"])
            else:
                lb.configure(fg=C["muted"])
                under.configure(bg=C["card"])

    # ---- 生成新句子
    def new_sentence(self, auto=True):
        if self.tts.busy():
            self.tts.stop()
        try:
            item = generate(self.level_key, self.length_key, random, avoid=self._recent)
        except Exception as e:
            messagebox.showerror("生成失败", "生成句子时出错：%s" % e)
            return
        self.current = item
        self._recent.append(item["text"])
        try:
            self.store.save_sentence(item)
            self.store.bump("sentences")
        except Exception:
            pass
        self.masked = bool(self.s_mask_sentence)
        self.revealed = False if self.masked else bool(self.s_auto_reveal)

        # meta
        cfg = LEVELS[self.level_key]
        g = item.get("grammar", {})
        is_cur = item.get("source") == "curated"
        self.meta_level.configure(text=cfg["short"] + " · " + ("精选句" if is_cur else "情景生成"))
        self.meta_len.configure(text="%s · %d 词" % (TIER_NAME.get(item.get("tier", ""), "句子"), item.get("word_count", 0)))
        self.meta_tense.configure(text=g.get("tense", "") or "综合")
        self.meta_source.configure(text="精选语料" if is_cur else "情景语料")
        self.meta_source.configure(bg="#2A1F3D", fg=C["purple"])
        self.meta_level.configure(bg="#12354D", fg=C["accent"])

        # 句子（遮盖状态下由遮盖层覆盖，揭幕后可点词）
        self._render_sentence()
        self._update_fav_button()

        # 中文 / 语法 / 短语
        self._render_translation()
        self._render_grammar()
        self._render_chunks()
        self._sync_reveal_buttons()

        # 右侧清空
        self._show_word_placeholder()
        self.word_sf.scroll_top()

        self.refresh_counts()
        if auto and self.s_auto_read and self.tts.available:
            self.speak_sentence(False)

    def _sentence_height(self, wc, masked=False):
        h = 2 if wc <= 10 else (3 if wc <= 19 else 4)
        return max(3, h) if masked else h

    def _render_sentence(self):
        if not self.current:
            return
        text = self.current["text"]
        wc = self.current.get("word_count", len(text.split()))
        self.sentence_text.load(text, height=self._sentence_height(wc, self.masked))
        if self.masked:
            self.mask_overlay.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.mask_overlay.lift()
        else:
            self.mask_overlay.place_forget()
        if hasattr(self, "hint_tip"):
            self.hint_tip.configure(text="💡 先听一遍，再手动揭幕" if self.masked else "💡 点击任意单词：听音查词")

    def reveal_sentence(self, _e=None):
        """手动揭幕英文句子；揭幕后中文是否显示由「自动显示中文」偏好决定。"""
        if not self.current or not self.masked:
            return
        self.masked = False
        self.revealed = bool(self.s_auto_reveal)
        self._render_sentence()
        self._render_translation()
        self._sync_reveal_buttons()
        self._show_word_placeholder()

    def mask_current_sentence(self):
        """重新遮盖当前句子（关闭中文显示，等待再次手动揭幕）。"""
        if not self.current:
            return
        self.masked = True
        self.revealed = False
        self._render_sentence()
        self._render_translation()
        self._sync_reveal_buttons()
        self._show_word_placeholder()

    def _render_translation(self):
        clear_children(self.trans_body)
        zh = (self.current or {}).get("zh", "")
        if self.masked:
            box = tk.Frame(self.trans_body, bg=C["card"])
            box.pack(fill="both", expand=True, pady=(4, 0))
            tk.Label(box, text="🔒 句子还没揭幕", bg=C["card"], fg=C["text2"], font=(UI, 12, "bold")).pack(anchor="w", pady=(6, 2))
            tk.Label(box, text="先听一遍，再手动揭幕句子，然后核对中文与语法——这样记得更牢。", bg=C["card"], fg=C["muted"],
                     font=(UI, 10)).pack(anchor="w")
            make_btn(box, "👁 揭幕句子", self.reveal_sentence, kind="amber", size=10, padx=14, pady=7).pack(anchor="w", pady=(12, 0))
            return
        if self.revealed:
            box = tk.Frame(self.trans_body, bg=C["card"])
            box.pack(fill="x", pady=(4, 0))
            tk.Label(box, text=zh, bg=C["card"], fg=C["text"], font=(UI, 13), wraplength=560, justify="left",
                     anchor="w").pack(anchor="w", fill="x")
            row = tk.Frame(self.trans_body, bg=C["card"])
            row.pack(anchor="w", pady=(10, 0))
            make_btn(row, "🙈 隐藏中文", lambda: self.toggle_reveal(False), kind="ghost", size=9, padx=10, pady=5).pack(side="left")
        else:
            box = tk.Frame(self.trans_body, bg=C["card"])
            box.pack(fill="both", expand=True, pady=(4, 0))
            tk.Label(box, text="🔒 中文意思已隐藏", bg=C["card"], fg=C["text2"], font=(UI, 12, "bold")).pack(anchor="w", pady=(6, 2))
            tk.Label(box, text="先听、先猜，再揭幕核对——这样记得更牢。", bg=C["card"], fg=C["muted"], font=(UI, 10)).pack(anchor="w")
            make_btn(box, "👁 揭幕中文意思", lambda: self.toggle_reveal(True), kind="amber", size=10, padx=14, pady=7).pack(anchor="w", pady=(12, 0))

    def toggle_reveal(self, value=None):
        if not self.current:
            return
        if self.masked:
            # 句子仍被遮盖时，先揭幕句子（随后按偏好显示中文）
            self.reveal_sentence()
            return
        self.revealed = (not self.revealed) if value is None else bool(value)
        self._render_translation()
        self._sync_reveal_buttons()

    def _sync_reveal_buttons(self):
        if self.masked:
            self.btn_reveal.configure(text="👁 揭幕中文")
        elif self.revealed:
            self.btn_reveal.configure(text="🙈 隐藏中文")
        else:
            self.btn_reveal.configure(text="👁 揭幕中文")

    def _render_grammar(self):
        t = self.grammar_text
        t.configure(state="normal")
        t.delete("1.0", "end")
        g = (self.current or {}).get("grammar", {})
        t.insert("end", "句型结构\n", "title")
        t.insert("end", (g.get("pattern", "") or "—") + "\n", "bullet")
        t.insert("end", "时态\n", "title")
        t.insert("end", (g.get("tense", "") or "—") + "\n", "bullet")
        notes = g.get("notes") or []
        if notes:
            t.insert("end", "要点解析\n", "title")
            for n in notes:
                t.insert("end", "• " + n + "\n", "bullet")
        t.configure(state="disabled")
        t.yview_moveto(0)

    def _render_chunks(self):
        clear_children(self.chunks_body)
        chunks = ((self.current or {}).get("grammar", {}) or {}).get("chunks") or []
        if not chunks:
            tk.Label(self.chunks_body, text="这个句子没有单独的短语卡片，\n试试生成中句或长句，会出现更多固定搭配。", bg=C["card"],
                     fg=C["muted"], font=(UI, 10), justify="left").pack(anchor="w", pady=12)
            return
        tk.Label(self.chunks_body, text="点击短语听读音；点「＋收藏」收进收藏本", bg=C["card"], fg=C["muted"],
                 font=(UI, 9)).pack(anchor="w", pady=(0, 6))
        for en, zh in chunks:
            r = tk.Frame(self.chunks_body, bg=C["card2"])
            r.pack(fill="x", pady=4)
            sp = tk.Label(r, text="🔊", bg=C["card2"], fg=C["accent"], font=(UI, 11), cursor="hand2")
            sp.pack(side="left", padx=(10, 6), pady=8)
            sp.bind("<Button-1>", lambda e, t=en: self.speak_phrase(t))
            en_l = tk.Label(r, text=en, bg=C["card2"], fg=C["accent2"], font=(EN, 12, "bold"), cursor="hand2")
            en_l.pack(side="left", pady=8)
            en_l.bind("<Button-1>", lambda e, t=en: self.speak_phrase(t))
            tk.Label(r, text=zh, bg=C["card2"], fg=C["text2"], font=(UI, 10)).pack(side="left", padx=(12, 6), pady=8)
            exists = self.store.favorite_exists("phrase", en)
            txt = "✓ 已收藏" if exists else "＋收藏"
            fg = C["green"] if exists else C["muted"]
            add = tk.Label(r, text=txt, bg=C["card2"], fg=fg, font=(UI, 9, "bold"), cursor="hand2")
            add.pack(side="right", padx=(6, 12))
            if not exists:
                add.bind("<Button-1>", lambda e, t=en, z=zh: self._collect_and_refresh(t, z))

    def _collect_and_refresh(self, en, zh):
        self.collect_phrase(en, zh)
        self._render_chunks()

    def collect_phrase(self, en, zh):
        if self.store.add_favorite("phrase", en, zh):
            self.toast("已收藏到「短语搭配」：%s" % en)
            self.refresh_counts()
            if self.active_page == "favorites":
                self.refresh_favorites()
        else:
            self.toast("这条短语已经在收藏本里了")
        self._render_chunks()

    # ---- 收藏句子
    def toggle_favorite_sentence(self):
        if not self.current:
            return
        text = self.current["text"]
        existing = self.store.find_favorite("sentence", text)
        if existing:
            self.store.remove_favorite(existing["id"])
            self.toast("已取消收藏这个句子")
        else:
            extra = json.dumps({
                "zh": self.current.get("zh", ""),
                "grammar": self.current.get("grammar", {}),
                "level": self.current.get("level_name", ""),
                "tier": self.current.get("tier", ""),
            }, ensure_ascii=False)
            self.store.add_favorite("sentence", text, extra)
            self.toast("已收藏句子，可在「收藏本」里随时复听")
        self._update_fav_button()
        self.refresh_counts()
        if self.active_page == "favorites":
            self.refresh_favorites()

    def _update_fav_button(self):
        if not self.current:
            return
        exists = self.store.favorite_exists("sentence", self.current["text"])
        if exists:
            self.btn_fav.configure(text="★ 已收藏", bg="#3D2F10", fg=C["amber"])
        else:
            self.btn_fav.configure(text="⭐ 收藏句子", bg=C["card2"], fg=C["text"])
        self._sync_reveal_buttons()

    # ---- 朗读
    def speak_sentence(self, slow=False):
        if not self.current:
            return
        if not self.tts.available:
            self.toast("没有检测到可用的语音引擎")
            return
        rate = self.s_slow if slow else self.s_rate
        self.tts.speak(self.current["text"], rate, self._engine_voice(), tag="sentence")
        try:
            self.store.bump("plays")
        except Exception:
            pass
        self.refresh_counts()

    def stop_speech(self):
        self.tts.stop()

    def speak_word(self, word, slow=False):
        if not self.tts.available:
            self.toast("没有检测到可用的语音引擎")
            return
        rate = self.s_slow if slow else max(-5, self.s_rate - 1)
        self.tts.speak(word, rate, self._engine_voice(), tag="word")

    def speak_phrase(self, text):
        if not self.tts.available:
            return
        rate = max(-5, self.s_rate - 1)
        self.tts.speak(text, rate, self._engine_voice(), tag="phrase")

    def on_sentence_word(self, token, tag):
        if self.masked:
            return
        info = lexicon.lookup(token)
        if self.s_click_speak and info:
            self.speak_word(info["word"] if info else token)
        if info:
            fill_word_detail(self.word_body, self, info, wrap=286,
                             context_sentence=(self.current or {}).get("text", ""),
                             context_level=self.level_key)
            self.word_sf.scroll_top()
        else:
            self._show_word_placeholder("词库暂未收录：%s\n（可以把词形告诉我，后续补充进词库）" % token)

    # ---- 热键
    def _typing_in_entry(self):
        try:
            w = self.root.focus_get()
        except Exception:
            return False
        return isinstance(w, (tk.Entry, ttk.Entry))

    def _key_space(self, _e):
        if self._typing_in_entry():
            return
        if self.active_page == "study":
            self.speak_sentence(False)
            return "break"

    def _key_new(self, _e):
        if self._typing_in_entry() or self.active_page != "study":
            return
        self.new_sentence(auto=True)
        return "break"

    def _key_translate(self, _e):
        if self._typing_in_entry() or self.active_page != "study":
            return
        self.toggle_reveal()
        return "break"

    def _key_reveal_sentence(self, _e):
        if self._typing_in_entry() or self.active_page != "study":
            return
        if self.masked:
            self.reveal_sentence()
            return "break"

    # ---- 语音状态轮询
    def _poll_tts(self):
        try:
            busy = self.tts.busy()
            tag = self.tts.current_tag()
            phase = self.tts.current_phase()
            if busy:
                if phase == "synth":
                    text = "⏳ AI 语音合成中…"
                elif tag == "sentence":
                    text = "🔊 正在朗读句子…"
                elif tag == "word":
                    text = "🔊 正在读单词…"
                elif tag == "phrase":
                    text = "🔊 正在读短语…"
                else:
                    text = "🔊 正在朗读…"
            else:
                text = "● 就绪"
                err = self.tts.active_error
                if err:
                    text = "⚠ " + err[:46]
            # 学习页状态标签
            if text != self._last_status:
                self._last_status = text
                if hasattr(self, "play_status"):
                    self.play_status.configure(text=text, fg=C["accent2"] if busy else (C["amber"] if text.startswith("⚠") else C["muted"]))
            # 设置页试听状态标签
            if hasattr(self, "preview_lbl"):
                if busy and tag == "preview":
                    ptxt = "⏳ 正在合成试听语音…" if phase == "synth" else "🔊 正在试听…"
                    pfg = C["accent2"]
                elif (not busy) and text.startswith("⚠"):
                    ptxt, pfg = text, C["amber"]
                else:
                    ptxt, pfg = "", C["muted"]
                if getattr(self, "_last_preview_status", "") != ptxt:
                    self._last_preview_status = ptxt
                    self.preview_lbl.configure(text=ptxt, fg=pfg)
        except Exception:
            pass
        self.root.after(120, self._poll_tts)

    # ================================================================== 页面 2：单词本
    def _build_page_words(self):
        page = tk.Frame(self.main, bg=C["bg"])
        page.grid(row=0, column=0, sticky="nsew")
        self.pages["words"] = page
        self.page_frames["words"] = page
        page.grid_rowconfigure(2, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = tk.Frame(page, bg=C["bg"])
        top.grid(row=0, column=0, sticky="ew", padx=26, pady=(20, 10))
        tk.Label(top, text="单词本", bg=C["bg"], fg=C["text"], font=(UI, 20, "bold")).pack(side="left")
        self.words_count_lbl = tk.Label(top, text="共 0 个单词", bg=C["bg"], fg=C["muted"], font=(UI, 10))
        self.words_count_lbl.pack(side="left", padx=(12, 0), pady=(8, 0))

        # 搜索框
        self._ws_placeholder = "搜索单词或释义…"
        self.word_search_var = tk.StringVar(value=self._ws_placeholder)
        self.word_search_var.trace_add("write", lambda *a: self.refresh_wordbook())
        sbox = tk.Frame(top, bg=C["card2"], highlightbackground=C["border"], highlightthickness=1)
        sbox.pack(side="right")
        tk.Label(sbox, text="🔍", bg=C["card2"], fg=C["muted"], font=(UI, 10)).pack(side="left", padx=(10, 4), pady=6)
        self.word_search_entry = tk.Entry(sbox, textvariable=self.word_search_var, bg=C["card2"], fg=C["muted"], insertbackground=C["text"],
                                          relief="flat", bd=0, highlightthickness=0, font=(UI, 10), width=22)
        self.word_search_entry.pack(side="left", padx=(0, 8), pady=6)
        self.word_search_entry.bind("<FocusIn>", self._ws_focus_in)
        self.word_search_entry.bind("<FocusOut>", self._ws_focus_out)

        bar = tk.Frame(page, bg=C["bg"])
        bar.grid(row=1, column=0, sticky="w", padx=26, pady=(0, 4))
        make_btn(bar, "🔊 朗读所选", self.speak_selected_word, kind="primary", size=10, padx=12, pady=6).pack(side="left")
        make_btn(bar, "📖 查看词卡", self.open_selected_word, kind="secondary", size=10, padx=12, pady=6).pack(side="left", padx=(8, 0))
        make_btn(bar, "🗑 移除所选", self.remove_selected_word, kind="danger", size=10, padx=12, pady=6).pack(side="left", padx=(8, 0))
        make_btn(bar, "📤 导出 CSV", self.export_words, kind="secondary", size=10, padx=12, pady=6).pack(side="left", padx=(8, 0))
        self.btn_words_zh = make_btn(bar, "👁 揭幕所选释义", self.toggle_words_zh, kind="amber", size=10, padx=12, pady=6)
        self.btn_words_zh.pack(side="left", padx=(8, 0))
        tk.Label(bar, text="点释义可逐条揭幕 · 双击词打开词卡", bg=C["bg"], fg=C["muted"], font=(UI, 9)).pack(side="left", padx=(12, 0))

        body = card_frame(page)
        body.grid(row=2, column=0, sticky="nsew", padx=26, pady=(8, 24))
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(0, weight=1)
        cols = ("word", "phonetic", "sense", "time")
        self.words_tree = ttk.Treeview(body, columns=cols, show="headings", style="Echo.Treeview", selectmode="browse")
        for cid, txt, width, anchor, stretch in [
            ("word", "单词", 160, "w", False),
            ("phonetic", "音标", 150, "w", False),
            ("sense", "释义", 420, "w", True),
            ("time", "加入时间", 130, "center", False),
        ]:
            self.words_tree.heading(cid, text=txt, anchor=anchor)
            self.words_tree.column(cid, width=width, anchor=anchor, stretch=stretch)
        self.words_tree.grid(row=0, column=0, sticky="nsew", padx=(2, 0), pady=2)
        wsb = ttk.Scrollbar(body, orient="vertical", command=self.words_tree.yview, style="Echo.Vertical.TScrollbar")
        wsb.grid(row=0, column=1, sticky="ns")
        self.words_tree.configure(yscrollcommand=wsb.set)
        self.words_tree.bind("<Double-1>", lambda e: self.open_selected_word())
        self.words_tree.bind("<Return>", lambda e: self.open_selected_word())
        self.words_tree.bind("<Button-1>", self._on_words_click)
        self.words_tree.bind("<<TreeviewSelect>>", lambda e: self._sync_words_zh_btn())
        self.words_empty = tk.Label(body, text="单词本还是空的。\n去「听句学习」点击不认识的单词，点「＋ 加入单词本」。", bg=C["card"],
                                    fg=C["muted"], font=(UI, 11), justify="center")

    def _ws_focus_in(self, _e):
        if self.word_search_var.get() == self._ws_placeholder:
            self.word_search_var.set("")
            self.word_search_entry.configure(fg=C["text"])

    def _ws_focus_out(self, _e):
        if not self.word_search_var.get().strip():
            self.word_search_var.set(self._ws_placeholder)
            self.word_search_entry.configure(fg=C["muted"])

    def _word_sense_display(self, r):
        if str(r["id"]) in self.words_zh_revealed_ids:
            return r["sense"]
        return "🔒 中文释义已遮盖（点此释义可揭幕）"

    def _on_words_click(self, event):
        """单击释义列：只揭幕 / 隐藏这一行的释义；其他行保持原状态。"""
        try:
            row = self.words_tree.identify_row(event.y)
            col = self.words_tree.identify_column(event.x)
        except Exception:
            return None
        if not row:
            return None
        self.words_tree.selection_set(row)
        self.words_tree.focus(row)
        if col == "#3":
            self.toggle_word_zh(row)
            return "break"
        self._sync_words_zh_btn()
        return None

    def _sync_words_zh_btn(self):
        if not hasattr(self, "btn_words_zh"):
            return
        sel = self.words_tree.selection() if hasattr(self, "words_tree") else ()
        revealed = bool(sel and sel[0] in self.words_zh_revealed_ids)
        self.btn_words_zh.configure(text="🙈 隐藏所选释义" if revealed else "👁 揭幕所选释义")

    def toggle_word_zh(self, iid=None, value=None):
        """只切换指定（默认当前选中）单词的释义显示。"""
        if iid is None:
            sel = self.words_tree.selection()
            iid = sel[0] if sel else None
        if not iid:
            self.toast("先在列表里选一个单词")
            return
        key = str(iid)
        if value is None:
            value = key not in self.words_zh_revealed_ids
        if value:
            self.words_zh_revealed_ids.add(key)
        else:
            self.words_zh_revealed_ids.discard(key)
        for r in self.store.list_words(""):
            if str(r["id"]) == key:
                self.words_tree.item(key, values=(r["word"], r["phonetic"], self._word_sense_display(r),
                                                  short_time(r["created_at"])))
                break
        self._sync_words_zh_btn()

    def toggle_words_zh(self):
        """工具栏按钮：只揭幕 / 隐藏当前选中的这一条释义。"""
        self.toggle_word_zh()

    def refresh_wordbook(self):
        if not hasattr(self, "words_tree"):
            return
        search = ""
        try:
            search = self.word_search_var.get().strip()
            if search == self._ws_placeholder:
                search = ""
        except Exception:
            pass
        rows = self.store.list_words(search)
        self.words_tree.delete(*self.words_tree.get_children())
        for r in rows:
            self.words_tree.insert("", "end", iid=str(r["id"]), values=(r["word"], r["phonetic"], self._word_sense_display(r),
                                                                       short_time(r["created_at"])))
        if rows:
            self.words_empty.place_forget()
            self.words_tree.selection_set(str(rows[0]["id"]))
        else:
            self.words_tree.delete(*self.words_tree.get_children())
            if search:
                self.words_empty.configure(text="没有找到匹配「%s」的单词" % search)
            else:
                self.words_empty.configure(text="单词本还是空的。\n去「听句学习」点击不认识的单词，点「＋ 加入单词本」。")
            self.words_empty.place(relx=0.5, rely=0.45, anchor="center")
        self._sync_words_zh_btn()
        self.refresh_counts()

    def refresh_wordbook_if_needed(self):
        if hasattr(self, "words_tree") and self.active_page == "words":
            self.refresh_wordbook()
        elif hasattr(self, "words_tree"):
            # 标记待刷新
            self._words_dirty = True

    def _selected_word_row(self):
        sel = self.words_tree.selection()
        if not sel:
            return None
        iid = sel[0]
        for r in self.store.list_words(""):
            if str(r["id"]) == iid:
                return r
        return None

    def speak_selected_word(self):
        r = self._selected_word_row()
        if not r:
            self.toast("先在列表里选一个单词")
            return
        self.speak_word(r["word"])

    def open_selected_word(self):
        r = self._selected_word_row()
        if not r:
            self.toast("先在列表里选一个单词")
            return
        info = lexicon.lookup(r["word"])
        if not info:
            self.toast("词库暂未收录：%s" % r["word"])
            return
        self.speak_word(info["word"])
        pop = WordPopup(self, info, r.get("sentence", ""), r.get("source_level", ""),
                        masked_zh=str(r["id"]) not in self.words_zh_revealed_ids)
        self._popups.append(pop)
        return pop

    def remove_selected_word(self):
        r = self._selected_word_row()
        if not r:
            self.toast("先在列表里选一个单词")
            return
        self.store.remove_word(r["word"])
        self.toast("已从单词本移除：%s" % r["word"])
        self.refresh_wordbook()

    def export_words(self):
        rows = self.store.list_words("")
        if not rows:
            self.toast("单词本还是空的，没有可导出的内容")
            return
        path = filedialog.asksaveasfilename(title="导出单词本", defaultextension=".csv",
                                            initialfile="我的单词本.csv", filetypes=[("CSV 文件", "*.csv")])
        if not path:
            return
        try:
            import csv
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["单词", "音标", "释义", "例句", "加入时间"])
                for r in rows:
                    w.writerow([r["word"], r["phonetic"], r["sense"], r["sentence"], r["created_at"].replace("T", " ")])
            self.toast("已导出 %d 个单词" % len(rows))
        except Exception as e:
            messagebox.showerror("导出失败", str(e))

    # ================================================================== 页面 3：收藏本
    def _build_page_favorites(self):
        page = tk.Frame(self.main, bg=C["bg"])
        page.grid(row=0, column=0, sticky="nsew")
        self.pages["favorites"] = page
        self.page_frames["favorites"] = page
        page.grid_rowconfigure(1, weight=1)
        page.grid_columnconfigure(0, weight=1)

        top = tk.Frame(page, bg=C["bg"])
        top.grid(row=0, column=0, sticky="ew", padx=26, pady=(20, 10))
        tk.Label(top, text="收藏本", bg=C["bg"], fg=C["text"], font=(UI, 20, "bold")).pack(side="left")
        self.fav_count_lbl = tk.Label(top, text="共 0 条收藏", bg=C["bg"], fg=C["muted"], font=(UI, 10))
        self.fav_count_lbl.pack(side="left", padx=(12, 0), pady=(8, 0))
        self.fav_filter = Segmented(top, [("all", "全部"), ("sentence", "句子"), ("phrase", "短语搭配")], "all",
                                    self._on_fav_filter, bg=C["bg"], size=10, padx=13, pady=6)
        self.fav_filter.pack(side="right")
        self.btn_fav_zh = make_btn(top, "👁 揭幕本条中文", self.toggle_fav_zh, kind="amber", size=9, padx=11, pady=6)
        self.btn_fav_zh.pack(side="right", padx=(0, 8), pady=(4, 0))

        main = tk.Frame(page, bg=C["bg"])
        main.grid(row=1, column=0, sticky="nsew", padx=26, pady=(0, 24))
        main.grid_columnconfigure(0, weight=5, uniform="fav")
        main.grid_columnconfigure(1, weight=6, uniform="fav")
        main.grid_rowconfigure(0, weight=1)

        left = card_frame(main)
        left.grid(row=0, column=0, sticky="nsew", padx=(0, 10))
        left.grid_rowconfigure(0, weight=1)
        left.grid_columnconfigure(0, weight=1)
        cols = ("kind", "content", "time")
        self.fav_tree = ttk.Treeview(left, columns=cols, show="headings", style="Echo.Treeview", selectmode="browse")
        for cid, txt, width, anchor, stretch in [
            ("kind", "类型", 62, "center", False),
            ("content", "内容", 210, "w", True),
            ("time", "收藏时间", 96, "center", False),
        ]:
            self.fav_tree.heading(cid, text=txt, anchor=anchor)
            self.fav_tree.column(cid, width=width, anchor=anchor, stretch=stretch)
        self.fav_tree.grid(row=0, column=0, sticky="nsew", padx=(2, 0), pady=2)
        fsb = ttk.Scrollbar(left, orient="vertical", command=self.fav_tree.yview, style="Echo.Vertical.TScrollbar")
        fsb.grid(row=0, column=1, sticky="ns")
        self.fav_tree.configure(yscrollcommand=fsb.set)
        self.fav_tree.bind("<<TreeviewSelect>>", lambda e: self._on_fav_select())
        self.fav_tree.bind("<Double-1>", lambda e: self.speak_selected_favorite())
        self.fav_empty = tk.Label(left, text="收藏本还是空的。\n听句时点「⭐ 收藏句子」，或点短语旁的「＋收藏」。", bg=C["card"],
                                  fg=C["muted"], font=(UI, 11), justify="center")

        # 右侧详情
        right = card_frame(main)
        right.grid(row=0, column=1, sticky="nsew", padx=(0, 0))
        right.grid_rowconfigure(1, weight=1)
        right.grid_columnconfigure(0, weight=1)
        rh = tk.Frame(right, bg=C["card"])
        rh.grid(row=0, column=0, sticky="ew", padx=20, pady=(16, 4))
        self.fav_detail_head = tk.Label(rh, text="详情", bg=C["card"], fg=C["text"], font=(UI, 12, "bold"))
        self.fav_detail_head.pack(side="left")
        self.fav_detail_time = tk.Label(rh, text="", bg=C["card"], fg=C["muted"], font=(UI, 9))
        self.fav_detail_time.pack(side="right")
        self.fav_sf = ScrollFrame(right, bg=C["card"])
        self.fav_sf.grid(row=1, column=0, sticky="nsew", padx=(20, 6), pady=(4, 14))
        self.fav_detail = self.fav_sf.inner
        self.fav_current = None
        self._show_fav_placeholder()

    def _sync_fav_zh_btn(self):
        if not hasattr(self, "btn_fav_zh"):
            return
        cur = getattr(self, "fav_current", None)
        revealed = bool(cur and str(cur["id"]) in self.fav_zh_revealed_ids)
        self.btn_fav_zh.configure(text="🙈 隐藏本条中文" if revealed else "👁 揭幕本条中文")

    def _fav_is_revealed(self, row):
        return bool(row and str(row["id"]) in self.fav_zh_revealed_ids)

    def toggle_fav_zh(self, fav_id=None, value=None):
        """只揭幕 / 隐藏指定（默认当前选中）这一条收藏的中文，其他收藏不受影响。"""
        if fav_id is None:
            fav_id = self.fav_current["id"] if self.fav_current else None
        if fav_id is None:
            return
        key = str(fav_id)
        if value is None:
            value = key not in self.fav_zh_revealed_ids
        if value:
            self.fav_zh_revealed_ids.add(key)
        else:
            self.fav_zh_revealed_ids.discard(key)
        self.refresh_favorites()

    def _on_fav_filter(self, key):
        self.fav_filter.set(key)
        self.refresh_favorites()

    def _fav_locked_box(self, parent, title="🔒 中文已遮盖", hint="先自己回忆意思，再揭幕核对。", fav_id=None):
        box = tk.Frame(parent, bg=C["card2"])
        box.pack(fill="x")
        row = tk.Frame(box, bg=C["card2"])
        row.pack(fill="x", padx=10, pady=8)
        tk.Label(row, text=title, bg=C["card2"], fg=C["text"], font=(UI, 11, "bold")).pack(side="left")
        make_btn(row, "👁 揭幕本条", lambda: self.toggle_fav_zh(fav_id, True), kind="amber", size=9, padx=10, pady=4).pack(side="right")
        tk.Label(box, text=hint, bg=C["card2"], fg=C["muted"], font=(UI, 9)).pack(anchor="w", padx=10, pady=(0, 8))
        return box

    def _show_fav_placeholder(self, text=None):
        clear_children(self.fav_detail)
        self.fav_detail_head.configure(text="详情")
        self.fav_detail_time.configure(text="")
        self.fav_current = None
        self._sync_fav_zh_btn()
        box = tk.Frame(self.fav_detail, bg=C["card"])
        box.pack(fill="both", expand=True, pady=(70, 0))
        tk.Label(box, text="⭐", bg=C["card"], fg=C["amber"], font=(UI, 26)).pack(pady=(0, 8))
        tk.Label(box, text=text or "从左侧选择一条收藏\n句子可点击任意单词听发音、查词义", bg=C["card"], fg=C["muted"],
                 font=(UI, 10), justify="center").pack()

    def refresh_favorites(self):
        if not hasattr(self, "fav_tree"):
            return
        kind = self.fav_filter.value if hasattr(self, "fav_filter") else "all"
        rows = self.store.list_favorites(None if kind == "all" else kind, "")
        self.fav_tree.delete(*self.fav_tree.get_children())
        kind_zh = {"sentence": "句子", "phrase": "短语"}
        for r in rows:
            content = r["content"]
            if r["kind"] == "phrase":
                zh = r["extra"] or ""
                if zh:
                    content = "%s  ·  %s" % (r["content"], zh if self._fav_is_revealed(r) else "🔒 中文已遮盖")
            self.fav_tree.insert("", "end", iid=str(r["id"]), values=(kind_zh.get(r["kind"], r["kind"]), content, short_time(r["created_at"])))
        if rows:
            self.fav_empty.place_forget()
            prev_id = str(self.fav_current["id"]) if self.fav_current else ""
            chosen = rows[0]
            for r in rows:
                if str(r["id"]) == prev_id:
                    chosen = r
                    break
            self.fav_tree.selection_set(str(chosen["id"]))
            self._show_fav_detail(chosen)
        else:
            self._show_fav_placeholder("还没有这类收藏" if kind != "all" else None)
        self.refresh_counts()

    def _on_fav_select(self):
        sel = self.fav_tree.selection()
        if not sel:
            return
        iid = sel[0]
        for r in self.store.list_favorites("", ""):
            if str(r["id"]) == iid:
                self._show_fav_detail(r)
                break

    def _fav_rows(self):
        return self.store.list_favorites("", "")

    def _show_fav_detail(self, row):
        self.fav_current = row
        clear_children(self.fav_detail)
        self.fav_sf.scroll_top()
        kind = row["kind"]
        revealed = self._fav_is_revealed(row)
        self._sync_fav_zh_btn()
        created = short_time(row["created_at"])
        self.fav_detail_time.configure(text="收藏于 " + created)
        if kind == "phrase":
            self.fav_detail_head.configure(text="短语搭配")
            tk.Label(self.fav_detail, text=row["content"], bg=C["card"], fg=C["text"], font=(EN, 24, "bold"),
                     wraplength=430, justify="left", anchor="w").pack(anchor="w", pady=(6, 6))
            if row["extra"]:
                if revealed:
                    tk.Label(self.fav_detail, text=row["extra"], bg=C["card"], fg=C["accent2"], font=(UI, 13),
                             wraplength=430, justify="left", anchor="w").pack(anchor="w", pady=(0, 12))
                else:
                    self._fav_locked_box(self.fav_detail, "🔒 中文意思已遮盖", fav_id=row["id"])
            else:
                tk.Frame(self.fav_detail, bg=C["card"], height=8).pack(anchor="w")
            btns = tk.Frame(self.fav_detail, bg=C["card"])
            btns.pack(anchor="w", pady=(4, 10))
            make_btn(btns, "🔊 朗读", lambda: self.speak_phrase(row["content"]), kind="primary", size=10, padx=12, pady=7).pack(side="left")
            make_btn(btns, "🐢 慢速", lambda: self.speak_phrase_slow(row["content"]), kind="secondary", size=10, padx=12, pady=7).pack(side="left", padx=(8, 0))
            make_btn(btns, "🗑 取消收藏", lambda: self.remove_favorite(row["id"]), kind="danger", size=10, padx=12, pady=7).pack(side="left", padx=(8, 0))
            tk.Label(self.fav_detail, text="💡 提示：收藏的句子可以点击任意单词听发音、查词卡；短语可直接复读或加入生词本。", bg=C["card"],
                     fg=C["muted"], font=(UI, 9), wraplength=430, justify="left").pack(anchor="w", pady=(10, 0))
            return

        # 句子收藏
        extra = {}
        try:
            extra = json.loads(row["extra"] or "{}")
        except Exception:
            extra = {}
        g = extra.get("grammar", {}) or {}
        self.fav_detail_head.configure(text="收藏句子")
        badges = tk.Frame(self.fav_detail, bg=C["card"])
        badges.pack(anchor="w", pady=(4, 6))
        if extra.get("level"):
            make_badge(badges, extra["level"], "#12354D", C["accent"]).pack(side="left")
        if extra.get("tier"):
            make_badge(badges, TIER_NAME.get(extra["tier"], extra["tier"]), C["card2"], C["text2"]).pack(side="left", padx=(6, 0))
        if g.get("tense"):
            make_badge(badges, g.get("tense"), C["card2"], C["text2"]).pack(side="left", padx=(6, 0))

        st = ClickableSentence(self.fav_detail, self._on_fav_word, font_size=20, height=3, bg=C["card"])
        st.load(row["content"], height=2 if len(row["content"].split()) <= 10 else (3 if len(row["content"].split()) <= 19 else 4))
        st.pack(fill="x", pady=(4, 10))

        btns = tk.Frame(self.fav_detail, bg=C["card"])
        btns.pack(anchor="w", pady=(0, 6))
        make_btn(btns, "🔊 朗读", lambda: self._fav_speak_sentence(row, False), kind="primary", size=10, padx=12, pady=7).pack(side="left")
        make_btn(btns, "🐢 慢速", lambda: self._fav_speak_sentence(row, True), kind="secondary", size=10, padx=12, pady=7).pack(side="left", padx=(8, 0))
        make_btn(btns, "🗑 取消收藏", lambda: self.remove_favorite(row["id"]), kind="danger", size=10, padx=12, pady=7).pack(side="left", padx=(8, 0))

        if extra.get("zh"):
            tk.Label(self.fav_detail, text="中文翻译", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(10, 4))
            if revealed:
                zf = tk.Frame(self.fav_detail, bg=C["card2"])
                zf.pack(fill="x")
                tk.Label(zf, text=extra["zh"], bg=C["card2"], fg=C["text"], font=(UI, 11), wraplength=420, justify="left",
                         anchor="w").pack(anchor="w", padx=10, pady=8)
            else:
                self._fav_locked_box(self.fav_detail, "🔒 中文翻译已遮盖", fav_id=row["id"])

        if g.get("pattern") or g.get("notes"):
            tk.Label(self.fav_detail, text="语法解析", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(12, 4))
            if not revealed:
                self._fav_locked_box(self.fav_detail, "🔒 中文解析已遮盖", fav_id=row["id"])
            else:
                gf = tk.Frame(self.fav_detail, bg=C["card2"])
                gf.pack(fill="x")
                if g.get("pattern"):
                    tk.Label(gf, text="句型：" + g["pattern"], bg=C["card2"], fg=C["accent2"], font=(UI, 10), wraplength=420,
                             justify="left", anchor="w").pack(anchor="w", padx=10, pady=(8, 2))
                for n in g.get("notes", []) or []:
                    tk.Label(gf, text="• " + n, bg=C["card2"], fg=C["text2"], font=(UI, 10), wraplength=420, justify="left",
                             anchor="w").pack(anchor="w", padx=10, pady=2)
                tk.Frame(gf, bg=C["card2"], height=4).pack()

        chunks = g.get("chunks") or []
        if chunks:
            tk.Label(self.fav_detail, text="短语与搭配", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold")).pack(anchor="w", pady=(12, 4))
            for en, zh in chunks:
                r = tk.Frame(self.fav_detail, bg=C["card2"])
                r.pack(fill="x", pady=2)
                l = tk.Label(r, text="🔊 " + en, bg=C["card2"], fg=C["accent2"], font=(EN, 11, "bold"), cursor="hand2")
                l.pack(side="left", padx=(10, 6), pady=6)
                l.bind("<Button-1>", lambda e, t=en: self.speak_phrase(t))
                tk.Label(r, text=(zh if revealed else "🔒 中文已遮盖"), bg=C["card2"], fg=C["text2"], font=(UI, 10)).pack(side="left", pady=6)
                if not self.store.favorite_exists("phrase", en):
                    add = tk.Label(r, text="＋收藏", bg=C["card2"], fg=C["muted"], font=(UI, 9, "bold"), cursor="hand2")
                    add.pack(side="right", padx=10)
                    add.bind("<Button-1>", lambda e, t=en, z=zh: self.collect_phrase(t, z))

    def speak_phrase_slow(self, text):
        if self.tts.available:
            self.tts.speak(text, self.s_slow, self._engine_voice(), tag="phrase")

    def _on_fav_word(self, token, tag):
        info = lexicon.lookup(token)
        if not info:
            self.toast("词库暂未收录：%s" % token)
            return
        if self.s_click_speak:
            self.speak_word(info["word"])
        pop = WordPopup(self, info, self.fav_current["content"] if self.fav_current else "", "",
                        masked_zh=not self._fav_is_revealed(self.fav_current))
        self._popups.append(pop)

    def _fav_speak_sentence(self, row, slow):
        if not self.tts.available:
            return
        self.tts.speak(row["content"], self.s_slow if slow else self.s_rate, self._engine_voice(), tag="sentence")
        try:
            self.store.bump("plays")
        except Exception:
            pass

    def speak_selected_favorite(self):
        if not self.fav_current:
            return
        if self.fav_current["kind"] == "phrase":
            self.speak_phrase(self.fav_current["content"])
        else:
            self._fav_speak_sentence(self.fav_current, False)

    def remove_favorite(self, fav_id):
        self.store.remove_favorite(fav_id)
        self.toast("已取消收藏")
        self.refresh_favorites()

    # ================================================================== 页面 4：设置
    def _build_page_settings(self):
        page = tk.Frame(self.main, bg=C["bg"])
        page.grid(row=0, column=0, sticky="nsew")
        self.pages["settings"] = page
        self.page_frames["settings"] = page

        top = tk.Frame(page, bg=C["bg"])
        top.pack(fill="x", padx=26, pady=(20, 8))
        tk.Label(top, text="设置", bg=C["bg"], fg=C["text"], font=(UI, 20, "bold")).pack(side="left")

        sf = ScrollFrame(page, bg=C["bg"])
        sf.pack(fill="both", expand=True, padx=(26, 10), pady=(4, 10))
        wrap = sf.inner
        wrap.configure(padx=0)

        def section(title, subtitle=""):
            f = card_frame(wrap)
            f.pack(fill="x", pady=(0, 12), padx=(0, 12))
            tk.Label(f, text=title, bg=C["card"], fg=C["text"], font=(UI, 12, "bold")).pack(anchor="w", padx=20, pady=(14, 2))
            if subtitle:
                tk.Label(f, text=subtitle, bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(anchor="w", padx=20, pady=(0, 6))
            return f

        # ---- 语音 ----
        sec = section("🔊 语音与朗读", "默认使用 AI 神经语音（在线自然音色，需要联网；听过的句子/单词自动缓存，可离线复听）；断网时自动改用系统语音")
        body = tk.Frame(sec, bg=C["card"])
        body.pack(fill="x", padx=20, pady=(4, 14))

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=6)
        tk.Label(row, text="朗读引擎", bg=C["card"], fg=C["text2"], font=(UI, 10), width=14, anchor="w").pack(side="left", anchor="n")
        self.engine_btns_frame = tk.Frame(row, bg=C["card"])
        self.engine_btns_frame.pack(side="left", fill="x", expand=True)
        self._build_engine_options()

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=6)
        tk.Label(row, text="英文声音", bg=C["card"], fg=C["text2"], font=(UI, 10), width=14, anchor="w").pack(side="left", anchor="n")
        self.voice_btns_frame = tk.Frame(row, bg=C["card"])
        self.voice_btns_frame.pack(side="left", fill="x", expand=True)
        self._build_voice_options()

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=6)
        tk.Label(row, text="默认语速", bg=C["card"], fg=C["text2"], font=(UI, 10), width=14, anchor="w").pack(side="left")
        self.rate_lbl = tk.Label(row, text="", bg=C["card"], fg=C["accent2"], font=(EN, 11, "bold"), width=10, anchor="w")
        self.rate_scale = tk.Scale(row, from_=-5, to=5, resolution=1, orient="horizontal", showvalue=0, length=260,
                                   bg="#3B5E8C", fg=C["text"], troughcolor="#0A1526", highlightthickness=0, bd=0,
                                   activebackground=C["accent2"], sliderrelief="flat", sliderlength=22, width=10,
                                   command=self._on_rate_change)
        self.rate_scale.set(self.s_rate)
        self.rate_scale.pack(side="left", padx=(0, 10))
        self.rate_lbl.pack(side="left")
        self._update_rate_label(self.s_rate)

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=6)
        tk.Label(row, text="慢速朗读语速", bg=C["card"], fg=C["text2"], font=(UI, 10), width=14, anchor="w").pack(side="left")
        self.slow_lbl = tk.Label(row, text="", bg=C["card"], fg=C["accent2"], font=(EN, 11, "bold"), width=10, anchor="w")
        self.slow_scale = tk.Scale(row, from_=-9, to=-1, resolution=1, orient="horizontal", showvalue=0, length=260,
                                   bg="#3B5E8C", fg=C["text"], troughcolor="#0A1526", highlightthickness=0, bd=0,
                                   activebackground=C["accent2"], sliderrelief="flat", sliderlength=22, width=10,
                                   command=self._on_slow_change)
        self.slow_scale.set(self.s_slow)
        self.slow_scale.pack(side="left", padx=(0, 10))
        self.slow_lbl.pack(side="left")
        self._update_slow_label(self.s_slow)

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=(10, 2))
        make_btn(row, "▶ 试听当前设置", self._preview_voice, kind="primary", size=10, padx=14, pady=7).pack(side="left")
        make_btn(row, "⏹ 停止", self.stop_speech, kind="secondary", size=10, padx=12, pady=7).pack(side="left", padx=(8, 0))
        self.preview_lbl = tk.Label(row, text="", bg=C["card"], fg=C["muted"], font=(UI, 9, "bold"))
        self.preview_lbl.pack(side="left", padx=(12, 0))
        tk.Label(body, text="试听句：Practice makes perfect. Small steps every day lead to big progress.",
                 bg=C["card"], fg=C["muted"], font=(EN, 9)).pack(anchor="w", pady=(2, 0))

        row = tk.Frame(body, bg=C["card"])
        row.pack(fill="x", pady=(10, 2))
        tk.Label(row, text="语音缓存", bg=C["card"], fg=C["text2"], font=(UI, 10), width=14, anchor="w").pack(side="left")
        self.cache_lbl = tk.Label(row, text="", bg=C["card"], fg=C["muted"], font=(UI, 9))
        self.cache_lbl.pack(side="left")
        make_btn(row, "🧹 清空语音缓存", self._clear_audio_cache, kind="secondary", size=9, padx=10, pady=4).pack(side="left", padx=(12, 0))
        self._refresh_cache_label()

        # ---- 学习偏好 ----
        sec = section("🎯 学习偏好", "按自己的节奏来：先听再看，效果更好")
        body = tk.Frame(sec, bg=C["card"])
        body.pack(fill="x", padx=20, pady=(2, 14))
        self.var_auto_read = tk.BooleanVar(value=self.s_auto_read)
        self.var_mask_sentence = tk.BooleanVar(value=self.s_mask_sentence)
        self.var_auto_reveal = tk.BooleanVar(value=self.s_auto_reveal)
        self.var_click_speak = tk.BooleanVar(value=self.s_click_speak)
        for text, var, key in [
            ("生成新句子后自动朗读一遍", self.var_auto_read, "auto_read"),
            ("生成新句子后先遮盖英文句子（先听再手动揭幕，默认开启）", self.var_mask_sentence, "mask_sentence"),
            ("揭幕后直接显示中文翻译（关闭则需再点「揭幕中文」）", self.var_auto_reveal, "auto_reveal"),
            ("点击句子中的单词时立即朗读该单词", self.var_click_speak, "click_speak"),
        ]:
            cb = tk.Checkbutton(body, text=text, variable=var, bg=C["card"], fg=C["text"], selectcolor=C["card2"],
                                activebackground=C["card"], activeforeground=C["text"], font=(UI, 10), bd=0,
                                highlightthickness=0, cursor="hand2", command=lambda v=var, k=key: self._on_pref_change(v, k),
                                anchor="w")
            cb.pack(anchor="w", pady=4)

        # ---- 学习统计 ----
        sec = section("📊 学习统计", "数据保存在主程序目录的 EchoEnglishData 文件夹，跟随主程序移动")
        body = tk.Frame(sec, bg=C["card"])
        body.pack(fill="x", padx=20, pady=(2, 16))
        self.stat_labels = {}
        stat_row = tk.Frame(body, bg=C["card"])
        stat_row.pack(fill="x", pady=(0, 10))
        for key, label in [("today", "今日已听句子"), ("plays", "今日朗读次数"), ("total", "累计生成句子"), ("streak", "连续学习天数")]:
            box = tk.Frame(stat_row, bg=C["card2"])
            box.pack(side="left", padx=(0, 10))
            v = tk.Label(box, text="0", bg=C["card2"], fg=C["accent2"], font=(EN, 18, "bold"))
            v.pack(anchor="w", padx=14, pady=(8, 0))
            tk.Label(box, text=label, bg=C["card2"], fg=C["muted"], font=(UI, 9)).pack(anchor="w", padx=14, pady=(0, 8))
            self.stat_labels[key] = v
        self.chart = tk.Canvas(body, height=120, bg=C["card"], highlightthickness=0, bd=0)
        self.chart.pack(fill="x", pady=(4, 0))

        # ---- 数据与关于 ----
        sec = section("🗂 数据与关于", "")
        body = tk.Frame(sec, bg=C["card"])
        body.pack(fill="x", padx=20, pady=(2, 14))
        data_note = "数据文件（便携模式，跟随主程序位置）：" if self.store.portable else "数据文件（主程序目录不可写，暂存于 AppData）："
        tk.Label(body, text=data_note + self.store.path, bg=C["card"], fg=C["muted"], font=(UI, 9), wraplength=700,
                 justify="left", anchor="w").pack(anchor="w", pady=(0, 8))
        row = tk.Frame(body, bg=C["card"])
        row.pack(anchor="w")
        make_btn(row, "📂 打开数据文件夹", self._open_data_dir, kind="secondary", size=10, padx=12, pady=6).pack(side="left")
        tk.Label(row, text="%s v%s  ·  数据随程序  ·  AI 神经语音在线合成 / 断网自动回退  ·  词典 %d 词条 / %d 词形索引  ·  快捷键：空格 重听、N 新句子、T 中文、Esc 停止"
                 % (APP_TITLE, APP_VERSION, lexicon.stats()["entries"], lexicon.stats()["index"]),
                 bg=C["card"], fg=C["muted"], font=(UI, 9)).pack(side="left", padx=(14, 0))

    def _build_engine_options(self):
        clear_children(self.engine_btns_frame)
        options = [("neural", "✨ AI 神经语音 · 更自然（推荐）"), ("sapi", "💻 系统语音 · 纯离线")]
        for key, text in options:
            lbl = tk.Label(self.engine_btns_frame, text=text, font=(UI, 9, "bold"), padx=12, pady=6, cursor="hand2")
            lbl.pack(side="left", padx=(0, 8))
            if key == self.s_engine:
                lbl.configure(bg=C["accent"], fg=C["accent_dark"])
            else:
                lbl.configure(bg=C["card2"], fg=C["text2"])
            lbl.bind("<Button-1>", lambda e, k=key: self._on_engine_change(k))

    def _on_engine_change(self, key):
        if key == self.s_engine:
            return
        if key == "neural" and not self.tts.neural_available:
            self.toast("AI 语音组件不可用，继续使用系统语音")
            return
        if key == "sapi" and not self.tts.sapi.available:
            self.toast("未检测到可用的系统语音（SAPI）")
            return
        self.s_engine = self.tts.set_backend(key)
        self.store.set_setting("engine", self.s_engine)
        self._build_engine_options()
        self._build_voice_options()
        self._refresh_cache_label()
        self._preview_voice()

    def _build_voice_options(self):
        clear_children(self.voice_btns_frame)
        if self.s_engine == "neural":
            if self.s_nvoice not in NEURAL_VOICE_IDS:
                self.s_nvoice = NEURAL_DEFAULT_VOICE
            for i, v in enumerate(NEURAL_VOICES):
                vid, short, desc = v["id"], v["short"], v["desc"]
                lbl = tk.Label(self.voice_btns_frame, text="%s\n%s" % (short, desc), font=(UI, 9, "bold"),
                               padx=12, pady=5, cursor="hand2", justify="left", anchor="w")
                lbl.grid(row=i // 4, column=i % 4, sticky="w", padx=(0, 8), pady=3)

                def choose(n=vid):
                    self.s_nvoice = n
                    self.store.set_setting("voice_neural", n)
                    self._build_voice_options()
                    self._preview_voice()

                lbl.bind("<Button-1>", lambda e, n=vid: choose(n))
                if vid == self.s_nvoice:
                    lbl.configure(bg=C["accent"], fg=C["accent_dark"])
                else:
                    lbl.configure(bg=C["card2"], fg=C["text2"])
            return

        voices = self.tts.sapi.english_voices()
        names = [v["name"] for v in voices]
        if not names:
            tk.Label(self.voice_btns_frame, text="未检测到英文语音（在 Windows「设置 → 时间和语言 → 语音」里添加英语语音包即可）",
                     bg=C["card"], fg=C["red"], font=(UI, 9)).pack(side="left")
            return
        if self.s_voice not in names:
            self.s_voice = getattr(self.tts.sapi, "default_voice", names[0])
            if self.s_voice not in names:
                self.s_voice = names[0]
            self.tts.set_sapi_voice(self.s_voice)
        for v in voices:
            name = v["name"]
            short = name.replace("Microsoft ", "").replace(" Desktop", "")
            lbl = tk.Label(self.voice_btns_frame, text=short, font=(UI, 9, "bold"), padx=12, pady=6, cursor="hand2")
            lbl.pack(side="left", padx=(0, 8))

            def choose(n=name):
                self.s_voice = n
                self.store.set_setting("voice", n)
                self.tts.set_sapi_voice(n)
                self._build_voice_options()
                self._preview_voice()

            lbl.bind("<Button-1>", lambda e, n=name: choose(n))
            if name == self.s_voice:
                lbl.configure(bg=C["accent"], fg=C["accent_dark"])
            else:
                lbl.configure(bg=C["card2"], fg=C["text2"])

    def _refresh_cache_label(self):
        if not hasattr(self, "cache_lbl"):
            return
        try:
            n, size = self.tts.cache_stats()
        except Exception:
            n, size = 0, 0
        if size >= 1024 * 1024:
            sz = "%.1f MB" % (size / 1048576.0)
        else:
            sz = "%.0f KB" % (size / 1024.0)
        if self.s_engine == "neural":
            txt = "已缓存 %d 条（%s）· 再次朗读无需联网 · 位于 EchoEnglishData\\audio_cache" % (n, sz)
        else:
            txt = "系统语音纯离线，无需缓存（AI 语音缓存：%d 条 / %s）" % (n, sz)
        self.cache_lbl.configure(text=txt)

    def _clear_audio_cache(self):
        self.tts.stop()
        self.root.after(250, self._do_clear_audio_cache)

    def _do_clear_audio_cache(self):
        try:
            removed = self.tts.clear_cache()
        except Exception:
            removed = 0
        self._refresh_cache_label()
        self.toast("已清空语音缓存（%d 个文件）" % removed if removed else "语音缓存已是空的")

    def _update_rate_label(self, val):
        v = int(float(val))
        desc = "很慢" if v <= -4 else ("偏慢" if v <= -1 else ("正常" if v == 0 else ("稍快" if v <= 3 else "很快")))
        self.rate_lbl.configure(text="%+d · %s" % (v, desc))

    def _update_slow_label(self, val):
        v = int(float(val))
        desc = "极慢" if v <= -7 else ("很慢" if v <= -4 else "偏慢")
        self.slow_lbl.configure(text="%+d · %s" % (v, desc))

    def _on_rate_change(self, val):
        v = int(float(val))
        self.s_rate = v
        self.store.set_setting("rate", v)
        self._update_rate_label(v)

    def _on_slow_change(self, val):
        v = int(float(val))
        self.s_slow = v
        self.store.set_setting("slow_rate", v)
        self._update_slow_label(v)

    def _preview_voice(self):
        if not self.tts.available:
            self.toast("没有检测到可用的语音引擎")
            return
        sample = "Practice makes perfect. Small steps every day lead to big progress."
        self.tts.speak(sample, self.s_rate, self._engine_voice(), tag="preview")

    def _on_pref_change(self, var, key):
        val = bool(var.get())
        self.store.set_setting(key, "1" if val else "0")
        if key == "auto_read":
            self.s_auto_read = val
        elif key == "mask_sentence":
            self.s_mask_sentence = val
            if self.current:
                if val:
                    self.mask_current_sentence()
                else:
                    self.reveal_sentence()
        elif key == "auto_reveal":
            self.s_auto_reveal = val
            if self.current and not self.masked:
                self.revealed = val
                self._render_translation()
                self._sync_reveal_buttons()
        elif key == "click_speak":
            self.s_click_speak = val

    def _update_settings_stats(self):
        day = self.store.get_day()
        totals = self.store.get_totals()
        self.stat_labels["today"].configure(text=str(day["sentences"]))
        self.stat_labels["plays"].configure(text=str(day["plays"]))
        self.stat_labels["total"].configure(text=str(totals["sentences"]))
        self.stat_labels["streak"].configure(text=str(self.store.get_streak()))
        self._draw_chart()

    def _draw_chart(self):
        cv = self.chart
        cv.delete("all")
        try:
            cv.update_idletasks()
            w = max(300, cv.winfo_width())
        except Exception:
            w = 600
        days = list(reversed(self.store.recent_days(7)))
        h = 120
        pad_l, pad_b, pad_t = 10, 26, 14
        plot_h = h - pad_b - pad_t
        mx = max([d["sentences"] for d in days] + [1])
        n = len(days)
        slot = (w - pad_l * 2) / max(1, n)
        bar_w = min(46, slot * 0.52)
        for i, d in enumerate(days):
            x = pad_l + slot * i + (slot - bar_w) / 2
            bh = max(3, plot_h * d["sentences"] / mx)
            y0 = pad_t + plot_h - bh
            today = i == n - 1
            color = C["accent"] if today else "#2E6C8F"
            cv.create_rectangle(x, y0, x + bar_w, pad_t + plot_h, fill=color, outline="")
            cv.create_text(x + bar_w / 2, y0 - 8, text=str(d["sentences"]), fill=C["text2"], font=(EN, 9, "bold"))
            try:
                dt = datetime.date.fromisoformat(d["day"])
                lab = "今天" if today else dt.strftime("%m-%d")
            except Exception:
                lab = d["day"][5:]
            cv.create_text(x + bar_w / 2, pad_t + plot_h + 12, text=lab, fill=C["muted"], font=(UI, 8))

    def _open_data_dir(self):
        try:
            folder = os.path.dirname(self.store.path)
            if os.path.isdir(folder):
                os.startfile(folder)
            else:
                self.toast("数据文件夹还不存在")
        except Exception as e:
            self.toast("打开失败：%s" % e)

    # ------------------------------------------------------------------ 关闭
    def on_close(self):
        try:
            self.tts.shutdown()
        except Exception:
            pass
        try:
            self.store.close()
        except Exception:
            pass
        self.root.destroy()


def main():
    root = tk.Tk()
    try:
        root.tk.call("tk", "scaling", 1.0)
    except Exception:
        pass
    app = EchoApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()