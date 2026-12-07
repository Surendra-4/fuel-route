"""Shared HTTP session and request-rate limiter."""

import logging
import threading
import time
from urllib.parse import urlparse

import requests
from django.conf import settings

session = requests.Session()


class MinInterval:
    """Serialize call starts so successive requests are separated by an interval."""

    def __init__(self, get_seconds):
        self.get_seconds = get_seconds
        self._lock = threading.Lock()
        self._last_start = 0.0

    def wait(self) -> None:
        """Wait until the next call may start."""
        with self._lock:
            interval = max(0.0, float(self.get_seconds()))
            now = time.monotonic()
            delay = interval - (now - self._last_start)
            if delay > 0:
                time.sleep(delay)
            self._last_start = time.monotonic()


def log_request(url: str, status: int | str, started: float) -> None:
    """Log one completed upstream request."""
    logging.getLogger("planner.external").info(
        "GET %s %s %d ms", urlparse(url).hostname or "", status,
        int((time.perf_counter() - started) * 1000),
    )


def limited_get(limiter: MinInterval, url: str, params: dict, timeout: tuple[float, float]) -> requests.Response:
    """Make one rate-limited GET with connect/read timeouts in seconds."""
    limiter.wait()
    started = time.perf_counter()
    try:
        response = session.get(
            url, params=params, timeout=timeout,
            headers={"User-Agent": settings.FUEL_PLANNER["HTTP_USER_AGENT"]},
        )
    except Exception:
        log_request(url, "failed", started)
        raise
    log_request(url, response.status_code, started)
    return response
