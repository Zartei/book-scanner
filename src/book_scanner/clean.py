import cv2
import json
import sys
import argparse
from pathlib import Path
from sqlalchemy.orm import Session

from book_scanner.storage import unread_dir, shelf_dir, load_bookshelves, data_dir
from book_scanner.database import get_engine, db_has_isbn, db_upsert
from book_scanner.api import lookup_google_books, get_api_key
from book_scanner.scanner_core import try_decode


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv()

    parser = argparse.ArgumentParser(description="Recover barcodes from unread snapshots")
    parser.add_argument("--bookshelf", default=None, help="Bookshelf slug to file recovered books under")
    parser.add_argument("--shelf", type=int, default=1, help="Shelf number within the bookshelf")
    args = parser.parse_args()

    bookshelves = load_bookshelves()
    if not bookshelves:
        print("No bookshelves configured. Run 'book-scanner' first to set them up.")
        sys.exit(1)

    bookshelf_slug = args.bookshelf or bookshelves[0]["slug"]
    valid_slugs = [bs["slug"] for bs in bookshelves]
    if bookshelf_slug not in valid_slugs:
        print(f"Unknown bookshelf '{bookshelf_slug}'. Available: {', '.join(valid_slugs)}")
        sys.exit(1)

    snaps = sorted(
        p for p in unread_dir().iterdir()
        if p.suffix.lower() in (".jpg", ".png")
    )
    if not snaps:
        print("No snapshots found in", unread_dir())
        return

    engine = get_engine(db_path=data_dir() / "library.db")
    session = Session(engine)

    print(f"\nProcessing {len(snaps)} snapshot(s) -> {bookshelf_slug} / shelf {args.shelf}\n")
    recovered = 0
    failed: list[str] = []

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

        if db_has_isbn(session, isbn, bookshelf_slug):
            print(f"duplicate ({isbn}), removing snap")
            path.unlink()
            continue

        print(f"ISBN {isbn}")
        meta = lookup_google_books(isbn) if get_api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}

        meta["bookshelf"] = bookshelf_slug
        meta["shelf"] = args.shelf
        db_upsert(session, meta)

        target_dir = shelf_dir(bookshelf_slug, args.shelf)
        dest = target_dir / f"{isbn}.jpg"
        path.rename(dest)

        json_path = target_dir / f"{isbn}.json"
        with open(json_path, "w") as f:
            json.dump(meta, f, indent=2, ensure_ascii=False)

        title = meta.get("title") or isbn
        print(f"  -> {title}")
        recovered += 1

    session.close()
    print(f"\nRecovered: {recovered}  |  Failed: {len(failed)}")
    if failed:
        print("Could not decode:")
        for f in failed:
            print(f"    {f}")


if __name__ == "__main__":
    main()
