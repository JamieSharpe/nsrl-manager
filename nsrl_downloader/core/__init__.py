"""Core functionality for NSRL Downloader."""

from nsrl_downloader.core.downloader import NSRLDownloader
from nsrl_downloader.core.discovery import (
    build_download_url,
    get_deltas_for_full_version,
    get_latest_versions,
    scrape_versions,
)
from nsrl_downloader.core.verification import (
    calculate_sha1,
    fetch_sha_hash,
    verify_file,
)
from nsrl_downloader.core.merger import (
    NSRLMerger,
    MergeResult,
    merge_hash_sets,
)
from nsrl_downloader.core.exporter import (
    NSRLExporter,
    ExportSummary,
    export_hashes,
)

__all__ = [
    "NSRLDownloader",
    "build_download_url",
    "get_deltas_for_full_version",
    "get_latest_versions",
    "scrape_versions",
    "calculate_sha1",
    "fetch_sha_hash",
    "verify_file",
    "NSRLMerger",
    "MergeResult",
    "merge_hash_sets",
    "NSRLExporter",
    "ExportSummary",
    "export_hashes",
]
