"""
settings.py
-----------
Tập trung toàn bộ cấu hình của hệ thống:
- Đọc biến môi trường từ .env
- Load selectors.yaml
- Cung cấp các hằng số dùng chung cho toàn bộ project

Mọi module khác (fetcher, parser, sheets_client, dedup, main)
đều import config từ đây, KHÔNG đọc os.environ trực tiếp ở nơi khác.
"""

import os
import json
import yaml
from pathlib import Path
from dotenv import load_dotenv

# -------------------------------------------------------
# Load file .env (nếu có) - dùng khi chạy local
# Trên GitHub Actions, biến môi trường được set qua Secrets,
# load_dotenv() sẽ không tìm thấy file .env và bỏ qua, không lỗi.
# -------------------------------------------------------
BASE_DIR = Path(__file__).resolve().parent.parent.parent
load_dotenv(BASE_DIR / ".env")


# -------------------------------------------------------
# GOOGLE SHEETS CONFIG
# -------------------------------------------------------
SPREADSHEET_ID = os.getenv("SPREADSHEET_ID", "")

_raw_service_account = os.getenv("GOOGLE_SERVICE_ACCOUNT_JSON", "")


def get_service_account_info() -> dict:
    """
    Parse nội dung JSON Service Account từ biến môi trường.
    Raise lỗi rõ ràng nếu thiếu hoặc sai format, để fail-fast
    ngay từ đầu thay vì lỗi khó hiểu ở gspread.
    """
    if not _raw_service_account:
        raise RuntimeError(
            "Thiếu biến môi trường GOOGLE_SERVICE_ACCOUNT_JSON. "
            "Vui lòng cấu hình trong .env (local) hoặc GitHub Secrets (CI)."
        )
    try:
        return json.loads(_raw_service_account)
    except json.JSONDecodeError as e:
        raise RuntimeError(
            f"GOOGLE_SERVICE_ACCOUNT_JSON không phải JSON hợp lệ: {e}"
        )


# Tên các sheet - khớp với cấu trúc Spreadsheet bắt buộc của đồ án
SHEET_NEWS_RAW = os.getenv("SHEET_NEWS_RAW", "NEWS_RAW")
SHEET_CRAWL_LOG = os.getenv("SHEET_CRAWL_LOG", "CRAWL_LOG")
SHEET_CONFIG_SOURCES = os.getenv("SHEET_CONFIG_SOURCES", "CONFIG_SOURCES")
SHEET_CONFIG_KEYWORDS = os.getenv("SHEET_CONFIG_KEYWORDS", "CONFIG_KEYWORDS")
SHEET_DAILY_SUMMARY = os.getenv("SHEET_DAILY_SUMMARY", "DAILY_SUMMARY")


# -------------------------------------------------------
# CRAWLER CONFIG
# -------------------------------------------------------
SOURCE_ID = os.getenv("SOURCE_ID", "VNECONOMY")
INDUSTRY_GROUP = os.getenv("INDUSTRY_GROUP", "NANG_LUONG_LOGISTICS")

MAX_ARTICLES_PER_RUN = int(os.getenv("MAX_ARTICLES_PER_RUN", "50"))
REQUEST_DELAY_SECONDS = float(os.getenv("REQUEST_DELAY_SECONDS", "1.0"))
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "15"))
MAX_RETRIES = int(os.getenv("MAX_RETRIES", "3"))

# Số bài "đã thấy" liên tiếp để dừng sớm khi quét listing
# (vì danh sách bài luôn sắp theo thứ tự mới -> cũ)
EARLY_STOP_STREAK = int(os.getenv("EARLY_STOP_STREAK", "50"))

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)


# -------------------------------------------------------
# SELECTORS (load từ selectors.yaml)
# -------------------------------------------------------
SELECTORS_PATH = Path(__file__).resolve().parent / "selectors.yaml"


def load_selectors() -> dict:
    """Đọc file selectors.yaml và trả về dict cấu hình selector."""
    with open(SELECTORS_PATH, "r", encoding="utf-8") as f:
        return yaml.safe_load(f)


SELECTORS = load_selectors()
VNECONOMY_SELECTORS = SELECTORS["vneconomy"]


# -------------------------------------------------------
# LOGGING CONFIG
# -------------------------------------------------------
LOG_DIR = BASE_DIR / "logs"
LOG_DIR.mkdir(exist_ok=True)
LOG_FILE = LOG_DIR / "crawl.log"