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

BARCODE_FORMATS = zxingcpp.BarcodeFormats(zxingcpp.EAN13 | zxingcpp.EAN8 | zxingcpp.UPCA)

BOOKS_DIR  = "books"
UNREAD_DIR = os.path.join(BOOKS_DIR, "unread")
DB_PATH    = os.path.join(BOOKS_DIR, "library.db")

AUTO_SNAP_SECS = 0.5   # hold still this long to auto-capture
STICKY_SECS    = 1.5   # keep lock this long after barcode leaves frame

SOUND_SAVED = "/System/Library/Sounds/Glass.aiff"   # snapped
SOUND_READY = "/System/Library/Sounds/Tink.aiff"    # ready for next book


def play(sound: str) -> None:
    subprocess.Popen(["afplay", sound], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def _api_key() -> str:
    return os.environ.get("GOOGLE_BOOKS_API_KEY", "")


def valid_isbn(text: str) -> bool:
    if not text.isdigit():
        return False
    return (len(text) == 13 and text.startswith(("978", "979"))) or len(text) == 12


# ── Database ──────────────────────────────────────────────────────────────────

def db_connect() -> sqlite3.Connection:
    os.makedirs(BOOKS_DIR, exist_ok=True)
    con = sqlite3.connect(DB_PATH, check_same_thread=False)
    con.execute("""
        CREATE TABLE IF NOT EXISTS books (
            isbn        TEXT PRIMARY KEY,
            title       TEXT,
            authors     TEXT,
            publisher   TEXT,
            published   TEXT,
            page_count  INTEGER,
            categories  TEXT,
            description TEXT,
            thumbnail   TEXT,
            scanned_at  TEXT
        )
    """)
    con.commit()
    return con


def db_has_isbn(con: sqlite3.Connection, isbn: str) -> bool:
    return con.execute("SELECT 1 FROM books WHERE isbn = ?", (isbn,)).fetchone() is not None


def db_insert(con: sqlite3.Connection, meta: dict) -> None:
    con.execute("""
        INSERT OR REPLACE INTO books
            (isbn, title, authors, publisher, published, page_count,
             categories, description, thumbnail, scanned_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
            info = data["items"][0]["volumeInfo"]
            return {
                "isbn":        isbn,
                "title":       info.get("title", ""),
                "authors":     info.get("authors", []),
                "publisher":   info.get("publisher", ""),
                "published":   info.get("publishedDate", ""),
                "page_count":  info.get("pageCount"),
                "categories":  info.get("categories", []),
                "description": info.get("description", ""),
                "thumbnail":   info.get("imageLinks", {}).get("thumbnail", ""),
            }
        except Exception as e:
            if attempt < retries:
                print(f"  Lookup failed (attempt {attempt}/{retries}), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff *= 2
            else:
                print(f"  Google Books lookup failed after {retries} attempts: {e}")
    return {}


def save_book_async(con: sqlite3.Connection, isbn: str, frame: np.ndarray) -> None:
    def _run() -> None:
        meta = lookup_google_books(isbn) if _api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}
        db_insert(con, meta)
        with open(os.path.join(BOOKS_DIR, f"{isbn}.json"), "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        title = meta.get("title") or isbn
        print(f"  Metadata saved: {title}")
        play(SOUND_READY)

    cv2.imwrite(os.path.join(BOOKS_DIR, f"{isbn}.jpg"), frame)
    threading.Thread(target=_run, daemon=True).start()


# ── Overlay ───────────────────────────────────────────────────────────────────

def draw_overlay(
    frame: np.ndarray,
    locked_isbn: str | None,
    is_duplicate: bool,
    count: int,
    lock_progress: float,   # 0.0 – 1.0
    auto_snap_secs: float = AUTO_SNAP_SECS,
) -> np.ndarray:
    display = frame.copy()
    h, w = display.shape[:2]

    # Counter + delay badge
    badge_w = 320
    cv2.rectangle(display, (w - badge_w, 0), (w, 80), (40, 40, 40), -1)
    cv2.putText(display, f"Scanned: {count}", (w - badge_w + 12, 38),
                cv2.FONT_HERSHEY_SIMPLEX, 1.2, LABEL_COLOR, 2)
    cv2.putText(display, f"Delay: {auto_snap_secs:.1f}s  ( i / o )", (w - badge_w + 12, 70),
                cv2.FONT_HERSHEY_SIMPLEX, 0.8, LOCKED_COLOR, 1)

    banner_h = 80

    if is_duplicate:
        cv2.rectangle(display, (0, 0), (w, banner_h), (0, 100, 200), -1)
        cv2.putText(display, f"Already in library: {locked_isbn}", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, FLASH_COLOR, 3)

    elif locked_isbn:
        cv2.rectangle(display, (0, 0), (w, banner_h), (0, 160, 0), -1)
        cv2.putText(display, f"ISBN: {locked_isbn}", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.6, FLASH_COLOR, 3)

        # Progress bar
        bar_y = banner_h + 8
        bar_h = 16
        cv2.rectangle(display, (0, bar_y), (w, bar_y + bar_h), (30, 30, 30), -1)
        filled = int(w * lock_progress)
        cv2.rectangle(display, (0, bar_y), (filled, bar_y + bar_h), BARCODE_COLOR, -1)

        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, BARCODE_COLOR, 2)

    else:
        cv2.putText(display, "Point barcode at camera", (20, 56),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.4, LOCKED_COLOR, 3)
        cv2.putText(display, "S = snapshot   Q = quit", (20, h - 16),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, SKIP_COLOR, 2)

    return display


# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    os.makedirs(BOOKS_DIR, exist_ok=True)
    os.makedirs(UNREAD_DIR, exist_ok=True)
    con = db_connect()
    count = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]

    print(f"\n=== Book Scanner ===")
    print(f"  Library : {DB_PATH}  ({count} books)")
    print(f"  Auto-snap after {AUTO_SNAP_SECS}s lock")
    print(f"  S = snapshot   Q = quit\n")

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

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            display_frame = cv2.flip(frame, 1)
            results = zxingcpp.read_barcodes(frame, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            isbn = next((r.text for r in results if valid_isbn(r.text)), None)

            now = time.monotonic()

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

            # Auto-snap
            lock_progress = 0.0
            if locked_isbn and not is_duplicate and lock_start:
                lock_progress = min((now - lock_start) / auto_snap_secs, 1.0)
                if lock_progress >= 1.0:
                    save_book_async(con, locked_isbn, frame)
                    count += 1
                    print(f"  [{count}] Saved: {locked_isbn}")
                    play(SOUND_SAVED)
                    flash = display_frame.copy()
                    cv2.putText(flash, "SAVED!", (frame.shape[1] // 2 - 140, frame.shape[0] // 2),
                                cv2.FONT_HERSHEY_SIMPLEX, 4.0, FLASH_COLOR, 6)
                    cv2.imshow("Book Scanner", flash)
                    cv2.waitKey(500)
                    locked_isbn = None
                    is_duplicate = False
                    lock_start = 0.0
                    continue

            cv2.imshow("Book Scanner", draw_overlay(display_frame, locked_isbn, is_duplicate, count, lock_progress, auto_snap_secs))

            key = cv2.waitKey(1) & 0xFF
            if key == ord("i"):
                auto_snap_secs = max(0.5, auto_snap_secs - 0.5)
                print(f"  Delay: {auto_snap_secs:.1f}s")
            elif key == ord("o"):
                auto_snap_secs = min(5.0, auto_snap_secs + 0.5)
                print(f"  Delay: {auto_snap_secs:.1f}s")
            elif key in (ord("s"), ord("S")):
                snap_path = os.path.join(UNREAD_DIR, f"snap_{int(time.time())}.jpg")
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
