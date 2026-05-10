import cv2
import os
import sys
import time
import json
import numpy as np
import requests
import zxingcpp
from dotenv import load_dotenv

load_dotenv()

GUIDE_COLOR    = (0, 255, 0)
LOCKED_COLOR   = (0, 220, 255)
LABEL_COLOR    = (255, 255, 255)
SKIP_COLOR     = (80, 80, 255)
FLASH_COLOR    = (255, 255, 255)
BARCODE_COLOR  = (0, 255, 128)

BARCODE_FORMATS = zxingcpp.BarcodeFormats(zxingcpp.EAN13 | zxingcpp.EAN8)

def _api_key() -> str:
    return os.environ.get("GOOGLE_BOOKS_API_KEY", "")


def guide_rect(w: int, h: int) -> tuple[int, int, int, int]:
    margin_x = int(w * 0.15)
    margin_y = int(h * 0.10)
    return margin_x, margin_y, w - margin_x, h - margin_y


INSTRUCTIONS = {
    "Front cover": "Stand book upright, face the camera straight-on",
    "Spine":       "Turn book so spine faces camera, keep it vertical",
    "Back cover":  "Flip book around, back facing camera straight-on",
}


def draw_corners(img: np.ndarray, x1: int, y1: int, x2: int, y2: int, color: tuple, arm: int = 30) -> None:
    for cx, cy, dx, dy in [(x1, y1, 1, 1), (x2, y1, -1, 1), (x1, y2, 1, -1), (x2, y2, -1, -1)]:
        cv2.line(img, (cx, cy), (cx + dx * arm, cy), color, 3)
        cv2.line(img, (cx, cy), (cx, cy + dy * arm), color, 3)


def draw_overlay(frame: np.ndarray, label: str) -> np.ndarray:
    display = frame.copy()
    h, w = display.shape[:2]
    x1, y1, x2, y2 = guide_rect(w, h)

    cv2.rectangle(display, (x1, y1), (x2, y2), GUIDE_COLOR, 2)
    draw_corners(display, x1, y1, x2, y2, GUIDE_COLOR)

    cv2.putText(display, label, (x1, y1 - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.9, GUIDE_COLOR, 2)

    hint = INSTRUCTIONS.get(label, "")
    cv2.putText(display, hint, (x1, y2 + 28),
                cv2.FONT_HERSHEY_SIMPLEX, 0.6, LABEL_COLOR, 1)

    cv2.putText(display, "SPACE = capture   Q = skip", (x1, h - 12),
                cv2.FONT_HERSHEY_SIMPLEX, 0.55, SKIP_COLOR, 1)

    return display


def capture_photo(cap: cv2.VideoCapture, label: str, save_path: str) -> bool:
    print(f"\n  [{label}]  SPACE = capture  |  Q = skip")
    while True:
        ret, frame = cap.read()
        if not ret:
            print("  ERROR: cannot read from camera")
            return False

        cv2.imshow("Book Scanner", draw_overlay(frame, label))

        key = cv2.waitKey(1) & 0xFF
        if key == ord(" "):
            cv2.imwrite(save_path, frame)
            print(f"  Saved -> {save_path}")
            flash = frame.copy()
            cv2.putText(flash, "CAPTURED!", (frame.shape[1] // 2 - 120, frame.shape[0] // 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 2.0, FLASH_COLOR, 4)
            cv2.imshow("Book Scanner", flash)
            cv2.waitKey(500)
            return True
        elif key in (ord("q"), ord("Q")):
            print(f"  Skipped {label}")
            return False


def scan_frame_for_isbn(frame: np.ndarray) -> tuple[str | None, list]:
    """Return (isbn_or_None, list_of_barcode_results) from a live frame."""
    results = zxingcpp.read_barcodes(frame, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
    for r in results:
        if r.text.startswith(("978", "979")) or len(r.text) in (10, 13):
            return r.text, results
    return None, results


def draw_barcode_overlay(frame: np.ndarray, results: list, isbn: str | None) -> np.ndarray:
    display = frame.copy()
    h, w = display.shape[:2]

    for r in results:
        pts = np.array([[p.x, p.y] for p in [
            r.position.top_left, r.position.top_right,
            r.position.bottom_right, r.position.bottom_left,
        ]], dtype=np.int32)
        cv2.polylines(display, [pts], True, BARCODE_COLOR, 3)

    if isbn:
        # Green banner at top
        cv2.rectangle(display, (0, 0), (w, 60), (0, 180, 0), -1)
        cv2.putText(display, f"ISBN: {isbn}", (20, 42),
                    cv2.FONT_HERSHEY_SIMPLEX, 1.2, (255, 255, 255), 3)
        cv2.putText(display, "SPACE = save   Q = skip", (20, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, BARCODE_COLOR, 2)
    else:
        cv2.putText(display, "Point barcode at camera", (20, 40),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.9, LOCKED_COLOR, 2)
        cv2.putText(display, "Move closer & keep flat   Q = skip", (20, h - 12),
                    cv2.FONT_HERSHEY_SIMPLEX, 0.6, SKIP_COLOR, 1)

    return display


def live_barcode_scan(cap: cv2.VideoCapture, out_dir: str) -> str | None:
    """Live barcode scanning — highlights barcode, locks ISBN, SPACE saves. Returns ISBN or None."""
    print("\n  [Barcode scan]  point barcode at camera  |  SPACE = save when locked  |  Q = skip")
    locked_isbn: str | None = None

    while True:
        ret, frame = cap.read()
        if not ret:
            return None

        isbn, results = scan_frame_for_isbn(frame)
        if isbn:
            locked_isbn = isbn

        display = draw_barcode_overlay(frame, results, locked_isbn)
        cv2.imshow("Book Scanner", display)

        key = cv2.waitKey(1) & 0xFF
        if key == ord(" ") and locked_isbn:
            save_path = os.path.join(out_dir, f"{locked_isbn}.jpg")
            cv2.imwrite(save_path, frame)
            print(f"  Saved -> {save_path}")
            flash = frame.copy()
            cv2.putText(flash, "SAVED!", (frame.shape[1] // 2 - 80, frame.shape[0] // 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 2.5, FLASH_COLOR, 5)
            cv2.imshow("Book Scanner", flash)
            cv2.waitKey(600)
            return locked_isbn
        elif key in (ord("q"), ord("Q")):
            print("  Barcode scan skipped")
            return None


def lookup_google_books(isbn: str, retries: int = 3, backoff: float = 2.0) -> dict:
    params: dict = {"q": f"isbn:{isbn}"}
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
                "title":       info.get("title", ""),
                "authors":     info.get("authors", []),
                "publisher":   info.get("publisher", ""),
                "published":   info.get("publishedDate", ""),
                "page_count":  info.get("pageCount"),
                "categories":  info.get("categories", []),
                "description": info.get("description", ""),
                "thumbnail":   info.get("imageLinks", {}).get("thumbnail", ""),
                "isbn":        isbn,
            }
        except Exception as e:
            if attempt < retries:
                print(f"  Lookup failed (attempt {attempt}/{retries}), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff *= 2
            else:
                print(f"  Google Books lookup failed after {retries} attempts: {e}")
    return {}


def main() -> None:
    out_dir = os.path.join("books", f"test_{int(time.time())}")
    os.makedirs(out_dir, exist_ok=True)
    print(f"\n=== Book Scanner ===\nSaving to: {out_dir}/\n")

    if not _api_key():
        print("  Note: set GOOGLE_BOOKS_API_KEY in .env for metadata lookup\n")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("ERROR: Could not open camera (index 0)")
        sys.exit(1)

    cap.set(cv2.CAP_PROP_FRAME_WIDTH, 1280)
    cap.set(cv2.CAP_PROP_FRAME_HEIGHT, 720)

    try:
        isbn = live_barcode_scan(cap, out_dir)
    finally:
        cap.release()
        cv2.destroyAllWindows()

    if isbn:
        print(f"\n  ISBN: {isbn}")
        if _api_key():
            print("  Looking up metadata...")
            meta = lookup_google_books(isbn)
            if meta:
                meta_path = os.path.join(out_dir, f"{isbn}.json")
                with open(meta_path, "w") as f:
                    json.dump(meta, f, indent=2, ensure_ascii=False)
                print(f"  Title:     {meta.get('title')}")
                print(f"  Authors:   {', '.join(meta.get('authors', []))}")
                print(f"  Publisher: {meta.get('publisher')}  ({meta.get('published')})")
                print(f"  Saved  ->  {meta_path}")
            else:
                print(f"  No metadata found for ISBN {isbn}")


if __name__ == "__main__":
    main()
