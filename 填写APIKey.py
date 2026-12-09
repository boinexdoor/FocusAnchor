# -*- coding: utf-8 -*-
"""一键填写 API Key

用法一（双击）：打开小窗口，粘贴 Key，点保存。
用法二（命令行）：python 填写APIKey.py 你的key
用法三：python 填写APIKey.py --check    只查看当前填的是什么

它会找到同目录下的 focus_widget.py，把 API_KEY 那一行替换成你的 Key。
"""
from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

TARGET = "focus_widget.py"
PATTERN = re.compile(r"(?m)^API_KEY[ \t]*=[ \t]*[^\r\n]*")


def find_target() -> Path | None:
    """优先脚本同目录，其次当前目录，再次桌面上几个常见文件夹。"""
    here = Path(__file__).resolve().parent
    for d in (here, Path.cwd()):
        p = d / TARGET
        if p.exists():
            return p
    return None


def read_current(path: Path) -> str:
    text = path.read_text(encoding="utf-8", errors="replace")
    m = re.search(r'(?m)^API_KEY[ \t]*=[ \t]*(.*)$', text)
    if not m:
        return ""
    line = m.group(1).strip()
    if "getenv" in line:
        return ""            # 走环境变量，文件里没写
    m2 = re.search(r'["\']([^"\']+)["\']', line)
    return m2.group(1) if m2 else line


def looks_valid(key: str) -> tuple[bool, str]:
    k = key.strip()
    if not k:
        return False, "Key 是空的"
    if len(k) < 20:
        return False, "Key 太短了，智谱的 Key 一般 40 位左右"
    if any(ch in k for ch in "\"' \t\r\n\\"):
        return False, "Key 里不能有空格、引号或反斜杠"
    return True, ""


def fill_key(path: Path, key: str) -> int:
    """把 Key 写进文件，返回写入的行号（1 起）。"""
    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()
    if not PATTERN.search(text):
        raise RuntimeError("这个文件里找不到 API_KEY 那一行，可能不是 focus_widget.py")

    backup = path.with_suffix(path.suffix + ".bak")
    if not backup.exists():
        backup.write_text(text, encoding="utf-8", newline="")

    new_text = PATTERN.sub('API_KEY = "%s"   # 由 填写APIKey.py 写入' % key, text, count=1)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new_text)

    for i, line in enumerate(new_text.splitlines(), 1):
        if line.startswith("API_KEY"):
            return i
    return 0


# ---------------------------------------------------------------- GUI
def run_gui():
    import ctypes
    import tkinter as tk
    from tkinter import messagebox, ttk

    try:                                  # 高分屏下别糊
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except Exception:
        pass

    root = tk.Tk()
    root.title("专注锚 · 填写 API Key")
    root.geometry("560x380")
    root.resizable(False, False)

    path = find_target()

    wrap = ttk.Frame(root, padding=18)
    wrap.pack(fill="both", expand=True)

    ttk.Label(wrap, text="把智谱的 API Key 粘贴到下面",
              font=("Microsoft YaHei", 12, "bold")).pack(anchor="w")
    ttk.Label(wrap, text="获取地址：open.bigmodel.cn → 右上角头像 → API Keys",
              foreground="#666666", wraplength=500, justify="left").pack(anchor="w", pady=(2, 10))

    entry = ttk.Entry(wrap, font=("Consolas", 10))
    entry.pack(fill="x", ipady=6)

    if not path:
        ttk.Label(wrap, text="⚠ 没找到 focus_widget.py，请把本程序放到项目文件夹里",
                  foreground="#c0392b").pack(anchor="w", pady=(10, 0))
        ttk.Button(wrap, text="关闭", command=root.destroy).pack(side="bottom", pady=12)
        root.mainloop()
        return

    ttk.Label(wrap, text="目标文件：" + str(path), foreground="#888888",
              wraplength=500, justify="left").pack(anchor="w", pady=(8, 0))

    current = read_current(path)
    if current:
        shown = current[:10] + "…" + current[-6:] if len(current) > 20 else current
        ttk.Label(wrap, text="当前填的是：" + shown, foreground="#888888").pack(anchor="w", pady=(2, 0))

    status = ttk.Label(wrap, text="", foreground="#c0392b")
    status.pack(anchor="w", pady=(8, 0))

    def save(launch=False):
        key = entry.get().strip()
        ok, msg = looks_valid(key)
        if not ok:
            status.config(text="✗ " + msg)
            return
        try:
            line_no = fill_key(path, key)
        except Exception as exc:
            status.config(text="✗ %s" % exc)
            return
        status.config(text="", foreground="#c0392b")
        saved = "✓ 已写入 focus_widget.py 第 %d 行" % line_no
        if launch:
            subprocess.Popen([sys.executable, str(path)], cwd=str(path.parent))
            messagebox.showinfo("专注锚", saved + "\n\n已启动，看看屏幕右下角。")
            root.destroy()
        else:
            messagebox.showinfo("专注锚", saved + "\n\n现在可以双击 启动.bat 了。")
            root.destroy()

    btns = ttk.Frame(wrap)
    btns.pack(side="bottom", fill="x", pady=12)
    ttk.Button(btns, text="保存并启动", command=lambda: save(True)).pack(side="right", padx=(8, 0))
    ttk.Button(btns, text="只保存", command=save).pack(side="right")

    entry.focus_set()
    entry.bind("<Return>", lambda _e: save(True))
    root.mainloop()


def main():
    args = [a for a in sys.argv[1:] if a]
    path = find_target()

    if "--check" in args:
        if not path:
            print("没找到 focus_widget.py")
            return 1
        print("文件:", path)
        cur = read_current(path)
        print("当前 Key:", (cur[:10] + "…" + cur[-6:]) if len(cur) > 20 else (cur or "（空 / 走环境变量）"))
        return 0

    if args:
        key = args[0].strip()
        if not path:
            print("没找到 focus_widget.py，请把本程序放到项目文件夹里")
            return 1
        ok, msg = looks_valid(key)
        if not ok:
            print("Key 不合法:", msg)
            return 1
        line_no = fill_key(path, key)
        print("已写入 %s 第 %d 行" % (path, line_no))
        return 0

    run_gui()
    return 0


if __name__ == "__main__":
    sys.exit(main())
