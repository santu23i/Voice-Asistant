"""Modular skill handlers for the YOUTH Voice Assistant."""

from .file_skills import create_file, create_folder
from .system_skills import (
    execute_power_command,
    get_ip_address,
    get_system_info,
    open_application,
    parse_power_action,
    run_power_action,
)
from .utility_skills import (
    get_current_time,
    get_greeting,
    get_joke,
    open_camera,
    take_screenshot,
)
from .web_skills import (
    get_location,
    get_top_news,
    open_website,
    play_youtube,
    search_google,
    search_wikihow,
    search_wikipedia,
)

__all__ = [
    "create_file",
    "create_folder",
    "execute_power_command",
    "get_current_time",
    "get_greeting",
    "get_ip_address",
    "get_joke",
    "get_location",
    "get_system_info",
    "get_top_news",
    "open_application",
    "open_camera",
    "open_website",
    "parse_power_action",
    "play_youtube",
    "run_power_action",
    "search_google",
    "search_wikihow",
    "search_wikipedia",
    "take_screenshot",
]
