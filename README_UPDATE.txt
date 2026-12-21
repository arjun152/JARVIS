INSTALL
1. Keep a backup of your old jarvis folder.
2. Unzip this over a copy of it (replace files). Run setup.bat.
3. Double-click jarvis.bat. Add your NEW Groq key in Settings.

TEST CHECKLIST (on your PC)
[ ] "Hey Jarvis" -> beep -> "play Believer". Do this 3 times with different songs.
[ ] "open YouTube", "open notepad"
[ ] Click in Notepad, then: "type hello there"
[ ] "start dictation" ... speak with pauses ... "stop dictation"
[ ] "draw a house", then "draw a cat". Move the mouse to check that it stops.
[ ] "volume up", "stop"

If the wake word misses you, lower threshold=0.4 in voice/wake_word.py; if it fires by itself, raise it.
If something fails, send the newest log and say which line above failed.

CLOSING AND DRAWING (run setup.bat again)
[ ] In a test Notepad file, type something, then: "close it"  (changes are discarded)
[ ] Again, then: "save it and close it"
[ ] "draw a house", "draw a bicycle"

TERMINAL VERSION: run setup.bat, then double-click jarvis_terminal.bat.
Right Ctrl (tap) talk, "Hey Jarvis", Esc stop, F3 dock, F4 pin, Ctrl+Q quit, /key to store a Groq key.

STAGE 9 (run setup.bat again)
[ ] "open paint and draw a man throwing a boomerang highly professional" -> coloured drawing (Windows 10 Paint)
[ ] "what's on my screen", "fix this error"  (sends ONE downsized screenshot to Groq's vision model)
[ ] F5 in the terminal: other windows stop at the dock (F3 dock/undock, F4 on top)
[ ] Optional free offline listening: install_offline_stt.bat, then type /stt offline   (/stt cloud to go back)
If vision says no model answered, put a current Groq vision model name in config.json -> ai.vision_model.
