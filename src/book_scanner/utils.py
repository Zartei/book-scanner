import sys
import subprocess


def play(sound: str) -> None:
    if sys.platform == "darwin":
        subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif sys.platform == "win32":
        import winsound
        winsound.PlaySound(sound, winsound.SND_FILENAME | winsound.SND_ASYNC)
    else:
        # Linux/BSD: try aplay (ALSA), silently skip if unavailable
        try:
            subprocess.Popen(["aplay", "-q", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except FileNotFoundError:
            pass


def valid_isbn(text: str) -> bool:
    if not text.isdigit():
        return False
    return len(text) == 13 and text.startswith(("978", "979"))


def is_upc(text: str) -> bool:
    return text.isdigit() and len(text) == 12
