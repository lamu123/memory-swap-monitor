#!/usr/bin/python3
"""Install Memory & Swap Monitor for the current desktop user."""

import os
from pathlib import Path
import shutil


APP_ID = "local.xukeyin.MemorySwapMonitor"
SOURCES = ("app_usage.py", "memory_monitor.py")
DESKTOP_ENTRY = """[Desktop Entry]
Type=Application
Name=内存监视器
Name[en]=Memory Monitor
Comment=实时监控物理内存和 Swap
Comment[en]=Monitor RAM and swap usage in real time
Exec=/usr/bin/python3 {script}
Icon=utilities-system-monitor
Terminal=false
Categories=System;Monitor;
StartupNotify=true
"""


def quote_desktop_argument(argument):
    """Quote a command argument, then escape the desktop-entry string."""
    argument = argument.replace("%", "%%")
    quoted = '"' + "".join(
        "\\" + character if character in ('"', "$", chr(96), "\\") else character
        for character in argument
    ) + '"'
    return (
        quoted.replace("\\", "\\\\")
        .replace("\n", "\\n")
        .replace("\r", "\\r")
        .replace("\t", "\\t")
    )


def main():
    data_home = Path(os.environ.get("XDG_DATA_HOME", ""))
    if not data_home.is_absolute():
        data_home = Path.home() / ".local" / "share"

    source = Path(__file__).resolve().parent
    application = data_home / "memory-swap-monitor"
    desktop = data_home / "applications" / f"{APP_ID}.desktop"
    application.mkdir(parents=True, exist_ok=True)
    desktop.parent.mkdir(parents=True, exist_ok=True)
    for filename in SOURCES:
        shutil.copy2(source / filename, application / filename)

    script = quote_desktop_argument(str(application / "memory_monitor.py"))
    desktop.write_text(DESKTOP_ENTRY.format(script=script), encoding="utf-8")
    print("已安装。可在应用菜单中搜索「内存监视器」。")


if __name__ == "__main__":
    main()
