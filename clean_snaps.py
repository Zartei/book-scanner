import cv2
import os
import json
import numpy as np
import zxingcpp
from book_scanner import valid_isbn, lookup_google_books, db_connect, db_insert, shelf_dir, BOOKS_DIR, UNREAD_DIR, _api_key

BARCODE_FORMATS = zxingcpp.BarcodeFormats(zxingcpp.EAN13 | zxingcpp.EAN8 | zxingcpp.UPCA)


def prepare_variants(img: np.ndarray) -> list[np.ndarray]:
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)

    # Sharpen
    blurred = cv2.GaussianBlur(gray, (0, 0), 3)
    sharp = cv2.addWeighted(gray, 1.5, blurred, -0.5, 0)

    # CLAHE — boosts local contrast, helps dark/low-contrast barcodes
    clahe = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8))
    enhanced = clahe.apply(gray)

    # Adaptive threshold
    adaptive = cv2.adaptiveThreshold(
        gray, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 15, 4
    )

    return [img, gray, sharp, enhanced, adaptive]


def try_decode(img: np.ndarray) -> str | None:
    variants = prepare_variants(img)

    for scale in [1.0, 1.5, 2.0, 3.0]:
        for variant in variants:
            target = cv2.resize(variant, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1.0 else variant
            results = zxingcpp.read_barcodes(target, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            for r in results:
                if valid_isbn(r.text):
                    return r.text

    # Try small rotations on the sharpened grayscale
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    h, w = gray.shape
    for angle in range(-15, 16, 3):
        if angle == 0:
            continue
        M = cv2.getRotationMatrix2D((w / 2, h / 2), angle, 1.0)
        rotated = cv2.warpAffine(gray, M, (w, h), flags=cv2.INTER_CUBIC)
        for scale in [1.0, 2.0]:
            target = cv2.resize(rotated, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1.0 else rotated
            results = zxingcpp.read_barcodes(target, formats=BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            for r in results:
                if valid_isbn(r.text):
                    return r.text

    return None


def main(shelf: int = 1) -> None:
    snaps = sorted(f for f in os.listdir(UNREAD_DIR) if f.lower().endswith((".jpg", ".png")))
    if not snaps:
        print("No snapshots found in", UNREAD_DIR)
        return

    print(f"\n=== Clean Snaps ===  ({len(snaps)} images)  shelf {shelf}\n")
    con = db_connect()

    recovered = 0
    failed = []

    for filename in snaps:
        path = os.path.join(UNREAD_DIR, filename)
        img = cv2.imread(path)
        if img is None:
            print(f"  [skip] Cannot read {filename}")
            continue

        print(f"  Scanning {filename} ...", end=" ", flush=True)
        isbn = try_decode(img)

        if not isbn:
            print("no barcode found")
            failed.append(filename)
            continue

        if db_connect().execute("SELECT 1 FROM books WHERE isbn = ?", (isbn,)).fetchone():
            print(f"duplicate ({isbn}), removing snap")
            os.remove(path)
            continue

        print(f"ISBN {isbn}")

        meta = lookup_google_books(isbn) if _api_key() else {"isbn": isbn}
        if not meta:
            meta = {"isbn": isbn}

        meta["shelf"] = shelf
        db_insert(con, meta)
        dest = os.path.join(shelf_dir(shelf), f"{isbn}.jpg")
        os.rename(path, dest)
        with open(os.path.join(shelf_dir(shelf), f"{isbn}.json"), "w") as f:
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
    import sys
    main(shelf=int(sys.argv[1]) if len(sys.argv) > 1 else 1)
