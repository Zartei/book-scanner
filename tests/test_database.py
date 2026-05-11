import sqlite3
import pytest
from pathlib import Path
from database import db_connect, db_has_isbn, db_insert

@pytest.fixture
def memory_db():
    # Use an in-memory database for testing
    con = sqlite3.connect(":memory:")
    # Initialize the schema
    con.execute("""
        CREATE TABLE books (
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
    yield con
    con.close()

def test_db_insert_and_has_isbn(memory_db):
    assert db_has_isbn(memory_db, "1234567890123") is False
    
    meta = {
        "isbn": "1234567890123",
        "title": "Test Book",
        "shelf": 1
    }
    db_insert(memory_db, meta)
    
    assert db_has_isbn(memory_db, "1234567890123") is True

    # Verify the data was actually inserted
    row = memory_db.execute("SELECT title, shelf FROM books WHERE isbn = ?", ("1234567890123",)).fetchone()
    assert row == ("Test Book", 1)
