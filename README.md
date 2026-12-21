# JARVIS | Windows Desktop Voice Assistant

A personal Windows desktop voice assistant built with Python. JARVIS combines voice interaction, AI-powered responses, desktop automation, browser control, and a custom desktop interface.

## Features

- **Voice interaction:** Wake-word detection, speech input, text-to-speech, and push-to-talk.
- **AI integration:** AI-powered responses through supported providers, including Groq.
- **Desktop automation:** Open applications, control system functions, manage text input, and interact with Windows.
- **Browser automation:** Browser sessions, web interaction, and WhatsApp-related automation.
- **Drawing:** Voice-controlled drawing actions using Windows Paint.
- **Dictation:** Start and stop voice dictation.
- **Screen assistance:** Screen inspection and AI vision-based assistance.
- **Custom interface:** Desktop HUD, terminal interface, dock, and voice visual elements.
- **Gesture controls:** Camera-based hand gesture recognition and actions.
- **Offline speech recognition:** Optional local speech recognition using Faster-Whisper.

## Project Structure

```text
JARVIS/
├── ai/                 # AI providers and agent logic
├── assets/             # Icons and image assets
├── automation/         # Windows and desktop automation
├── browser/            # Browser-related functionality
├── core/               # Configuration, logging, memory and secrets
├── gesture/             # Gesture recognition and controls
├── skills/              # JARVIS skills and commands
├── tests/               # Project tests
├── tools/               # Development utilities
├── ui/                  # Desktop UI, HUD and terminal
├── voice/               # Speech input, output and wake word
├── main.py              # Main application entry point
├── JARVIS.bat           # Main launcher
├── setup.bat            # Initial setup
├── run.bat              # Run JARVIS
├── requirements.in      # Direct dependencies
├── requirements.lock    # Locked dependencies
└── README.md
```

## Requirements

- Windows 10 or later
- Python 3.11 recommended
- Microphone and speakers
- Internet connection for cloud-based AI and online services

Some features require additional Windows permissions, supported hardware, or external service credentials.

## Installation

### 1. Clone the repository

```powershell
git clone YOUR_REPOSITORY_URL
cd JARVIS
```

### 2. Run the setup

Double-click:

```text
setup.bat
```

This creates the Python virtual environment, installs the locked dependencies, and downloads the wake-word model.

### 3. Start JARVIS

Double-click:

```text
JARVIS.bat
```

Alternatively, run:

```powershell
run.bat
```

To run the diagnostic check:

```powershell
run.bat --check
```

## AI Configuration

JARVIS supports AI-powered functionality through configured AI providers.

Add your own API credentials through the JARVIS settings interface. The project uses Windows Credential Manager through Python's `keyring` package for secret storage.

**Never commit API keys, passwords, tokens, or personal configuration files to GitHub.**

Runtime configuration is stored outside the repository:

```text
%APPDATA%\Jarvis\config.json
```

## Optional Offline Speech Recognition

JARVIS supports optional offline speech recognition using Faster-Whisper.

After completing the main setup, run:

```text
install_offline_stt.bat
```

Inside the JARVIS terminal:

```text
/stt offline
```

To switch back to cloud speech recognition:

```text
/stt cloud
```

The first offline use downloads the required speech model.

## Terminal Controls

The terminal interface documents these controls:

| Key | Action |
|---|---|
| Right Ctrl | Push-to-talk |
| Esc | Stop |
| F3 | Dock / undock |
| F4 | Pin interface |
| Ctrl + Q | Quit |

Additional commands include `/key` for storing a Groq API key and `/stt` for speech recognition mode.

## Security and Privacy

- API credentials are stored using Windows Credential Manager.
- Local configuration and runtime state are kept outside the source repository.
- Virtual environments, temporary files, logs, and personal settings should not be committed.
- Users should supply their own API credentials.

## Development

Install the main dependencies using the provided setup script.

The project includes a `tests/` directory containing automated tests for different components and features.

## Project Status

JARVIS is an evolving personal desktop assistant project. Features, integrations, and interface components may change as development continues.

## License

Add your chosen open-source license before publishing or accepting contributions.
