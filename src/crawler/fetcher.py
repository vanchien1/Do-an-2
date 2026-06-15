"""
fetcher.py
----------
Quản lý việc gửi HTTP request đến VnEconomy:
- Dùng requests.Session để tái sử dụng connection (nhanh hơn).
- Set User-Agent giống browser thật để giảm khả năng bị chặn.
- Retry tự động khi gặp lỗi mạng / timeout / lỗi server (5xx)
  bằng thư viện `tenacity`.
- Raise exception rõ ràng (FetchError) khi request thất bại
  sau khi đã retry hết số lần cho phép -> main.py sẽ bắt và
  ghi log lỗi, không làm crash toàn bộ job.
"""

import logging
import requests
from tenacity import (
    retry,
    stop_after_attempt,
    wait_exponential,
    retry_if_exception_type,
    before_sleep_log,
)

from src.config import settings

logger = logging.getLogger(__name__)


class FetchError(Exception):
    """Raised khi không thể tải trang sau khi đã retry hết số lần cho phép."""
    pass


class Fetcher:
    def __init__(
        self,
        timeout: int = settings.REQUEST_TIMEOUT_SECONDS,
        max_retries: int = settings.MAX_RETRIES,
    ):
        self.timeout = timeout
        self.max_retries = max_retries
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": settings.USER_AGENT,
                "Accept-Language": "vi-VN,vi;q=0.9,en-US;q=0.8,en;q=0.7",
            }
        )

    def get(self, url: str) -> str:
        """
        Gửi GET request đến `url`, trả về HTML (str).
        Raise FetchError nếu thất bại sau khi retry.
        """
        try:
            return self._get_with_retry(url)
        except Exception as e:
            # Bọc lại mọi exception (kể cả lỗi mạng) thành FetchError
            # để main.py xử lý thống nhất.
            raise FetchError(f"Không thể tải {url}: {e}") from e

    @retry(
        # Retry cho lỗi mạng tạm thời: timeout, connection error,
        # và lỗi HTTP 5xx (server tạm thời quá tải).
        retry=retry_if_exception_type(
            (
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError,
            )
        ),
        stop=stop_after_attempt(settings.MAX_RETRIES),
        wait=wait_exponential(multiplier=1, min=1, max=10),
        before_sleep=before_sleep_log(logger, logging.WARNING),
        reraise=True,
    )
    def _get_with_retry(self, url: str) -> str:
        response = self.session.get(url, timeout=self.timeout)

        # Lỗi 5xx -> coi như lỗi tạm thời, để tenacity retry
        if response.status_code >= 500:
            response.raise_for_status()

        # Lỗi 4xx -> không retry (URL sai/không tồn tại), raise ngay
        response.raise_for_status()

        # VnEconomy trả UTF-8
        response.encoding = response.apparent_encoding or "utf-8"
        return response.text

    def close(self):
        self.session.close()