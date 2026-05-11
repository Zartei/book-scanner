import cv2
import numpy as np
import zxingcpp
from config import CLEAN_BARCODE_FORMATS
from utils import valid_isbn

def prepare_variants(img: np.ndarray) -> list[np.ndarray]:
    """Generates multiple enhanced variants of an image to improve barcode scanning."""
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
    """Attempts to decode a barcode from an image using various scales, variants, and rotations."""
    variants = prepare_variants(img)

    for scale in [1.0, 1.5, 2.0, 3.0]:
        for variant in variants:
            target = cv2.resize(variant, None, fx=scale, fy=scale, interpolation=cv2.INTER_CUBIC) if scale > 1.0 else variant
            results = zxingcpp.read_barcodes(target, formats=CLEAN_BARCODE_FORMATS, try_rotate=True, try_downscale=True)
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
            results = zxingcpp.read_barcodes(target, formats=CLEAN_BARCODE_FORMATS, try_rotate=True, try_downscale=True)
            for r in results:
                if valid_isbn(r.text):
                    return r.text

    return None
