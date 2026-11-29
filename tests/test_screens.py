from PySide6.QtCore import QRect

from pet.window import neighbor_screen


class FakeScreen:
    def __init__(self, name, x, y, w, h, dpr):
        self._name = name
        self._geo = QRect(x, y, w, h)
        self._dpr = dpr

    def name(self):
        return self._name

    def geometry(self):
        return self._geo

    def devicePixelRatio(self):
        return self._dpr

    def __repr__(self):
        return self._name


def test_mixed_dpi_side_by_side():
    # Giống máy thật: màn chính 1920x1080 @125% (Qt báo 1536x864), màn phải @100%.
    main = FakeScreen("main", 0, 0, 1536, 864, 1.25)
    right = FakeScreen("right", 1920, 0, 1920, 1080, 1.0)
    screens = [main, right]
    assert neighbor_screen(main, 1, screens) is right
    assert neighbor_screen(main, -1, screens) is None
    assert neighbor_screen(right, -1, screens) is main
    assert neighbor_screen(right, 1, screens) is None


def test_secondary_on_left_negative_origin():
    main = FakeScreen("main", 0, 0, 1920, 1080, 1.0)
    left = FakeScreen("left", -2560, 0, 1706, 960, 1.5)
    screens = [main, left]
    assert neighbor_screen(main, -1, screens) is left
    assert neighbor_screen(left, 1, screens) is main


def test_not_touching_or_stacked_vertically():
    main = FakeScreen("main", 0, 0, 1920, 1080, 1.0)
    above = FakeScreen("above", 0, -1080, 1920, 1080, 1.0)
    far = FakeScreen("far", 2500, 0, 1920, 1080, 1.0)
    screens = [main, above, far]
    assert neighbor_screen(main, 1, screens) is None
    assert neighbor_screen(main, -1, screens) is None
