"""
Configuration constants for NSRL Downloader.

Centralizes all hardcoded values for easy modification and testing.
"""

from __future__ import annotations

# Base URLs for NSRL downloads
NSRL_PAGE_URL: str = (
    "https://www.nist.gov/itl/ssd/software-quality-group/"
    "national-software-reference-library-nsrl/nsrl-download/current-rds"
)
S3_BASE_URL: str = "https://s3.amazonaws.com/rds.nsrl.nist.gov/RDS/"

# Categories available in NSRL
CATEGORIES: dict[str, str] = {
    "modern": "Modern PC (2015-present)",
    "legacy": "Legacy PC (2014 and earlier)",
    "android": "Android",
    "ios": "iOS",
}

# Package version (single source of truth)
VERSION: str = "2.2.0"

# HTTP headers for requests
REQUEST_HEADERS: dict[str, str] = {
    "User-Agent": f"NSRL-Downloader/{VERSION} (Python/requests)"
}

# Default retry settings
DEFAULT_RETRY_COUNT: int = 3
DEFAULT_RETRY_DELAY: float = 2.0  # seconds between retries

# Download settings
DEFAULT_CHUNK_SIZE: int = 8192
DEFAULT_CONNECT_TIMEOUT: int = 30  # seconds
DEFAULT_READ_TIMEOUT: int = 300  # seconds (5 min for large files)

# Output settings
DEFAULT_OUTPUT_DIR: str = "./NSRL_HashSets"

# Connection pooling settings
POOL_CONNECTIONS: int = 10
POOL_MAXSIZE: int = 10

# Documentation files to download (per-version)
SUPPORT_FILES: list[str] = [
    "README.txt",
    "hash_counts.txt",
    "dbhashes.txt",
    "version.txt",
]

# RDSv3 documentation PDFs (root-level, version-independent)
RDSV3_DOCS_BASE_URL: str = "https://s3.amazonaws.com/rds.nsrl.nist.gov/RDS/RDSv3_Docs/"
RDSV3_DOCS: list[str] = [
    "RDSv3.pdf",
    "RDSv3_FAQs.pdf",
    "RDSv3_to_RDSv2_text_files_WINDOWS.pdf",
    "RDSv3_to_RDSv2_text_files_LINUX-OSX.pdf",
]
