# -*- coding: utf-8 -*-
"""语音朗读模块。

两级引擎：
1. NeuralEngine —— AI 神经语音（edge-tts，微软 Edge 在线语音，自然度远高于 SAPI）：
   - 后台线程里用 asyncio 联网合成 MP3，按 (音色, 语速, 文本) 哈希缓存到主程序目录
     EchoEnglishData\\audio_cache，重复听同一内容直接播放缓存、不再联网；
   - 用 Windows 内置 MCI（winmm）在后台线程播放 MP3，支持随时打断；
   - 合成/播放失败时回调 on_fail，由 SpeechManager 自动回退到系统 SAPI 语音。
2. TTSEngine（SAPI） —— Windows 离线英文语音，作为断网兜底 / 用户可手动选择的引擎。

SpeechManager 对界面暴露统一接口：speak / stop / busy / current_tag / current_phase /
available / error / notice / set_backend / set_sapi_voice / cache_stats / clear_cache / shutdown。
"""
import asyncio
import ctypes
import hashlib
import os
import queue
import socket
import threading
import time
import uuid

try:
    import pythoncom
    import win32com.client
    _COM_OK = True
    _COM_ERR = ""
except Exception as _e:  # pragma: no cover
    _COM_OK = False
    _COM_ERR = str(_e)

try:
    import edge_tts
    _EDGE_OK = True
    _EDGE_ERR = ""
except Exception as _e:  # pragma: no cover
    edge_tts = None
    _EDGE_OK = False
    _EDGE_ERR = str(_e)


# ---------------------------------------------------------------------- AI 神经音色
# id 为 edge-tts 的 ShortName；short/desc 用于设置页展示
NEURAL_VOICES = [
    {"id": "en-US-AvaMultilingualNeural", "short": "Ava", "desc": "美式女声 · 自然亲和（推荐）"},
    {"id": "en-US-AndrewMultilingualNeural", "short": "Andrew", "desc": "美式男声 · 自然沉稳"},
    {"id": "en-US-EmmaMultilingualNeural", "short": "Emma", "desc": "美式女声 · 清晰明亮"},
    {"id": "en-US-BrianMultilingualNeural", "short": "Brian", "desc": "美式男声 · 轻松自然"},
    {"id": "en-US-AriaNeural", "short": "Aria", "desc": "美式女声 · 播报风"},
    {"id": "en-US-JennyNeural", "short": "Jenny", "desc": "美式女声 · 友好"},
    {"id": "en-US-GuyNeural", "short": "Guy", "desc": "美式男声 · 成熟"},
    {"id": "en-GB-HollieNeural", "short": "Hollie", "desc": "英式女声 · 优雅"},
    {"id": "en-GB-OliverNeural", "short": "Oliver", "desc": "英式男声 · 绅士"},
    {"id": "en-AU-NatashaNeural", "short": "Natasha", "desc": "澳式女声 · 明亮"},
]
NEURAL_DEFAULT_VOICE = "en-US-AvaMultilingualNeural"
NEURAL_VOICE_IDS = {v["id"] for v in NEURAL_VOICES}
_EDGE_HOST = "speech.platform.bing.com"


def neural_rate(rate):
    """把界面语速（-10..10，类似 SAPI Rate）换算成 edge-tts 的百分比字符串，如 -4 → '-32%'。"""
    try:
        pct = int(round(float(rate) * 8))
    except Exception:
        pct = 0
    pct = max(-60, min(60, pct))
    return "%+d%%" % pct


# ====================================================================== SAPI 离线引擎
# 常见“更好听”的英文语音关键词（用于默认声音排序）
_PREFERRED = ("zira", "aria", "jenny", "guy", "david", "mark", "eva", "susan", "hazel", "george", "ryan")


class TTSEngine:
    """Windows SAPI 离线朗读引擎（后台线程 + COM 单线程套间）。"""

    def __init__(self):
        self.error = ""
        self._voices = []
        self._voice_tokens = {}
        self._q = queue.Queue()
        self._gen = 0            # 每投递一个任务 +1，旧任务的完成回调将被忽略
        self._lock = threading.Lock()
        self._busy = False
        self._cur_tag = ""
        self._cur_gen = 0
        self._finished_gen = 0   # 最近完成（或被打断）的任务代号
        self._ready = threading.Event()
        self._worker = None
        if _COM_OK:
            self._worker = threading.Thread(target=self._run, name="tts-worker", daemon=True)
            self._worker.start()
            self._ready.wait(timeout=8)
        else:
            self.error = "语音组件不可用：%s" % _COM_ERR
            self._ready.set()

    # ------------------------------------------------------------------ 工作线程
    def _run(self):
        speaker = None
        try:
            pythoncom.CoInitialize()
            speaker = win32com.client.Dispatch("SAPI.SpVoice")
            toks = speaker.GetVoices()
            for i in range(toks.Count):
                tok = toks.Item(i)
                try:
                    desc = tok.GetDescription()
                except Exception:
                    desc = "Voice %d" % i
                lang = ""
                try:
                    attr = tok.GetAttribute("Language")
                    m = {"409": "en-US", "809": "en-GB", "804": "zh-CN", "404": "zh-TW", "4": "en-US"}
                    lang = m.get(attr.split(";")[0], attr)
                except Exception:
                    pass
                self._voices.append({"name": desc, "desc": desc, "lang": lang, "index": i})
                self._voice_tokens[desc] = tok
            # 默认声音：优先英文女声 Zira
            self.default_voice = self._pick_default()
        except Exception as e:  # pragma: no cover
            self.error = "初始化语音引擎失败：%s" % e
            self._ready.set()
            return
        self._ready.set()
        self._busy = False
        while True:
            cmd = self._q.get()
            if cmd is None:
                break
            kind = cmd[0]
            if kind == "speak":
                _, g, text, rate, voice, tag = cmd
                with self._lock:
                    if g != self._gen:      # 已被更新的任务取代
                        continue
                    self._busy = True
                    self._cur_gen = g
                    self._cur_tag = tag
                try:
                    speaker.Rate = max(-10, min(10, int(rate)))
                    tok = self._voice_tokens.get(voice)
                    if tok is not None:
                        try:
                            speaker.Voice = tok
                        except Exception:
                            pass
                    speaker.Speak(text, 1)  # 1 = 异步朗读
                    while True:
                        with self._lock:
                            stale = (g != self._gen)
                        if stale:
                            try:
                                speaker.Speak("", 2)  # 2 = 清空队列，立刻停止
                            except Exception:
                                pass
                            break
                        try:
                            if speaker.WaitUntilDone(40):
                                break
                        except Exception:
                            break
                except Exception as e:  # pragma: no cover
                    self.error = "朗读失败：%s" % e
                finally:
                    with self._lock:
                        if g == self._cur_gen:
                            self._busy = False
                            self._cur_tag = ""
                        if g > self._finished_gen:
                            self._finished_gen = g
                continue
            if kind == "stop":
                with self._lock:
                    self._gen += 1
                try:
                    speaker.Speak("", 3)  # 3 = 异步 + 清空
                except Exception:
                    pass

    def _pick_default(self):
        names = [v["name"] for v in self._voices]
        low = [(n, n.lower()) for n in names]
        for key in _PREFERRED:
            for n, l in low:
                if key in l:
                    return n
        for n, l in low:
            if "english" in l:
                return n
        return names[0] if names else ""

    # ------------------------------------------------------------------ 对外接口
    @property
    def available(self):
        return bool(self._voices)

    @property
    def voices(self):
        return list(self._voices)

    def english_voices(self):
        out = []
        for v in self._voices:
            l = (v["lang"] or "").lower()
            if l.startswith("en") or "english" in v["name"].lower():
                out.append(v)
        return out

    def speak(self, text, rate=0, voice=None, tag=""):
        """投递朗读任务；立即返回。自动打断上一条。"""
        text = (text or "").strip()
        if not text or not self._voices:
            return 0
        with self._lock:
            self._gen += 1
            g = self._gen
        self._q.put(("speak", g, text, rate, voice or getattr(self, "default_voice", ""), tag))
        return g

    def stop(self):
        with self._lock:
            self._gen += 1
        self._q.put(("stop",))

    def busy(self):
        with self._lock:
            return self._busy

    def current_tag(self):
        with self._lock:
            return self._cur_tag

    def shutdown(self):
        self.stop()
        self._q.put(None)
        time.sleep(0.02)


# ====================================================================== AI 神经语音引擎
class NeuralEngine:
    """edge-tts 在线神经语音：后台线程合成 MP3 → 缓存 → MCI 播放。"""

    CACHE_MAX_FILES = 500          # 缓存上限，超出后按最久未用淘汰
    _MIN_MP3_BYTES = 600

    def __init__(self, cache_dir, on_fail=None):
        self.cache_dir = cache_dir or ""
        self.on_fail = on_fail
        self.available = _EDGE_OK
        self.error = "" if _EDGE_OK else "AI 语音组件不可用：%s" % _EDGE_ERR
        self._q = queue.Queue()
        self._lock = threading.Lock()
        self._gen = 0
        self._busy = False
        self._cur_tag = ""
        self._phase = ""           # synth = 正在合成，play = 正在播放
        self._offline_until = 0.0  # 短时离线记忆：期间新内容直接快速回退
        self._alias = "echoenglish_neural"
        if self.available:
            try:
                if not self.cache_dir:
                    raise IOError("缓存目录为空")
                os.makedirs(self.cache_dir, exist_ok=True)
            except Exception as e:
                self.available = False
                self.error = "无法创建语音缓存目录：%s" % e
        if self.available:
            self._trim_cache()
            threading.Thread(target=self._run, name="neural-tts", daemon=True).start()

    # ------------------------------------------------------------------ MCI 播放
    @staticmethod
    def _mci(cmd, buf=None):
        try:
            winmm = ctypes.windll.winmm
            if buf is None:
                return winmm.mciSendStringW(cmd, None, 0, None)
            return winmm.mciSendStringW(cmd, buf, len(buf) - 1, None)
        except Exception:
            return -1

    def _play_file(self, path, g):
        """用 MCI 播放 mp3，期间轮询状态并响应打断（g != _gen）。返回是否成功开播。"""
        alias = self._alias
        self._mci("close %s" % alias)
        rc = self._mci('open "%s" type mpegvideo alias %s' % (path, alias))
        if rc != 0:
            return False
        try:
            self._mci("set %s time format milliseconds" % alias)
            if self._mci("play %s" % alias) != 0:
                return False
            buf = ctypes.create_unicode_buffer(64)
            deadline = time.time() + 600
            while time.time() < deadline:
                with self._lock:
                    stale = (g != self._gen)
                if stale:
                    self._mci("stop %s" % alias)
                    return True
                rc = self._mci("status %s mode" % alias, buf)
                mode = buf.value if rc == 0 else ""
                if mode in ("stopped", "paused"):
                    break
                time.sleep(0.04)
            return True
        finally:
            self._mci("close %s" % alias)

    # ------------------------------------------------------------------ 缓存
    def cache_path(self, text, voice, rate):
        raw = "v1|%s|%s|%s" % (voice, neural_rate(rate), text)
        key = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:32]
        return os.path.join(self.cache_dir, key + ".mp3")

    def _trim_cache(self):
        try:
            files = []
            now = time.time()
            for f in os.listdir(self.cache_dir):
                p = os.path.join(self.cache_dir, f)
                if f.endswith(".mp3") and os.path.isfile(p):
                    files.append(p)
                elif ".tmp" in f and os.path.isfile(p):
                    try:
                        if now - os.path.getmtime(p) > 3600:
                            os.remove(p)
                    except Exception:
                        pass
            if len(files) > self.CACHE_MAX_FILES:
                files.sort(key=lambda p: os.path.getmtime(p))
                for p in files[:len(files) - self.CACHE_MAX_FILES]:
                    try:
                        os.remove(p)
                    except Exception:
                        pass
        except Exception:
            pass

    def cache_stats(self):
        count, size = 0, 0
        try:
            for f in os.listdir(self.cache_dir):
                if f.endswith(".mp3"):
                    try:
                        size += os.path.getsize(os.path.join(self.cache_dir, f))
                        count += 1
                    except Exception:
                        pass
        except Exception:
            pass
        return count, size

    def clear_cache(self):
        removed = 0
        try:
            for f in os.listdir(self.cache_dir):
                if f.endswith(".mp3") or ".tmp" in f:
                    try:
                        os.remove(os.path.join(self.cache_dir, f))
                        removed += 1
                    except Exception:
                        pass
        except Exception:
            pass
        return removed

    # ------------------------------------------------------------------ 合成
    def _net_ok(self):
        now = time.time()
        if now < self._offline_until:
            return False
        try:
            s = socket.create_connection((_EDGE_HOST, 443), timeout=2.0)
            s.close()
            return True
        except Exception:
            self._offline_until = now + 12
            return False

    def _synthesize(self, text, voice, rate, out_path):
        tmp = out_path + ".%s.tmp" % uuid.uuid4().hex[:8]

        async def _do():
            comm = edge_tts.Communicate(
                text, voice, rate=neural_rate(rate),
                connect_timeout=5, receive_timeout=10, max_retries=1, retry_delay=0.4,
            )
            await asyncio.wait_for(comm.save(tmp), timeout=15)

        try:
            asyncio.run(_do())
            if not os.path.isfile(tmp) or os.path.getsize(tmp) < self._MIN_MP3_BYTES:
                raise IOError("合成结果为空")
            try:
                if os.path.exists(out_path):
                    os.remove(out_path)
            except Exception:
                pass
            os.replace(tmp, out_path)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            raise

    # ------------------------------------------------------------------ 工作线程
    def _run(self):
        try:
            while True:
                cmd = self._q.get()
                if cmd is None:
                    break
                if cmd[0] != "speak":
                    continue
                _, g, text, rate, voice, tag = cmd
                with self._lock:
                    if g != self._gen:
                        continue
                    self._busy = True
                    self._cur_tag = tag
                    self._phase = "synth"
                ok = False
                err = ""
                current = False
                try:
                    path = self.cache_path(text, voice, rate)
                    cached = os.path.isfile(path) and os.path.getsize(path) >= self._MIN_MP3_BYTES
                    if cached:
                        try:
                            os.utime(path, None)   # 刷新时间戳，用于缓存淘汰
                        except Exception:
                            pass
                    else:
                        if not self._net_ok():
                            raise IOError("网络不可用")
                        self._synthesize(text, voice, rate, path)
                    with self._lock:
                        stale = (g != self._gen)
                        if not stale:
                            self._phase = "play"
                    if not stale:
                        played = self._play_file(path, g)
                        if not played:
                            # 缓存文件可能损坏：删除后重新合成一次
                            try:
                                os.remove(path)
                            except Exception:
                                pass
                            with self._lock:
                                stale = (g != self._gen)
                                if not stale:
                                    self._phase = "synth"
                            if not stale:
                                if not self._net_ok():
                                    raise IOError("音频文件损坏且网络不可用")
                                self._synthesize(text, voice, rate, path)
                                with self._lock:
                                    stale = (g != self._gen)
                                    if not stale:
                                        self._phase = "play"
                                if not stale:
                                    if not self._play_file(path, g):
                                        raise IOError("音频播放失败")
                    ok = True
                except Exception as e:
                    err = str(e) or e.__class__.__name__
                    if "网络" in err:
                        self._offline_until = time.time() + 8
                finally:
                    with self._lock:
                        current = (g == self._gen)
                        if current:
                            self._busy = False
                            self._cur_tag = ""
                            self._phase = ""
                    if not ok and current:
                        self.error = "AI 语音暂不可用（%s）" % err[:30]
                        if self.on_fail:
                            try:
                                self.on_fail(text, rate, voice, tag)
                            except Exception:
                                pass
                    elif ok and current:
                        self.error = ""
        finally:
            try:
                self._mci("close %s" % self._alias)
            except Exception:
                pass

    # ------------------------------------------------------------------ 对外接口
    def speak(self, text, rate=0, voice=None, tag=""):
        text = " ".join((text or "").split())
        if not text or not self.available:
            return 0
        if voice not in NEURAL_VOICE_IDS:
            voice = NEURAL_DEFAULT_VOICE
        with self._lock:
            self._gen += 1
            g = self._gen
        self._q.put(("speak", g, text, rate, voice, tag))
        return g

    def stop(self):
        with self._lock:
            self._gen += 1
        self._q.put(("stop",))

    def busy(self):
        with self._lock:
            return self._busy

    def current_tag(self):
        with self._lock:
            return self._cur_tag

    def current_phase(self):
        with self._lock:
            return self._phase


# ====================================================================== 统一调度
class SpeechManager:
    """统一朗读入口：优先 AI 神经语音，不可用时自动回退到 SAPI 离线语音。"""

    def __init__(self, cache_dir):
        self.sapi = TTSEngine()
        self.neural = NeuralEngine(cache_dir, on_fail=self._on_neural_fail)
        self.backend = "neural" if self.neural.available else "sapi"
        self.notice = ""
        self.notice_ts = 0.0
        self._sapi_voice = getattr(self.sapi, "default_voice", "")

    # ---- 配置
    @property
    def neural_available(self):
        return self.neural.available

    @property
    def available(self):
        return self.neural.available or self.sapi.available

    def set_backend(self, backend):
        backend = "neural" if (backend == "neural" and self.neural.available) else "sapi"
        if backend != self.backend:
            self.stop()
            self.backend = backend
        return self.backend

    def set_sapi_voice(self, voice):
        names = [v["name"] for v in self.sapi.voices]
        if voice in names:
            self._sapi_voice = voice

    def _on_neural_fail(self, text, rate, voice, tag):
        """神经语音合成/播放失败（且未被用户打断）时的兜底。"""
        if self.backend != "neural":
            return
        if not self.sapi.available:
            self.notice = "AI 语音暂不可用，且系统语音也不可用，请检查网络"
            self.notice_ts = time.time()
            return
        self.notice = "AI 语音暂不可用，已自动改用系统语音（联网后自动恢复）"
        self.notice_ts = time.time()
        self.sapi.speak(text, rate, self._sapi_voice or None, tag=tag)

    # ---- 朗读
    def speak(self, text, rate=0, voice=None, tag=""):
        if self.backend == "neural" and self.neural.available:
            self.sapi.stop()
            return self.neural.speak(text, rate, voice, tag)
        self.neural.stop()
        return self.sapi.speak(text, rate, voice or self._sapi_voice or None, tag=tag)

    def stop(self):
        self.neural.stop()
        self.sapi.stop()

    def busy(self):
        return self.neural.busy() or self.sapi.busy()

    def current_tag(self):
        if self.neural.busy():
            return self.neural.current_tag()
        return self.sapi.current_tag()

    def current_phase(self):
        """synth = 正在合成 AI 语音；play = 正在播放。"""
        if self.neural.busy():
            return self.neural.current_phase()
        return "play" if self.sapi.busy() else ""

    # ---- 缓存
    def cache_stats(self):
        return self.neural.cache_stats()

    def clear_cache(self):
        return self.neural.clear_cache()

    # ---- 状态
    @property
    def error(self):
        if self.backend == "sapi" and self.sapi.error:
            return self.sapi.error
        return ""

    @property
    def active_error(self):
        if self.backend == "neural":
            return self.notice if self.notice and (time.time() - self.notice_ts) < 8 else ""
        return self.sapi.error

    def shutdown(self):
        try:
            self.neural.stop()
        except Exception:
            pass
        try:
            self.sapi.shutdown()
        except Exception:
            pass


SapiEngine = TTSEngine


if __name__ == "__main__":
    import sys
    cache = sys.argv[1] if len(sys.argv) > 1 else os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "EchoEnglishData", "audio_cache")
    eng = SpeechManager(cache)
    print("neural:", eng.neural_available, "sapi:", eng.sapi.available, "backend:", eng.backend)
    t0 = time.time()
    eng.speak("Practice makes perfect. Small steps every day lead to big progress.", 0, NEURAL_DEFAULT_VOICE, tag="test")
    while eng.busy() or time.time() - t0 < 0.3:
        time.sleep(0.05)
    print("first done in %.2fs, stats=%s" % (time.time() - t0, eng.cache_stats()))
    t0 = time.time()
    eng.speak("Practice makes perfect. Small steps every day lead to big progress.", 0, NEURAL_DEFAULT_VOICE, tag="test2")
    while eng.busy() or time.time() - t0 < 0.3:
        time.sleep(0.05)
    print("cached done in %.2fs" % (time.time() - t0))
    # 打断测试
    eng.speak("This is a very long sentence that should be interrupted after a short moment by the next command.", 0, NEURAL_DEFAULT_VOICE, tag="long")
    t0 = time.time()
    while not eng.busy() and time.time() - t0 < 8:
        time.sleep(0.05)
    while eng.current_phase() != "play" and time.time() - t0 < 8:
        time.sleep(0.02)
    eng.speak("decision", -1, NEURAL_DEFAULT_VOICE, tag="word")
    t0 = time.time()
    while eng.busy() and time.time() - t0 < 10:
        time.sleep(0.05)
    print("interrupt+word done in %.2fs" % (time.time() - t0))
    eng.shutdown()