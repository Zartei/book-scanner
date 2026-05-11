import cv2
import numpy as np
from unittest.mock import patch, MagicMock
from book_scanner.scanner_core import try_decode, prepare_variants


def test_prepare_variants():
    img = np.zeros((100, 100, 3), dtype=np.uint8)
    variants = prepare_variants(img)

    assert len(variants) == 5
    assert variants[0].shape == (100, 100, 3)  # BGR original
    assert variants[1].shape == (100, 100)     # gray
    assert variants[2].shape == (100, 100)     # sharp
    assert variants[3].shape == (100, 100)     # enhanced
    assert variants[4].shape == (100, 100)     # adaptive


@patch("book_scanner.scanner_core.zxingcpp.read_barcodes")
def test_try_decode_success(mock_read_barcodes):
    mock_result = MagicMock()
    mock_result.text = "9780131103627"
    mock_read_barcodes.return_value = [mock_result]

    img = np.zeros((100, 100, 3), dtype=np.uint8)
    isbn = try_decode(img)

    assert isbn == "9780131103627"
    mock_read_barcodes.assert_called()
