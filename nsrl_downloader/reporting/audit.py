"""
Audit report generation for NSRL Downloader.
"""

from __future__ import annotations

import logging
import os
import re
from datetime import datetime

from nsrl_downloader.types import DownloadResult
from nsrl_downloader.utils.formatting import format_size, parse_version


def scan_available_hash_sets(output_dir: str) -> dict:
    """
    Scan the output directory for all available hash set files.

    Args:
        output_dir: Base output directory

    Returns:
        Dictionary with 'full' and 'delta' keys, each containing
        a list of version dicts with version string and file info.
    """
    inventory: dict = {"full": [], "delta": []}

    # Version pattern: RDS_YYYY.MM.V
    version_pattern = re.compile(r"RDS_(\d{4}\.\d{2}\.\d+)")

    for release_type in ["Full", "Delta"]:
        type_dir = os.path.join(output_dir, release_type)
        if not os.path.isdir(type_dir):
            continue

        versions_found: dict = {}

        # Scan version directories (e.g., RDS_2025.03.1)
        for version_dir_name in os.listdir(type_dir):
            version_dir = os.path.join(type_dir, version_dir_name)
            if not os.path.isdir(version_dir):
                continue

            match = version_pattern.match(version_dir_name)
            if not match:
                continue

            version = match.group(1)
            if version not in versions_found:
                versions_found[version] = []

            # Scan category subdirectories (Modern, Legacy, Android, Ios)
            for category_dir_name in os.listdir(version_dir):
                category_dir = os.path.join(version_dir, category_dir_name)
                if not os.path.isdir(category_dir):
                    continue

                # Skip documentation directories
                if category_dir_name.startswith("_"):
                    continue

                # Find .zip files in category directory
                for filename in os.listdir(category_dir):
                    if filename.endswith(".zip"):
                        file_path = os.path.join(category_dir, filename)
                        file_size = os.path.getsize(file_path)

                        # Look for corresponding .sha file
                        sha_file = file_path + ".sha"
                        expected_sha1 = None
                        if os.path.exists(sha_file):
                            try:
                                with open(sha_file, "r", encoding="utf-8") as sf:
                                    content = sf.read().strip()
                                    # SHA file format: "hash  filename" or just "hash"
                                    sha_match = re.search(r"([a-fA-F0-9]{40})", content)
                                    if sha_match:
                                        expected_sha1 = sha_match.group(1).lower()
                            except Exception:
                                pass  # Ignore read errors

                        versions_found[version].append({
                            "category": category_dir_name,
                            "filename": filename,
                            "path": file_path,
                            "size": file_size,
                            "expected_sha1": expected_sha1,
                        })

        # Sort versions semantically (newest first)
        sorted_versions = sorted(
            versions_found.keys(),
            key=parse_version,
            reverse=True,
        )

        key = "full" if release_type == "Full" else "delta"
        for version in sorted_versions:
            # Sort files within version by category name
            files = sorted(versions_found[version], key=lambda f: f["category"])
            inventory[key].append({
                "version": version,
                "files": files,
            })

    return inventory


def generate_audit_report(
    results: list[DownloadResult],
    output_dir: str,
    log_file: str,
    logger: logging.Logger | None = None,
) -> str:
    """
    Generate a detailed audit report of all downloads.

    Args:
        results: List of download result dicts
        output_dir: Output directory
        log_file: Path to log file
        logger: Optional logger

    Returns:
        Path to generated report file
    """
    report_dir = os.path.join(output_dir, "_Logs")
    os.makedirs(report_dir, exist_ok=True)

    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    report_file = os.path.join(report_dir, f"audit_report_{timestamp}.txt")

    with open(report_file, "w", encoding="utf-8") as f:
        f.write("=" * 80 + "\n")
        f.write("NIST-NSRL DOWNLOAD AUDIT REPORT\n")
        f.write("=" * 80 + "\n\n")

        f.write(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n")
        f.write(f"Log file: {log_file}\n")
        f.write(f"Output directory: {output_dir}\n\n")

        # Summary
        total = len(results)
        successful = sum(1 for r in results if r["success"])
        verified = sum(1 for r in results if r["verified"] is True)
        failed_verification = sum(1 for r in results if r["verified"] is False)
        not_verified = sum(1 for r in results if r["verified"] is None and r["success"])
        total_retries = sum(r.get("retry_count", 0) for r in results)

        f.write("-" * 80 + "\n")
        f.write("SUMMARY\n")
        f.write("-" * 80 + "\n")
        f.write(f"Total downloads attempted: {total}\n")
        f.write(f"Successful: {successful}\n")
        f.write(f"  - Verified (SHA1): {verified}\n")
        f.write(f"  - Not verified: {not_verified}\n")
        f.write(f"Failed: {total - successful}\n")
        f.write(f"Verification failures: {failed_verification}\n")
        f.write(f"Total retries needed: {total_retries}\n\n")

        # Detailed results
        f.write("-" * 80 + "\n")
        f.write("DETAILED RESULTS\n")
        f.write("-" * 80 + "\n\n")

        for i, r in enumerate(results, 1):
            mode = "DELTA" if r["is_delta"] else "FULL"
            db_type = "Minimal" if r["is_minimal"] else "Standard"
            status = "SUCCESS" if r["success"] else "FAILED"
            verify_status = {
                True: "VERIFIED",
                False: "FAILED",
                None: "NOT VERIFIED",
            }.get(r["verified"], "N/A")

            f.write(f"[{i}] {r['category'].upper()} - {mode} ({db_type})\n")
            f.write(f"    Status: {status}\n")
            f.write(f"    Verification: {verify_status}\n")
            f.write(f"    Version: {r['version']}\n")
            f.write(f"    URL: {r['url']}\n")

            if r["filepath"]:
                f.write(f"    Local path: {r['filepath']}\n")
            if r["file_size"]:
                f.write(f"    File size: {format_size(r['file_size'])}\n")
            if r["download_duration"]:
                f.write(f"    Download time: {r['download_duration']:.1f} seconds\n")
            if r.get("retry_count", 0) > 0:
                f.write(f"    Retries needed: {r['retry_count']}\n")
            if r["expected_sha1"]:
                f.write(f"    Expected SHA1: {r['expected_sha1']}\n")
            if r["actual_sha1"]:
                f.write(f"    Actual SHA1: {r['actual_sha1']}\n")
            if r["error"]:
                f.write(f"    Error: {r['error']}\n")

            f.write("\n")

        # Full inventory of all available hash sets on disk
        f.write("-" * 80 + "\n")
        f.write("AVAILABLE HASH SETS INVENTORY\n")
        f.write("-" * 80 + "\n")
        f.write("Complete listing of all hash set files on disk:\n\n")

        inventory = scan_available_hash_sets(output_dir)

        if inventory["full"]:
            f.write("FULL VERSIONS:\n")
            for version_info in inventory["full"]:
                f.write(f"\n  Version {version_info['version']}:\n")
                for file_info in version_info["files"]:
                    f.write(f"    {file_info['category']:10} : {file_info['filename']}\n")
                    f.write(f"               Size: {format_size(file_info['size'])}\n")
                    sha_display = file_info.get("expected_sha1") or "(not cached)"
                    f.write(f"               SHA1: {sha_display}\n")
                    f.write(f"               Path: {file_info['path']}\n")
        else:
            f.write("FULL VERSIONS: None found\n")

        f.write("\n")

        if inventory["delta"]:
            f.write("DELTA VERSIONS:\n")
            for version_info in inventory["delta"]:
                f.write(f"\n  Version {version_info['version']}:\n")
                for file_info in version_info["files"]:
                    f.write(f"    {file_info['category']:10} : {file_info['filename']}\n")
                    f.write(f"               Size: {format_size(file_info['size'])}\n")
                    sha_display = file_info.get("expected_sha1") or "(not cached)"
                    f.write(f"               SHA1: {sha_display}\n")
                    f.write(f"               Path: {file_info['path']}\n")
        else:
            f.write("DELTA VERSIONS: None found\n")

        f.write("\n")

        # Summary counts
        total_full_files = sum(len(v["files"]) for v in inventory["full"])
        total_delta_files = sum(len(v["files"]) for v in inventory["delta"])
        total_full_size = sum(
            f["size"] for v in inventory["full"] for f in v["files"]
        )
        total_delta_size = sum(
            f["size"] for v in inventory["delta"] for f in v["files"]
        )

        f.write(f"Inventory Summary:\n")
        f.write(f"  Full versions:  {len(inventory['full'])} version(s), {total_full_files} file(s), {format_size(total_full_size)}\n")
        f.write(f"  Delta versions: {len(inventory['delta'])} version(s), {total_delta_files} file(s), {format_size(total_delta_size)}\n")
        f.write(f"  Total on disk:  {total_full_files + total_delta_files} file(s), {format_size(total_full_size + total_delta_size)}\n")

        f.write("\n")

        # Footer
        f.write("-" * 80 + "\n")
        f.write("END OF REPORT\n")
        f.write("-" * 80 + "\n")

    if logger:
        logger.info(f"Audit report saved: {report_file}")

    return report_file


def print_folder_structure(
    base_dir: str,
    logger: logging.Logger,
) -> None:
    """
    Print the created folder structure.

    Args:
        base_dir: Base directory to print
        logger: Logger instance
    """
    logger.info("")
    logger.info("Folder structure created:")

    for root, dirs, files in os.walk(base_dir):
        level = root.replace(base_dir, "").count(os.sep)
        indent = "  " * level
        folder_name = os.path.basename(root)
        logger.info(f"{indent}{folder_name}/")

        sub_indent = "  " * (level + 1)
        for file in files:
            file_path = os.path.join(root, file)
            size = format_size(os.path.getsize(file_path))
            logger.info(f"{sub_indent}└── {file} ({size})")
