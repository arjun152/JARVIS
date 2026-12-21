# JARVIS | Manual Testing Checklist

This document contains manual test procedures for validating JARVIS voice interaction, desktop automation, browser interaction, drawing, gesture controls, screen assistance, and speech recognition.

These tests are intended to be performed on a Windows system with the required hardware, dependencies, and service configurations available.

---

## 1. Test Environment

Before testing, verify the following:

- [ ] JARVIS setup has completed successfully.
- [ ] Required Python dependencies are installed.
- [ ] Microphone and speakers are connected.
- [ ] Camera is available for gesture testing.
- [ ] Required AI provider credentials are configured.
- [ ] Internet access is available for cloud-based features.
- [ ] Windows permissions are enabled where required.

## 2. Voice Recognition and Wake Word

**Objective:** Verify wake-word detection and voice command processing.

| Test | Expected Result | Status |
|---|---|---|
| Say "Hey Jarvis" | Wake-word detection activates | [ ] |
| Wait for the activation beep | Audible beep is produced | [ ] |
| Say "Play Believer" | Music playback command is processed | [ ] |
| Repeat with different songs | Different requests are processed | [ ] |
| Repeat the wake-word test three times | Consistent detection | [ ] |

**Troubleshooting:**

If wake-word detection is unreliable, review the detection threshold in:

`voice/wake_word.py`

The previous testing instructions suggested lowering the threshold to `0.4` if detection misses commands, or raising it if false activations occur. Verify the current implementation before changing this value.

## 3. Desktop Automation

**Objective:** Verify application launching, keyboard interaction, and system controls.

| Test | Expected Result | Status |
|---|---|---|
| Say "Open YouTube" | Supported browser workflow opens YouTube | [ ] |
| Say "Open Notepad" | Notepad launches | [ ] |
| Click inside Notepad and say "Type hello there" | Text is entered | [ ] |
| Say "Volume up" | System volume increases | [ ] |
| Say "Stop" | Current supported action stops | [ ] |

## 4. Voice Dictation

**Objective:** Verify speech-to-text dictation.

1. Open a supported text editor.
2. Say "Start dictation".
3. Speak a sentence with natural pauses.
4. Say "Stop dictation".

Expected result:

- [ ] Dictation starts successfully.
- [ ] Spoken words are converted into text.
- [ ] Pauses are handled appropriately.
- [ ] Dictation stops when requested.

## 5. Drawing Automation

**Objective:** Verify voice-controlled drawing through Windows Paint.

| Test | Expected Result | Status |
|---|---|---|
| Say "Draw a house" | House drawing is generated | [ ] |
| Say "Draw a cat" | Cat drawing is generated | [ ] |
| Move the mouse during drawing | Drawing stops according to the supported interaction | [ ] |
| Say "Draw a bicycle" | Bicycle drawing is generated | [ ] |

## 6. Window Closing and Saving

**Objective:** Verify window management and save-related voice commands.

Use a temporary Notepad document for these tests.

| Test | Expected Result | Status |
|---|---|---|
| Enter sample text and say "Close it" | Window closes according to the confirmation and discard behavior | [ ] |
| Enter sample text and say "Save it and close it" | Document is saved and the window closes | [ ] |

**Important:** Use temporary test files. Unsaved changes may be discarded during closing tests.

## 7. Terminal Interface

**Objective:** Verify terminal interaction and keyboard shortcuts.

Launch the terminal version using:

`jarvis_terminal.bat`

| Shortcut / Command | Expected Result | Status |
|---|---|---|
| Right Ctrl (tap) | Push-to-talk activates | [ ] |
| "Hey Jarvis" | Wake-word activation | [ ] |
| Esc | Stops the current interaction | [ ] |
| F3 | Dock / undock interface | [ ] |
| F4 | Pin interface | [ ] |
| Ctrl + Q | Quit application | [ ] |
| `/key` | Opens or performs supported API key configuration | [ ] |

## 8. Stage 9: Advanced Interface and Vision

**Objective:** Validate advanced drawing, screen assistance, and interface behavior.

### 8.1 Advanced Drawing

Test command:

"Open Paint and draw a man throwing a boomerang highly professional"

Expected result:

- [ ] Paint opens.
- [ ] Drawing request is processed.
- [ ] A coloured drawing is generated where supported.

### 8.2 Screen Assistance

Test the following commands:

- "What's on my screen?"
- "Fix this error."

Expected result:

- [ ] Screen inspection is initiated.
- [ ] A downsized screenshot is processed through the configured vision workflow.
- [ ] AI assistance returns a relevant response.

The previous implementation notes specify that one downsized screenshot is sent to the configured Groq vision model.

### 8.3 Interface Docking

| Test | Expected Result | Status |
|---|---|---|
| Press F3 | Interface docks or undocks | [ ] |
| Press F4 | Interface remains pinned as supported | [ ] |
| Press F5 | Supported window docking behavior activates | [ ] |

## 9. Offline Speech Recognition

**Objective:** Verify optional local speech recognition.

### Installation

Run:

`install_offline_stt.bat`

### Test Procedure

1. Launch the JARVIS terminal.
2. Enter `/stt offline`.
3. Test speech recognition.
4. Enter `/stt cloud` to return to cloud recognition.

Expected result:

- [ ] Offline dependencies install successfully.
- [ ] Required speech model downloads.
- [ ] Offline recognition works.
- [ ] Cloud recognition can be restored.

## 10. Test Results

Record the results of each test session.

| Information | Details |
|---|---|
| Test Date | |
| Windows Version | |
| Python Version | |
| JARVIS Version | |
| Hardware / Device | |
| Test Environment | |
| Overall Result | |

### Issues Identified

Record any failed tests, unexpected behavior, or performance issues.

| Test | Observed Behavior | Expected Behavior | Notes |
|---|---|---|---|
| | | | |

### Diagnostic Information

When reporting a failure, include:

- The test section and command used.
- The expected behavior.
- The actual behavior.
- The latest relevant application log.
- Relevant error messages.

---

**Document:** JARVIS Manual Testing Checklist  
**Purpose:** Functional verification and regression testing  
**Platform:** Windows