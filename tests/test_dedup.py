"""
test_dedup.py
-------------
Test cho DedupManager và các hàm sinh news_id / content_hash.
Chạy: pytest tests/test_dedup.py
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.storage.dedup import (
    DedupManager,
    generate_news_id,
    compute_content_hash,
)


def test_generate_news_id_format():
    news_id = generate_news_id(
        "VNECONOMY",
        "https://vneconomy.vn/bai-viet-test.htm",
        "2026-06-05 13:57:00",
    )
    assert news_id.startswith("VNECONOMY_20260605_")
    # Phần hash dài 6 ký tự, viết hoa
    hash_part = news_id.split("_")[-1]
    assert len(hash_part) == 6
    assert hash_part == hash_part.upper()


def test_generate_news_id_deterministic():
    """Cùng URL + published_date -> luôn ra cùng news_id (để dedup ổn định)."""
    id1 = generate_news_id("VNECONOMY", "https://vneconomy.vn/a.htm", "2026-06-05 10:00:00")
    id2 = generate_news_id("VNECONOMY", "https://vneconomy.vn/a.htm", "2026-06-05 10:00:00")
    assert id1 == id2


def test_generate_news_id_different_urls_different_hash():
    id1 = generate_news_id("VNECONOMY", "https://vneconomy.vn/a.htm", "2026-06-05 10:00:00")
    id2 = generate_news_id("VNECONOMY", "https://vneconomy.vn/b.htm", "2026-06-05 10:00:00")
    assert id1 != id2


def test_compute_content_hash_deterministic():
    h1 = compute_content_hash("Title A", "Content A")
    h2 = compute_content_hash("Title A", "Content A")
    assert h1 == h2
    assert len(h1) == 64  # SHA256 hex digest length


def test_compute_content_hash_different_content():
    h1 = compute_content_hash("Title A", "Content A")
    h2 = compute_content_hash("Title B", "Content B")
    assert h1 != h2


def test_dedup_manager_from_sheet_rows():
    rows = [
        {"url": "https://vneconomy.vn/a.htm", "news_id": "VNECONOMY_20260605_AAAAAA"},
        {"url": "https://vneconomy.vn/b.htm", "news_id": "VNECONOMY_20260605_BBBBBB"},
        {"url": "", "news_id": ""},  # dòng rỗng phải bị bỏ qua
    ]
    dedup = DedupManager.from_sheet_rows(rows)
    assert dedup.total_known == 2


def test_dedup_is_duplicate_by_url():
    dedup = DedupManager(
        existing_urls={"https://vneconomy.vn/a.htm"},
        existing_news_ids=set(),
    )
    assert dedup.is_duplicate("https://vneconomy.vn/a.htm") is True
    assert dedup.is_duplicate("https://vneconomy.vn/c.htm") is False


def test_dedup_is_duplicate_by_news_id():
    dedup = DedupManager(
        existing_urls=set(),
        existing_news_ids={"VNECONOMY_20260605_AAAAAA"},
    )
    assert dedup.is_duplicate(
        "https://vneconomy.vn/new-url.htm", "VNECONOMY_20260605_AAAAAA"
    ) is True


def test_dedup_mark_seen_prevents_duplicate_in_same_batch():
    """
    Mô phỏng quy tắc: trong cùng 1 lần crawl, nếu đã xử lý 1 URL,
    URL đó không được thêm lần 2.
    """
    dedup = DedupManager(existing_urls=set(), existing_news_ids=set())
    url = "https://vneconomy.vn/a.htm"
    news_id = "VNECONOMY_20260605_AAAAAA"

    assert dedup.is_duplicate(url) is False
    dedup.mark_seen(url, news_id)
    assert dedup.is_duplicate(url) is True
    assert dedup.is_duplicate("https://vneconomy.vn/other.htm", news_id) is True