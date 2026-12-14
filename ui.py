from __future__ import annotations

import os
import queue
import sys
import threading
import tkinter as tk
from datetime import datetime, timedelta
from pathlib import Path
from tkinter import filedialog, messagebox, ttk

from system_manager import (
    add_startup_app,
    cleanup_temp_files,
    create_scheduled_task_once,
    delete_scheduled_task,
    empty_recycle_bin,
    export_snapshot,
    flush_dns,
    get_app_log_path,
    get_base_dir,
    get_crash_log_path,
    get_debug_log_path,
    get_network_connections,
    get_network_info,
    get_process_details,
    get_project_transfer_info,
    get_scheduled_task_info,
    get_service_details,
    get_system_overview,
    is_admin,
    kill_process,
    kill_process_tree,
    list_processes,
    list_scheduled_tasks,
    list_services,
    list_startup_apps,
    list_windows,
    log_event,
    open_process_location,
    open_settings,
    ping_host,
    quick_action,
    read_app_log,
    read_crash_log,
    read_debug_log,
    remove_startup_app,
    run_scheduled_task_now,
    set_scheduled_task_enabled,
    set_service,
    set_service_startup,
    start_process,
)


def _asset_path(name: str) -> str:
    """Path to a bundled resource, works both in dev mode and in a PyInstaller EXE."""
    base = getattr(sys, "_MEIPASS", None)
    if not base:
        base = os.path.dirname(os.path.abspath(__file__))
    return os.path.join(base, name)


class App(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("PC Control Center")
        self.geometry("1500x900")
        self.minsize(1240, 760)
        self.configure(bg="#0a1020")
        try:
            self.iconbitmap(default=_asset_path("app.ico"))
        except Exception:
            pass

        self.option_add("*Font", "{Segoe UI} 10")
        for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont", "TkTooltipFont"):
            try:
                self.tk.call("font", "configure", name, "-family", "Segoe UI", "-size", "10")
            except tk.TclError:
                pass
        try:
            self.tk.call("font", "configure", "TkFixedFont", "-family", "Cascadia Mono", "-size", "10")
        except tk.TclError:
            pass

        self.project_dir = get_base_dir()
        self.task_queue: queue.Queue[tuple[str, object, bool]] = queue.Queue()
        self._inflight: set[str] = set()
        self.auto_refresh_var = tk.BooleanVar(value=True)
        self.refresh_interval_var = tk.StringVar(value="2 с")
        self.dark_mode_var = tk.BooleanVar(value=True)
        self._refresh_job: str | None = None
        self._table_data: dict[str, list[list[object]]] = {}
        self.search_var = tk.StringVar()
        self._anim_jobs: dict[str, str] = {}
        self._pulse_job: str | None = None
        self._pulse_phase = 0
        self._btn_anims: dict[str, dict] = {}
        self._btn_id = 0
        self._toasts: list[tk.Frame] = []
        self.current_page = "dashboard"
        self.details_visible = tk.BooleanVar(value=True)
        self._detail_key: tuple[str, str] | None = None
        self._detail_pending: tuple[str, str] | None = None
        self._detail_error = False

        self._setup_style()
        self._build_layout()
        self._apply_theme()
        self._attach_animations(self)
        self.after(200, self._poll_queue)
        self.refresh_dashboard()
        self._schedule_auto_refresh()
        log_event(
            "Приложение запущено | Python {} | admin={} | cwd={} | project={}".format(
                sys.version.split()[0], is_admin(), os.getcwd(), self.project_dir
            ),
            self.project_dir,
        )

    # --------------------------- theme ---------------------------
    def _setup_style(self) -> None:
        self.style = ttk.Style(self)
        try:
            self.style.theme_use("clam")
        except tk.TclError:
            pass
        self._theme_palettes = {
            "dark": {
                "bg": "#070d1a", "bg2": "#0d1528", "bg3": "#121c35",
                "surface": "#141f38", "surface2": "#1a2745", "surface3": "#24365d",
                "border": "#2a3d63", "fg": "#eef4ff", "muted": "#95a6c4",
                "accent": "#6d8cff", "accent2": "#8b5cf6", "accent_soft": "#263d74",
                "ok": "#34d399", "warn": "#fbbf24", "danger": "#fb7185", "danger_bg": "#3a1f2f",
                "sel_bg": "#3552a4", "sel_fg": "#ffffff", "input": "#0f1930",
                "glass": "#101a31",
            },
            "light": {
                "bg": "#eaf0fa", "bg2": "#dde7f7", "bg3": "#d2dff3",
                "surface": "#ffffff", "surface2": "#f5f9ff", "surface3": "#e4edfb",
                "border": "#cfdbef", "fg": "#18243a", "muted": "#627894",
                "accent": "#4f7cff", "accent2": "#7c5cff", "accent_soft": "#dce8ff",
                "ok": "#10b981", "warn": "#f59e0b", "danger": "#ef4444", "danger_bg": "#fee2e2",
                "sel_bg": "#d8e6ff", "sel_fg": "#13233f", "input": "#ffffff",
                "glass": "#ffffff",
            },
        }
        self.colors = dict(self._theme_palettes["dark"])

    def _apply_theme(self) -> None:
        mode = "dark" if self.dark_mode_var.get() else "light"
        c = self._theme_palettes[mode]
        self.colors.update(c)
        s = self.style
        self.configure(bg=c["bg"])

        s.configure(".", background=c["bg"], foreground=c["fg"], fieldbackground=c["input"], font=("Segoe UI", 10), borderwidth=0)
        s.configure("TFrame", background=c["bg"])
        s.configure("App.TFrame", background=c["bg"])
        s.configure("Surface.TFrame", background=c["surface"])
        s.configure("Card.TFrame", background=c["surface"])
        s.configure("TLabel", background=c["bg"], foreground=c["fg"])
        s.configure("Surface.TLabel", background=c["surface"], foreground=c["fg"])
        s.configure("Muted.TLabel", background=c["bg"], foreground=c["muted"])
        s.configure("MutedSurface.TLabel", background=c["surface"], foreground=c["muted"])
        s.configure("Title.TLabel", background=c["bg"], foreground=c["fg"], font=("Segoe UI Semibold", 28))
        s.configure("Subtitle.TLabel", background=c["bg"], foreground=c["muted"], font=("Segoe UI", 10))
        s.configure("CardTitle.TLabel", background=c["surface"], foreground=c["fg"], font=("Segoe UI Semibold", 12))
        s.configure("KpiValue.TLabel", background=c["surface"], foreground=c["fg"], font=("Segoe UI Semibold", 24))
        s.configure("KpiLabel.TLabel", background=c["surface"], foreground=c["muted"], font=("Segoe UI", 9))
        s.configure("Nav.TButton", background=c["bg2"], foreground=c["muted"], padding=(14, 10), anchor="w", font=("Segoe UI Semibold", 10))
        s.map("Nav.TButton", background=[("active", c["surface2"])], foreground=[("active", c["fg"])])
        s.configure("NavActive.TButton", background=c["accent_soft"], foreground=c["fg"], padding=(14, 10), anchor="w", font=("Segoe UI Semibold", 10))
        s.configure("TButton", background=c["surface2"], foreground=c["fg"], padding=(12, 8), font=("Segoe UI Semibold", 10), borderwidth=0)
        s.map("TButton", background=[("active", c["surface3"]), ("pressed", c["accent_soft"])])
        s.configure("Accent.TButton", background=c["accent"], foreground="#ffffff", padding=(12, 8), font=("Segoe UI Semibold", 10), borderwidth=0)
        s.map("Accent.TButton", background=[("active", c["accent2"]), ("pressed", c["accent"])])
        s.configure("Danger.TButton", background=c["danger_bg"], foreground=c["danger"], padding=(12, 8), font=("Segoe UI Semibold", 10), borderwidth=0)
        s.map("Danger.TButton", background=[("active", c["danger"])], foreground=[("active", "#fff")])
        s.configure("Ghost.TButton", background=c["surface"], foreground=c["muted"], padding=(10, 7), font=("Segoe UI", 9), borderwidth=0)
        s.map("Ghost.TButton", background=[("active", c["surface2"])], foreground=[("active", c["fg"])])
        s.configure("TEntry", fieldbackground=c["input"], foreground=c["fg"], insertcolor=c["fg"], padding=10)
        s.configure("TCombobox", fieldbackground=c["input"], background=c["input"], foreground=c["fg"], arrowcolor=c["muted"], padding=8)
        s.map("TCombobox", fieldbackground=[("readonly", c["input"])], foreground=[("readonly", c["fg"])])
        s.configure("TCheckbutton", background=c["surface"], foreground=c["fg"], font=("Segoe UI", 10))
        s.map("TCheckbutton", background=[("active", c["surface"]), ("!active", c["surface"])])
        s.configure("Treeview", background=c["surface"], fieldbackground=c["surface"], foreground=c["fg"], rowheight=34, borderwidth=0, font=("Segoe UI", 10))
        s.map("Treeview", background=[("selected", c["sel_bg"])], foreground=[("selected", c["sel_fg"])])
        s.configure("Treeview.Heading", background=c["surface2"], foreground=c["muted"], font=("Segoe UI Semibold", 9), padding=(8, 8), relief="flat")
        s.map("Treeview.Heading", background=[("active", c["surface3"])], foreground=[("active", c["fg"])])
        s.configure("Horizontal.TProgressbar", troughcolor=c["bg2"], background=c["accent"], thickness=8, borderwidth=0)
        s.configure("Vertical.TScrollbar", background=c["surface3"], troughcolor=c["bg2"], borderwidth=0, arrowsize=12)
        s.configure("Horizontal.TScrollbar", background=c["surface3"], troughcolor=c["bg2"], borderwidth=0, arrowsize=12)

        self._draw_gradient()
        self._apply_theme_to_widgets()

    def _draw_gradient(self) -> None:
        c = self.colors
        if not hasattr(self, "bg_canvas"):
            self.bg_canvas = tk.Canvas(self, highlightthickness=0, bd=0)
            self.bg_canvas.place(x=0, y=0, relwidth=1, relheight=1)
            self.bg_canvas.tk.call("lower", self.bg_canvas._w)
            self.bind("<Configure>", lambda e: self.after_idle(self._draw_gradient))
        canvas = self.bg_canvas
        canvas.delete("grad")
        w = max(self.winfo_width(), 1200)
        h = max(self.winfo_height(), 700)
        # vertical gradient
        steps = 80
        top = c["bg"]
        bot = c["bg3"] if self.dark_mode_var.get() else c["bg2"]
        for i in range(steps):
            t = i / max(1, steps - 1)
            color = self._blend(top, bot, t)
            y1 = int(h * i / steps)
            y2 = int(h * (i + 1) / steps)
            canvas.create_rectangle(0, y1, w, y2, outline="", fill=color, tags="grad")
        # accent glows
        glow1 = self._blend(c["accent"], c["bg"], 0.75)
        glow2 = self._blend(c["accent2"], c["bg"], 0.78)
        canvas.create_oval(-120, -120, 420, 320, fill=glow1, outline="", tags="grad")
        canvas.create_oval(w - 420, h - 320, w + 120, h + 120, fill=glow2, outline="", tags="grad")

    def _apply_theme_to_widgets(self) -> None:
        c = self.colors
        self._draw_gradient()
        for name, bg in [("sidebar", c["bg2"]), ("main_area", ""), ("_side_pad", c["bg2"]), ("_side_spacer", c["bg2"]), ("_side_info", c["surface"]), ("top_bar", ""), ("_title_wrap", ""), ("pages", ""), ("status_bar", c["surface"]), ("details_panel", c["bg2"]), ("_details_pad", c["bg2"]), ("_details_head", c["bg2"]), ("details_actions", c["bg2"]), ("_details_text_wrap", c["bg2"]), ("content_paned", c["border"])]:
            w = getattr(self, name, None)
            if not w:
                continue
            try:
                if bg:
                    w.configure(bg=bg)
                else:
                    w.configure(bg=c["bg"])
            except Exception:
                pass
        # transparent-ish frames on bg
        for name in ("main_area", "top_bar", "_title_wrap", "pages"):
            w = getattr(self, name, None)
            if w:
                try: w.configure(bg=c["bg"])
                except Exception: pass
        for name, bg, fg, font in [
            ("_brand1", c["bg2"], c["fg"], ("Segoe UI Semibold", 20)),
            ("_brand2", c["bg2"], c["accent"], ("Segoe UI Semibold", 20)),
            ("_brand_sub", c["bg2"], c["muted"], ("Segoe UI", 9)),
            ("page_title", c["bg"], c["fg"], ("Segoe UI Semibold", 28)),
            ("page_subtitle", c["bg"], c["muted"], ("Segoe UI", 10)),
            ("details_title", c["bg2"], c["fg"], ("Segoe UI Semibold", 14)),
        ]:
            w = getattr(self, name, None)
            if w:
                try: w.configure(bg=bg, fg=fg, font=font)
                except Exception: pass
        if hasattr(self, "status_dot"):
            self.status_dot.configure(bg=c["surface"], fg=c.get("ok", "#34d399"))
        if hasattr(self, "status_bar"):
            for ch in self.status_bar.winfo_children():
                if isinstance(ch, tk.Label) and ch is not self.status_dot:
                    try:
                        tv = str(ch.cget("textvariable"))
                    except Exception:
                        tv = ""
                    ch.configure(bg=c["surface"], fg=c["muted"] if tv else c["fg"])
        for wname in ("overview_text", "network_text", "transfer_text", "details_text", "cleanup_log_text"):
            w = getattr(self, wname, None)
            if w:
                try:
                    w.configure(bg=c["surface"], fg=c["fg"], insertbackground=c["fg"],
                                selectbackground=c["sel_bg"], selectforeground=c["sel_fg"],
                                highlightthickness=1, highlightbackground=c["border"], highlightcolor=c["accent"])
                except Exception:
                    pass
        self._refresh_button_animations()
        for t in (getattr(self, "windows_tree", None), getattr(self, "process_tree", None), getattr(self, "services_tree", None),
                  getattr(self, "startup_tree", None), getattr(self, "tasks_tree", None), getattr(self, "disks_tree", None),
                  getattr(self, "netconn_tree", None)):
            if t:
                try: t.tag_configure("hover", background=self._blend(c["surface"], c["accent_soft"], 0.35))
                except Exception: pass
        if hasattr(self, "nav_buttons"):
            for key, btn in self.nav_buttons.items():
                btn.configure(style="NavActive.TButton" if key == self.current_page else "Nav.TButton")

    # --------------------------- animations ---------------------------
    def _cancel_anim(self, key: str) -> None:
        job = self._anim_jobs.pop(key, None)
        if job:
            try: self.after_cancel(job)
            except Exception: pass

    @staticmethod
    def _hex_to_rgb(h: str) -> tuple[int, int, int]:
        h = h.lstrip("#")
        if len(h) != 6:
            return (20, 30, 50)
        return tuple(int(h[i:i+2], 16) for i in (0, 2, 4))

    @classmethod
    def _rgb_to_hex(cls, r: int, g: int, b: int) -> str:
        return f"#{max(0,min(255,int(r))):02x}{max(0,min(255,int(g))):02x}{max(0,min(255,int(b))):02x}"

    @classmethod
    def _blend(cls, c1: str, c2: str, t: float) -> str:
        t = max(0.0, min(1.0, t))
        r1, g1, b1 = cls._hex_to_rgb(c1); r2, g2, b2 = cls._hex_to_rgb(c2)
        return cls._rgb_to_hex(r1+(r2-r1)*t, g1+(g2-g1)*t, b1+(b2-b1)*t)

    def _animate_progress(self, pb: ttk.Progressbar, target: float, key: str) -> None:
        self._cancel_anim(key)
        target = max(0.0, min(100.0, float(target)))
        cur = float(pb["value"])
        if abs(target - cur) < 0.8:
            pb["value"] = target
            return
        pb["value"] = cur + (target - cur) / 8.0
        self._anim_jobs[key] = self.after(16, lambda: self._animate_progress(pb, target, key))

    def _animate_number(self, var: tk.StringVar, target: float, key: str, fmt: str = "{:.0f}", suffix: str = "") -> None:
        self._cancel_anim(key)
        cur_txt = var.get().replace("%", "").replace("—", "0").strip()
        try: cur = float(cur_txt.split()[0].replace(",", "."))
        except Exception: cur = 0.0
        if abs(target - cur) < 0.6:
            var.set(fmt.format(target) + suffix)
            return
        nxt = cur + (target - cur) / 5.0
        var.set(fmt.format(nxt) + suffix)
        self._anim_jobs[key] = self.after(20, lambda: self._animate_number(var, target, key, fmt, suffix))

    def _fade_switch_page(self, key: str) -> None:
        frame = self.page_frames[key]
        frame.tkraise()
        self._cancel_anim("page")
        start_x = 0.012
        duration_ms = 180
        start = self.tk.call("clock", "milliseconds")
        def step():
            if not frame.winfo_exists():
                self._anim_jobs.pop("page", None); return
            now = self.tk.call("clock", "milliseconds")
            t = min(1.0, (float(now) - float(start)) / duration_ms)
            e = 1 - pow(1 - t, 3)
            frame.place(relx=start_x * (1 - e), rely=0, relwidth=1, relheight=1)
            if t < 1.0:
                self._anim_jobs["page"] = self.after(16, step)
            else:
                frame.place(relx=0, rely=0, relwidth=1, relheight=1)
                self._anim_jobs.pop("page", None)
        step()

    def _pulse_status(self, active: bool) -> None:
        if self._pulse_job:
            try: self.after_cancel(self._pulse_job)
            except Exception: pass
            self._pulse_job = None
        if not active:
            try: self.status_dot.configure(fg=self.colors.get("ok", "#34d399"))
            except Exception: pass
            return
        c = self.colors
        seq = [c.get("accent", "#6d8cff"), c.get("accent2", "#8b5cf6"), c.get("ok", "#34d399"), c.get("accent2", "#8b5cf6")]
        def tick(i=0):
            if not self._inflight:
                try: self.status_dot.configure(fg=self.colors.get("ok", "#34d399"))
                except Exception: pass
                self._pulse_job = None; return
            try: self.status_dot.configure(fg=seq[i % len(seq)])
            except Exception: pass
            self._pulse_job = self.after(180, lambda: tick(i + 1))
        tick()

    # ---- micro animations ----
    def _attach_animations(self, root: tk.Widget) -> None:
        try: children = root.winfo_children()
        except Exception: return
        for w in children:
            self._attach_animations(w)
            try: cls = w.winfo_class()
            except Exception: continue
            if cls == "TButton":
                self._bind_button_anim(w)  # type: ignore[arg-type]
            elif cls in ("TEntry", "TCombobox"):
                self._bind_focus_anim(w)
            elif cls == "Treeview":
                self._bind_tree_anim(w)  # type: ignore[arg-type]

    def _bind_tree_anim(self, tree: ttk.Treeview) -> None:
        if getattr(tree, "_tree_anim_bound", False): return
        tree._tree_anim_bound = True  # type: ignore[attr-defined]
        def on_motion(e, t=tree):
            try:
                row = t.identify_row(e.y)
                prev = getattr(t, "_hover_row", "")
                if row == prev: return
                if prev and t.exists(prev) and prev not in t.selection():
                    t.item(prev, tags=tuple(tag for tag in t.item(prev, "tags") if tag != "hover"))
                if row and row not in t.selection():
                    t.item(row, tags=tuple(t.item(row, "tags")) + ("hover",))
                t._hover_row = row  # type: ignore[attr-defined]
                c = self.colors
                t.tag_configure("hover", background=self._blend(c["surface"], c["accent_soft"], 0.35))
            except Exception: pass
        def on_leave(_e=None, t=tree):
            try:
                prev = getattr(t, "_hover_row", "")
                if prev and t.exists(prev) and prev not in t.selection():
                    t.item(prev, tags=tuple(tag for tag in t.item(prev, "tags") if tag != "hover"))
                t._hover_row = ""  # type: ignore[attr-defined]
            except Exception: pass
        tree.bind("<Motion>", on_motion, add="+")
        tree.bind("<Leave>", on_leave, add="+")
        tree.bind("<<TreeviewSelect>>", lambda _e, t=tree: self._on_tree_select(t), add="+")

    def _bind_button_anim(self, btn: ttk.Button) -> None:
        if getattr(btn, "_anim_bound", False): return
        btn._anim_bound = True  # type: ignore[attr-defined]
        self._btn_id += 1
        bid = f"btn{self._btn_id}"
        base_style = str(btn.cget("style") or "TButton")
        dyn_style = f"{bid}.{base_style}"
        btn.configure(style=dyn_style)
        self._btn_anims[bid] = {"btn": btn, "base": base_style, "t": 0.0, "target": 0.0, "job": None, "press": 0.0}
        btn.bind("<Enter>", lambda _e, b=bid: self._btn_set_target(b, 1.0), add="+")
        btn.bind("<Leave>", lambda _e, b=bid: self._btn_set_target(b, 0.0), add="+")
        btn.bind("<ButtonPress-1>", lambda _e, b=bid: self._btn_set_press(b, 1.0), add="+")
        btn.bind("<ButtonRelease-1>", lambda _e, b=bid: self._btn_set_press(b, 0.0), add="+")
        self._btn_apply_style(bid)

    def _btn_set_target(self, bid: str, target: float) -> None:
        st = self._btn_anims.get(bid)
        if not st: return
        st["target"] = target; self._btn_animate(bid)

    def _btn_set_press(self, bid: str, press: float) -> None:
        st = self._btn_anims.get(bid)
        if not st: return
        st["press"] = press; self._btn_animate(bid)

    def _btn_animate(self, bid: str) -> None:
        st = self._btn_anims.get(bid)
        if not st: return
        if st["job"]:
            try: self.after_cancel(st["job"])
            except Exception: pass
            st["job"] = None
        def tick():
            st2 = self._btn_anims.get(bid)
            if not st2: return
            btn = st2["btn"]
            try:
                if not btn.winfo_exists(): self._btn_anims.pop(bid, None); return
            except Exception: self._btn_anims.pop(bid, None); return
            cur, tgt = float(st2["t"]), float(st2["target"])
            if abs(tgt - cur) < 0.03:
                st2["t"] = tgt; self._btn_apply_style(bid); st2["job"] = None; return
            st2["t"] = cur + (tgt - cur) * 0.28
            self._btn_apply_style(bid)
            st2["job"] = self.after(16, tick)
        tick()

    def _btn_apply_style(self, bid: str) -> None:
        st = self._btn_anims.get(bid)
        if not st: return
        c = self.colors; base = st["base"]; t = float(st["t"]); press = float(st["press"])
        if "Accent" in base:
            bg0, fg0, bg1 = c["accent"], "#ffffff", c["accent2"]
        elif "Danger" in base:
            bg0, fg0, bg1 = c["danger_bg"], c["danger"], c["danger"]
            fg0 = self._blend(c["danger"], "#ffffff", t * 0.15)
        elif "NavActive" in base:
            bg0, fg0, bg1 = c["accent_soft"], c["fg"], self._blend(c["accent_soft"], c["accent"], 0.25)
        elif "Nav" in base:
            bg0, fg0, bg1 = c["bg2"], self._blend(c["muted"], c["fg"], t), c["surface2"]
        elif "Ghost" in base:
            bg0, fg0, bg1 = c["surface"], c["muted"], c["surface2"]
            fg0 = self._blend(c["muted"], c["fg"], t)
        else:
            bg0, fg0, bg1 = c["surface2"], c["fg"], c["surface3"]
        bg = self._blend(bg0, bg1, t)
        if press > 0.5:
            bg = self._blend(bg, c.get("accent_soft", bg1), 0.25)
        dyn = f"{bid}.{base}"
        try:
            self.style.configure(dyn, background=bg, foreground=fg0)
            self.style.map(dyn, background=[("active", bg), ("pressed", bg)])
        except Exception: pass

    def _bind_focus_anim(self, w: tk.Widget) -> None:
        if getattr(w, "_focus_anim_bound", False): return
        w._focus_anim_bound = True  # type: ignore[attr-defined]

    def _refresh_button_animations(self) -> None:
        for bid in list(self._btn_anims.keys()):
            st = self._btn_anims.get(bid)
            if not st: continue
            try:
                if not st["btn"].winfo_exists():
                    self._btn_anims.pop(bid, None); continue
            except Exception:
                self._btn_anims.pop(bid, None); continue
            self._btn_apply_style(bid)

    # --------------------------- layout ---------------------------
    def _build_layout(self) -> None:
        self.root_grid = ttk.Frame(self, style="App.TFrame")
        self.root_grid.pack(fill="both", expand=True)
        self.sidebar = tk.Frame(self.root_grid, bg=self.colors["bg2"], width=230)
        self.sidebar.pack(side="left", fill="y")
        self.sidebar.pack_propagate(False)
        self.main_area = tk.Frame(self.root_grid, bg=self.colors["bg"])
        self.main_area.pack(side="left", fill="both", expand=True)
        self._build_sidebar()
        self._build_main()

    def _build_sidebar(self) -> None:
        c = self.colors
        self._side_pad = tk.Frame(self.sidebar, bg=c["bg2"])
        self._side_pad.pack(fill="both", expand=True, padx=14, pady=18)
        self._brand1 = tk.Label(self._side_pad, text="PC Control", bg=c["bg2"], fg=c["fg"], font=("Segoe UI Semibold", 20), anchor="w")
        self._brand1.pack(fill="x")
        self._brand2 = tk.Label(self._side_pad, text="Center", bg=c["bg2"], fg=c["accent"], font=("Segoe UI Semibold", 20), anchor="w")
        self._brand2.pack(fill="x", pady=(0, 2))
        self._brand_sub = tk.Label(self._side_pad, text="Системная панель управления", bg=c["bg2"], fg=c["muted"], font=("Segoe UI", 9), anchor="w")
        self._brand_sub.pack(fill="x", pady=(0, 24))
        self.nav_buttons: dict[str, ttk.Button] = {}
        nav_items = [
            ("dashboard", "  Обзор"), ("apps", "  Приложения"), ("processes", "  Процессы"),
            ("services", "  Службы"), ("startup", "  Автозагрузка"), ("tasks", "  Планировщик"),
            ("network", "  Сеть"), ("cleanup", "  Очистка"), ("settings", "  Настройки"), ("transfer", "  Перенос"),
        ]
        for key, label in nav_items:
            btn = ttk.Button(self._side_pad, text=label, style="Nav.TButton", command=lambda k=key: self.show_page(k))
            btn.pack(fill="x", pady=2)
            self.nav_buttons[key] = btn
        self._side_spacer = tk.Frame(self._side_pad, bg=c["bg2"])
        self._side_spacer.pack(fill="both", expand=True)
        self._side_info = tk.Frame(self._side_pad, bg=c["surface"], padx=12, pady=12)
        self._side_info.pack(fill="x", side="bottom")
        self.sidebar_status = tk.Label(self._side_info, text="Готово к работе", bg=c["surface"], fg=c["muted"], font=("Segoe UI", 9), wraplength=170, justify="left", anchor="w")
        self.sidebar_status.pack(fill="x")

    def _build_main(self) -> None:
        c = self.colors
        self.top_bar = tk.Frame(self.main_area, bg=c["bg"])
        top = self.top_bar
        top.pack(fill="x", padx=24, pady=(20, 8))
        self._title_wrap = tk.Frame(top, bg=c["bg"])
        self._title_wrap.pack(side="left", fill="x", expand=True)
        self.page_title = tk.Label(self._title_wrap, text="Обзор системы", bg=c["bg"], fg=c["fg"], font=("Segoe UI Semibold", 28), anchor="w")
        self.page_title.pack(fill="x")
        self.page_subtitle = tk.Label(self._title_wrap, text="Мониторинг ресурсов и состояние ПК", bg=c["bg"], fg=c["muted"], font=("Segoe UI", 10), anchor="w")
        self.page_subtitle.pack(fill="x", pady=(2, 0))

        controls = tk.Frame(top, bg=c["surface"], padx=10, pady=8)
        controls.pack(side="right")
        self.search_entry = ttk.Entry(controls, textvariable=self.search_var, width=22)
        self.search_entry.pack(side="left", padx=(0, 6))
        self._search_placeholder = "Поиск..."
        self.search_entry.insert(0, self._search_placeholder)
        self.search_entry.configure(foreground=c["muted"])
        self.search_entry.bind("<FocusIn>", self._search_focus_in)
        self.search_entry.bind("<FocusOut>", self._search_focus_out)
        self.search_entry.bind("<KeyRelease>", lambda _e: self._apply_filter_current_tab())
        ttk.Checkbutton(controls, text="Авто", variable=self.auto_refresh_var, command=self._on_auto_refresh_toggle).pack(side="left", padx=3)
        self.interval_combo = ttk.Combobox(controls, values=["2 с", "5 с", "10 с", "30 с"], width=4, textvariable=self.refresh_interval_var, state="readonly")
        self.interval_combo.pack(side="left", padx=3)
        self.interval_combo.bind("<<ComboboxSelected>>", lambda _e: self._schedule_auto_refresh())
        ttk.Checkbutton(controls, text="Тёмная", variable=self.dark_mode_var, command=self._on_theme_toggle).pack(side="left", padx=3)
        ttk.Button(controls, text="Детали", style="Ghost.TButton", command=self._toggle_details).pack(side="left", padx=3)
        ttk.Button(controls, text="Обновить", style="Accent.TButton", command=self.refresh_current_tab).pack(side="left", padx=(6, 0))

        self.status_bar = tk.Frame(self.main_area, bg=c["surface"], padx=14, pady=9)
        self.status_bar.pack(fill="x", padx=24, pady=(0, 10))
        self.status_dot = tk.Label(self.status_bar, text="●", bg=c["surface"], fg=c["ok"], font=("Segoe UI", 10))
        self.status_dot.pack(side="left")
        self.status_var = tk.StringVar(value="Готово")
        tk.Label(self.status_bar, textvariable=self.status_var, bg=c["surface"], fg=c["fg"], font=("Segoe UI", 10)).pack(side="left", padx=(8, 0))
        self.last_update_var = tk.StringVar(value="Обновление: —")
        tk.Label(self.status_bar, textvariable=self.last_update_var, bg=c["surface"], fg=c["muted"], font=("Segoe UI", 9)).pack(side="right")

        self.content_wrap = tk.Frame(self.main_area, bg=c["bg"])
        self.content_wrap.pack(fill="both", expand=True, padx=24, pady=(0, 20))
        self.content_paned = tk.PanedWindow(
            self.content_wrap,
            orient="horizontal",
            bg=c["border"],
            bd=0,
            sashwidth=7,
            sashrelief="flat",
            showhandle=False,
            opaqueresize=True,
        )
        self.content_paned.pack(fill="both", expand=True)
        self.pages = tk.Frame(self.content_paned, bg=c["bg"])
        self.content_paned.add(self.pages, stretch="always", minsize=520, sticky="nsew")
        self._details_added = False

        self.page_frames: dict[str, ttk.Frame] = {}
        for key in ("dashboard", "apps", "processes", "services", "startup", "tasks", "network", "cleanup", "settings", "transfer"):
            f = ttk.Frame(self.pages, style="App.TFrame")
            f.place(relx=0, rely=0, relwidth=1, relheight=1)
            self.page_frames[key] = f

        self.dashboard_frame = self.page_frames["dashboard"]
        self.apps_frame = self.page_frames["apps"]
        self.processes_frame = self.page_frames["processes"]
        self.services_frame = self.page_frames["services"]
        self.startup_frame = self.page_frames["startup"]
        self.tasks_frame = self.page_frames["tasks"]
        self.network_frame = self.page_frames["network"]
        self.cleanup_frame = self.page_frames["cleanup"]
        self.settings_frame = self.page_frames["settings"]
        self.transfer_frame = self.page_frames["transfer"]

        self._build_details_panel()
        self._build_dashboard(); self._build_apps(); self._build_processes(); self._build_services()
        self._build_startup(); self._build_tasks(); self._build_network(); self._build_cleanup()
        self._build_settings(); self._build_transfer()
        self.show_page("dashboard")

    def _build_details_panel(self) -> None:
        c = self.colors
        self.details_panel = tk.Frame(self.content_paned, bg=c["bg2"], width=330)
        self.details_panel.pack_propagate(False)
        pad = tk.Frame(self.details_panel, bg=c["bg2"], padx=14, pady=14)
        pad.pack(fill="both", expand=True)
        self._details_pad = pad
        head = tk.Frame(pad, bg=c["bg2"])
        head.pack(fill="x", pady=(0, 10))
        self._details_head = head
        self.details_title = tk.Label(head, text="Детали", bg=c["bg2"], fg=c["fg"], font=("Segoe UI Semibold", 14))
        self.details_title.pack(side="left")
        ttk.Button(head, text="×", width=3, style="Ghost.TButton", command=self._toggle_details).pack(side="right")
        self.details_actions = tk.Frame(pad, bg=c["bg2"])
        self.details_actions.pack(fill="x", pady=(0, 10))
        text_wrap = tk.Frame(pad, bg=c["bg2"])
        text_wrap.pack(fill="both", expand=True)
        self._details_text_wrap = text_wrap
        self.details_text = tk.Text(text_wrap, wrap="word", relief="flat", padx=12, pady=12, font=("Segoe UI", 10), height=20)
        details_scroll = ttk.Scrollbar(text_wrap, orient="vertical", command=self.details_text.yview)
        self.details_text.configure(yscrollcommand=details_scroll.set)
        self.details_text.pack(side="left", fill="both", expand=True)
        details_scroll.pack(side="right", fill="y")
        self._set_text(self.details_text, "Выберите элемент в таблице, чтобы увидеть детали и действия.")
        self.content_paned.add(self.details_panel, stretch="never", minsize=260, sticky="nsew")
        self._details_added = True
        self.after(80, self._init_details_sash)

    def _init_details_sash(self) -> None:
        try:
            width = self.content_paned.winfo_width()
            if width > 700:
                self.content_paned.sash_place(0, max(420, width - 350), 1)
        except Exception:
            pass

    def _ensure_details_visible(self) -> None:
        if not getattr(self, "_details_added", False):
            self._toggle_details()

    def _toggle_details(self) -> None:
        if getattr(self, "_details_added", False):
            try:
                self.content_paned.forget(self.details_panel)
            except Exception:
                pass
            self._details_added = False
        else:
            try:
                self.content_paned.add(self.details_panel, stretch="never", minsize=260, sticky="nsew")
            except Exception:
                pass
            self._details_added = True
            self.after(40, self._init_details_sash)

    # --------------------------- helpers / toasts ---------------------------
    def toast(self, message: str, kind: str = "info") -> None:
        c = self.colors
        bg = c["surface2"]
        fg = c["fg"]
        if kind == "error": bg, fg = c["danger_bg"], c["danger"]
        elif kind == "ok": bg, fg = self._blend(c["ok"], c["surface"], 0.75), c["ok"]
        elif kind == "warn": bg, fg = self._blend(c["warn"], c["surface"], 0.8), c["warn"]
        t = tk.Frame(self, bg=bg, padx=12, pady=8, highlightthickness=1, highlightbackground=c["border"])
        lbl = tk.Label(t, text=message, bg=bg, fg=fg, font=("Segoe UI", 10), wraplength=360, justify="left")
        lbl.pack()
        y = 20 + len(self._toasts) * 54
        t.place(relx=1.0, x=-24, y=y, anchor="ne")
        self._toasts.append(t)
        self.after(3200, lambda: self._dismiss_toast(t))

    def _dismiss_toast(self, t: tk.Frame) -> None:
        try:
            if t in self._toasts: self._toasts.remove(t)
            t.destroy()
        except Exception: pass
        # reposition
        for i, tt in enumerate(self._toasts):
            try: tt.place_configure(y=20 + i * 54)
            except Exception: pass

    def _search_focus_in(self, _e=None):
        if self.search_entry.get() == self._search_placeholder:
            self.search_entry.delete(0, "end")
            self.search_entry.configure(foreground=self.colors["fg"])

    def _search_focus_out(self, _e=None):
        if not self.search_entry.get().strip():
            self.search_entry.delete(0, "end")
            self.search_entry.insert(0, self._search_placeholder)
            self.search_entry.configure(foreground=self.colors["muted"])

    def _search_text(self) -> str:
        t = self.search_var.get().strip()
        return "" if t == self._search_placeholder else t

    def _on_theme_toggle(self):
        self._apply_theme()
        if self.search_entry.get() == self._search_placeholder:
            self.search_entry.configure(foreground=self.colors["muted"])
        else:
            self.search_entry.configure(foreground=self.colors["fg"])

    def show_page(self, key: str) -> None:
        self.current_page = key
        self._fade_switch_page(key)
        titles = {
            "dashboard": ("Обзор системы", "Мониторинг ресурсов и состояние ПК"),
            "apps": ("Приложения", "Активные окна и запущенные приложения"),
            "processes": ("Процессы", "Управление процессами и нагрузкой"),
            "services": ("Службы", "Управление службами Windows"),
            "startup": ("Автозагрузка", "Управление автозапуском программ"),
            "tasks": ("Планировщик задач", "Создание и управление задачами по расписанию"),
            "network": ("Сеть", "Сетевые подключения и диагностика"),
            "cleanup": ("Очистка", "Безопасная очистка системы"),
            "settings": ("Настройки и действия", "Быстрые системные настройки и питание"),
            "transfer": ("Перенос", "Экспорт данных и подготовка к переносу"),
        }
        title, sub = titles.get(key, (key, ""))
        self.page_title.configure(text=title)
        self.page_subtitle.configure(text=sub)
        for k, btn in self.nav_buttons.items():
            btn.configure(style="NavActive.TButton" if k == key else "Nav.TButton")
        self._apply_filter_current_tab()
        self._set_details_for_page()
        self.refresh_current_tab(silent=True)

    def _make_paned(self, parent, **pack_kw) -> tk.PanedWindow:
        """Horizontal splitter so cards/columns inside a page can be resized."""
        c = self.colors
        paned = tk.PanedWindow(
            parent,
            orient="horizontal",
            bg=c["border"],
            bd=0,
            sashwidth=7,
            sashrelief="flat",
            showhandle=False,
            opaqueresize=True,
        )
        paned.pack(**pack_kw)
        return paned

    def _card(self, parent, title: str, subtitle: str = "") -> tuple[ttk.Frame, ttk.Frame]:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        head = ttk.Frame(card, style="Card.TFrame")
        head.pack(fill="x", pady=(0, 10))
        ttk.Label(head, text=title, style="CardTitle.TLabel").pack(anchor="w")
        if subtitle:
            ttk.Label(head, text=subtitle, style="MutedSurface.TLabel").pack(anchor="w", pady=(2, 0))
        body = ttk.Frame(card, style="Card.TFrame")
        body.pack(fill="both", expand=True)
        return card, body

    def _kpi(self, parent, label: str, var: tk.StringVar, hint: str, bar: bool = False) -> ttk.Frame:
        card = ttk.Frame(parent, style="Card.TFrame", padding=16)
        ttk.Label(card, text=label, style="KpiLabel.TLabel").pack(anchor="w")
        ttk.Label(card, textvariable=var, style="KpiValue.TLabel").pack(anchor="w", pady=(4, 2))
        if bar:
            pb = ttk.Progressbar(card, maximum=100, value=0, style="Horizontal.TProgressbar")
            pb.pack(fill="x", pady=(4, 8))
            card.progress = pb  # type: ignore[attr-defined]
        ttk.Label(card, text=hint, style="MutedSurface.TLabel").pack(anchor="w")
        return card

    def _make_tree(self, parent: tk.Widget, columns: list[str]) -> ttk.Treeview:
        wrap = ttk.Frame(parent, style="Card.TFrame")
        wrap.pack(fill="both", expand=True)
        tree = ttk.Treeview(wrap, columns=columns, show="headings", selectmode="browse")
        vsb = ttk.Scrollbar(wrap, orient="vertical", command=tree.yview)
        hsb = ttk.Scrollbar(wrap, orient="horizontal", command=tree.xview)
        tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        tree.grid(row=0, column=0, sticky="nsew")
        vsb.grid(row=0, column=1, sticky="ns")
        hsb.grid(row=1, column=0, sticky="ew")
        wrap.grid_rowconfigure(0, weight=1)
        wrap.grid_columnconfigure(0, weight=1)
        for col in columns:
            tree.heading(col, text=col)
            tree.column(col, width=150, minwidth=60, stretch=True, anchor="w")
        return tree

    # --------------------------- pages ---------------------------
    def _build_dashboard(self) -> None:
        kpis = ttk.Frame(self.dashboard_frame, style="App.TFrame")
        kpis.pack(fill="x", pady=(0, 12))
        self.kpi_vars = {k: tk.StringVar(value="—") for k in ("ram", "cpu", "proc", "boot")}
        self.ram_card = self._kpi(kpis, "Память", self.kpi_vars["ram"], "Использование RAM", bar=True)
        self.ram_card.pack(side="left", fill="x", expand=True, padx=(0, 10))
        self.cpu_card = self._kpi(kpis, "Процессор", self.kpi_vars["cpu"], "Загрузка CPU", bar=True)
        self.cpu_card.pack(side="left", fill="x", expand=True, padx=10)
        self._kpi(kpis, "Процессы", self.kpi_vars["proc"], "Активных процессов").pack(side="left", fill="x", expand=True, padx=10)
        self._kpi(kpis, "Запуск системы", self.kpi_vars["boot"], "Последняя загрузка").pack(side="left", fill="x", expand=True, padx=(10, 0))

        mid = self._make_paned(self.dashboard_frame, fill="both", expand=True)
        left, left_body = self._card(mid, "Сведения о системе", "Основные параметры этого ПК")
        mid.add(left, stretch="always", minsize=280, sticky="nsew")
        self.overview_text = tk.Text(left_body, wrap="word", relief="flat", padx=14, pady=14, font=("Segoe UI", 10), height=12)
        self.overview_text.pack(fill="both", expand=True)
        self.overview_text.configure(state="disabled")

        right, right_body = self._card(mid, "Быстрые действия", "Частые операции")
        mid.add(right, stretch="always", minsize=240, sticky="nsew")
        for text, cmd, st in [
            ("Обновить обзор", self.refresh_dashboard, "Accent.TButton"),
            ("Диспетчер задач", lambda: start_process("taskmgr"), "TButton"),
            ("Проводник", lambda: start_process("explorer"), "TButton"),
            ("Терминал", lambda: start_process("cmd"), "TButton"),
            ("Параметры Windows", lambda: self._run_action(open_settings, ""), "TButton"),
        ]:
            ttk.Button(right_body, text=text, command=cmd, style=st).pack(fill="x", pady=5)

        bottom, bbody = self._card(self.dashboard_frame, "Диски", "Локальные накопители")
        bottom.pack(fill="both", expand=True, pady=(12, 0))
        self.disks_tree = self._make_tree(bbody, ["Диск", "Имя", "Размер ГБ", "Свободно ГБ"])

    def _build_apps(self) -> None:
        bar = ttk.Frame(self.apps_frame, style="App.TFrame")
        bar.pack(fill="x", pady=(0, 10))
        ttk.Button(bar, text="Обновить", style="Accent.TButton", command=self.refresh_windows).pack(side="left")
        ttk.Button(bar, text="Завершить окно", style="Danger.TButton", command=self.kill_selected_window).pack(side="left", padx=8)
        ttk.Label(bar, text="Выберите окно для деталей и действий", style="Muted.TLabel").pack(side="left", padx=8)
        card, body = self._card(self.apps_frame, "Активные окна", "Окна приложений, видимые в системе")
        card.pack(fill="both", expand=True)
        self.windows_tree = self._make_tree(body, ["PID", "Процесс", "Окно", "Память МБ"])
        self.windows_tree.column("PID", width=90, anchor="center")
        self.windows_tree.column("Память МБ", width=110, anchor="e")
        self.windows_tree.bind("<Double-1>", lambda _e: self.kill_selected_window())

    def _build_processes(self) -> None:
        bar = ttk.Frame(self.processes_frame, style="App.TFrame")
        bar.pack(fill="x", pady=(0, 10))
        ttk.Button(bar, text="Обновить", style="Accent.TButton", command=self.refresh_processes).pack(side="left")
        ttk.Button(bar, text="Завершить", style="Danger.TButton", command=self.kill_selected_process).pack(side="left", padx=8)
        ttk.Button(bar, text="Завершить дерево", style="Danger.TButton", command=self.kill_selected_process_tree).pack(side="left")
        ttk.Label(bar, text="Запустить:", style="Muted.TLabel").pack(side="left", padx=(14, 6))
        self.run_entry = ttk.Entry(bar, width=28)
        self.run_entry.pack(side="left", fill="x", expand=True)
        self.run_entry.insert(0, "notepad.exe")
        ttk.Button(bar, text="Старт", style="Accent.TButton", command=self.run_command).pack(side="left", padx=8)
        card, body = self._card(self.processes_frame, "Процессы", "Список процессов. Выберите для деталей справа")
        card.pack(fill="both", expand=True)
        self.process_tree = self._make_tree(body, ["PID", "Имя", "CPU", "Память МБ", "Путь"])
        for col, w, a in [("PID", 90, "center"), ("CPU", 90, "e"), ("Память МБ", 110, "e"), ("Путь", 420, "w")]:
            self.process_tree.column(col, width=w, anchor=a)
        self.process_tree.bind("<Double-1>", lambda _e: self.kill_selected_process())

    def _build_services(self) -> None:
        bar = ttk.Frame(self.services_frame, style="App.TFrame")
        bar.pack(fill="x", pady=(0, 10))
        ttk.Button(bar, text="Обновить", style="Accent.TButton", command=self.refresh_services).pack(side="left")
        ttk.Button(bar, text="Старт", command=lambda: self.service_action("start")).pack(side="left", padx=8)
        ttk.Button(bar, text="Стоп", command=lambda: self.service_action("stop")).pack(side="left")
        ttk.Button(bar, text="Перезапуск", command=lambda: self.service_action("restart")).pack(side="left", padx=8)
        ttk.Label(bar, text="Тип запуска:", style="Muted.TLabel").pack(side="left", padx=(12, 6))
        self.svc_startup_var = tk.StringVar(value="Авто")
        ttk.Combobox(bar, textvariable=self.svc_startup_var, values=["Авто", "Вручную", "Отключена"], width=12, state="readonly").pack(side="left")
        ttk.Button(bar, text="Применить", style="Accent.TButton", command=self.apply_service_startup).pack(side="left", padx=8)
        card, body = self._card(self.services_frame, "Службы Windows", "Выберите службу для деталей и изменения типа запуска")
        card.pack(fill="both", expand=True)
        self.services_tree = self._make_tree(body, ["Имя", "Отображаемое имя", "Статус", "Тип запуска"])
        self.services_tree.column("Имя", width=220)
        self.services_tree.column("Статус", width=120, anchor="center")
        self.services_tree.column("Тип запуска", width=140, anchor="center")

    def _build_startup(self) -> None:
        form, fbody = self._card(self.startup_frame, "Добавить в автозагрузку", "Удобное добавление: имя, команда или выбор файла через Обзор")
        form.pack(fill="x", pady=(0, 12))
        row = ttk.Frame(fbody, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Label(row, text="Имя", style="MutedSurface.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(row, text="Команда/путь", style="MutedSurface.TLabel").grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(row, text="Область", style="MutedSurface.TLabel").grid(row=0, column=3, sticky="w")
        self.startup_name_var = tk.StringVar()
        self.startup_cmd_var = tk.StringVar()
        self.startup_scope_var = tk.StringVar(value="Пользователь")
        ttk.Entry(row, textvariable=self.startup_name_var, width=22).grid(row=1, column=0, sticky="ew", pady=(4, 0))
        ttk.Entry(row, textvariable=self.startup_cmd_var).grid(row=1, column=1, sticky="ew", padx=8, pady=(4, 0))
        ttk.Button(row, text="Обзор...", command=self.browse_startup_command).grid(row=1, column=2, padx=(0, 8), pady=(4, 0))
        ttk.Combobox(row, textvariable=self.startup_scope_var, values=["Пользователь", "Все пользователи"], width=16, state="readonly").grid(row=1, column=3, sticky="ew", pady=(4, 0))
        row.grid_columnconfigure(1, weight=1)
        actions = ttk.Frame(fbody, style="Card.TFrame")
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="Добавить", style="Accent.TButton", command=self.add_startup_item).pack(side="left")
        ttk.Button(actions, text="Удалить выбранное", style="Danger.TButton", command=self.remove_startup_item).pack(side="left", padx=8)
        ttk.Button(actions, text="Обновить", command=self.refresh_startup).pack(side="left")
        ttk.Label(actions, text="Для 'Все пользователи' могут понадобиться права администратора", style="MutedSurface.TLabel").pack(side="left", padx=12)

        card, body = self._card(self.startup_frame, "Элементы автозагрузки", "Run-ключи реестра и папка Startup")
        card.pack(fill="both", expand=True)
        self.startup_tree = self._make_tree(body, ["Имя", "Команда", "Источник", "Тип"])
        self.startup_tree.column("Имя", width=220)
        self.startup_tree.column("Команда", width=420)
        self.startup_tree.column("Источник", width=260)
        self.startup_tree.column("Тип", width=90, anchor="center")

    def _build_tasks(self) -> None:
        form, fbody = self._card(self.tasks_frame, "Создать задачу по дате и времени", "Простой запуск программы в указанное время; ошибки пишутся в лог")
        form.pack(fill="x", pady=(0, 12))
        row = ttk.Frame(fbody, style="Card.TFrame")
        row.pack(fill="x")
        ttk.Label(row, text="Имя задачи", style="MutedSurface.TLabel").grid(row=0, column=0, sticky="w")
        ttk.Label(row, text="Программа/команда", style="MutedSurface.TLabel").grid(row=0, column=1, sticky="w", padx=8)
        ttk.Label(row, text="Дата", style="MutedSurface.TLabel").grid(row=0, column=3, sticky="w")
        ttk.Label(row, text="Время", style="MutedSurface.TLabel").grid(row=0, column=4, sticky="w", padx=8)
        self.task_name_var = tk.StringVar(value="MyTask")
        self.task_cmd_var = tk.StringVar()
        now = datetime.now() + timedelta(minutes=5)
        self.task_date_var = tk.StringVar(value=now.strftime("%Y-%m-%d"))
        self.task_time_var = tk.StringVar(value=now.strftime("%H:%M"))
        ttk.Entry(row, textvariable=self.task_name_var, width=20).grid(row=1, column=0, sticky="ew", pady=(4, 0))
        ttk.Entry(row, textvariable=self.task_cmd_var).grid(row=1, column=1, sticky="ew", padx=8, pady=(4, 0))
        ttk.Button(row, text="Обзор...", command=self.browse_task_command).grid(row=1, column=2, padx=(0, 8), pady=(4, 0))
        ttk.Entry(row, textvariable=self.task_date_var, width=12).grid(row=1, column=3, sticky="ew", pady=(4, 0))
        ttk.Entry(row, textvariable=self.task_time_var, width=8).grid(row=1, column=4, sticky="ew", padx=8, pady=(4, 0))
        row.grid_columnconfigure(1, weight=1)
        actions = ttk.Frame(fbody, style="Card.TFrame")
        actions.pack(fill="x", pady=(10, 0))
        ttk.Button(actions, text="Создать задачу", style="Accent.TButton", command=self.create_task_item).pack(side="left")
        ttk.Button(actions, text="Запустить сейчас", command=self.run_task_now).pack(side="left", padx=8)
        ttk.Button(actions, text="Вкл/Выкл", command=self.toggle_task_enabled).pack(side="left")
        ttk.Button(actions, text="Удалить", style="Danger.TButton", command=self.delete_task_item).pack(side="left", padx=8)
        ttk.Button(actions, text="Обновить", command=self.refresh_tasks).pack(side="left")
        ttk.Label(actions, text="Формат: YYYY-MM-DD и HH:MM", style="MutedSurface.TLabel").pack(side="left", padx=12)

        card, body = self._card(self.tasks_frame, "Задачи", "Выберите задачу для деталей; в лог пишутся ошибки создания/запуска")
        card.pack(fill="both", expand=True)
        self.tasks_tree = self._make_tree(body, ["Имя", "Путь", "Состояние", "Последний запуск", "Следующий запуск", "Код"])
        self.tasks_tree.column("Имя", width=220)
        self.tasks_tree.column("Путь", width=120)
        self.tasks_tree.column("Состояние", width=100, anchor="center")
        self.tasks_tree.column("Последний запуск", width=150)
        self.tasks_tree.column("Следующий запуск", width=150)
        self.tasks_tree.column("Код", width=90, anchor="center")

    def _build_network(self) -> None:
        top = self._make_paned(self.network_frame, fill="both", expand=True)
        left, lbody = self._card(top, "Активные подключения", "TCP-подключения и связанные процессы")
        top.add(left, stretch="always", minsize=360, sticky="nsew")
        bar = ttk.Frame(lbody, style="Card.TFrame")
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="Обновить", style="Accent.TButton", command=self.refresh_network_connections).pack(side="left")
        self.netconn_tree = self._make_tree(lbody, ["Локальный", "Удалённый", "Состояние", "PID", "Процесс"])
        self.netconn_tree.column("Локальный", width=170)
        self.netconn_tree.column("Удалённый", width=170)
        self.netconn_tree.column("Состояние", width=110, anchor="center")
        self.netconn_tree.column("PID", width=80, anchor="center")

        right = ttk.Frame(top, style="App.TFrame")
        top.add(right, stretch="always", minsize=300, sticky="nsew")
        diag, dbody = self._card(right, "Диагностика", "ipconfig, ping, адаптеры")
        diag.pack(fill="both", expand=True)
        pbar = ttk.Frame(dbody, style="Card.TFrame")
        pbar.pack(fill="x", pady=(0, 8))
        self.ping_var = tk.StringVar(value="8.8.8.8")
        ttk.Entry(pbar, textvariable=self.ping_var, width=20).pack(side="left")
        ttk.Button(pbar, text="Ping", style="Accent.TButton", command=self.run_ping).pack(side="left", padx=8)
        ttk.Button(pbar, text="Сетевой отчёт", command=self.refresh_network).pack(side="left")
        self.network_text = tk.Text(dbody, wrap="none", relief="flat", padx=12, pady=12, font=("Cascadia Mono", 10))
        self.network_text.pack(fill="both", expand=True)
        self.network_text.configure(state="disabled")

    def _build_cleanup(self) -> None:
        top = self._make_paned(self.cleanup_frame, fill="x", pady=(0, 12))
        c1, b1 = self._card(top, "Очистка временных файлов", "TEMP и Windows Temp (только безопасные файлы, которые можно удалить)")
        top.add(c1, stretch="always", minsize=300, sticky="nsew")
        ttk.Label(b1, text="Удаляет файлы из %TEMP% и C:\\Windows\\Temp. Занятые файлы пропускаются.", style="MutedSurface.TLabel", wraplength=360, justify="left").pack(anchor="w")
        ttk.Button(b1, text="Очистить TEMP", style="Accent.TButton", command=self.cleanup_temp).pack(anchor="w", pady=(12, 0))

        c2, b2 = self._card(top, "Корзина и DNS", "Быстрые действия обслуживания")
        top.add(c2, stretch="always", minsize=300, sticky="nsew")
        ttk.Button(b2, text="Очистить корзину", style="Danger.TButton", command=self.cleanup_recycle_bin).pack(fill="x", pady=4)
        ttk.Button(b2, text="Сбросить DNS (flushdns)", command=self.cleanup_dns).pack(fill="x", pady=4)
        ttk.Label(b2, text="Очистка корзины необратима. Подтверждение запрашивается.", style="MutedSurface.TLabel", wraplength=360, justify="left").pack(anchor="w", pady=(8, 0))

        logc, logb = self._card(self.cleanup_frame, "Лог действий", "Ошибки планировщика и действия обслуживания")
        logc.pack(fill="both", expand=True)
        bar = ttk.Frame(logb, style="Card.TFrame")
        bar.pack(fill="x", pady=(0, 8))
        ttk.Button(bar, text="Лог действий", style="Accent.TButton", command=self.refresh_log).pack(side="left")
        ttk.Button(bar, text="Технический лог", command=self.show_debug_log).pack(side="left", padx=8)
        ttk.Button(bar, text="Лог падений", command=self.show_crash_log).pack(side="left")
        ttk.Button(bar, text="Открыть файл", command=self.open_current_log_file).pack(side="left", padx=8)
        ttk.Button(bar, text="Открыть папку", command=self.open_project_folder).pack(side="left")
        self._current_log_kind = "app"
        self.log_path_label = ttk.Label(logb, text="", style="MutedSurface.TLabel", wraplength=980, justify="left")
        self.log_path_label.pack(anchor="w", pady=(0, 6))
        self.cleanup_log_text = tk.Text(logb, wrap="none", relief="flat", padx=12, pady=12, font=("Cascadia Mono", 10))
        self.cleanup_log_text.pack(fill="both", expand=True)
        self.cleanup_log_text.configure(state="disabled")
        self.refresh_log()

    def _build_settings(self) -> None:
        wrap = self._make_paned(self.settings_frame, fill="both", expand=True)
        left, lbody = self._card(wrap, "Разделы Windows", "Быстрый переход в параметры системы")
        wrap.add(left, stretch="always", minsize=280, sticky="nsew")
        for label, page in [("Система",""),("Дисплей","display"),("Звук","sound"),("Уведомления","notifications"),("Сеть и интернет","network"),("Приложения","appsfeatures"),("Автозагрузка","startupapps"),("Хранилище","storagesense"),("Обновление Windows","windowsupdate"),("Конфиденциальность","privacy")]:
            ttk.Button(lbody, text=label, command=lambda p=page: self._run_action(open_settings, p)).pack(fill="x", pady=3)
        right = ttk.Frame(wrap, style="App.TFrame")
        wrap.add(right, stretch="always", minsize=320, sticky="nsew")
        actions, abody = self._card(right, "Питание и действия", "Осторожно: некоторые действия необратимы")
        actions.pack(fill="x")
        for text, action, st in [("Блокировать","lock","TButton"),("Сон","sleep","TButton"),("Перезагрузка","restart","Danger.TButton"),("Выключение","shutdown","Danger.TButton")]:
            ttk.Button(abody, text=text, style=st, command=lambda a=action: self.confirm_quick_action(a)).pack(fill="x", pady=4)
        info, ibody = self._card(right, "Состояние", "Права и служебная информация")
        info.pack(fill="both", expand=True, pady=(12, 0))
        admin = "Да" if is_admin() else "Нет"
        paths = (
            f"Запущено от администратора: {admin}\n\n"
            f"Лог действий:\n{get_app_log_path(self.project_dir)}\n\n"
            f"Технический лог PowerShell:\n{get_debug_log_path(self.project_dir)}\n\n"
            f"Лог падений:\n{get_crash_log_path(self.project_dir)}"
        )
        ttk.Label(ibody, text=paths, style="MutedSurface.TLabel", justify="left", wraplength=420).pack(anchor="w")
        row = ttk.Frame(ibody, style="Card.TFrame")
        row.pack(anchor="w", pady=(10, 0))
        ttk.Button(row, text="Лог действий", command=lambda: self._open_path(get_app_log_path(self.project_dir))).pack(side="left")
        ttk.Button(row, text="Технический", command=lambda: self._open_path(get_debug_log_path(self.project_dir))).pack(side="left", padx=6)
        ttk.Button(row, text="Падений", command=lambda: self._open_path(get_crash_log_path(self.project_dir))).pack(side="left")

    def _build_transfer(self) -> None:
        top, tbody = self._card(self.transfer_frame, "Перенос на другой ПК", "Подготовка к сборке и экспорту")
        top.pack(fill="x", pady=(0, 12))
        ttk.Label(tbody, text="После тестов можно собрать один EXE через build_onefile.cmd (PyInstaller).", style="MutedSurface.TLabel", wraplength=900, justify="left").pack(anchor="w")
        bar = ttk.Frame(tbody, style="Card.TFrame")
        bar.pack(fill="x", pady=(12, 0))
        ttk.Button(bar, text="Экспорт снимка системы", style="Accent.TButton", command=self.export_snapshot_ui).pack(side="left")
        ttk.Button(bar, text="Показать состав проекта", command=self.refresh_transfer_info).pack(side="left", padx=8)
        ttk.Button(bar, text="Открыть папку проекта", command=self.open_project_folder).pack(side="left")
        bottom, bbody = self._card(self.transfer_frame, "Детали", "Информация о проекте и переносе")
        bottom.pack(fill="both", expand=True)
        self.transfer_text = tk.Text(bbody, wrap="word", relief="flat", padx=14, pady=14, font=("Segoe UI", 10))
        self.transfer_text.pack(fill="both", expand=True)
        self._set_text(self.transfer_text, "Нажмите 'Показать состав проекта' или 'Экспорт снимка системы'.")

    # --------------------------- details ---------------------------
    def _set_details(self, title: str, text: str, actions: list[tuple[str, callable, str]] | None = None) -> None:
        self.details_title.configure(text=title)
        for w in self.details_actions.winfo_children():
            w.destroy()
        for label, cmd, style in (actions or []):
            ttk.Button(self.details_actions, text=label, command=cmd, style=style).pack(fill="x", pady=3)
        self._set_text(self.details_text, text)
        self._ensure_details_visible()

    def _set_details_for_page(self) -> None:
        msg = {
            "processes": "Выберите процесс, чтобы увидеть детали, путь, команду запуска и действия.",
            "services": "Выберите службу, чтобы увидеть описание, тип запуска и действия.",
            "startup": "Выберите элемент автозагрузки для деталей и удаления.",
            "tasks": "Выберите задачу для деталей, запуска/отключения и проверки кода результата.",
            "network": "Выберите подключение или запустите ping/отчёт для диагностики.",
            "cleanup": "Здесь отображаются результаты очистки и лог действий.",
        }.get(self.current_page, "Выберите элемент в таблице, чтобы увидеть детали и действия.")
        self._set_details("Детали", msg)

    def _on_tree_select(self, tree: ttk.Treeview) -> None:
        try:
            sel = tree.selection()
            if not sel:
                return
            values = tree.item(sel[0], "values")
            if not values:
                return
        except Exception:
            return
        # Auto-refresh rebuilds tables every couple of seconds and restores the
        # selection, which re-fires <<TreeviewSelect>>. Do not reload details for
        # the row that is already shown, otherwise the panel resets constantly.
        key = (str(tree), str(sel[0]))
        if key == self._detail_key:
            return
        self._detail_key = key
        self._detail_error = False
        if tree is getattr(self, "process_tree", None):
            self._show_process_details(values)
        elif tree is getattr(self, "services_tree", None):
            self._show_service_details(values)
        elif tree is getattr(self, "startup_tree", None):
            self._show_startup_details(values)
        elif tree is getattr(self, "tasks_tree", None):
            self._show_task_details(values)
        elif tree is getattr(self, "windows_tree", None):
            pid, name, title, mem = (list(values) + ["", "", "", ""])[:4]
            self._set_details("Окно", f"PID: {pid}\nПроцесс: {name}\nОкно: {title}\nПамять: {mem} MB", [
                ("Завершить", self.kill_selected_window, "Danger.TButton"),
                ("Детали процесса", lambda p=pid: self._show_process_details_by_pid(p), "Accent.TButton"),
            ])
        elif tree is getattr(self, "netconn_tree", None):
            loc, rem, state, pid, proc = (list(values) + [""]*5)[:5]
            self._set_details("Подключение", f"Локальный: {loc}\nУдалённый: {rem}\nСостояние: {state}\nPID: {pid}\nПроцесс: {proc}", [
                ("Копировать удалённый адрес", lambda v=rem: self._copy_text(v), "Ghost.TButton"),
            ])

    def _show_process_details(self, values) -> None:
        pid = values[0]
        self._show_process_details_by_pid(pid)

    def _show_process_details_by_pid(self, pid) -> None:
        try: pid_i = int(pid)
        except Exception: return
        token = ("proc", str(pid_i))
        self._detail_pending = token
        self._set_details("Процесс", f"Загрузка деталей PID {pid_i}...")
        self._run_detail_bg("proc_details", token, get_process_details, pid_i)

    def _show_service_details(self, values) -> None:
        name = str(values[0])
        token = ("svc", name)
        self._detail_pending = token
        self._set_details("Служба", f"Загрузка деталей {name}...")
        self._run_detail_bg("svc_details", token, get_service_details, name)

    def _show_startup_details(self, values) -> None:
        name, cmd, src, typ = (list(values) + ["", "", "", ""])[:4]
        self._set_details("Автозагрузка", f"Имя: {name}\nКоманда: {cmd}\nИсточник: {src}\nТип: {typ}", [
            ("Удалить", self.remove_startup_item, "Danger.TButton"),
            ("Копировать команду", lambda v=cmd: self._copy_text(v), "Ghost.TButton"),
        ])

    def _show_task_details(self, values) -> None:
        full = self._task_full(values)
        token = ("task", full)
        self._detail_pending = token
        self._set_details("Задача", f"Загрузка деталей {full}...")
        self._run_detail_bg("task_details", token, get_scheduled_task_info, full)

    @staticmethod
    def _task_full(values) -> str:
        vals = list(values or [])
        name = str(vals[0]) if len(vals) > 0 else ""
        path = str(vals[1]) if len(vals) > 1 else ""
        return f"{path}{name}" if path else name

    @staticmethod
    def _val(value) -> str:
        text = "" if value is None else str(value).strip()
        return text if text else "—"

    @staticmethod
    def _task_result_text(code) -> str:
        text = "" if code is None else str(code).strip()
        mapping = {
            "0": "0 (успешно)",
            "267008": "267008 (готово)",
            "267009": "267009 (выполняется)",
            "267010": "267010 (отключена)",
            "267011": "267011 (ещё не запускалась)",
            "267012": "267012 (нет следующих запусков)",
            "267013": "267013 (прервана)",
            "267014": "267014 (прервана пользователем)",
            "267015": "267015 (не запущена)",
            "2147942402": "0x80070002 (файл не найден)",
            "2147942405": "0x80070005 (нет доступа)",
        }
        return mapping.get(text, text or "—")

    def _copy_text(self, value: str) -> None:
        try:
            self.clipboard_clear()
            self.clipboard_append(str(value))
            self.toast("Скопировано в буфер обмена", "ok")
        except Exception as e:
            self.toast(f"Не удалось скопировать: {e}", "error")

    # --------------------------- actions ---------------------------
    def refresh_dashboard(self, silent: bool = False) -> None:
        self._run_bg("dashboard", get_system_overview, silent=silent, status="Обновляю обзор системы...")

    def refresh_windows(self, silent: bool = False) -> None:
        self._run_bg("windows", list_windows, silent=silent, status="Получаю активные окна...")

    def refresh_processes(self, silent: bool = False) -> None:
        self._run_bg("processes", list_processes, silent=silent, status="Получаю процессы...")

    def refresh_services(self, silent: bool = False) -> None:
        self._run_bg("services", list_services, silent=silent, status="Получаю службы...")

    def refresh_startup(self, silent: bool = False) -> None:
        self._run_bg("startup", list_startup_apps, silent=silent, status="Получаю автозагрузку...")

    def refresh_tasks(self, silent: bool = False) -> None:
        self._run_bg("tasks", list_scheduled_tasks, silent=silent, status="Получаю задачи планировщика...")

    def refresh_network(self) -> None:
        self._run_bg("network", get_network_info, status="Получаю сетевую информацию...")

    def refresh_network_connections(self, silent: bool = False) -> None:
        self._run_bg("netconn", get_network_connections, silent=silent, status="Получаю сетевые подключения...")

    # process/window actions
    def kill_selected_window(self) -> None:
        sel = self._selected_values(self.windows_tree)
        if not sel: return self.toast("Выберите окно", "warn")
        pid, name = int(sel[0]), str(sel[1])
        if not messagebox.askyesno("Подтверждение", f"Завершить процесс {name} (PID {pid})?"): return
        self._set_status(f"Завершаю {name} ({pid})...")
        self._run_bg("kill_window", kill_process, pid)

    def kill_selected_process(self) -> None:
        sel = self._selected_values(self.process_tree)
        if not sel: return self.toast("Выберите процесс", "warn")
        pid, name = int(sel[0]), str(sel[1])
        if not messagebox.askyesno("Подтверждение", f"Завершить процесс {name} (PID {pid})?"): return
        self._set_status(f"Завершаю {name} ({pid})...")
        self._run_bg("kill_process", kill_process, pid)

    def kill_selected_process_tree(self) -> None:
        sel = self._selected_values(self.process_tree)
        if not sel: return self.toast("Выберите процесс", "warn")
        pid, name = int(sel[0]), str(sel[1])
        if not messagebox.askyesno("Подтверждение", f"Завершить дерево процессов {name} (PID {pid})?\nБудут завершены дочерние процессы."): return
        self._set_status(f"Завершаю дерево {name} ({pid})...")
        self._run_bg("kill_tree", kill_process_tree, pid)

    def open_selected_process_location(self) -> None:
        sel = self._selected_values(self.process_tree)
        if not sel: return
        pid = int(sel[0])
        self._run_bg("open_proc_loc", open_process_location, pid)

    def run_command(self) -> None:
        cmd = self.run_entry.get().strip()
        if not cmd: return
        self._set_status(f"Запускаю: {cmd}")
        self._run_bg("start_process", start_process, cmd)

    # services
    def service_action(self, action: str) -> None:
        sel = self._selected_values(self.services_tree)
        if not sel: return self.toast("Выберите службу", "warn")
        name = str(sel[0])
        if not messagebox.askyesno("Подтверждение", f"Выполнить '{action}' для службы {name}?"): return
        self._set_status(f"Служба {name}: {action}...")
        self._run_bg("service_action", set_service, name, action)

    def apply_service_startup(self) -> None:
        sel = self._selected_values(self.services_tree)
        if not sel: return self.toast("Выберите службу", "warn")
        name = str(sel[0])
        mode_ui = self.svc_startup_var.get().strip()
        mapping = {"Авто": "auto", "Вручную": "manual", "Отключена": "disabled"}
        mode = mapping.get(mode_ui, "manual")
        if not messagebox.askyesno("Подтверждение", f"Изменить тип запуска {name} на '{mode_ui}'?"): return
        self._set_status(f"Меняю тип запуска {name}...")
        self._run_bg("svc_startup", set_service_startup, name, mode)

    # startup
    def browse_startup_command(self) -> None:
        path = filedialog.askopenfilename(title="Выберите программу для автозагрузки", filetypes=[("Программы", "*.exe;*.bat;*.cmd;*.ps1;*.lnk"), ("Все файлы", "*.*")])
        if not path: return
        self.startup_cmd_var.set(path)
        if not self.startup_name_var.get().strip():
            self.startup_name_var.set(Path(path).stem)

    def add_startup_item(self) -> None:
        name = self.startup_name_var.get().strip()
        cmd = self.startup_cmd_var.get().strip()
        scope = "user" if self.startup_scope_var.get() == "Пользователь" else "machine"
        if not name or not cmd:
            self.toast("Укажите имя и команду/путь", "warn"); return
        self._set_status(f"Добавляю в автозагрузку: {name}")
        self._run_bg("startup_add", add_startup_app, name, cmd, scope)

    def remove_startup_item(self) -> None:
        sel = self._selected_values(self.startup_tree)
        if not sel: return self.toast("Выберите элемент автозагрузки", "warn")
        name, _cmd, source = str(sel[0]), str(sel[1]), str(sel[2])
        if not messagebox.askyesno("Подтверждение", f"Удалить '{name}' из автозагрузки?"): return
        self._set_status(f"Удаляю из автозагрузки: {name}")
        self._run_bg("startup_remove", remove_startup_app, name, source)

    # tasks
    def browse_task_command(self) -> None:
        path = filedialog.askopenfilename(title="Выберите программу для задачи", filetypes=[("Программы", "*.exe;*.bat;*.cmd;*.ps1;*.py"), ("Все файлы", "*.*")])
        if not path: return
        self.task_cmd_var.set(path)
        if self.task_name_var.get().strip() in ("", "MyTask"):
            self.task_name_var.set(Path(path).stem)

    def create_task_item(self) -> None:
        name = self.task_name_var.get().strip()
        cmd = self.task_cmd_var.get().strip()
        ds = self.task_date_var.get().strip()
        ts = self.task_time_var.get().strip()
        if not name or not cmd:
            self.toast("Укажите имя задачи и команду", "warn"); return
        try:
            run_at = datetime.strptime(f"{ds} {ts}", "%Y-%m-%d %H:%M")
        except Exception:
            self.toast("Неверный формат даты/времени. Нужно YYYY-MM-DD и HH:MM", "error"); return
        if run_at <= datetime.now():
            self.toast("Время должно быть в будущем", "warn"); return
        self._set_status(f"Создаю задачу: {name}")
        self._run_bg("task_create", create_scheduled_task_once, name, cmd, run_at)

    def run_task_now(self) -> None:
        sel = self._selected_values(self.tasks_tree)
        if not sel: return self.toast("Выберите задачу", "warn")
        full = self._task_full(sel)
        self._set_status(f"Запускаю задачу: {full}")
        self._run_bg("task_run", run_scheduled_task_now, full)

    def toggle_task_enabled(self) -> None:
        sel = self._selected_values(self.tasks_tree)
        if not sel: return self.toast("Выберите задачу", "warn")
        full = self._task_full(sel); state = str(sel[2]).lower()
        enabled = "disabled" in state or "отключ" in state
        self._set_status(("Включаю" if enabled else "Отключаю") + f" задачу: {full}")
        self._run_bg("task_toggle", set_scheduled_task_enabled, full, enabled)

    def delete_task_item(self) -> None:
        sel = self._selected_values(self.tasks_tree)
        if not sel: return self.toast("Выберите задачу", "warn")
        full = self._task_full(sel)
        if not messagebox.askyesno("Подтверждение", f"Удалить задачу '{full}'?"): return
        self._set_status(f"Удаляю задачу: {full}")
        self._run_bg("task_delete", delete_scheduled_task, full)

    # cleanup / network / misc
    def cleanup_temp(self) -> None:
        if not messagebox.askyesno("Подтверждение", "Очистить временные файлы (%TEMP% и Windows\\Temp)?\nЗанятые файлы будут пропущены."): return
        self._set_status("Очищаю временные файлы...")
        self._run_bg("cleanup_temp", cleanup_temp_files)

    def cleanup_recycle_bin(self) -> None:
        if not messagebox.askyesno("Подтверждение", "Очистить корзину? Это действие необратимо."): return
        self._set_status("Очищаю корзину...")
        self._run_bg("cleanup_bin", empty_recycle_bin)

    def cleanup_dns(self) -> None:
        self._set_status("Сбрасываю DNS-кэш...")
        self._run_bg("cleanup_dns", flush_dns)

    def refresh_log(self) -> None:
        self._current_log_kind = "app"
        txt = read_app_log(self.project_dir, limit=250)
        self._set_text(self.cleanup_log_text, txt)
        self._update_log_path_label()
        self._set_details("Лог действий", txt[-4000:] if len(txt) > 4000 else txt)

    def show_debug_log(self) -> None:
        self._current_log_kind = "debug"
        txt = read_debug_log(self.project_dir, limit=400)
        self._set_text(self.cleanup_log_text, txt)
        self._update_log_path_label()
        self._set_status("Технический лог открыт на вкладке «Очистка»")

    def show_crash_log(self) -> None:
        self._current_log_kind = "crash"
        txt = read_crash_log(self.project_dir, limit=400)
        self._set_text(self.cleanup_log_text, txt)
        self._update_log_path_label()
        self._set_status("Лог падений открыт на вкладке «Очистка»")

    def _log_path(self, kind: str) -> Path:
        if kind == "debug":
            return get_debug_log_path(self.project_dir)
        if kind == "crash":
            return get_crash_log_path(self.project_dir)
        return get_app_log_path(self.project_dir)

    def _update_log_path_label(self) -> None:
        labels = {"app": "Лог действий", "debug": "Технический лог PowerShell", "crash": "Лог падений"}
        kind = getattr(self, "_current_log_kind", "app")
        path = self._log_path(kind)
        exists = "есть" if path.exists() else "файл ещё не создан"
        try:
            self.log_path_label.configure(text=f"{labels.get(kind, kind)}: {path} ({exists})")
        except Exception:
            pass

    def open_current_log_file(self) -> None:
        self._open_path(self._log_path(getattr(self, "_current_log_kind", "app")))

    def _open_path(self, path: Path) -> None:
        try:
            if not path.exists():
                self.toast(f"Файл ещё не создан: {path.name}", "warn")
                return
            os.startfile(str(path))  # type: ignore[attr-defined]
        except Exception as e:
            self.toast(f"Не удалось открыть файл: {e}", "error")

    def run_ping(self) -> None:
        host = self.ping_var.get().strip()
        if not host: return
        self._set_status(f"Ping {host}...")
        self._run_bg("ping", ping_host, host)

    def confirm_quick_action(self, action: str) -> None:
        labels = {"lock":"Заблокировать компьютер?","sleep":"Перевести компьютер в сон?","restart":"Перезагрузить компьютер? Сохраните данные.","shutdown":"Выключить компьютер? Сохраните данные."}
        if not messagebox.askyesno("Подтверждение", labels.get(action, action)): return
        self._set_status(f"Выполняю действие: {action}")
        self._run_bg("quick_action", quick_action, action)

    def export_snapshot_ui(self) -> None:
        default_name = f"pc_snapshot_{datetime.now().strftime('%Y%m%d_%H%M%S')}.json"
        path = filedialog.asksaveasfilename(title="Сохранить снимок системы", defaultextension=".json", initialfile=default_name, filetypes=[("JSON", "*.json"), ("All files", "*.*")])
        if not path: return
        self._set_status("Экспортирую снимок...")
        self._run_bg("export", export_snapshot, path)

    def refresh_transfer_info(self) -> None:
        info = get_project_transfer_info(self.project_dir)
        lines = [f"Папка проекта: {info['project_dir']}", f"Файлов: {info['file_count']}", f"Размер: {info['total_bytes']} байт", "", "Файлы:"]
        for f in info["files"]:
            lines.append(f" - {f['path']} ({f['size']} байт)")
        lines += ["", "Сборка EXE: build_onefile.cmd (после тестирования)."]
        self._set_text(self.transfer_text, "\n".join(lines))
        self._set_status("Информация о переносе обновлена.")

    def open_project_folder(self) -> None:
        try:
            os.startfile(str(self.project_dir))  # type: ignore[attr-defined]
        except Exception as e:
            self.toast(str(e), "error")

    # --------------------------- infra ---------------------------
    def _apply_filter_current_tab(self) -> None:
        q = self._search_text().lower()
        mapping = {
            "apps": self.windows_tree, "processes": self.process_tree, "services": self.services_tree,
            "startup": self.startup_tree, "tasks": self.tasks_tree, "network": self.netconn_tree,
        }
        tree = mapping.get(self.current_page)
        if not tree: return
        rows = self._table_data.get(str(tree), [])
        self._render_tree(tree, [r for r in rows if not q or any(q in str(c).lower() for c in r)])

    def _render_tree(self, tree: ttk.Treeview, rows: list[list[object]]) -> None:
        selection = tree.selection()
        selected_key = selection[0] if selection else None
        y = tree.yview()
        for item in tree.get_children():
            tree.delete(item)
        for row in rows:
            if tree is getattr(self, "tasks_tree", None) and len(row) > 1:
                iid = f"{row[1]}{row[0]}"
            else:
                iid = str(row[0]) if row else None
            try:
                tree.insert("", "end", iid=iid, values=row)
            except tk.TclError:
                tree.insert("", "end", values=row)
        if selected_key and tree.exists(selected_key):
            tree.selection_set(selected_key)
            tree.focus(selected_key)
        try: tree.yview_moveto(y[0])
        except Exception: pass

    def _fill_tree(self, tree: ttk.Treeview, rows: list[list[object]]) -> None:
        prev = self._table_data.get(str(tree))
        self._table_data[str(tree)] = rows
        mapping = {"apps": self.windows_tree, "processes": self.process_tree, "services": self.services_tree, "startup": self.startup_tree, "tasks": self.tasks_tree, "network": self.netconn_tree}
        if mapping.get(self.current_page) is tree:
            # If nothing changed, keep the tree untouched: this preserves the
            # selection and the details panel without any visible flicker.
            if prev == rows:
                return
            self._apply_filter_current_tab()
        else:
            self._render_tree(tree, rows)

    def _selected_values(self, tree: ttk.Treeview):
        sel = tree.selection()
        return tree.item(sel[0], "values") if sel else None

    def _set_text(self, widget: tk.Text, text: str) -> None:
        widget.configure(state="normal")
        widget.delete("1.0", "end")
        widget.insert("1.0", text)
        widget.configure(state="disabled")

    def _set_status(self, text: str, error: bool = False) -> None:
        self.status_var.set(text)
        c = self.colors
        color = c.get("danger", "#ef4444") if error else c.get("ok", "#34d399")
        try:
            self.status_dot.configure(fg=color)
            self.sidebar_status.configure(text=text, fg=color if error else c.get("muted"))
        except Exception: pass

    def _refresh_interval_ms(self) -> int:
        try: return max(2000, int(self.refresh_interval_var.get().split()[0]) * 1000)
        except Exception: return 5000

    def _on_auto_refresh_toggle(self) -> None:
        self._schedule_auto_refresh()
        if self.auto_refresh_var.get(): self.refresh_current_tab(silent=True)

    def _schedule_auto_refresh(self) -> None:
        if self._refresh_job is not None:
            try: self.after_cancel(self._refresh_job)
            except Exception: pass
            self._refresh_job = None
        if self.auto_refresh_var.get():
            self._refresh_job = self.after(self._refresh_interval_ms(), self._auto_refresh_tick)

    def _auto_refresh_tick(self) -> None:
        self._refresh_job = None
        if self.auto_refresh_var.get(): self.refresh_current_tab(silent=True)
        self._schedule_auto_refresh()

    def refresh_current_tab(self, silent: bool = False) -> None:
        fn = {
            "dashboard": self.refresh_dashboard, "apps": self.refresh_windows, "processes": self.refresh_processes,
            "services": self.refresh_services, "startup": self.refresh_startup, "tasks": self.refresh_tasks,
            "network": self.refresh_network_connections,
        }.get(self.current_page)
        if fn:
            try: fn(silent=silent)
            except TypeError: fn()
        else:
            self._apply_filter_current_tab()

    def _run_bg(self, kind: str, fn, *args, silent: bool = False, status: str | None = None) -> None:
        if kind in self._inflight: return
        if status and not silent: self._set_status(status)
        self._inflight.add(kind)
        self._pulse_status(True)
        def worker():
            try:
                self.task_queue.put((kind, fn(*args), silent))
            except Exception as e:
                self.task_queue.put((kind, e, silent))
        threading.Thread(target=worker, daemon=True).start()

    def _run_detail_bg(self, kind: str, token: tuple[str, str], fn, *args) -> None:
        """Detail requests get a unique queue key so a newer click is not blocked
        by an in-flight request for another row. Stale results are ignored by token."""
        unique = f"{kind}#{token[0]}:{token[1]}"
        self._inflight.add(unique)
        self._pulse_status(True)
        def worker():
            try:
                self.task_queue.put((unique, (token, fn(*args)), False))
            except Exception as e:
                self.task_queue.put((unique, e, False))
        threading.Thread(target=worker, daemon=True).start()

    def _run_action(self, fn, *args) -> None:
        res = fn(*args)
        if hasattr(res, "ok"):
            if res.ok:
                self._set_status(res.output or "Готово"); self.toast(res.output or "Готово", "ok")
            else:
                self._set_status("Ошибка", error=True); self.toast(res.error or "Не удалось выполнить действие", "error")
        else:
            self._set_status("Готово")

    def _poll_queue(self) -> None:
        try:
            while True:
                kind, result, silent = self.task_queue.get_nowait()
                self._inflight.discard(kind)
                base_kind = kind.split("#", 1)[0]
                self._handle_result(base_kind, result, bool(silent))
        except queue.Empty:
            pass
        if not self._inflight: self._pulse_status(False)
        self.after(200, self._poll_queue)

    # --------------------------- results ---------------------------
    def _handle_result(self, kind: str, result: object, silent: bool = False) -> None:
        if isinstance(result, Exception):
            if kind in ("proc_details", "svc_details", "task_details"):
                self._detail_error = True
            if not silent: self.toast(str(result), "error")
            self._set_status("Ошибка", error=True)
            log_event(f"{kind}: {result}", self.project_dir, "ERROR")
            return

        # Detail requests carry their selection token; drop results for a row
        # that is no longer selected (e.g. user clicked another process meanwhile).
        if kind in ("proc_details", "svc_details", "task_details"):
            token = None
            if isinstance(result, tuple) and len(result) == 2 and isinstance(result[0], tuple):
                token, result = result
            if token is not None and token != self._detail_pending:
                return

        if kind == "dashboard":
            data = result if isinstance(result, dict) else {}
            lines = [f"Время: {data.get('timestamp','')}",
                     f"ПК: {data.get('hostname','')} | Пользователь: {data.get('user','')}",
                     f"ОС: {data.get('OsName') or data.get('platform','')}",
                     f"Версия: {data.get('OsVersion','')}  Сборка: {data.get('Build','')}",
                     f"CPU: {data.get('CpuName','')}",
                     f"Ядра/потоки: {data.get('CpuCores','?')} / {data.get('CpuLogical','?')}",
                     f"RAM: {data.get('UsedRamGB','?')} / {data.get('TotalRamGB','?')} ГБ ({data.get('RamPercent','?')}%)",
                     f"Загрузка: {data.get('LastBoot','')}"]
            if data.get("overview_error"): lines.append(f"Ошибка обзора: {data['overview_error']}")
            self._set_text(self.overview_text, "\n".join(lines))
            disks = data.get("disks", []) if isinstance(data.get("disks"), list) else []
            self._fill_tree(self.disks_tree, [[d.get("DeviceID",""), d.get("VolumeName",""), d.get("SizeGB",""), d.get("FreeGB","")] for d in disks])
            ram_pct = float(data.get("RamPercent") or 0)
            cpu_load = data.get("CpuLoad")
            self._animate_number(self.kpi_vars["ram"], ram_pct, "kpi_ram", "{:.1f}", "%")
            if isinstance(cpu_load, (int, float)):
                self._animate_number(self.kpi_vars["cpu"], float(cpu_load), "kpi_cpu", "{:.0f}", "%")
                self._animate_progress(self.cpu_card.progress, float(cpu_load), "bar_cpu")  # type: ignore[attr-defined]
            else:
                self.kpi_vars["cpu"].set("—")
            boot = str(data.get("LastBoot", "—"))
            self.kpi_vars["boot"].set(boot.split(" ")[1][:5] if " " in boot else boot)
            proc_count = data.get("ProcessCount")
            if isinstance(proc_count, (int, float)):
                self._animate_number(self.kpi_vars["proc"], float(proc_count), "kpi_proc", "{:.0f}", "")
            try: self._animate_progress(self.ram_card.progress, ram_pct, "bar_ram")  # type: ignore[attr-defined]
            except Exception: pass
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status("Обзор обновлен.")

        elif kind == "windows":
            items = result if isinstance(result, list) else []
            rows = []
            for w in items:
                if "error" in w:
                    if not silent: self.toast(str(w["error"]), "error")
                    self._set_status("Ошибка обновления окон", error=True); return
                rows.append([w.get("Id",""), w.get("ProcessName",""), w.get("MainWindowTitle",""), w.get("MemoryMB","")])
            self._fill_tree(self.windows_tree, rows)
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Активных окон: {len(rows)}")

        elif kind == "processes":
            items = result if isinstance(result, list) else []
            rows = []
            for p in items:
                if "error" in p:
                    if not silent: self.toast(str(p["error"]), "error")
                    self._set_status("Ошибка обновления процессов", error=True); return
                rows.append([p.get("Id",""), p.get("ProcessName",""), p.get("CPU",""), p.get("MemoryMB",""), p.get("Path","") or ""])
            self._fill_tree(self.process_tree, rows)
            self._animate_number(self.kpi_vars["proc"], float(len(rows)), "kpi_proc", "{:.0f}", "")
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Процессов: {len(rows)}")

        elif kind == "services":
            items = result if isinstance(result, list) else []
            rows = []
            for s in items:
                if "error" in s:
                    if not silent: self.toast(str(s["error"]), "error")
                    self._set_status("Ошибка обновления служб", error=True); return
                rows.append([s.get("Name",""), s.get("DisplayName",""), s.get("Status",""), s.get("StartType","")])
            self._fill_tree(self.services_tree, rows)
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Служб: {len(rows)}")

        elif kind == "startup":
            items = result if isinstance(result, list) else []
            rows = []
            for s in items:
                if "error" in s:
                    if not silent: self.toast(str(s["error"]), "error")
                    self._set_status("Ошибка обновления автозагрузки", error=True); return
                rows.append([s.get("Name",""), s.get("Command",""), s.get("Source",""), s.get("Type","")])
            self._fill_tree(self.startup_tree, rows)
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Элементов автозагрузки: {len(rows)}")

        elif kind == "tasks":
            items = result if isinstance(result, list) else []
            rows = []
            for t in items[:250]:
                if "error" in t:
                    if not silent: self.toast(str(t["error"]), "error")
                    self._set_status("Ошибка обновления задач", error=True); return
                rows.append([t.get("TaskName",""), t.get("TaskPath",""), t.get("State",""), t.get("LastRunTime",""), t.get("NextRunTime",""), t.get("LastTaskResult","")])
            self._fill_tree(self.tasks_tree, rows)
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Задач: {len(rows)}")

        elif kind == "netconn":
            items = result if isinstance(result, list) else []
            rows = []
            for c in items:
                if "error" in c:
                    if not silent: self.toast(str(c["error"]), "error")
                    self._set_status("Ошибка обновления подключений", error=True); return
                loc = f"{c.get('LocalAddress','')}:{c.get('LocalPort','')}"
                rem = f"{c.get('RemoteAddress','')}:{c.get('RemotePort','')}"
                rows.append([loc, rem, c.get("State",""), c.get("OwningProcess",""), c.get("ProcessName","")])
            self._fill_tree(self.netconn_tree, rows)
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status(f"Подключений: {len(rows)}")

        elif kind == "network":
            data = result if isinstance(result, dict) else {}
            lines = ["== Адаптеры =="]
            for a in data.get("adapters", []):
                lines += [f"- {a.get('InterfaceAlias','')}: {a.get('InterfaceDescription','')}", f"  IPv4: {a.get('IPv4','')}", f"  IPv6: {a.get('IPv6','')}", f"  DNS:  {a.get('DNSServer','')}"]
            if data.get("adapters_error"): lines.append(f"Ошибка адаптеров: {data['adapters_error']}")
            lines += ["", "== ipconfig /all ==", str(data.get("ipconfig",""))]
            self._set_text(self.network_text, "\n".join(lines))
            self.last_update_var.set(f"Обновление: {datetime.now().strftime('%H:%M:%S')}")
            if not silent: self._set_status("Сетевая информация обновлена.")

        elif kind == "proc_details":
            d = result if isinstance(result, dict) else {}
            if d.get("error"):
                self._detail_error = True
                log_event(f"proc_details: {d['error']}", self.project_dir, "ERROR")
                pending = self._detail_pending or ("proc", "")
                pid = pending[1]
                actions = [("Повторить", lambda p=pid: self._show_process_details_by_pid(p), "Accent.TButton")] if pid else []
                self._set_details("Процесс", f"Ошибка: {d['error']}", actions); return
            text = "\n".join([
                f"PID: {self._val(d.get('Id'))}",
                f"Имя: {self._val(d.get('Name'))}",
                f"Путь: {self._val(d.get('Path'))}",
                f"Командная строка: {self._val(d.get('CommandLine'))}",
                f"Создан: {self._val(d.get('CreationDate'))}",
                f"Родитель PID: {self._val(d.get('ParentProcessId'))}",
                f"Потоки: {self._val(d.get('Threads'))}",
                f"Handles: {self._val(d.get('Handles'))}",
                f"Память (WS): {self._val(d.get('WorkingSetMB'))} MB",
                f"Владелец: {self._val(d.get('Owner'))}",
            ])
            pid = d.get("Id")
            self._set_details("Процесс", text, [
                ("Завершить", lambda p=pid: self._kill_pid(p), "Danger.TButton"),
                ("Завершить дерево", lambda p=pid: self._kill_pid_tree(p), "Danger.TButton"),
                ("Открыть расположение", lambda p=pid: self._open_pid_location(p), "Accent.TButton"),
                ("Копировать путь", lambda v=d.get('Path',''): self._copy_text(v), "Ghost.TButton"),
            ])

        elif kind == "svc_details":
            d = result if isinstance(result, dict) else {}
            if d.get("error"):
                self._detail_error = True
                log_event(f"svc_details: {d['error']}", self.project_dir, "ERROR")
                pending = self._detail_pending or ("svc", "")
                svc_name = pending[1]
                actions = [("Повторить", lambda n=svc_name: self._show_service_details([n]), "Accent.TButton")] if svc_name else []
                self._set_details("Служба", f"Ошибка: {d['error']}", actions); return
            text = "\n".join([
                f"Имя: {self._val(d.get('Name'))}",
                f"Отображаемое имя: {self._val(d.get('DisplayName'))}",
                f"Состояние: {self._val(d.get('State'))}",
                f"Тип запуска: {self._val(d.get('StartMode'))}",
                f"Аккаунт: {self._val(d.get('StartName'))}",
                f"PID: {self._val(d.get('ProcessId'))}",
                f"Путь: {self._val(d.get('PathName'))}",
                "",
                f"Описание: {self._val(d.get('Description'))}",
            ])
            name = d.get("Name","")
            self._set_details("Служба", text, [
                ("Старт", lambda n=name: self._service_action_name(n,'start'), "Accent.TButton"),
                ("Стоп", lambda n=name: self._service_action_name(n,'stop'), "Danger.TButton"),
                ("Перезапуск", lambda n=name: self._service_action_name(n,'restart'), "TButton"),
            ])

        elif kind == "task_details":
            d = result if isinstance(result, dict) else {}
            if d.get("error"):
                self._detail_error = True
                log_event(f"task_details: {d['error']}", self.project_dir, "ERROR")
                pending = self._detail_pending or ("task", "")
                task_name = pending[1]
                actions = [("Повторить", lambda n=task_name: self._show_task_details([n]), "Accent.TButton")] if task_name else []
                self._set_details("Задача", f"Ошибка: {d['error']}", actions); return
            last_run = self._val(d.get('LastRunTime'))
            if last_run.startswith("1999-11-30"):
                last_run = "— (ещё не запускалась)"
            text = "\n".join([
                f"Имя: {self._val(d.get('TaskName'))}",
                f"Папка: {self._val(d.get('TaskPath'))}",
                f"Состояние: {self._val(d.get('State'))}",
                f"Последний запуск: {last_run}",
                f"Следующий запуск: {self._val(d.get('NextRunTime'))}",
                f"Код результата: {self._task_result_text(d.get('LastTaskResult'))}",
                f"Программа: {self._val(d.get('Actions'))}",
                "",
                f"Описание: {self._val(d.get('Description'))}",
            ])
            full = f"{d.get('TaskPath','')}{d.get('TaskName','')}"
            self._set_details("Задача", text, [
                ("Запустить сейчас", lambda n=full: self._run_task_name(n), "Accent.TButton"),
                ("Вкл/Выкл", lambda n=full, st=d.get('State',''): self._toggle_task_name(n, st), "TButton"),
                ("Удалить", lambda n=full: self._delete_task_name(n), "Danger.TButton"),
            ])

        else:
            self._handle_action_result(kind, result, silent)

    def _handle_action_result(self, kind: str, result: object, silent: bool) -> None:
        res = result
        ok = bool(getattr(res, "ok", False))
        out = str(getattr(res, "output", "") or "")
        err = str(getattr(res, "error", "") or "")
        if ok:
            self._set_status(out or "Готово")
            if not silent: self.toast(out or "Готово", "ok")
            log_event(f"{kind}: {out}", self.project_dir, "INFO")
            if kind in ("kill_window", "kill_process", "kill_tree"):
                self.refresh_processes(); self.refresh_windows()
            if kind in ("service_action", "svc_startup"):
                self.refresh_services()
            if kind in ("startup_add", "startup_remove"):
                self.refresh_startup()
            if kind in ("task_create", "task_delete", "task_run", "task_toggle"):
                self.refresh_tasks(); self.refresh_log()
            if kind in ("cleanup_temp", "cleanup_bin", "cleanup_dns"):
                self.refresh_log()
            if kind == "export":
                if not silent: messagebox.showinfo("Экспорт", f"Снимок сохранен:\n{out}")
            if kind == "ping":
                self._set_text(self.network_text, out or err)
        else:
            msg = err or "Операция не выполнена"
            self._set_status("Ошибка", error=True)
            if not silent: self.toast(msg, "error")
            log_event(f"{kind}: {msg}", self.project_dir, "ERROR")
            if kind in ("task_create", "task_delete", "task_run", "task_toggle"):
                self.refresh_log()

    # helpers for detail actions
    def _kill_pid(self, pid) -> None:
        try: pid_i = int(pid)
        except Exception: return
        if not messagebox.askyesno("Подтверждение", f"Завершить PID {pid_i}?"): return
        self._run_bg("kill_process", kill_process, pid_i)

    def _kill_pid_tree(self, pid) -> None:
        try: pid_i = int(pid)
        except Exception: return
        if not messagebox.askyesno("Подтверждение", f"Завершить дерево PID {pid_i}?"): return
        self._run_bg("kill_tree", kill_process_tree, pid_i)

    def _open_pid_location(self, pid) -> None:
        try: pid_i = int(pid)
        except Exception: return
        self._run_bg("open_proc_loc", open_process_location, pid_i)

    def _service_action_name(self, name, action) -> None:
        if not messagebox.askyesno("Подтверждение", f"{action} для {name}?"): return
        self._run_bg("service_action", set_service, name, action)

    def _run_task_name(self, name) -> None:
        self._run_bg("task_run", run_scheduled_task_now, name)

    def _toggle_task_name(self, name, state) -> None:
        enabled = "disabled" in str(state).lower() or "отключ" in str(state).lower()
        self._run_bg("task_toggle", set_scheduled_task_enabled, name, enabled)

    def _delete_task_name(self, name) -> None:
        if not messagebox.askyesno("Подтверждение", f"Удалить задачу '{name}'?"): return
        self._run_bg("task_delete", delete_scheduled_task, name)
