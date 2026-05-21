import sys
import time
import json
import threading

from pathlib import Path


def main() -> None:
    print("Starting book-scanner…", flush=True)

    import cv2
    import numpy as np
    import zxingcpp
    from sqlalchemy.orm import Session
    from dotenv import load_dotenv
    from book_scanner.config import (
        AUTO_SNAP_SECS, STICKY_SECS, SOUND_SAVED, SOUND_READY,
        BARCODE_FORMATS,
    )
    from book_scanner.utils import play, valid_isbn, is_upc
    from book_scanner.storage import data_dir, shelf_dir, unread_dir, load_bookshelves, save_bookshelves
    from book_scanner.database import get_engine, db_has_isbn, db_upsert
    from book_scanner.api import lookup_google_books, get_api_key
    from book_scanner.ui import draw_overlay, draw_nav_bar, NAV_H

    load_dotenv()

    def _setup_bookshelves() -> list[dict]:
        print("\n=== First-time setup: configure your bookshelves ===")
        print("A bookshelf is a physical bookcase. Each has one or more shelves (rows).")
        bookshelves = []
        while True:
            label = input("\nBookshelf name (e.g. 'Living Room') or Enter to finish: ").strip()
            if not label:
                if not bookshelves:
                    print("You need at least one bookshelf.")
                    continue
                break
            slug = label.lower().replace(" ", "_")
            while True:
                try:
                    n = int(input(f"  How many shelves does '{label}' have? "))
                    if n < 1:
                        raise ValueError
                    break
                except ValueError:
                    print("  Please enter a positive number.")
            bookshelves.append({"slug": slug, "label": label, "shelves": n})
            print(f"  Added: {label} ({n} shelf{'s' if n > 1 else ''})")

        save_bookshelves(bookshelves)
        print(f"\nSaved {len(bookshelves)} bookshelf(ves) to {data_dir() / 'bookshelves.json'}")
        return bookshelves

    def save_book_async(session: Session, isbn: str, bookshelf_slug: str, shelf: int, frame: np.ndarray) -> None:
        def _run() -> None:
            meta = lookup_google_books(isbn) if get_api_key() else {"isbn": isbn}
            if not meta:
                meta = {"isbn": isbn}
            meta["bookshelf"] = bookshelf_slug
            meta["shelf"] = shelf
            db_upsert(session, meta)

            dest_dir = shelf_dir(bookshelf_slug, shelf)
            json_path = dest_dir / f"{isbn}.json"
            with open(json_path, "w") as f:
                json.dump(meta, f, indent=2, ensure_ascii=False)

            title = meta.get("title") or isbn
            print(f"  Metadata saved: {title}  ({bookshelf_slug} / shelf {shelf})")
            play(SOUND_READY)

        img_path = shelf_dir(bookshelf_slug, shelf) / f"{isbn}.jpg"
        cv2.imwrite(str(img_path), frame)
        threading.Thread(target=_run, daemon=True).start()

    data = data_dir()
    data.mkdir(parents=True, exist_ok=True)
    unread_dir().mkdir(parents=True, exist_ok=True)

    bookshelves = load_bookshelves()
    if not bookshelves:
        bookshelves = _setup_bookshelves()

    engine = get_engine(db_path=data / "library.db")
    session = Session(engine)
    count = session.execute(
        __import__("sqlalchemy").text("SELECT COUNT(*) FROM books")
    ).scalar() or 0

    print(f"\n=== Book Scanner ===")
    print(f"  Data:    {data}")
    print(f"  Books:   {count} in library")
    print(f"  Bookshelves: {', '.join(bs['label'] for bs in bookshelves)}")
    print(f"  Keys:  [ / ] = prev/next bookshelf  |  1-9 = shelf  |  i/o = delay  |  s = snap  |  q = quit\n")

    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("Cannot open camera")
        session.close()
        sys.exit(1)

    cv2.namedWindow("Book Scanner")

    active_bookshelf_idx = 0
    active_shelf = 1
    locked_isbn: str | None = None
    is_duplicate = False
    lock_start: float = 0.0
    auto_snap_secs = AUTO_SNAP_SECS
    focus_region: tuple | None = None
    nav_hit_regions: list[dict] = []

    def on_mouse(event, x, y, flags, param):
        nonlocal focus_region, active_bookshelf_idx, active_shelf
        if event == cv2.EVENT_LBUTTONDOWN:
            # Check nav bar hit regions first
            for region in nav_hit_regions:
                rx1, ry1, rx2, ry2 = region["rect"]
                if rx1 <= x <= rx2 and ry1 <= y <= ry2:
                    if region["action"] == "bookshelf":
                        active_bookshelf_idx = region["value"]
                        active_shelf = 1
                    elif region["action"] == "shelf_prev":
                        active_shelf = max(1, active_shelf - 1)
                    elif region["action"] == "shelf_next":
                        max_s = bookshelves[active_bookshelf_idx]["shelves"]
                        active_shelf = min(max_s, active_shelf + 1)
                    return
            # Click below nav bar sets focus region
            if y > NAV_H:
                focus_region = (x, y)

    cv2.setMouseCallback("Book Scanner", on_mouse)

    while True:
        ret, frame = cap.read()
        if not ret:
            break

        key = cv2.waitKey(1) & 0xFF
        if key == ord("q") or key == ord("Q"):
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

        results = focused_results or zxingcpp.read_barcodes(
            cv2.cvtColor(display_frame, cv2.COLOR_BGR2GRAY),
            formats=BARCODE_FORMATS,
        )

        isbn = next((r.text for r in results if valid_isbn(r.text)), None)
        upc  = next((r.text for r in results if is_upc(r.text)), None)

        now = time.monotonic()

        if upc and not locked_isbn:
            upc_path = unread_dir() / f"{upc}.png"
            if not upc_path.exists():
                cv2.imwrite(str(upc_path), frame)
                print(f"  UPC {upc} saved to unread/")
                play(SOUND_SAVED)

        if isbn:
            if isbn != locked_isbn:
                locked_isbn = isbn
                lock_start = now
                is_duplicate = db_has_isbn(
                    session, isbn, bookshelves[active_bookshelf_idx]["slug"]
                )
        else:
            if locked_isbn and (now - lock_start) > STICKY_SECS:
                locked_isbn = None
                is_duplicate = False

        lock_progress = 0.0
        if locked_isbn and not is_duplicate:
            elapsed = now - lock_start
            lock_progress = min(elapsed / auto_snap_secs, 1.0)
            if elapsed >= auto_snap_secs:
                bs = bookshelves[active_bookshelf_idx]
                print(f"  Auto-saved: {locked_isbn}  ({bs['label']} / shelf {active_shelf})")
                play(SOUND_SAVED)
                save_book_async(session, locked_isbn, bs["slug"], active_shelf, frame)
                count += 1
                flash = display_frame.copy()
                cv2.putText(flash, f"SAVED!  Shelf {active_shelf}",
                            (frame.shape[1] // 2 - 260, frame.shape[0] // 2),
                            cv2.FONT_HERSHEY_SIMPLEX, 3.5, (255, 255, 255), 6)
                cv2.imshow("Book Scanner", flash)
                cv2.waitKey(500)
                locked_isbn = None
                is_duplicate = False

        bs_label = bookshelves[active_bookshelf_idx]["label"] if bookshelves else ""
        display_frame, nav_hit_regions = draw_nav_bar(
            display_frame, bookshelves, active_bookshelf_idx, active_shelf
        )
        display_frame = draw_overlay(
            display_frame, locked_isbn, is_duplicate, count,
            lock_progress, auto_snap_secs, bs_label, active_shelf, focus_region,
        )
        cv2.imshow("Book Scanner", display_frame)

        # Keyboard
        if key in (ord("i"), ord("I")):
            auto_snap_secs = max(0.2, auto_snap_secs - 0.5)
            print(f"  Delay: {auto_snap_secs:.1f}s")
        elif key in (ord("o"), ord("O")):
            auto_snap_secs = min(5.0, auto_snap_secs + 0.5)
            print(f"  Delay: {auto_snap_secs:.1f}s")
        elif key in (ord("s"), ord("S")):
            snap_path = unread_dir() / f"snap_{int(time.time())}.png"
            cv2.imwrite(str(snap_path), frame)
            print(f"  Snapshot -> {snap_path}")
            flash = display_frame.copy()
            cv2.putText(flash, "SNAPSHOT", (frame.shape[1] // 2 - 200, frame.shape[0] // 2),
                        cv2.FONT_HERSHEY_SIMPLEX, 4.0, (200, 200, 0), 6)
            cv2.imshow("Book Scanner", flash)
            cv2.waitKey(400)
        elif key == ord("["):
            active_bookshelf_idx = (active_bookshelf_idx - 1) % len(bookshelves)
            active_shelf = 1
            print(f"  Bookshelf: {bookshelves[active_bookshelf_idx]['label']}")
        elif key == ord("]"):
            active_bookshelf_idx = (active_bookshelf_idx + 1) % len(bookshelves)
            active_shelf = 1
            print(f"  Bookshelf: {bookshelves[active_bookshelf_idx]['label']}")
        elif ord("1") <= key <= ord("9"):
            requested = key - ord("0")
            max_shelf = bookshelves[active_bookshelf_idx]["shelves"]
            active_shelf = min(requested, max_shelf)
            print(f"  Shelf: {active_shelf}")

    cap.release()
    cv2.destroyAllWindows()
    session.close()
    print(f"\nDone. {count} books in library.")


if __name__ == "__main__":
    main()
