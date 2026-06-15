"""
article.py
-----------
Định nghĩa dataclass Article - đại diện cho 1 bản tin crawl được.

Mục đích:
- Chuẩn hóa dữ liệu giữa các module (parser -> dedup -> sheets_client)
- Dễ mở rộng sang nhiều nguồn báo khác (mỗi crawler chỉ cần map
  về cùng 1 Article, sheets_client không cần biết nguồn nào).
- to_row() trả về list giá trị đúng thứ tự cột của sheet NEWS_RAW
  theo cấu trúc Spreadsheet bắt buộc của đồ án.
"""

from dataclasses import dataclass
from datetime import datetime, timezone, timedelta

# Múi giờ Việt Nam (UTC+7)
VN_TZ = timezone(timedelta(hours=7))


@dataclass
class Article:
    # --- Các trường bắt buộc theo NEWS_RAW ---
    news_id: str            # SOURCE_YYYYMMDD_HASH
    title: str
    summary: str
    content: str
    published_date: str     # định dạng YYYY-MM-DD HH:MM
    source: str              # ví dụ: VNECONOMY
    url: str
    industry_group: str
    tickers: str              # danh sách mã CK, phân tách bởi dấu phẩy
    keywords: str             # từ khóa ngành tìm thấy, phân tách bởi dấu phẩy
    event_type: str
    crawl_time: str           # thời điểm crawl, định dạng ISO

    # --- Các trường nên có thêm theo NEWS_RAW ---
    content_hash: str = ""
    crawl_status: str = "success"   # success/failed/duplicate/manual_check
    error_message: str = ""
    checked_by: str = ""
    checked_time: str = ""
    note: str = ""

    @staticmethod
    def now_iso() -> str:
        """Thời điểm hiện tại theo giờ Việt Nam (UTC+7), định dạng ISO."""
        return datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")

    def to_row(self) -> list:
        """
        Trả về list giá trị theo đúng thứ tự cột của sheet NEWS_RAW:
        news_id, title, summary, content, published_date, source, url,
        industry_group, tickers, keywords, event_type, crawl_time,
        content_hash, crawl_status, error_message, checked_by,
        checked_time, note
        """
        return [
            self.news_id,
            self.title,
            self.summary,
            self.content,
            self.published_date,
            self.source,
            self.url,
            self.industry_group,
            self.tickers,
            self.keywords,
            self.event_type,
            self.crawl_time,
            self.content_hash,
            self.crawl_status,
            self.error_message,
            self.checked_by,
            self.checked_time,
            self.note,
        ]


# Thứ tự cột chuẩn của sheet NEWS_RAW - dùng để ghi header lần đầu
NEWS_RAW_HEADERS = [
    "news_id",
    "title",
    "summary",
    "content",
    "published_date",
    "source",
    "url",
    "industry_group",
    "tickers",
    "keywords",
    "event_type",
    "crawl_time",
    "content_hash",
    "crawl_status",
    "error_message",
    "checked_by",
    "checked_time",
    "note",
]