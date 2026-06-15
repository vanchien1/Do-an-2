"""
rate_limiter.py
---------------
Đơn giản hóa việc thêm delay giữa các request HTTP,
giúp tránh bị VnEconomy chặn IP do request quá nhanh/liên tục.

Sử dụng:
    limiter = RateLimiter(delay_seconds=1.0)
    for url in urls:
        limiter.wait()
        fetch(url)
"""

import time
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Đảm bảo khoảng cách tối thiểu giữa 2 lần gọi wait() liên tiếp
    là `delay_seconds`. Nếu thời gian xử lý giữa 2 lần gọi đã
    vượt quá delay, sẽ không sleep thêm (tránh chờ thừa).
    """

    def __init__(self, delay_seconds: float = 1.0):
        self.delay_seconds = delay_seconds
        self._last_call_ts: float | None = None

    def wait(self):
        if self._last_call_ts is None:
            self._last_call_ts = time.monotonic()
            return

        elapsed = time.monotonic() - self._last_call_ts
        remaining = self.delay_seconds - elapsed
        if remaining > 0:
            logger.debug("Rate limiter: sleeping %.2fs", remaining)
            time.sleep(remaining)

        self._last_call_ts = time.monotonic()