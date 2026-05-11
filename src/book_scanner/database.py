import os
import json
import time
from pathlib import Path

from sqlalchemy import create_engine, String, Integer
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, Session


class Base(DeclarativeBase):
    pass


class Book(Base):
    __tablename__ = "books"

    isbn:             Mapped[str]        = mapped_column(String, primary_key=True)
    title:            Mapped[str | None] = mapped_column(String)
    authors:          Mapped[str | None] = mapped_column(String)    # JSON list
    publisher:        Mapped[str | None] = mapped_column(String)
    published:        Mapped[str | None] = mapped_column(String)
    page_count:       Mapped[int | None] = mapped_column(Integer)
    categories:       Mapped[str | None] = mapped_column(String)    # JSON list
    description:      Mapped[str | None] = mapped_column(String)
    thumbnail:        Mapped[str | None] = mapped_column(String)
    google_books_id:  Mapped[str | None] = mapped_column(String)
    google_books_raw: Mapped[str | None] = mapped_column(String)    # JSON object
    bookshelf:        Mapped[str | None] = mapped_column(String)
    shelf:            Mapped[int | None] = mapped_column(Integer)
    scanned_at:       Mapped[str | None] = mapped_column(String)

    @classmethod
    def from_meta(cls, meta: dict) -> "Book":
        return cls(
            isbn=meta.get("isbn", ""),
            title=meta.get("title"),
            authors=json.dumps(meta.get("authors", [])),
            publisher=meta.get("publisher"),
            published=meta.get("published"),
            page_count=meta.get("page_count"),
            categories=json.dumps(meta.get("categories", [])),
            description=meta.get("description"),
            thumbnail=meta.get("thumbnail"),
            google_books_id=meta.get("google_books_id"),
            google_books_raw=json.dumps(meta.get("google_books_raw")) if meta.get("google_books_raw") else None,
            bookshelf=meta.get("bookshelf"),
            shelf=meta.get("shelf"),
            scanned_at=time.strftime("%Y-%m-%dT%H:%M:%S"),
        )


def get_engine(db_path: Path | None = None):
    url = os.environ.get("DATABASE_URL")
    if not url:
        if db_path is None:
            raise ValueError("db_path required when DATABASE_URL is not set")
        url = f"sqlite:///{db_path.absolute()}"
    engine = create_engine(url)
    Base.metadata.create_all(engine)
    return engine


def db_has_isbn(session: Session, isbn: str, bookshelf: str) -> bool:
    book = session.get(Book, isbn)
    return book is not None and book.bookshelf == bookshelf


def db_upsert(session: Session, meta: dict) -> None:
    session.merge(Book.from_meta(meta))
    session.commit()
