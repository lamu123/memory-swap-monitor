"""Group per-process Linux memory measurements by application."""

from dataclasses import dataclass
import os
from pathlib import Path


PROC = Path("/proc")
HELPER_PROGRAMS = {
    "chrome_crashpad_handler",
    "crashpad_handler",
    "qtwebengineprocess",
    "webkitnetworkprocess",
    "webkitwebprocess",
}
PROGRAM_ALIASES = {
    "chrome": "google-chrome",
    "google-chrome-stable": "google-chrome",
    "chromium-browser": "chromium",
}


def program_key(name):
    name = Path(name).name.casefold()
    return PROGRAM_ALIASES.get(name, name)


@dataclass(frozen=True)
class ProcessUsage:
    parent: int
    key: str
    name: str
    ram: int
    swap: int
    estimated: bool


@dataclass
class AppUsage:
    name: str
    ram: int = 0
    swap: int = 0
    estimated: bool = False


def proc_fields(path):
    fields = {}
    with path.open(encoding="utf-8", errors="replace") as proc_file:
        for line in proc_file:
            key, separator, value = line.partition(":")
            if separator:
                fields[key] = value.strip()
    return fields


def number(fields, key):
    return int(fields.get(key, "0").split()[0])


def process_usage(directory, uid):
    status = proc_fields(directory / "status")
    if number(status, "Uid") != uid or "VmRSS" not in status:
        return None

    try:
        name = Path(os.readlink(directory / "exe")).name.removesuffix(" (deleted)")
    except OSError:
        name = status.get("Name", "未知进程")
    if name.casefold() in {"python", "python3", "python3.12", "python3.13", "python3.14"}:
        name = "Python"

    try:
        rollup = proc_fields(directory / "smaps_rollup")
        ram = number(rollup, "Pss")
        swap = number(rollup, "SwapPss") if "SwapPss" in rollup else number(status, "VmSwap")
        estimated = "Pss" not in rollup or "SwapPss" not in rollup
        if "Pss" not in rollup:
            ram = number(status, "VmRSS")
    except (PermissionError, ProcessLookupError, FileNotFoundError):
        # Sandboxed browser processes can hide PSS from another user process.
        ram = number(status, "VmRSS")
        swap = number(status, "VmSwap")
        estimated = True

    return ProcessUsage(number(status, "PPid"), program_key(name), name, ram, swap, estimated)


def read_app_usage(own_app_id, proc_root=PROC, uid=None, own_pid=None):
    uid = os.getuid() if uid is None else uid
    own_pid = os.getpid() if own_pid is None else own_pid
    processes = {}
    with os.scandir(proc_root) as entries:
        for entry in entries:
            if not entry.name.isdecimal():
                continue
            try:
                process = process_usage(Path(entry.path), uid)
            except (OSError, ValueError):
                continue
            if process is not None:
                processes[int(entry.name)] = process

    apps = {}
    for pid, process in processes.items():
        identity = process
        if process.key in HELPER_PROGRAMS:
            identity = processes.get(process.parent, process)
        key, name = identity.key, identity.name
        if pid == own_pid:
            key, name = own_app_id, "内存监视器"
        if process.ram == 0 and process.swap == 0:
            continue
        app = apps.setdefault(key, AppUsage(name))
        app.ram += process.ram
        app.swap += process.swap
        app.estimated |= process.estimated
    return apps
