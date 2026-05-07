"""Pomodoro · 桌面番茄钟"""
import json
import subprocess
import sys
import tkinter as tk
from pathlib import Path


CONFIG_PATH = Path.home() / ".pomodoro_config.json"

DEFAULT_DURATIONS = {
    "focus": 25 * 60,
    "short": 5 * 60,
    "long": 15 * 60,
}

CYCLES_BEFORE_LONG = 4

MODES = {
    "focus": {"label": "专注", "color": "#ec9a7a", "accent": "#f2b499"},
    "short": {"label": "短休", "color": "#9dc3a0", "accent": "#b5d3b7"},
    "long":  {"label": "长休", "color": "#9ec4d9", "accent": "#b5d2e0"},
}

BG = "#faf6f0"
BG_CARD = "#f0ebe2"
TEXT = "#5c5248"
TEXT_DIM = "#a8a096"
BORDER = "#e5ddd0"


def load_config():
    try:
        with CONFIG_PATH.open() as f:
            return DEFAULT_DURATIONS | json.load(f)
    except (OSError, json.JSONDecodeError):
        return dict(DEFAULT_DURATIONS)


def save_config(cfg):
    try:
        CONFIG_PATH.write_text(json.dumps(cfg))
    except OSError:
        pass


def notify(title, message):
    if sys.platform != "darwin":
        return
    try:
        subprocess.run(
            ["osascript", "-e",
             f'display notification "{message}" with title "{title}" sound name "Glass"'],
            check=False, capture_output=True, timeout=2,
        )
    except (OSError, subprocess.TimeoutExpired):
        pass


class Pomodoro:
    def __init__(self, root):
        self.root = root
        self.durations = load_config()
        self.mode = "focus"
        self.remaining = self.durations[self.mode]
        self.completed_focus = 0
        self._tick_job = None
        self._dots = []

        self._build_ui()
        self._apply_mode_style()
        self._draw_ring()
        self._refresh()

    @property
    def running(self):
        return self._tick_job is not None

    def _build_ui(self):
        self.root.title("番茄钟")
        self.root.configure(bg=BG)
        self.root.geometry("380x560")
        self.root.resizable(False, False)

        # tk 内部接口，macOS 外观微调，失败无妨
        try:
            self.root.tk.call("::tk::unsupported::MacWindowStyle", "style",
                              self.root._w, "document", "closeBox collapseBox resizeable")
        except tk.TclError:
            pass

        header = tk.Frame(self.root, bg=BG)
        header.pack(fill="x", padx=28, pady=(22, 4))
        tk.Label(header, text="POMODORO", bg=BG, fg=TEXT,
                 font=("Helvetica Neue", 13, "bold")).pack(side="left")
        self.settings_btn = tk.Label(header, text="⚙", bg=BG, fg=TEXT_DIM,
                                     font=("Helvetica Neue", 16), cursor="hand2")
        self.settings_btn.pack(side="right")
        self.settings_btn.bind("<Button-1>", lambda e: self._open_settings())

        tabs = tk.Frame(self.root, bg=BG)
        tabs.pack(fill="x", padx=28, pady=(8, 0))
        self.tab_buttons = {}
        for i, key in enumerate(MODES):
            b = tk.Label(tabs, text=MODES[key]["label"],
                         bg=BG_CARD, fg=TEXT_DIM,
                         font=("Helvetica Neue", 12),
                         padx=14, pady=7, cursor="hand2")
            b.grid(row=0, column=i, sticky="ew", padx=(0 if i == 0 else 6, 0))
            tabs.columnconfigure(i, weight=1)
            b.bind("<Button-1>", lambda e, k=key: self._switch_mode(k))
            self.tab_buttons[key] = b

        self.canvas_size = 280
        self.canvas = tk.Canvas(self.root, width=self.canvas_size,
                                height=self.canvas_size, bg=BG,
                                highlightthickness=0)
        self.canvas.pack(pady=22)
        self._build_canvas_items()

        controls = tk.Frame(self.root, bg=BG)
        controls.pack(pady=(0, 14))
        self.start_btn = tk.Button(controls, text="开 始",
                                   command=self._toggle,
                                   bg=MODES[self.mode]["color"], fg=TEXT,
                                   activebackground=MODES[self.mode]["accent"],
                                   activeforeground=TEXT,
                                   font=("Helvetica Neue", 14, "bold"),
                                   relief="flat", bd=0,
                                   padx=44, pady=12,
                                   highlightthickness=0, cursor="hand2")
        self.start_btn.pack(side="left", padx=6)
        self.reset_btn = tk.Button(controls, text="重 置",
                                   command=self._reset,
                                   bg=BG_CARD, fg=TEXT_DIM,
                                   activebackground=BORDER,
                                   activeforeground=TEXT,
                                   font=("Helvetica Neue", 13),
                                   relief="flat", bd=0,
                                   padx=28, pady=12,
                                   highlightthickness=0, cursor="hand2")
        self.reset_btn.pack(side="left", padx=6)

        self.status = tk.Label(self.root, text="", bg=BG, fg=TEXT_DIM,
                               font=("Helvetica Neue", 11))
        self.status.pack(pady=(6, 8))

        dots_frame = tk.Frame(self.root, bg=BG)
        dots_frame.pack(pady=(0, 18))
        for _ in range(CYCLES_BEFORE_LONG):
            dot = tk.Frame(dots_frame, bg=BORDER, width=10, height=10)
            dot.pack(side="left", padx=4)
            dot.pack_propagate(False)
            self._dots.append(dot)

        self.root.bind("<space>", lambda e: self._toggle())
        self.root.bind("r", lambda e: self._reset())
        self.root.bind("R", lambda e: self._reset())

    def _build_canvas_items(self):
        size = self.canvas_size
        pad = 16
        bbox = (pad, pad, size - pad, size - pad)
        color = MODES[self.mode]["color"]
        self.canvas.create_oval(*bbox, outline=BORDER, width=10)
        self._arc = self.canvas.create_arc(*bbox, start=90, extent=0,
                                           outline=color, width=10, style="arc")
        self._time_text = self.canvas.create_text(
            size / 2, size / 2 - 12, text="",
            fill=TEXT, font=("Helvetica Neue", 54, "bold"))
        self._mode_text = self.canvas.create_text(
            size / 2, size / 2 + 38, text="",
            fill=color, font=("Helvetica Neue", 12, "bold"))

    def _draw_ring(self):
        total = self.durations[self.mode]
        progress = 1 - (self.remaining / total) if total else 0
        self.canvas.itemconfig(self._arc, extent=-progress * 360)
        mins, secs = divmod(self.remaining, 60)
        self.canvas.itemconfig(self._time_text, text=f"{mins:02d}:{secs:02d}")

    def _apply_mode_style(self):
        color = MODES[self.mode]["color"]
        self.canvas.itemconfig(self._arc, outline=color)
        self.canvas.itemconfig(self._mode_text,
                               text=MODES[self.mode]["label"].upper(),
                               fill=color)

    def _refresh(self):
        color = MODES[self.mode]["color"]

        for key, btn in self.tab_buttons.items():
            if key == self.mode:
                btn.configure(bg=color, fg=TEXT,
                              font=("Helvetica Neue", 12, "bold"))
            else:
                btn.configure(bg=BG_CARD, fg=TEXT_DIM,
                              font=("Helvetica Neue", 12))

        self.start_btn.configure(
            text="暂 停" if self.running else "开 始",
            bg=color, activebackground=MODES[self.mode]["accent"],
        )

        self._apply_mode_style()
        self._draw_ring()

        if self.mode == "focus":
            self.status.configure(text=f"今日完成 {self.completed_focus} 个番茄")
        else:
            self.status.configure(text="享受你的休息时光")

        filled_count = self.completed_focus % CYCLES_BEFORE_LONG
        for i, dot in enumerate(self._dots):
            dot.configure(bg=MODES["focus"]["color"] if i < filled_count else BORDER)

    def _stop_tick(self):
        if self._tick_job is not None:
            self.root.after_cancel(self._tick_job)
            self._tick_job = None

    def _schedule_tick(self):
        self._tick_job = self.root.after(1000, self._tick)

    def _tick(self):
        self._tick_job = None
        if self.remaining <= 0:
            self._on_finish()
            return
        self.remaining -= 1
        self._draw_ring()
        self._schedule_tick()

    def _toggle(self):
        if self.running:
            self._stop_tick()
        else:
            self._schedule_tick()
        self._refresh()

    def _set_mode(self, mode):
        self._stop_tick()
        self.mode = mode
        self.remaining = self.durations[mode]
        self._refresh()

    def _reset(self):
        self._set_mode(self.mode)

    def _switch_mode(self, key):
        if key == self.mode:
            return
        self._set_mode(key)

    def _on_finish(self):
        self._stop_tick()
        if self.mode == "focus":
            self.completed_focus += 1
            next_mode = "long" if self.completed_focus % CYCLES_BEFORE_LONG == 0 else "short"
            notify("专注结束", f"完成 {self.completed_focus} 个番茄，去休息一下")
        else:
            next_mode = "focus"
            notify("休息结束", "回到专注状态吧")
        try:
            self.root.bell()
        except tk.TclError:
            pass
        self._set_mode(next_mode)

    def _open_settings(self):
        dlg = SettingsDialog(self.root, self.durations)
        self.root.wait_window(dlg.top)
        if dlg.result:
            self.durations = dlg.result
            save_config(self.durations)
            self.remaining = self.durations[self.mode]
            self._refresh()


class SettingsDialog:
    def __init__(self, parent, durations):
        self.result = None
        self.top = tk.Toplevel(parent)
        self.top.title("设置")
        self.top.configure(bg=BG)
        self.top.geometry("300x260")
        self.top.resizable(False, False)
        self.top.transient(parent)
        self.top.grab_set()

        tk.Label(self.top, text="时长设置（分钟）", bg=BG, fg=TEXT,
                 font=("Helvetica Neue", 13, "bold")).pack(pady=(22, 16))

        self.entries = {}
        for key in MODES:
            row = tk.Frame(self.top, bg=BG)
            row.pack(fill="x", padx=40, pady=6)
            tk.Label(row, text=MODES[key]["label"], bg=BG, fg=TEXT_DIM,
                     font=("Helvetica Neue", 12), width=6, anchor="w").pack(side="left")
            e = tk.Entry(row, bg=BG_CARD, fg=TEXT, insertbackground=TEXT,
                         relief="flat", font=("Helvetica Neue", 12), width=8,
                         justify="center", highlightthickness=1,
                         highlightbackground=BORDER, highlightcolor=MODES[key]["color"])
            e.insert(0, str(durations[key] // 60))
            e.pack(side="right", ipady=4)
            self.entries[key] = e

        btn_row = tk.Frame(self.top, bg=BG)
        btn_row.pack(pady=(20, 0))
        tk.Button(btn_row, text="取消", command=self.top.destroy,
                  bg=BG_CARD, fg=TEXT_DIM, activebackground=BORDER,
                  relief="flat", bd=0, padx=20, pady=8,
                  font=("Helvetica Neue", 12), cursor="hand2").pack(side="left", padx=4)
        tk.Button(btn_row, text="保存", command=self._save,
                  bg=MODES["focus"]["color"], fg=TEXT,
                  activebackground=MODES["focus"]["accent"],
                  relief="flat", bd=0, padx=24, pady=8,
                  font=("Helvetica Neue", 12, "bold"), cursor="hand2").pack(side="left", padx=4)

    def _save(self):
        try:
            out = {}
            for key, entry in self.entries.items():
                v = int(entry.get())
                if v < 1 or v > 180:
                    raise ValueError
                out[key] = v * 60
            self.result = out
            self.top.destroy()
        except ValueError:
            self.top.bell()


def main():
    root = tk.Tk()
    Pomodoro(root)
    root.mainloop()


if __name__ == "__main__":
    main()
