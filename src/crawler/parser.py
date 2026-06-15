"""
parser.py
---------
Dùng BeautifulSoup để parse HTML của VnEconomy:

1. parse_listing(html) -> List[str]
   Lấy danh sách URL bài viết từ trang chủ/listing.

2. parse_article_detail(html, url) -> dict
   Lấy đầy đủ thông tin chi tiết 1 bài viết: title, summary,
   content, author, published_date, category.

Thiết kế chống lỗi khi HTML thay đổi:
- Mọi selector được đọc từ selectors.yaml (xem settings.VNECONOMY_SELECTORS)
- Mỗi field có thể có NHIỀU selector fallback - parser thử lần lượt
  cho đến khi tìm được kết quả khớp.
- Nếu TẤT CẢ selector đều fail, field tương ứng trả về chuỗi rỗng
  thay vì raise exception -> 1 bài lỗi field phụ không làm fail
  toàn bộ bài viết.
- published_date và category còn có lớp fallback cuối cùng là
  đọc từ <meta> tag trong <head>, vì meta tag rất ổn định, ít khi
  đổi theo redesign giao diện.
"""

import re
import logging
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.config import settings

logger = logging.getLogger(__name__)

SEL = settings.VNECONOMY_SELECTORS


def _try_selectors(soup_or_tag, selector_list: list[str]):
    """
    Thử lần lượt từng CSS selector trong `selector_list`.
    Trả về phần tử đầu tiên tìm được (Tag), hoặc None nếu không có
    selector nào khớp.
    """
    for selector in selector_list:
        try:
            found = soup_or_tag.select(selector)
        except Exception as e:
            logger.debug("Selector lỗi '%s': %s", selector, e)
            continue
        if found:
            return found
    return None


def _clean_text(text: str) -> str:
    """Loại bỏ khoảng trắng dư thừa, ký tự xuống dòng lặp."""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text)
    return text.strip()


# =========================================================
# 1. PARSE LISTING - lấy danh sách URL bài viết mới nhất
# =========================================================
def parse_listing(html: str) -> list[str]:
    """
    Parse trang chủ VnEconomy, trả về list URL bài viết
    (đã loại trùng, đã loại các URL không phải bài viết tin tức,
    giữ thứ tự xuất hiện = thứ tự mới -> cũ trên trang).
    """
    soup = BeautifulSoup(html, "lxml")
    base_url = SEL["base_url"]
    exclude_patterns = SEL["listing"]["exclude_url_patterns"]

    found_tags = _try_selectors(soup, SEL["listing"]["article_link"])
    if not found_tags:
        logger.warning(
            "Không tìm được bài viết nào trên trang listing - "
            "có thể VnEconomy đã đổi cấu trúc HTML, cần cập nhật selectors.yaml"
        )
        return []

    urls: list[str] = []
    seen = set()

    for tag in found_tags:
        href = tag.get("href", "").strip()
        if not href:
            continue

        full_url = urljoin(base_url, href)

        # Loại các URL khớp pattern loại trừ (tag, video, podcast...)
        if any(re.search(pattern, full_url) for pattern in exclude_patterns):
            continue

        # Chỉ giữ URL của chính vneconomy.vn
        if "vneconomy.vn" not in full_url:
            continue

        if full_url in seen:
            continue

        seen.add(full_url)
        urls.append(full_url)

    return urls


# =========================================================
# 2. PARSE ARTICLE DETAIL - lấy thông tin chi tiết 1 bài viết
# =========================================================
def parse_article_detail(html: str, url: str) -> dict:
    """
    Parse trang chi tiết 1 bài viết VnEconomy.
    Trả về dict với các key:
        title, summary, content, author, published_date, category

    Mọi field lỗi -> trả về "" (không raise), để 1 bài lỗi field phụ
    không làm crash toàn bộ batch.
    """
    soup = BeautifulSoup(html, "lxml")
    detail_sel = SEL["detail"]

    result = {
        "title": _extract_title(soup, detail_sel),
        "summary": _extract_summary(soup, detail_sel),
        "content": _extract_content(soup, detail_sel),
        "author": _extract_author(soup, detail_sel),
        "published_date": _extract_published_date(soup, detail_sel),
        "category": _extract_category(soup, detail_sel),
    }

    # Cảnh báo nếu thiếu các field quan trọng -> dấu hiệu HTML đã đổi
    if not result["title"]:
        logger.warning("Không lấy được title cho %s - kiểm tra selectors.yaml", url)
    if not result["content"]:
        logger.warning("Không lấy được content cho %s - kiểm tra selectors.yaml", url)

    return result


def _extract_title(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["title"])
    if found:
        return _clean_text(found[0].get_text())
    # Fallback cuối: <title> trong head
    if soup.title:
        return _clean_text(soup.title.get_text())
    return ""


def _extract_summary(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["summary"])
    if found:
        text = _clean_text(found[0].get_text())
        # Bỏ qua nếu "summary" quá ngắn (có thể bắt nhầm từ in đậm khác)
        if len(text) > 15:
            return text

    # Fallback: meta description
    meta_sel = detail_sel.get("meta_fallback", {})
    desc_selector = meta_sel.get("description_meta")
    if desc_selector:
        meta_tag = soup.select_one(desc_selector)
        if meta_tag and meta_tag.get("content"):
            return _clean_text(meta_tag["content"])

    return ""


def _extract_content(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["content"])
    if not found:
        return ""

    paragraphs = []
    for p in found:
        text = _clean_text(p.get_text())
        if text:
            paragraphs.append(text)

    return "\n".join(paragraphs)


def _extract_author(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["author"])
    if found:
        text = _clean_text(found[0].get_text())
        if text:
            return text

    # Fallback: meta author
    meta_sel = detail_sel.get("meta_fallback", {})
    author_selector = meta_sel.get("author_meta")
    if author_selector:
        meta_tag = soup.select_one(author_selector)
        if meta_tag and meta_tag.get("content"):
            return _clean_text(meta_tag["content"])

    return ""


def _extract_published_date(soup, detail_sel) -> str:
    """
    Trả về published_date dạng "YYYY-MM-DD HH:MM:SS".
    Ưu tiên meta tag (chuẩn ISO 8601, ổn định nhất),
    fallback sang text hiển thị "DD/MM/YYYY, HH:MM".
    """
    meta_sel = detail_sel.get("meta_fallback", {})
    meta_selector = meta_sel.get("published_time_meta")

    if meta_selector:
        meta_tag = soup.select_one(meta_selector)
        if meta_tag and meta_tag.get("content"):
            iso_value = meta_tag["content"]
            normalized = _normalize_iso_datetime(iso_value)
            if normalized:
                return normalized

    # Fallback: text hiển thị dạng "DD/MM/YYYY, HH:MM"
    found = _try_selectors(soup, detail_sel["published_time"])
    if found:
        text = _clean_text(found[0].get_text())
        normalized = _normalize_display_datetime(text)
        if normalized:
            return normalized

    return ""


def _extract_category(soup, detail_sel) -> str:
    # Ưu tiên meta tag article:section (ổn định nhất)
    meta_sel = detail_sel.get("meta_fallback", {})
    section_selector = meta_sel.get("section_meta")
    if section_selector:
        meta_tag = soup.select_one(section_selector)
        if meta_tag and meta_tag.get("content"):
            return _clean_text(meta_tag["content"])

    # Fallback: breadcrumb (link thứ 2, sau "Trang chủ")
    found = _try_selectors(soup, detail_sel["category_breadcrumb"])
    if found and len(found) >= 2:
        return _clean_text(found[1].get_text())

    return ""


# =========================================================
# HELPERS: chuẩn hóa datetime
# =========================================================
def _normalize_iso_datetime(iso_value: str) -> Optional[str]:
    """
    Chuyển ISO datetime (ví dụ "2026-06-05T13:57:44Z", có thể kèm timezone)
    sang giờ Việt Nam (UTC+7), định dạng "YYYY-MM-DD HH:MM:SS".
    """
    from datetime import datetime, timezone, timedelta

    iso_value = iso_value.strip()
    try:
        # Hỗ trợ format có "Z" ở cuối (UTC)
        if iso_value.endswith("Z"):
            iso_value = iso_value[:-1] + "+00:00"
        dt = datetime.fromisoformat(iso_value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        vn_dt = dt.astimezone(timezone(timedelta(hours=7)))
        return vn_dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError as e:
        logger.debug("Không parse được ISO datetime '%s': %s", iso_value, e)
        return None


def _normalize_display_datetime(text: str) -> Optional[str]:
    """
    Chuyển text hiển thị dạng "DD/MM/YYYY, HH:MM" sang
    "YYYY-MM-DD HH:MM:00".
    """
    from datetime import datetime

    match = re.search(r"(\d{1,2})/(\d{1,2})/(\d{4}),?\s*(\d{1,2}):(\d{2})", text)
    if not match:
        return None

    day, month, year, hour, minute = match.groups()
    try:
        dt = datetime(int(year), int(month), int(day), int(hour), int(minute))
        return dt.strftime("%Y-%m-%d %H:%M:00")
    except ValueError as e:
        logger.debug("Không parse được display datetime '%s': %s", text, e)
        return None