"""Common Hindi and Malayalam commands turned into English, so they work without the AI."""
import re

_PHRASES = {
    "scroll down": ("नीचे स्क्रॉल करो", "नीचे करो", "neeche scroll karo", "താഴേക്ക് സ്ക്രോൾ ചെയ്യൂ", "താഴോട്ട് പോകൂ", "thazhott scroll cheyyu"),
    "scroll up": ("ऊपर स्क्रॉल करो", "ऊपर करो", "upar scroll karo", "മുകളിലേക്ക് സ്ക്രോൾ ചെയ്യൂ", "മുകളിലോട്ട് പോകൂ", "mukalilott scroll cheyyu"),
    "volume up": ("आवाज़ बढ़ाओ", "आवाज बढ़ाओ", "awaaz badhao", "ശബ്ദം കൂട്ടൂ", "ഒച്ച കൂട്ടൂ", "sound koottu"),
    "volume down": ("आवाज़ कम करो", "आवाज कम करो", "awaaz kam karo", "ശബ്ദം കുറയ്ക്കൂ", "ഒച്ച കുറയ്ക്കൂ", "sound kurakku"),
    "pause": ("रोक दो", "वीडियो रोको", "video roko", "വീഡിയോ നിർത്തൂ", "video nirthu"),
    "resume": ("चालू करो", "फिर से चलाओ", "വീണ്ടും പ്ലേ ചെയ്യൂ"),
    "gaming mode": ("गेमिंग मोड", "ഗെയിമിംഗ് മോഡ്"),
    "movie mode": ("मूवी मोड", "മൂവി മോഡ്"),
}
_APPS = {"youtube": ("यूट्यूब", "യൂട്യൂബ്", "youtube"), "notepad": ("नोटपैड", "നോട്ട്പാഡ്", "notepad"),
         "chrome": ("क्रोम", "ക്രോം", "chrome"), "calculator": ("कैलकुलेटर", "കാൽക്കുലേറ്റർ", "calculator")}
_OPEN = r"(?:खोलो|खोल दो|kholo|തുറക്കൂ|തുറക്ക്|തുറക്കുക|thurakku|thurakk)"


def to_english(text: str) -> str:
    """The English command for a known phrase, otherwise the text unchanged."""
    said = " ".join(re.sub(r"[.,!?।]", " ", text).split()).lower()
    said = re.sub(r"^(?:hey )?jarvis ", "", said)
    for english, phrases in _PHRASES.items():
        if said in phrases:
            return english
    for app, names in _APPS.items():
        if any(re.fullmatch(rf"{re.escape(n)} {_OPEN}", said) for n in names):
            return "open " + app
    return text
