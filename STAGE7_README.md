# JARVIS Stage 7 UI Upgrade

This package contains the Stage 7 upgrade applied to the files present in the supplied Stage 6 ZIP.

## What changed

- Replaced the blue/purple styling with a near-black, monochrome command-centre theme and restrained cyan highlights.
- Reworked the centrepiece into a fine radial audio core with frequency bars, concentric geometry and state-aware motion.
- Added a structured telemetry / operations dashboard around the visualiser.
- Added real CPU and memory telemetry when `psutil` is installed; otherwise the panel explicitly reports unavailable metrics.
- Added logarithmic FFT-band extraction to the microphone recorder when `numpy` is installed.
- Added optional speaker-loopback FFT monitoring through `soundcard`, allowing the speaking visualiser to respond to captured system output audio.
- Preserved the existing controller flow, permission dialog, conversation view, text input, microphone control and stop control.
- Updated the displayed project version to `0.7.0-stage7`.

## Optional Stage 7 packages

Activate the project's existing virtual environment, then run:

```bat
.venv\Scripts\pip install numpy soundcard psutil
```

The `soundcard` package and Windows audio driver must support loopback capture for output visualisation. If loopback is unavailable, speech should continue and the visualiser falls back to the normal speaking-state animation. Microphone FFT bands also fall back gracefully if NumPy is absent.

## Important: source archive was incomplete

The supplied ZIP contains the UI, controller, recorder and Stage 6 tests, but it does **not** contain several modules imported by the application, including:

- `ai/`
- `core/`
- `automation/`
- `voice/tts.py`
- `voice/stt.py`
- the project's full dependency/setup files and configuration templates

Those modules were not recreated or replaced because doing so would risk breaking the original assistant, API integration, automation permissions or voice pipeline. As a result, this ZIP is an upgraded source package for the files supplied, not a verified standalone runnable build. Full integration testing requires the complete original project.

## Validation performed

- Python bytecode compilation passed for all supplied and added Python files.
- Radial visual-state math checks passed, including amplitude response and FFT-band response.
- The original full Stage 6 test suite could not be run because the archive omits the `ai` and `core` packages (the test runner stops at `ModuleNotFoundError: ai`).
- A live desktop launch and real-device loopback test were not possible in this environment.
