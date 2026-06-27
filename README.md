# 📰 VnEconomy News Crawler

Hệ thống tự động crawl tin tức mới nhất từ [VnEconomy](https://vneconomy.vn) và lưu vào Google Spreadsheet — **100% không cần thao tác thủ công**, chạy 2 lần/ngày bằng GitHub Actions.

---

## 📋 Mục lục

1. [Tổng quan](#1-tổng-quan)
2. [Kiến trúc hệ thống](#2-kiến-trúc-hệ-thống)
3. [Cấu trúc thư mục](#3-cấu-trúc-thư-mục)
4. [Cấu trúc Google Spreadsheet](#4-cấu-trúc-google-spreadsheet)
5. [Cài đặt môi trường local](#5-cài-đặt-môi-trường-local)
6. [Cấu hình Google Sheets API](#6-cấu-hình-google-sheets-api)
7. [Cấu hình biến môi trường](#7-cấu-hình-biến-môi-trường)
8. [Chạy thử local](#8-chạy-thử-local)
9. [Chạy test](#9-chạy-test)
10. [Triển khai tự động với GitHub Actions](#10-triển-khai-tự-động-với-github-actions)
11. [Cơ chế chống trùng dữ liệu](#11-cơ-chế-chống-trùng-dữ-liệu)
12. [Xử lý lỗi](#12-xử-lý-lỗi)
13. [Cập nhật khi VnEconomy đổi HTML](#13-cập-nhật-khi-vneconomy-đổi-html)
14. [Công nghệ sử dụng](#14-công-nghệ-sử-dụng)

---

## 1. Tổng quan

| Thông tin | Chi tiết |
|---|---|
| **Nguồn dữ liệu** | https://vneconomy.vn (trang chủ, tin mới nhất) |
| **Lịch crawl** | 08:30 và 18:30 giờ Việt Nam, mỗi ngày |
| **Lưu trữ** | Google Spreadsheet (sheet `NEWS_RAW`) |
| **Nhóm ngành** | NANG_LUONG_LOGISTICS |
| **Tự động hóa** | GitHub Actions (không cần mở máy, không cần can thiệp thủ công) |
| **Chống trùng** | Kiểm tra `url` + `news_id` trước mỗi lần ghi |

---

## 2. Kiến trúc hệ thống

```
┌──────────────────────────────────────────────────────────────┐
│               GitHub Actions (Scheduler)                      │
│   cron: 01:30 UTC (08:30 VN) & 11:30 UTC (18:30 VN)         │
└───────────────────────────┬──────────────────────────────────┘
                             │ trigger
                             ▼
┌──────────────────────────────────────────────────────────────┐
│                    Python Crawler                             │
│                                                              │
│  ┌─────────────┐    ┌──────────────────┐    ┌────────────┐  │
│  │  fetcher.py │───▶│    parser.py      │───▶│  dedup.py  │  │
│  │ (requests + │    │ (BeautifulSoup)   │    │(url/id set)│  │
│  │  retry)     │    │ listing + detail  │    └─────┬──────┘  │
│  └─────────────┘    └──────────────────┘          │         │
│         ▲                                          │ new only│
│  rate_limiter.py                                   ▼         │
│  (delay 1s)                              ┌─────────────────┐ │
│                                          │ sheets_client.py│ │
└──────────────────────────────────────────┴────────┬────────┘─┘
                                                     │
                                                     ▼
                              ┌──────────────────────────────────┐
                              │       Google Spreadsheet          │
                              │  ┌────────────┐  ┌────────────┐  │
                              │  │  NEWS_RAW  │  │ CRAWL_LOG  │  │
                              │  │ (dữ liệu) │  │   (log)    │  │
                              │  └────────────┘  └────────────┘  │
                              └──────────────────────────────────┘
```

**Luồng hoạt động chi tiết:**

```
Bước 1 │ Đọc toàn bộ NEWS_RAW hiện có → nạp url + news_id vào set() (dedup)
Bước 2 │ Fetch trang chủ VnEconomy → parse danh sách URL bài mới nhất
Bước 3 │ Với mỗi URL: kiểm tra dedup → nếu mới thì fetch chi tiết + parse
Bước 4 │ Append batch tất cả bài mới vào NEWS_RAW (1 lần gọi API)
Bước 5 │ Ghi kết quả lần crawl vào CRAWL_LOG
```

---

## 3. Cấu trúc thư mục

```
vneconomy-crawler/
├── .github/
│   └── workflows/
│       └── crawl.yml              # Cron 08:30 & 18:30 VN + workflow_dispatch (demo)
│
├── src/
│   ├── crawler/
│   │   ├── __init__.py
│   │   ├── fetcher.py             # requests.Session, timeout, retry (tenacity)
│   │   ├── parser.py              # BeautifulSoup: parse listing + detail page
│   │   └── rate_limiter.py        # Delay giữa các request (tránh bị chặn IP)
│   │
│   ├── storage/
│   │   ├── __init__.py
│   │   ├── sheets_client.py       # gspread wrapper: đọc/ghi NEWS_RAW, CRAWL_LOG
│   │   └── dedup.py               # DedupManager, generate_news_id, content_hash
│   │
│   ├── config/
│   │   ├── __init__.py
│   │   ├── selectors.yaml         # CSS selectors (sửa file này khi VnEconomy đổi HTML)
│   │   └── settings.py            # Đọc .env, cấu hình toàn hệ thống
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   └── article.py             # dataclass Article + NEWS_RAW_HEADERS
│   │
│   └── main.py                    # Entry point — orchestrate toàn bộ luồng
│
├── logs/
│   └── crawl.log                  # Log runtime (tự tạo, gitignore nội dung)
│
├── tests/
│   ├── __init__.py
│   ├── test_parser.py             # Test parse listing + detail (offline, HTML mẫu)
│   ├── test_dedup.py              # Test DedupManager, news_id, content_hash
│   └── test_fetcher.py            # Test retry/timeout logic (mock, không gọi mạng)
│
├── requirements.txt
├── .env.example                   # Template biến môi trường (KHÔNG commit .env thật)
├── .gitignore
└── README.md
```

---

## 4. Cấu trúc Google Spreadsheet

Tên file: **`K4_CRAWL_NHOM_5_NANG_LUONG_LOGISTICS`**

### Sheet: `NEWS_RAW` *(sheet chính)*

| Cột | Tên trường | Mô tả |
|---|---|---|
| A | `news_id` | Mã tin duy nhất: `VNECONOMY_YYYYMMDD_XXXXXX` |
| B | `title` | Tiêu đề bài báo |
| C | `summary` | Tóm tắt / sapo |
| D | `content` | Nội dung đầy đủ bài viết |
| E | `published_date` | Ngày đăng: `YYYY-MM-DD HH:MM:SS` |
| F | `source` | Nguồn tin: `VNECONOMY` |
| G | `url` | Link gốc bài báo |
| H | `industry_group` | Nhóm ngành: `NANG_LUONG_LOGISTICS` |
| I | `tickers` | Mã cổ phiếu được nhắc đến |
| J | `keywords` | Từ khóa ngành tìm thấy |
| K | `event_type` | Loại sự kiện |
| L | `crawl_time` | Thời điểm crawl: `YYYY-MM-DD HH:MM:SS` (giờ VN) |
| M | `content_hash` | SHA256(title + content) — phát hiện bài trùng nội dung |
| N | `crawl_status` | `success` / `failed` / `duplicate` / `manual_check` |
| O | `error_message` | Ghi lỗi nếu crawl thất bại |
| P | `checked_by` | Người kiểm tra |
| Q | `checked_time` | Thời điểm kiểm tra |
| R | `note` | Ghi chú thêm |

> **Quy tắc `news_id`:** `SOURCE_YYYYMMDD_HASH`
> — Ví dụ: `VNECONOMY_20260605_A1B2C3`
> — HASH = 6 ký tự đầu SHA256(url), viết hoa
> — Đảm bảo duy nhất kể cả khi nhiều thành viên cùng crawl

### Sheet: `CRAWL_LOG`

Ghi lại kết quả mỗi lần crawl: thời gian, số bài tìm thấy, số bài thêm mới, số trùng, số lỗi, trạng thái.

### Các sheet khác

`README` · `CONFIG_SOURCES` · `CONFIG_KEYWORDS` · `DAILY_SUMMARY` · `DATA_QUALITY_CHECK`

---

## 5. Cài đặt môi trường local

> Yêu cầu: **Python 3.11+**, **VS Code**, **Git**

```bash
# 1. Clone repository
git clone https://github.com/<your-username>/vneconomy-crawler.git
cd vneconomy-crawler

# 2. Tạo virtual environment
python -m venv .venv

# 3. Kích hoạt virtual environment
# Windows (PowerShell):
.venv\Scripts\Activate.ps1
# macOS / Linux:
source .venv/bin/activate

# 4. Cài đặt dependencies
pip install -r requirements.txt
```

**Dependencies chính:**

| Package | Phiên bản | Vai trò |
|---|---|---|
| `requests` | 2.31.0 | HTTP request đến VnEconomy |
| `beautifulsoup4` | 4.12.3 | Parse HTML |
| `lxml` | 5.2.1 | Parser backend cho BeautifulSoup |
| `gspread` | 6.1.2 | Google Sheets API wrapper |
| `google-auth` | 2.29.0 | Xác thực Service Account |
| `PyYAML` | 6.0.1 | Đọc `selectors.yaml` |
| `python-dotenv` | 1.0.1 | Đọc file `.env` |
| `tenacity` | 8.2.3 | Retry tự động khi request lỗi |

---

## 6. Cấu hình Google Sheets API

### Bước 1 — Tạo Google Cloud Project

1. Vào [Google Cloud Console](https://console.cloud.google.com/)
2. Tạo project mới (hoặc dùng project hiện có)
3. Vào **APIs & Services → Library**
4. Tìm và bật **Google Sheets API**

### Bước 2 — Tạo Service Account

1. Vào **APIs & Services → Credentials**
2. Nhấn **Create Credentials → Service Account**
3. Điền tên, nhấn **Create and Continue → Done**
4. Click vào Service Account vừa tạo → tab **Keys**
5. Nhấn **Add Key → Create new key → JSON** → tải về file `credentials.json`

> ⚠️ File `credentials.json` chứa private key — **KHÔNG commit lên Git**, đã có trong `.gitignore`

### Bước 3 — Cấp quyền cho Service Account

1. Mở Google Spreadsheet của nhóm
2. Nhấn nút **Share** (Chia sẻ)
3. Nhập email của Service Account (dạng `xxx@xxx.iam.gserviceaccount.com`)
4. Chọn quyền **Editor** → nhấn **Send**

### Bước 4 — Lấy Spreadsheet ID

Từ URL của Spreadsheet:
```
https://docs.google.com/spreadsheets/d/1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms/edit
                                       ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
                                       Đây là SPREADSHEET_ID
```

---

## 7. Cấu hình biến môi trường

```bash
# Copy template
cp .env.example .env
```

Mở file `.env` và điền giá trị thật:

```dotenv
# ID của Google Spreadsheet
SPREADSHEET_ID=1BxiMVs0XRA5nFMdKvBdBZjgmUUqptlbs74OgVE2upms

# Nội dung JSON của credentials.json (dán TOÀN BỘ nội dung trên 1 dòng)
GOOGLE_SERVICE_ACCOUNT_JSON={"type":"service_account","project_id":"...","private_key_id":"...","private_key":"-----BEGIN RSA PRIVATE KEY-----\n...","client_email":"...@....iam.gserviceaccount.com",...}

# Các cấu hình khác (giữ nguyên mặc định)
SOURCE_ID=VNECONOMY
INDUSTRY_GROUP=NANG_LUONG_LOGISTICS
MAX_ARTICLES_PER_RUN=50
REQUEST_DELAY_SECONDS=1.0
REQUEST_TIMEOUT_SECONDS=15
MAX_RETRIES=3
```

> 💡 **Mẹo:** Dùng công cụ [JSON minifier](https://www.jsonminifier.com/) để rút gọn nội dung `credentials.json` xuống 1 dòng trước khi dán vào `.env`

> ⚠️ File `.env` đã được thêm vào `.gitignore` — **KHÔNG commit lên Git**

---

## 8. Chạy thử local

```bash
# Đảm bảo virtual environment đã được kích hoạt
python -m src.main
```

**Kết quả mong đợi:**

```
2026-06-27 08:30:01 [INFO] main: DedupManager khởi tạo với 150 url đã tồn tại
2026-06-27 08:30:02 [INFO] main: Tìm thấy 48 URL bài viết trên trang listing
2026-06-27 08:30:02 [INFO] main: parse_listing: 48 URL hợp lệ | 12 bị loại (chuyên mục/exclude)
2026-06-27 08:30:15 [INFO] main: Đã ghi 23 bản tin mới vào NEWS_RAW
2026-06-27 08:30:15 [INFO] main: HOÀN TẤT: tìm thấy=48, thêm mới=23, trùng=25, lỗi=0
```

Sau khi chạy:
- Các bài viết mới xuất hiện trong sheet **`NEWS_RAW`**
- 1 dòng log mới xuất hiện trong sheet **`CRAWL_LOG`**
- Log chi tiết lưu tại `logs/crawl.log`

---

## 9. Chạy test

```bash
pip install pytest

# Chạy toàn bộ test
pytest tests/ -v

# Chạy từng file
pytest tests/test_parser.py -v
pytest tests/test_dedup.py -v
pytest tests/test_fetcher.py -v
```

**Kết quả mong đợi:** 33 tests pass, không cần kết nối mạng hay Google Sheets

```
tests/test_dedup.py::test_generate_news_id_format          PASSED
tests/test_dedup.py::test_dedup_is_duplicate_by_url        PASSED
...
tests/test_parser.py::test_parse_listing_excludes_category_links  PASSED
tests/test_parser.py::test_parse_detail_published_date_utc_to_vn  PASSED
...
tests/test_fetcher.py::test_fetcher_retries_on_timeout_then_succeeds  PASSED
======================== 33 passed in 4.54s ========================
```

**Phạm vi test:**

| File test | Kiểm tra gì |
|---|---|
| `test_parser.py` | Parse HTML listing + detail, loại link chuyên mục, convert UTC→VN |
| `test_dedup.py` | Tạo `news_id`, `content_hash`, phát hiện trùng theo url/news_id |
| `test_fetcher.py` | Retry khi mất mạng/timeout, không retry khi lỗi 404 |

---

## 10. Triển khai tự động với GitHub Actions

### Bước 1 — Push code lên GitHub

```bash
git init
git add .
git commit -m "Initial commit"
git remote add origin https://github.com/<your-username>/vneconomy-crawler.git
git push -u origin main
```

### Bước 2 — Cấu hình GitHub Secrets

Vào repo trên GitHub → **Settings → Secrets and variables → Actions → New repository secret**

Tạo 2 secrets:

| Secret Name | Giá trị |
|---|---|
| `SPREADSHEET_ID` | ID của Google Spreadsheet |
| `GOOGLE_SERVICE_ACCOUNT_JSON` | Toàn bộ nội dung `credentials.json` (1 dòng) |

### Bước 3 — Workflow tự động chạy

File `.github/workflows/crawl.yml` đã cấu hình sẵn:

```yaml
schedule:
  - cron: "30 1 * * *"    # 08:30 giờ Việt Nam (UTC+7)
  - cron: "30 11 * * *"   # 18:30 giờ Việt Nam (UTC+7)
```

### Demo thủ công (không cần chờ đến giờ cron)

Vào **GitHub → tab Actions → Crawl VnEconomy News → Run workflow → Run workflow**

Sau khi job hoàn thành, có thể tải file `crawl.log` trong phần **Artifacts** để xem chi tiết.

---

## 11. Cơ chế chống trùng dữ liệu

### Quy tắc nghiệp vụ

> Bài đã crawl vào **buổi sáng** sẽ **không được crawl lại** vào buổi chiều.

### Cách hoạt động

```
Mỗi lần chạy:
1. Đọc toàn bộ cột url + news_id từ NEWS_RAW → set() trong memory
2. Với mỗi bài trên trang listing:
   ├─ URL đã có trong set?  → bỏ qua (duplicate)
   ├─ news_id đã có?        → bỏ qua (duplicate)
   └─ Chưa có              → crawl, thêm vào set ngay (tránh trùng cùng batch)
3. Ghi toàn bộ bài mới bằng 1 lần gọi API (append_rows)
```

### Tại sao dùng URL + news_id, không dùng tiêu đề?

| Phương án | Nhược điểm | Kết luận |
|---|---|---|
| **URL** | Đôi khi có tracking params | Dùng — ổn định nhất |
| **news_id** (hash từ URL) | Cần parse đúng URL | Dùng kết hợp với URL |
| Tiêu đề | Tòa soạn hay sửa tiêu đề sau khi đăng | Không dùng làm khóa |
| Hash nội dung | Thay đổi khi sửa bài | Chỉ dùng để phát hiện bài đăng lại |

### Dừng sớm (Early Stop)

Vì trang chủ VnEconomy sắp bài theo thứ tự **mới → cũ**, khi gặp `EARLY_STOP_STREAK=5` bài liên tiếp đã tồn tại, crawler tự dừng — không cần duyệt hết danh sách, tiết kiệm thời gian và request.

---

## 12. Xử lý lỗi

| Tình huống | Cách xử lý |
|---|---|
| **Mất mạng / timeout** | `tenacity` retry tối đa 3 lần với exponential backoff (1s, 2s, 4s...) |
| **Lỗi parse 1 bài** | Ghi warning vào log, bỏ qua bài đó, **tiếp tục crawl** các bài còn lại |
| **VnEconomy trả 404** | Không retry, bỏ qua bài đó ngay lập tức |
| **Google Sheets API lỗi tạm thời (429/5xx)** | Retry tự động 3 lần với delay |
| **Không lấy được title** | Đánh dấu `crawl_status=failed`, bỏ qua bài đó |
| **Sheet gần đầy (>9.5M cell)** | Log cảnh báo, báo cần archive dữ liệu cũ |
| **Trang listing không tìm được bài nào** | Ghi `CRAWL_LOG` status=failed, kèm gợi ý kiểm tra `selectors.yaml` |
| **VnEconomy đổi HTML** | Chỉ cần sửa `selectors.yaml`, không cần sửa code |

---

## 13. Cập nhật khi VnEconomy đổi HTML

Toàn bộ CSS selector được tách ra file `src/config/selectors.yaml`. Khi VnEconomy đổi giao diện:

**1. Phát hiện vấn đề:** Log cảnh báo dạng:
```
[WARNING] Không tìm được bài viết nào trên trang listing - kiểm tra selectors.yaml
```

**2. Kiểm tra HTML thực tế:** Mở VnEconomy, chuột phải → *Inspect* → tìm thẻ chứa bài viết.

**3. Chỉ sửa `selectors.yaml`:**
```yaml
# Ví dụ: VnEconomy đổi class từ "new-item__content" sang "article-item"
article_link:
  - "div.article-item h3 a[href$='.htm']"   # selector mới
  - "div.new-item__content h3 a[href$='.htm']"  # giữ lại làm fallback
```

**4. Chạy test để kiểm tra:**
```bash
pytest tests/test_parser.py -v
```

> Mỗi field có thể khai báo nhiều selector theo thứ tự ưu tiên — parser thử lần lượt cho đến khi khớp. Field nào thất bại sẽ trả về `""` thay vì làm crash toàn bộ.

---

## 14. Công nghệ sử dụng

| Thành phần | Công nghệ | Lý do chọn |
|---|---|---|
| Crawl HTML | `requests` + `BeautifulSoup` | VnEconomy render server-side, không cần JS |
| Retry | `tenacity` | Decorator-based, sạch và linh hoạt |
| Lưu trữ | Google Sheets API (`gspread`) | Đề bài yêu cầu, dễ demo và theo dõi |
| Tự động hóa | GitHub Actions | Miễn phí, không cần server, đúng yêu cầu đề |
| Cấu hình selector | YAML | Tách logic khỏi code, dễ cập nhật khi HTML đổi |
| Test | `pytest` | Đơn giản, không cần framework phức tạp |
| Môi trường | `python-dotenv` | Quản lý secret an toàn |

---

## Tác giả

Đồ án môn **Web Crawling** — Nhóm 5 (Năng lượng & Logistics)
