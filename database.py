import sqlite3
import json
import time
from pathlib import Path
from config import BASE_DIR, DB_PATH

def db_connect(db_path: Path = DB_PATH) -> sqlite3.Connection:
    """Connects to the SQLite database, creating tables if they don't exist."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    
    con = sqlite3.connect(str(db_path), check_same_thread=False)
    con.execute("""
        CREATE TABLE IF NOT EXISTS books (
            isbn             TEXT PRIMARY KEY,
            title            TEXT,
            authors          TEXT,
            publisher        TEXT,
            published        TEXT,
            page_count       INTEGER,
            categories       TEXT,
            description      TEXT,
            thumbnail        TEXT,
            google_books_id  TEXT,
            google_books_raw TEXT,
            shelf            INTEGER,
            scanned_at       TEXT
        )
    """)
    
    # Handle schema evolution simply
    for col, typedef in [
        ("google_books_id",  "TEXT"),
        ("google_books_raw", "TEXT"),
        ("shelf",            "INTEGER"),
    ]:
        try:
            con.execute(f"ALTER TABLE books ADD COLUMN {col} {typedef}")
        except sqlite3.OperationalError:
            pass  # column already exists
            
    con.commit()
    return con


def db_has_isbn(con: sqlite3.Connection, isbn: str) -> bool:
    """Checks if an ISBN exists in the database."""
    return con.execute("SELECT 1 FROM books WHERE isbn = ?", (isbn,)).fetchone() is not None


def db_insert(con: sqlite3.Connection, meta: dict) -> None:
    """Inserts or replaces a book record in the database."""
    con.execute("""
        INSERT OR REPLACE INTO books
            (isbn, title, authors, publisher, published, page_count,
             categories, description, thumbnail,
             google_books_id, google_books_raw, shelf, scanned_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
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
        meta.get("google_books_id", ""),
        json.dumps(meta.get("google_books_raw")) if meta.get("google_books_raw") else None,
        meta.get("shelf"),
        time.strftime("%Y-%m-%dT%H:%M:%S"),
    ))
    con.commit()
