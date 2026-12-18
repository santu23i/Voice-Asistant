"""Cross-platform multilingual neural TTS worker (Edge-TTS primary + Piper offline fallback)."""

from __future__ import annotations

import asyncio
import io
import math
import os
import queue
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import wave
from pathlib import Path
from typing import Dict, List, Optional, Tuple

import requests
from PyQt5.QtCore import QThread, pyqtSignal

import config
from .speech import compute_normalized_rms
from .states import AssistantState

_HF_PIPER_VOICES_BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main"
_DEVANAGARI_RE = re.compile(r"[\u0900-\u097F]")
_MARKDOWN_LINK_RE = re.compile(r"\[([^\]]+)\]\((?:https?://|www\.)[^)]+\)")
_RAW_URL_RE = re.compile(r"(?:https?://|www\.)\S+", re.IGNORECASE)
_CODE_FENCE_RE = re.compile(r"```[a-zA-Z0-9_-]*")
_INLINE_CODE_RE = re.compile(r"`([^`]+)`")
_HEADING_RE = re.compile(r"^\s{0,3}#{1,6}\s*")
_BULLET_RE = re.compile(r"^\s*(?:[-*•◦▪‣]+)\s+")
_BOLD_STRIKE_RE = re.compile(r"(\*\*\*|\*\*|__|~~)")
_EMPHASIS_RE = re.compile(r"(?<!\w)[*_]([^*_]+)[*_](?!\w)")
_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0E\uFE0F\u200D]+",
    flags=re.UNICODE,
)

# Distinguishing tokens for Marathi vs Hindi Devanagari routing
_MARATHI_WORDS = frozenset(
    {
        "आहे",
        "आहेत",
        "नाही",
        "नाहीत",
        "माझं",
        "माझा",
        "माझी",
        "माझे",
        "मला",
        "तुम्ही",
        "तुम्हाला",
        "तुमचा",
        "तुमची",
        "तुमचे",
        "तुझा",
        "तुझी",
        "तुझं",
        "आम्ही",
        "कसे",
        "कसा",
        "कशी",
        "कुठे",
        "केव्हा",
        "झालं",
        "झाले",
        "झाला",
        "झाली",
        "करतो",
        "करता",
        "सांगा",
        "सांगतो",
        "बघा",
        "बघतो",
        "पाहिजे",
        "हवं",
        "हवे",
        "नको",
        "मराठी",
        "छान",
        "खूप",
        "म्हणून",
        "साठी",
        "मध्ये",
        "पासून",
        "पण",
        "आणि",
        "किंवा",
        "वेळ",
        "सकाळ",
        "सध्या",
        "होते",
        "होतो",
        "मी",
        "काय",
    }
)

_HINDI_WORDS = frozenset(
    {
        "है",
        "हैं",
        "हूँ",
        "नहीं",
        "मैं",
        "मेरा",
        "मेरी",
        "मेरे",
        "मुझे",
        "तुम",
        "आप",
        "आपको",
        "आपका",
        "आपकी",
        "आपके",
        "हम",
        "कैसे",
        "कैसा",
        "कैसी",
        "कहाँ",
        "कब",
        "क्या",
        "करता",
        "करती",
        "रहा",
        "रही",
        "रहे",
        "होगा",
        "होगी",
        "बताओ",
        "बताइए",
        "हिंदी",
        "हिन्दी",
        "बहुत",
        "अच्छा",
        "और",
        "लेकिन",
        "क्योंकि",
        "गया",
        "गई",
        "गए",
        "सकता",
        "सकती",
        "चाहिए",
        "समय",
        "था",
        "थी",
        "थे",
    }
)

# Devanagari -> phonetic Latin tables for offline Piper/eSpeak fallback
_DEV_INDEPENDENT_VOWELS: Dict[str, str] = {
    "अ": "a",
    "आ": "aa",
    "इ": "i",
    "ई": "ee",
    "उ": "u",
    "ऊ": "oo",
    "ऋ": "ri",
    "ए": "e",
    "ऐ": "ai",
    "ओ": "o",
    "औ": "au",
    "ॲ": "a",
    "ऑ": "o",
    "अं": "am",
    "अः": "ah",
}

_DEV_CONSONANTS: Dict[str, str] = {
    "क": "k",
    "ख": "kh",
    "ग": "g",
    "घ": "gh",
    "ङ": "ng",
    "च": "ch",
    "छ": "chh",
    "ज": "j",
    "झ": "jh",
    "ञ": "ny",
    "ट": "t",
    "ठ": "th",
    "ड": "d",
    "ढ": "dh",
    "ण": "n",
    "त": "t",
    "थ": "th",
    "द": "d",
    "ध": "dh",
    "न": "n",
    "प": "p",
    "फ": "ph",
    "ब": "b",
    "भ": "bh",
    "म": "m",
    "य": "y",
    "र": "r",
    "ऱ": "r",
    "ल": "l",
    "ळ": "l",
    "व": "v",
    "श": "sh",
    "ष": "sh",
    "स": "s",
    "ह": "h",
    "क़": "q",
    "ख़": "kh",
    "ग़": "gh",
    "ज़": "z",
    "ड़": "r",
    "ढ़": "rh",
    "फ़": "f",
    "य़": "y",
}

_DEV_MATRAS: Dict[str, str] = {
    "ा": "aa",
    "ि": "i",
    "ी": "ee",
    "ु": "u",
    "ू": "oo",
    "ृ": "ri",
    "े": "e",
    "ै": "ai",
    "ो": "o",
    "ौ": "au",
    "ॅ": "a",
    "ॉ": "o",
}

_DEV_DIGITS = str.maketrans("०१२३४५६७८९।॥", "0123456789..")
_LABIAL_CONSONANTS = frozenset({"प", "फ", "ब", "भ", "म"})


def _has_audio_error(stderr_text: str) -> bool:
    lowered = (stderr_text or "").lower()
    return any(
        marker in lowered
        for marker in (
            "error:",
            "connection refused",
            "host is down",
            "unable to open",
            "cannot open",
            "no such device",
        )
    )


def clean_text_for_speech(text: str) -> str:
    """Strip markdown symbols, bullets, emojis, code ticks, and raw URLs for natural TTS."""
    raw = (text or "").strip()
    if not raw:
        return ""

    cleaned = _CODE_FENCE_RE.sub("", raw)
    cleaned = _MARKDOWN_LINK_RE.sub(r"\1", cleaned)
    cleaned = _RAW_URL_RE.sub("", cleaned)
    cleaned = _INLINE_CODE_RE.sub(r"\1", cleaned).replace("`", "")
    cleaned = _BOLD_STRIKE_RE.sub("", cleaned)
    cleaned = _EMPHASIS_RE.sub(r"\1", cleaned)
    cleaned = _EMOJI_RE.sub("", cleaned)

    spoken_lines: List[str] = []
    for line in cleaned.splitlines():
        line = _HEADING_RE.sub("", line)
        line = _BULLET_RE.sub("", line)
        line = re.sub(r"\s+", " ", line).strip()
        if not line:
            continue
        if line[-1] not in ".!?:;।॥":
            line += "."
        spoken_lines.append(line)

    result = " ".join(spoken_lines)
    return re.sub(r"\s+", " ", result).strip()


def _prepare_spoken_text(text: str) -> str:
    """Backward-compatible wrapper around clean_text_for_speech."""
    return clean_text_for_speech(text)


def detect_speech_language(text: str) -> str:
    """Detect whether text should use Marathi ('mr'), Hindi ('hi'), or Indian English ('en')."""
    if not _DEVANAGARI_RE.search(text or ""):
        return "en"

    mr_score = (text.count("ळ") + text.count("ऱ")) * 3
    hi_score = 0

    tokens = re.split(r"[\s।॥,.!?;:'\"()\[\]{}\-]+", text)
    for tok in tokens:
        if not tok:
            continue
        if tok in _MARATHI_WORDS:
            mr_score += 3
        if tok in _HINDI_WORDS:
            hi_score += 3

    return "mr" if mr_score > hi_score else "hi"


def select_edge_voice(text: str) -> str:
    """Choose the best Microsoft Edge neural voice based on detected script/language."""
    lang = detect_speech_language(text)
    if lang == "mr":
        return config.EDGE_TTS_VOICE_MR
    if lang == "hi":
        return config.EDGE_TTS_VOICE_HI
    return config.EDGE_TTS_VOICE_EN


def _transliterate_devanagari_word(word: str) -> str:
    out: List[str] = []
    i = 0
    n = len(word)

    while i < n:
        ch = word[i]
        # Handle nukta consonant combinations like क़, ज़, फ़
        if i + 1 < n and word[i + 1] == "़" and (ch + "़") in _DEV_CONSONANTS:
            cons_key = ch + "़"
            i += 2
        elif ch in _DEV_CONSONANTS:
            cons_key = ch
            i += 1
        elif ch in _DEV_INDEPENDENT_VOWELS:
            out.append(_DEV_INDEPENDENT_VOWELS[ch])
            i += 1
            continue
        elif ch in ("ं", "ँ"):
            next_ch = word[i + 1] if i + 1 < n else ""
            out.append("m" if next_ch in _LABIAL_CONSONANTS else "n")
            i += 1
            continue
        elif ch == "ः":
            out.append("h")
            i += 1
            continue
        else:
            if ch not in ("्", "़"):
                out.append(ch)
            i += 1
            continue

        out.append(_DEV_CONSONANTS[cons_key])
        if i < n and word[i] == "्":
            # Virama suppresses inherent vowel
            i += 1
            continue
        if i < n and word[i] in _DEV_MATRAS:
            out.append(_DEV_MATRAS[word[i]])
            i += 1
            continue

        # Schwa deletion at word-final position when preceded by another letter
        is_word_end = i >= n or (i == n - 1 and word[i] in ("ं", "ँ", "ः"))
        if not is_word_end or len(out) <= 1:
            out.append("a")

    return "".join(out)


def transliterate_devanagari(text: str) -> str:
    """Transliterate Devanagari text to phonetic Latin script for English offline TTS."""
    if not _DEVANAGARI_RE.search(text or ""):
        return text

    normalized = text.translate(_DEV_DIGITS)
    parts = re.split(r"([\u0900-\u097F]+)", normalized)
    converted = [
        _transliterate_devanagari_word(part) if _DEVANAGARI_RE.search(part) else part
        for part in parts
    ]
    return re.sub(r"\s+", " ", "".join(converted)).strip()


def _build_piper_urls(voice_name: str) -> Tuple[str, str]:
    """Build Hugging Face rhasspy/piper-voices URLs for a voice ID like en_GB-alba-medium."""
    parts = voice_name.strip().split("-")
    if len(parts) < 3 or "_" not in parts[0]:
        raise ValueError(
            f"Unsupported Piper voice identifier '{voice_name}'. Expected format '<locale>-<speaker>-<quality>'."
        )
    locale = parts[0]
    quality = parts[-1]
    speaker = "-".join(parts[1:-1])
    lang_code = locale.split("_", 1)[0]
    rel = f"{lang_code}/{locale}/{speaker}/{quality}/{voice_name}"
    return (
        f"{_HF_PIPER_VOICES_BASE}/{rel}.onnx",
        f"{_HF_PIPER_VOICES_BASE}/{rel}.onnx.json",
    )


def _import_piper():
    """Import PiperVoice (and optional SynthesisConfig) across piper-tts package versions."""
    for mod_name in ("piper", "piper.voice", "piper_tts"):
        try:
            module = __import__(mod_name, fromlist=["PiperVoice", "SynthesisConfig"])
            voice_cls = getattr(module, "PiperVoice", None)
            if voice_cls is not None:
                syn_cls = getattr(module, "SynthesisConfig", None)
                return voice_cls, syn_cls
        except ImportError:
            continue
    return None, None


class TTSEngine(QThread):
    """Dedicated TTS worker thread with multilingual Edge-TTS and offline Piper fallback."""

    state_changed = pyqtSignal(str)
    speech_level_changed = pyqtSignal(float)
    speaking_active = pyqtSignal(bool)
    status_message = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._queue: queue.Queue[Optional[str]] = queue.Queue()
        self._stop_event = threading.Event()
        self._interrupt_event = threading.Event()
        self._muted = threading.Event()
        self._word_bump = threading.Event()
        self._proc_lock = threading.Lock()
        self._active_proc: Optional[subprocess.Popen] = None
        self._active_sd_stream = None
        self._piper_voice = None
        self._piper_syn_cls = None
        self._piper_loaded_name = ""
        self._piper_failed = False
        self._pyttsx3_engine = None
        self._pyttsx3_failed = False
        self._spd_failed = False

    def enqueue(self, text: str) -> None:
        """Queue a text string to be spoken on the TTS thread."""
        cleaned = (text or "").strip()
        if cleaned and not self._stop_event.is_set():
            self._queue.put(cleaned)

    def interrupt(self) -> None:
        """Immediately halt current speech and clear queued utterances."""
        self._interrupt_event.set()
        while True:
            try:
                self._queue.get_nowait()
            except queue.Empty:
                break
        self._halt_active_audio()

    def set_muted(self, muted: bool) -> None:
        """Mute or unmute spoken TTS audio output."""
        if muted:
            self._muted.set()
            self._halt_active_audio()
        else:
            self._muted.clear()

    def is_muted(self) -> bool:
        """Return whether TTS output is currently muted."""
        return self._muted.is_set()

    def stop(self) -> None:
        """Request graceful shutdown of the TTS thread and halt active audio immediately."""
        self._stop_event.set()
        self._interrupt_event.set()
        self._halt_active_audio()
        self._queue.put(None)

    def _halt_active_audio(self) -> None:
        self._terminate_active_proc()
        stream = self._active_sd_stream
        if stream is not None:
            try:
                stream.abort()
            except Exception:
                pass
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            if pygame.mixer.get_init():
                pygame.mixer.music.stop()
        except Exception:
            pass

    def _terminate_active_proc(self) -> None:
        with self._proc_lock:
            proc = self._active_proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
                proc.wait(timeout=0.4)
            except Exception:
                try:
                    proc.kill()
                except Exception:
                    pass

    def _resolve_backend_order(self) -> List[str]:
        if os.name == "nt":
            defaults = ["edge-tts", "piper", "pyttsx3", "powershell"]
        elif sys.platform == "darwin":
            defaults = ["edge-tts", "piper", "say", "pyttsx3"]
        else:
            defaults = ["edge-tts", "piper", "espeak-ng", "spd-say", "espeak", "pyttsx3"]

        preferred = config.TTS_ENGINE
        valid = {"edge-tts", "piper", "pyttsx3", "espeak-ng", "espeak", "spd-say", "powershell", "say"}
        if preferred != "auto" and preferred in valid:
            return [preferred] + [b for b in defaults if b != preferred]
        return defaults

    def _should_abort_playback(self) -> bool:
        return (
            self._stop_event.is_set()
            or self._muted.is_set()
            or self._interrupt_event.is_set()
        )

    def _edge_volume_arg(self) -> str:
        pct = max(-100, min(100, int(round((config.TTS_VOLUME - 1.0) * 100))))
        return f"{pct:+d}%"

    def _play_mp3_with_pygame(self, mp3_bytes: bytes) -> bool:
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            if pygame.mixer.get_init() is None:
                pygame.mixer.init()

            temp_mp3: Optional[Path] = None
            try:
                try:
                    pygame.mixer.music.load(io.BytesIO(mp3_bytes), "mp3")
                except Exception:
                    fd, raw_path = tempfile.mkstemp(prefix="youth_edge_", suffix=".mp3")
                    os.close(fd)
                    temp_mp3 = Path(raw_path)
                    temp_mp3.write_bytes(mp3_bytes)
                    pygame.mixer.music.load(str(temp_mp3))

                pygame.mixer.music.set_volume(config.TTS_VOLUME)
                pygame.mixer.music.play()

                while pygame.mixer.music.get_busy():
                    if self._should_abort_playback():
                        pygame.mixer.music.stop()
                        return True
                    time.sleep(0.028)
                return True
            finally:
                if temp_mp3 is not None:
                    try:
                        temp_mp3.unlink(missing_ok=True)
                    except OSError:
                        pass
        except Exception:
            return False

    def _speak_edge_tts(self, text: str) -> bool:
        try:
            import edge_tts
        except ImportError:
            return False

        voice_name = select_edge_voice(text)
        rate_arg = config.EDGE_TTS_RATE
        vol_arg = self._edge_volume_arg()

        async def _synthesize_mp3() -> bytes:
            communicate = edge_tts.Communicate(
                text=text,
                voice=voice_name,
                rate=rate_arg,
                volume=vol_arg,
            )
            buf = bytearray()
            async for chunk in communicate.stream():
                if self._should_abort_playback():
                    break
                if chunk.get("type") == "audio":
                    buf.extend(chunk["data"])
                elif chunk.get("type") == "WordBoundary":
                    self._word_bump.set()
            return bytes(buf)

        loop = asyncio.new_event_loop()
        try:
            asyncio.set_event_loop(loop)
            mp3_bytes = loop.run_until_complete(asyncio.wait_for(_synthesize_mp3(), timeout=12.0))
        except Exception:
            return False
        finally:
            try:
                loop.close()
            except Exception:
                pass
            asyncio.set_event_loop(None)

        if self._should_abort_playback():
            return True
        if not mp3_bytes:
            return False

        return self._play_mp3_with_pygame(mp3_bytes)

    def _download_file(self, url: str, dest: Path) -> None:
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = dest.with_name(dest.name + ".tmp")
        try:
            with requests.get(url, stream=True, timeout=30, allow_redirects=True) as resp:
                resp.raise_for_status()
                with open(tmp_path, "wb") as fh:
                    for chunk in resp.iter_content(chunk_size=65536):
                        if self._stop_event.is_set():
                            raise InterruptedError("Download cancelled on shutdown.")
                        if chunk:
                            fh.write(chunk)
            tmp_path.replace(dest)
        except Exception:
            try:
                tmp_path.unlink(missing_ok=True)
            except OSError:
                pass
            raise

    def _ensure_piper_model(self) -> Tuple[Path, Path]:
        voice_spec = config.PIPER_VOICE
        candidate_path = Path(voice_spec).expanduser()
        if candidate_path.suffix == ".onnx" and candidate_path.exists():
            json_path = Path(f"{candidate_path}.json")
            if not json_path.exists():
                raise FileNotFoundError(f"Missing Piper config JSON next to {candidate_path}")
            return candidate_path, json_path

        model_dir = config.PIPER_MODEL_DIR
        onnx_path = model_dir / f"{voice_spec}.onnx"
        json_path = model_dir / f"{voice_spec}.onnx.json"

        onnx_ok = onnx_path.exists() and onnx_path.stat().st_size > 1024
        json_ok = json_path.exists() and json_path.stat().st_size > 10
        if onnx_ok and json_ok:
            return onnx_path, json_path

        onnx_url, json_url = _build_piper_urls(voice_spec)
        self.status_message.emit(
            f"Downloading offline Piper neural voice '{voice_spec}' into {model_dir}..."
        )
        if not json_ok:
            self._download_file(json_url, json_path)
        if not onnx_ok:
            self._download_file(onnx_url, onnx_path)
        return onnx_path, json_path

    def _get_piper_voice(self):
        if self._piper_failed:
            return None
        if self._piper_voice is not None and self._piper_loaded_name == config.PIPER_VOICE:
            return self._piper_voice

        voice_cls, syn_cls = _import_piper()
        if voice_cls is None:
            self._piper_failed = True
            return None

        try:
            onnx_path, json_path = self._ensure_piper_model()
            voice = voice_cls.load(str(onnx_path), config_path=str(json_path))
            self._piper_voice = voice
            self._piper_syn_cls = syn_cls
            self._piper_loaded_name = config.PIPER_VOICE
            return voice
        except Exception as exc:
            self._piper_failed = True
            self.status_message.emit(
                f"Piper voice unavailable ({exc}). Using local system TTS fallback."
            )
            return None

    def _synthesize_piper_wav(self, voice, text: str) -> Optional[bytes]:
        buf = io.BytesIO()
        syn_config = None
        if self._piper_syn_cls is not None:
            try:
                syn_config = self._piper_syn_cls(
                    volume=config.TTS_VOLUME,
                    length_scale=config.PIPER_LENGTH_SCALE,
                )
            except TypeError:
                syn_config = None

        try:
            with wave.open(buf, "wb") as wav_file:
                if hasattr(voice, "synthesize_wav"):
                    if syn_config is not None:
                        try:
                            voice.synthesize_wav(text, wav_file, syn_config=syn_config)
                        except TypeError:
                            voice.synthesize_wav(text, wav_file)
                    else:
                        voice.synthesize_wav(text, wav_file)
                else:
                    voice.synthesize(text, wav_file)
        except wave.Error:
            return None

        wav_bytes = buf.getvalue()
        return wav_bytes if len(wav_bytes) > 44 else None

    def _play_wav_with_pygame(
        self,
        wav_bytes: bytes,
        sample_rate: int,
        channels: int,
        sampwidth: int,
        pcm_bytes: bytes,
        pulse_done: threading.Event,
    ) -> bool:
        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            current_init = pygame.mixer.get_init()
            if current_init is None:
                pygame.mixer.init(frequency=sample_rate, size=-16, channels=channels)
            elif current_init[0] != sample_rate or current_init[2] != channels:
                pygame.mixer.quit()
                pygame.mixer.init(frequency=sample_rate, size=-16, channels=channels)

            temp_wav: Optional[Path] = None
            try:
                try:
                    pygame.mixer.music.load(io.BytesIO(wav_bytes), "wav")
                except Exception:
                    fd, raw_path = tempfile.mkstemp(prefix="youth_piper_", suffix=".wav")
                    os.close(fd)
                    temp_wav = Path(raw_path)
                    temp_wav.write_bytes(wav_bytes)
                    pygame.mixer.music.load(str(temp_wav))

                pygame.mixer.music.set_volume(config.TTS_VOLUME)
                pygame.mixer.music.play()
                pulse_done.set()

                bytes_per_sec = max(1, sample_rate * channels * sampwidth)
                window_bytes = max(sampwidth * channels, int(bytes_per_sec * 0.032))
                started_at = time.monotonic()

                while pygame.mixer.music.get_busy():
                    if self._should_abort_playback():
                        pygame.mixer.music.stop()
                        self.speech_level_changed.emit(0.0)
                        return True

                    pos_ms = pygame.mixer.music.get_pos()
                    elapsed = (pos_ms / 1000.0) if pos_ms >= 0 else (time.monotonic() - started_at)
                    byte_offset = max(0, int(elapsed * bytes_per_sec))
                    byte_offset -= byte_offset % max(1, sampwidth * channels)
                    chunk = pcm_bytes[byte_offset : byte_offset + window_bytes]
                    if chunk and sampwidth == 2:
                        self.speech_level_changed.emit(compute_normalized_rms(chunk))
                    time.sleep(0.028)

                self.speech_level_changed.emit(0.0)
                return True
            finally:
                if temp_wav is not None:
                    try:
                        temp_wav.unlink(missing_ok=True)
                    except OSError:
                        pass
        except Exception:
            return False

    def _play_pcm_with_sounddevice(
        self,
        sample_rate: int,
        channels: int,
        sampwidth: int,
        pcm_bytes: bytes,
        pulse_done: threading.Event,
    ) -> bool:
        if sampwidth != 2:
            return False
        try:
            import sounddevice as sd
        except ImportError:
            return False

        chunk_bytes = max(512, int(sample_rate * 0.032) * channels * sampwidth)
        try:
            stream = sd.RawOutputStream(
                samplerate=sample_rate,
                channels=channels,
                dtype="int16",
            )
            self._active_sd_stream = stream
            stream.start()
            pulse_done.set()

            for idx in range(0, len(pcm_bytes), chunk_bytes):
                if self._should_abort_playback():
                    stream.abort()
                    self.speech_level_changed.emit(0.0)
                    return True
                chunk = pcm_bytes[idx : idx + chunk_bytes]
                self.speech_level_changed.emit(compute_normalized_rms(chunk))
                stream.write(chunk)

            stream.stop()
            stream.close()
            self.speech_level_changed.emit(0.0)
            return True
        except Exception:
            return False
        finally:
            self._active_sd_stream = None

    def _speak_piper(self, text: str, pulse_done: threading.Event) -> bool:
        voice = self._get_piper_voice()
        if voice is None:
            return False

        phonetic_text = transliterate_devanagari(text)
        try:
            wav_bytes = self._synthesize_piper_wav(voice, phonetic_text)
            if not wav_bytes:
                return False

            with wave.open(io.BytesIO(wav_bytes), "rb") as wf:
                sample_rate = wf.getframerate()
                channels = wf.getnchannels()
                sampwidth = wf.getsampwidth()
                pcm_bytes = wf.readframes(wf.getnframes())
        except Exception as exc:
            self.error_occurred.emit(f"Piper synthesis error: {exc}")
            return False

        if not pcm_bytes:
            return False

        if self._play_wav_with_pygame(
            wav_bytes, sample_rate, channels, sampwidth, pcm_bytes, pulse_done
        ):
            return True

        if self._play_pcm_with_sounddevice(
            sample_rate, channels, sampwidth, pcm_bytes, pulse_done
        ):
            return True

        fd, raw_path = tempfile.mkstemp(prefix="youth_piper_", suffix=".wav")
        os.close(fd)
        wav_path = Path(raw_path)
        try:
            wav_path.write_bytes(wav_bytes)
            return self._play_wav_file(wav_path)
        finally:
            try:
                wav_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _get_pyttsx3_engine(self):
        if self._pyttsx3_failed:
            return None
        if self._pyttsx3_engine is not None:
            return self._pyttsx3_engine
        try:
            import pyttsx3

            engine = pyttsx3.init()
            engine.setProperty("rate", config.TTS_RATE)
            engine.setProperty("volume", config.TTS_VOLUME)
            voices = engine.getProperty("voices") or []
            if config.TTS_VOICE:
                needle = config.TTS_VOICE.lower()
                for voice in voices:
                    if needle in (getattr(voice, "name", "") or "").lower() or needle in (
                        getattr(voice, "id", "") or ""
                    ).lower():
                        engine.setProperty("voice", voice.id)
                        break
            elif 0 <= config.TTS_VOICE_INDEX < len(voices):
                engine.setProperty("voice", voices[config.TTS_VOICE_INDEX].id)

            def _on_word(_name, _location, _length) -> None:
                self._word_bump.set()

            engine.connect("started-word", _on_word)
            self._pyttsx3_engine = engine
            return engine
        except Exception:
            self._pyttsx3_failed = True
            return None

    def _run_subprocess(
        self,
        cmd: List[str],
        env: Optional[Dict[str, str]] = None,
        timeout: Optional[float] = None,
    ) -> Tuple[bool, str]:
        try:
            proc = subprocess.Popen(
                cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.PIPE,
                env=env,
            )
        except OSError as exc:
            return False, str(exc)

        with self._proc_lock:
            self._active_proc = proc

        deadline = (time.monotonic() + timeout) if timeout is not None else None
        try:
            while proc.poll() is None:
                if self._should_abort_playback():
                    self._terminate_active_proc()
                    return True, ""
                if deadline is not None and time.monotonic() >= deadline:
                    self._terminate_active_proc()
                    return False, "TTS backend timed out."
                time.sleep(0.03)
            stderr_bytes = proc.stderr.read() if proc.stderr else b""
            return proc.returncode == 0, stderr_bytes.decode("utf-8", errors="ignore").strip()
        finally:
            with self._proc_lock:
                self._active_proc = None

    def _play_wav_file(self, wav_path: Path) -> bool:
        for player in ("pw-play", "paplay", "aplay"):
            exe = shutil.which(player)
            if exe:
                ok, stderr_text = self._run_subprocess([exe, str(wav_path)])
                if ok and not _has_audio_error(stderr_text):
                    return True

        try:
            os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
            import pygame

            if not pygame.mixer.get_init():
                pygame.mixer.init()
            pygame.mixer.music.load(str(wav_path))
            pygame.mixer.music.set_volume(config.TTS_VOLUME)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                if self._should_abort_playback():
                    pygame.mixer.music.stop()
                    return True
                time.sleep(0.03)
            return True
        except Exception:
            return False

    def _speak_espeak_cli(self, binary: str, text: str) -> bool:
        exe = shutil.which(binary)
        if not exe:
            return False

        phonetic_text = transliterate_devanagari(text)
        rate = str(max(80, min(400, config.TTS_RATE)))
        amplitude = str(max(0, min(200, int(round(config.TTS_VOLUME * 100)))))
        base_cmd = [exe, "-s", rate, "-a", amplitude]
        if config.TTS_VOICE:
            base_cmd.extend(["-v", config.TTS_VOICE])

        ok, stderr_text = self._run_subprocess([*base_cmd, "--", phonetic_text])
        if ok and not _has_audio_error(stderr_text):
            return True

        fd, raw_path = tempfile.mkstemp(prefix="youth_tts_", suffix=".wav")
        os.close(fd)
        wav_path = Path(raw_path)
        try:
            synth_ok, _ = self._run_subprocess([*base_cmd, "-w", str(wav_path), "--", phonetic_text])
            if synth_ok and wav_path.exists() and wav_path.stat().st_size > 44:
                return self._play_wav_file(wav_path)
            return False
        finally:
            try:
                wav_path.unlink(missing_ok=True)
            except OSError:
                pass

    def _speak_spd_say(self, text: str) -> bool:
        if self._spd_failed:
            return False
        exe = shutil.which("spd-say")
        if not exe:
            return False
        rate_pct = max(-100, min(100, int(round(((config.TTS_RATE - 175) / 175.0) * 100))))
        vol_pct = max(-100, min(100, int(round((config.TTS_VOLUME - 0.5) * 200))))
        cmd = [exe, "--wait", "-r", str(rate_pct), "-i", str(vol_pct), "--", text]
        max_wait = max(4.0, min(35.0, len(text.split()) * 0.55 + 2.5))
        ok, stderr_text = self._run_subprocess(cmd, timeout=max_wait)
        if not ok:
            self._spd_failed = True
            return False
        return not _has_audio_error(stderr_text)

    def _speak_say_macos(self, text: str) -> bool:
        exe = shutil.which("say")
        if not exe:
            return False
        cmd = [exe, "-r", str(max(80, min(400, config.TTS_RATE)))]
        if config.TTS_VOICE:
            cmd.extend(["-v", config.TTS_VOICE])
        cmd.append(text)
        ok, _ = self._run_subprocess(cmd)
        return ok

    def _speak_powershell(self, text: str) -> bool:
        exe = shutil.which("powershell") or shutil.which("pwsh")
        if not exe:
            return False
        sapi_rate = max(-10, min(10, int(round((config.TTS_RATE - 175) / 15.0))))
        sapi_vol = max(0, min(100, int(round(config.TTS_VOLUME * 100))))
        ps_script = (
            "Add-Type -AssemblyName System.Speech; "
            "$s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
            f"$s.Rate = {sapi_rate}; "
            f"$s.Volume = {sapi_vol}; "
            "$s.Speak($env:YOUTH_TTS_TEXT);"
        )
        env = os.environ.copy()
        env["YOUTH_TTS_TEXT"] = transliterate_devanagari(text)
        ok, _ = self._run_subprocess([exe, "-NoProfile", "-Command", ps_script], env=env)
        return ok

    def _speak_pyttsx3(self, text: str) -> bool:
        engine = self._get_pyttsx3_engine()
        if engine is None:
            return False
        try:
            engine.say(transliterate_devanagari(text))
            engine.runAndWait()
            return True
        except Exception:
            self._pyttsx3_engine = None
            self._pyttsx3_failed = True
            return False

    def _speak_with_fallback(self, text: str, pulse_done: threading.Event) -> bool:
        for backend in self._resolve_backend_order():
            if self._should_abort_playback():
                return True
            if backend == "edge-tts":
                if self._speak_edge_tts(text):
                    return True
            elif backend == "piper":
                if self._speak_piper(text, pulse_done):
                    return True
            elif backend in ("espeak-ng", "espeak"):
                if self._speak_espeak_cli(backend, text):
                    return True
            elif backend == "spd-say":
                if self._speak_spd_say(text):
                    return True
            elif backend == "say":
                if self._speak_say_macos(text):
                    return True
            elif backend == "powershell":
                if self._speak_powershell(text):
                    return True
            elif backend == "pyttsx3":
                if self._speak_pyttsx3(text):
                    return True
        return False

    def _pulse_while_speaking(self, done_event: threading.Event) -> None:
        """Emit smooth cadence modulation (~30 FPS) for backends without PCM RMS telemetry."""
        phase = 0.0
        bump_boost = 0.0
        while not done_event.is_set() and not self._stop_event.is_set():
            if self._word_bump.is_set():
                self._word_bump.clear()
                bump_boost = 0.35
            else:
                bump_boost *= 0.82

            base = 0.38 + 0.25 * math.sin(phase) + 0.14 * math.sin(phase * 2.3)
            level = max(0.08, min(1.0, base + bump_boost))
            self.speech_level_changed.emit(level)
            phase += 0.34
            time.sleep(0.033)
        self.speech_level_changed.emit(0.0)

    def run(self) -> None:
        warned_unavailable = False

        while not self._stop_event.is_set():
            try:
                text = self._queue.get(timeout=0.2)
            except queue.Empty:
                continue

            if text is None or self._stop_event.is_set():
                break

            if self._muted.is_set():
                continue

            self._interrupt_event.clear()
            spoken_text = clean_text_for_speech(text)
            if not spoken_text:
                continue

            self.speaking_active.emit(True)
            self.state_changed.emit(AssistantState.SPEAKING.value)

            done_event = threading.Event()
            pulse_thread = threading.Thread(
                target=self._pulse_while_speaking,
                args=(done_event,),
                daemon=True,
            )
            pulse_thread.start()

            try:
                spoke = self._speak_with_fallback(spoken_text, done_event)
                if not spoke:
                    if not warned_unavailable:
                        warned_unavailable = True
                        self.status_message.emit(
                            "No working TTS audio output backend found "
                            "(install edge-tts + pygame or piper-tts/espeak-ng on Linux / pyttsx3 on Windows)."
                        )
                    duration = min(3.0, max(0.5, len(spoken_text.split()) * 0.12))
                    self._stop_event.wait(duration)
                elif not self._should_abort_playback():
                    # Brief echo-guard pause so mic doesn't immediately catch trailing room echo
                    self._stop_event.wait(0.2)
            except Exception as exc:
                self.error_occurred.emit(f"TTS playback error: {exc}")
            finally:
                done_event.set()
                pulse_thread.join(timeout=0.5)
                self.speech_level_changed.emit(0.0)
                self.speaking_active.emit(False)
                self.state_changed.emit(AssistantState.IDLE.value)
