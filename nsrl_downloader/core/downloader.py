"""
Main download orchestration for NSRL Downloader.
"""

from __future__ import annotations

import logging
import os
import re
import sys
import tempfile
import time
from datetime import datetime

import requests

from nsrl_downloader.config import (
    CATEGORIES,
    DEFAULT_CHUNK_SIZE,
    DEFAULT_CONNECT_TIMEOUT,
    DEFAULT_READ_TIMEOUT,
    DEFAULT_RETRY_COUNT,
    DEFAULT_RETRY_DELAY,
    RDSV3_DOCS,
    RDSV3_DOCS_BASE_URL,
    S3_BASE_URL,
    SUPPORT_FILES,
)
from nsrl_downloader.core.discovery import build_download_url, get_file_size
from nsrl_downloader.core.verification import fetch_sha_hash, verify_file
from nsrl_downloader.http.retry import with_retry
from nsrl_downloader.reporting.logger import log_subsection
from nsrl_downloader.types import DownloadResult, create_empty_result
from nsrl_downloader.utils.formatting import format_size


class NSRLDownloader:
    """
    Orchestrates NSRL hash set downloads with verification.

    Example usage:
        with SessionManager() as session:
            downloader = NSRLDownloader(session, logger, options)
            results = downloader.download_all(output_dir, full_version, delta_version)
    """

    def __init__(
        self,
        session: requests.Session,
        logger: logging.Logger,
        categories: list[str] | None = None,
        minimal: bool = False,
        skip_verification: bool = False,
        max_retries: int = DEFAULT_RETRY_COUNT,
    ) -> None:
        """
        Initialize the downloader.

        Args:
            session: HTTP session to use
            logger: Logger instance
            categories: Categories to download (default: all)
            minimal: Download minimal database versions
            skip_verification: Skip SHA1 verification
            max_retries: Maximum retry attempts
        """
        self._session = session
        self._logger = logger
        self._categories = categories or list(CATEGORIES.keys())
        self._minimal = minimal
        self._skip_verification = skip_verification
        self._max_retries = max_retries

    def download_file(
        self,
        url: str,
        dest_path: str,
        chunk_size: int = DEFAULT_CHUNK_SIZE,
    ) -> tuple[bool, int, float, int]:
        """
        Download a file with progress indication and retry logic.

        Args:
            url: URL to download
            dest_path: Destination file path
            chunk_size: Download chunk size in bytes

        Returns:
            Tuple of (success, bytes_downloaded, duration_seconds, retries_used)
        """
        filename = os.path.basename(dest_path)
        start_time = datetime.now()

        self._logger.debug(f"Starting download: {url}")
        self._logger.debug(f"Destination: {dest_path}")

        # Create parent directories if needed
        dest_dir = os.path.dirname(dest_path)
        os.makedirs(dest_dir, exist_ok=True)

        last_exception: Exception | None = None
        retries_used = 0

        for attempt in range(self._max_retries + 1):
            temp_fd: int | None = None
            temp_path: str | None = None

            try:
                response = self._session.get(
                    url,
                    stream=True,
                    timeout=(DEFAULT_CONNECT_TIMEOUT, DEFAULT_READ_TIMEOUT),
                )
                response.raise_for_status()

                total_size = int(response.headers.get("content-length", 0))
                downloaded = 0

                # Create temp file in same directory for atomic rename
                temp_fd, temp_path = tempfile.mkstemp(dir=dest_dir, prefix=".download_")

                with os.fdopen(temp_fd, "wb") as f:
                    temp_fd = None  # fd is now owned by the file object
                    for chunk in response.iter_content(chunk_size=chunk_size):
                        if chunk:
                            f.write(chunk)
                            downloaded += len(chunk)

                            # Progress indication (console only, only if TTY)
                            if total_size > 0 and sys.stdout.isatty():
                                percent = (downloaded / total_size) * 100
                                bar_length = 30
                                filled = int(bar_length * downloaded / total_size)
                                bar = "█" * filled + "░" * (bar_length - filled)
                                size_info = f"{format_size(downloaded)}/{format_size(total_size)}"
                                retry_info = f" (retry {attempt})" if attempt > 0 else ""
                                line = f"  [{bar}] {percent:5.1f}% {size_info}{retry_info}"
                                print(f"\r{line:<79}", end="", flush=True)

                if sys.stdout.isatty():
                    print()  # New line after progress bar

                # Atomic rename on success
                os.replace(temp_path, dest_path)
                temp_path = None  # Prevent cleanup since rename succeeded

                duration = (datetime.now() - start_time).total_seconds()
                speed = downloaded / duration if duration > 0 else 0

                self._logger.debug(
                    f"Download completed: {format_size(downloaded)} in "
                    f"{duration:.1f}s ({format_size(speed)}/s)"
                )

                return True, downloaded, duration, retries_used

            except (
                requests.exceptions.ConnectionError,
                requests.exceptions.Timeout,
                requests.exceptions.ChunkedEncodingError,
            ) as e:
                last_exception = e
                retries_used = attempt + 1
                if attempt < self._max_retries:
                    wait_time = DEFAULT_RETRY_DELAY * (2 ** attempt)
                    if sys.stdout.isatty():
                        print()  # New line if progress bar was showing
                    self._logger.warning(f"  Download attempt {attempt + 1} failed: {e}")
                    self._logger.warning(f"  Retrying in {wait_time:.1f}s...")
                    time.sleep(wait_time)

            except requests.RequestException as e:
                self._logger.error(f"Download failed for {filename}: {e}")
                return False, 0, 0, retries_used

            finally:
                # Clean up temp file on failure
                if temp_fd is not None:
                    os.close(temp_fd)
                if temp_path is not None and os.path.exists(temp_path):
                    try:
                        os.unlink(temp_path)
                    except OSError:
                        pass

        # All retries exhausted
        self._logger.error(
            f"Download failed for {filename} after {self._max_retries + 1} attempts: "
            f"{last_exception}"
        )
        return False, 0, 0, retries_used

    def download_hash_set(
        self,
        version: str,
        category: str,
        output_dir: str,
        is_delta: bool = True,
    ) -> DownloadResult:
        """
        Download a single hash set with verification.

        Args:
            version: RDS version
            category: Category (modern, legacy, android, ios)
            output_dir: Output directory for this specific download
            is_delta: True for delta version

        Returns:
            Dict with download result details
        """
        result = create_empty_result(category, version, is_delta, self._minimal)

        url = build_download_url(version, category, is_delta, self._minimal)
        result["url"] = url

        # Create category folder
        category_dir = os.path.join(output_dir, category.capitalize())
        filename = os.path.basename(url)
        dest_path = os.path.join(category_dir, filename)
        result["filepath"] = dest_path

        log_subsection(self._logger, f"{CATEGORIES[category]}")
        self._logger.debug(f"URL: {url}")
        self._logger.debug(f"Destination: {dest_path}")

        # Check for local .sha file first, fetch from server if missing
        sha_file_path = dest_path + ".sha"
        expected_sha1 = self._get_or_fetch_sha(sha_file_path, url)
        result["sha_url"] = url + ".sha"
        result["expected_sha1"] = expected_sha1

        # Check if file exists at URL
        remote_size = get_file_size(url, self._session)
        if remote_size is None or remote_size == 0:
            self._logger.warning(f"[SKIP] {filename} - Not available on server")
            result["error"] = "File not available on server"
            return result

        result["file_size"] = remote_size
        self._logger.debug(f"Remote file size: {format_size(remote_size)}")

        # Check if already downloaded and verified
        if os.path.exists(dest_path):
            local_size = os.path.getsize(dest_path)
            if local_size == remote_size:
                self._logger.info(f"File exists locally: {filename} ({format_size(local_size)})")

                # Verify existing file if we have SHA
                if expected_sha1 and not self._skip_verification:
                    verified, actual_sha1, msg = verify_file(
                        dest_path, expected_sha1, self._logger
                    )
                    result["actual_sha1"] = actual_sha1
                    result["verified"] = verified
                    if verified:
                        self._logger.info("[SKIP] Already downloaded and verified")
                        result["success"] = True
                        return result
                    else:
                        self._logger.warning("Existing file failed verification - re-downloading")
                else:
                    self._logger.info("[SKIP] Already exists (size matches)")
                    result["success"] = True
                    result["verified"] = None  # Not verified
                    return result

        # Download the file
        self._logger.info(f"Downloading: {filename} ({format_size(remote_size)})")
        success, downloaded, duration, retries = self.download_file(url, dest_path)
        result["download_duration"] = duration
        result["retry_count"] = retries

        if not success:
            result["error"] = "Download failed"
            return result

        self._logger.info(f"Download completed: {format_size(downloaded)}")
        if retries > 0:
            self._logger.info(f"  (completed after {retries} retries)")

        # Verify download
        if expected_sha1 and not self._skip_verification:
            verified, actual_sha1, msg = verify_file(dest_path, expected_sha1, self._logger)
            result["actual_sha1"] = actual_sha1
            result["verified"] = verified

            if not verified:
                result["error"] = msg
                self._logger.error("Verification failed - file may be corrupted")
                return result
        else:
            if self._skip_verification:
                self._logger.info("  [SKIP] Verification skipped by user request")
            else:
                self._logger.warning("  [SKIP] No SHA file available for verification")
            result["verified"] = None

        result["success"] = True
        return result

    def _save_sha_file(self, zip_path: str, sha1_hash: str) -> None:
        """
        Save SHA1 hash to a .sha file alongside the ZIP for inventory reference.

        Args:
            zip_path: Path to the ZIP file
            sha1_hash: SHA1 hash value to save
        """
        sha_file = zip_path + ".sha"
        try:
            filename = os.path.basename(zip_path)
            # Use standard SHA file format: "hash  filename"
            with open(sha_file, "w", encoding="utf-8") as f:
                f.write(f"{sha1_hash}  {filename}\n")
            self._logger.debug(f"Saved SHA1 hash to: {sha_file}")
        except Exception as e:
            self._logger.debug(f"Could not save SHA file: {e}")

    def _get_or_fetch_sha(self, sha_file_path: str, zip_url: str) -> str | None:
        """
        Get SHA1 hash from local .sha file, or fetch from server if missing.

        Args:
            sha_file_path: Path to the local .sha file
            zip_url: URL of the ZIP file (to construct .sha URL)

        Returns:
            SHA1 hash string or None if not available
        """
        # Check for existing local .sha file
        if os.path.exists(sha_file_path):
            try:
                with open(sha_file_path, "r", encoding="utf-8") as f:
                    content = f.read().strip()
                    # SHA file format: "hash  filename" or just "hash"
                    sha_match = re.search(r"([a-fA-F0-9]{40})", content)
                    if sha_match:
                        sha1_hash = sha_match.group(1).lower()
                        self._logger.debug(f"Using cached SHA1 from: {sha_file_path}")
                        return sha1_hash
            except Exception as e:
                self._logger.debug(f"Could not read local SHA file: {e}")

        # Fetch from server
        expected_sha1, _ = fetch_sha_hash(
            zip_url, self._session, self._max_retries, self._logger
        )

        # Save to local file if we got a hash (create directory if needed)
        if expected_sha1:
            sha_dir = os.path.dirname(sha_file_path)
            if sha_dir:
                os.makedirs(sha_dir, exist_ok=True)
            try:
                filename = os.path.basename(sha_file_path).replace(".sha", "")
                with open(sha_file_path, "w", encoding="utf-8") as f:
                    f.write(f"{expected_sha1}  {filename}\n")
                self._logger.debug(f"Cached SHA1 hash to: {sha_file_path}")
            except Exception as e:
                self._logger.debug(f"Could not cache SHA file: {e}")

        return expected_sha1

    def download_support_files(
        self,
        version: str,
        output_dir: str,
    ) -> None:
        """
        Download README, hash_counts, and other support files.

        Args:
            version: RDS version
            output_dir: Output directory
        """
        base_url = f"{S3_BASE_URL}rds_{version}/"

        docs_dir = os.path.join(output_dir, "_Documentation")
        os.makedirs(docs_dir, exist_ok=True)

        log_subsection(self._logger, "Documentation Files")

        for filename in SUPPORT_FILES:
            url = base_url + filename
            dest_path = os.path.join(docs_dir, filename)

            try:
                response = with_retry(
                    self._session.get,
                    url,
                    timeout=30,
                    max_retries=self._max_retries,
                    logger=self._logger,
                )
                if response.status_code == 200:
                    with open(dest_path, "wb") as f:
                        f.write(response.content)
                    self._logger.info(f"  Downloaded: {filename} ({len(response.content)} bytes)")
                else:
                    self._logger.debug(
                        f"  [SKIP] {filename} - Not available (HTTP {response.status_code})"
                    )
            except requests.RequestException as e:
                self._logger.warning(f"  Error downloading {filename}: {e}")

    def download_rdsv3_docs(self, output_dir: str) -> None:
        """
        Download RDSv3 documentation PDFs to the root _Documentation folder.

        These are version-independent documentation files from NIST.

        Args:
            output_dir: Base output directory
        """
        from nsrl_downloader.reporting.logger import log_section

        docs_dir = os.path.join(output_dir, "_Documentation")
        os.makedirs(docs_dir, exist_ok=True)

        log_section(self._logger, "RDSV3 DOCUMENTATION")
        self._logger.info(f"Output: {docs_dir}")

        for filename in RDSV3_DOCS:
            url = RDSV3_DOCS_BASE_URL + filename
            dest_path = os.path.join(docs_dir, filename)

            # Skip if already exists
            if os.path.exists(dest_path):
                file_size = os.path.getsize(dest_path)
                self._logger.info(f"  [SKIP] {filename} - Already exists ({file_size} bytes)")
                continue

            try:
                self._logger.info(f"  Downloading: {filename}")
                response = with_retry(
                    self._session.get,
                    url,
                    timeout=60,
                    max_retries=self._max_retries,
                    logger=self._logger,
                )
                if response.status_code == 200:
                    with open(dest_path, "wb") as f:
                        f.write(response.content)
                    self._logger.info(f"  Downloaded: {filename} ({len(response.content)} bytes)")
                else:
                    self._logger.warning(
                        f"  [SKIP] {filename} - Not available (HTTP {response.status_code})"
                    )
            except requests.RequestException as e:
                self._logger.warning(f"  Error downloading {filename}: {e}")

    def _log_download_plan(
        self,
        output_dir: str,
        full_version: str | None,
        delta_versions: list[str],
        include_docs: bool,
    ) -> None:
        """
        Log a summary of planned downloads before starting.

        Args:
            output_dir: Base output directory
            full_version: Full version to download (None to skip)
            delta_versions: List of delta versions to download
            include_docs: Whether to download documentation files
        """
        from nsrl_downloader.reporting.logger import log_section

        log_section(self._logger, "DOWNLOAD PLAN")

        planned_downloads: list[tuple[str, str, str, str]] = []  # (type, category, filename, url)
        total_size = 0

        # Plan FULL version downloads
        if full_version:
            self._logger.info(f"FULL version: {full_version}")
            for category in self._categories:
                url = build_download_url(full_version, category, is_delta=False, is_minimal=self._minimal)
                filename = os.path.basename(url)
                size = get_file_size(url, self._session)
                size_str = f" ({format_size(size)})" if size else ""
                planned_downloads.append(("FULL", category, filename, url))
                if size:
                    total_size += size
                self._logger.info(f"  - {CATEGORIES[category]}: {filename}{size_str}")

        # Plan DELTA version downloads
        if delta_versions:
            self._logger.info(f"DELTA versions ({len(delta_versions)}):")
            for delta_version in delta_versions:
                self._logger.info(f"  Version {delta_version}:")
                for category in self._categories:
                    url = build_download_url(delta_version, category, is_delta=True, is_minimal=self._minimal)
                    filename = os.path.basename(url)
                    size = get_file_size(url, self._session)
                    size_str = f" ({format_size(size)})" if size else ""
                    planned_downloads.append(("DELTA", category, filename, url))
                    if size:
                        total_size += size
                    self._logger.info(f"    - {CATEGORIES[category]}: {filename}{size_str}")

        # Plan documentation files
        if include_docs:
            # Per-version documentation
            version_doc_count = 0
            if full_version:
                version_doc_count += len(SUPPORT_FILES)
            version_doc_count += len(delta_versions) * len(SUPPORT_FILES)

            if version_doc_count > 0:
                self._logger.info(f"Per-version documentation ({version_doc_count} files):")
                for filename in SUPPORT_FILES:
                    self._logger.info(f"  - {filename}")

            # RDSv3 documentation PDFs (root level)
            self._logger.info(f"RDSv3 documentation ({len(RDSV3_DOCS)} PDFs):")
            for filename in RDSV3_DOCS:
                self._logger.info(f"  - {filename}")

        # Summary
        self._logger.info("")
        total_files = len(planned_downloads)
        if include_docs:
            if full_version:
                total_files += len(SUPPORT_FILES)
            total_files += len(delta_versions) * len(SUPPORT_FILES)
            total_files += len(RDSV3_DOCS)  # Root-level RDSv3 documentation
        self._logger.info(f"Total files to download: {total_files}")
        if total_size > 0:
            self._logger.info(f"Estimated total size: {format_size(total_size)} (hash sets only)")
        self._logger.info(f"Output directory: {output_dir}")
        self._logger.info("")

    def download_all(
        self,
        output_dir: str,
        full_version: str | None = None,
        delta_versions: list[str] | None = None,
        include_docs: bool = True,
    ) -> list[DownloadResult]:
        """
        Download all requested hash sets.

        Args:
            output_dir: Base output directory
            full_version: Full version to download (None to skip)
            delta_versions: List of delta versions to download (None or empty to skip)
            include_docs: Whether to download documentation files

        Returns:
            List of download results
        """
        from nsrl_downloader.reporting.logger import log_section

        results: list[DownloadResult] = []
        delta_versions = delta_versions or []

        # Log planned downloads before starting
        self._log_download_plan(output_dir, full_version, delta_versions, include_docs)

        # Download FULL versions
        if full_version:
            log_section(self._logger, f"DOWNLOADING FULL VERSION: {full_version}")

            full_dir = os.path.join(output_dir, "Full", f"RDS_{full_version}")
            os.makedirs(full_dir, exist_ok=True)

            self._logger.info(f"Output: {full_dir}")

            for category in self._categories:
                result = self.download_hash_set(
                    full_version, category, full_dir, is_delta=False
                )
                results.append(result)

            if include_docs:
                self.download_support_files(full_version, full_dir)

        # Download DELTA versions
        for delta_version in delta_versions:
            log_section(self._logger, f"DOWNLOADING DELTA VERSION: {delta_version}")

            delta_dir = os.path.join(output_dir, "Delta", f"RDS_{delta_version}")
            os.makedirs(delta_dir, exist_ok=True)

            self._logger.info(f"Output: {delta_dir}")

            for category in self._categories:
                result = self.download_hash_set(
                    delta_version, category, delta_dir, is_delta=True
                )
                results.append(result)

            if include_docs:
                self.download_support_files(delta_version, delta_dir)

        # Download RDSv3 documentation PDFs to root _Documentation folder
        if include_docs:
            self.download_rdsv3_docs(output_dir)

        return results
