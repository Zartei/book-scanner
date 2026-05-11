import cv2
import numpy as np
from config import LABEL_COLOR, LOCKED_COLOR, SHELF_COLOR, FLASH_COLOR, BARCODE_COLOR, SKIP_COLOR

def draw_overlay(
    frame: np.ndarray,
    locked_isbn: str | None,
    is_duplicate: bool,
    count: int,
    lock_progress: float,
    auto_snap_secs: float,
    shelf: int,
    focus_region: tuple | None = None,
) -> np.ndarray:
    """Draws the UI overlay on the current video frame."""
    display = frame.copy()
    h, w = display.shape[:2]

    # Top-right badge: count + delay + shelf
    badge_w = 340
    cv2.rectangle(display, (w - badge_w, 0), (w, 110), (40, 40, 40), -1)
    cv2.putText(display, f"Scanned: {count}", (w - badge_w + 12, 38),
                cv2.FONT_HERSHEY_SIMPLEX, 1.2, LABEL_COLOR, 2)
    cv2.putText(display, f"Delay: {auto_snap_secs:.1f}s  ( i / o )", (w - badge_w + 12, 72),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, LOCKED_COLOR, 1)
    cv2.putText(display, f"Shelf: {shelf}  ( 1-9 )", (w - badge_w + 12, 102),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, SHELF_COLOR, 1)

    banner_h = 80

    if is_duplicate:
        cv2.rectangle(display, (0, 0), (w, banner_h), (0, 100, 200), -1)
        cv2.putText(display, f"Already in library: {locked_isbn}", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, FLASH_COLOR, 3)

    elif locked_isbn:
        cv2.rectangle(display, (0, 0), (w, banner_h), (0, 160, 0), -1)
        cv2.putText(display, f"ISBN: {locked_isbn}   Shelf {shelf}", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.6, FLASH_COLOR, 3)

        bar_y = banner_h + 8
        bar_h = 16
        cv2.rectangle(display, (0, bar_y), (w, bar_y + bar_h), (30, 30, 30), -1)
        cv2.rectangle(display, (0, bar_y), (int(w * lock_progress), bar_y + bar_h), BARCODE_COLOR, -1)

        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, BARCODE_COLOR, 2)

    else:
        cv2.putText(display, "Point barcode at camera", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, LOCKED_COLOR, 3)
        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, SKIP_COLOR, 2)

    if focus_region is not None:
        h2, w2 = display.shape[:2]
        crop_w, crop_h = w2 // 3, h2 // 3
        fx, fy = focus_region
        x1 = max(0, fx - crop_w // 2)
        y1 = max(0, fy - crop_h // 2)
        x2 = min(w2, x1 + crop_w)
        y2 = min(h2, y1 + crop_h)
        cv2.rectangle(display, (x1, y1), (x2, y2), BARCODE_COLOR, 2)
        cv2.putText(display, "focus", (x1 + 6, y1 + 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, BARCODE_COLOR, 2)

    return display
