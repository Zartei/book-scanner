import json
import pytest
from pathlib import Path
from book_scanner.storage import data_dir, load_bookshelves, save_bookshelves, shelf_dir, unread_dir


def test_data_dir_env_override(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_SCANNER_DATA_DIR", str(tmp_path))
    assert data_dir() == tmp_path


def test_data_dir_default_is_absolute(monkeypatch):
    monkeypatch.delenv("BOOK_SCANNER_DATA_DIR", raising=False)
    result = data_dir()
    assert result.is_absolute()
    assert "book-scanner" in str(result)


def test_load_bookshelves_from_env(monkeypatch):
    shelves = [{"slug": "test", "label": "Test", "shelves": 3}]
    monkeypatch.setenv("BOOK_SCANNER_BOOKSHELVES", json.dumps(shelves))
    monkeypatch.delenv("BOOK_SCANNER_DATA_DIR", raising=False)
    result = load_bookshelves()
    assert result == shelves


def test_save_and_load_bookshelves(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_SCANNER_DATA_DIR", str(tmp_path))
    monkeypatch.delenv("BOOK_SCANNER_BOOKSHELVES", raising=False)
    shelves = [{"slug": "living_room", "label": "Living Room", "shelves": 5}]
    save_bookshelves(shelves)
    assert load_bookshelves() == shelves


def test_shelf_dir_creates_path(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_SCANNER_DATA_DIR", str(tmp_path))
    path = shelf_dir("office", 2)
    assert path == tmp_path / "office" / "shelf_2"
    assert path.exists()


def test_unread_dir_creates_path(tmp_path, monkeypatch):
    monkeypatch.setenv("BOOK_SCANNER_DATA_DIR", str(tmp_path))
    path = unread_dir()
    assert path == tmp_path / "unread"
    assert path.exists()
