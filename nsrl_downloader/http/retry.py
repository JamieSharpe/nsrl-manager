"""
Retry logic with exponential backoff for NSRL Downloader.
"""

from __future__ import annotations

import logging
import time
from typing import Any, Callable, TypeVar

import requests

from nsrl_downloader.config import DEFAULT_RETRY_COUNT, DEFAULT_RETRY_DELAY

T = TypeVar("T")


def with_retry(
    func: Callable[..., T],
    *args: Any,
    max_retries: int = DEFAULT_RETRY_COUNT,
    retry_delay: float = DEFAULT_RETRY_DELAY,
    logger: logging.Logger | None = None,
    **kwargs: Any,
) -> T:
    """
    Execute a function with retry logic for transient failures.

    Uses exponential backoff between retries. Only retries on
    connection errors, timeouts, and chunked encoding errors.

    Args:
        func: Function to execute
        *args: Positional arguments for func
        max_retries: Maximum number of retry attempts
        retry_delay: Base delay between retries in seconds
        logger: Optional logger for retry messages
        **kwargs: Keyword arguments for func

    Returns:
        Result of func

    Raises:
        Last exception if all retries fail
    """
    last_exception: Exception | None = None

    for attempt in range(max_retries + 1):
        try:
            return func(*args, **kwargs)
        except (
            requests.exceptions.ConnectionError,
            requests.exceptions.Timeout,
            requests.exceptions.ChunkedEncodingError,
        ) as e:
            last_exception = e
            if attempt < max_retries:
                wait_time = retry_delay * (2 ** attempt)  # Exponential backoff
                if logger:
                    logger.warning(f"  Attempt {attempt + 1} failed: {e}")
                    logger.warning(f"  Retrying in {wait_time:.1f}s...")
                time.sleep(wait_time)
            else:
                if logger:
                    logger.error(f"  All {max_retries + 1} attempts failed")
        except requests.exceptions.RequestException:
            # Non-retryable errors (4xx, etc.)
            raise

    if last_exception:
        raise last_exception
    raise RuntimeError("Unexpected retry logic error")
