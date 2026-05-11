import zxingcpp
from pathlib import Path

# Paths
BASE_DIR = Path("books")
UNREAD_DIR = BASE_DIR / "unread"
GAMING_DIR = BASE_DIR / "gaming"
DB_PATH = BASE_DIR / "library.db"

# Colors (BGR for OpenCV)
GUIDE_COLOR   = (0, 255, 0)
LOCKED_COLOR  = (0, 220, 255)
LABEL_COLOR   = (255, 255, 255)
SKIP_COLOR    = (80, 80, 255)
FLASH_COLOR   = (255, 255, 255)
BARCODE_COLOR = (0, 255, 128)
DUP_COLOR     = (0, 140, 255)
SNAP_COLOR    = (200, 200, 0)
SHELF_COLOR   = (200, 160, 255)

# ZXing formats
BARCODE_FORMATS = zxingcpp.BarcodeFormats([zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA])
CLEAN_BARCODE_FORMATS = zxingcpp.BarcodeFormats([zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA])

# Scanner Constants
AUTO_SNAP_SECS = 0.5
STICKY_SECS    = 1.5

# Audio paths (macOS specific)
SOUND_SAVED = "/System/Library/Sounds/Glass.aiff"
SOUND_READY = "/System/Library/Sounds/Tink.aiff"
