"""
Type definitions for NSRL Downloader.

Contains TypedDicts and type aliases used across the package.
"""

from __future__ import annotations

from typing import TypedDict


class DownloadResult(TypedDict):
    """Result of a single hash set download attempt."""

    category: str
    version: str
    is_delta: bool
    is_minimal: bool
    success: bool
    verified: bool | None
    filepath: str | None
    url: str | None
    sha_url: str | None
    expected_sha1: str | None
    actual_sha1: str | None
    file_size: int | None
    download_duration: float | None
    error: str | None
    retry_count: int


class VersionInfo(TypedDict):
    """Available versions discovered from NIST website."""

    delta_versions: list[str]
    full_versions: list[str]


class DownloadOptions(TypedDict, total=False):
    """Configuration options for download operations."""

    verify_ssl: bool
    skip_verification: bool
    max_retries: int
    categories: list[str]
    minimal: bool
    include_docs: bool
    verbose: bool


def create_empty_result(
    category: str,
    version: str,
    is_delta: bool,
    is_minimal: bool = False,
) -> DownloadResult:
    """Create an empty DownloadResult with default values."""
    return {
        "category": category,
        "version": version,
        "is_delta": is_delta,
        "is_minimal": is_minimal,
        "success": False,
        "verified": None,
        "filepath": None,
        "url": None,
        "sha_url": None,
        "expected_sha1": None,
        "actual_sha1": None,
        "file_size": None,
        "download_duration": None,
        "error": None,
        "retry_count": 0,
    }
