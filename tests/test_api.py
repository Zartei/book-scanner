import pytest
from unittest.mock import patch, MagicMock
from api import lookup_google_books

@patch("api.get_api_key")
@patch("api.requests.get")
def test_lookup_google_books_success(mock_get, mock_api_key):
    mock_api_key.return_value = "TEST_KEY"
    
    # Mock the API response
    mock_response = MagicMock()
    mock_response.json.return_value = {
        "totalItems": 1,
        "items": [{
            "id": "123",
            "volumeInfo": {
                "title": "Test Title",
                "authors": ["Test Author"],
                "pageCount": 100
            }
        }]
    }
    mock_get.return_value = mock_response

    result = lookup_google_books("9780131103627")
    
    assert result["title"] == "Test Title"
    assert result["authors"] == ["Test Author"]
    assert result["page_count"] == 100
    assert result["isbn"] == "9780131103627"

    # Verify requests.get was called with the right params
    mock_get.assert_called_once()
    args, kwargs = mock_get.call_args
    assert kwargs["params"] == {"q": "isbn:9780131103627", "key": "TEST_KEY"}

@patch("api.requests.get")
def test_lookup_google_books_no_results(mock_get):
    mock_response = MagicMock()
    mock_response.json.return_value = {"totalItems": 0}
    mock_get.return_value = mock_response

    result = lookup_google_books("123")
    assert result == {}
