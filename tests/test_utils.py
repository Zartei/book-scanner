from utils import valid_isbn, is_upc

def test_valid_isbn():
    assert valid_isbn("9780131103627") is True
    assert valid_isbn("9798602480376") is True
    assert valid_isbn("123") is False
    assert valid_isbn("9780131103627A") is False
    assert valid_isbn("8780131103627") is False # Doesn't start with 978/979

def test_is_upc():
    assert is_upc("012345678912") is True
    assert is_upc("123") is False
    assert is_upc("0123456789123") is False
    assert is_upc("01234567891A") is False
