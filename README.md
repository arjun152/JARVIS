<div align="center">

<img src="assets/jarvis_mark.png" width="150" alt="JARVIS logo">

# JARVIS

### Intelligence at your command.

**A Windows desktop AI assistant.**

Voice · Vision · Gestures · Automation · Intelligence

[![CI](https://github.com/arjun152/JARVIS/actions/workflows/ci.yml/badge.svg)](https://github.com/arjun152/JARVIS/actions/workflows/ci.yml)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?style=flat-square)](https://www.microsoft.com/windows)
[![Python](https://img.shields.io/badge/Python-3.11+-3776AB?style=flat-square&logo=python&logoColor=white)](https://www.python.org/)
[![License](https://img.shields.io/badge/License-MIT-white?style=flat-square)](LICENSE)
[![Last commit](https://img.shields.io/github/last-commit/arjun152/JARVIS?style=flat-square)](https://github.com/arjun152/JARVIS/commits/main)
[![Code style: Ruff](https://img.shields.io/endpoint?url=https://raw.githubusercontent.com/astral-sh/ruff/main/assets/badge/v2.json&style=flat-square)](https://github.com/astral-sh/ruff)

[Explore Features](#features) · [Installation](#installation) · [Configuration](#configuration)

</div>

---

## Demo



https://github.com/user-attachments/assets/d86b3f2e-6f07-4b75-8ec8-0cbf427641e3



---

## The Interface

JARVIS brings AI assistance, voice interaction, visual intelligence and desktop automation into one unified Windows experience.

<div align="center">

### Main Interface

<img src="assets/screenshots/main-interface.png" width="100%" alt="JARVIS main desktop interface">

### Gesture Interface

<img src="assets/screenshots/gesture-interface.png" width="100%" alt="JARVIS gesture interface">

### JARVIS Terminal

<img src="assets/screenshots/terminal-interface.png" width="100%" alt="JARVIS terminal interface">

</div>

---

## Overview

JARVIS is a Python-based Windows desktop assistant designed to make everyday computer interaction more natural, intelligent and productive.

Instead of relying on separate applications for different tasks, JARVIS brings multiple capabilities together through a modular architecture and a custom desktop environment.

It combines:

- AI-powered natural language assistance.
- Voice recognition, wake-word detection and speech synthesis.
- Smart voice-activated desktop pill.
- Adaptive animated globe with performance controls.
- Camera-based hand gesture recognition.
- Screen inspection and AI vision assistance.
- Windows desktop and application automation.
- Browser and WhatsApp-related automation.
- Voice-controlled drawing and dictation.
- Custom HUD, terminal and dock.
- Optional offline speech recognition.

## Features

### 01. AI-Powered Assistance

JARVIS integrates supported AI providers, including Groq, to process natural language requests and generate contextual responses.

- AI-powered conversations.
- Natural language command processing.
- Contextual assistance.
- Provider-based AI integration.
- Screen-related AI assistance.

### 02. Voice Interaction

Interact with JARVIS through speech rather than relying entirely on keyboard input.

- Wake-word detection.
- Speech-to-text processing.
- Text-to-speech responses.
- Push-to-talk interaction.
- Voice-controlled commands.
- Configurable speech recognition modes.

**Push-to-talk:** `Right Ctrl`

Wake-word detection is disabled by default. Enable it in the voice configuration to use the "Hey JARVIS" activation phrase.

### 03. Smart Desktop Pill

The JARVIS pill provides a compact interface for voice activity without remaining permanently visible.

- Hidden by default.
- Appears when the configured voice trigger activates JARVIS.
- Remains visible during listening, processing and speech output.
- Can remain visible while a conversation is active.
- Automatically disappears after activity ends.
- Right-click to hide it until the next voice command.
- Supports configurable visibility modes.
- Can minimize the JARVIS window when a voice command starts. Typing does not trigger minimization.

The pill supports configurable visibility behavior through the `capsule` section of the configuration file.

Example configuration:

```json
{
  "capsule": {
    "show_on": "voice"
  }
}
```

Supported visibility settings:

| Setting | Behaviour |
|---|---|
| `wake` | Show after the configured wake-word trigger |
| `voice` | Show for voice commands, including Right Ctrl and microphone activation |
| `always` | Keep the pill visible |

The default mode is `wake`. Wake-word detection itself is disabled by default, so enable it in the voice configuration if you want to activate JARVIS by saying "Hey JARVIS".

The pill also supports an `enabled` setting and configurable idle display duration.

### 04. Adaptive Animated Globe

The animated globe uses adjustable performance modes to balance visual smoothness and resource usage.

Terminal commands:

| Command | Behaviour |
|---|---|
| `/perf auto` | Automatically adapts performance to the PC |
| `/perf high` | Selects the smoothest mode, targeting 60 FPS |
| `/perf low` | Selects the lightest CPU usage mode |

Actual rendering performance depends on hardware, system load and rendering conditions.

### 05. Gesture Recognition

JARVIS includes a camera-based hand gesture recognition system powered by computer vision.

- Real-time hand tracking.
- Hand landmark detection.
- Gesture classification.
- Gesture-based desktop controls.
- Middle-pinch gesture support.
- Camera source handling and fallback logic.

### 06. Screen Assistance

JARVIS includes screen inspection and AI vision-based assistance for supported workflows.

### 07. Desktop Automation

Interact with supported Windows applications and automate desktop operations.

- Application launching and management.
- Keyboard interactions.
- Text input automation.
- System-level interactions.
- Supported desktop workflows.

### 08. Browser Automation

Browser-related functionality provides supported web interactions and automation workflows.

- Browser sessions.
- Web interaction.
- Browser automation.
- WhatsApp-related automation.

### 09. Voice-Controlled Drawing

JARVIS supports voice-controlled drawing actions through Windows Paint.

### 10. Dictation

Convert speech into text through supported dictation controls.

### 11. Offline Speech Recognition

Optional offline speech recognition is supported through Faster-Whisper.

After installing the optional dependencies and downloading the required model, supported speech-processing tasks can run locally.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application |
| Groq and supported AI providers | AI assistance |
| Speech recognition libraries | Voice input |
| Text-to-speech libraries | Voice output |
| MediaPipe | Hand landmark detection |
| OpenCV | Camera and image processing |
| Faster-Whisper | Optional offline speech recognition |
| Tkinter | Desktop interface |
| Keyring | Secure credential storage |
| Windows APIs and automation libraries | Desktop interaction |
| Git and GitHub | Version control and hosting |

The exact dependencies and integrations are defined by the project's dependency files.

## Architecture

JARVIS follows a modular architecture that separates different application responsibilities.

```text
                         JARVIS
                            |
             +--------------+--------------+
             |                             |
         AI ENGINE                    VOICE SYSTEM
             |                             |
       AI Providers                  Speech Input
       Agent Logic                   Wake Word
       AI Responses                  Speech Output
             |                             |
             +--------------+--------------+
                            |
                        CORE SYSTEM
                            |
          +-----------------+-----------------+
          |                 |                 |
      AUTOMATION          BROWSER           GESTURES
          |                 |                 |
      Windows             Web              Camera
      Control            Actions         Recognition
          |                 |                 |
          +-----------------+-----------------+
                            |
                       USER INTERFACE
                            |
                 HUD / Pill / Terminal / Dock
```

## Project Structure

```text
JARVIS/
│
├── ai/                 # AI providers, agents and response logic
├── assets/             # Icons, images and interface assets
├── automation/         # Windows and desktop automation
├── browser/            # Browser-related functionality
├── core/               # Configuration, logging, memory and secrets
├── gesture/            # Camera-based gesture recognition
├── skills/             # JARVIS skills and commands
├── tests/              # Automated tests
├── tools/              # Development utilities
├── ui/                 # HUD, pill, terminal and interface
├── voice/              # Speech input, output and wake-word detection
│
├── main.py             # Main application entry point
├── JARVIS.bat          # Main application launcher
├── setup.bat           # Initial environment setup
├── run.bat             # Application runner
│
├── requirements.in     # Direct dependencies
├── requirements.lock   # Locked dependencies
│
└── README.md
```

---

## Requirements

### Hardware

- Windows-compatible computer.
- Microphone for voice interaction.
- Speakers or headphones for audio responses.
- Camera for gesture recognition.
- Internet connection for cloud-based AI services.

### Software

- Windows 10 or later.
- Python 3.11 or later recommended.
- Git.
- Required Python packages.

Some features may require additional hardware, Windows permissions or external service credentials.

## Installation

### 1. Clone the repository

Open PowerShell:

```powershell
git clone https://github.com/arjun152/JARVIS.git
```

Navigate to the project directory:

```powershell
cd JARVIS
```

### 2. Set up the environment

Run the setup script:

```powershell
.\setup.bat
```

The setup script prepares the Python virtual environment, installs the locked dependencies and downloads the wake-word model.

### 3. Launch JARVIS

```powershell
.\JARVIS.bat
```

Alternatively:

```powershell
.\run.bat
```

### 4. Run diagnostics

```powershell
.\run.bat --check
```

---

## Configuration

JARVIS stores runtime configuration separately from the source repository.

**Configuration directory:**

```text
%APPDATA%\Jarvis\
```

**Configuration file:**

```text
%APPDATA%\Jarvis\config.json
```

Configuration and credentials should be managed through the application's supported settings interface.

Do not publish personal configuration files or credentials.

## AI Integration

JARVIS supports AI-powered functionality through configured providers, including Groq.

To configure an AI provider:

1. Launch JARVIS.
2. Open the supported settings interface.
3. Configure your preferred AI provider.
4. Add your own API credentials.
5. Save the configuration.

### Credential Storage

JARVIS uses Python's `keyring` package with Windows Credential Manager for supported secret storage.

This keeps API credentials separate from public source code.

Users must supply their own API credentials. Availability and functionality depend on the selected provider and its service limits.

## Voice Interaction

| Feature | Description |
|---|---|
| Wake Word | Activate supported voice interaction |
| Push-to-Talk | Trigger speech input manually |
| Speech Recognition | Convert spoken commands into text |
| Text-to-Speech | Generate spoken responses |
| Dictation | Enter text through speech |
| Offline STT | Optional local speech recognition |

### Push-to-Talk

Default shortcut:

```text
Right Ctrl
```

Voice commands can also be initiated through supported microphone controls.

## Gesture Recognition

The gesture system uses camera input and computer vision to identify supported hand gestures.

Its main components include:

- Camera initialization and frame capture.
- Hand landmark detection.
- Gesture classification.
- Gesture-to-action mapping.
- Gesture processing and control logic.

Implementation:

```text
gesture/
```

Automated gesture tests are located inside:

```text
tests/
```

Camera availability, lighting, positioning and processing performance can influence recognition quality.

## Desktop Automation

The automation module provides functionality for interacting with supported Windows applications and desktop operations.

Its responsibilities include:

- Application management.
- Keyboard interactions.
- Text input automation.
- System-level controls.
- Supported desktop workflows.

Implementation:

```text
automation/
```

## Browser Automation

JARVIS includes a browser module for supported web-related interactions and automation workflows.

Implementation:

```text
browser/
```

Browser automation may depend on browser availability, configuration and supported integrations.

## Offline Speech Recognition

JARVIS supports optional offline speech recognition using Faster-Whisper.

### Install

```powershell
.\install_offline_stt.bat
```

### Enable offline recognition

Inside the JARVIS terminal:

```text
/stt offline
```

### Switch to cloud recognition

```text
/stt cloud
```

The required speech model is downloaded during its first offline use.

Offline recognition may require additional storage and processing resources.

---

## Terminal Controls

### Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| Right Ctrl | Push-to-talk |
| Esc | Stop |
| F3 | Dock / Undock |
| F4 | Pin interface |
| Ctrl + Q | Quit |

### Terminal Commands

| Command | Description |
|---|---|
| `/key` | Store a Groq API key |
| `/stt offline` | Switch to offline speech recognition |
| `/stt cloud` | Switch to cloud speech recognition |
| `/perf auto` | Automatically adapt performance |
| `/perf high` | Select the smoothest performance mode |
| `/perf low` | Select the lowest-resource performance mode |

Available commands may vary depending on the current application configuration.

---

## Security and Privacy

Security is important for an application that interacts with AI services, desktop applications and user data.

JARVIS follows these practices:

- API credentials are stored using Windows Credential Manager through `keyring`.
- Runtime configuration is stored outside the source repository.
- Sensitive local settings are excluded through `.gitignore`.
- Users provide their own external API credentials.
- Temporary files, virtual environments and local runtime data should not be committed.

### Important Security Notice

JARVIS includes desktop and browser automation capabilities.

Review the permissions and behavior of automation features before using them. Only configure trusted AI providers and external services.

Never publish:

- API keys.
- Authentication tokens.
- Passwords.
- Personal configuration files.
- Private browser data.
- Sensitive local documents.

## Development and Testing

JARVIS is structured to support independent development and testing of its modules.

Automated tests are located inside:

```text
tests/
```

### Run a specific test module

For example, gesture recognition tests:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_gestures -v
```

### Run the full test suite

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Some tests may require additional hardware, external services or a compatible Windows environment.

Every push to `main` also runs the lint and test checks automatically on GitHub Actions (see the CI badge at the top).

See [Manual Testing Documentation](docs/MANUAL_TESTING.md) for additional testing guidance.

## Troubleshooting

### JARVIS does not start

- Verify that Python is installed.
- Ensure the setup script completed successfully.
- Check that the virtual environment exists.
- Run the diagnostic command.

```powershell
.\run.bat --check
```

### Microphone is not detected

- Check Windows microphone permissions.
- Verify the default recording device.
- Ensure no other application is exclusively using the microphone.

### AI responses are not working

- Verify your API provider configuration.
- Check your internet connection.
- Confirm that your API credentials are valid.
- Check provider availability and usage limits.

### Gesture recognition is not working

- Verify camera permissions.
- Ensure the camera is available.
- Check lighting conditions.
- Keep your hand visible within the camera frame.

### Offline speech recognition is not working

- Verify that optional dependencies are installed.
- Ensure the speech model has downloaded successfully.
- Check available disk space and system memory.

### Animated globe is lagging

- Try `/perf auto` for automatic adjustment.
- Use `/perf low` if processor usage is too high.
- Use `/perf high` if your system has sufficient resources.

---

## Project Status

**JARVIS is an actively evolving personal desktop assistant project.**

Development focuses on improving:

- Modularity and maintainability.
- AI capabilities.
- Voice interaction.
- Gesture recognition.
- Desktop and browser automation.
- Interface responsiveness.
- Performance and reliability.

Features, integrations and interface components may change as development continues.

## Future Development

Potential areas of continued development include:

- Improved AI agent capabilities.
- Expanded desktop automation.
- More gesture recognition controls.
- Enhanced voice interaction.
- Improved context and memory management.
- Additional browser integrations.
- Performance and reliability improvements.
- Further desktop interface enhancements.

## Contributing

Suggestions, bug reports and improvements are welcome.

If you would like to contribute:

1. Fork the repository.
2. Create a feature branch.
3. Implement your changes.
4. Test the affected functionality.
5. Submit a pull request with a clear description.

Please avoid including API credentials, personal data or other sensitive information in contributions.

## License

JARVIS is distributed under the **MIT License**.

You are free to use, modify, distribute and build upon this software under the terms of the license.

See [LICENSE](LICENSE) for the complete license text.

---

<div align="center">

<img src="assets/jarvis_mark.png" width="85" alt="JARVIS">

**JARVIS**

*Intelligence at your command.*

Built with Python, AI, automation and a vision for a more intelligent desktop experience.

[GitHub Repository](https://github.com/arjun152/JARVIS)

</div>
