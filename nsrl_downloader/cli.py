"""
Command-line interface for NSRL Downloader.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from nsrl_downloader.config import (
    CATEGORIES,
    DEFAULT_OUTPUT_DIR,
    DEFAULT_RETRY_COUNT,
)
from nsrl_downloader.core.discovery import (
    build_download_url,
    get_deltas_for_full_version,
    get_file_size,
    get_latest_versions,
    scrape_versions,
)
from nsrl_downloader.core.downloader import NSRLDownloader
from nsrl_downloader.core.merger import NSRLMerger
from nsrl_downloader.core.exporter import NSRLExporter
from nsrl_downloader.http.session import SessionManager
from nsrl_downloader.reporting.audit import generate_audit_report, scan_available_hash_sets
from nsrl_downloader.reporting.logger import log_section, setup_logging
from nsrl_downloader.types import DownloadResult
from nsrl_downloader.utils.formatting import format_size


def print_downloaded_files(
    results: list[DownloadResult],
    logger: logging.Logger,
) -> None:
    """
    Print only the files downloaded in this session.

    Args:
        results: List of download results from this session
        logger: Logger instance
    """
    successful_results = [r for r in results if r["success"] and r["filepath"]]

    if not successful_results:
        logger.info("")
        logger.info("No files downloaded this session.")
        return

    logger.info("")
    logger.info("Files downloaded this session:")

    # Group by type (FULL vs DELTA)
    full_results = [r for r in successful_results if not r["is_delta"]]
    delta_results = [r for r in successful_results if r["is_delta"]]

    if full_results:
        # Group FULL by version
        versions: dict[str, list[DownloadResult]] = {}
        for r in full_results:
            v = r["version"]
            if v not in versions:
                versions[v] = []
            versions[v].append(r)

        for version in sorted(versions.keys()):
            logger.info(f"  FULL {version}/")
            for r in sorted(versions[version], key=lambda x: x["category"]):
                size_str = format_size(r["file_size"]) if r["file_size"] else "unknown"
                verify_str = " [VERIFIED]" if r["verified"] else ""
                logger.info(f"    └── {os.path.basename(r['filepath'])} ({size_str}){verify_str}")

    if delta_results:
        # Group DELTA by version
        versions = {}
        for r in delta_results:
            v = r["version"]
            if v not in versions:
                versions[v] = []
            versions[v].append(r)

        for version in sorted(versions.keys()):
            logger.info(f"  DELTA {version}/")
            for r in sorted(versions[version], key=lambda x: x["category"]):
                size_str = format_size(r["file_size"]) if r["file_size"] else "unknown"
                verify_str = " [VERIFIED]" if r["verified"] else ""
                logger.info(f"    └── {os.path.basename(r['filepath'])} ({size_str}){verify_str}")


def display_inventory(output_dir: str, logger: logging.Logger) -> None:
    """
    Display inventory of all hash sets on disk.

    Args:
        output_dir: Base output directory to scan
        logger: Logger instance
    """
    inventory = scan_available_hash_sets(output_dir)

    logger.info("")
    logger.info("=" * 70)
    logger.info("HASH SET INVENTORY")
    logger.info("=" * 70)
    logger.info(f"Scanning: {output_dir}")
    logger.info("")

    # Display FULL versions
    logger.info("[FULL VERSIONS]")
    logger.info("-" * 50)
    if inventory["full"]:
        for version_info in inventory["full"]:
            version = version_info["version"]
            files = version_info["files"]
            total_size = sum(f["size"] for f in files)
            logger.info(f"\n  Version {version} ({len(files)} files, {format_size(total_size)}):")
            for file_info in files:
                sha_display = file_info.get("expected_sha1") or "(not cached)"
                logger.info(f"    {file_info['category']:10} : {file_info['filename']}")
                logger.info(f"                   Size: {format_size(file_info['size'])}")
                logger.info(f"                   SHA1: {sha_display}")
    else:
        logger.info("  No full versions found")

    logger.info("")

    # Display DELTA versions
    logger.info("[DELTA VERSIONS]")
    logger.info("-" * 50)
    if inventory["delta"]:
        for version_info in inventory["delta"]:
            version = version_info["version"]
            files = version_info["files"]
            total_size = sum(f["size"] for f in files)
            logger.info(f"\n  Version {version} ({len(files)} files, {format_size(total_size)}):")
            for file_info in files:
                sha_display = file_info.get("expected_sha1") or "(not cached)"
                logger.info(f"    {file_info['category']:10} : {file_info['filename']}")
                logger.info(f"                   Size: {format_size(file_info['size'])}")
                logger.info(f"                   SHA1: {sha_display}")
    else:
        logger.info("  No delta versions found")

    logger.info("")

    # Summary
    logger.info("-" * 50)
    logger.info("SUMMARY")
    logger.info("-" * 50)

    total_full_files = sum(len(v["files"]) for v in inventory["full"])
    total_delta_files = sum(len(v["files"]) for v in inventory["delta"])
    total_full_size = sum(f["size"] for v in inventory["full"] for f in v["files"])
    total_delta_size = sum(f["size"] for v in inventory["delta"] for f in v["files"])

    logger.info(f"Full versions:  {len(inventory['full'])} version(s), {total_full_files} file(s), {format_size(total_full_size)}")
    logger.info(f"Delta versions: {len(inventory['delta'])} version(s), {total_delta_files} file(s), {format_size(total_delta_size)}")
    logger.info(f"Total on disk:  {total_full_files + total_delta_files} file(s), {format_size(total_full_size + total_delta_size)}")
    logger.info("")


def parse_arguments() -> argparse.Namespace:
    """
    Parse command line arguments.

    Returns:
        Parsed arguments namespace
    """
    parser = argparse.ArgumentParser(
        description="Download, merge, and export NIST-NSRL hash sets",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
================================================================================
WORKFLOW: Download -> Merge -> Export
================================================================================

The typical workflow is:
  1. DOWNLOAD: Get hash sets from NIST (--full, --delta)
  2. MERGE:    Combine full + deltas into single databases (--merge)
  3. EXPORT:   Extract hashes to text files for other tools (--export)

================================================================================
COMMON USE CASES
================================================================================

COMPLETE WORKFLOW (one command does everything):
  %(prog)s --complete               # Download, merge, and export all categories

FRESH INSTALL (step by step):
  %(prog)s --full --delta           # Download full + all deltas
  %(prog)s --merge                  # Merge into single databases
  %(prog)s --export                 # Export hashes to text files

UPDATE EXISTING INSTALLATION:
  %(prog)s --delta --all-deltas     # Download new deltas
  %(prog)s --merge                  # Re-merge with new deltas
  %(prog)s --export                 # Re-export updated hashes

SPECIFIC VERSIONS:
  %(prog)s --full --full-version 2025.03.1
  %(prog)s --delta --delta-version 2025.12.1

================================================================================
MORE EXAMPLES
================================================================================

  %(prog)s --complete --categories modern  # Complete workflow for modern only
  %(prog)s --list                   # List available versions on NIST server
  %(prog)s --inventory              # List hash sets already downloaded locally
  %(prog)s --merge --categories modern ios  # Merge specific categories
  %(prog)s --export                 # Export all merged databases
  %(prog)s --export --hash-types sha256       # Export only SHA256 hashes
  %(prog)s --export --hash-types sha256 md5   # Export SHA256 and MD5 only
  %(prog)s --categories modern ios  # Download specific categories only
  %(prog)s --minimal --full --delta # Download minimal database versions
  %(prog)s --no-verify              # Skip SHA1 verification
  %(prog)s --no-ssl-verify          # For corporate proxies with SSL inspection

Output structure:
  <output_dir>/
    Full/RDS_YYYY.MM.V/           # Full version downloads
    Delta/RDS_YYYY.MM.V/          # Delta version downloads
    Merged/                       # Merged databases + exports
      RDS_YYYY.MM.V_<category>_merged/
        RDS_YYYY.MM.V_<category>_merged.db
        RDS_YYYY.MM.V_<category>_merged.sha256
        RDS_YYYY.MM.V_<category>_merged.sha1
        RDS_YYYY.MM.V_<category>_merged.md5
    _Logs/                        # Log and audit files
    _Documentation/               # NIST documentation PDFs
        """,
    )

    parser.add_argument(
        "-o",
        "--output",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Output directory (default: {DEFAULT_OUTPUT_DIR})",
    )

    parser.add_argument(
        "-c",
        "--categories",
        nargs="+",
        choices=list(CATEGORIES.keys()),
        default=list(CATEGORIES.keys()),
        help="Categories to download (default: all)",
    )

    parser.add_argument(
        "--full",
        action="store_true",
        help="Download FULL versions (complete datasets)",
    )

    parser.add_argument(
        "--delta",
        action="store_true",
        help="Download DELTA versions (incremental updates)",
    )

    parser.add_argument(
        "--minimal",
        action="store_true",
        help="Download minimal database versions (smaller files)",
    )

    parser.add_argument(
        "--full-version",
        help="Specific FULL version to download (e.g., 2025.03.1)",
    )

    parser.add_argument(
        "--delta-version",
        help="Specific DELTA version to download (e.g., 2025.12.1). Overrides --all-deltas.",
    )

    parser.add_argument(
        "--all-deltas",
        action="store_true",
        help="Download ALL delta versions for the full version. Auto-detects latest full if --full-version not specified.",
    )

    parser.add_argument(
        "--latest-delta-only",
        action="store_true",
        help="Download only the latest delta version (use with --full --delta)",
    )

    parser.add_argument(
        "-l",
        "--list",
        action="store_true",
        help="List available downloads without downloading",
    )

    parser.add_argument(
        "--inventory",
        action="store_true",
        help="List all hash sets currently on disk in the output directory",
    )

    parser.add_argument(
        "--merge",
        action="store_true",
        help="Merge downloaded full + delta versions into consolidated databases",
    )

    parser.add_argument(
        "--export",
        action="store_true",
        help="Export SHA256, SHA1, MD5 hashes from merged databases to text files",
    )

    parser.add_argument(
        "--hash-types",
        nargs="+",
        choices=NSRLExporter.ALL_HASH_TYPE_KEYS,
        default=NSRLExporter.ALL_HASH_TYPE_KEYS,
        help="Hash types to export (default: all). Use with --export or --complete",
    )

    parser.add_argument(
        "--complete",
        action="store_true",
        help="Complete workflow: download full + all deltas, merge, and export for all categories",
    )

    parser.add_argument(
        "--no-docs",
        action="store_true",
        help="Skip downloading documentation files",
    )

    parser.add_argument(
        "--no-verify",
        action="store_true",
        help="Skip SHA1 verification of downloads",
    )

    parser.add_argument(
        "--no-ssl-verify",
        action="store_true",
        help="Disable SSL certificate verification (use with caution, for corporate proxies)",
    )

    parser.add_argument(
        "--retry",
        type=int,
        default=DEFAULT_RETRY_COUNT,
        metavar="N",
        help=f"Number of retry attempts for failed downloads (default: {DEFAULT_RETRY_COUNT})",
    )

    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose console output (show debug messages)",
    )

    return parser.parse_args()


def list_available_downloads(
    session_manager: SessionManager,
    logger: logging.Logger,
) -> None:
    """
    List all available downloads and their sizes.

    Args:
        session_manager: HTTP session manager
        logger: Logger instance
    """
    session = session_manager.get_session()
    versions = scrape_versions(session, logger=logger)

    logger.info("")
    logger.info("=" * 70)
    logger.info("AVAILABLE DOWNLOADS")
    logger.info("=" * 70)

    # Show Full versions
    logger.info("")
    logger.info("[FULL VERSIONS] - Complete datasets")
    logger.info("-" * 50)
    if versions["full_versions"]:
        for version in versions["full_versions"][:5]:
            logger.info(f"\n  Version {version}:")
            for category in CATEGORIES.keys():
                url = build_download_url(version, category, is_delta=False, is_minimal=False)
                size = get_file_size(url, session)
                if size:
                    logger.info(f"    {category.capitalize():10} : {format_size(size)}")
    else:
        logger.info("  No full versions found")

    # Show Delta versions
    logger.info("")
    logger.info("")
    logger.info("[DELTA VERSIONS] - Incremental updates")
    logger.info("-" * 50)
    if versions["delta_versions"]:
        for version in versions["delta_versions"][:5]:
            logger.info(f"\n  Version {version}:")
            for category in CATEGORIES.keys():
                url = build_download_url(version, category, is_delta=True, is_minimal=False)
                size = get_file_size(url, session)
                if size:
                    logger.info(f"    {category.capitalize():10} : {format_size(size)}")
    else:
        logger.info("  No delta versions found")


def run_download_mode(
    args: argparse.Namespace,
    session_manager: SessionManager,
    logger: logging.Logger,
    log_file: str,
    output_dir: str,
) -> int:
    """
    Execute download mode.

    Args:
        args: Parsed command line arguments
        session_manager: HTTP session manager
        logger: Logger instance
        log_file: Path to log file
        output_dir: Output directory

    Returns:
        Exit code (0 for success, 1 for failure)
    """
    session = session_manager.get_session()

    # Get all versions
    try:
        versions = scrape_versions(session, logger=logger)
        latest_full = versions["full_versions"][0] if versions["full_versions"] else None
        latest_delta = versions["delta_versions"][0] if versions["delta_versions"] else None
        logger.info(f"  Latest FULL version:  {latest_full or 'Not found'}")
        logger.info(f"  Latest DELTA version: {latest_delta or 'Not found'}")
    except Exception as e:
        logger.error(f"Failed to get versions: {e}")
        return 1

    # Determine full version (for reference, even if not downloading it)
    full_version = args.full_version if args.full_version else latest_full

    # Determine delta versions to download
    delta_versions: list[str] = []
    if args.delta:
        if args.delta_version:
            # User specified a specific delta version
            delta_versions = [args.delta_version]
            logger.info(f"  Using specified delta version: {args.delta_version}")
        elif args.latest_delta_only:
            # User wants only the latest delta
            if latest_delta:
                delta_versions = [latest_delta]
                logger.info(f"  Using latest delta only: {latest_delta}")
        elif args.all_deltas or args.full:
            # --all-deltas OR --full --delta: download all deltas for the full version
            # Auto-detect full version if not specified
            reference_full = full_version
            if not reference_full:
                logger.error("No full version available to determine applicable deltas")
            else:
                delta_versions = get_deltas_for_full_version(
                    reference_full, versions["delta_versions"]
                )
                if delta_versions:
                    logger.info(f"  Found {len(delta_versions)} delta(s) for full version {reference_full}:")
                    for dv in delta_versions:
                        logger.info(f"    - {dv}")
                else:
                    logger.info(f"  No deltas available for full version {reference_full}")
        else:
            # --delta alone (no --all-deltas, no --full): just download latest delta
            if latest_delta:
                delta_versions = [latest_delta]
                logger.info(f"  Using latest delta: {latest_delta}")

    # Log configuration
    logger.info(f"Output directory: {output_dir}")
    logger.info(f"Categories: {', '.join(args.categories)}")
    logger.info(f"Database type: {'Minimal' if args.minimal else 'Standard'}")
    logger.info(f"Verification: {'Disabled' if args.no_verify else 'Enabled (SHA1)'}")
    logger.info(f"SSL verification: {'Disabled' if args.no_ssl_verify else 'Enabled'}")
    logger.info(f"Retry attempts: {args.retry}")

    # Create downloader
    downloader = NSRLDownloader(
        session=session,
        logger=logger,
        categories=args.categories,
        minimal=args.minimal,
        skip_verification=args.no_verify,
        max_retries=args.retry,
    )

    # Determine what to download
    download_full = full_version if args.full else None

    if args.full and not full_version:
        logger.error("No full version available or specified")
        download_full = None

    if args.delta and not delta_versions:
        logger.error("No delta version available or specified")

    # Download
    results = downloader.download_all(
        output_dir=output_dir,
        full_version=download_full,
        delta_versions=delta_versions,
        include_docs=not args.no_docs,
    )

    # Generate summary
    log_section(logger, "DOWNLOAD SUMMARY")

    full_results = [r for r in results if not r["is_delta"]]
    delta_results = [r for r in results if r["is_delta"]]

    if full_results:
        successful = sum(1 for r in full_results if r["success"])
        verified = sum(1 for r in full_results if r["verified"] is True)
        total = len(full_results)
        retries = sum(r.get("retry_count", 0) for r in full_results)
        logger.info(
            f"FULL downloads:  {successful}/{total} successful, "
            f"{verified} verified, {retries} retries"
        )

    if delta_results:
        successful = sum(1 for r in delta_results if r["success"])
        verified = sum(1 for r in delta_results if r["verified"] is True)
        total = len(delta_results)
        retries = sum(r.get("retry_count", 0) for r in delta_results)
        logger.info(
            f"DELTA downloads: {successful}/{total} successful, "
            f"{verified} verified, {retries} retries"
        )

    # Print downloaded files (this session only)
    print_downloaded_files(results, logger)

    # Generate audit report
    report_file = generate_audit_report(results, output_dir, log_file, logger)

    # Final status
    failed = [r for r in results if not r["success"]]
    verification_failed = [r for r in results if r["verified"] is False]

    if verification_failed:
        logger.error("")
        logger.error("VERIFICATION FAILURES:")
        for r in verification_failed:
            logger.error(f"  - {r['category']} ({'DELTA' if r['is_delta'] else 'FULL'})")
        logger.error("These files may be corrupted - consider re-downloading")

    if failed:
        logger.error("")
        logger.error("FAILED DOWNLOADS:")
        for r in failed:
            logger.error(
                f"  - {r['category']} ({'DELTA' if r['is_delta'] else 'FULL'}): {r['error']}"
            )
        return 1

    logger.info("")
    logger.info(f"Log file: {log_file}")
    logger.info(f"Audit report: {report_file}")
    logger.info("")
    logger.info("Done!")

    return 0


def run_merge_mode(
    args: argparse.Namespace,
    logger: logging.Logger,
    output_dir: str,
) -> int:
    """
    Execute merge mode.

    Args:
        args: Parsed command line arguments
        logger: Logger instance
        output_dir: Output directory

    Returns:
        Exit code (0 for success, 1 for failure)
    """
    log_section(logger, "MERGE MODE")

    merger = NSRLMerger(logger)
    result = merger.merge_latest(
        base_dir=output_dir,
        categories=args.categories,
        output_subdir="Merged",
    )

    # Summary
    log_section(logger, "MERGE SUMMARY")

    if result.merged_databases:
        logger.info(f"Successfully merged {len(result.merged_databases)} database(s):")
        for db_info in result.merged_databases:
            logger.info(f"  - {db_info['category'].capitalize()}: {db_info['output_path']}")
            logger.info(f"    Hashes: {db_info['hash_count']:,}")
    else:
        logger.warning("No databases were merged")

    if result.errors:
        logger.error("")
        logger.error("MERGE ERRORS:")
        for error in result.errors:
            logger.error(f"  - {error}")
        return 1

    logger.info("")
    logger.info("Merge complete!")

    return 0


def run_export_mode(
    args: argparse.Namespace,
    logger: logging.Logger,
    output_dir: str,
) -> int:
    """
    Execute export mode.

    Args:
        args: Parsed command line arguments
        logger: Logger instance
        output_dir: Output directory

    Returns:
        Exit code (0 for success, 1 for failure)
    """
    log_section(logger, "EXPORT MODE")

    exporter = NSRLExporter(logger)

    # Determine which hash types to export
    hash_types = args.hash_types
    if hash_types != NSRLExporter.ALL_HASH_TYPE_KEYS:
        logger.info(f"Hash types: {', '.join(h.upper() for h in hash_types)}")

    # Scan for merged databases
    databases = exporter.scan_merged_databases(output_dir)

    if not databases:
        logger.warning("No merged databases found in output directory")
        logger.info("Run --merge first to create merged databases")
        return 1

    logger.info(f"Found {len(databases)} merged database(s):")
    for db in databases:
        logger.info(f"  - {db['filename']} ({format_size(db['size'])}, {db['hash_count']:,} hashes)")

    logger.info("")

    # Filter by categories if specified
    if args.categories != list(CATEGORIES.keys()):
        filtered_dbs = []
        for db in databases:
            for cat in args.categories:
                if f"_{cat}_" in db["filename"].lower():
                    filtered_dbs.append(db)
                    break
        databases = filtered_dbs
        logger.info(f"Filtered to {len(databases)} database(s) matching categories: {', '.join(args.categories)}")

    if not databases:
        logger.warning("No databases match the specified categories")
        return 1

    # Export each database
    all_success = True
    total_exports = 0

    for db in databases:
        log_section(logger, f"Exporting: {db['filename']}")
        # Export to the same subfolder as the database
        export_dir = db.get("subdir", os.path.dirname(db["path"]))
        summary = exporter.export_hashes(db["path"], export_dir, hash_types=hash_types)

        if summary.success:
            total_exports += summary.total_files
            for export in summary.exports:
                if export["success"]:
                    logger.info(f"  Created: {os.path.basename(export['output_file'])}")
        else:
            all_success = False
            for export in summary.exports:
                if not export["success"]:
                    logger.error(f"  Failed: {export['hash_type']} - {export['error']}")

    # Summary
    log_section(logger, "EXPORT SUMMARY")
    logger.info(f"Databases processed: {len(databases)}")
    logger.info(f"Export files created: {total_exports}")
    logger.info("")

    if all_success:
        logger.info("Export complete!")
        return 0
    else:
        logger.error("Some exports failed - see errors above")
        return 1


def run_complete_mode(
    args: argparse.Namespace,
    session_manager: SessionManager,
    logger: logging.Logger,
    log_file: str,
    output_dir: str,
) -> int:
    """
    Execute complete workflow: download + merge + export.

    Args:
        args: Parsed command line arguments
        session_manager: HTTP session manager
        logger: Logger instance
        log_file: Path to log file
        output_dir: Output directory

    Returns:
        Exit code (0 for success, 1 for failure)
    """
    log_section(logger, "COMPLETE WORKFLOW")
    logger.info("This will download, merge, and export hash sets for all categories.")
    logger.info(f"Categories: {', '.join(args.categories)}")
    logger.info("")

    # Step 1: Download full + all deltas
    log_section(logger, "STEP 1: DOWNLOAD")

    session = session_manager.get_session()

    # Get versions
    try:
        versions = scrape_versions(session, logger=logger)
        latest_full = versions["full_versions"][0] if versions["full_versions"] else None
        logger.info(f"  Latest FULL version: {latest_full or 'Not found'}")
    except Exception as e:
        logger.error(f"Failed to get versions: {e}")
        return 1

    if not latest_full:
        logger.error("No full version available")
        return 1

    # Get all deltas for this full version
    delta_versions = get_deltas_for_full_version(latest_full, versions["delta_versions"])
    if delta_versions:
        logger.info(f"  Delta versions to download: {', '.join(delta_versions)}")
    else:
        logger.info("  No delta versions available")

    # Create downloader
    downloader = NSRLDownloader(
        session=session,
        logger=logger,
        categories=args.categories,
        minimal=args.minimal,
        skip_verification=args.no_verify,
        max_retries=args.retry,
    )

    # Download
    results = downloader.download_all(
        output_dir=output_dir,
        full_version=latest_full,
        delta_versions=delta_versions,
        include_docs=not args.no_docs,
    )

    # Check download results
    failed_downloads = [r for r in results if not r["success"]]
    if failed_downloads:
        logger.error(f"  {len(failed_downloads)} download(s) failed")
        for r in failed_downloads:
            logger.error(f"    - {r['category']}: {r['error']}")
        return 1

    successful_downloads = len([r for r in results if r["success"]])
    logger.info(f"  Downloaded {successful_downloads} file(s) successfully")
    logger.info("")

    # Step 2: Merge
    log_section(logger, "STEP 2: MERGE")

    merger = NSRLMerger(logger)
    merge_result = merger.merge_latest(
        base_dir=output_dir,
        categories=args.categories,
        output_subdir="Merged",
    )

    if not merge_result.success or not merge_result.merged_databases:
        logger.error("  Merge failed")
        if merge_result.errors:
            for error in merge_result.errors:
                logger.error(f"    - {error}")
        return 1

    logger.info(f"  Merged {len(merge_result.merged_databases)} database(s)")
    for db_info in merge_result.merged_databases:
        logger.info(f"    - {db_info['category'].capitalize()}: {db_info['hash_count']:,} hashes")
    logger.info("")

    # Step 3: Export
    log_section(logger, "STEP 3: EXPORT")

    exporter = NSRLExporter(logger)
    databases = exporter.scan_merged_databases(output_dir)

    if not databases:
        logger.error("  No merged databases found to export")
        return 1

    # Filter by categories
    if args.categories != list(CATEGORIES.keys()):
        databases = [
            db for db in databases
            if any(f"_{cat}_" in db["filename"].lower() for cat in args.categories)
        ]

    all_exports_success = True
    total_exports = 0

    for db in databases:
        export_dir = db.get("subdir", os.path.dirname(db["path"]))
        summary = exporter.export_hashes(db["path"], export_dir, hash_types=args.hash_types)

        if summary.success:
            total_exports += summary.total_files
            logger.info(f"  Exported {db['filename']}: {summary.total_files} files")
        else:
            all_exports_success = False
            logger.error(f"  Failed to export {db['filename']}")

    logger.info("")

    # Final summary
    log_section(logger, "COMPLETE WORKFLOW SUMMARY")
    logger.info(f"Downloads:  {successful_downloads} file(s)")
    logger.info(f"Merged:     {len(merge_result.merged_databases)} database(s)")
    logger.info(f"Exported:   {total_exports} hash file(s)")
    logger.info(f"Categories: {', '.join(args.categories)}")
    logger.info(f"Hash types: {', '.join(h.upper() for h in args.hash_types)}")
    logger.info(f"Output:     {output_dir}")
    logger.info("")

    if all_exports_success:
        logger.info("Complete workflow finished successfully!")
        return 0
    else:
        logger.error("Some exports failed - see errors above")
        return 1


def main() -> None:
    """Main entry point for CLI."""
    args = parse_arguments()

    # Create base output directory and setup logging FIRST (always)
    output_dir = os.path.abspath(args.output)
    os.makedirs(output_dir, exist_ok=True)

    log_level = logging.DEBUG if args.verbose else logging.INFO
    logger, log_file = setup_logging(output_dir, log_level)

    # Log configuration
    logger.debug(f"Arguments: {vars(args)}")

    # Handle SSL verification
    verify_ssl = not args.no_ssl_verify
    if args.no_ssl_verify:
        # Suppress InsecureRequestWarning when SSL verification is disabled
        import urllib3
        urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
        logger.warning("SSL certificate verification is DISABLED")

    # Create session manager
    session_manager = SessionManager(verify_ssl=verify_ssl)

    try:
        # List mode (available downloads from NIST)
        if args.list:
            logger.info("=" * 60)
            logger.info("NIST-NSRL Hash Set Downloader")
            logger.info("=" * 60)
            list_available_downloads(session_manager, logger)
            logger.info("")
            logger.info(f"Log file: {log_file}")
            sys.exit(0)

        # Inventory mode (local files on disk)
        if args.inventory:
            display_inventory(output_dir, logger)
            logger.info(f"Log file: {log_file}")
            sys.exit(0)

        # Merge mode
        if args.merge:
            logger.info("=" * 60)
            logger.info("NIST-NSRL Hash Set Merger")
            logger.info("=" * 60)
            exit_code = run_merge_mode(args, logger, output_dir)
            logger.info(f"Log file: {log_file}")
            sys.exit(exit_code)

        # Export mode
        if args.export:
            logger.info("=" * 60)
            logger.info("NIST-NSRL Hash Exporter")
            logger.info("=" * 60)
            exit_code = run_export_mode(args, logger, output_dir)
            logger.info(f"Log file: {log_file}")
            sys.exit(exit_code)

        # Complete workflow mode (download + merge + export)
        if args.complete:
            logger.info("=" * 60)
            logger.info("NIST-NSRL Complete Workflow")
            logger.info("=" * 60)
            exit_code = run_complete_mode(args, session_manager, logger, log_file, output_dir)
            logger.info(f"Log file: {log_file}")
            sys.exit(exit_code)

        # Validate arguments for download mode
        if not args.full and not args.delta:
            logger.error("No mode specified. Use one of:")
            logger.info("  --complete        : Complete workflow (download + merge + export)")
            logger.info("  --full / --delta  : Download hash sets")
            logger.info("  --merge           : Merge downloaded hash sets")
            logger.info("  --export          : Export hashes to text files")
            logger.info("  --list            : List available downloads")
            logger.info("  --inventory       : List local hash sets")
            logger.info("Use --help for detailed usage information")
            sys.exit(1)

        # Run download mode
        exit_code = run_download_mode(args, session_manager, logger, log_file, output_dir)
        sys.exit(exit_code)

    finally:
        session_manager.close()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nDownload interrupted by user")
        sys.exit(130)
