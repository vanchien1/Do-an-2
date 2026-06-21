"""
main.py
-------
Entry point của chương trình crawl VnEconomy.

LUỒNG HOẠT ĐỘNG:
1. Đọc toàn bộ dữ liệu hiện có trong NEWS_RAW -> khởi tạo DedupManager.
2. Fetch trang chủ VnEconomy -> parse danh sách URL bài viết mới nhất.
3. Với mỗi URL:
   a. Nếu đã tồn tại trong DedupManager -> bỏ qua (đã crawl trước đó,
      đảm bảo quy tắc "sáng đã crawl thì chiều không crawl lại").
   b. Nếu chưa -> fetch trang chi tiết, parse đầy đủ thông tin,
      build Article, đánh dấu đã thấy trong DedupManager.
4. Append batch các Article mới vào NEWS_RAW (1 lần gọi API).
5. Ghi log kết quả lần crawl vào CRAWL_LOG.

XỬ LÝ LỖI:
- Lỗi mạng/lỗi parse từng bài: log warning, set crawl_status="failed",
  KHÔNG làm crash toàn bộ job - các bài khác vẫn tiếp tục crawl.
- Lỗi Google Sheets API: retry tự động (xem sheets_client.py).
  Nếu vẫn lỗi sau retry -> job exit với mã lỗi khác 0,
  GitHub Actions sẽ ghi nhận job failed và có thể chạy lại ở lần sau.
- Kiểm tra dung lượng sheet (check_sheet_capacity) trước khi ghi,
  cảnh báo nếu gần đầy.
"""

import sys
import logging

from src.config import settings
from src.crawler.fetcher import Fetcher, FetchError
from src.crawler.parser import parse_listing, parse_article_detail
from src.crawler.rate_limiter import RateLimiter
from src.storage.sheets_client import SheetsClient
from src.storage.dedup import DedupManager, generate_news_id, compute_content_hash
from src.models.article import Article


def setup_logging():
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        handlers=[
            logging.StreamHandler(sys.stdout),
            logging.FileHandler(settings.LOG_FILE, encoding="utf-8"),
        ],
    )


logger = logging.getLogger("main")


def run() -> int:
    """
    Chạy 1 lần crawl đầy đủ. Trả về exit code (0 = thành công).
    """
    fetcher = Fetcher()
    limiter = RateLimiter(delay_seconds=settings.REQUEST_DELAY_SECONDS)

    try:
        sheets = SheetsClient()
    except Exception as e:
        logger.error("Không thể kết nối Google Sheets: %s", e)
        return 1

    # -----------------------------------------------------
    # Bước 1: Load dữ liệu đã crawl trước đó (chống trùng)
    # -----------------------------------------------------
    try:
        existing_rows = sheets.fetch_existing_news()
    except Exception as e:
        logger.error("Không thể đọc NEWS_RAW: %s", e)
        return 1

    dedup = DedupManager.from_sheet_rows(existing_rows)

    # Cảnh báo nếu sheet gần đầy
    sheets.check_sheet_capacity()

    # -----------------------------------------------------
    # Bước 2: Fetch + parse trang listing
    # -----------------------------------------------------
    listing_url = settings.VNECONOMY_SELECTORS["listing_url"]
    try:
        listing_html = fetcher.get(listing_url)
    except FetchError as e:
        logger.error("Lỗi khi tải trang listing: %s", e)
        sheets.append_crawl_log(
            member="bot",
            source=settings.SOURCE_ID,
            records_found=0,
            records_added=0,
            duplicates=0,
            failed=1,
            status="failed",
            note=f"Lỗi tải trang listing: {e}",
        )
        return 1

    article_urls = parse_listing(listing_html)
    logger.info("===== URL LIST =====")

    for i, url in enumerate(article_urls, start=1):
        logger.info("%02d | %s", i, url)
        logger.info("Tìm thấy %d URL bài viết trên trang listing", len(article_urls))

    if not article_urls:
        sheets.append_crawl_log(
            member="bot",
            source=settings.SOURCE_ID,
            records_found=0,
            records_added=0,
            duplicates=0,
            failed=0,
            status="failed",
            note="Không tìm được bài viết nào - có thể VnEconomy đã đổi HTML, "
                 "kiểm tra selectors.yaml",
        )
        return 1

    # Giới hạn số bài xử lý mỗi lần chạy
    article_urls = article_urls[: settings.MAX_ARTICLES_PER_RUN]

    # -----------------------------------------------------
    # Bước 3: Crawl chi tiết từng bài (bỏ qua bài đã crawl)
    # -----------------------------------------------------
    new_articles: list[Article] = []
    duplicate_count = 0
    failed_count = 0
    consecutive_duplicates = 0

    for url in article_urls:
        # Dừng sớm nếu gặp nhiều bài liên tiếp đã crawl rồi
        # (danh sách luôn sắp mới -> cũ, nên sau 1 điểm là toàn bài cũ)
        if consecutive_duplicates >= settings.EARLY_STOP_STREAK:
            logger.info(
                "Dừng sớm: đã gặp %d bài liên tiếp đã crawl trước đó",
                consecutive_duplicates,
            )
            break

        if dedup.is_duplicate(url):
            duplicate_count += 1
            consecutive_duplicates += 1
            continue

        consecutive_duplicates = 0  # reset vì gặp bài mới

        limiter.wait()
        try:
            detail_html = fetcher.get(url)
        except FetchError as e:
            logger.warning("Lỗi khi tải bài %s: %s", url, e)
            failed_count += 1
            continue

        try:
            detail = parse_article_detail(detail_html, url)
        except Exception as e:
            logger.warning("Lỗi khi parse bài %s: %s", url, e)
            failed_count += 1
            continue

        if not detail.get("title"):
            # Không lấy được title -> coi như crawl thất bại cho bài này
            logger.warning("Bỏ qua %s vì không lấy được title", url)
            failed_count += 1
            continue

        news_id = generate_news_id(
            settings.SOURCE_ID, url, detail.get("published_date", "")
        )

        # Kiểm tra lại theo news_id (phòng trường hợp 2 URL khác nhau
        # nhưng cùng nội dung -> cùng hash)
        if dedup.is_duplicate(url, news_id):
            duplicate_count += 1
            continue

        article = Article(
            news_id=news_id,
            title=detail["title"],
            summary=detail.get("summary", ""),
            content=detail.get("content", ""),
            published_date=detail.get("published_date", ""),
            source=settings.SOURCE_ID,
            url=url,
            industry_group=settings.INDUSTRY_GROUP,
            tickers="",
            keywords="",
            event_type="",
            crawl_time=Article.now_iso(),
            content_hash=compute_content_hash(detail["title"], detail.get("content", "")),
            crawl_status="success",
        )

        new_articles.append(article)
        dedup.mark_seen(url, news_id)

    # -----------------------------------------------------
    # Bước 4: Ghi dữ liệu mới vào NEWS_RAW
    # -----------------------------------------------------
    try:
        added_count = sheets.append_news(new_articles)
    except Exception as e:
        logger.error("Lỗi khi ghi NEWS_RAW: %s", e)
        sheets.append_crawl_log(
            member="bot",
            source=settings.SOURCE_ID,
            records_found=len(article_urls),
            records_added=0,
            duplicates=duplicate_count,
            failed=failed_count,
            status="failed",
            note=f"Lỗi khi ghi NEWS_RAW: {e}",
        )
        return 1

    # -----------------------------------------------------
    # Bước 5: Ghi log kết quả
    # -----------------------------------------------------
    status = "done" if failed_count == 0 else "partial"
    sheets.append_crawl_log(
        member="bot",
        source=settings.SOURCE_ID,
        records_found=len(article_urls),
        records_added=added_count,
        duplicates=duplicate_count,
        failed=failed_count,
        status=status,
        note=f"Tổng đã biết trước đó: {dedup.total_known}",
    )

    logger.info(
        "HOÀN TẤT: tìm thấy=%d, thêm mới=%d, trùng=%d, lỗi=%d",
        len(article_urls),
        added_count,
        duplicate_count,
        failed_count,
    )

    fetcher.close()
    return 0


if __name__ == "__main__":
    setup_logging()
    exit_code = run()
    sys.exit(exit_code)