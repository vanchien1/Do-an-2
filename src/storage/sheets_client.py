"""
sheets_client.py
-----------------
Wrapper cho gspread, cung cấp các hàm cấp cao để:
- Kết nối Google Spreadsheet bằng Service Account.
- Đọc toàn bộ dữ liệu hiện có trong NEWS_RAW (phục vụ dedup).
- Append batch các bản tin mới vào NEWS_RAW.
- Ghi log mỗi lần crawl vào CRAWL_LOG.
- Đảm bảo header đúng thứ tự cột nếu sheet đang trống.

Xử lý lỗi:
- Retry khi gặp lỗi quota/API tạm thời (APIError, 429/5xx) bằng tenacity.
- Append theo batch (1 lần gọi values_append cho cả list)
  để giảm số request, tránh rate-limit Google Sheets
  (60 requests/phút/user).
"""

import logging
from datetime import datetime, timezone, timedelta

import gspread
from google.oauth2.service_account import Credentials
from gspread.exceptions import APIError
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from src.config import settings
from src.models.article import Article, NEWS_RAW_HEADERS

logger = logging.getLogger(__name__)

VN_TZ = timezone(timedelta(hours=7))

SCOPES = [
    "https://www.googleapis.com/auth/spreadsheets",
]

# Header chuẩn cho CRAWL_LOG theo cấu trúc Spreadsheet bắt buộc
CRAWL_LOG_HEADERS = [
    "log_date",
    "member",
    "source",
    "keyword_group",
    "date_range",
    "records_found",
    "records_added",
    "duplicates",
    "failed",
    "status",
    "note",
]


def _retry_on_api_error(func):
    """Decorator retry cho các lỗi tạm thời từ Google Sheets API."""
    return retry(
        retry=retry_if_exception_type(APIError),
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=2, min=2, max=20),
        reraise=True,
    )(func)


class SheetsClient:
    def __init__(self, spreadsheet_id: str | None = None):
        self.spreadsheet_id = spreadsheet_id or settings.SPREADSHEET_ID
        if not self.spreadsheet_id:
            raise RuntimeError("Thiếu SPREADSHEET_ID trong cấu hình (.env).")

        creds_info = settings.get_service_account_info()
        creds = Credentials.from_service_account_info(creds_info, scopes=SCOPES)
        self.gc = gspread.authorize(creds)
        self.spreadsheet = self.gc.open_by_key(self.spreadsheet_id)

    # -----------------------------------------------------
    # NEWS_RAW
    # -----------------------------------------------------
    def get_news_raw_worksheet(self):
        return self._get_or_create_worksheet(
            settings.SHEET_NEWS_RAW, headers=NEWS_RAW_HEADERS
        )

    @_retry_on_api_error
    def fetch_existing_news(self) -> list[dict]:
        """
        Đọc toàn bộ dữ liệu hiện có trong NEWS_RAW dưới dạng list[dict],
        dùng để khởi tạo DedupManager.

        Trả về [] nếu sheet chỉ có header hoặc rỗng.
        """
        ws = self.get_news_raw_worksheet()
        records = ws.get_all_records()
        logger.info("Đọc được %d bản tin hiện có từ %s", len(records), settings.SHEET_NEWS_RAW)
        return records

    @_retry_on_api_error
    def append_news(self, articles: list[Article]) -> int:
        """
        Append batch các Article mới vào cuối NEWS_RAW (1 lần gọi API).
        Trả về số dòng đã ghi.
        """
        if not articles:
            return 0

        ws = self.get_news_raw_worksheet()
        rows = [article.to_row() for article in articles]

        ws.append_rows(rows, value_input_option="USER_ENTERED")
        logger.info("Đã ghi %d bản tin mới vào %s", len(rows), settings.SHEET_NEWS_RAW)
        return len(rows)

    # -----------------------------------------------------
    # CRAWL_LOG
    # -----------------------------------------------------
    def get_crawl_log_worksheet(self):
        return self._get_or_create_worksheet(
            settings.SHEET_CRAWL_LOG, headers=CRAWL_LOG_HEADERS
        )

    @_retry_on_api_error
    def append_crawl_log(
        self,
        member: str,
        source: str,
        records_found: int,
        records_added: int,
        duplicates: int,
        failed: int,
        status: str,
        note: str = "",
        keyword_group: str = "",
        date_range: str = "",
    ):
        """Ghi 1 dòng log vào CRAWL_LOG cho lần crawl hiện tại."""
        ws = self.get_crawl_log_worksheet()
        log_date = datetime.now(VN_TZ).strftime("%Y-%m-%d %H:%M:%S")

        row = [
            log_date,
            member,
            source,
            keyword_group,
            date_range,
            records_found,
            records_added,
            duplicates,
            failed,
            status,
            note,
        ]
        ws.append_rows([row], value_input_option="USER_ENTERED")
        logger.info("Đã ghi CRAWL_LOG: %s", row)

    # -----------------------------------------------------
    # HELPERS
    # -----------------------------------------------------
    @_retry_on_api_error
    def _get_or_create_worksheet(self, title: str, headers: list[str]):
        """
        Lấy worksheet theo tên `title`. Nếu chưa tồn tại -> tạo mới.
        Nếu worksheet đang trống (chưa có header) -> ghi header.
        """
        try:
            ws = self.spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            logger.warning("Worksheet '%s' chưa tồn tại, đang tạo mới...", title)
            ws = self.spreadsheet.add_worksheet(
                title=title, rows=1000, cols=max(len(headers), 10)
            )

        # Kiểm tra header
        first_row = ws.row_values(1)
        if not first_row:
            ws.append_row(headers, value_input_option="USER_ENTERED")
            logger.info("Đã ghi header cho worksheet '%s'", title)

        return ws

    def check_sheet_capacity(self, threshold_rows: int = 9_500_000) -> bool:
        """
        Kiểm tra NEWS_RAW có gần đạt giới hạn cell của Google Sheets
        (10 triệu cell/spreadsheet) chưa.

        Trả về True nếu vẫn còn dư chỗ, False nếu gần đầy
        (caller nên xử lý: tạo sheet mới theo tháng/quý, archive dữ liệu cũ).
        """
        ws = self.get_news_raw_worksheet()
        num_rows = ws.row_count
        num_cols = ws.col_count
        total_cells = num_rows * num_cols

        if total_cells >= threshold_rows:
            logger.warning(
                "NEWS_RAW gần đạt giới hạn cell (%d/%d) - "
                "cần tạo sheet mới hoặc archive dữ liệu cũ",
                total_cells,
                threshold_rows,
            )
            return False
        return True