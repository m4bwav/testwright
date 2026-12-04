from unittest.mock import MagicMock

def test_nothing():
    assert True

def test_mock_only():
    m = MagicMock()
    m.save()
    m.save.assert_called_once()

def test_no_assert():
    x = 1 + 1

def test_good():
    assert add(1, 2) == 3

def test1():
    time.sleep(2)
    assert fetch() == "ok"

def test_works():
    assert add(2, 2) == 4
