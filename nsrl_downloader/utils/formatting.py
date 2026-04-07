"""
Formatting utilities for NSRL Downloader.

Contains functions for formatting sizes and parsing versions.
"""

from __future__ import annotations


def format_size(size_bytes: int | float | None) -> str:
    """
    Format bytes into human-readable string.

    Args:
        size_bytes: Size in bytes

    Returns:
        Human-readable size string (e.g., "1.50 GB")
    """
    if size_bytes is None:
        return "Unknown size"

    size = float(size_bytes)
    for unit in ["B", "KB", "MB", "GB"]:
        if size < 1024:
            return f"{size:.2f} {unit}"
        size /= 1024
    return f"{size:.2f} TB"


def parse_version(version_str: str) -> tuple[int, ...]:
    """
    Parse version string to tuple for proper semantic sorting.

    Args:
        version_str: Version string like "2025.12.1"

    Returns:
        Tuple of integers for comparison (e.g., (2025, 12, 1))
    """
    try:
        return tuple(int(x) for x in version_str.split("."))
    except (ValueError, AttributeError):
        return (0, 0, 0)
