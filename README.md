# JARVIS | Windows Desktop AI Assistant

**An intelligent desktop assistant that brings AI, voice interaction, automation, and gesture control together in one Windows application.**

JARVIS is a Python-based Windows desktop assistant designed to make everyday computer interaction more natural, accessible, and productive. It combines AI-powered assistance, speech processing, desktop automation, browser interaction, camera-based gesture recognition, and a custom desktop interface within a modular architecture.

The project focuses on integrating multiple capabilities into a unified desktop environment rather than relying on separate applications for every task.

**Repository:** [github.com/arjun152/JARVIS](https://github.com/arjun152/JARVIS)

---

## Table of Contents

- [Overview](#overview)
- [Features](#features)
- [Technology Stack](#technology-stack)
- [Architecture](#architecture)
- [Project Structure](#project-structure)
- [Requirements](#requirements)
- [Installation](#installation)
- [Configuration](#configuration)
- [AI Integration](#ai-integration)
- [Voice Interaction](#voice-interaction)
- [Gesture Recognition](#gesture-recognition)
- [Desktop Automation](#desktop-automation)
- [Browser Automation](#browser-automation)
- [Offline Speech Recognition](#offline-speech-recognition)
- [Terminal Controls](#terminal-controls)
- [Security and Privacy](#security-and-privacy)
- [Development and Testing](#development-and-testing)
- [Troubleshooting](#troubleshooting)
- [Project Status](#project-status)
- [Future Development](#future-development)
- [Contributing](#contributing)
- [License](#license)

---

## Overview

JARVIS is built around the idea of a desktop environment that can understand commands, respond intelligently, and perform useful actions.

It combines several independent modules into one application:

- AI-powered natural language interaction.
- Voice recognition and speech synthesis.
- Windows desktop and application automation.
- Browser interaction and web-related tasks.
- Camera-based hand gesture recognition.
- Screen inspection and AI vision assistance.
- Voice-controlled drawing and dictation.
- A custom desktop HUD, terminal, and dock interface.

The application follows a modular design, allowing individual components to be maintained, extended, and improved independently.

---

## Features

### 1. AI-Powered Assistance

JARVIS integrates supported AI providers to process natural language requests and generate contextual responses.

Capabilities include:

- AI-powered conversations.
- Natural language command processing.
- Contextual assistance.
- Provider-based AI integration.
- Screen-related AI assistance.

### 2. Voice Interaction

Interact with JARVIS using speech instead of relying entirely on keyboard input.

Features include:

- Wake-word detection.
- Speech-to-text processing.
- Text-to-speech responses.
- Push-to-talk interaction.
- Voice-controlled commands.
- Configurable speech recognition modes.

### 3. Desktop Automation

JARVIS can interact with the Windows environment and automate supported desktop tasks.

Features include:

- Application launching.
- System-level interactions.
- Keyboard and text automation.
- Desktop command execution.
- Automation through modular skills.

### 4. Browser Automation

Browser-related functionality allows JARVIS to interact with supported browser workflows.

Features include:

- Browser sessions.
- Web interaction.
- Browser automation.
- WhatsApp-related automation.

### 5. Gesture Recognition

JARVIS includes camera-based hand gesture recognition.

The gesture module uses computer vision to detect hand landmarks and classify supported gestures.

Features include:

- Real-time hand tracking.
- Gesture classification.
- Gesture-based desktop controls.
- Middle-pinch gesture support.
- Camera source handling and fallback logic.

### 6. Screen Assistance

JARVIS includes screen inspection and AI vision-based assistance for supported workflows.

### 7. Voice-Controlled Drawing

JARVIS supports voice-controlled drawing actions through Windows Paint.

### 8. Dictation

Use speech recognition to enter text through dictation controls.

### 9. Custom Desktop Interface

JARVIS includes a custom interface designed around a technical desktop assistant aesthetic.

Interface components include:

- Desktop HUD.
- Terminal interface.
- Dock.
- Voice visual elements.
- Application controls.

### 10. Offline Speech Recognition

Optional offline speech recognition is supported through Faster-Whisper, allowing supported speech-processing tasks to run locally after the required model is downloaded.

---

## Technology Stack

| Technology | Purpose |
|---|---|
| Python | Core application development |
| Groq and supported AI providers | AI-powered assistance |
| Speech recognition libraries | Voice input |
| Text-to-speech libraries | Voice responses |
| MediaPipe | Hand landmark detection |
| OpenCV | Camera and image processing |
| Faster-Whisper | Optional offline speech recognition |
| Tkinter | Desktop interface |
| Keyring | Secure credential storage |
| Windows APIs and automation libraries | Desktop interaction |
| Git | Version control |
| GitHub | Source code hosting |

*The exact dependencies and integrations are defined by the project's dependency files.*

---

## Architecture

JARVIS follows a modular architecture in which different responsibilities are separated into dedicated components.

```text
                   JARVIS
                      |
          +-----------+-----------+
          |                       |
      AI ENGINE               VOICE SYSTEM
          |                       |
    AI Providers             Speech Input
    Agent Logic              Wake Word
    AI Responses             Speech Output
          |                       |
          +-----------+-----------+
                      |
                CORE SYSTEM
                      |
          +-----------+-----------+
          |           |           |
      AUTOMATION   BROWSER     GESTURES
          |           |           |
       Windows       Web       Camera
       Control     Actions    Recognition
          |           |           |
          +-----------+-----------+
                      |
                 USER INTERFACE
                      |
              HUD / Terminal / Dock
```

Individual modules communicate through the application's core logic and supported interfaces.

---

## Project Structure

```text
JARVIS/
│
├── ai/
│   └── AI providers, agents and response logic
│
├── assets/
│   └── Icons, images and interface assets
│
├── automation/
│   └── Windows and desktop automation
│
├── browser/
│   └── Browser-related functionality
│
├── core/
│   └── Configuration, logging, memory and secrets
│
├── gesture/
│   └── Camera-based gesture recognition
│
├── skills/
│   └── JARVIS skills and commands
│
├── tests/
│   └── Automated tests
│
├── tools/
│   └── Development utilities
│
├── ui/
│   └── Desktop HUD, terminal and interface
│
├── voice/
│   └── Speech input, output and wake-word detection
│
├── main.py
│   └── Main application entry point
│
├── JARVIS.bat
│   └── Main application launcher
│
├── setup.bat
│   └── Initial environment setup
│
├── run.bat
│   └── Application runner
│
├── requirements.in
│   └── Direct dependencies
│
├── requirements.lock
│   └── Locked dependencies
│
└── README.md
    └── Project documentation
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
- Python 3.11 recommended.
- Git.
- Required Python packages.

Some features may require additional hardware, Windows permissions, or external service credentials.

---

## Installation

### Step 1: Clone the Repository

Open PowerShell and execute:

```powershell
git clone https://github.com/arjun152/JARVIS.git
```

Navigate to the project directory:

```powershell
cd JARVIS
```

### Step 2: Set Up the Environment

Run the setup script:

```powershell
.\setup.bat
```

The setup script is responsible for preparing the Python virtual environment, installing the locked dependencies, and downloading the wake-word model.

### Step 3: Launch JARVIS

Run:

```powershell
.\JARVIS.bat
```

Alternatively:

```powershell
.\run.bat
```

### Step 4: Run Diagnostics

To execute the application's diagnostic check:

```powershell
.\run.bat --check
```

---

## Configuration

JARVIS uses external runtime configuration to keep personal settings separate from the source code.

The Windows runtime configuration directory is:

```text
%APPDATA%\Jarvis\
```

The configuration file is:

```text
%APPDATA%\Jarvis\config.json
```

Configuration and credentials should be managed through the application's supported settings interface.

Do not manually publish personal configuration files or credentials.

---

## AI Integration

JARVIS supports AI-powered functionality through configured providers, including Groq.

To configure AI functionality:

1. Launch JARVIS.
2. Open the supported settings interface.
3. Configure your preferred AI provider.
4. Add your own API credentials.
5. Save the configuration.

### Credential Storage

JARVIS uses Python's `keyring` package with Windows Credential Manager for supported secret storage.

This keeps API credentials separate from the public source code.

Users must supply their own API credentials. Availability and functionality depend on the selected provider and its service limits.

---

## Voice Interaction

JARVIS supports multiple voice interaction mechanisms.

| Feature | Description |
|---|---|
| Wake Word | Activate supported voice interaction |
| Push-to-Talk | Trigger speech input manually |
| Speech Recognition | Convert spoken commands into text |
| Text-to-Speech | Generate spoken responses |
| Dictation | Enter text through speech |
| Offline STT | Optional local speech recognition |

### Push-to-Talk

The default push-to-talk shortcut is:

```text
Right Ctrl
```

Other keyboard shortcuts are listed in the terminal controls section.

---

## Gesture Recognition

JARVIS includes a dedicated gesture recognition module.

The gesture system uses camera input and computer vision to identify supported hand gestures.

Its main components include:

- Camera initialization and frame capture.
- Hand landmark detection.
- Gesture classification.
- Gesture-to-action mapping.
- Gesture processing and control logic.

The implementation is organized inside:

```text
gesture/
```

Automated gesture tests are located inside:

```text
tests/
```

Camera availability, lighting, positioning, and processing performance can influence recognition quality.

---

## Desktop Automation

The automation module provides functionality for interacting with supported Windows applications and desktop operations.

Its responsibilities include:

- Application management.
- Keyboard interactions.
- Text input automation.
- System-level controls.
- Supported desktop workflows.

Automation functionality is organized inside:

```text
automation/
```

---

## Browser Automation

JARVIS includes a browser module for supported web-related interactions and automation workflows.

The browser functionality is organized inside:

```text
browser/
```

Browser automation may depend on browser availability, configuration, and supported integrations.

---

## Offline Speech Recognition

JARVIS supports optional offline speech recognition using Faster-Whisper.

### Installation

Run:

```powershell
.\install_offline_stt.bat
```

### Enable Offline Recognition

Inside the JARVIS terminal:

```text
/stt offline
```

### Switch to Cloud Recognition

```text
/stt cloud
```

The required speech model is downloaded during its first offline use.

Offline recognition may require additional storage and processing resources.

---

## Terminal Controls

JARVIS provides keyboard shortcuts for supported interface and voice controls.

| Shortcut | Action |
|---|---|
| Right Ctrl | Push-to-talk |
| Esc | Stop |
| F3 | Dock / Undock |
| F4 | Pin Interface |
| Ctrl + Q | Quit |

### Additional Commands

| Command | Description |
|---|---|
| `/key` | Store a Groq API key |
| `/stt offline` | Switch to offline speech recognition |
| `/stt cloud` | Switch to cloud speech recognition |

Available commands may vary depending on the current application configuration.

---

## Security and Privacy

Security is an important consideration when building an application that interacts with AI services, desktop applications, and user data.

JARVIS follows these practices:

- API credentials are stored using Windows Credential Manager through `keyring`.
- Runtime configuration is stored outside the source repository.
- Sensitive local settings are excluded through `.gitignore`.
- Users provide their own external API credentials.
- Temporary files, virtual environments, and local runtime data should not be committed.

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

---

## Development and Testing

JARVIS is structured to support independent development and testing of its individual modules.

The project includes automated tests under:

```text
tests/
```

### Run a Specific Test Module

For example, to run the gesture recognition tests:

```powershell
.\.venv\Scripts\python.exe -m unittest tests.test_gestures -v
```

### Run the Full Test Suite

```powershell
.\.venv\Scripts\python.exe -m unittest discover -v
```

Some tests may require additional hardware, external services, or a compatible Windows environment.

---

## Troubleshooting

### JARVIS Does Not Start

- Verify that Python is installed.
- Ensure the setup script completed successfully.
- Check that the virtual environment exists.
- Run the diagnostic command.

```powershell
.\run.bat --check
```

### Microphone Is Not Detected

- Check Windows microphone permissions.
- Verify the default recording device.
- Ensure no other application is exclusively using the microphone.

### AI Responses Are Not Working

- Verify your API provider configuration.
- Check your internet connection.
- Confirm that your API credentials are valid.
- Check the provider's service availability and usage limits.

### Gesture Recognition Is Not Working

- Verify camera permissions.
- Ensure the camera is available.
- Check lighting conditions.
- Keep your hand visible within the camera frame.

### Offline Speech Recognition Is Not Working

- Verify that the optional dependencies are installed.
- Ensure the speech model has downloaded successfully.
- Check available disk space and system memory.

---

## Project Status

**JARVIS is an actively evolving personal desktop assistant project.**

Development focuses on improving modularity, reliability, user interaction, automation capabilities, and the overall desktop experience.

Features, integrations, and interface components may change as development continues.

---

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

---

## Contributing

Suggestions, bug reports, and improvements are welcome.

If you would like to contribute:

1. Fork the repository.
2. Create a feature branch.
3. Implement your changes.
4. Test the affected functionality.
5. Submit a pull request with a clear description.

Please avoid including API credentials, personal data, or other sensitive information in contributions.

---

## License

JARVIS is distributed under the **MIT License**.

You are free to use, modify, distribute, and build upon this software under the terms of the license.

See the [LICENSE](LICENSE) file for the complete license text.

---

## Author

**Arjun Nair**

GitHub: [@arjun152](https://github.com/arjun152)

Project: [JARVIS](https://github.com/arjun152/JARVIS)

---

*Built with Python, AI, automation, and a vision for a more intelligent desktop experience.*