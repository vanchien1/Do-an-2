"""
dedup.py
--------
Quản lý chống trùng lặp dữ liệu.

Quy tắc nghiệp vụ:
- Một tin đã crawl vào buổi sáng KHÔNG được crawl lại vào buổi chiều.
- Không lưu trùng dữ liệu.

Cách hoạt động:
- Khi khởi động, đọc TOÀN BỘ cột `url` (và `news_id`) hiện có trong
  sheet NEWS_RAW -> nạp vào set() trong memory.
- Khi crawl được 1 bài mới, kiểm tra url đã có trong set chưa:
    + Có  -> bỏ qua (đã crawl trước đó, kể cả ở session sáng/chiều khác)
    + Chưa -> giữ lại, thêm vào set ngay (tránh trùng trong cùng batch)

- news_id được tạo theo quy tắc SOURCE_YYYYMMDD_HASH (hash từ URL),
  dùng làm khóa chính theo đúng yêu cầu của Sheet NEWS_RAW.
  url được dùng làm khóa phụ để kiểm tra nhanh + dễ đọc khi debug.

So sánh các phương án chống trùng (đã phân tích ở phần kiến trúc):
- URL bài viết: ổn định, duy nhất -> dùng làm khóa kiểm tra chính.
- news_id (SOURCE_YYYYMMDD_HASH, hash từ URL): duy nhất, ngắn,
  đúng quy định Sheet NEWS_RAW, tránh trùng khi nhiều thành viên cùng crawl.
- Tiêu đề: KHÔNG dùng làm khóa chính vì có thể trùng giữa bài khác nhau
  hoặc đổi nhẹ khi tòa soạn sửa bài.
"""

import hashlib
import logging
from datetime import datetime, timezone, timedelta

logger = logging.getLogger(__name__)

VN_TZ = timezone(timedelta(hours=7))


def generate_news_id(source_id: str, url: str, published_date: str = "") -> str:
    """
    Tạo news_id theo quy tắc: SOURCE_YYYYMMDD_HASH
    - YYYYMMDD: lấy từ published_date nếu có, nếu không lấy ngày crawl hiện tại.
    - HASH: 6 ký tự đầu của SHA256(url), viết hoa.

    Ví dụ: VNECONOMY_20260605_A1B2C3
    """
    if published_date:
        try:
            date_part = published_date[:10].replace("-", "")
        except Exception:
            date_part = datetime.now(VN_TZ).strftime("%Y%m%d")
    else:
        date_part = datetime.now(VN_TZ).strftime("%Y%m%d")

    url_hash = hashlib.sha256(url.encode("utf-8")).hexdigest()[:6].upper()
    return f"{source_id}_{date_part}_{url_hash}"


def compute_content_hash(title: str, content: str) -> str:
    """
    Tạo content_hash = SHA256(title + content), dùng để
    phát hiện trường hợp 2 URL khác nhau nhưng nội dung giống nhau
    (ví dụ bài bị đăng lại với slug khác).
    """
    raw = f"{title}|{content}".encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


class DedupManager:
    """
    Quản lý tập hợp các URL / news_id đã crawl, dùng để lọc bài mới.
    """

    def __init__(self, existing_urls: set[str], existing_news_ids: set[str]):
        self._existing_urls = set(existing_urls)
        self._existing_news_ids = set(existing_news_ids)

    @classmethod
    def from_sheet_rows(cls, rows: list[dict]) -> "DedupManager":
        """
        Khởi tạo từ danh sách dict các row đã đọc từ sheet NEWS_RAW
        (mỗi dict có key 'url' và 'news_id').
        """
        urls = {row["url"].strip() for row in rows if row.get("url")}
        news_ids = {row["news_id"].strip() for row in rows if row.get("news_id")}
        logger.info(
            "DedupManager khởi tạo với %d url và %d news_id đã tồn tại",
            len(urls),
            len(news_ids),
        )
        return cls(urls, news_ids)

    def is_duplicate(self, url: str, news_id: str | None = None) -> bool:
        """Kiểm tra url (hoặc news_id) đã tồn tại chưa."""
        if url.strip() in self._existing_urls:
            return True
        if news_id and news_id.strip() in self._existing_news_ids:
            return True
        return False

    def mark_seen(self, url: str, news_id: str):
        """Đánh dấu url/news_id đã được xử lý (để không trùng trong cùng batch)."""
        self._existing_urls.add(url.strip())
        self._existing_news_ids.add(news_id.strip())

    @property
    def total_known(self) -> int:
        return len(self._existing_urls)