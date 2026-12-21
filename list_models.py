import json
import time
import urllib.error
import urllib.request

from core import secrets

key = secrets.get_key("groq")
request = urllib.request.Request(
    "https://api.groq.com/openai/v1/models",
    headers={"Authorization": f"Bearer {key}", "User-Agent": "JARVIS/0.1", "Accept": "application/json"},
)

for attempt in range(1, 4):
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            models = json.load(response)["data"]
        break
    except (urllib.error.URLError, TimeoutError) as exc:
        print(f"Attempt {attempt} failed: {exc}")
        time.sleep(3)
else:
    raise SystemExit("Could not reach Groq after 3 tries. Check your internet and try again.")

for model in sorted(models, key=lambda m: m["id"]):
    print(model["id"])