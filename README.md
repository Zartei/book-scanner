# Book Scanner

A personal book inventory scanner using your computer's webcam. It leverages OpenCV and zxing-cpp to scan barcodes (ISBNs/UPCs), queries the Google Books API for metadata, and stores your library in a local SQLite database.

## Features

- **Live Barcode Scanning**: Uses your webcam to continuously scan for book barcodes (EAN13, EAN8, UPCA).
- **Google Books Integration**: Automatically fetches book metadata (title, author, cover, page count, etc.) using the Google Books API.
- **Local SQLite Library**: Stores all your scanned books in a local, easy-to-query `library.db`.
- **Physical Shelf Tracking**: Press `1-9` to organize scanned books into different physical shelves.
- **Snapshot Mode**: Press `S` to take a snapshot of a stubborn barcode. The `clean_snaps.py` script can later apply advanced image processing (CLAHE, sharpening, rotation) to decode it offline.
- **Gaming/UPC Support**: Automatically detects non-book UPCs and saves them to a separate `gaming` directory.
- **Visual & Audio Feedback**: On-screen overlays and macOS audio cues when a book is successfully scanned or saved.

## Prerequisites

- Python 3.11+
- A webcam (defaults to camera index 0)
- A Google Books API key (optional, but highly recommended for metadata)

## Installation

This project uses `uv` (or `pip`) for dependency management.

1. Clone the repository and navigate to the directory:
   ```bash
   cd book_scanner
   ```

2. Install dependencies:
   ```bash
   pip install -r pyproject.toml
   # Or using uv:
   uv pip install -e .
   ```

3. Create a `.env` file in the root directory and add your Google Books API key:
   ```env
   GOOGLE_BOOKS_API_KEY=your_api_key_here
   ```

## Usage

### 1. Live Scanning

Run the main scanner application:

```bash
python book_scanner.py
```

**Controls during scanning:**
- `1-9`: Set the current shelf number.
- `i` / `o`: Adjust the auto-snap delay.
- `S`: Take a snapshot (saves to `books/unread/` for offline processing).
- `Q`: Quit the scanner.
- `Left-Click`: Focus on a specific region of the video feed.
- `Right-Click`: Clear the focus region.

### 2. Processing Unread Snapshots

If some barcodes were too difficult to scan live, you can snap them (using `S`) and run the cleanup script later. This script applies various OpenCV image enhancements to rescue the barcode.

```bash
# Process unread snapshots and assign them to shelf 1 (or specify a different shelf)
python clean_snaps.py 1
```

## Project Structure

- `book_scanner.py`: The main GUI and live-scanning loop.
- `clean_snaps.py`: Offline processing tool for difficult barcodes.
- `books/`: The output directory containing the database, JSON metadata, and snapshots.
