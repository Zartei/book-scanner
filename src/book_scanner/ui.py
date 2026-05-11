import cv2
import numpy as np

from book_scanner.config import (
    LABEL_COLOR, LOCKED_COLOR, SHELF_COLOR,
    FLASH_COLOR, BARCODE_COLOR, SKIP_COLOR,
)

NAV_H = 50  # height of the bookshelf nav bar at the top


def draw_nav_bar(
    frame: np.ndarray,
    bookshelves: list[dict],
    active_bookshelf_idx: int,
    active_shelf: int,
) -> tuple[np.ndarray, list[dict]]:
    """
    Draws a top nav bar with bookshelf tabs and shelf ◀ ▶ buttons.
    Returns (annotated_frame, hit_regions) where each hit region is:
      {"action": "bookshelf"|"shelf_prev"|"shelf_next", "value": int, "rect": (x1,y1,x2,y2)}
    """
    display = frame.copy()
    h, w = display.shape[:2]
    hit_regions: list[dict] = []

    cv2.rectangle(display, (0, 0), (w, NAV_H), (30, 30, 30), -1)

    # Bookshelf tabs
    tab_w = min(160, (w - 120) // max(len(bookshelves), 1))
    for i, bs in enumerate(bookshelves):
        x1 = i * tab_w
        x2 = x1 + tab_w - 4
        is_active = i == active_bookshelf_idx
        bg = (60, 120, 60) if is_active else (50, 50, 50)
        cv2.rectangle(display, (x1, 2), (x2, NAV_H - 2), bg, -1)
        cv2.putText(display, bs["label"], (x1 + 8, NAV_H - 14),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55,
                    LABEL_COLOR if is_active else (160, 160, 160), 1)
        hit_regions.append({"action": "bookshelf", "value": i, "rect": (x1, 2, x2, NAV_H - 2)})

    # Shelf ◀ ▶ buttons on the right
    btn_w = 50
    prev_x1 = w - 2 * btn_w - 8
    next_x1 = w - btn_w - 4

    cv2.rectangle(display, (prev_x1, 4), (prev_x1 + btn_w - 4, NAV_H - 4), (50, 50, 80), -1)
    cv2.putText(display, "< sh", (prev_x1 + 4, NAV_H - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, SHELF_COLOR, 1)
    hit_regions.append({"action": "shelf_prev", "value": -1,
                         "rect": (prev_x1, 4, prev_x1 + btn_w - 4, NAV_H - 4)})

    cv2.rectangle(display, (next_x1, 4), (next_x1 + btn_w - 4, NAV_H - 4), (50, 50, 80), -1)
    cv2.putText(display, "sh >", (next_x1 + 4, NAV_H - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.5, SHELF_COLOR, 1)
    hit_regions.append({"action": "shelf_next", "value": 1,
                         "rect": (next_x1, 4, next_x1 + btn_w - 4, NAV_H - 4)})

    # Current shelf indicator
    max_shelves = bookshelves[active_bookshelf_idx]["shelves"] if bookshelves else 1
    cv2.putText(display, f"Shelf {active_shelf}/{max_shelves}",
                (prev_x1 - 110, NAV_H - 14),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, SHELF_COLOR, 1)

    return display, hit_regions


def draw_overlay(
    frame: np.ndarray,
    locked_isbn: str | None,
    is_duplicate: bool,
    count: int,
    lock_progress: float,
    auto_snap_secs: float,
    bookshelf_label: str,
    shelf: int,
    focus_region: tuple | None = None,
) -> np.ndarray:
    display = frame.copy()
    h, w = display.shape[:2]

    # Top-right badge (sits below the nav bar)
    badge_y_offset = NAV_H
    badge_w = 340
    cv2.rectangle(display, (w - badge_w, badge_y_offset), (w, badge_y_offset + 110), (40, 40, 40), -1)
    cv2.putText(display, f"Scanned: {count}", (w - badge_w + 12, badge_y_offset + 38),
                cv2.FONT_HERSHEY_SIMPLEX, 1.2, LABEL_COLOR, 2)
    cv2.putText(display, f"Delay: {auto_snap_secs:.1f}s  ( i / o )", (w - badge_w + 12, badge_y_offset + 72),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, LOCKED_COLOR, 1)
    cv2.putText(display, f"{bookshelf_label}  Shelf {shelf}", (w - badge_w + 12, badge_y_offset + 102),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, SHELF_COLOR, 1)

    banner_y = badge_y_offset + 120
    banner_h = 80

    if is_duplicate:
        cv2.rectangle(display, (0, banner_y), (w, banner_y + banner_h), (0, 100, 200), -1)
        cv2.putText(display, f"Already in library: {locked_isbn}", (20, banner_y + 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, FLASH_COLOR, 3)

    elif locked_isbn:
        cv2.rectangle(display, (0, banner_y), (w, banner_y + banner_h), (0, 160, 0), -1)
        cv2.putText(display, f"ISBN: {locked_isbn}   Shelf {shelf}", (20, banner_y + 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.6, FLASH_COLOR, 3)

        bar_y = banner_y + banner_h + 8
        cv2.rectangle(display, (0, bar_y), (w, bar_y + 16), (30, 30, 30), -1)
        cv2.rectangle(display, (0, bar_y), (int(w * lock_progress), bar_y + 16), BARCODE_COLOR, -1)

        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, BARCODE_COLOR, 2)

    else:
        cv2.putText(display, "Point barcode at camera", (20, banner_y + 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, LOCKED_COLOR, 3)
        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, SKIP_COLOR, 2)

    if focus_region is not None:
        fh, fw = display.shape[:2]
        crop_w, crop_h = fw // 3, fh // 3
        fx, fy = focus_region
        x1 = max(0, fx - crop_w // 2)
        y1 = max(0, fy - crop_h // 2)
        x2 = min(fw, x1 + crop_w)
        y2 = min(fh, y1 + crop_h)
        cv2.rectangle(display, (x1, y1), (x2, y2), BARCODE_COLOR, 2)
        cv2.putText(display, "focus", (x1 + 6, y1 + 24),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.8, BARCODE_COLOR, 2)

    return display
