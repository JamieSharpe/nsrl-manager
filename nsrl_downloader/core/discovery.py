"""
Version discovery from NIST website for NSRL Downloader.
"""

from __future__ import annotations

import logging
import re

import requests

from nsrl_downloader.config import (
    DEFAULT_RETRY_COUNT,
    NSRL_PAGE_URL,
    S3_BASE_URL,
)
from nsrl_downloader.http.retry import with_retry
from nsrl_downloader.types import VersionInfo
from nsrl_downloader.utils.formatting import parse_version


def scrape_versions(
    session: requests.Session,
    page_url: str = NSRL_PAGE_URL,
    max_retries: int = DEFAULT_RETRY_COUNT,
    logger: logging.Logger | None = None,
) -> VersionInfo:
    """
    Scrape the NIST page to find available RDS versions.

    Args:
        session: HTTP session to use
        page_url: URL of the NIST download page
        max_retries: Maximum retry attempts
        logger: Optional logger

    Returns:
        Dict with 'full_versions' and 'delta_versions' lists
    """
    if logger:
        logger.info("Fetching version information from NIST website...")
        logger.debug(f"URL: {page_url}")

    try:
        response = with_retry(
            session.get,
            page_url,
            timeout=30,
            max_retries=max_retries,
            logger=logger,
        )
        response.raise_for_status()

        if logger:
            logger.debug(f"HTTP response: {response.status_code}")

        page_content = response.text

        # Find all version numbers mentioned
        delta_pattern = r"RDS_(\d{4}\.\d{2}\.\d+)_\w+_delta\.zip"
        full_pattern = r"RDS_(\d{4}\.\d{2}\.\d+)_(?:modern|legacy|android|ios)\.zip"

        delta_versions = list(set(re.findall(delta_pattern, page_content)))
        full_versions = list(set(re.findall(full_pattern, page_content)))

        # Sort versions (newest first) using semantic versioning
        delta_versions.sort(key=parse_version, reverse=True)
        full_versions.sort(key=parse_version, reverse=True)

        if logger:
            logger.debug(f"Found {len(full_versions)} full versions: {full_versions[:5]}...")
            logger.debug(f"Found {len(delta_versions)} delta versions: {delta_versions[:5]}...")

        return {
            "delta_versions": delta_versions,
            "full_versions": full_versions,
        }

    except requests.RequestException as e:
        if logger:
            logger.error(f"Failed to fetch NIST page: {e}")
        raise


def get_latest_versions(
    session: requests.Session,
    max_retries: int = DEFAULT_RETRY_COUNT,
    logger: logging.Logger | None = None,
) -> tuple[str | None, str | None]:
    """
    Get the latest full and delta versions.

    Args:
        session: HTTP session to use
        max_retries: Maximum retry attempts
        logger: Optional logger

    Returns:
        Tuple of (latest_full_version, latest_delta_version)
    """
    versions = scrape_versions(session, max_retries=max_retries, logger=logger)

    latest_full = versions["full_versions"][0] if versions["full_versions"] else None
    latest_delta = versions["delta_versions"][0] if versions["delta_versions"] else None

    if logger:
        logger.info(f"  Latest FULL version:  {latest_full or 'Not found'}")
        logger.info(f"  Latest DELTA version: {latest_delta or 'Not found'}")

    return latest_full, latest_delta


def build_download_url(
    version: str,
    category: str,
    is_delta: bool = True,
    is_minimal: bool = False,
) -> str:
    """
    Build the download URL for a specific hash set.

    Args:
        version: Version string (e.g., '2025.12.1')
        category: Category key (modern, legacy, android, ios)
        is_delta: True for delta version, False for full version
        is_minimal: True for minimal database, False for standard

    Returns:
        Complete download URL
    """
    minimal_suffix = "_minimal" if is_minimal else ""
    delta_suffix = "_delta" if is_delta else ""

    filename = f"RDS_{version}_{category}{minimal_suffix}{delta_suffix}.zip"
    return f"{S3_BASE_URL}rds_{version}/{filename}"


def get_file_size(
    url: str,
    session: requests.Session,
) -> int | None:
    """
    Get file size from HEAD request.

    Args:
        url: URL to check
        session: HTTP session to use

    Returns:
        Size in bytes or None if unavailable
    """
    try:
        response = session.head(url, timeout=10, allow_redirects=True)
        if response.status_code == 200:
            return int(response.headers.get("content-length", 0))
    except (requests.RequestException, ValueError):
        pass
    return None


def get_deltas_for_full_version(
    full_version: str,
    all_delta_versions: list[str],
) -> list[str]:
    """
    Get all delta versions that apply to a given full version.

    Delta versions are applicable if they are newer than (have a higher
    version number than) the full version. For example, for full version
    "2025.03.1", applicable deltas would be "2025.06.1", "2025.09.1", etc.

    Args:
        full_version: The full version string (e.g., "2025.03.1")
        all_delta_versions: List of all available delta versions

    Returns:
        List of delta versions newer than the full version, sorted oldest to newest
        (so they can be applied in order)
    """
    full_parsed = parse_version(full_version)

    applicable_deltas = []
    for delta_version in all_delta_versions:
        delta_parsed = parse_version(delta_version)
        # Delta is applicable if it's newer than the full version
        if delta_parsed > full_parsed:
            applicable_deltas.append(delta_version)

    # Sort oldest to newest (for sequential application order)
    applicable_deltas.sort(key=parse_version)

    return applicable_deltas
