from __future__ import annotations

import sys
import traceback
from datetime import datetime
from pathlib import Path
from tkinter import messagebox


def _base_dir() -> Path:
    """Log folder: next to the EXE when frozen, else next to this file."""
    if getattr(sys, "frozen", False):
        try:
            return Path(sys.executable).resolve().parent
        except Exception:
            pass
    return Path(__file__).resolve().parent


def main() -> None:
    try:
        from ui import App

        app = App()
        app.mainloop()
    except Exception:
        crash_log = _base_dir() / "pc_control_center_crash.log"
        text = f"[{datetime.now():%Y-%m-%d %H:%M:%S}]\n{traceback.format_exc()}\n"
        try:
            with crash_log.open("a", encoding="utf-8") as f:
                f.write(text)
        except Exception:
            pass
        try:
            messagebox.showerror(
                "PC Control Center — ошибка запуска",
                f"Приложение не смогло запуститься.\n\nПодробности записаны в:\n{crash_log}",
            )
        except Exception:
            pass
        raise


if __name__ == "__main__":
    main()
