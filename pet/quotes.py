"""Câu nói của pet: đọc quotes, chọn câu không lặp, hẹn giờ nói. Độc lập với GUI.

Có hai tầng: `assets/quotes.json` là câu chung mọi skin đều nói được; skin nào có
`quotes.json` trong thư mục của nó thì nói thêm bằng giọng riêng.

Người dùng viết thêm câu trong thư mục dữ liệu (file text, mỗi dòng một câu, không
phân ngôn ngữ): `all.txt` vào tầng chung, `pets/<skin id>.txt` vào tầng riêng của pet.
"""

from __future__ import annotations

import json
import logging
import os
import random
import tempfile
from pathlib import Path
from typing import Any

log = logging.getLogger(__name__)

QUOTES_FILE = "quotes.json"
USER_ALL_FILE = "all.txt"
USER_PETS_DIR = "pets"
COMMENT_PREFIX = "#"
MAX_QUOTE_LENGTH = 160
MAX_QUOTES_BYTES = 256 * 1024
# Tỉ lệ câu lấy từ quotes riêng của skin (phần còn lại lấy từ bộ chung).
OWN_SHARE = 0.7
# Khoảng (giây, thời gian thực) giữa hai lần tự nói, theo mức tần suất trong cài đặt.
SPEECH_INTERVALS: dict[str, tuple[float, float]] = {
    "rare": (600.0, 1200.0),
    "sometimes": (180.0, 480.0),
    "often": (60.0, 180.0),
}
DEFAULT_FREQUENCY = "sometimes"
CLICK_CHANCE = 0.25
# Khoảng nghỉ tối thiểu sau mỗi câu, để click liên tục không làm pet nói liên tục.
COOLDOWN = 20.0


def parse_quotes(data: Any) -> dict[str, list[str]]:
    """{mã ngôn ngữ: [câu, ...]}; bỏ qua mục sai kiểu, rỗng hoặc quá dài."""
    if not isinstance(data, dict):
        return {}
    result: dict[str, list[str]] = {}
    for lang, items in data.items():
        if not isinstance(lang, str) or not isinstance(items, list):
            continue
        quotes = [q.strip() for q in items if isinstance(q, str) and 0 < len(q.strip()) <= MAX_QUOTE_LENGTH]
        if quotes:
            result[lang] = quotes
    return result


def load_quotes(path: Path) -> dict[str, list[str]]:
    """Đọc file quotes; không có file thì trả về rỗng (skin không bắt buộc có quotes)."""
    try:
        if path.stat().st_size > MAX_QUOTES_BYTES:
            log.warning("File quotes quá lớn, bỏ qua: %s", path)
            return {}
        return parse_quotes(json.loads(path.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        log.warning("Không đọc được quotes %s: %s", path, exc)
        return {}


def parse_user_text(text: str) -> tuple[list[str], int]:
    """(các câu hợp lệ, số dòng quá dài bị bỏ). Bỏ dòng trống và dòng bắt đầu bằng `#`."""
    quotes: list[str] = []
    too_long = 0
    for line in text.splitlines():
        line = line.strip()
        if not line or line.startswith(COMMENT_PREFIX):
            continue
        if len(line) > MAX_QUOTE_LENGTH:
            too_long += 1
            continue
        if line not in quotes:
            quotes.append(line)
    return quotes, too_long


def read_user_text(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_QUOTES_BYTES:
            log.warning("File câu nói quá lớn, bỏ qua: %s", path)
            return ""
        # utf-8-sig: Notepad có thể lưu kèm BOM.
        return path.read_text(encoding="utf-8-sig")
    except FileNotFoundError:
        return ""
    except (OSError, ValueError) as exc:
        log.warning("Không đọc được câu nói %s: %s", path, exc)
        return ""


def write_user_text(path: Path, text: str) -> None:
    """Ghi qua file tạm rồi thay thế; nội dung rỗng thì xoá file. Raise OSError khi lỗi."""
    if not text.strip():
        path.unlink(missing_ok=True)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".quotes-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\r\n") as fh:
            fh.write(text.rstrip() + "\n")
        os.replace(tmp, path)
    except OSError:
        Path(tmp).unlink(missing_ok=True)
        raise


def file_signature(path: Path) -> tuple[int, int] | None:
    try:
        st = path.stat()
    except OSError:
        return None
    return st.st_mtime_ns, st.st_size


class QuoteBag:
    """Phát hết các câu theo thứ tự xáo trộn rồi mới xáo lại; không lặp câu vừa nói khi xáo lại."""

    def __init__(self, quotes: dict[str, list[str]], fallback: str = "en", rng: random.Random | None = None) -> None:
        self.quotes = quotes
        self.fallback = fallback
        self.rng = rng or random.Random()
        self._bags: dict[str, list[str]] = {}
        self._last: str | None = None

    def has(self, lang: str) -> bool:
        return bool(self.quotes.get(lang))

    def next(self, lang: str) -> str | None:
        if lang not in self.quotes:
            lang = self.fallback if self.fallback in self.quotes else next(iter(self.quotes), "")
        pool = self.quotes.get(lang)
        if not pool:
            return None
        bag = self._bags.get(lang)
        if not bag:
            bag = list(pool)
            self.rng.shuffle(bag)
            if len(bag) > 1 and bag[-1] == self._last:
                bag[0], bag[-1] = bag[-1], bag[0]
            self._bags[lang] = bag
        self._last = bag.pop()
        return self._last


class QuoteMixer:
    """Trộn quotes riêng của skin với bộ chung.

    Quotes riêng chỉ dùng khi có đúng ngôn ngữ đang chọn, để giao diện tiếng Việt
    không bật ra câu tiếng Anh của skin.
    """

    def __init__(
        self,
        general: QuoteBag,
        own: QuoteBag | None = None,
        own_share: float = OWN_SHARE,
        rng: random.Random | None = None,
    ) -> None:
        self.general = general
        self.own = own
        self.own_share = own_share
        self.rng = rng or random.Random()

    def next(self, lang: str) -> str | None:
        own = self.own if self.own is not None and self.own.has(lang) else None
        if own is not None and (self.rng.random() < self.own_share or not self.general.quotes):
            return own.next(lang)
        return self.general.next(lang) or (own.next(lang) if own is not None else None)


class QuoteLibrary:
    """Gộp câu có sẵn với câu người dùng viết; tự đọc lại file của người dùng khi nó đổi."""

    def __init__(
        self,
        general: dict[str, list[str]],
        user_dir: Path,
        fallback: str = "en",
        rng: random.Random | None = None,
    ) -> None:
        self.general = general
        self.user_dir = user_dir
        self.fallback = fallback
        self.rng = rng or random.Random()
        self.skin_id = ""
        self.skin_quotes: dict[str, list[str]] = {}
        self.only_mine = False
        self._key: tuple | None = None
        self._mixer: QuoteMixer | None = None

    @property
    def all_path(self) -> Path:
        return self.user_dir / USER_ALL_FILE

    def pet_path(self, skin_id: str | None = None) -> Path:
        return self.user_dir / USER_PETS_DIR / f"{skin_id or self.skin_id}.txt"

    def set_skin(self, skin_id: str, skin_quotes: dict[str, list[str]]) -> None:
        self.skin_id = skin_id
        self.skin_quotes = skin_quotes
        self._key = None

    def user_lines(self, path: Path) -> list[str]:
        return parse_user_text(read_user_text(path))[0]

    def next(self, lang: str) -> str | None:
        key = (lang, self.skin_id, self.only_mine, file_signature(self.all_path), file_signature(self.pet_path()))
        if key != self._key or self._mixer is None:
            self._key = key
            self._mixer = self._build(lang)
        return self._mixer.next(lang)

    def _build(self, lang: str) -> QuoteMixer:
        mine_all = self.user_lines(self.all_path)
        mine_pet = self.user_lines(self.pet_path())
        if self.only_mine and (mine_all or mine_pet):
            general, own = mine_all, mine_pet
        else:
            general = (self.general.get(lang) or self.general.get(self.fallback) or []) + mine_all
            own = self.skin_quotes.get(lang, []) + mine_pet
        return QuoteMixer(
            QuoteBag({lang: general} if general else {}, rng=self.rng),
            QuoteBag({lang: own}, rng=self.rng) if own else None,
            rng=self.rng,
        )


class Chatter:
    """Quyết định lúc nào pet nói: ngẫu nhiên khi đứng yên, thỉnh thoảng khi được click."""

    def __init__(self, frequency: str = DEFAULT_FREQUENCY, rng: random.Random | None = None) -> None:
        self.rng = rng or random.Random()
        self.interval = SPEECH_INTERVALS.get(frequency, SPEECH_INTERVALS[DEFAULT_FREQUENCY])
        self.cooldown = 0.0
        self.wait = self._next_wait()

    def _next_wait(self) -> float:
        return self.rng.uniform(*self.interval)

    def set_frequency(self, frequency: str) -> None:
        interval = SPEECH_INTERVALS.get(frequency)
        if interval is not None and interval != self.interval:
            self.interval = interval
            self.wait = self._next_wait()

    def update(self, dt: float, can_talk: bool) -> bool:
        """Tiến thời gian thực; trả về True khi tới lúc tự nói.

        Hết giờ chờ mà pet đang bận (đi, ngủ, bị kéo...) thì để dành câu nói tới khi pet đứng yên.
        """
        self.cooldown = max(0.0, self.cooldown - dt)
        self.wait = max(0.0, self.wait - dt)
        if not can_talk or self.wait > 0 or self.cooldown > 0:
            return False
        self.said()
        return True

    def on_click(self) -> bool:
        if self.cooldown > 0 or self.rng.random() >= CLICK_CHANCE:
            return False
        self.said()
        return True

    def said(self) -> None:
        self.cooldown = COOLDOWN
        self.wait = self._next_wait()
