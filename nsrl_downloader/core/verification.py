"""
SHA1 verification functions for NSRL Downloader.
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import sys

import requests

from nsrl_downloader.config import DEFAULT_CHUNK_SIZE, DEFAULT_RETRY_COUNT
from nsrl_downloader.http.retry import with_retry
from nsrl_downloader.utils.formatting import format_size


def calculate_sha1(
    filepath: str,
    chunk_size: int = DEFAULT_CHUNK_SIZE,
    logger: logging.Logger | None = None,
    show_progress: bool = True,
) -> str | None:
    """
    Calculate SHA1 hash of a file with optional progress bar.

    Args:
        filepath: Path to file
        chunk_size: Read chunk size in bytes
        logger: Optional logger for error messages
        show_progress: Whether to show progress bar (only on TTY)

    Returns:
        SHA1 hex digest string or None on error
    """
    sha1 = hashlib.sha1()
    try:
        file_size = os.path.getsize(filepath)
        bytes_read = 0

        with open(filepath, "rb") as f:
            while True:
                chunk = f.read(chunk_size)
                if not chunk:
                    break
                sha1.update(chunk)
                bytes_read += len(chunk)

                # Progress bar (console only, only if TTY)
                if show_progress and file_size > 0 and sys.stdout.isatty():
                    percent = (bytes_read / file_size) * 100
                    bar_length = 30
                    filled = int(bar_length * bytes_read / file_size)
                    bar = "█" * filled + "░" * (bar_length - filled)
                    size_info = f"{format_size(bytes_read)}/{format_size(file_size)}"
                    line = f"  Hashing: [{bar}] {percent:5.1f}% {size_info}"
                    print(f"\r{line:<79}", end="", flush=True)

        # New line after progress bar
        if show_progress and file_size > 0 and sys.stdout.isatty():
            print()

        return sha1.hexdigest()
    except Exception as e:
        if show_progress and sys.stdout.isatty():
            print()  # New line if progress was showing
        if logger:
            logger.error(f"Failed to calculate SHA1 for {filepath}: {e}")
        return None


def fetch_sha_hash(
    zip_url: str,
    session: requests.Session,
    max_retries: int = DEFAULT_RETRY_COUNT,
    logger: logging.Logger | None = None,
) -> tuple[str | None, str]:
    """
    Fetch the SHA1 hash from the corresponding .sha file.

    Args:
        zip_url: URL of the zip file
        session: HTTP session to use
        max_retries: Maximum retry attempts
        logger: Optional logger

    Returns:
        Tuple of (sha1_hash, sha_url) or (None, sha_url) if not available
    """
    sha_url = zip_url + ".sha"

    if logger:
        logger.debug(f"Fetching SHA1 hash from: {sha_url}")

    try:
        response = with_retry(
            session.get,
            sha_url,
            timeout=30,
            max_retries=max_retries,
            logger=logger,
        )
        if response.status_code == 200:
            # Parse SHA file - format is typically: "hash  filename" or just "hash"
            content = response.text.strip()
            # Extract hash (first 40 character hex string)
            match = re.search(r"([a-fA-F0-9]{40})", content)
            if match:
                sha_hash = match.group(1).lower()
                if logger:
                    logger.debug(f"Retrieved SHA1 hash: {sha_hash}")
                return sha_hash, sha_url
            else:
                if logger:
                    logger.warning(f"Could not parse SHA1 from {sha_url}: {content}")
                return None, sha_url
        else:
            if logger:
                logger.warning(
                    f"SHA file not available (HTTP {response.status_code}): {sha_url}"
                )
            return None, sha_url
    except requests.RequestException as e:
        if logger:
            logger.warning(f"Failed to fetch SHA file: {e}")
        return None, sha_url


def verify_file(
    filepath: str,
    expected_sha1: str,
    logger: logging.Logger | None = None,
) -> tuple[bool, str | None, str]:
    """
    Verify a downloaded file against expected SHA1 hash.

    Args:
        filepath: Path to downloaded file
        expected_sha1: Expected SHA1 hash

    Returns:
        Tuple of (verified: bool, actual_hash: str | None, message: str)
    """
    if logger:
        logger.info("  Verifying SHA1 hash...")
        logger.debug(f"  Expected SHA1: {expected_sha1}")

    actual_sha1 = calculate_sha1(filepath, logger=logger)
    if actual_sha1 is None:
        return False, None, "Failed to calculate SHA1"

    if logger:
        logger.debug(f"  Actual SHA1:   {actual_sha1}")

    if actual_sha1.lower() == expected_sha1.lower():
        if logger:
            logger.info("  [VERIFIED] SHA1 hash matches")
            logger.info(f"    Expected: {expected_sha1}")
            logger.info(f"    Actual:   {actual_sha1}")
        return True, actual_sha1, "SHA1 verification successful"
    else:
        if logger:
            logger.error("  [FAILED] SHA1 hash mismatch!")
            logger.error(f"    Expected: {expected_sha1}")
            logger.error(f"    Actual:   {actual_sha1}")
        return False, actual_sha1, "SHA1 verification FAILED - hash mismatch"
