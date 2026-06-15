"""
test_parser.py
---------------
Test cho parser.py - dùng HTML mẫu (offline, không gọi mạng)
để kiểm tra parse_listing() và parse_article_detail().

Chạy: pytest tests/test_parser.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.crawler.parser import parse_listing, parse_article_detail


# =========================================================
# HTML mẫu - mô phỏng cấu trúc trang chủ VnEconomy
# =========================================================
SAMPLE_LISTING_HTML = """
<html>
  <body>
    <article>
      <h3><a href="/ngan-hang-nha-nuoc-hut-rong-32000-ty.htm">NHNN hut rong 32.000 ty</a></h3>
    </article>
    <article>
      <h3><a href="https://vneconomy.vn/bo-tai-chinh-chua-chot-thue-vang.htm">Bo Tai chinh chua chot thue vang</a></h3>
    </article>
    <h2><a href="/tag/tai-chinh">Tai chinh</a></h2>
    <h3><a href="/video.htm">Video tong hop</a></h3>
    <h3><a href="/ngan-hang-nha-nuoc-hut-rong-32000-ty.htm">NHNN hut rong 32.000 ty (lap)</a></h3>
  </body>
</html>
"""


# =========================================================
# HTML mẫu - mô phỏng trang chi tiết bài viết VnEconomy
# =========================================================
SAMPLE_DETAIL_HTML = """
<html>
  <head>
    <meta name="author" content="Mai Nhi">
    <meta property="article:published_time" content="2026-06-05T13:57:44Z">
    <meta property="article:section" content="Tai chinh">
    <meta name="description" content="Gia vang mieng SJC giam manh trong phien sang 5/6.">
  </head>
  <body>
    <nav class="breadcrumb">
      <a href="/">Trang chu</a>
      <a href="/tai-chinh.htm">Tai chinh</a>
    </nav>
    <h1>Mot doanh nghiep giam gia vang mieng 6 lan trong phien sang</h1>
    <div class="detail__meta">
      <a href="#">Mai Nhi</a>
      <time>05/06/2026, 13:57</time>
    </div>
    <div class="detail__content">
      <strong>Trong phien sang nay, gia vang mieng SJC va vang nhan giam manh.</strong>
      <p>Xu huong giam duy tri on dinh tren thi truong vang mieng SJC trong phien sang nay.</p>
      <p>Dong cua phien sang, gia vang mieng tai Cong ty SJC giam tong cong 2,2 trieu dong/luong.</p>
    </div>
  </body>
</html>
"""


# =========================================================
# Tests: parse_listing
# =========================================================
def test_parse_listing_returns_urls():
    urls = parse_listing(SAMPLE_LISTING_HTML)
    assert len(urls) > 0


def test_parse_listing_converts_relative_to_absolute():
    urls = parse_listing(SAMPLE_LISTING_HTML)
    assert all(url.startswith("https://vneconomy.vn") for url in urls)


def test_parse_listing_excludes_tag_and_video():
    urls = parse_listing(SAMPLE_LISTING_HTML)
    assert not any("/tag/" in url for url in urls)
    assert not any("/video.htm" in url for url in urls)


def test_parse_listing_deduplicates():
    urls = parse_listing(SAMPLE_LISTING_HTML)
    assert len(urls) == len(set(urls))
    nhnn_urls = [u for u in urls if "ngan-hang-nha-nuoc-hut-rong" in u]
    assert len(nhnn_urls) == 1


# =========================================================
# Tests: parse_article_detail
# =========================================================
def test_parse_detail_title():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    assert result["title"] == "Mot doanh nghiep giam gia vang mieng 6 lan trong phien sang"


def test_parse_detail_summary():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    assert "vang mieng SJC" in result["summary"]


def test_parse_detail_content():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    assert "Xu huong giam duy tri on dinh" in result["content"]
    assert "Dong cua phien sang" in result["content"]
    assert len(result["content"].split("\n")) == 2


def test_parse_detail_author_from_meta():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    assert result["author"] == "Mai Nhi"


def test_parse_detail_published_date_from_meta():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    # ISO "2026-06-05T13:57:44Z" (UTC) -> gio VN (UTC+7) = 20:57:44
    assert result["published_date"] == "2026-06-05 20:57:44"


def test_parse_detail_category_from_meta():
    result = parse_article_detail(SAMPLE_DETAIL_HTML, "https://vneconomy.vn/test.htm")
    assert result["category"] == "Tai chinh"


def test_parse_detail_missing_fields_returns_empty_string():
    """HTML rong -> cac field tra ve '' (khong raise exception)."""
    result = parse_article_detail("<html><body></body></html>", "https://vneconomy.vn/empty.htm")
    assert result["title"] == ""
    assert result["content"] == ""
    assert result["summary"] == ""