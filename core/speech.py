"""Cross-platform microphone listener with live RMS telemetry and resilient backends."""

from __future__ import annotations

import collections
import math
import os
import shutil
import struct
import subprocess
import sys
import threading
import time
from typing import Deque, List, Optional, Tuple

from PyQt5.QtCore import QThread, pyqtSignal, pyqtSlot

import config
from .states import AssistantState

SAMPLE_WIDTH = 2


def compute_normalized_rms(pcm_bytes: bytes) -> float:
    """Calculate normalized RMS amplitude [0.0, 1.0] from 16-bit signed PCM audio."""
    sample_count = len(pcm_bytes) // SAMPLE_WIDTH
    if sample_count == 0:
        return 0.0
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * SAMPLE_WIDTH])
    mean_square = sum(sample * sample for sample in samples) / sample_count
    raw_rms = math.sqrt(mean_square) / 32768.0
    return min(1.0, math.sqrt(raw_rms * 3.8))


def _raw_rms_value(pcm_bytes: bytes) -> float:
    sample_count = len(pcm_bytes) // SAMPLE_WIDTH
    if sample_count == 0:
        return 0.0
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * SAMPLE_WIDTH])
    return math.sqrt(sum(s * s for s in samples) / sample_count)


def _stereo_to_mono(pcm_bytes: bytes) -> bytes:
    """Downmix interleaved 16-bit stereo PCM to mono."""
    sample_count = len(pcm_bytes) // SAMPLE_WIDTH
    if sample_count < 2:
        return pcm_bytes
    samples = struct.unpack(f"<{sample_count}h", pcm_bytes[: sample_count * SAMPLE_WIDTH])
    mono = [(samples[i] + samples[i + 1]) // 2 for i in range(0, len(samples) - 1, 2)]
    return struct.pack(f"<{len(mono)}h", *mono)


def _frames_for_rate(sample_rate: int) -> int:
    """Return a power-of-2 buffer size (~20-32ms) compatible with ALSA/PipeWire/WASAPI."""
    return 512 if sample_rate <= 24000 else 1024


class _BaseMicStream:
    sample_rate: int = 16000
    chunk_frames: int = 512
    backend_name: str = "mic"

    def read_mono_pcm(self) -> bytes:
        raise NotImplementedError

    def close(self) -> None:
        pass


class _PyAudioMicStream(_BaseMicStream):
    def __init__(self, pa, stream, sample_rate: int, chunk_frames: int, channels: int) -> None:
        self._pa = pa
        self._stream = stream
        self.sample_rate = sample_rate
        self.chunk_frames = chunk_frames
        self._channels = channels
        self.backend_name = "PyAudio"

    def read_mono_pcm(self) -> bytes:
        data = self._stream.read(self.chunk_frames, exception_on_overflow=False)
        if self._channels == 2:
            return _stereo_to_mono(data)
        return data

    def close(self) -> None:
        try:
            self._stream.stop_stream()
            self._stream.close()
        except Exception:
            pass
        try:
            self._pa.terminate()
        except Exception:
            pass


class _SoundDeviceMicStream(_BaseMicStream):
    def __init__(self, sd_stream, sample_rate: int, chunk_frames: int, channels: int) -> None:
        self._stream = sd_stream
        self.sample_rate = sample_rate
        self.chunk_frames = chunk_frames
        self._channels = channels
        self.backend_name = "sounddevice"

    def read_mono_pcm(self) -> bytes:
        data, _overflowed = self._stream.read(self.chunk_frames)
        raw = bytes(data)
        if self._channels == 2:
            return _stereo_to_mono(raw)
        return raw

    def close(self) -> None:
        try:
            self._stream.stop()
            self._stream.close()
        except Exception:
            pass


class _CliMicStream(_BaseMicStream):
    """PipeWire/PulseAudio/ALSA CLI stream fallback (pw-record, parecord, arecord)."""

    def __init__(self, proc: subprocess.Popen, name: str, sample_rate: int = 16000) -> None:
        self._proc = proc
        self.sample_rate = sample_rate
        self.chunk_frames = _frames_for_rate(sample_rate)
        self._chunk_bytes = self.chunk_frames * SAMPLE_WIDTH
        self.backend_name = name

    def read_mono_pcm(self) -> bytes:
        if self._proc.stdout is None:
            raise RuntimeError(f"{self.backend_name} stdout closed.")
        buf = bytearray()
        while len(buf) < self._chunk_bytes:
            chunk = self._proc.stdout.read(self._chunk_bytes - len(buf))
            if not chunk:
                if self._proc.poll() is not None:
                    raise RuntimeError(f"{self.backend_name} exited unexpectedly.")
                break
            buf.extend(chunk)
        if not buf:
            raise RuntimeError(f"No audio received from {self.backend_name}.")
        return bytes(buf)

    def close(self) -> None:
        if self._proc.poll() is None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=0.4)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        if self._proc.stdout is not None:
            try:
                self._proc.stdout.close()
            except Exception:
                pass


def _open_pyaudio_stream() -> Tuple[Optional[_BaseMicStream], Optional[str]]:
    try:
        import pyaudio
    except ImportError as exc:
        return None, str(exc)

    pa = pyaudio.PyAudio()
    device_candidates: List[Tuple[Optional[int], int, int]] = []

    if config.MIC_DEVICE_INDEX is not None:
        try:
            info = pa.get_device_info_by_index(config.MIC_DEVICE_INDEX)
            device_candidates.append(
                (
                    config.MIC_DEVICE_INDEX,
                    int(round(float(info.get("defaultSampleRate", 16000)))),
                    max(1, int(info.get("maxInputChannels", 1))),
                )
            )
        except Exception as exc:
            pa.terminate()
            return None, f"Configured MIC_DEVICE_INDEX={config.MIC_DEVICE_INDEX} invalid: {exc}"
    else:
        seen_indices: set[int] = set()
        try:
            default_info = pa.get_default_input_device_info()
            idx = int(default_info["index"])
            seen_indices.add(idx)
            device_candidates.append(
                (
                    idx,
                    int(round(float(default_info.get("defaultSampleRate", 16000)))),
                    max(1, int(default_info.get("maxInputChannels", 1))),
                )
            )
        except Exception:
            pass

        try:
            total = pa.get_device_count()
            for idx in range(total):
                if idx in seen_indices:
                    continue
                info = pa.get_device_info_by_index(idx)
                max_ch = int(info.get("maxInputChannels", 0))
                if max_ch > 0:
                    seen_indices.add(idx)
                    device_candidates.append(
                        (idx, int(round(float(info.get("defaultSampleRate", 16000)))), max_ch)
                    )
        except Exception:
            pass

        if not device_candidates:
            device_candidates.append((None, 44100, 1))

    last_err = "No PyAudio input device accepted capture settings."
    for dev_idx, default_rate, max_ch in device_candidates:
        rates: List[int] = []
        for candidate_rate in (default_rate, 16000, 44100, 48000):
            if candidate_rate > 0 and candidate_rate not in rates:
                rates.append(candidate_rate)

        channel_options = [1, 2] if max_ch >= 2 else [1]
        for rate in rates:
            chunk_frames = _frames_for_rate(rate)
            for channels in channel_options:
                kwargs = {
                    "format": pyaudio.paInt16,
                    "channels": channels,
                    "rate": rate,
                    "input": True,
                    "frames_per_buffer": chunk_frames,
                }
                if dev_idx is not None:
                    kwargs["input_device_index"] = dev_idx
                try:
                    stream = pa.open(**kwargs)
                    return _PyAudioMicStream(pa, stream, rate, chunk_frames, channels), None
                except Exception as exc:
                    last_err = str(exc)

    pa.terminate()
    return None, last_err


def _open_sounddevice_stream() -> Tuple[Optional[_BaseMicStream], Optional[str]]:
    try:
        import sounddevice as sd
    except ImportError as exc:
        return None, str(exc)

    dev_idx = config.MIC_DEVICE_INDEX
    rates = [16000, 44100, 48000]
    try:
        info = sd.query_devices(dev_idx, kind="input")
        default_rate = int(round(float(info.get("default_samplerate", 16000))))
        if default_rate > 0:
            rates = [default_rate] + [r for r in rates if r != default_rate]
    except Exception:
        pass

    last_err = "sounddevice failed to open microphone."
    for rate in rates:
        chunk_frames = _frames_for_rate(rate)
        for channels in (1, 2):
            try:
                stream = sd.RawInputStream(
                    samplerate=rate,
                    blocksize=chunk_frames,
                    device=dev_idx,
                    channels=channels,
                    dtype="int16",
                )
                stream.start()
                return _SoundDeviceMicStream(stream, rate, chunk_frames, channels), None
            except Exception as exc:
                last_err = str(exc)
    return None, last_err


def _open_linux_cli_stream() -> Tuple[Optional[_BaseMicStream], Optional[str]]:
    if not sys.platform.startswith("linux"):
        return None, "Linux CLI audio capture not applicable on this OS."

    candidates: List[Tuple[str, List[str]]] = [
        (
            "pw-record",
            ["pw-record", "--raw", "--rate", "16000", "--channels", "1", "--format", "s16", "--latency", "32ms", "-"],
        ),
        (
            "parecord",
            ["parecord", "--raw", "--rate=16000", "--channels=1", "--format=s16le", "--latency-msec=32"],
        ),
        (
            "arecord",
            ["arecord", "-q", "-t", "raw", "-f", "S16_LE", "-r", "16000", "-c", "1", "-"],
        ),
    ]

    last_err = "No Linux audio capture CLI available (pw-record/parecord/arecord)."
    for binary, cmd in candidates:
        exe = shutil.which(binary)
        if not exe:
            continue
        full_cmd = [exe, *cmd[1:]]
        try:
            proc = subprocess.Popen(
                full_cmd,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
            )
            time.sleep(0.18)
            if proc.poll() is None:
                return _CliMicStream(proc, binary, sample_rate=16000), None
            stderr_msg = (proc.stderr.read() if proc.stderr else b"").decode("utf-8", "ignore").strip()
            last_err = f"{binary}: {stderr_msg or f'exited with code {proc.returncode}'}"
        except Exception as exc:
            last_err = f"{binary}: {exc}"

    return None, last_err


def _open_best_mic_stream() -> Tuple[Optional[_BaseMicStream], Optional[str]]:
    errors: List[str] = []

    stream, err = _open_pyaudio_stream()
    if stream is not None:
        return stream, None
    if err:
        errors.append(f"PyAudio: {err}")

    stream, err = _open_sounddevice_stream()
    if stream is not None:
        return stream, None
    if err:
        errors.append(f"sounddevice: {err}")

    if sys.platform.startswith("linux"):
        stream, err = _open_linux_cli_stream()
        if stream is not None:
            return stream, None
        if err:
            errors.append(f"Linux CLI: {err}")

    return None, "; ".join(errors) if errors else "No microphone input backend available."


class VoiceListenerThread(QThread):
    """Continuously streams mic audio, emits live RMS levels, and recognizes speech."""

    state_changed = pyqtSignal(str)
    mic_level_changed = pyqtSignal(float)
    mic_ready = pyqtSignal(str)
    mic_unavailable = pyqtSignal(str)
    command_recognized = pyqtSignal(str)
    status_message = pyqtSignal(str)
    error_occurred = pyqtSignal(str)

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._stop_event = threading.Event()
        self._paused_event = threading.Event()
        self._tts_speaking_event = threading.Event()
        self._retry_event = threading.Event()

    def set_paused(self, paused: bool) -> None:
        """Pause or resume active voice listening."""
        if paused:
            self._paused_event.set()
            self.mic_level_changed.emit(0.0)
            self.state_changed.emit(AssistantState.IDLE.value)
        else:
            self._paused_event.clear()

    def is_paused(self) -> bool:
        """Return True if voice capture is currently paused."""
        return self._paused_event.is_set()

    def set_tts_speaking(self, speaking: bool) -> None:
        """Gate microphone capture while TTS output is speaking to avoid self-triggering."""
        if speaking:
            self._tts_speaking_event.set()
            self.mic_level_changed.emit(0.0)
        else:
            self._tts_speaking_event.clear()

    @pyqtSlot()
    def retry_mic(self) -> None:
        """Re-attempt microphone initialization when previously unavailable."""
        self._retry_event.set()

    def stop(self) -> None:
        """Request graceful exit of the listener loop."""
        self._stop_event.set()
        self._retry_event.set()

    def run(self) -> None:
        while not self._stop_event.is_set():
            self._retry_event.clear()

            try:
                import speech_recognition as sr
            except ImportError as exc:
                msg = (
                    f"Voice input disabled ({exc}). Install SpeechRecognition "
                    "(pip install SpeechRecognition) or run inside your venv."
                )
                self.mic_unavailable.emit(msg)
                self.status_message.emit(msg)
                self.state_changed.emit(AssistantState.IDLE.value)
                while not self._stop_event.is_set() and not self._retry_event.is_set():
                    self._stop_event.wait(0.25)
                continue

            mic_stream, open_err = _open_best_mic_stream()
            if mic_stream is None:
                hint = (
                    "On Linux, ensure PipeWire/PulseAudio is active or install PyAudio; "
                    "on Windows, install PyAudio."
                )
                msg = f"Microphone unavailable ({open_err}). {hint}"
                self.mic_unavailable.emit(msg)
                self.status_message.emit(msg)
                self.state_changed.emit(AssistantState.IDLE.value)
                while not self._stop_event.is_set() and not self._retry_event.is_set():
                    self._stop_event.wait(0.25)
                continue

            self.mic_ready.emit(mic_stream.backend_name)
            recognizer = sr.Recognizer()
            sample_rate = mic_stream.sample_rate
            chunk_frames = mic_stream.chunk_frames
            chunks_per_second = sample_rate / chunk_frames
            pause_chunks = max(4, int(config.SPEECH_PAUSE_THRESHOLD * chunks_per_second))
            max_phrase_chunks = max(20, int(config.SPEECH_PHRASE_TIME_LIMIT * chunks_per_second))
            pre_roll_chunks = max(4, int(0.45 * chunks_per_second))

            pre_roll: Deque[bytes] = collections.deque(maxlen=pre_roll_chunks)
            phrase_frames: List[bytes] = []
            recording = False
            speech_streak = 0
            silence_chunks = 0
            smoothed_rms = 0.0
            ambient_samples: List[float] = []
            energy_threshold = config.SPEECH_ENERGY_THRESHOLD
            last_state = ""

            def _emit_state(new_state: str) -> None:
                nonlocal last_state
                if new_state != last_state:
                    last_state = new_state
                    self.state_changed.emit(new_state)

            try:
                while not self._stop_event.is_set() and not self._retry_event.is_set():
                    if self._paused_event.is_set() or self._tts_speaking_event.is_set():
                        pre_roll.clear()
                        phrase_frames.clear()
                        recording = False
                        speech_streak = 0
                        silence_chunks = 0
                        smoothed_rms = 0.0
                        if self._paused_event.is_set():
                            _emit_state(AssistantState.IDLE.value)
                        self._stop_event.wait(0.05)
                        continue

                    try:
                        data = mic_stream.read_mono_pcm()
                    except Exception as exc:
                        self.error_occurred.emit(f"Audio read warning: {exc}")
                        self._stop_event.wait(0.2)
                        break

                    raw_rms = _raw_rms_value(data)
                    norm_rms = compute_normalized_rms(data)
                    smoothed_rms = (0.55 * smoothed_rms) + (0.45 * norm_rms)

                    if config.SPEECH_DYNAMIC_ENERGY and not recording and len(ambient_samples) < 20:
                        ambient_samples.append(raw_rms)
                        if len(ambient_samples) == 20:
                            avg_ambient = sum(ambient_samples) / len(ambient_samples)
                            energy_threshold = max(220.0, min(1800.0, avg_ambient * 2.1 + 120.0))

                    _emit_state(AssistantState.LISTENING.value)
                    self.mic_level_changed.emit(smoothed_rms)

                    if not recording:
                        pre_roll.append(data)
                        if raw_rms >= energy_threshold:
                            speech_streak += 1
                            if speech_streak >= 2:
                                recording = True
                                phrase_frames = list(pre_roll)
                                silence_chunks = 0
                        else:
                            speech_streak = 0
                            if config.SPEECH_DYNAMIC_ENERGY:
                                energy_threshold = (0.98 * energy_threshold) + (
                                    0.02 * max(220.0, raw_rms * 2.1 + 120.0)
                                )
                    else:
                        phrase_frames.append(data)
                        if raw_rms < energy_threshold * 0.85:
                            silence_chunks += 1
                        else:
                            silence_chunks = 0

                        if silence_chunks >= pause_chunks or len(phrase_frames) >= max_phrase_chunks:
                            audio_bytes = b"".join(phrase_frames)
                            phrase_frames.clear()
                            pre_roll.clear()
                            recording = False
                            speech_streak = 0
                            silence_chunks = 0

                            _emit_state(AssistantState.THINKING.value)
                            self.mic_level_changed.emit(0.0)

                            try:
                                audio_data = sr.AudioData(audio_bytes, sample_rate, SAMPLE_WIDTH)
                                query = recognizer.recognize_google(
                                    audio_data,
                                    language=config.SPEECH_LANGUAGE,
                                )
                                cleaned = (query or "").strip()
                                if cleaned:
                                    self.command_recognized.emit(cleaned)
                            except sr.UnknownValueError:
                                self.status_message.emit("Did not catch that — listening...")
                            except sr.RequestError as exc:
                                self.error_occurred.emit(
                                    f"Speech recognition service unavailable: {exc}"
                                )
                            except Exception as exc:
                                self.error_occurred.emit(f"Recognition error: {exc}")
                            last_state = ""
            finally:
                mic_stream.close()
