import cv2
import os
import sys
import time
import json
import sqlite3
import threading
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

SCAN_BOX_W = 0.65
SCAN_BOX_H = 0.50

BOOKS_DIR  = "books"
UNREAD_DIR = os.path.join(BOOKS_DIR, "unread")
DB_PATH    = os.path.join(BOOKS_DIR, "library.db")


def _api_key() -> str:
    return os.environ.get("GOOGLE_BOOKS_API_KEY", "")


def scan_box_rect(w: int, h: int) -> tuple[int, int, int, int]:
    bw, bh = int(w * SCAN_BOX_W), int(h * SCAN_BOX_H)
    x1 = (w - bw) // 2
    y1 = (h - bh) // 2
    return x1, y1, x1 + bw, y1 + bh


def valid_isbn(text: str) -> bool:
    if not text.isdigit():
        return False
    return (len(text) == 13 and text.startswith(("978", "979"))) or len(text) == 12


def upc_to_isbn13(upc: str) -> str | None:
    """Convert a 12-digit UPC-A to ISBN-13 if it encodes a bookland EAN."""
    # Some US book UPCs embed the ISBN-10 — try prepending 978 and recomputing check digit
    if len(upc) != 12:
        return None
    candidate = "978" + upc[1:10]  # strip UPC country prefix, take 9 digits
    total = sum((3 if i % 2 else 1) * int(d) for i, d in enumerate(candidate))
    check = (10 - (total % 10)) % 10
    isbn13 = candidate + str(check)
    if isbn13.startswith(("978", "979")):
        return isbn13
    return None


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
    # For UPC-A fall back to raw number search if ISBN conversion didn't help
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
    """Fetch metadata and persist in a background thread — camera stays live."""
    def _run() -> None:
        meta = lookup_google_books(isbn) if _api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}
        db_insert(con, meta)
        with open(os.path.join(BOOKS_DIR, f"{isbn}.json"), "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)
        title = meta.get("title") or isbn
        print(f"  Metadata saved: {title}")

    cv2.imwrite(os.path.join(BOOKS_DIR, f"{isbn}.jpg"), frame)
    threading.Thread(target=_run, daemon=True).start()


# ── Overlay ───────────────────────────────────────────────────────────────────

def draw_overlay(frame: np.ndarray, locked_isbn: str | None, is_duplicate: bool, count: int) -> np.ndarray:
    display = frame.copy()
    h, w = display.shape[:2]
    bx1, by1, bx2, by2 = scan_box_rect(w, h)

    color = BARCODE_COLOR if (locked_isbn and not is_duplicate) else (DUP_COLOR if is_duplicate else LOCKED_COLOR)
    cv2.rectangle(display, (bx1, by1), (bx2, by2), color, 2)
    arm = 20
    for cx, cy, dx, dy in [(bx1, by1, 1, 1), (bx2, by1, -1, 1), (bx1, by2, 1, -1), (bx2, by2, -1, -1)]:
        cv2.line(display, (cx, cy), (cx + dx * arm, cy), color, 3)
        cv2.line(display, (cx, cy), (cx, cy + dy * arm), color, 3)
    cv2.putText(display, "Align barcode here", (bx1, by1 - 10),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, color, 1)

    cv2.rectangle(display, (w - 160, 0), (w, 44), (40, 40, 40), -1)
    cv2.putText(display, f"Scanned: {count}", (w - 150, 30),
                cv2.FONT_HERSHEY_SIMPLEX, 0.7, LABEL_COLOR, 2)

    if is_duplicate:
        cv2.rectangle(display, (0, 0), (w, 60), (0, 100, 200), -1)
        cv2.putText(display, f"Already in library: {locked_isbn}", (20, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.0, FLASH_COLOR, 2)
    elif locked_isbn:
        cv2.rectangle(display, (0, 0), (w, 60), (0, 160, 0), -1)
        cv2.putText(display, f"ISBN: {locked_isbn}", (20, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, FLASH_COLOR, 3)
        cv2.putText(display, "SPACE = save   S = snapshot   Q = quit", (20, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, BARCODE_COLOR, 1)
    else:
        cv2.putText(display, "Point barcode at camera", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, LOCKED_COLOR, 2)
        cv2.putText(display, "S = snapshot without barcode   Q = quit", (20, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.55, SKIP_COLOR, 1)

    return display


# ── Main loop ─────────────────────────────────────────────────────────────────

def main() -> None:
    os.makedirs(BOOKS_DIR, exist_ok=True)
    os.makedirs(UNREAD_DIR, exist_ok=True)
    con = db_connect()
    count = con.execute("SELECT COUNT(*) FROM books").fetchone()[0]

    print(f"\n=== Book Scanner ===")
    print(f"  Library : {DB_PATH}  ({count} books)")
    print(f"  SPACE   = save barcode")
    print(f"  S       = snapshot (no barcode needed)")
    print(f"  Q       = quit\n")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("ERROR: Could not open camera")
        sys.exit(1)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    locked_isbn: str | None = None
    is_duplicate = False
    last_seen: float = 0.0
    STICKY_SECS = 1.5  # keep lock this long after barcode leaves frame

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            display_frame = cv2.flip(frame, 1)  # mirror for natural movement
            h, w = frame.shape[:2]
            x1, y1, x2, y2 = scan_box_rect(w, h)
            crop = frame[y1:y2, x1:x2]
            results = zxingcpp.read_barcodes(crop, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            isbn = None
            for r in results:
                if not valid_isbn(r.text):
                    continue
                # Try converting UPC-A to ISBN-13
                if len(r.text) == 12:
                    isbn = upc_to_isbn13(r.text) or r.text
                else:
                    isbn = r.text
                break

            if isbn:
                last_seen = time.monotonic()
                if isbn != locked_isbn:
                    locked_isbn = isbn
                    is_duplicate = db_has_isbn(con, isbn)
                    if is_duplicate:
                        print(f"  Duplicate: {isbn} already in library")
            elif locked_isbn and (time.monotonic() - last_seen) > STICKY_SECS:
                locked_isbn = None
                is_duplicate = False

            cv2.imshow("Book Scanner", draw_overlay(display_frame, locked_isbn, is_duplicate, count))

            key = cv2.waitKey(1) & 0xFF

            if key == ord(" ") and locked_isbn and valid_isbn(locked_isbn) and not is_duplicate:
                save_book_async(con, locked_isbn, frame)
                count += 1
                print(f"  [{count}] Queued: {locked_isbn} (fetching metadata...)")
                flash = display_frame.copy()
                cv2.putText(flash, "SAVED!", (frame.shape[1] // 2 - 100, frame.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 2.5, FLASH_COLOR, 5)
                cv2.imshow("Book Scanner", flash)
                cv2.waitKey(400)
                locked_isbn = None
                is_duplicate = False

            elif key in (ord("s"), ord("S")):
                snap_path = os.path.join(UNREAD_DIR, f"snap_{int(time.time())}.jpg")
                cv2.imwrite(snap_path, frame)
                print(f"  Snapshot saved -> {snap_path}")
                flash = display_frame.copy()
                cv2.putText(flash, "SNAPSHOT", (frame.shape[1] // 2 - 130, frame.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 2.5, SNAP_COLOR, 5)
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
