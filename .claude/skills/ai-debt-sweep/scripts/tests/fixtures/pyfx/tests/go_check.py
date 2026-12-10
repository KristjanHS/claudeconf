from app.a import go
from app.clean import only


def test_go():
    assert go(1, True)[1] is True
    assert go(2, False)[1] is False
    assert only(3, False) == 0
