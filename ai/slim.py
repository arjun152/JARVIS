"""Send the AI only what a request needs, so free token limits last much longer."""
import re

# Tools the AI almost never needs for a spoken request.
_NEVER = {"browseropen", "mouse", "move", "doubleclick", "wait", "tabs", "apps", "windows", "voicelearn",
          "voicelockon", "voicelockoff", "gestureon", "gestureoff", "aistatus", "ainextkey", "aiswitch",
          "poweroff", "cancelpoweroff", "quitjarvis"}

# Extra tools are sent only when the recent conversation mentions them (English, Hindi, Malayalam).
_GROUPS = (
    (r"whats ?app|message|send|chat|व्हाट्स|मैसेज|भेज|വാട്സ|മെസേജ്|സന്ദേശ|അയക്ക",
     {"whatsapp", "whatsappchats", "whatsappchat", "whatsappdraft", "whatsappsend"}),
    (r"file|folder|document|download|desktop|rename|copy|फ़ाइल|फाइल|फोल्डर|ഫയൽ|ഫോൾഡർ",
     {"newfolder", "newfile", "listfiles", "findfile", "readfile", "renamefile", "movefile", "copyfile"}),
    (r"clipboard|copy|paste|कॉपी|पेस्ट|കോപ്പി|പേസ്റ്റ്", {"clipboard", "setclipboard"}),
    (r"timer|remind|alarm|टाइमर|अलार्म|ടൈമർ|അലാറം", {"timer", "timers", "canceltimer"}),
    (r"remember|recall|forget|memory|note|याद|भूल|ഓർ|മറക്ക", {"remember", "recall", "forget"}),
    (r"draw|paint|sketch|ड्रॉ|चित्र|വരയ്|വരക്ക", {"draw"}),
    (r"code|program|script|कोड|കോഡ്", {"writecode"}),
)


def relevant_tools(tools: list, history: list) -> list:
    said = " ".join(str(m.get("content") or "") for m in [m for m in history if m.get("role") == "user"][-3:]).lower()
    used = {c["function"]["name"] for m in history[-6:] for c in m.get("tool_calls") or []}
    hidden = set(_NEVER)
    for pattern, names in _GROUPS:
        if not re.search(pattern, said):
            hidden |= names - used
    return [t for t in tools if t["function"]["name"] not in hidden]
