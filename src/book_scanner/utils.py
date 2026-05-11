import sys
import subprocess


def play(sound: str) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def valid_isbn(text: str) -> bool:
    if not text.isdigit():
        return False
    return len(text) == 13 and text.startswith(("978", "979"))


def is_upc(text: str) -> bool:
    return text.isdigit() and len(text) == 12
