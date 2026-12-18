"""Web and API skills: Wikipedia, WikiHow, YouTube, NewsAPI, geolocation, and browser launch."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import urllib.parse
import webbrowser
from typing import Any, Dict, List, Optional

import requests

import config


def _clean_topic(query: str, patterns: List[str]) -> str:
    cleaned = query.strip()
    for pattern in patterns:
        cleaned = re.sub(pattern, "", cleaned, flags=re.IGNORECASE).strip()
    return cleaned or query.strip()


def search_wikipedia(query: str) -> str:
    """Search Wikipedia and return a concise 2-sentence summary."""
    try:
        import wikipedia
    except ImportError:
        return "The wikipedia package is not installed. Run pip install wikipedia to enable this."

    topic = _clean_topic(
        query,
        [
            r"\baccording to wikipedia\b",
            r"\bsearch on wikipedia\b",
            r"\bsearch wikipedia for\b",
            r"\bwikipedia\b",
        ],
    )
    try:
        summary = wikipedia.summary(topic, sentences=2)
        return f"According to Wikipedia: {summary}"
    except Exception as exc:
        return f"Sorry sir, I could not find a clear Wikipedia summary for '{topic}' ({exc})."


def search_wikihow(query: str) -> str:
    """Search WikiHow for 'how to' questions and return the top summary."""
    try:
        from pywikihow import search_wikihow as wikihow_search
    except ImportError:
        return "The pywikihow package is not installed. Run pip install pywikihow to enable this."

    try:
        results = wikihow_search(query, 1)
        if not results:
            return "Sorry sir, I could not find a WikiHow guide for that."
        return results[0].summary
    except Exception:
        return "Some problem occurred while searching WikiHow. Please say that again."


def play_youtube(query: str) -> str:
    """Play a requested video or song on YouTube."""
    topic = _clean_topic(query, [r"^\s*play\s+", r"\bon youtube\b"])
    try:
        import pywhatkit as kit

        kit.playonyt(topic)
        return f"Playing {topic} on YouTube."
    except Exception:
        encoded = urllib.parse.quote_plus(topic)
        webbrowser.open(f"https://www.youtube.com/results?search_query={encoded}")
        return f"Opening YouTube search results for {topic}."


def get_top_news(limit: Optional[int] = None) -> str:
    """Fetch top news headlines from NewsAPI using configuration from .env."""
    if not config.NEWS_API_KEY or config.NEWS_API_KEY == "your_newsapi_key_here":
        return "News API key is not configured. Please set NEWS_API_KEY in your .env file."

    max_articles = limit or config.NEWS_LIMIT
    if "/v1/" in config.NEWS_API_URL:
        params: Dict[str, Any] = {
            "source": config.NEWS_SOURCE,
            "sortBy": "top",
            "apiKey": config.NEWS_API_KEY,
        }
    else:
        params = {
            "sources": config.NEWS_SOURCE,
            "apiKey": config.NEWS_API_KEY,
        }

    try:
        response = requests.get(config.NEWS_API_URL, params=params, timeout=8)
        payload = response.json()
    except Exception as exc:
        return f"Sorry sir, I could not reach the news service ({exc})."

    articles = payload.get("articles") or []
    if not articles:
        error_msg = payload.get("message") or "No articles returned."
        return f"Unable to fetch top news right now: {error_msg}"

    titles = [
        f"{idx}. {article['title'].strip()}"
        for idx, article in enumerate(articles[:max_articles], start=1)
        if article.get("title")
    ]
    if not titles:
        return "No news headlines were available."
    return "Here are the top headlines:\n" + "\n".join(titles)


def _fetch_geo_json(url: str) -> Dict[str, Any]:
    response = requests.get(url, timeout=5)
    response.raise_for_status()
    data = response.json()
    return data if isinstance(data, dict) else {}


def get_location() -> str:
    """Estimate current city and country using IP geolocation."""
    for url in (config.GEOLOCATION_URL, config.GEOLOCATION_FALLBACK_URL):
        try:
            data = _fetch_geo_json(url)
            city = data.get("city") or data.get("region") or ""
            country = data.get("country_name") or data.get("country") or ""
            if city or country:
                place = ", ".join(part for part in (city, country) if part)
                return f"Sir, I am not completely sure, but you are in {place}."
        except Exception:
            continue
    return "Sorry sir, I am not able to find your location due to a network issue."


def _open_url_in_browser(url: str) -> None:
    """Open a URL in the default browser on Linux and Windows."""
    opened = False
    try:
        opened = bool(webbrowser.open(url))
    except Exception:
        opened = False

    if not opened and sys.platform.startswith("linux"):
        xdg = shutil.which("xdg-open")
        if xdg:
            subprocess.Popen(
                [xdg, url],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            )


def search_google(query: str) -> str:
    """Search Google in the user's default browser on Linux or Windows."""
    term = _clean_topic(query, [r"^\s*search\s+(?:google\s+)?(?:for\s+)?", r"^\s*google\s+"])
    if not term:
        return "Please tell me what you would like to search on Google."
    encoded = urllib.parse.quote_plus(term)
    _open_url_in_browser(f"https://www.google.com/search?q={encoded}")
    return f"Searching Google for {term}."


def open_website(site_or_url: str) -> Optional[str]:
    """Open a known site (youtube, github, gmail, chatgpt, etc.), raw domain/URL, or Google search."""
    raw = (site_or_url or "").strip()
    if not raw:
        return None
    lowered = raw.lower()

    if lowered.startswith("search ") or lowered.startswith("google "):
        return search_google(raw)

    had_open_prefix = lowered.startswith("open ")
    candidate = re.sub(r"^(?:open|launch|visit|go\s+to)\s+", "", raw, flags=re.IGNORECASE).strip()
    cand_lower = candidate.lower()

    for name, url in config.WEBSITES.items():
        if cand_lower == name or f"open {name}" in lowered:
            _open_url_in_browser(url)
            return f"Opening {name.capitalize()} sir..."

    # Treat explicit URLs or domain-like targets (e.g. github.com, https://...) as websites
    if re.match(r"^https?://\S+$", candidate, flags=re.IGNORECASE):
        _open_url_in_browser(candidate)
        return f"Opening {candidate}."

    if " " not in candidate and "." in candidate and not candidate.startswith("."):
        url = f"https://{candidate}"
        _open_url_in_browser(url)
        return f"Opening {candidate}."

    # Preserve fallback precedence for bare app names like 'open code'
    if had_open_prefix:
        return None

    return None
