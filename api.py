import os
import time
import requests
from dotenv import load_dotenv

load_dotenv()

def get_api_key() -> str:
    """Returns the Google Books API Key from the environment."""
    return os.environ.get("GOOGLE_BOOKS_API_KEY", "")


def lookup_google_books(isbn: str, retries: int = 3, backoff: float = 2.0) -> dict:
    """Queries the Google Books API for metadata by ISBN."""
    query = f"isbn:{isbn}" if len(isbn) == 13 else isbn
    params: dict = {"q": query}
    
    api_key = get_api_key()
    if api_key:
        params["key"] = api_key
        
    for attempt in range(1, retries + 1):
        try:
            resp = requests.get("https://www.googleapis.com/books/v1/volumes", params=params, timeout=8)
            resp.raise_for_status()
            data = resp.json()
            if data.get("totalItems", 0) == 0:
                return {}
            item = data["items"][0]
            info = item["volumeInfo"]
            return {
                "isbn":             isbn,
                "google_books_id":  item.get("id", ""),
                "google_books_raw": item,
                "title":            info.get("title", ""),
                "authors":          info.get("authors", []),
                "publisher":        info.get("publisher", ""),
                "published":        info.get("publishedDate", ""),
                "page_count":       info.get("pageCount"),
                "categories":       info.get("categories", []),
                "description":      info.get("description", ""),
                "thumbnail":        info.get("imageLinks", {}).get("thumbnail", ""),
            }
        except Exception as e:
            if attempt < retries:
                print(f"  Lookup failed (attempt {attempt}/{retries}), retrying in {backoff:.0f}s...")
                time.sleep(backoff)
                backoff *= 2
            else:
                print(f"  Google Books lookup failed after {retries} attempts: {e}")
    return {}
