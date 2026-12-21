"""Let JARVIS see the screen: a downsized screenshot goes to a Groq vision model with the question."""
import base64
import re

from ai.llm import LLMError
from automation import screen


class VisionError(RuntimeError):
    pass


FALLBACK_MODELS = ("qwen/qwen3.8-27b",)       # last resort only; the real list is ai.vision_model + ai.vision_fallback_models
SYSTEM = ("You look at one screenshot of the user's Windows PC and answer their question. Your answer is spoken "
          "aloud: at most three short plain sentences, no markdown, no lists, no code blocks. If an error or "
          "warning is visible, say what it means and the single most likely fix in plain words. If you cannot "
          "see what is asked, say so.")


def screenshot_data_url(max_width: int = 1280) -> str:
    """The whole screen, shrunk so it is cheap to send, as a PNG data URL."""
    import numpy as np
    width, height, bgra = screen.capture_screen()
    image = np.frombuffer(bgra, dtype=np.uint8).reshape(height, width, 4)
    if width > max_width:
        new_h = int(height * max_width / width)
        rows = np.linspace(0, height - 1, new_h).astype(int)
        cols = np.linspace(0, width - 1, max_width).astype(int)
        image = np.ascontiguousarray(image[rows][:, cols])
        width, height = max_width, new_h
    png = screen.encode_png(width, height, image.tobytes())
    return "data:image/png;base64," + base64.b64encode(png).decode("ascii")


def clean(text: str) -> str:
    text = re.sub(r"<think>.*?</think>", "", text or "", flags=re.S)
    text = re.sub(r"[*#`_]+", "", text)
    return re.sub(r"\s+", " ", text).strip()


def ask(client, question: str, cfg: dict) -> str:
    try:
        url = screenshot_data_url()
    except screen.ScreenError as exc:
        raise VisionError(str(exc)) from exc
    messages = [{"role": "system", "content": SYSTEM},
                {"role": "user", "content": [{"type": "text", "text": question},
                                             {"type": "image_url", "image_url": {"url": url}}]}]
    wanted = [cfg["ai"].get("vision_model", FALLBACK_MODELS[0])] + list(cfg["ai"].get("vision_fallback_models", [])) \
        + list(FALLBACK_MODELS)
    models = list(dict.fromkeys(wanted))
    last = None
    for model in models:
        for extra in ({"reasoning_effort": "none"}, None):      # not every model accepts that option
            try:
                reply = clean(client.chat(messages, None, max_tokens=1200, model=model, extra=extra).get("content"))
                if reply:
                    return reply
            except LLMError as exc:
                last = exc
                if exc.code not in (400, 404):                  # key, limit or network problems: stop here
                    raise
    raise VisionError(f"no vision model answered ({last}). Set ai.vision_model in your config to a current Groq vision model.")
