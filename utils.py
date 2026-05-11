import sys
import subprocess

def play(sound: str) -> None:
    """Plays a sound on macOS. Safely ignores on other platforms."""
    if sys.platform == "darwin":
        subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def valid_isbn(text: str) -> bool:
    """Returns True if text is a valid ISBN13."""
    if not text.isdigit():
        return False
    return len(text) == 13 and text.startswith(("978", "979"))


def is_upc(text: str) -> bool:
    """Returns True if text is a 12-digit UPC."""
    return text.isdigit() and len(text) == 12
