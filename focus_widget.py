# -*- coding: utf-8 -*-
"""专注锚 · 挂件版（气泡版）

参考 dsh-whale-widget：角色常驻桌面右下角，信息全用气泡说；
左键点角色翻气泡，右键才出完整设置窗口，没有日志面板。

运行：python focus_widget.py
"""

from __future__ import annotations

import base64
import ctypes
import io
import json
import os
import queue
import sys
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
from datetime import datetime
from pathlib import Path
from tkinter import messagebox

import mss
from PIL import Image, ImageDraw, ImageFilter, ImageTk

# ==================== 只需要改这一段 ====================
# 智谱 glm-4.6v（付费 106B，约 0.002 元/次）；想省钱换成 "glm-4.6v-flash"。
# 这三行故意不读环境变量：旧环境变量曾把 4.6v 悄悄覆盖成 flash。
API_KEY = os.getenv("LLM_API_KEY", "")   # 填你自己的智谱 API Key，或设置环境变量 LLM_API_KEY
BASE_URL = "https://open.bigmodel.cn/api/paas/v4"
MODEL = "glm-4.6v"
GOAL = "写代码"
FAST_TEST = True          # 测试期：所有间隔缩短，方便快速验证；正式用改回 False

INTERVAL = 15 if FAST_TEST else 60
SKIP_DIFF = 0.35
CHAT_RECHECK = 5 if FAST_TEST else 10
CHAT_STRIKES = 2
BUBBLE_KEEP = 9          # 气泡自动消失秒数
IDLE_AWAY = float(os.getenv("LLM_IDLE_SEC", "20" if FAST_TEST else "180"))  # 闲置多久算离开（秒）
MEMO_SEC = 40 if FAST_TEST else 300

TODO_COUNTDOWN = 3.0     # 按下后给你切窗口的时间
TODO_FRAMES = 4          # 往回翻几屏
TODO_NOTCHES = 5         # 每屏往上滚几格                      # memo 多久更新一次（秒）
# =======================================================

APP_NAME = "专注锚 · 小猫挂件"
VERSION = "0.2"
DEMO_MODE = os.getenv("LLM_DEMO", "0") == "1"
MAX_WIDTH = 1280
JPEG_QUALITY = 70

APP_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
    else Path(__file__).resolve().parent
HISTORY_FILE = APP_DIR / "history.jsonl"
LOG_FILE = APP_DIR / "app.log"
LOCK_FILE = APP_DIR / ".focusanchor.lock"
CONFIG_FILE = APP_DIR / "config.json"
MEMO_FILE = APP_DIR / "memo.json"
CHARACTER = APP_DIR / "assets" / "character.png"        # 待机（旧图，兜底）
CHAR_LEFT = APP_DIR / "assets" / "character-left.png"   # 认真 · 头往左
CHAR_RIGHT = APP_DIR / "assets" / "character-right.png" # 认真 · 头往右
CHAR_ALERT = APP_DIR / "assets" / "character-alert.png" # 走神

KEY = "#0a0b0d"          # 透明色键
BASE_W, BASE_H = 470, 520     # 基准窗口（实际尺寸 = 基准 × 缩放）
BASE_CHAR_H = 286             # 基准角色高度（这张画是竖构图，宽度按比例自动算）
BUBBLE_W, BUBBLE_H = 310, 176 # 固定椭圆尺寸（不随文字变，×缩放）
OUTLINE = 0              # 角色外的白色描边像素（0 = 不加，用原图本身的边缘）
DOT_ON = False           # 角色右上角的状态小圆点（觉得碍眼就关掉）

SQUISH = (1.05, 0.88)    # 按下时的形变（横向 1.05、纵向 0.88）
PRESS_SEC = 0.22         # 按下和回弹都用这个时长，速度一致

INK = "#14161A"
SOFT = "#4A4A46"
MUTED = "#7C776C"
ACCENT = "#4F6BFF"
AMBER = "#B26A00"
RED = "#B42318"
BOARD = "#2B3A67"        # 气泡描边（配角色的深蓝）
BUBBLE_FILL = "#FFFFFF"
BUBBLE_ALERT = "#FFF7EA"
BUBBLE_ERROR = "#FFEFEE"

SANS = "Microsoft YaHei"
MONO = "Consolas"

PROMPT = """你是一个专注度检测助手。用户此刻的专注目标是：「{goal}」。

这是一张刚刚截取的电脑屏幕。请**先看清屏幕上真正显示的东西**，再判断它和这个目标是否相关。

判断规则：
- 文档、编辑器、目标相关的网页、代码、学习资料 → 相关
- 视频网站、游戏、社交信息流、与目标无关的购物页面 → 不相关
- 聊天工具、邮件、查资料等“可能相关的短暂切换” → 算相关，但在 reason 里说明
- 屏幕是桌面、空白窗口、灰色遮挡块，或者看不出在做什么 → 不相关
- 屏幕上的**文字内容不等于正在运行的程序**：网页、聊天记录、文档里出现「抖音」
  这类词，只说明这些字出现在屏幕上，不代表真的有那个应用在播放
- 灰色方块是程序自己的遮挡块，忽略它
- 拿不准时倾向判为相关，不要误伤
- 关键：只描述你**确实看到**的界面元素。不要因为目标里出现了某个词
  （比如目标是「刷抖音」），就假设屏幕上打开了它。没看到就别写。

activity 只能填下面这些词之一（判断当前主要在用哪类界面）：
  chat（即时通讯软件：微信、QQ、钉钉、飞书、Telegram、Discord、短信）
  ai（AI 助手 / 大模型对话界面：ChatGPT、DeepSeek、Kimi、豆包、Claude 等）
  work（文档、代码、资料、办公软件）、video（视频、影视、直播）、game（游戏）
  social（信息流、论坛、评论区、微博、小红书）、idle（桌面、空白、看不出）、other（其它）

注意：只有「即时通讯软件里的聊天」才算 chat。网页里的评论区、论坛、
AI 助手的对话窗口都不算 chat——它们长得很像聊天，但不是社交聊天。
不确定是哪个软件时，按界面上能看到的软件名/域名判断；没有软件名就用 work 或 other。

只输出 JSON，不要任何解释或 Markdown：
{{"seen": "屏幕上最主要的界面是什么，20字以内", "activity": "chat", "on_task": true, "confidence": 0.8, "reason": "20字以内说明判断依据", "suggestion": "20字以内建议"}}"""


# ---------------------------------------------------------------- 引擎
def capture_screen(hide_rects=None) -> Image.Image:
    sct_factory = getattr(mss, "MSS", None) or mss.mss
    with sct_factory() as sct:
        monitor = sct.monitors[1]
        shot = sct.grab(monitor)
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if hide_rects:
            draw = ImageDraw.Draw(img)
            for x, y, w, h in hide_rects:
                x1, y1 = x - monitor["left"], y - monitor["top"]
                draw.rectangle([x1, y1, x1 + w - 1, y1 + h - 1], fill=(120, 120, 120))
    img.thumbnail((MAX_WIDTH, MAX_WIDTH))
    return img


def capture_region(rect, hide_rects=None) -> Image.Image:
    """只截某块区域（比如聊天窗口），文字能保持清晰。"""
    left, top, right, bottom = rect
    sct_factory = getattr(mss, "MSS", None) or mss.mss
    with sct_factory() as sct:
        shot = sct.grab({"left": int(left), "top": int(top),
                         "width": int(right - left), "height": int(bottom - top)})
        img = Image.frombytes("RGB", shot.size, shot.bgra, "raw", "BGRX")
        if hide_rects:
            draw = ImageDraw.Draw(img)
            for x, y, w, h in hide_rects:
                draw.rectangle([x - left, y - top, x - left + w - 1, y - top + h - 1],
                               fill=(120, 120, 120))
    img.thumbnail((MAX_WIDTH, MAX_WIDTH))
    return img


def encode_image(img: Image.Image) -> str:
    buf = io.BytesIO()
    img.save(buf, format="JPEG", quality=JPEG_QUALITY)
    return base64.b64encode(buf.getvalue()).decode("ascii")


def parse_verdict(text: str) -> dict:
    text = (text or "").strip().strip("`")
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"模型没有返回 JSON：{text[:80]}")
    data = json.loads(text[start:end + 1])
    activity = str(data.get("activity", "")).strip().lower()
    if activity not in ("chat", "ai", "work", "video", "game", "social", "idle", "other"):
        activity = ""
    return {
        "seen": str(data.get("seen", ""))[:60],
        "activity": activity,
        "on_task": bool(data.get("on_task", True)),
        "confidence": float(data.get("confidence", 0.5)),
        "reason": str(data.get("reason", ""))[:60],
        "suggestion": str(data.get("suggestion", ""))[:60],
    }


def fingerprint(img: Image.Image) -> list:
    small = img.convert("L").resize((32, 32), Image.BILINEAR)
    getter = getattr(small, "get_flattened_data", small.getdata)
    return list(getter())


def mean_diff(a: list, b: list) -> float:
    return sum(abs(x - y) for x, y in zip(a, b)) / len(a)


TODO_PROMPT = """你在看一张聊天截图（可能是微信或 QQ）。找出「需要屏幕主人去做的事」。

只算明确的任务、承诺、截止时间、会议；不算新闻、广告、别人之间的闲聊，
也不算「张三你去做」这种明确对别人说的。

重要：先看聊天里的【时间分隔行】（灰色小字，比如「昨天 14:20」「上周四 09:15」
「12月1日 20:31」），判断每条消息是什么时候发的。

输出 JSON 数组，没有就输出 []：
[{"task": "20 字以内，具体做什么",
  "evidence": "屏幕上支持这条的原话，20 字以内",
  "confidence": 0.0,
  "msg_time": "today|yesterday|this_week|last_week|older|unknown",
  "due_kind": "none|today|tomorrow|weekday|date",
  "due_week": "this|next",
  "due_weekday": 1,
  "due_date": "YYYY-MM-DD",
  "due_time": "HH:MM"}]

规则的优先级：
1. 消息是「上周」或更早（msg_time=last_week / older）→ 只有当它写了
   **具体日期**（如「12月20号」）且那天还没到，才算待办；只要写的是
   「周五」「明天」这种相对时间，一律不要输出——你算不出它当时指哪天
2. 消息是今天/昨天/本周 → 正常提取
3. 看不出时间 → msg_time=unknown，只有当它明确是任务（有动词、有要求）才输出
4. 「明天/周五/下周三」按下面的日期换算成 due_*，周五=5，周一=1
5. 没有截止时间 → due_kind=none

日期参考（只用来判断这周/下周，不要自己算日期）：{today}

evidence 必须是屏幕上真有的字，不许编。拿不准的不要输出，宁可少一条。"""

TODO_PLAN_PROMPT = """主人的待办如下，他的目标是「{goal}」。

{todos}

用不超过 3 条中文短句，告诉他「接下来先做哪件、具体怎么做」，每行以「- 」开头。
要具体（比如先做哪条、大概花多久），不要空话。"""


def _json_array(text):
    t = (text or "").strip()
    if "```" in t:
        part = t.split("```")[1]
        t = part[4:] if part.lower().startswith("json") else part
    i, j = t.find("["), t.rfind("]")
    if i < 0 or j < 0:
        return []
    try:
        data = json.loads(t[i:j + 1])
    except ValueError:
        return []
    return data if isinstance(data, list) else []


def call_todo(image_b64: str):
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60.0, max_retries=1)
    extra = {"thinking": {"type": "disabled"}} if "bigmodel.cn" in BASE_URL else {}
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": TODO_PROMPT.replace("{today}", date_anchor())},
            {"type": "image_url",
             "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
        ]}],
        temperature=0.2,
        max_tokens=700,
        extra_body=extra or None,
    )
    return _json_array(resp.choices[0].message.content)


def call_plan(todos, goal):
    from openai import OpenAI

    lines = []
    for i, t in enumerate(todos, 1):
        lines.append("%d. %s%s" % (i, t["task"],
                                   ("（截止 %s）" % t["due"]) if t.get("due") else ""))
    client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60.0, max_retries=1)
    extra = {"thinking": {"type": "disabled"}} if "bigmodel.cn" in BASE_URL else {}
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": TODO_PLAN_PROMPT.format(
            goal=goal or GOAL, todos="\n".join(lines))}],
        temperature=0.5,
        max_tokens=300,
        extra_body=extra or None,
    )
    return (resp.choices[0].message.content or "").strip()


def resolve_due(it):
    """把模型给的分类换算成具体日期；算不出来就返回空字符串。"""
    from datetime import timedelta
    kind = str(it.get("due_kind", "none") or "none")
    tm = str(it.get("due_time", "") or "").strip() or "23:59"
    now = datetime.now()
    monday = now - timedelta(days=now.weekday())
    if kind == "today":
        d = now
    elif kind == "tomorrow":
        d = now + timedelta(days=1)
    elif kind == "weekday":
        try:
            wd = int(it.get("due_weekday") or 5)
        except (TypeError, ValueError):
            return ""
        wd = max(1, min(7, wd)) - 1
        base = monday + (timedelta(days=7) if str(it.get("due_week")) == "next" else timedelta(0))
        d = base + timedelta(days=wd)
        if d.date() < now.date():
            d += timedelta(days=7)
    elif kind == "date":
        try:
            d = datetime.strptime(str(it.get("due_date", ""))[:10], "%Y-%m-%d")
        except ValueError:
            return ""
    else:
        return ""
    return "%s %s" % (d.strftime("%Y-%m-%d"), tm)


def date_anchor():
    """把本周/下周的具体日期算好塞给模型，避免它做星期换算."""
    from datetime import timedelta
    cn = "一二三四五六日"
    now = datetime.now()
    monday = now - timedelta(days=now.weekday())
    week = "、".join("周%s %s" % (cn[i], (monday + timedelta(days=i)).strftime("%m-%d"))
                     for i in range(7))
    next_fri = (monday + timedelta(days=11)).strftime("%m-%d")
    return ("今天是 %s（星期%s）。本周：%s。下周五 %s。"
            % (now.strftime("%Y-%m-%d"), cn[now.weekday()], week, next_fri))


def _norm_task(s):
    return "".join(ch for ch in s if ch.isalnum()).lower()


def _same_task(a, b):
    """判断两条待办是不是同一件事（用编辑相似度，别只看字集合）。"""
    if not a or not b:
        return False
    if a[:6] == b[:6]:
        return True
    import difflib
    if difflib.SequenceMatcher(None, a, b).ratio() >= 0.6:
        return True
    sa, sb = set(a), set(b)
    return len(sa & sb) / max(1, len(sa | sb)) >= 0.5


def fg_window():
    """返回前台窗口 (hwnd, 标题, (left, top, right, bottom))。"""
    if os.name != "nt":
        return 0, "", (0, 0, 0, 0)
    import ctypes
    from ctypes import wintypes
    user32 = ctypes.windll.user32
    hwnd = user32.GetForegroundWindow()
    rect = wintypes.RECT()
    user32.GetWindowRect(hwnd, ctypes.byref(rect))
    n = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    user32.GetWindowTextW(hwnd, buf, n + 1)
    return hwnd, buf.value or "", (rect.left, rect.top, rect.right, rect.bottom)


def wheel(notches, x, y):
    """在 (x, y) 处滚鼠标滚轮：正数向上翻（看更早的）。"""
    if os.name != "nt":
        return
    import ctypes
    user32 = ctypes.windll.user32
    user32.SetCursorPos(int(x), int(y))
    time.sleep(0.15)
    step = 120 if notches > 0 else -120
    for _ in range(abs(int(notches))):
        user32.mouse_event(0x0800, 0, 0, step, 0)
        time.sleep(0.06)


MEMO_PROMPT = """你是一只陪主人工作的小猫，要用一句口语化的中文（不超过 30 字）
记下主人刚才在做什么、做到哪一步。

主人现在的目标：{goal}

要求：
- 用「你」称呼主人，像朋友随口说话那样
- 不要用「用户」「屏幕显示」「当前界面」这类书面词
- 不要拿项目名、窗口标题、网页标题、文件夹名当成「你在做什么」
- 要写具体动作和对象：改哪个文件、调哪个函数、查什么问题
- 先看清屏幕再写，不要因为目标里出现某个词就假设主人在做那件事
- 如果和上次是同一件事，就在上次的基础上更新，别重复描述

好的例子：「你在改 focus_widget.py，刚给循环里加了 print」
         「你在查 Flask 的 401，看了两篇 StackOverflow」
不好的例子：「你在专注猫挂件版」「你在 VS Code 里」「你在写代码」

上一次记录：{prev}

只输出这一句话，不要引号、不要解释。"""


def call_memo(image_b64: str, prev: str = "", goal: str = "") -> str:
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60.0, max_retries=1)
    extra = {"thinking": {"type": "disabled"}} if "bigmodel.cn" in BASE_URL else {}
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": [
            {"type": "text", "text": MEMO_PROMPT.format(goal=goal or "（没设置）",
                                                       prev=prev or "（还没有）")},
            {"type": "image_url",
             "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
        ]}],
        temperature=0.3,
        max_tokens=120,
        extra_body=extra or None,
    )
    text = (resp.choices[0].message.content or "").strip().strip('"').strip()
    return text[:40]


def call_llm(image_b64: str, goal: str) -> dict:
    from openai import OpenAI

    client = OpenAI(api_key=API_KEY, base_url=BASE_URL, timeout=60.0, max_retries=2)
    extra = {"thinking": {"type": "disabled"}} if "bigmodel.cn" in BASE_URL else {}
    resp = client.chat.completions.create(
        model=MODEL,
        messages=[{
            "role": "user",
            "content": [
                {"type": "text", "text": PROMPT.format(goal=goal)},
                {"type": "image_url",
                 "image_url": {"url": f"data:image/jpeg;base64,{image_b64}"}},
            ],
        }],
        temperature=0.2,
        max_tokens=800,
        extra_body=extra or None,
    )
    content = resp.choices[0].message.content or ""
    if not content.strip():
        raise ValueError("模型返回了空内容（max_tokens 可能被思考过程占满）")
    return parse_verdict(content)


def fake_verdict(counter: int) -> dict:
    if counter % 3 == 0:
        return {"seen": "演示画面", "activity": "social", "on_task": False,
                "confidence": 0.82, "reason": "检测到视频网站在前台", "suggestion": "回到目标上"}
    return {"seen": "演示画面", "activity": "work", "on_task": True,
            "confidence": 0.75, "reason": "屏幕内容是编辑器与文档", "suggestion": "保持"}


def _measure(text, font) -> int:
    """一段（或多行）文字在 Tk 里有多宽，用来让气泡贴合内容。"""
    f = tkfont.Font(font=font)
    segs = str(text).split("\n")
    return max((f.measure(seg) for seg in segs), default=0)


class _LASTINPUTINFO(ctypes.Structure):
    _fields_ = [("cbSize", ctypes.c_uint), ("dwTime", ctypes.c_ulong)]


def idle_seconds() -> float:
    """距离上一次键盘/鼠标输入过了多少秒（Windows 本地 API，不花钱）。"""
    if os.name != "nt":
        return 0.0
    try:
        info = _LASTINPUTINFO()
        info.cbSize = ctypes.sizeof(info)
        if not ctypes.windll.user32.GetLastInputInfo(ctypes.byref(info)):
            return 0.0
        tick = ctypes.windll.kernel32.GetTickCount()
        return ((tick - info.dwTime) & 0xFFFFFFFF) / 1000.0
    except Exception:
        return 0.0


def away_text(sec: float) -> str:
    """把离开了多久说成人话：1 分钟内报秒，1 小时内报分钟，再长报小时。"""
    sec = max(1.0, float(sec))
    if sec < 90:
        return "%d 秒" % int(sec)
    mins = int(round(sec / 60))
    if mins < 60:
        return "%d 分钟" % mins
    hours, rest = mins // 60, mins % 60
    return ("%d 小时" % hours) if rest == 0 else ("%d 小时 %d 分钟" % (hours, rest))


def load_config() -> dict:
    try:
        return json.loads(CONFIG_FILE.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return {}


def save_config(cfg: dict) -> None:
    """合并写入：不同地方只传自己关心的字段，别把其它设置（比如缩放）冲掉。"""
    try:
        cur = load_config()
        cur.update(cfg)
        CONFIG_FILE.write_text(json.dumps(cur, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass


def make_sticker(path: Path, height: int, outline: int = 7) -> Image.Image:
    """把角色做成贴纸：白色描边 + 硬边，透明窗上不会出现灰色毛边。"""
    im = Image.open(path).convert("RGBA")
    w = int(im.width * height / im.height)
    im = im.resize((w, height), Image.LANCZOS)
    alpha = im.getchannel("A")
    grown = alpha.filter(ImageFilter.MaxFilter(outline * 2 + 1))
    base = Image.new("RGBA", im.size, (0, 0, 0, 0))
    base.paste(Image.new("RGBA", im.size, (255, 255, 255, 255)), (0, 0), grown)
    base.alpha_composite(im)
    base.putalpha(base.getchannel("A").point(lambda v: 255 if v > 120 else 0))
    return base


# ---------------------------------------------------------------- 挂件
class Widget:
    def __init__(self, root: tk.Tk):
        self.root = root
        root.title(APP_NAME)
        root.overrideredirect(True)
        root.attributes("-topmost", True)
        try:
            root.attributes("-transparentcolor", KEY)
        except tk.TclError:
            pass
        root.configure(bg=KEY)

        cfg = load_config()
        self.scale = max(0.5, min(1.0, float(cfg.get("scale", 1.0))))
        self._apply_metrics()
        self.canvas = tk.Canvas(root, width=self.W, height=self.H, bg=KEY,
                                highlightthickness=0, bd=0)
        self.canvas.pack()

        self.goal = cfg.get("goal", GOAL)
        self.interval = int(cfg.get("interval", INTERVAL))
        try:
            with mss.mss() as sct:
                phys_w, phys_h = sct.monitors[1]["width"], sct.monitors[1]["height"]
        except Exception:
            phys_w, phys_h = root.winfo_screenwidth(), root.winfo_screenheight()
        x = int(cfg.get("x", phys_w - self.W - 16))
        y = int(cfg.get("y", phys_h - self.H - 104))
        # 记忆的位置如果在屏幕外（换过分辨率/拔过显示器），回到默认位置
        if x < 0 or y < 0 or x > phys_w - self.W or y > phys_h - self.H:
            x = phys_w - self.W - 16
            y = phys_h - self.H - 104
            self._pos_reset = True
        root.geometry("%dx%d+%d+%d" % (self.W, self.H, x, y))

        self.mood = "idle"
        self.state_text = "空闲"
        self.running = False
        self.stop_event = threading.Event()
        self.worker = None
        self.started_at = 0.0
        self.snooze_until = 0.0
        self.stats = {"count": 0, "off": 0}
        self.last = None
        self._fp = None
        self._last_verdict = None
        self._last_goal = None
        self._chat_streak = 0
        self._delay = None
        self._own_rects = []
        self._scale = 1.0
        self._bubble_job = None
        self._bubble_box = None
        self._drag = None
        self._panel = None
        self._size_panel = None
        self._cycle = 0
        self._event_open = False
        self.ui_queue: "queue.Queue" = queue.Queue()
        self._tick = 0
        self._char = None
        self._char_src = None
        self._char_key = None
        self._src_cache = {}
        self._char_name = "right"
        self._char_cache = {}
        self._scale_xy = (1.0, 1.0)
        self._squish_job = None
        self._squish_t0 = 0.0
        self._squish_from = (1.0, 1.0)
        self._squish_to = (1.0, 1.0)
        self._squish_dur = PRESS_SEC
        self._press_t0 = 0.0
        self._todo_busy = False
        self._memo = ""          # 最近一次「我在干嘛」的一句话
        self._memo_at = 0.0
        self._memo_goal = ""
        self._last_idle = 0.0
        self._away = False       # 是否判定为「人不在」
        self._away_at = 0.0

        self._build()
        self._load_memo()
        self._load_today_stats()
        self._compute_scale()
        self.root.after(60, self._pump)
        self.root.after(120, self._animate)
        self.root.after(3000, self._idle_watch)
        self.log(f"{APP_NAME} v{VERSION} 启动，模型 {MODEL if not DEMO_MODE else '演示模式'}")

    def _apply_metrics(self):
        s = self.scale
        self.W = int(BASE_W * s)
        self.H = int(BASE_H * s)
        self.char_h = int(BASE_CHAR_H * s)
        self.cx = self.W / 2 + 45 * s
        self.bottom = self.H - 10 * s

    def set_scale(self, value):
        value = max(0.5, min(1.0, float(value)))
        if abs(value - self.scale) < 0.005:
            return
        old_w, old_h = self.W, self.H
        self.scale = value
        self._apply_metrics()
        self.hide_bubble()
        x = self.root.winfo_x() - (self.W - old_w)
        y = self.root.winfo_y() - (self.H - old_h)
        self.root.geometry("%dx%d+%d+%d" % (self.W, self.H, x, y))
        self.canvas.configure(width=self.W, height=self.H)
        self._char_cache.clear()
        self._char_key = None
        self.canvas.delete("all")
        self._build()
        save_config({"x": x, "y": y, "goal": self.goal,
                     "interval": self.interval, "scale": value})
        self.log("整体大小 %.2f" % value)

    # ---------- 画面
    def _build(self):
        c = self.canvas
        c.delete("all")
        self._src_cache.clear()
        photo, w, h = self._char_photo(1.0, 1.0)
        self._char = photo
        self._char_item = c.create_image(self.cx - w / 2, self.bottom - h, anchor="nw",
                                         image=photo)
        # 状态点（DOT_ON 才画）
        self._dot = None
        if DOT_ON:
            dx, dy = self._dot_pos()
            self._dot = c.create_oval(dx - 8, dy - 8, dx + 8, dy + 8,
                                      fill=self._mood_color(), outline="#FFFFFF", width=2)
        self.canvas.bind("<Button-1>", self._on_press)
        self.canvas.bind("<B1-Motion>", self._on_move)
        self.canvas.bind("<ButtonRelease-1>", self._on_release)
        self.canvas.bind("<Button-3>", self._on_menu)

    def _dot_pos(self):
        return (self.cx + 110 * self.scale, self.bottom - self.char_h + 16 * self.scale)

    def _mood_color(self):
        return {"idle": "#9AA3BC", "work": ACCENT, "alert": AMBER, "rest": "#6E7CAA"}.get(
            self.mood, "#9AA3BC")

    def set_mood(self, mood, state_text=None):
        if state_text is not None:
            self.state_text = state_text
        self.mood = mood
        self._char_name = "alert" if mood == "alert" else "right"
        if hasattr(self, "_char_item"):
            self._place_char()
        if self._dot is not None:
            try:
                self.canvas.itemconfigure(self._dot, fill=self._mood_color())
            except tk.TclError:
                pass

    def _animate(self):
        self._tick += 1
        if self.mood == "alert":
            # 走神：定格「走神时」那张，左右轻轻晃
            self._char_name = "alert"
            dx, dy = (4 if (self._tick // 3) % 2 else -4), 0
        elif self.mood == "work":
            # 认真：左右两张轮流切，看起来像在摆头
            self._char_name = "left" if (self._tick // 6) % 2 else "right"
            dx, dy = 0, 0
        else:
            self._char_name = "right"
            dx, dy = 0, 0
        self._place_char(dx, dy)
        self.root.after(120, self._animate)

    # ---------- 角色缩放（插件同款：按下压扁、松手弹性回弹）
    def _src(self, name):
        if name not in self._src_cache:
            path = {"left": CHAR_LEFT, "right": CHAR_RIGHT,
                    "alert": CHAR_ALERT}.get(name, CHARACTER)
            if not path.exists():
                path = CHARACTER
            self._src_cache[name] = make_sticker(path, self.char_h, outline=OUTLINE)
        return self._src_cache[name]

    def _char_photo(self, sx, sy, name=None):
        name = name or self._char_name
        src = self._src(name)
        # 保留原图长宽比：手绘是竖构图，不能拉成正方形
        base_w = self.char_h * src.width / src.height
        w = max(24, int(round(base_w * sx)))
        h = max(24, int(round(self.char_h * sy)))
        key = (name, w, h)
        if key not in self._char_cache:
            im = src.resize((w, h), Image.LANCZOS)
            im.putalpha(im.getchannel("A").point(lambda v: 255 if v > 120 else 0))
            if len(self._char_cache) > 60:
                self._char_cache.clear()
            self._char_cache[key] = ImageTk.PhotoImage(im)
        return self._char_cache[key], w, h

    def _place_char(self, dx=0, dy=0):
        photo, w, h = self._char_photo(*self._scale_xy, self._char_name)
        key = (self._char_name, w, h)
        if key != self._char_key:
            self.canvas.itemconfigure(self._char_item, image=photo)
            self._char_key = key
        self.canvas.coords(self._char_item, self.cx - w / 2 + dx, self.bottom - h + dy)

    def _set_scale(self, sx, sy):
        self._scale_xy = (sx, sy)
        self._place_char()

    @staticmethod
    def _spring(t):
        """cubic-bezier(.34, 1.56, .64, 1)：先冲过头再回落。"""
        x1, y1, x2, y2 = 0.34, 1.56, 0.64, 1.0

        def bx(u):
            return 3 * (1 - u) ** 2 * u * x1 + 3 * (1 - u) * u * u * x2 + u ** 3

        def by(u):
            return 3 * (1 - u) ** 2 * u * y1 + 3 * (1 - u) * u * u * y2 + u ** 3

        lo, hi = 0.0, 1.0
        for _ in range(18):
            mid = (lo + hi) / 2
            if bx(mid) < t:
                lo = mid
            else:
                hi = mid
        return by((lo + hi) / 2)

    def _animate_scale(self, target, duration=PRESS_SEC):
        """从当前形变补间到 target；按下和回弹共用同一套时长与缓动。"""
        if self._squish_job:
            try:
                self.root.after_cancel(self._squish_job)
            except tk.TclError:
                pass
            self._squish_job = None
        self._squish_from = self._scale_xy
        self._squish_to = target
        self._squish_dur = max(0.05, duration)
        self._squish_t0 = time.time()
        self._scale_step()

    def _scale_step(self):
        t = (time.time() - self._squish_t0) / self._squish_dur
        if t >= 1:
            self._set_scale(*self._squish_to)
            self._squish_job = None
            return
        e = self._spring(t)
        sx0, sy0 = self._squish_from
        sx1, sy1 = self._squish_to
        self._set_scale(sx0 + (sx1 - sx0) * e, sy0 + (sy1 - sy0) * e)
        self._squish_job = self.root.after(16, self._scale_step)

    def _press_down(self):
        self._press_t0 = time.time()
        self._animate_scale(SQUISH)

    def _press_up(self):
        # 极短的一下：先补到压扁再回弹，否则轻点看不到形变（插件也是这么处理的）
        if time.time() - self._press_t0 < 0.06:
            self._set_scale(*SQUISH)
        self._animate_scale((1.0, 1.0))

    # ---------- memo（一句话工作状态）
    def _load_memo(self):
        try:
            data = json.loads(MEMO_FILE.read_text(encoding="utf-8"))
            self._memo = str(data.get("text", ""))[:60]
            self._memo_at = time.time()
        except (OSError, ValueError):
            self._memo = ""

    def _update_memo(self, image_b64, goal=""):
        try:
            text = call_memo(image_b64, self._memo, goal)
        except Exception as exc:
            self.log("memo 失败：%s" % type(exc).__name__)
            return
        if not text:
            return
        self._memo = text
        self._memo_at = time.time()
        self._memo_goal = goal
        try:
            MEMO_FILE.write_text(json.dumps({"at": datetime.now().isoformat(timespec="seconds"),
                                             "text": text}, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass
        self.log("memo：%s" % text)

    # ---------- 提取待办
    def extract_todos(self):
        if self._todo_busy:
            return
        self._todo_busy = True
        self.log("提取待办：暂停监测与聊天检测")
        threading.Thread(target=self._todo_worker, daemon=True).start()

    def _todo_worker(self):
        try:
            self.log("提取待办：开始")
            self.ui_queue.put(("bubble", ("提取待办",
                                          ["点一下聊天窗口就开始",
                                           "最多等 10 秒"],
                                          "info", 11, None, True)))
            # 等用户真的把聊天切到前台（不是固定倒计时）
            deadline = time.time() + 10
            hwnd, title, rect = 0, "", (0, 0, 0, 0)
            while time.time() < deadline:
                hwnd, title, rect = fg_window()
                w, h = rect[2] - rect[0], rect[3] - rect[1]
                if (title and title.strip() != APP_NAME.strip()
                        and rect[0] > -10000 and w > 300 and h > 200):
                    break
                time.sleep(0.3)
            else:
                self.ui_queue.put(("bubble", ("没等到聊天窗口",
                                              ["点一下微信/QQ 再试"],
                                              "info", 6, None, True)))
                self.log("提取待办：10 秒内没切到聊天窗口")
                return
            self.log("提取待办：目标窗口「%s」%s" % (title[:20], rect))
            cx, cy = (rect[0] + rect[2]) // 2, (rect[1] + rect[3]) // 2

            shots = []
            for i in range(TODO_FRAMES):
                shots.append(encode_image(capture_region(rect, self._own_rects)))
                if i < TODO_FRAMES - 1:
                    wheel(TODO_NOTCHES, cx, cy)
                    time.sleep(0.5)
            if TODO_FRAMES > 1:
                wheel(-TODO_NOTCHES * (TODO_FRAMES - 1), cx, cy)   # 滚回去
            self.log("提取待办：截了 %d 帧" % len(shots))

            raw = []
            for k, b64 in enumerate(shots):
                try:
                    items = call_todo(b64)
                except Exception as exc:
                    self.log("待办提取失败（第 %d 帧）：%s" % (k + 1, type(exc).__name__))
                    continue
                self.log("第 %d 帧 %d 条" % (k + 1, len(items)))
                for it in items:
                    if not isinstance(it, dict):
                        continue
                    task = str(it.get("task", "")).strip()
                    if len(task) < 3:
                        continue
                    try:
                        conf = float(it.get("confidence", 0))
                    except (TypeError, ValueError):
                        conf = 0.0
                    if conf < 0.6:
                        continue
                    msg_time = str(it.get("msg_time", "")).lower() or "unknown"
                    due = resolve_due(it)
                    kind = str(it.get("due_kind", "none"))
                    if msg_time in ("last_week", "older"):
                        # 旧消息里的「周五」「明天」指的是过去，只有明确日期才可信
                        if kind != "date" or not due:
                            self.log("跳过旧消息：%s" % task[:16])
                            continue
                    overdue = False
                    if due:
                        try:
                            if datetime.strptime(due, "%Y-%m-%d %H:%M") < datetime.now():
                                overdue = True
                        except ValueError:
                            pass
                    raw.append({"task": task,
                                "due": due,
                                "overdue": overdue,
                                "msg_time": msg_time,
                                "evidence": str(it.get("evidence", "")).strip()[:24],
                                "confidence": conf})

            todos = []
            for it in raw:
                key = _norm_task(it["task"])
                dup = None
                for t in todos:
                    if _same_task(key, _norm_task(t["task"])):
                        dup = t
                        break
                if dup is None:
                    todos.append(it)
                elif len(it["task"]) > len(dup["task"]):
                    dup.update(it)

            if not todos:
                self.ui_queue.put(("bubble", ("提取待办", ["没找到要你做的事"],
                                              "info", 6, None, True)))
                self.log("提取待办：0 条")
                return

            todos.sort(key=lambda t: (t["due"] == "", t["due"]))
            plan = ""
            try:
                plan = call_plan(todos, self.goal)
            except Exception as exc:
                self.log("生成建议失败：%s" % type(exc).__name__)

            path = self._write_todo_doc(todos, plan, title)
            self.log("提取待办：记下 %d 条 → %s" % (len(todos), path))
            self.ui_queue.put(("bubble", ("记下 %d 条" % len(todos),
                                          ["已写到桌面", path.name],
                                          "info", BUBBLE_KEEP, None, True)))
        except Exception as exc:
            self.log("提取待办出错：%s: %s" % (type(exc).__name__, exc))
            self.ui_queue.put(("bubble", ("提取失败", [type(exc).__name__],
                                          "alert", 6, None, True)))
        finally:
            self._todo_busy = False
            self.log("提取待办：结束，恢复监测")

    def _write_todo_doc(self, todos, plan, source):
        d = Path.home() / "Desktop"
        if not d.exists():
            d = Path.home()
        path = d / ("待办-%s.txt" % datetime.now().strftime("%Y%m%d-%H%M"))
        short = source.split(" 和另外")[0].split(" - Microsoft")[0].strip()
        out = ["专注锚 · 待办提取",
               "（只提取今天/昨天/本周的消息；更早的、用「周五」这类相对时间",
               "  描述的已忽略，避免把上周的事当成现在的任务）",
               "%s    从聊天里提取 %d 条    窗口：%s" % (
                   datetime.now().strftime("%Y-%m-%d %H:%M"), len(todos), short[:30]),
               ""]
        for i, t in enumerate(todos, 1):
            out.append("%d. %s" % (i, t["task"]))
            if t.get("due"):
                out.append("   截止：%s%s" % (t["due"], "（已过期，确认是否已完成）"
                                              if t.get("overdue") else ""))
            if t.get("evidence"):
                out.append("   原话：%s" % t["evidence"])
            out.append("")
        if plan:
            out.append("接下来怎么做")
            out.append(plan)
            out.append("")
        out.append("（本文件含聊天原文，看完可删）")
        path.write_text("\n".join(out), encoding="utf-8")
        return path

    # ---------- 离开 / 回来
    def _last_seen(self):
        v = self._last_verdict or {}
        seen = (v.get("seen") or "").strip()
        if len(seen) > 14:
            seen = seen[:14] + "…"
        return ("刚才：" + seen) if seen else ""

    def _idle_watch(self):
        if not self.running:
            # 停止监测后不再判离开/回来，否则会拿着旧 memo 反复提醒
            self._away = False
            self.root.after(3000, self._idle_watch)
            return
        idle = idle_seconds()
        prev = self._last_idle
        self._last_idle = idle
        if not self._away and idle >= IDLE_AWAY:
            self._away = True
            self._away_at = time.time()
            shown = ("%d 秒" % idle) if idle < 120 else ("%.0f 分钟" % (idle / 60))
            self.log("检测到离开（已闲置 %s）" % shown)
            self.ui_queue.put(("mood", ("rest", "离开")))
        elif self._away and (idle < 5.0 or idle < prev - 0.5):
            self._away = False
            gone_sec = max(1.0, time.time() - self._away_at)
            self.log("回来了（离开了 %s）" % away_text(gone_sec))
            self.ui_queue.put(("mood", ("work" if self.running else "idle",
                                        "专注中" if self.running else "空闲")))
            lines = ["你离开了 %s" % away_text(gone_sec)]
            fresh_memo = self._memo and (time.time() - self._memo_at) < 600
            if fresh_memo:
                tip = "%s %s" % (datetime.fromtimestamp(self._memo_at).strftime("%H:%M"),
                                 self._memo)
            else:
                tip = self._last_seen() or self._memo
            if tip:
                lines.append(tip)
            self.ui_queue.put(("bubble", ("回来啦", lines, "info", BUBBLE_KEEP, None)))
            if self.running:
                threading.Thread(target=self.analyze_once, daemon=True).start()
        self.root.after(3000, self._idle_watch)

    # ---------- 气泡
    def show_bubble(self, title, lines, kind="info", timeout=BUBBLE_KEEP, buttons=None, event=False):
        """固定大小的椭圆气泡：内容多了就缩小字号，不改变气泡尺寸。"""
        c = self.canvas
        c.delete("bubble")
        if event:
            self._cycle = 0
            self._event_open = True
        if isinstance(lines, str):
            lines = [lines]

        s = self.scale
        fill = {"info": BUBBLE_FILL, "alert": BUBBLE_ALERT, "error": BUBBLE_ERROR}.get(kind, BUBBLE_FILL)
        title_color = {"info": BOARD, "alert": AMBER, "error": RED}.get(kind, BOARD)
        big_color = {"info": BOARD, "alert": "#8A4B00", "error": RED}.get(kind, BOARD)

        BW, BH = BUBBLE_W * s, BUBBLE_H * s
        left, top = 8 * s, 6 * s
        right, bottom = left + BW, top + BH
        mid = left + BW / 2
        wrap = int(BW * 0.70)

        # 字号自适应：能塞下就用大号，塞不下逐级缩小
        layout = None
        for fs in (1.45, 1.35, 1.25, 1.15, 1.05, 0.95, 0.88, 0.82, 0.76, 0.70):
            fonts = {
                "big": (SANS, max(9, int(19 * s * fs)), "bold"),
                "mid": (SANS, max(8, int(13 * s * fs)), "bold"),
                "normal": (SANS, max(8, int(12 * s * fs))),
                "small": (SANS, max(7, int(10 * s * fs))),
            }
            title_font = (SANS, max(9, int(15 * s * fs)), "bold")
            btn_h = int(32 * s * fs) if buttons else 0
            btn_font = (SANS, max(8, int(10 * s * fs)))
            gap = max(4, int(6 * s * fs))
            title_h = int(24 * s * fs)
            rows = []
            for item in lines:
                text, tier = (item, "normal") if isinstance(item, str) else item
                font = fonts.get(tier, fonts["normal"])
                probe = c.create_text(mid, 0, text=text, width=wrap, font=font,
                                      anchor="n", tags="probe")
                bb = c.bbox(probe)
                hh = (bb[3] - bb[1]) if bb else 16
                c.delete(probe)
                rows.append((text, tier, font, hh))
            content_h = title_h + sum(hh + gap for _, _, _, hh in rows) - gap
            if buttons:
                content_h += int(10 * s) + btn_h
            layout = (rows, title_font, btn_font, btn_h, gap, title_h, content_h)
            if content_h <= BH * 0.74:
                break
        rows, title_font, btn_font, btn_h, gap, title_h, content_h = layout

        # 思考点：从猫头往上、略带弧度地接到气泡下端；
        # 先画点再画椭圆，最大的那颗被椭圆压住一半 → 半镶嵌效果
        for r0, dx, dy, lw in ((6, 72, 64, 3), (10, 44, 34, 4), (15, 34, 2, 5)):
            x = mid + dx * s
            y = bottom + dy * s
            r = r0 * s
            c.create_oval(x - r, y - r, x + r, y + r, fill=fill,
                          outline=BOARD, width=int(lw * s), tags="bubble")

        c.create_oval(left, top, right, bottom, fill=fill, outline=BOARD,
                      width=int(5 * s), tags="bubble")

        y = top + (BH - content_h) / 2
        c.create_text(mid, y, text=title, anchor="n", fill=title_color,
                      font=title_font, tags="bubble")
        y += title_h
        for text, tier, font, hh in rows:
            color = big_color if tier in ("big", "mid") else SOFT
            c.create_text(mid, y, text=text, width=wrap, anchor="n",
                          fill=color, font=font, justify="center", tags="bubble")
            y += hh + gap

        if buttons:
            widths = [int(26 * s) + len(lb) * int(15 * s) for lb, _ in buttons]
            total = sum(widths) + int(12 * s) * (len(buttons) - 1)
            bx = mid - total / 2
            by = y + int(10 * s)
            for (label, cb), bwd in zip(buttons, widths):
                self._rrect(bx, by, bx + bwd, by + btn_h, btn_h / 2, fill=BOARD,
                            outline=BOARD, width=1, tags="bubble")
                c.create_text(bx + bwd / 2, by + btn_h / 2, text=label, fill="#FFFFFF",
                              font=btn_font, tags=("bubble", "btn%d" % id(cb)))
                c.tag_bind("btn%d" % id(cb), "<Button-1>", lambda e, f=cb: (f(), "break")[1])
                bx += bwd + int(12 * s)

        c.tag_bind("bubble", "<Button-1>", lambda e: self.hide_bubble())

        self._bubble_box = (int(left) - int(20 * s), int(top), int(BW + 40 * s),
                            int(BH + 80 * s))
        if timeout:
            if self._bubble_job:
                try:
                    self.root.after_cancel(self._bubble_job)
                except tk.TclError:
                    pass
            self._bubble_job = self.root.after(int(timeout * 1000), self.hide_bubble)

    def _rrect(self, x1, y1, x2, y2, r, **kw):
        r = min(r, (x2 - x1) / 2, (y2 - y1) / 2)
        pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
               x2, y2 - r, x2, y2, x2 - r, y2, x1 + r, y2,
               x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
        return self.canvas.create_polygon(pts, smooth=True, splinesteps=20, **kw)

    def hide_bubble(self):
        if self._bubble_job:
            try:
                self.root.after_cancel(self._bubble_job)
            except tk.TclError:
                pass
            self._bubble_job = None
        self._bubble_box = None
        self.canvas.delete("bubble")

    # ---------- 点击翻气泡
    def _info_pages(self):
        st = self.stats
        if self.last:
            stamp, tag = self.last
            v = self._last_verdict or {}
            reason = v.get("reason", "")
            if len(reason) > 18:
                reason = reason[:18] + "…"
            last = [(tag, "big"), ("%s 判断" % stamp, "small")] + ([(reason, "normal")] if reason else [])
        else:
            last = [("还没有判断过", "normal")]
        state = self.state_text
        return [
            ("当前目标", [(self.goal or GOAL, "big"),
                          ("今日 %d 次 · 走神 %d 次" % (st["count"], st["off"]), "small")]),
            ("上次判断", last),
            ("状态", [(state, "big"),
                      (("已专注 " + self._elapsed()) if self.running else "未开始监测", "small")]),
        ]

    def _last_text(self):
        if not self.last:
            return "还没有判断过"
        stamp, tag = self.last
        return "%s %s" % (stamp, tag)

    def _elapsed(self):
        if not self.running:
            return "00:00"
        sec = int(time.time() - self.started_at)
        return "%02d:%02d" % (sec // 60, sec % 60)

    def _next_bubble(self):
        pages = self._info_pages()
        if self._cycle >= len(pages):
            self._cycle = 0
            self.hide_bubble()
            return
        title, lines = pages[self._cycle]
        self._cycle += 1
        self.show_bubble(title, lines, "info", timeout=BUBBLE_KEEP)

    # ---------- 拖拽 / 右键
    def _on_press(self, e):
        self._drag = (e.x_root, e.y_root, self.root.winfo_x(), self.root.winfo_y())
        self._press_down()

    def _on_move(self, e):
        if not self._drag:
            return
        sx, sy, wx, wy = self._drag
        self.root.geometry("+%d+%d" % (wx + e.x_root - sx, wy + e.y_root - sy))

    def _on_release(self, e):
        self._press_up()
        if not self._drag:
            return
        moved = abs(e.x_root - self._drag[0]) + abs(e.y_root - self._drag[1])
        self._drag = None
        save_config({"x": self.root.winfo_x(), "y": self.root.winfo_y(),
                     "goal": self.goal, "interval": self.interval})
        if moved >= 5:
            return
        # 点一下 = 翻下一个气泡，不弹窗口
        if self._event_open:
            self._event_open = False
            self._cycle = 0
            self.hide_bubble()
            return
        self._next_bubble()

    def _on_menu(self, e):
        if self.canvas.find_withtag("bubble"):
            self.hide_bubble()      # 有气泡时，右键先关气泡
            return
        m = tk.Menu(self.root, tearoff=0)
        if self.running:
            m.add_command(label="停止监测", command=self.stop)
        else:
            m.add_command(label="开始监测", command=self.start)
        m.add_command(label="立即分析一次", command=self.analyze_once_bg)
        m.add_command(label="提取待办…", command=self.extract_todos)
        m.add_command(label="设置…", command=self.open_panel)
        m.add_command(label="大小…", command=self.open_size_panel)
        m.add_separator()
        m.add_command(label="退出", command=self.quit)
        m.tk_popup(e.x_root, e.y_root)

    def open_size_panel(self):
        try:
            if self._size_panel is not None and self._size_panel.winfo_exists():
                self._size_panel.lift()
                return
        except tk.TclError:
            pass
        self._size_panel = SizePanel(self)

    # ---------- 面板（右键才出）
    def open_panel(self):
        try:
            if self._panel is not None and self._panel.winfo_exists():
                self._panel.lift()
                return
        except tk.TclError:
            pass
        self._panel = Panel(self)

    # ---------- 状态
    def log(self, msg):
        self.ui_queue.put(("log", (msg,)))

    def _load_today_stats(self):
        today = datetime.now().strftime("%Y-%m-%d")
        count = off = 0
        try:
            with HISTORY_FILE.open(encoding="utf-8") as fh:
                for line in fh:
                    if not line.startswith('{"time": "%s' % today):
                        continue
                    count += 1
                    if '"on_task": false' in line:
                        off += 1
        except OSError:
            pass
        self.stats = {"count": count, "off": off}

    def _pump(self):
        try:
            while True:
                kind, args = self.ui_queue.get_nowait()
                if kind == "log":
                    self._append_log(args[0])
                elif kind == "bubble":
                    self.show_bubble(*args)
                elif kind == "mood":
                    self.set_mood(*args)
        except queue.Empty:
            pass
        self._refresh_rects()
        self.root.after(120, self._pump)

    def _append_log(self, msg):
        line = "[%s] %s\n" % (datetime.now().strftime("%H:%M:%S"), msg)
        try:
            with LOG_FILE.open("a", encoding="utf-8") as fh:
                fh.write(line)
        except OSError:
            pass

    def _compute_scale(self):
        try:
            sct_factory = getattr(mss, "MSS", None) or mss.mss
            with sct_factory() as sct:
                physical = sct.monitors[1]["width"]
            self._scale = physical / max(1, self.root.winfo_screenwidth())
        except Exception:
            self._scale = 1.0

    def _refresh_rects(self):
        rects = []
        try:
            if self._bubble_box and self.root.winfo_viewable():
                x, y = self.root.winfo_rootx(), self.root.winfo_rooty()
                bx, by, bw, bh = self._bubble_box
                rects.append((int((x + bx) * self._scale), int((y + by) * self._scale),
                              int(bw * self._scale), int(bh * self._scale)))
        except tk.TclError:
            return
        self._own_rects = rects

    # ---------- 控制
    def start(self):
        if self.running:
            return
        if self.worker is not None and self.worker.is_alive():
            self.log("上一轮还在收尾")
            return
        if not API_KEY and not DEMO_MODE:
            messagebox.showwarning(APP_NAME, "请先在 focus_widget.py 里填 API_KEY")
            return
        self.running = True
        self.stop_event = threading.Event()
        self.started_at = time.time()
        self._last_verdict = None
        self._last_goal = None
        self._fp = None
        self._chat_streak = 0
        self._memo_at = 0        # 重新开始时立刻刷新一次 memo
        self.set_mood("work", "专注中")
        self.worker = threading.Thread(target=self.loop, daemon=True)
        self.worker.start()
        self.log("开始监测，每 %d 秒一次" % self._interval_seconds())
        self.ui_queue.put(("bubble", ("开始专注", ["每 %d 秒看一眼屏幕" % self._interval_seconds(),
                                                  "左键点我翻页，右键设置"],
                                      "info", 5, None, True)))

    def stop(self):
        if not self.running:
            return
        self.running = False
        self.stop_event.set()
        self.set_mood("idle", "空闲")
        self.log("已停止")
        self.ui_queue.put(("bubble", ("已停止", ["要重新开始就右键 → 开始监测"],
                                      "info", 5, None, True)))

    def _interval_seconds(self):
        try:
            return max(10, int(self.interval))
        except (TypeError, ValueError):
            return INTERVAL

    def loop(self):
        while self.running and not self.stop_event.is_set():
            interval = self._interval_seconds()
            if time.time() < self.snooze_until or self._away or self._todo_busy:
                self.stop_event.wait(2)
                continue
            self.analyze_once()
            delay = self._delay if self._delay is not None else interval
            if self.stop_event.wait(delay):
                break

    def analyze_once_bg(self):
        threading.Thread(target=self.analyze_once, daemon=True).start()

    # ---------- 一次分析
    def analyze_once(self):
        goal = (self.goal or GOAL).strip() or GOAL
        started = time.time()
        self._delay = None
        try:
            img = capture_screen(self._own_rects)
            fp = fingerprint(img)
            diff = None
            if self._fp is not None:
                diff = mean_diff(self._fp, fp)
            self._fp = fp

            reused = (diff is not None and diff < SKIP_DIFF
                      and self._last_verdict is not None and goal == self._last_goal)
            if reused:
                verdict = dict(self._last_verdict)
                self.log("画面没变，沿用上次判断")
            else:
                if DEMO_MODE:
                    verdict = fake_verdict(int(time.time()))
                else:
                    verdict = call_llm(encode_image(img), goal)
                    self._save_history(verdict, goal)
                self._last_verdict = dict(verdict)
                self._last_goal = goal

            self.stats["count"] += 1
            if not verdict["on_task"]:
                self.stats["off"] += 1
            ok = verdict["on_task"]
            tag = "在目标上" if ok else "走神了"
            self.last = (datetime.now().strftime("%H:%M:%S"), tag)
            detail = verdict["reason"]
            if verdict.get("seen"):
                detail += "｜画面：%s" % verdict["seen"]
            self.log("%s（%.2f，%.1fs）：%s"
                     % (tag, verdict["confidence"], time.time() - started, detail))

            if not DEMO_MODE and (time.time() - self._memo_at >= MEMO_SEC
                                  or goal != self._memo_goal):
                self._update_memo(encode_image(img), goal)

            is_chat = verdict.get("activity") == "chat"
            chat_alert = False
            if is_chat:
                self._chat_streak += 1
                if self._chat_streak >= CHAT_STRIKES:
                    self._chat_streak = 0
                    chat_alert = True
                    self.log("连续 %d 次在聊天" % CHAT_STRIKES)
                else:
                    self._delay = CHAT_RECHECK
                    self.log("在聊天，%d 秒后复查" % CHAT_RECHECK)
            else:
                self._chat_streak = 0

            if chat_alert:
                self.ui_queue.put(("mood", ("alert", "在聊天")))
                self.ui_queue.put(("bubble", ("在聊天？", [],
                                              "alert", BUBBLE_KEEP,
                                              [("我在专注", self._ack), ("我分心了", self._ack)], True)))
            elif is_chat:
                self.ui_queue.put(("mood", ("work", "在聊天")))
                self.ui_queue.put(("bubble", ("在聊天", ["%d 秒后再看一眼…" % CHAT_RECHECK],
                                              "info", CHAT_RECHECK + 2, None, True)))
            elif not ok:
                self.ui_queue.put(("mood", ("alert", "走神了")))
                self.ui_queue.put(("bubble", ("走神了？", [],
                                              "alert", BUBBLE_KEEP,
                                              [("我在专注", self._ack), ("休息 5 分钟", self._rest)], True)))
            else:
                self.ui_queue.put(("mood", ("work", "专注中")))
        except Exception as exc:
            text = f"{type(exc).__name__}: {exc}"
            if "429" in text or "访问量过大" in text:
                text += "（模型排队，下轮再试）"
            self.log("出错：" + text)
            self.ui_queue.put(("mood", ("idle", "出错")))
            self.ui_queue.put(("bubble", ("出错了", [str(text)[:60]], "error", 8, None, True)))

    def _ack(self):
        self.hide_bubble()
        self.set_mood("work" if self.running else "idle", "专注中" if self.running else "空闲")

    def _rest(self):
        self.snooze_until = time.time() + 300
        self.hide_bubble()
        self.set_mood("rest", "休息 5 分钟")
        self.log("休息 5 分钟")
        self.ui_queue.put(("bubble", ("休息一下", ["5 分钟内不打扰你"], "info", 4, None, True)))

    def _save_history(self, verdict, goal):
        row = {"time": datetime.now().isoformat(timespec="seconds"), "goal": goal, **verdict}
        try:
            if HISTORY_FILE.exists() and HISTORY_FILE.stat().st_size > 2 * 1024 * 1024:
                backup = HISTORY_FILE.with_name("history.1.jsonl")
                try:
                    backup.unlink()
                except OSError:
                    pass
                HISTORY_FILE.replace(backup)
            with HISTORY_FILE.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
        except OSError:
            pass

    def quit(self):
        save_config({"x": self.root.winfo_x(), "y": self.root.winfo_y(),
                     "goal": self.goal, "interval": self.interval})
        self.running = False
        self.stop_event.set()
        self.root.destroy()


# ---------------------------------------------------------------- 设置窗口（右键）
class SizePanel(tk.Toplevel):
    """右键 → 大小…：一条自绘滑块，猫和气泡一起缩放。"""

    MIN, MAX = 0.5, 1.5          # 滑块显示的数值范围
    REAL_MIN, REAL_MAX = 0.5, 1.0  # 实际缩放范围
    TRACK_W, TRACK_H = 268, 26

    def __init__(self, app: Widget):
        super().__init__(app.root)
        self.app = app
        self.value = 0.5 + (app.scale - 0.5) * 2   # 实际值 → 显示值
        self.title(APP_NAME + " · 大小")
        self.configure(bg="#F7F4EC")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        wx, wy = app.root.winfo_x(), app.root.winfo_y()
        self.geometry("300x150+%d+%d" % (max(10, wx - 320), max(30, wy - 120)))

        tk.Label(self, text="整体大小", bg="#F7F4EC", fg=INK,
                 font=(SANS, 11, "bold")).pack(anchor="w", padx=16, pady=(14, 0))
        self.value_label = tk.Label(self, text="%.2f×" % self.value, bg="#F7F4EC",
                                    fg=MUTED, font=(MONO, 9))
        self.value_label.pack(anchor="w", padx=16)

        self.track = tk.Canvas(self, width=self.TRACK_W, height=self.TRACK_H,
                               bg="#F7F4EC", highlightthickness=0, bd=0)
        self.track.pack(padx=16, pady=(8, 0))
        self.track.bind("<Button-1>", self._on_press)
        self.track.bind("<B1-Motion>", self._on_press)
        self.track.bind("<ButtonRelease-1>", self._on_release)

        tk.Label(self, text="拖动后松手生效 · 猫和气泡一起缩放",
                 bg="#F7F4EC", fg=MUTED, font=(SANS, 8)).pack(pady=(6, 10))
        self._draw()

    def _x_of(self, v):
        pad = 14
        span = self.TRACK_W - pad * 2
        return pad + (v - self.MIN) / (self.MAX - self.MIN) * span

    def _draw(self):
        t = self.track
        t.delete("all")
        y = self.TRACK_H / 2
        t.create_line(14, y, self.TRACK_W - 14, y, fill="#E0DACB", width=7,
                      capstyle="round")
        x = self._x_of(self.value)
        t.create_line(14, y, x, y, fill=ACCENT, width=7, capstyle="round")
        t.create_oval(x - 10, y - 10, x + 10, y + 10, fill=ACCENT,
                      outline="#FFFFFF", width=2)

    def _on_press(self, e):
        pad = 14
        span = self.TRACK_W - pad * 2
        v = self.MIN + (e.x - pad) / span * (self.MAX - self.MIN)
        v = max(self.MIN, min(self.MAX, round(v / 0.05) * 0.05))
        if abs(v - self.value) > 0.001:
            self.value = v
            self.value_label.configure(text="%.2f×" % v)
            self._draw()

    def _on_release(self, e):
        self._on_press(e)
        self.app.set_scale(0.5 + (self.value - 0.5) / 2)  # 显示值 → 实际值


class Panel(tk.Toplevel):
    def __init__(self, app: Widget):
        super().__init__(app.root)
        self.app = app
        self.title(APP_NAME + " · 设置")
        self.configure(bg="#F7F4EC")
        self.resizable(False, False)
        self.attributes("-topmost", True)
        wx, wy = app.root.winfo_x(), app.root.winfo_y()
        px = wx - 380
        if px < 10:
            px = min(wx + app.root.winfo_width() + 12, 2560 - 370)
        py = max(30, wy - 200)
        self.geometry("360x360+%d+%d" % (px, py))

        pad = 18
        tk.Label(self, text="专注锚 · 挂件版", bg="#F7F4EC", fg=INK,
                 font=(SANS, 14, "bold")).pack(anchor="w", padx=pad, pady=(16, 2))
        self.hint = tk.Label(self, text="", bg="#F7F4EC", fg=MUTED, font=(SANS, 9),
                             anchor="w")
        self.hint.pack(fill="x", padx=pad)

        tk.Label(self, text="目标", bg="#F7F4EC", fg=MUTED, font=(SANS, 9),
                 anchor="w").pack(fill="x", padx=pad, pady=(12, 4))
        self.goal = tk.Entry(self, bg="#FFFFFF", fg=INK, relief="flat",
                             font=(SANS, 12), insertbackground=INK)
        self.goal.insert(0, app.goal)
        self.goal.pack(fill="x", padx=pad, ipady=6)

        row = tk.Frame(self, bg="#F7F4EC")
        row.pack(fill="x", padx=pad, pady=(12, 0))
        tk.Label(row, text="间隔", bg="#F7F4EC", fg=MUTED, font=(SANS, 9)).pack(side="left")
        self.interval = tk.Entry(row, width=5, bg="#FFFFFF", fg=INK, relief="flat",
                                 font=(SANS, 11), justify="center")
        self.interval.insert(0, str(app.interval))
        self.interval.pack(side="left", padx=(8, 4), ipady=3)
        tk.Label(row, text="秒（最小 10）", bg="#F7F4EC", fg=MUTED,
                 font=(SANS, 9)).pack(side="left")

        row2 = tk.Frame(self, bg="#F7F4EC")
        row2.pack(fill="x", padx=pad, pady=(16, 6))
        tk.Button(row2, text="开始监测", command=self.on_start,
                  bg=ACCENT, fg="#FFFFFF", relief="flat", font=(SANS, 10, "bold"),
                  padx=16, pady=6, activebackground="#3F59E8",
                  activeforeground="#FFFFFF", bd=0, cursor="hand2").pack(side="left")
        tk.Button(row2, text="保存", command=self.on_save,
                  bg="#FFFFFF", fg=INK, relief="flat", font=(SANS, 10),
                  padx=12, pady=6, activebackground="#EFEBE1", bd=0,
                  cursor="hand2").pack(side="left", padx=(8, 0))
        tk.Button(row2, text="停止", command=self.on_stop,
                  bg="#FFFFFF", fg=INK, relief="flat", font=(SANS, 10),
                  padx=14, pady=6, activebackground="#EFEBE1", bd=0,
                  cursor="hand2").pack(side="left", padx=8)
        tk.Button(row2, text="立即分析", command=app.analyze_once_bg,
                  bg="#FFFFFF", fg=ACCENT, relief="flat", font=(SANS, 10),
                  padx=12, pady=6, activebackground="#EEF1FF", bd=0,
                  cursor="hand2").pack(side="left")

        self._flash_text = ""
        self._flash_until = 0.0
        self.stat = tk.Label(self, text="", bg="#F7F4EC", fg=SOFT, font=(SANS, 9),
                             anchor="w", justify="left")
        self.stat.pack(fill="x", padx=pad, pady=(14, 0))

        tk.Label(self, text="左键点角色翻气泡 · 右键出这个窗口 · 拖动换位置",
                 bg="#F7F4EC", fg=MUTED, font=(SANS, 8)).pack(side="bottom", pady=12)
        self.refresh()

    def _apply(self):
        """把输入框里的目标/间隔应用到程序并写盘，不启动监测。"""
        self.app.goal = self.goal.get().strip() or GOAL
        try:
            self.app.interval = max(10, int(float(self.interval.get())))
        except ValueError:
            self.app.interval = INTERVAL
        self.interval.delete(0, "end")
        self.interval.insert(0, str(self.app.interval))
        save_config({"x": self.app.root.winfo_x(), "y": self.app.root.winfo_y(),
                     "goal": self.app.goal, "interval": self.app.interval})
        return self.app.goal

    def on_save(self):
        goal = self._apply()
        self.app.log("已保存目标：%s（间隔 %d 秒）" % (goal, self.app.interval))
        self._flash_text = "已保存 ✓ 目标：%s" % goal[:14]
        self._flash_until = time.time() + 3
        self.refresh()

    def on_start(self):
        self._apply()
        self.app.start()
        self.refresh()

    def on_stop(self):
        self.app.stop()
        self.refresh()

    def refresh(self):
        if not self.winfo_exists():
            return
        s = self.app.stats
        if time.time() < self._flash_until:
            self.hint.configure(text=self._flash_text)
        else:
            self.hint.configure(text=("监测中 · 每 %d 秒" % self.app._interval_seconds())
                                if self.app.running else "未开始")
        self.stat.configure(text="今日 检测 %d 次 · 走神 %d 次\n上次：%s"
                            % (s["count"], s["off"], self.app._last_text()))
        try:
            self.after(1000, self.refresh)
        except tk.TclError:
            pass


# ---------------------------------------------------------------- 启动
def _acquire_lock():
    try:
        fh = open(LOCK_FILE, "a+")
        fh.seek(0)
        if os.name == "nt":
            import msvcrt
            fh.write(" ")
            fh.flush()
            fh.seek(0)
            msvcrt.locking(fh.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fh, fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.seek(0)
        fh.truncate()
        fh.write(str(os.getpid()))
        fh.flush()
        return fh
    except OSError:
        return None


def main():
    if not CHARACTER.exists():
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP_NAME, "缺少角色图片：assets\\character.png")
        root.destroy()
        return
    lock = _acquire_lock()
    if lock is None:
        root = tk.Tk()
        root.withdraw()
        messagebox.showinfo(APP_NAME, "它已经在运行了，看看屏幕右下角。")
        root.destroy()
        return
    root = tk.Tk()
    Widget(root)
    root.mainloop()


if __name__ == "__main__":
    main()
