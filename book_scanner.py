import cv2
import sys
import time
import json
import threading
import numpy as np
import zxingcpp
from pathlib import Path

from config import (
    BASE_DIR, UNREAD_DIR, GAMING_DIR, DB_PATH,
    AUTO_SNAP_SECS, STICKY_SECS, SOUND_SAVED, SOUND_READY,
    BARCODE_FORMATS
)
from utils import play, valid_isbn, is_upc
from database import db_connect, db_has_isbn, db_insert
from api import lookup_google_books, get_api_key
from ui import draw_overlay

def shelf_dir(shelf: int) -> Path:
    path = BASE_DIR / f"shelf_{shelf}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def save_book_async(con, isbn: str, shelf: int, frame: np.ndarray) -> None:
    def _run() -> None:
        meta = lookup_google_books(isbn) if get_api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}
        meta["shelf"] = shelf
        db_insert(con, meta)
        
        json_path = shelf_dir(shelf) / f"{isbn}.json"
        with open(json_path, "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
            
        title = meta.get("title") or isbn
        print(f"  Metadata saved: {title}  (shelf {shelf})")
        play(SOUND_READY)

    img_path = shelf_dir(shelf) / f"{isbn}.jpg"
    cv2.imwrite(str(img_path), frame)
    threading.Thread(target=_run, daemon=True).start()


def main() -> None:
    BASE_DIR.mkdir(parents=True, exist_ok=True)
    UNREAD_DIR.mkdir(parents=True, exist_ok=True)
    GAMING_DIR.mkdir(parents=True, exist_ok=True)
    
    con = db_connect(DB_PATH)
    count = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]

    print(f"\n=== Book Scanner ===")
    print(f"  Library : {DB_PATH}  ({count} books)")
    print(f"  1-9 = set shelf   i/o = adjust delay   S = snapshot   Q = quit")
    print(f"  Left-click = focus region   Right-click = clear focus\n")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("ERROR: Could not open camera")
        sys.exit(1)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 3840)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 2160)

    locked_isbn: str | None = None
    is_duplicate = False
    last_seen: float = 0.0
    lock_start: float = 0.0
    auto_snap_secs = AUTO_SNAP_SECS
    shelf = 1
    focus_region: tuple | None = None

    def on_mouse(event, x, y, flags, param):
        nonlocal focus_region
        if event == cv2.EVENT_LBUTTONDOWN:
            focus_region = (x, y)
        elif event == cv2.EVENT_RBUTTONDOWN:
            focus_region = None

    cv2.namedWindow("Book Scanner")
    cv2.setMouseCallback("Book Scanner", on_mouse)

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            display_frame = cv2.flip(frame, 1)
            focused_results = []
            
            if focus_region is not None:
                fh, fw = frame.shape[:2]
                cx = fw - focus_region[0]
                cy = focus_region[1]
                crop_w, crop_h = fw // 3, fh // 3
                x1 = max(0, cx - crop_w // 2)
                y1 = max(0, cy - crop_h // 2)
                x2 = min(fw, x1 + crop_w)
                y2 = min(fh, y1 + crop_h)
                crop = frame[y1:y2, x1:x2]
                
                gray = cv2.cvtColor(crop, cv2.COLOR_BGR2GRAY)
                clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
                enhanced = clahe.apply(gray)
                blurred = cv2.GaussianBlur(gray, (0, 0), 3)
                sharp = cv2.addWeighted(gray, 1.5, blurred, -0.5, 0)
                
                for variant in [enhanced, sharp, gray]:
                    focused_results = zxingcpp.read_barcodes(variant, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
                    if focused_results:
                        break

            results = focused_results or zxingcpp.read_barcodes(frame, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            isbn = next((r.text for r in results if valid_isbn(r.text)), None)
            upc  = next((r.text for r in results if not isbn and is_upc(r.text)), None)

            now = time.monotonic()

            if upc and not locked_isbn:
                upc_path = GAMING_DIR / f"{upc}.png"
                if not upc_path.exists():
                    cv2.imwrite(str(upc_path), frame)
                    print(f"  Gaming UPC {upc} -> {upc_path}")
                    play(SOUND_SAVED)
                    flash = display_frame.copy()
                    cv2.putText(flash, f"GAMING  {upc}",
                                (frame.shape[1] // 2 - 320, frame.shape[0] // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 2.5, (200, 200, 0), 5)
                    cv2.imshow("Book Scanner", flash)
                    cv2.waitKey(800)

            if isbn:
                last_seen = now
                if isbn != locked_isbn:
                    locked_isbn = isbn
                    lock_start = now
                    is_duplicate = db_has_isbn(con, isbn)
                    if is_duplicate:
                        print(f"  Duplicate: {isbn} already in library")
            elif locked_isbn and (now - last_seen) > STICKY_SECS:
                locked_isbn = None
                is_duplicate = False
                lock_start = 0.0

            lock_progress = 0.0
            if locked_isbn and not is_duplicate and lock_start:
                lock_progress = min((now - lock_start) / auto_snap_secs, 1.0)
                if lock_progress >= 1.0:
                    save_book_async(con, locked_isbn, shelf, frame)
                    count += 1
                    print(f"  [{count}] Saved: {locked_isbn}  shelf {shelf}")
                    play(SOUND_SAVED)
                    flash = display_frame.copy()
                    cv2.putText(flash, f"SAVED!  Shelf {shelf}",
                                (frame.shape[1] // 2 - 260, frame.shape[0] // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 3.5, (255, 255, 255), 6)
                    cv2.imshow("Book Scanner", flash)
                    cv2.waitKey(500)
                    locked_isbn = None
                    is_duplicate = False
                    lock_start = 0.0
                    continue

            cv2.imshow("Book Scanner", draw_overlay(
                display_frame, locked_isbn, is_duplicate,
                count, lock_progress, auto_snap_secs, shelf, focus_region,
            ))

            key = cv2.waitKey(1) & 0xFF
            if ord("1") <= key <= ord("9"):
                shelf = key - ord("0")
                print(f"  Shelf: {shelf}")
            elif key == ord("i"):
                auto_snap_secs = max(0.5, auto_snap_secs - 0.5)
                print(f"  Delay: {auto_snap_secs:.1f}s")
            elif key == ord("o"):
                auto_snap_secs = min(5.0, auto_snap_secs + 0.5)
                print(f"  Delay: {auto_snap_secs:.1f}s")
            elif key in (ord("s"), ord("S")):
                snap_path = UNREAD_DIR / f"snap_{int(time.time())}.png"
                cv2.imwrite(str(snap_path), frame)
                print(f"  Snapshot -> {snap_path}")
                flash = display_frame.copy()
                cv2.putText(flash, "SNAPSHOT", (frame.shape[1] // 2 - 200, frame.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 4.0, (200, 200, 0), 6)
                cv2.imshow("Book Scanner", flash)
                cv2.waitKey(400)
            elif key in (ord("q"), ord("Q")):
                break

    finally:
        cap.release()
        cv2.destroyAllWindows()
        con.close()

    print(f"\nDone. {count} books in library.")

if __name__ == "__main__":
    main()
