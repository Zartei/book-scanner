import pathlib
import zxingcpp

# Colors (BGR for OpenCV)
GUIDE_COLOR   = (0, 255, 0)
LOCKED_COLOR  = (0, 220, 255)
LABEL_COLOR   = (255, 255, 255)
SKIP_COLOR    = (80, 80, 255)
FLASH_COLOR   = (255, 255, 255)
BARCODE_COLOR = (0, 255, 128)
DUP_COLOR     = (0, 140, 255)
SHELF_COLOR   = (200, 160, 255)

# ZXing formats
BARCODE_FORMATS       = zxingcpp.BarcodeFormats([zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA])
CLEAN_BARCODE_FORMATS = zxingcpp.BarcodeFormats([zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA])

# Scanner timing
AUTO_SNAP_SECS = 0.5
STICKY_SECS    = 1.5

# Audio — bundled CC0 WAV tones
_sounds = pathlib.Path(__file__).parent / "sounds"
SOUND_SAVED = str(_sounds / "saved.wav")
SOUND_READY = str(_sounds / "ready.wav")
