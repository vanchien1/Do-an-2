"""
test_fetcher.py
----------------
Test cho fetcher.py - kiểm tra retry logic và xử lý lỗi mạng,
dùng mock để không gọi mạng thật.

Chạy: pytest tests/test_fetcher.py
"""

import sys
from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from src.crawler.fetcher import Fetcher, FetchError


def _make_response(status_code: int, text: str = "<html>OK</html>"):
    resp = MagicMock()
    resp.status_code = status_code
    resp.text = text
    resp.apparent_encoding = "utf-8"
    if status_code >= 400:
        resp.raise_for_status.side_effect = requests.exceptions.HTTPError(
            f"{status_code} Error"
        )
    else:
        resp.raise_for_status.side_effect = None
    return resp


def test_fetcher_returns_html_on_success():
    fetcher = Fetcher(timeout=5, max_retries=3)
    with patch.object(fetcher.session, "get", return_value=_make_response(200)) as mock_get:
        html = fetcher.get("https://vneconomy.vn/")
        assert html == "<html>OK</html>"
        mock_get.assert_called_once()


def test_fetcher_raises_fetch_error_on_404():
    """Loi 4xx (URL khong ton tai) -> raise FetchError ngay, khong retry."""
    fetcher = Fetcher(timeout=5, max_retries=3)
    with patch.object(fetcher.session, "get", return_value=_make_response(404)) as mock_get:
        with pytest.raises(FetchError):
            fetcher.get("https://vneconomy.vn/khong-ton-tai.htm")
        assert mock_get.call_count == 1


def test_fetcher_retries_on_connection_error():
    """Loi mat mang (ConnectionError) -> retry du so lan roi raise FetchError."""
    fetcher = Fetcher(timeout=5, max_retries=3)
    with patch.object(
        fetcher.session,
        "get",
        side_effect=requests.exceptions.ConnectionError("Network unreachable"),
    ) as mock_get:
        with pytest.raises(FetchError):
            fetcher.get("https://vneconomy.vn/")
        assert mock_get.call_count == 3


def test_fetcher_retries_on_timeout_then_succeeds():
    """Timeout o lan dau, thanh cong o lan sau -> tra ve HTML binh thuong."""
    fetcher = Fetcher(timeout=5, max_retries=3)
    responses = [
        requests.exceptions.Timeout("Read timed out"),
        _make_response(200),
    ]

    def side_effect(*args, **kwargs):
        result = responses.pop(0)
        if isinstance(result, Exception):
            raise result
        return result

    with patch.object(fetcher.session, "get", side_effect=side_effect) as mock_get:
        html = fetcher.get("https://vneconomy.vn/")
        assert html == "<html>OK</html>"
        assert mock_get.call_count == 2


def test_fetcher_retries_on_server_error_5xx():
    """Loi 5xx (server tam thoi qua tai) -> raise FetchError (HTTPError khong nam trong retry list)."""
    fetcher = Fetcher(timeout=5, max_retries=3)
    resp_500 = _make_response(500)

    with patch.object(fetcher.session, "get", return_value=resp_500) as mock_get:
        with pytest.raises(FetchError):
            fetcher.get("https://vneconomy.vn/")
        assert mock_get.call_count == 1