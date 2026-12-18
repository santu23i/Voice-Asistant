"""System skills: IP lookup, system info, app launching, and power commands."""

from __future__ import annotations

import os
import platform
import re
import shutil
import socket
import subprocess
from pathlib import Path
from typing import Dict, Optional

import config


def get_ip_address() -> str:
    """Return the local network IP address."""
    hostname = socket.gethostname()
    ip_address = ""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("8.8.8.8", 80))
            ip_address = sock.getsockname()[0]
    except Exception:
        try:
            ip_address = socket.gethostbyname(hostname)
        except Exception:
            ip_address = "127.0.0.1"
    return f"Your IP address is {ip_address} (host: {hostname})."


def _read_linux_mem_summary() -> Optional[str]:
    try:
        info = {}
        with open("/proc/meminfo", "r", encoding="utf-8") as fh:
            for line in fh:
                key, _, rest = line.partition(":")
                parts = rest.strip().split()
                if parts and parts[0].isdigit():
                    info[key] = int(parts[0])
        total_kb = info.get("MemTotal")
        avail_kb = info.get("MemAvailable")
        if total_kb and avail_kb is not None:
            used_pct = round((1.0 - avail_kb / total_kb) * 100.0)
            total_gb = total_kb / (1024 * 1024)
            return f"{used_pct}% of {total_gb:.1f} GB"
    except OSError:
        return None
    return None


def get_system_info() -> str:
    """Return a concise summary of OS, CPU, RAM, and IP status."""
    os_label = f"{platform.system()} {platform.release()}"
    cores = os.cpu_count() or 1
    cpu_text = f"{cores} CPU cores"
    ram_text = "unavailable"

    try:
        import psutil

        cpu_pct = psutil.cpu_percent(interval=0.2)
        mem = psutil.virtual_memory()
        cpu_text = f"{cpu_pct:.0f}% across {cores} cores"
        ram_text = f"{mem.percent:.0f}% of {mem.total / (1024 ** 3):.1f} GB"
    except ImportError:
        linux_mem = _read_linux_mem_summary()
        if linux_mem:
            ram_text = linux_mem

    ip_summary = get_ip_address()
    return f"System: {os_label}. CPU: {cpu_text}. Memory: {ram_text}. {ip_summary}"


_APP_ALIASES: Dict[str, str] = {
    "vs code": "code",
    "vscode": "code",
    "visual studio code": "code",
    "google chrome": "chrome",
    "cmd": "command",
    "command prompt": "command",
    "calc": "calculator",
    "text editor": "notepad",
    "file manager": "explorer",
    "file explorer": "explorer",
}


def _find_windows_start_menu_app(name: str) -> Optional[str]:
    if os.name != "nt":
        return None
    roots = [
        Path(os.environ.get("ProgramData", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
        Path(os.environ.get("APPDATA", "")) / "Microsoft" / "Windows" / "Start Menu" / "Programs",
    ]
    needle = name.lower()
    for root in roots:
        if not root.exists():
            continue
        for lnk in root.rglob("*.lnk"):
            if needle in lnk.stem.lower():
                return str(lnk)
    return None


def _launch_target(target_path: str) -> None:
    if os.name == "nt":
        os.startfile(target_path)  # type: ignore[attr-defined]
    else:
        subprocess.Popen(
            [target_path],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )


def open_application(app_name: str) -> Optional[str]:
    """Launch a configured or OS-detected desktop application on Linux or Windows."""
    raw = (app_name or "").strip()
    if not raw:
        return None

    cleaned = re.sub(r"^(?:open|launch|start|run)\s+", "", raw, flags=re.IGNORECASE).strip()
    lowered = cleaned.lower()
    canonical = _APP_ALIASES.get(lowered, lowered)

    targets = config.get_app_targets()
    target_path = targets.get(canonical) or targets.get(lowered)

    if not target_path:
        # Try direct binary/executable lookup via PATH
        for candidate in (canonical, lowered):
            resolved = shutil.which(candidate)
            if resolved:
                target_path = resolved
                break

    if not target_path and os.name == "nt":
        target_path = _find_windows_start_menu_app(canonical)

    if target_path:
        try:
            _launch_target(target_path)
            return f"Opening {canonical} sir..."
        except Exception as exc:
            return f"Sorry sir, failed to open {canonical}: {exc}"

    if canonical in targets or raw.lower().startswith("open "):
        return (
            f"Sorry sir, I could not locate {canonical}. "
            "You can set its path in your .env file."
        )
    return None


def parse_power_action(query: str) -> Optional[str]:
    """Extract normalized power action ('shutdown', 'restart', or 'sleep') if requested."""
    lowered = (query or "").lower().strip()
    if any(p in lowered for p in ("shutdown system", "shut down system", "shut down computer", "shutdown pc", "poweroff system")):
        return "shutdown"
    if any(p in lowered for p in ("restart system", "reboot system", "restart computer", "restart pc")):
        return "restart"
    if any(p in lowered for p in ("system sleep", "sleep system", "put system to sleep", "suspend system")):
        return "sleep"
    return None


def run_power_action(action: str) -> str:
    """Execute a verified cross-platform shutdown, restart, or sleep OS command."""
    norm = (action or "").strip().lower()
    is_windows = os.name == "nt"

    if norm == "shutdown":
        cmd = "shutdown /s /t 5" if is_windows else "systemctl poweroff"
        os.system(cmd)
        return "Shutting down the system."

    if norm == "restart":
        cmd = "shutdown /r /t 5" if is_windows else "systemctl reboot"
        os.system(cmd)
        return "Restarting the system."

    if norm == "sleep":
        cmd = (
            "Rundll32.exe Powrprof.dll,SetSuspendState Sleep"
            if is_windows
            else "systemctl suspend"
        )
        os.system(cmd)
        return "Putting the system to sleep."

    return "Unsupported power action."


def execute_power_command(query: str) -> Optional[str]:
    """Execute cross-platform shutdown, restart, or sleep commands."""
    action = parse_power_action(query)
    if action is None:
        return None
    return run_power_action(action)
