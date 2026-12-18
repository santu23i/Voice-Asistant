"""Desktop utility skills: greeting, time, jokes, screenshots, and webcam."""

from __future__ import annotations

import datetime
import importlib.util
import re
import subprocess
import sys
import time
from pathlib import Path
from typing import Optional

import config


def get_greeting() -> str:
    """Return a time-of-day greeting matching YOUTH's persona."""
    hour = datetime.datetime.now().hour
    if 0 <= hour < 12:
        salutation = "Good morning sir,"
    elif 12 <= hour < 18:
        salutation = "Good afternoon boss,"
    else:
        salutation = "Good evening boss,"
    return f"{salutation} I am {config.APP_NAME}. How can I help you?"


def get_current_time() -> str:
    """Return the current local hour and minute as spoken text."""
    now = datetime.datetime.now()
    return f"Sir, the time is {now.strftime('%H')} hours {now.strftime('%M')} minutes."


def get_joke() -> str:
    """Fetch a random programming joke via pyjokes."""
    try:
        import pyjokes
    except ImportError:
        return "The pyjokes package is not installed. Run pip install pyjokes to enable jokes."
    return pyjokes.get_joke()


def _sanitize_filename(name: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9._-]+", "_", name.strip()).strip("._")
    return cleaned or f"screenshot_{datetime.datetime.now().strftime('%Y%m%d_%H%M%S')}"


def take_screenshot(name: Optional[str] = None, delay: Optional[int] = None) -> str:
    """Capture the desktop screen and save it under SCREENSHOT_DIR."""
    wait_seconds = config.SCREENSHOT_DELAY_SECONDS if delay is None else max(0, delay)
    if wait_seconds > 0:
        time.sleep(wait_seconds)

    config.SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    stem = _sanitize_filename(name or "")
    target_path = config.SCREENSHOT_DIR / f"{stem}.png"

    try:
        import pyautogui

        image = pyautogui.screenshot()
        image.save(str(target_path))
        return f"Sir, it's done. Screenshot saved to {target_path}."
    except ImportError:
        try:
            from PIL import ImageGrab

            image = ImageGrab.grab()
            image.save(str(target_path))
            return f"Sir, it's done. Screenshot saved to {target_path}."
        except Exception as exc:
            return (
                "Could not take a screenshot because pyautogui or Pillow is unavailable "
                f"({exc})."
            )
    except Exception as exc:
        return f"Sorry sir, failed to capture screenshot: {exc}"


def open_camera() -> str:
    """Launch the webcam preview window in an isolated child process."""
    if importlib.util.find_spec("cv2") is None:
        return "OpenCV (opencv-python) is not installed, so I cannot open the camera."

    runner_path = Path(__file__).resolve().with_name("camera_runner.py")
    try:
        proc = subprocess.Popen(
            [sys.executable, str(runner_path)],
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        time.sleep(0.4)
        exit_code = proc.poll()
        if exit_code is not None and exit_code != 0:
            return "Sorry sir, I could not access the webcam device."
        return "Opening camera. Press Escape in the webcam window to close it."
    except Exception as exc:
        return f"Sorry sir, failed to launch camera: {exc}"
