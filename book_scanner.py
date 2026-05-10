import cv2
import os
import sys
import time
import json
import sqlite3
import threading
import subprocess
import numpy as np
import requests
import zxingcpp
from dotenv import load_dotenv

load_dotenv()

GUIDE_COLOR   = (0, 255, 0)
LOCKED_COLOR  = (0, 220, 255)
LABEL_COLOR   = (255, 255, 255)
SKIP_COLOR    = (80, 80, 255)
FLASH_COLOR   = (255, 255, 255)
BARCODE_COLOR = (0, 255, 128)
DUP_COLOR     = (0, 140, 255)
SNAP_COLOR    = (200, 200, 0)
SHELF_COLOR   = (200, 160, 255)

BARCODE_FORMATS = zxingcpp.BarcodeFormats([zxingcpp.EAN13, zxingcpp.EAN8, zxingcpp.UPCA])

BOOKS_DIR   = "books"
UNREAD_DIR  = os.path.join(BOOKS_DIR, "unread")
GAMING_DIR  = os.path.join(BOOKS_DIR, "gaming")
DB_PATH     = os.path.join(BOOKS_DIR, "library.db")

AUTO_SNAP_SECS = 0.5
STICKY_SECS    = 1.5

SOUND_SAVED = "/System/Library/Sounds/Glass.aiff"
SOUND_READY = "/System/Library/Sounds/Tink.aiff"


def play(sound: str) -> None:
    subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _api_key() -> str:
    return os.environ.get("GOOGLE_BOOKS_API_KEY", "")


def valid_isbn(text: str) -> bool:
    if not text.isdigit():
        return False
    return len(text) == 13 and text.startswith(("978", "979"))


def is_upc(text: str) -> bool:
    return text.isdigit() and len(text) == 12


# ── Database ──────────────────────────────────────────────────────────────────

def db_connect() -> sqlite3.Connection:
    os.makedirs(BOOKS_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.execute("""
        CREATE TABLE IF NOT EXISTS books (
            isbn             TEXT PRIMARY KEY,
            title            TEXT,
            authors          TEXT,
            publisher        TEXT,
            published        TEXT,
            page_count       INTEGER,
            categories       TEXT,
            description      TEXT,
            thumbnail        TEXT,
            google_books_id  TEXT,
            google_books_raw TEXT,
            shelf            INTEGER,
            scanned_at       TEXT
        )
    """)
    for col, typedef in [
        ("google_books_id",  "TEXT"),
        ("google_books_raw", "TEXT"),
        ("shelf",            "INTEGER"),
    ]:
        try:
            con.execute(f"ALTER TABLE books ADD COLUMN {col} {typedef}")
        except sqlite3.OperationalError:
            pass  # column already exists
    con.commit()
    return con


def db_has_isbn(con: sqlite3.Connection, isbn: str) -> bool:
    return con.execute("SELECT 1 FROM books WHERE isbn = ?", (isbn,)).fetchone() is not None


def db_insert(con: sqlite3.Connection, meta: dict) -> None:
    con.execute("""
        INSERT OR REPLACE INTO books
            (isbn, title, authors, publisher, published, page_count,
             categories, description, thumbnail,
             google_books_id, google_books_raw, shelf, scanned_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
    """, (
        meta.get("isbn", ""),
        meta.get("title", ""),
        json.dumps(meta.get("authors", [])),
        meta.get("publisher", ""),
        meta.get("published", ""),
        meta.get("page_count"),
        json.dumps(meta.get("categories", [])),
        meta.get("description", ""),
        meta.get("thumbnail", ""),
        meta.get("google_books_id", ""),
        json.dumps(meta.get("google_books_raw")) if meta.get("google_books_raw") else None,
        meta.get("shelf"),
        time.strftime("%Y-%m-%dT%H:%M:%S"),
    ))
    con.commit()


# ── Google Books ──────────────────────────────────────────────────────────────

def lookup_google_books(isbn: str, retries: int = 3, backoff: float = 2.0) -> dict:
    query = f"isbn:{isbn}" if len(isbn) == 13 else isbn
    params: dict = {"q": query}
    if _api_key():
        params["key"] = _api_key()
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get("https://www.googleapis.com/books/v1/volumes", params=params, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            if data.get("totalItems", 0) == 0:
                return {}
            item = data["items"][0]
            info = item["volumeInfo"]
            return {
                "isbn":             isbn,
                "google_books_id":  item.get("id", ""),
                "google_books_raw": item,
                "title":            info.get("title", ""),
                "authors":          info.get("authors", []),
                "publisher":        info.get("publisher", ""),
                "published":        info.get("publishedDate", ""),
                "page_count":       info.get("pageCount"),
                "categories":       info.get("categories", []),
                "description":      info.get("description", ""),
                "thumbnail":        info.get("imageLinks", {}).get("thumbnail", ""),
            }
        except Exception as e:
            if attempt < retries:
                print(f"  Lookup failed (attempt {attempt}/{retries}), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff *= 2
            else:
                print(f"  Google Books lookup failed after {retries} attempts: {e}")
    return {}


def shelf_dir(shelf: int) -> str:
    path = os.path.join(BOOKS_DIR, f"shelf_{shelf}")
    os.makedirs(path, exist_ok=True)
    return path


def save_book_async(con: sqlite3.Connection, isbn: str, shelf: int, frame: np.ndarray) -> None:
    def _run() -> None:
        meta = lookup_google_books(isbn) if _api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}
        meta["shelf"] = shelf
        db_insert(con, meta)
        with open(os.path.join(shelf_dir(shelf), f"{isbn}.json"), "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        title = meta.get("title") or isbn
        print(f"  Metadata saved: {title}  (shelf {shelf})")
        play(SOUND_READY)

    cv2.imwrite(os.path.join(shelf_dir(shelf), f"{isbn}.jpg"), frame)
    threading.Thread(target=_run, daemon=True).start()


# ── Overlay ───────────────────────────────────────────────────────────────────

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


# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    os.makedirs(BOOKS_DIR, exist_ok=True)
    os.makedirs(UNREAD_DIR, exist_ok=True)
    os.makedirs(GAMING_DIR, exist_ok=True)
    con = db_connect()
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
    focus_region: tuple | None = None   # (cx, cy) in display coords when user clicks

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

            # Click-to-focus: scan a crop around the clicked point first
            focused_results = []
            if focus_region is not None:
                fh, fw = frame.shape[:2]
                # focus_region is in flipped display coords — mirror x back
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

            # UPC-only gaming book — save snapshot to gaming/ immediately
            if upc and not locked_isbn:
                upc_path = os.path.join(GAMING_DIR, f"{upc}.png")
                if not os.path.exists(upc_path):
                    cv2.imwrite(upc_path, frame)
                    print(f"  Gaming UPC {upc} -> {upc_path}")
                    play(SOUND_SAVED)
                    flash = display_frame.copy()
                    cv2.putText(flash, f"GAMING  {upc}",
                                (frame.shape[1] // 2 - 320, frame.shape[0] // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 2.5, SNAP_COLOR, 5)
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
                                cv2.FONT_HERSHEY_SIMPLEX, 3.5, FLASH_COLOR, 6)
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
                snap_path = os.path.join(UNREAD_DIR, f"snap_{int(time.time())}.png")
                cv2.imwrite(snap_path, frame)
                print(f"  Snapshot -> {snap_path}")
                flash = display_frame.copy()
                cv2.putText(flash, "SNAPSHOT", (frame.shape[1] // 2 - 200, frame.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 4.0, SNAP_COLOR, 6)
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
