"""
parser.py
---------
Dung BeautifulSoup de parse HTML cua VnEconomy:

1. parse_listing(html) -> List[str]
   Lay danh sach URL bai viet tu trang chu/listing.

2. parse_article_detail(html, url) -> dict
   Lay day du thong tin chi tiet 1 bai viet.

Thiet ke chong loi khi HTML thay doi:
- Moi selector doc tu selectors.yaml
- Moi field co nhieu selector fallback
- Field loi -> tra ve chuoi rong, KHONG raise exception
- published_date va category co fallback tu <meta> tag (on dinh nhat)

NGUYEN NHAN TRUNG LAP CU (~15 ban ghi):
  Selector "h2 a[href$.htm]" bat nham ca the <h2 class="title-section">
  chua link chuyen muc ngan (dau-tu.htm, tai-chinh.htm...).
  Da sua: dung "div.new-item__content h3 a" chinh xac theo HTML thuc te,
  ket hop ham _is_valid_article_url() kiem tra slug dai.
"""

import re
import logging
from typing import Optional
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from src.config import settings

logger = logging.getLogger(__name__)

SEL = settings.VNECONOMY_SELECTORS

# Slug bai viet that toi thieu bao nhieu ky tu
# "ngan-hang-nha-nuoc-hut-rong-32000-ty" = 37 ky tu -> dat
# "dau-tu" = 6, "tai-chinh" = 9, "dia-oc" = 6      -> loai
MIN_ARTICLE_SLUG_LENGTH = 26


def _try_selectors(soup_or_tag, selector_list: list[str]):
    """
    Thu lan luot tung CSS selector trong selector_list.
    Tra ve list phan tu dau tien tim duoc, hoac None neu khong khop.
    """
    for selector in selector_list:
        try:
            found = soup_or_tag.select(selector)
        except Exception as e:
            logger.debug("Selector loi '%s': %s", selector, e)
            continue
        if found:
            return found
    return None


def _clean_text(text: str) -> str:
    """Loai bo khoang trang du thua, ky tu xuong dong lap."""
    if not text:
        return ""
    text = re.sub(r"\s+", " ", text)
    return text.strip()


def _is_valid_article_url(url: str, exclude_patterns: list) -> bool:
    """
    Kiem tra URL co phai la bai viet tin tuc hop le cua VnEconomy khong.

    Bai viet that:
      - Thuoc domain vneconomy.vn
      - Ket thuc bang .htm
      - Slug dai > MIN_ARTICLE_SLUG_LENGTH ky tu (nhieu tu noi gach noi)
        Vi du: /ngan-hang-nha-nuoc-hut-rong-32000-ty-dong.htm
      - KHONG khop voi bat ky exclude_pattern nao

    Link chuyen muc / tieu de section (can loai bo - nguyen nhan truoc day):
      - Slug ngan 2-25 ky tu: dau-tu.htm, tai-chinh.htm, dia-oc.htm
      - Phat sinh tu <h2 class="title-section"> tren trang chu VnEconomy

    Args:
        url: URL day du (da chuyen sang absolute).
        exclude_patterns: list regex pattern tu selectors.yaml.

    Returns:
        True neu la bai viet hop le, False neu can loai bo.
    """
    if "vneconomy.vn" not in url:
        return False

    if not url.endswith(".htm"):
        return False

    # Kiem tra exclude patterns
    for pattern in exclude_patterns:
        try:
            if re.search(pattern, url):
                logger.debug("Loai URL khop pattern '%s': %s", pattern, url)
                return False
        except re.error as e:
            logger.debug("Pattern regex loi '%s': %s", pattern, e)

    # Lay slug: phan cuoi URL, bo duoi .htm
    # Vi du: https://vneconomy.vn/ngan-hang-hut-rong.htm -> "ngan-hang-hut-rong"
    slug = url.rstrip("/").rsplit("/", 1)[-1].replace(".htm", "")

    if len(slug) < MIN_ARTICLE_SLUG_LENGTH:
        logger.debug(
            "Loai URL slug ngan (chuyen muc): %s | slug='%s' | len=%d < %d",
            url, slug, len(slug), MIN_ARTICLE_SLUG_LENGTH,
        )
        return False

    return True


# =========================================================
# 1. PARSE LISTING - lay danh sach URL bai viet moi nhat
# =========================================================
def parse_listing(html: str) -> list[str]:
    """
    Parse trang chu VnEconomy, tra ve list URL bai viet hop le
    (da loai trung, da loc URL chuyen muc / khong phai bai viet,
    giu thu tu xuat hien = thu tu moi -> cu tren trang).

    Selector chinh: "div.new-item__content h3 a[href$.htm]"
    Khop chinh xac voi HTML thuc te VnEconomy:
      <div class="new-item__content">
        <h3 class="title-size-18 text-bold">
          <a href="/ten-bai-viet-day-du.htm">Tieu de</a>
        </h3>
      </div>
    """
    soup = BeautifulSoup(html, "lxml")
    base_url = SEL["base_url"]
    exclude_patterns = SEL["listing"]["exclude_url_patterns"]

    found_tags = _try_selectors(soup, SEL["listing"]["article_link"])
    if not found_tags:
        logger.warning(
            "Khong tim duoc bai viet nao tren trang listing - "
            "VnEconomy co the da doi cau truc HTML, kiem tra selectors.yaml. "
            "Selector hien tai: %s",
            SEL["listing"]["article_link"],
        )
        return []

    logger.info("Selector khop: tim thay %d the <a> truoc khi loc", len(found_tags))

    urls: list[str] = []
    seen: set[str] = set()
    rejected_count = 0

    for tag in found_tags:
        href = tag.get("href", "").strip()
        if not href:
            continue

        full_url = urljoin(base_url, href)

        # Loai bo URL khong hop le (chuyen muc, tag, video, slug ngan...)
        if not _is_valid_article_url(full_url, exclude_patterns):
            rejected_count += 1
            continue

        # Loai trung trong cung 1 batch
        if full_url in seen:
            continue

        seen.add(full_url)
        urls.append(full_url)

    logger.info(
        "parse_listing: %d URL hop le | %d bi loai (chuyen muc/exclude)",
        len(urls), rejected_count,
    )

    return urls


# =========================================================
# 2. PARSE ARTICLE DETAIL - lay thong tin chi tiet 1 bai viet
# =========================================================
def parse_article_detail(html: str, url: str) -> dict:
    """
    Parse trang chi tiet 1 bai viet VnEconomy.
    Tra ve dict voi cac key:
        title, summary, content, author, published_date, category

    Moi field loi -> tra ve "" (khong raise), de 1 bai loi field phu
    khong lam crash ca batch.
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

    if not result["title"]:
        logger.warning("Khong lay duoc title cho %s - kiem tra selectors.yaml", url)
    if not result["content"]:
        logger.warning("Khong lay duoc content cho %s - kiem tra selectors.yaml", url)

    return result


def _extract_title(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["title"])
    if found:
        return _clean_text(found[0].get_text())
    if soup.title:
        return _clean_text(soup.title.get_text())
    return ""


def _extract_summary(soup, detail_sel) -> str:
    found = _try_selectors(soup, detail_sel["summary"])
    if found:
        text = _clean_text(found[0].get_text())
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
    Tra ve published_date dang "YYYY-MM-DD HH:MM:SS".
    Uu tien meta tag (chuan ISO 8601, on dinh nhat),
    fallback sang text hien thi "DD/MM/YYYY, HH:MM".
    """
    meta_sel = detail_sel.get("meta_fallback", {})
    meta_selector = meta_sel.get("published_time_meta")

    if meta_selector:
        meta_tag = soup.select_one(meta_selector)
        if meta_tag and meta_tag.get("content"):
            normalized = _normalize_iso_datetime(meta_tag["content"])
            if normalized:
                return normalized

    # Fallback: text hien thi dang "DD/MM/YYYY, HH:MM"
    found = _try_selectors(soup, detail_sel["published_time"])
    if found:
        text = _clean_text(found[0].get_text())
        normalized = _normalize_display_datetime(text)
        if normalized:
            return normalized

    return ""


def _extract_category(soup, detail_sel) -> str:
    # Uu tien meta tag article:section
    meta_sel = detail_sel.get("meta_fallback", {})
    section_selector = meta_sel.get("section_meta")
    if section_selector:
        meta_tag = soup.select_one(section_selector)
        if meta_tag and meta_tag.get("content"):
            return _clean_text(meta_tag["content"])

    # Fallback: breadcrumb (link thu 2, sau "Trang chu")
    found = _try_selectors(soup, detail_sel["category_breadcrumb"])
    if found and len(found) >= 2:
        return _clean_text(found[1].get_text())

    return ""


# =========================================================
# HELPERS: chuan hoa datetime
# =========================================================
def _normalize_iso_datetime(iso_value: str) -> Optional[str]:
    """
    Chuyen ISO datetime (vi du "2026-06-05T13:57:44Z")
    sang gio Viet Nam (UTC+7), dinh dang "YYYY-MM-DD HH:MM:SS".
    """
    from datetime import datetime, timezone, timedelta

    iso_value = iso_value.strip()
    try:
        if iso_value.endswith("Z"):
            iso_value = iso_value[:-1] + "+00:00"
        dt = datetime.fromisoformat(iso_value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        vn_dt = dt.astimezone(timezone(timedelta(hours=7)))
        return vn_dt.strftime("%Y-%m-%d %H:%M:%S")
    except ValueError as e:
        logger.debug("Khong parse duoc ISO datetime '%s': %s", iso_value, e)
        return None


def _normalize_display_datetime(text: str) -> Optional[str]:
    """
    Chuyen text hien thi "DD/MM/YYYY, HH:MM" sang "YYYY-MM-DD HH:MM:00".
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
        logger.debug("Khong parse duoc display datetime '%s': %s", text, e)
        return None
