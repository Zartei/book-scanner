import cv2
import json
import sys
from pathlib import Path

from config import UNREAD_DIR
from database import db_connect, db_insert
from api import lookup_google_books, get_api_key
from scanner_core import try_decode
from book_scanner import shelf_dir # reuse from book_scanner

def main(shelf: int = 1) -> None:
    snaps = sorted(
        [p for p in UNREAD_DIR.iterdir() if p.suffix.lower() in (".jpg", ".png")]
    )
    if not snaps:
        print("No snapshots found in", UNREAD_DIR)
        return

    print(f"\n=== Clean Snaps ===  ({len(snaps)} images)  shelf {shelf}\n")
    con = db_connect()

    recovered = 0
    failed = []

    for path in snaps:
        img = cv2.imread(str(path))
        if img is None:
            print(f"  [skip] Cannot read {path.name}")
            continue

        print(f"  Scanning {path.name} ...", end=" ", flush=True)
        isbn = try_decode(img)

        if not isbn:
            print("no barcode found")
            failed.append(path.name)
            continue

        if con.execute("SELECT 1 FROM books WHERE isbn = ?", (isbn,)).fetchone():
            print(f"duplicate ({isbn}), removing snap")
            path.unlink()
            continue

        print(f"ISBN {isbn}")

        meta = lookup_google_books(isbn) if get_api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}

        meta["shelf"] = shelf
        db_insert(con, meta)
        
        target_dir = shelf_dir(shelf)
        dest = target_dir / f"{isbn}.jpg"
        path.rename(dest)
        
        json_path = target_dir / f"{isbn}.json"
        with open(json_path, "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        title = meta.get("title") or isbn
        print(f"    -> Saved: {title}")
        recovered += 1

    con.close()

    print(f"\nDone.  {recovered} recovered,  {len(failed)} still unreadable.")
    if failed:
        print("  Still in unread/:")
        for f in failed:
            print(f"    {f}")

if __name__ == "__main__":
    main(shelf=int(sys.argv[1]) if len(sys.argv) > 1 else 1)
