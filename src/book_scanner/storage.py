import os
import json
from pathlib import Path


def data_dir() -> Path:
    env = os.environ.get("BOOK_SCANNER_DATA_DIR")
    if env:
        return Path(env)
    if (Path.home() / "Library" / "Application Support").exists():
        return Path.home() / "Library" / "Application Support" / "book-scanner"
    return Path.home() / ".book-scanner"


def load_bookshelves() -> list[dict]:
    env = os.environ.get("BOOK_SCANNER_BOOKSHELVES")
    if env:
        return json.loads(env)
    cfg = data_dir() / "bookshelves.json"
    if cfg.exists():
        return json.loads(cfg.read_text())
    return []


def save_bookshelves(bookshelves: list[dict]) -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    (data_dir() / "bookshelves.json").write_text(json.dumps(bookshelves, indent=2))


def shelf_dir(bookshelf_slug: str, shelf: int) -> Path:
    path = data_dir() / bookshelf_slug / f"shelf_{shelf}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def unread_dir() -> Path:
    path = data_dir() / "unread"
    path.mkdir(parents=True, exist_ok=True)
    return path
