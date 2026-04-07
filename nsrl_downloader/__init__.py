"""
NIST-NSRL Hash Set Downloader, Merger, and Exporter

Downloads the latest NIST National Software Reference Library (NSRL)
hash sets and organizes them into categorized folders. Also provides
tools to merge full and delta versions into consolidated databases,
and export hashes to text files for ingestion into other tools.

Features:
- FULL versions: Complete datasets (released quarterly, typically March)
- DELTA versions: Incremental updates (released more frequently)
- SHA1 verification: Validates downloads against official checksums
- Audit logging: Comprehensive file logging for compliance/auditing
- Retry logic: Automatic retries for transient network failures
- Connection pooling: Efficient HTTP session management
- Hash set merging: Combine full + delta versions into single databases
- Hash export: Export SHA256, SHA1, MD5 to text files for other tools

Example usage as a library:
    from nsrl_downloader import NSRLDownloader, SessionManager, setup_logging

    with SessionManager() as session:
        logger, log_file = setup_logging("./output")
        downloader = NSRLDownloader(session, logger)
        results = downloader.download_all("./output", delta_version="2025.12.1")

    # Merge downloaded hash sets
    from nsrl_downloader import NSRLMerger, merge_hash_sets
    result = merge_hash_sets("./output", categories=["modern"])

    # Export hashes to text files
    from nsrl_downloader import NSRLExporter, export_hashes
    summary = export_hashes("./output/Merged/RDS_2025.03.1_modern_merged.db")

Command-line usage:
    python -m nsrl_downloader --delta
    python -m nsrl_downloader --full --categories modern ios
    python -m nsrl_downloader --list
    python -m nsrl_downloader --merge                # Merge hash sets
    python -m nsrl_downloader --export               # Export hashes to text files
"""

from nsrl_downloader.config import (
    CATEGORIES,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_RETRY_COUNT,
    NSRL_PAGE_URL,
    S3_BASE_URL,
    VERSION,
)
from nsrl_downloader.core.downloader import NSRLDownloader
from nsrl_downloader.core.discovery import (
    build_download_url,
    get_deltas_for_full_version,
    get_latest_versions,
    scrape_versions,
)
from nsrl_downloader.core.verification import calculate_sha1, fetch_sha_hash, verify_file
from nsrl_downloader.core.merger import NSRLMerger, MergeResult, merge_hash_sets
from nsrl_downloader.core.exporter import NSRLExporter, ExportSummary, export_hashes
from nsrl_downloader.http.session import SessionManager
from nsrl_downloader.reporting.logger import setup_logging
from nsrl_downloader.reporting.audit import scan_available_hash_sets
from nsrl_downloader.types import DownloadResult, VersionInfo

__version__ = VERSION
__author__ = "NSRL Downloader Contributors"

__all__ = [
    # Main classes
    "NSRLDownloader",
    "NSRLMerger",
    "NSRLExporter",
    "SessionManager",
    # Configuration
    "CATEGORIES",
    "DEFAULT_OUTPUT_DIR",
    "DEFAULT_RETRY_COUNT",
    "NSRL_PAGE_URL",
    "S3_BASE_URL",
    # Discovery functions
    "build_download_url",
    "get_deltas_for_full_version",
    "get_latest_versions",
    "scrape_versions",
    # Verification functions
    "calculate_sha1",
    "fetch_sha_hash",
    "verify_file",
    # Merge functions
    "merge_hash_sets",
    "MergeResult",
    # Export functions
    "export_hashes",
    "ExportSummary",
    # Reporting
    "setup_logging",
    "scan_available_hash_sets",
    # Types
    "DownloadResult",
    "VersionInfo",
]
