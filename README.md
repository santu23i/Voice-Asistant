# 🎙️ Voice Assistant – YOUTH (J.A.R.V.I.S. Tactical Core Edition)

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.10%2B-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/Platform-Windows%20%7C%20Linux-success?style=for-the-badge" alt="Platform">
  <img src="https://img.shields.io/badge/UI-PyQt5%20Tactical%20HUD-06B6D4?style=for-the-badge&logo=qt&logoColor=white" alt="PyQt5 HUD">
  <img src="https://img.shields.io/badge/AI-Google%20Gemini%20SDK-818CF8?style=for-the-badge&logo=google-gemini&logoColor=white" alt="Gemini AI">
  <img src="https://img.shields.io/badge/TTS-Edge--TTS%20%7C%20Piper-10B981?style=for-the-badge" alt="Neural TTS">
  <img src="https://img.shields.io/badge/Memory-SQLite3-0F766E?style=for-the-badge&logo=sqlite&logoColor=white" alt="SQLite3">
</p>

<p align="center">
  A modular, cross-platform AI desktop voice assistant featuring a translucent <b>PyQt5 Tactical Core HUD</b>, <b>Google Gemini function calling</b>, <b>persistent SQLite memory</b>, and <b>multilingual Indian neural speech</b> (English, Hinglish, Hindi, and Marathi) with offline fallback.
</p>

<p align="center">
  <img src="assets/youth-hud-demo.gif" alt="YOUTH Tactical Core HUD Live State Demo" width="760">
</p>

---

## 📖 Overview

**YOUTH** combines natural conversational AI, hands-free voice control, silent text command input, and cross-platform desktop automation (tested on **Kali Linux** and **Windows**).

Instead of blocking the interface inside a single script, the application runs three dedicated, thread-safe `QThread` workers (`VoiceListenerThread`, `CommandRouter`, and `TTSEngine`) connected to a frameless dark-glass HUD over PyQt signals.

---

## ✨ Key Features

- **🎨 J.A.R.V.I.S. Tactical Core HUD (`ui/`):**
  - Borderless dark translucent glass overlay (`760×480` dual-pane, collapses to `410×480` solo orb via **Drawer ▾**)
  - Custom 60 FPS `QPainter` arc-reactor visualizer reacting dynamically to live microphone RMS and TTS speech cadence (`IDLE`, `LISTENING`, `THINKING`, `SPEAKING`)
  - Collapsible **Comms Log** chat bubbles, quick-action pill buttons (`Top News`, `Screenshot`, `System Info`, `Open Camera`), text command bar, and system tray persistence (`QSystemTrayIcon`)
- **🧠 Gemini AI Brain & Tool Calling (`core/brain.py`):**
  - Powered by the official `google-genai` SDK (`genai.Client`) with automatic function calling across **20 modular desktop, web, file, and memory tools**
  - Automatic 404 model discovery (`gemini-3.5-flash-lite` / active Flash models) and seamless fallback to the deterministic offline rule-based router when disconnected
- **💾 Persistent SQLite Personalization (`core/database.py`, `core/memory.py`):**
  - Stores user name, preferred language, favorite apps/folders, custom notes (`user_profile` table), and persistent `conversation_history` in `data/youth_memory.db`
- **🗣️ Multilingual Neural TTS (`core/tts.py`):**
  - Primary online neural voices via `edge-tts` + `pygame.mixer` with automatic Devanagari/Marathi detection:
    - **English / Hinglish:** `en-IN-NeerjaNeural`
    - **Hindi (Devanagari):** `hi-IN-SwaraNeural`
    - **Marathi (Devanagari):** `mr-IN-AarohiNeural`
  - **Offline neural fallback:** `piper-tts` (`en_GB-alba-medium`, auto-downloaded into `models/tts/` on first use) with pure-Python Devanagari-to-Latin transliteration, plus `espeak-ng` / `pyttsx3` / Windows PowerShell backups
- **🎤 Resilient Cross-Platform Microphone Input (`core/speech.py`):**
  - Pure-Python RMS metering (`~31 FPS`) with `PyAudio` multi-device/mono-stereo probing, `sounddevice`, and Linux PipeWire/Pulse/ALSA (`pw-record`, `parecord`, `arecord`) fallback
- **🛡️ Safety & Desktop Automation (`skills/`):**
  - Mandatory two-step voice/text confirmation before system **shutdown** or **restart**
  - File and folder creation (`Desktop`, `Documents`, `Downloads`, `Home`, or custom paths)
  - Google search, website opener (`GitHub`, `Gmail`, `ChatGPT`, `YouTube`, `Gemini`, `WhatsApp`, or any URL), cross-platform app launcher (`VS Code`, `Chrome`, `Firefox`, `Terminal`, `Mousepad`/`Notepad`, `VLC`, `Calculator`, `Thunar`/`Explorer`), isolated OpenCV webcam preview (`ESC` to close), screenshots, NewsAPI headlines, Wikipedia, WikiHow, YouTube playback, geolocation, and jokes

---

## 🖼️ Output UI Preview

<p align="center">
  <img src="assets/youth-hud-preview.png" alt="YOUTH Tactical Core Dual-Pane HUD Output UI" width="760">
</p>

| State | Visual Indicator | Trigger |
| :--- | :--- | :--- |
| **IDLE** | Dim slate-cyan breathing ring | Mic paused (`Mic: OFF`) or text-only standby |
| **LISTENING** | Bright cyan reactive ticks & waveform | Active microphone capture + live RMS telemetry |
| **THINKING** | Spinning sky-to-purple gradient arc | Gemini AI reasoning or skill execution |
| **SPEAKING** | Emerald & purple harmonic wave | Neural voice output (`edge-tts` / `piper-tts`) |

---

## 🛠️ Tech Stack

| Layer | Technologies |
| :--- | :--- |
| **GUI & Rendering** | `PyQt5`, `QPainter`, QSS Glass Theme, `QSystemTrayIcon` |
| **AI & Memory** | `google-genai`, `sqlite3` (`data/youth_memory.db`), `python-dotenv` |
| **Speech Input** | `SpeechRecognition`, `PyAudio`, `pw-record` / `parecord` / `arecord` |
| **Speech Output** | `edge-tts`, `piper-tts`, `onnxruntime`, `pygame` / `pygame-ce`, `espeak-ng`, `pyttsx3` |
| **Automation & Web** | `requests`, `wikipedia`, `pywikihow`, `pywhatkit`, `pyjokes`, `pyautogui`, `opencv-python`, `psutil` |

---

## 📂 Project Structure

```text
Voice-Asistant-Youth/
├── main.py                     # Application entry point & cross-thread signal wiring
├── config.py                   # Centralized .env configuration & cross-platform app targets
├── requirements.txt            # Python dependencies
├── .env.example                # Environment variable template
├── .gitignore                  # Excludes .env, data/, models/, screenshots/, caches
├── README.md
│
├── assets/
│   ├── youth-hud-demo.gif      # Animated state preview of the Tactical Core HUD
│   └── youth-hud-preview.png   # High-resolution static UI capture
│
├── core/
│   ├── __init__.py
│   ├── states.py               # AssistantState enum (IDLE, LISTENING, THINKING, SPEAKING)
│   ├── database.py             # Thread-safe SQLite storage (user_profile & conversation_history)
│   ├── memory.py               # Memory facade & Gemini profile tools
│   ├── brain.py                # GeminiBrain & 20 automatic function-calling tools
│   ├── router.py               # CommandRouter with power confirmation & offline fallback
│   ├── speech.py               # VoiceListenerThread with live RMS & Linux/Windows backends
│   └── tts.py                  # TTSEngine (Edge-TTS multilingual + Piper offline fallback)
│
├── skills/
│   ├── __init__.py
│   ├── file_skills.py          # Cross-platform create_folder & create_file
│   ├── system_skills.py        # System info, IP lookup, app launcher, power actions
│   ├── utility_skills.py       # Time, greeting, jokes, screenshots, camera launcher
│   ├── camera_runner.py        # Isolated OpenCV webcam process (prevents Qt plugin clash)
│   └── web_skills.py           # Google search, websites, Wikipedia, WikiHow, YouTube, News, Geo
│
└── ui/
    ├── __init__.py
    ├── main_window.py          # Frameless dual-pane YouthHudWindow & tray icon
    ├── visualizer.py           # 60 FPS QPainter TacticalCoreVisualizer orb
    └── styles.qss              # Dark-mode translucent glass stylesheet
```

---

## 🚀 Installation & Setup

### 1. Clone the Repository
```bash
git clone https://github.com/santosh23i/Voice-Asistant-Youth.git
cd Voice-Asistant-Youth
```

### 2. System Packages (Linux / Kali)
```bash
sudo apt-get update && sudo apt-get install -y portaudio19-dev espeak-ng scrot
```

### 3. Create Virtual Environment & Install Python Packages
```bash
python3 -m venv .venv
source .venv/bin/activate      # On Windows: .venv\Scripts\activate
pip install -r requirements.txt
```
*(If using **Python 3.13/3.14** and `piper-tts` raises an older `onnxruntime` version conflict, run `pip install numpy onnxruntime && pip install --no-deps piper-tts`, then `pip install -r requirements.txt`.)*

### 4. Configure `.env`
```bash
cp .env.example .env
```
Edit `.env` and add your keys/preferences:
- `GEMINI_API_KEY` — Your Google AI Studio or Google Cloud Gemini API key
- `GEMINI_MODEL` — Default `gemini-3.5-flash-lite` (auto-recovers via `models.list()` if unavailable)
- `NEWS_API_KEY` — Optional key from [newsapi.org](https://newsapi.org/) for top headlines
- `EDGE_TTS_VOICE_EN` / `EDGE_TTS_VOICE_HI` / `EDGE_TTS_VOICE_MR` — Neural voice IDs
- `SPEECH_LANGUAGE` — Default `en-in` (or `hi-IN`, `mr-IN`)

### 5. Run YOUTH
```bash
python main.py
```

---

## 🎙️ Example Voice & Text Commands

| Category | Example Commands |
| :--- | :--- |
| **Personalization** | `"Remember my name is Santosh"` · `"What do you know about me?"` · `"Forget my favorite app"` |
| **Multilingual Chat** | `"नमस्ते, आज का समय बताओ"` (Hindi) · `"मराठीत एक जोक सांग"` (Marathi) · `"Explain Python decorators briefly"` |
| **Files & Folders** | `"Create a folder named projects on desktop"` · `"Create a file notes.txt in documents"` |
| **Web & Search** | `"Search Google for FastAPI tutorials"` · `"Open GitHub"` · `"Open chatgpt.com"` · `"Wikipedia Alan Turing"` |
| **Apps & Media** | `"Open VS Code"` · `"Open terminal"` · `"Play Lo-fi beats on YouTube"` · `"Open camera"` |
| **System & Safety** | `"System info"` · `"Take a screenshot"` · `"Top news"` · `"Shutdown system"` *(requires `"yes"`/`"no"` confirmation)* |
| **Standby / Tray** | `"Now you can sleep"` *(mutes mic)* · `"Bye"` *(minimizes to system tray)* |

---

## 🤝 Contributing

Contributions are welcome!

1. Fork the repository.
2. Create a feature branch (`git checkout -b feature/your-feature`).
3. Commit your changes and open a Pull Request.

---

## 👨‍💻 Author

**Santosh Ingle**
- GitHub: https://github.com/santosh23i

---

## 📄 License

This project is intended for educational and learning purposes.
