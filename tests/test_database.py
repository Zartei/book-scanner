import pytest
from sqlalchemy.orm import Session
from book_scanner.database import get_engine, db_has_isbn, db_upsert, Book


@pytest.fixture
def engine():
    eng = get_engine(db_path=None)  # won't be used — DATABASE_URL override below
    return eng


@pytest.fixture
def mem_engine():
    import os
    os.environ["DATABASE_URL"] = "sqlite:///:memory:"
    eng = get_engine()
    yield eng
    del os.environ["DATABASE_URL"]


@pytest.fixture
def session(mem_engine):
    with Session(mem_engine) as s:
        yield s


def test_upsert_and_has_isbn(session):
    meta = {
        "isbn": "9780131103627",
        "title": "The C Programming Language",
        "bookshelf": "office",
        "shelf": 2,
    }
    assert db_has_isbn(session, "9780131103627", "office") is False
    db_upsert(session, meta)
    assert db_has_isbn(session, "9780131103627", "office") is True


def test_upsert_different_bookshelves(session):
    meta = {"isbn": "9780131103627", "title": "Test", "bookshelf": "living_room", "shelf": 1}
    db_upsert(session, meta)
    # Same ISBN but different bookshelf is treated as not found
    assert db_has_isbn(session, "9780131103627", "office") is False
    assert db_has_isbn(session, "9780131103627", "living_room") is True


def test_book_from_meta_fields():
    meta = {
        "isbn": "9780131103627",
        "title": "Test Book",
        "authors": ["Author One"],
        "bookshelf": "office",
        "shelf": 3,
        "page_count": 272,
    }
    book = Book.from_meta(meta)
    assert book.isbn == "9780131103627"
    assert book.title == "Test Book"
    assert book.shelf == 3
    assert book.bookshelf == "office"
    assert '"Author One"' in book.authors
