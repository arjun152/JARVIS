# Stage 9 update: conversation mode + command-centre HUD

## Listening no longer stops on silence
* Tap Right Ctrl (or say "Hey Jarvis") once. JARVIS now stays in a **conversation session**:
  it keeps the mic open between questions and never goes to standby just because you were quiet.
* A short pause (default 1.8 s) only ends *one sentence* so it can be sent; the session stays open.
* End the session by saying **"stand by"**, "go to sleep", "that's all" or "stop listening",
  or by tapping Right Ctrl once while it is idle.
* Settings (config.json -> "voice", or type these in the terminal):
  * `/idle SECONDS`  - 0 = never stand by on silence (default). e.g. `/idle 300` = after 5 minutes.
  * `/pause SECONDS` - how long a pause ends one sentence (0.5-6, default 1.8).
  * `/conversation`  - turn conversation mode on/off (off = old tap-to-talk behaviour).

## New terminal HUD (`run.bat --tui --wake`, or jarvis_terminal.bat)
* Full-screen layout: rotating globe with live audio equaliser ring, data arcs and satellite,
  system / voice / network panels, state timeline, mic spectrogram, subsystem lights, task log,
  transcript and a boot-up scan animation. Colours follow the state
  (white = standby, green = listening, orange = processing, violet = responding).
* Layout adapts to the window: 132+ columns = 3 columns, 96+ = 2 columns, narrower = compact.
* Keys: F3 dock strip / full, F6 normal window, F4 pin, PgUp/PgDn scroll transcript, Esc stop.
* config.json -> general.terminal_layout: "full" (default), "dock" or "window".

## Boxes or "?" marks in the globe
Some console fonts (classic cmd / Consolas) lack the braille characters used for fine dots.
`general.glyphs` in config.json (or `/glyphs safe | braille | auto` in the terminal):
"auto" (default) uses braille only inside Windows Terminal and plain dots (· • ●) everywhere else.
