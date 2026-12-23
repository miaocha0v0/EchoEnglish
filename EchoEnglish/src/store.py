# -*- coding: utf-8 -*-
"""本地数据存储（SQLite）：单词本、收藏本（句子/短语/搭配）、设置、学习统计。

便携模式：数据默认保存在「主程序目录\\EchoEnglishData\\echoenglish.db」，不占用 AppData，
数据跟随主程序位置；旧版位于 %APPDATA%\\EchoEnglish 的数据会在首次启动时自动迁移过来。
"""
import datetime
import json
import os
import shutil
import sqlite3
import sys
import threading


APP_DIR_NAME = "EchoEnglish"         # 旧版数据目录名（%APPDATA%\EchoEnglish）
DATA_DIR_NAME = "EchoEnglishData"    # 新版数据目录名（主程序目录\EchoEnglishData）
DB_FILENAME = "echoenglish.db"


def app_base_dir():
    """主程序所在目录：打包后为 exe 所在目录；源码运行时为项目根目录（src 的上一级）。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.dirname(here)


def legacy_db_path():
    base = os.environ.get("APPDATA") or os.path.expanduser("~")
    return os.path.join(base, APP_DIR_NAME, DB_FILENAME)


def portable_data_dir():
    return os.path.join(app_base_dir(), DATA_DIR_NAME)


def _dir_writable(path):
    try:
        os.makedirs(path, exist_ok=True)
        probe = os.path.join(path, ".write_test.tmp")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        return True
    except Exception:
        return False


def _migrate_legacy_db(new_path):
    """把旧版 %APPDATA%\\EchoEnglish\\echoenglish.db 迁移到新位置：复制 → 校验 → 删除旧文件。"""
    old = legacy_db_path()
    if os.path.abspath(old) == os.path.abspath(new_path):
        return False
    if not os.path.isfile(old) or os.path.exists(new_path):
        return False
    try:
        os.makedirs(os.path.dirname(new_path), exist_ok=True)
        shutil.copy2(old, new_path)
        if os.path.getsize(old) != os.path.getsize(new_path):
            raise IOError("size mismatch")
        con = sqlite3.connect(new_path)
        try:
            row = con.execute("PRAGMA quick_check").fetchone()
            if not row or row[0] != "ok":
                raise IOError("integrity check failed")
        finally:
            con.close()
    except Exception:
        # 迁移失败：清理不完整的副本，继续使用旧位置的数据
        try:
            if os.path.exists(new_path):
                os.remove(new_path)
        except Exception:
            pass
        return False
    # 迁移成功：删除旧数据文件（含可能的日志文件）与空目录，不再占用 AppData
    for suffix in ("", "-wal", "-shm", "-journal"):
        p = old + suffix
        try:
            if os.path.exists(p):
                os.remove(p)
        except Exception:
            pass
    try:
        os.rmdir(os.path.dirname(old))
    except OSError:
        pass
    return True


def default_db_path():
    """默认数据库路径：主程序目录\\EchoEnglishData\\echoenglish.db（便携模式）。

    - 首次启动时若发现旧版 %APPDATA%\\EchoEnglish\\echoenglish.db，会自动迁移并删除旧文件；
    - 仅当主程序目录不可写（例如放在受保护的系统目录）时，才退回旧版 AppData 路径；
    - 环境变量 ECHOENGLISH_DB 可覆盖路径（测试用）。
    """
    override = os.environ.get("ECHOENGLISH_DB", "").strip()
    if override:
        return override
    data_dir = portable_data_dir()
    new_path = os.path.join(data_dir, DB_FILENAME)
    if _dir_writable(data_dir):
        _migrate_legacy_db(new_path)
        return new_path
    return legacy_db_path()


def today_str():
    return datetime.date.today().isoformat()


class Store:
    def __init__(self, path=None):
        self.path = path or default_db_path()
        self.portable = (os.path.dirname(os.path.abspath(self.path)) == os.path.abspath(portable_data_dir()))
        os.makedirs(os.path.dirname(self.path), exist_ok=True)
        self._lock = threading.RLock()
        self._conn = sqlite3.connect(self.path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    # ------------------------------------------------------------------ 基础
    def _init_schema(self):
        with self._lock:
            c = self._conn.cursor()
            c.executescript(
                """
                CREATE TABLE IF NOT EXISTS words (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    word TEXT NOT NULL UNIQUE,
                    key TEXT NOT NULL,
                    phonetic TEXT DEFAULT '',
                    sense TEXT DEFAULT '',
                    sentence TEXT DEFAULT '',
                    source_level TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS favorites (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    kind TEXT NOT NULL,
                    content TEXT NOT NULL,
                    extra TEXT DEFAULT '',
                    created_at TEXT NOT NULL,
                    UNIQUE(kind, content)
                );
                CREATE TABLE IF NOT EXISTS settings (
                    key TEXT PRIMARY KEY,
                    value TEXT
                );
                CREATE TABLE IF NOT EXISTS daily_stats (
                    day TEXT PRIMARY KEY,
                    sentences INTEGER DEFAULT 0,
                    plays INTEGER DEFAULT 0,
                    words_added INTEGER DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS sentences (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    text TEXT NOT NULL,
                    zh TEXT DEFAULT '',
                    grammar TEXT DEFAULT '{}',
                    level TEXT DEFAULT '',
                    tier TEXT DEFAULT '',
                    source TEXT DEFAULT '',
                    created_at TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self):
        with self._lock:
            try:
                self._conn.commit()
                self._conn.close()
            except Exception:
                pass

    # ------------------------------------------------------------------ 设置
    def get_setting(self, key, default=None):
        with self._lock:
            r = self._conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
        if r is None:
            return default
        return r["value"]

    def set_setting(self, key, value):
        with self._lock:
            self._conn.execute(
                "INSERT INTO settings(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, str(value)),
            )
            self._conn.commit()

    # ------------------------------------------------------------------ 单词本
    def add_word(self, info, sentence="", level=""):
        """info 为 lexicon.lookup() 的返回。返回 True=新加入，False=已存在。"""
        word = info["word"]
        with self._lock:
            row = self._conn.execute("SELECT id FROM words WHERE word=?", (word,)).fetchone()
            if row:
                # 若之前没保存例句，这次补上
                if sentence:
                    self._conn.execute("UPDATE words SET sentence=? WHERE id=? AND (sentence IS NULL OR sentence='')",
                                       (sentence, row["id"]))
                    self._conn.commit()
                return False
            self._conn.execute(
                "INSERT INTO words(word,key,phonetic,sense,sentence,source_level,created_at) VALUES(?,?,?,?,?,?,?)",
                (word, info.get("key", word.lower()), info.get("phonetic", ""), info.get("sense", ""),
                 sentence, level, datetime.datetime.now().isoformat(timespec="seconds")),
            )
            self._conn.commit()
        self.bump("words_added")
        return True

    def remove_word(self, word):
        with self._lock:
            self._conn.execute("DELETE FROM words WHERE word=?", (word,))
            self._conn.commit()

    def word_exists(self, word):
        with self._lock:
            return self._conn.execute("SELECT 1 FROM words WHERE word=?", (word,)).fetchone() is not None

    def list_words(self, search=""):
        q = "SELECT * FROM words ORDER BY created_at DESC, id DESC"
        args = ()
        if search:
            q = "SELECT * FROM words WHERE word LIKE ? OR sense LIKE ? ORDER BY created_at DESC, id DESC"
            like = "%" + search + "%"
            args = (like, like)
        with self._lock:
            rows = self._conn.execute(q, args).fetchall()
        return [dict(r) for r in rows]

    def count_words(self):
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) AS n FROM words").fetchone()["n"]

    # ------------------------------------------------------------------ 收藏本
    def add_favorite(self, kind, content, extra=""):
        """kind: sentence / phrase；content: 句子英文或短语英文；extra: 中文或 JSON。True=新收藏。"""
        with self._lock:
            row = self._conn.execute("SELECT id FROM favorites WHERE kind=? AND content=?", (kind, content)).fetchone()
            if row:
                return False
            self._conn.execute(
                "INSERT INTO favorites(kind,content,extra,created_at) VALUES(?,?,?,?)",
                (kind, content, extra, datetime.datetime.now().isoformat(timespec="seconds")),
            )
            self._conn.commit()
        return True

    def remove_favorite(self, fav_id):
        with self._lock:
            self._conn.execute("DELETE FROM favorites WHERE id=?", (fav_id,))
            self._conn.commit()

    def find_favorite(self, kind, content):
        with self._lock:
            r = self._conn.execute("SELECT * FROM favorites WHERE kind=? AND content=?", (kind, content)).fetchone()
        return dict(r) if r else None

    def favorite_exists(self, kind, content):
        return self.find_favorite(kind, content) is not None

    def list_favorites(self, kind=None, search=""):
        q = "SELECT * FROM favorites"
        cond = []
        args = []
        if kind:
            cond.append("kind=?")
            args.append(kind)
        if search:
            cond.append("(content LIKE ? OR extra LIKE ?)")
            args.extend(["%" + search + "%", "%" + search + "%"])
        if cond:
            q += " WHERE " + " AND ".join(cond)
        q += " ORDER BY created_at DESC, id DESC"
        with self._lock:
            rows = self._conn.execute(q, tuple(args)).fetchall()
        return [dict(r) for r in rows]

    def count_favorites(self):
        with self._lock:
            return self._conn.execute("SELECT COUNT(*) AS n FROM favorites").fetchone()["n"]

    # ------------------------------------------------------------------ 句子历史
    def save_sentence(self, item):
        try:
            grammar = json.dumps(item.get("grammar", {}), ensure_ascii=False)
        except Exception:
            grammar = "{}"
        with self._lock:
            cur = self._conn.execute(
                "INSERT INTO sentences(text,zh,grammar,level,tier,source,created_at) VALUES(?,?,?,?,?,?,?)",
                (item.get("text", ""), item.get("zh", ""), grammar, item.get("level", ""), item.get("tier", ""),
                 item.get("source", ""), datetime.datetime.now().isoformat(timespec="seconds")),
            )
            self._conn.commit()
        return cur.lastrowid

    # ------------------------------------------------------------------ 统计
    def bump(self, field, n=1, day=None):
        if field not in ("sentences", "plays", "words_added"):
            return
        day = day or today_str()
        with self._lock:
            self._conn.execute("INSERT OR IGNORE INTO daily_stats(day) VALUES(?)", (day,))
            self._conn.execute("UPDATE daily_stats SET %s = %s + ? WHERE day=?" % (field, field), (n, day))
            self._conn.commit()

    def get_day(self, day=None):
        day = day or today_str()
        with self._lock:
            r = self._conn.execute("SELECT * FROM daily_stats WHERE day=?", (day,)).fetchone()
        if r is None:
            return {"day": day, "sentences": 0, "plays": 0, "words_added": 0}
        return dict(r)

    def get_totals(self):
        with self._lock:
            r = self._conn.execute(
                "SELECT COALESCE(SUM(sentences),0) AS sentences, COALESCE(SUM(plays),0) AS plays FROM daily_stats"
            ).fetchone()
            days = self._conn.execute("SELECT COUNT(*) AS n FROM daily_stats WHERE sentences > 0").fetchone()["n"]
        return {"sentences": r["sentences"], "plays": r["plays"], "days": days}

    def get_streak(self):
        """连续学习天数（以有生成句子的天计算）。"""
        with self._lock:
            rows = self._conn.execute("SELECT day FROM daily_stats WHERE sentences > 0 ORDER BY day DESC").fetchall()
        days = set(r["day"] for r in rows)
        d = datetime.date.today()
        if d.isoformat() not in days:
            d = d - datetime.timedelta(days=1)
        n = 0
        while d.isoformat() in days:
            n += 1
            d -= datetime.timedelta(days=1)
        return n

    def recent_days(self, n=7):
        out = []
        d = datetime.date.today()
        for i in range(n):
            out.append(self.get_day((d - datetime.timedelta(days=i)).isoformat()))
        return out


if __name__ == "__main__":
    import tempfile
    print("portable data dir:", portable_data_dir())
    print("default db path:", default_db_path())
    p = os.path.join(tempfile.gettempdir(), "echo_test.db")
    if os.path.exists(p):
        os.remove(p)
    s = Store(p)
    print(s.add_word({"word": "energy", "key": "energy", "phonetic": "/ˈenədʒi/", "sense": "n. 能源；能量"}, "Energy is important.", "B"))
    print(s.add_word({"word": "energy", "key": "energy", "phonetic": "", "sense": ""}, "x"))
    print(s.list_words())
    print(s.add_favorite("sentence", "Practice makes perfect.", "熟能生巧。"), s.add_favorite("sentence", "Practice makes perfect.", "熟能生巧。"))
    print(s.add_favorite("phrase", "give up", "放弃"))
    print(s.list_favorites())
    s.set_setting("rate", "0")
    print("rate =", s.get_setting("rate"), "| words:", s.count_words(), "| favs:", s.count_favorites())
    s.bump("sentences"); s.bump("plays", 3)
    print(s.get_day(), s.get_totals(), s.get_streak())
    s.close()