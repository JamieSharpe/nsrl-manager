"""
NSRL Hash Set Merger for RDSv3 SQLite databases.

Scans for downloaded hash sets and merges full + delta versions
into a consolidated database.

Based on NIST NSRL RDSv3 documentation:
- Full versions contain complete SQLite databases
- Delta versions contain SQL files with INSERT/UPDATE/DELETE statements
- Merging applies delta SQL to a copy of the full database

References:
- https://www.nist.gov/itl/ssd/software-quality-group/national-software-reference-library-nsrl/nsrl-download/current-rds
- https://s3.amazonaws.com/rds.nsrl.nist.gov/RDS/RDSv3_Docs/RDSv3.pdf
"""

from __future__ import annotations

import hashlib
import logging
import os
import re
import shutil
import sqlite3
import sys
import zipfile
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict

from nsrl_downloader.config import CATEGORIES, DEFAULT_OUTPUT_DIR
from nsrl_downloader.utils.formatting import format_size, parse_version


class HashSetInfo(TypedDict):
    """Information about a discovered hash set."""

    path: str
    category: str
    version: str
    version_tuple: tuple[int, ...]
    is_delta: bool
    is_minimal: bool
    size: int


@dataclass
class MergeResult:
    """Result of a merge operation."""

    success: bool
    output_path: str | None
    full_version: str | None
    delta_versions: list[str]
    categories_merged: list[str]
    total_hashes: int
    merged_databases: list[dict] | None = None
    errors: list[str] | None = None
    error: str | None = None


class NSRLMerger:
    """
    Merges NSRL RDSv3 hash set databases.

    Scans for downloaded full and delta versions, then creates
    a merged database by applying delta SQL to the full database.

    Example usage:
        merger = NSRLMerger(logger)
        result = merger.merge_latest("./NSRL_HashSets", categories=["modern"])
    """

    # Pattern to match RDS ZIP files
    ZIP_PATTERN = re.compile(
        r"RDS_(\d{4}\.\d{2}\.\d+)_(\w+?)(?:_minimal)?(?:_delta)?\.zip$",
        re.IGNORECASE,
    )

    # Known database file patterns inside ZIPs
    DB_PATTERNS = [
        r".*\.db$",
        r".*\.sqlite$",
        r".*\.sqlite3$",
    ]

    # SQL file patterns for delta updates
    SQL_PATTERNS = [
        r".*_delta\.sql$",
        r".*\.sql$",
    ]

    def __init__(self, logger: logging.Logger) -> None:
        """
        Initialize the merger.

        Args:
            logger: Logger instance for output
        """
        self._logger = logger

    def scan_hash_sets(
        self,
        base_dir: str,
        categories: list[str] | None = None,
    ) -> dict[str, list[HashSetInfo]]:
        """
        Scan directory for downloaded hash set ZIP files.

        Args:
            base_dir: Base directory to scan (e.g., ./NSRL_HashSets)
            categories: Categories to include (default: all)

        Returns:
            Dict mapping category to list of HashSetInfo
        """
        categories = categories or list(CATEGORIES.keys())
        results: dict[str, list[HashSetInfo]] = {cat: [] for cat in categories}

        self._logger.info(f"Scanning for hash sets in: {base_dir}")

        for root, _, files in os.walk(base_dir):
            for filename in files:
                if not filename.lower().endswith(".zip"):
                    continue

                match = self.ZIP_PATTERN.match(filename)
                if not match:
                    continue

                version = match.group(1)
                category = match.group(2).lower()

                if category not in categories:
                    continue

                filepath = os.path.join(root, filename)
                is_delta = "_delta" in filename.lower()
                is_minimal = "_minimal" in filename.lower()

                info: HashSetInfo = {
                    "path": filepath,
                    "category": category,
                    "version": version,
                    "version_tuple": parse_version(version),
                    "is_delta": is_delta,
                    "is_minimal": is_minimal,
                    "size": os.path.getsize(filepath),
                }

                results[category].append(info)
                self._logger.debug(
                    f"  Found: {filename} "
                    f"({'delta' if is_delta else 'full'}, {format_size(info['size'])})"
                )

        # Sort each category by version (newest first)
        for category in results:
            results[category].sort(key=lambda x: x["version_tuple"], reverse=True)

        return results

    def find_latest_versions(
        self,
        hash_sets: dict[str, list[HashSetInfo]],
    ) -> tuple[dict[str, HashSetInfo | None], dict[str, list[HashSetInfo]]]:
        """
        Find the latest full version and applicable delta versions.

        Args:
            hash_sets: Dict from scan_hash_sets()

        Returns:
            Tuple of (latest_full_per_category, deltas_to_apply_per_category)
        """
        latest_full: dict[str, HashSetInfo | None] = {}
        deltas_to_apply: dict[str, list[HashSetInfo]] = {}

        for category, sets in hash_sets.items():
            # Find latest full version
            full_versions = [s for s in sets if not s["is_delta"]]
            delta_versions = [s for s in sets if s["is_delta"]]

            if full_versions:
                latest_full[category] = full_versions[0]  # Already sorted newest first
                full_ver = latest_full[category]["version_tuple"]

                # Find deltas newer than the full version
                deltas_to_apply[category] = [
                    d for d in delta_versions if d["version_tuple"] > full_ver
                ]
                # Sort deltas oldest first for sequential application
                deltas_to_apply[category].sort(key=lambda x: x["version_tuple"])
            else:
                latest_full[category] = None
                deltas_to_apply[category] = []

        return latest_full, deltas_to_apply

    def _extract_database(
        self,
        zip_path: str,
        extract_dir: str,
    ) -> str | None:
        """
        Extract SQLite database from a ZIP file with progress indication.

        Args:
            zip_path: Path to ZIP file
            extract_dir: Directory to extract to

        Returns:
            Path to extracted database file or None
        """
        chunk_size = 1024 * 1024  # 1MB chunks for progress updates

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                for name in zf.namelist():
                    for pattern in self.DB_PATTERNS:
                        if re.match(pattern, name, re.IGNORECASE):
                            # Get file info for progress tracking
                            info = zf.getinfo(name)
                            total_size = info.file_size
                            dest_path = os.path.join(extract_dir, name)

                            # Create destination directory if needed
                            os.makedirs(os.path.dirname(dest_path), exist_ok=True)

                            # Extract with progress
                            extracted = 0
                            with zf.open(name) as src, open(dest_path, "wb") as dst:
                                while True:
                                    chunk = src.read(chunk_size)
                                    if not chunk:
                                        break
                                    dst.write(chunk)
                                    extracted += len(chunk)

                                    # Progress bar (console only, only if TTY)
                                    if total_size > 0 and sys.stdout.isatty():
                                        percent = (extracted / total_size) * 100
                                        bar_length = 30
                                        filled = int(bar_length * extracted / total_size)
                                        bar = "█" * filled + "░" * (bar_length - filled)
                                        size_info = f"{format_size(extracted)}/{format_size(total_size)}"
                                        line = f"  Extracting: [{bar}] {percent:5.1f}% {size_info}"
                                        print(f"\r{line:<79}", end="", flush=True)

                            # New line after progress bar
                            if total_size > 0 and sys.stdout.isatty():
                                print()

                            return dest_path
        except zipfile.BadZipFile as e:
            if sys.stdout.isatty():
                print()  # New line if progress was showing
            self._logger.error(f"Invalid ZIP file {zip_path}: {e}")
        except Exception as e:
            if sys.stdout.isatty():
                print()  # New line if progress was showing
            self._logger.error(f"Error extracting {zip_path}: {e}")

        return None

    def _extract_delta_sql(
        self,
        zip_path: str,
        extract_dir: str,
    ) -> list[str]:
        """
        Extract SQL files from a delta ZIP with progress indication.

        Args:
            zip_path: Path to delta ZIP file
            extract_dir: Directory to extract to

        Returns:
            List of paths to extracted SQL files (ordered for execution)
        """
        sql_files: list[str] = []
        chunk_size = 1024 * 1024  # 1MB chunks for progress updates

        try:
            with zipfile.ZipFile(zip_path, "r") as zf:
                # Calculate total size of SQL files for progress
                sql_entries = [
                    (name, zf.getinfo(name))
                    for name in zf.namelist()
                    if name.lower().endswith(".sql")
                ]
                total_size = sum(info.file_size for _, info in sql_entries)
                extracted_total = 0

                for name, _ in sql_entries:
                    dest_path = os.path.join(extract_dir, name)

                    # Create destination directory if needed
                    dest_dir = os.path.dirname(dest_path)
                    if dest_dir:
                        os.makedirs(dest_dir, exist_ok=True)

                    # Extract with progress
                    with zf.open(name) as src, open(dest_path, "wb") as dst:
                        while True:
                            chunk = src.read(chunk_size)
                            if not chunk:
                                break
                            dst.write(chunk)
                            extracted_total += len(chunk)

                            # Progress bar (console only, only if TTY)
                            if total_size > 0 and sys.stdout.isatty():
                                percent = (extracted_total / total_size) * 100
                                bar_length = 30
                                filled = int(bar_length * extracted_total / total_size)
                                bar = "█" * filled + "░" * (bar_length - filled)
                                size_info = f"{format_size(extracted_total)}/{format_size(total_size)}"
                                line = f"  Extracting SQL: [{bar}] {percent:5.1f}% {size_info}"
                                print(f"\r{line:<79}", end="", flush=True)

                    sql_files.append(dest_path)

                # New line after progress bar
                if total_size > 0 and sys.stdout.isatty():
                    print()

        except Exception as e:
            if sys.stdout.isatty():
                print()  # New line if progress was showing
            self._logger.error(f"Error extracting delta {zip_path}: {e}")

        # Sort: schema files first, then delta files
        sql_files.sort(key=lambda x: (0 if "schema" in x.lower() else 1, x))
        return sql_files

    def _apply_delta_sql(
        self,
        db_path: str,
        sql_files: list[str],
    ) -> bool:
        """
        Apply delta SQL files to a database with progress indication.

        Reads files in batches and filters out built-in transaction commands
        (BEGIN, COMMIT, ROLLBACK) to allow manual transaction control for
        better performance with large files.

        Args:
            db_path: Path to SQLite database
            sql_files: List of SQL file paths to execute

        Returns:
            True if successful
        """
        # Transaction commands to filter out (case-insensitive)
        transaction_commands = {
            "begin",
            "begin transaction",
            "begin deferred",
            "begin immediate",
            "begin exclusive",
            "commit",
            "commit transaction",
            "end",
            "end transaction",
            "rollback",
            "rollback transaction",
        }

        try:
            # Filter out schema files - they define structure, not data changes
            schema_files = [
                f for f in sql_files
                if os.path.basename(f).lower().endswith(".schema.sql")
            ]
            delta_files = [
                f for f in sql_files
                if not os.path.basename(f).lower().endswith(".schema.sql")
            ]

            # Log skipped schema files
            for schema_file in schema_files:
                self._logger.debug(f"  [SKIP] Schema file: {os.path.basename(schema_file)}")
            if schema_files:
                self._logger.info(f"  Skipping {len(schema_files)} schema file(s) (structure already exists)")

            # Calculate total size for progress tracking
            total_size = sum(os.path.getsize(f) for f in delta_files)
            processed_size = 0
            is_tty = sys.stdout.isatty()

            conn = sqlite3.connect(db_path)
            try:
                cursor = conn.cursor()

                # Batch size: commit every N statements for performance
                batch_size = 10000
                statement_count = 0
                skipped_transactions = 0

                # Start our own transaction
                conn.execute("BEGIN TRANSACTION")

                for sql_file in delta_files:
                    file_size = os.path.getsize(sql_file)
                    self._logger.debug(f"  Applying: {os.path.basename(sql_file)}")

                    file_processed = 0
                    statement_buffer = ""

                    with open(sql_file, "r", encoding="utf-8", errors="replace") as f:
                        for line in f:
                            line_len = len(line.encode("utf-8"))
                            file_processed += line_len

                            # Skip empty lines and comments
                            stripped = line.strip()
                            if not stripped or stripped.startswith("--"):
                                continue

                            # Accumulate lines into statement buffer
                            statement_buffer += line

                            # Check if we have a complete statement (ends with ;)
                            if stripped.endswith(";"):
                                # Extract the statement without trailing semicolon
                                stmt = statement_buffer.strip()
                                stmt_lower = stmt.lower().rstrip(";").strip()

                                # Skip transaction commands
                                if stmt_lower in transaction_commands:
                                    skipped_transactions += 1
                                    statement_buffer = ""
                                    continue

                                # Execute the statement
                                try:
                                    cursor.execute(stmt)
                                    statement_count += 1

                                    # Batch commit for performance
                                    if statement_count % batch_size == 0:
                                        conn.commit()
                                        conn.execute("BEGIN TRANSACTION")

                                except sqlite3.Error as e:
                                    # Log but continue on non-fatal errors
                                    self._logger.debug(f"  SQL warning: {e}")

                                statement_buffer = ""

                            # Update progress periodically (every ~1MB)
                            if is_tty and file_processed % (1024 * 1024) < line_len:
                                current_processed = processed_size + file_processed
                                if total_size > 0:
                                    percent = (current_processed / total_size) * 100
                                    bar_length = 30
                                    filled = int(bar_length * current_processed / total_size)
                                    bar = "█" * filled + "░" * (bar_length - filled)
                                    size_info = f"{format_size(current_processed)}/{format_size(total_size)}"
                                    line = f"  Applying SQL: [{bar}] {percent:5.1f}% {size_info}"
                                    print(f"\r{line:<79}", end="", flush=True)

                    # Update total processed after file completes
                    processed_size += file_size

                    # Final progress update for this file
                    if is_tty and total_size > 0:
                        percent = (processed_size / total_size) * 100
                        bar_length = 30
                        filled = int(bar_length * processed_size / total_size)
                        bar = "█" * filled + "░" * (bar_length - filled)
                        size_info = f"{format_size(processed_size)}/{format_size(total_size)}"
                        line = f"  Applying SQL: [{bar}] {percent:5.1f}% {size_info}"
                        print(f"\r{line:<79}", end="", flush=True)

                # New line after progress bar
                if is_tty and total_size > 0:
                    print()

                self._logger.info(f"  Making final commit...")
                # Final commit
                conn.commit()

                self._logger.debug(
                    f"  Applied {statement_count} statements, "
                    f"skipped {skipped_transactions} transaction commands"
                )
                return True

            finally:
                conn.close()

        except sqlite3.Error as e:
            if sys.stdout.isatty():
                print()  # New line if progress was showing
            self._logger.error(f"SQLite error applying delta: {e}")
            return False
        except Exception as e:
            if sys.stdout.isatty():
                print()  # New line if progress was showing
            self._logger.error(f"Error applying delta SQL: {e}")
            return False

    # Pattern to parse hash_counts.txt lines
    _HASH_COUNT_PATTERN = re.compile(
        r"^(.+?)\s*:\s*[Tt]otal of\s+([\d,]+)\s+files",
    )

    # Whitelisted table names for fallback hash counting
    _HASH_TABLE_NAMES = ("FILE", "file", "hashes", "HASHES", "nsrl")

    def _count_hashes(self, db_path: str) -> int:
        """
        Count total hashes in database.

        Args:
            db_path: Path to SQLite database

        Returns:
            Number of rows in FILE table/view
        """
        try:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()
                self._logger.info(f"  Counting hashes in database: {db_path}")

                # Try FILE view first (RDSv3 standard)
                try:
                    cursor.execute("SELECT COUNT(*) FROM FILE")
                    count = cursor.fetchone()[0]
                except sqlite3.OperationalError:
                    # Fallback: try to find any table with hash data
                    cursor.execute(
                        "SELECT name FROM sqlite_master WHERE type='table' OR type='view'"
                    )
                    tables = [row[0] for row in cursor.fetchall()]
                    self._logger.debug(f"  Available tables/views: {tables}")

                    # Try whitelisted table names only
                    count = 0
                    for table in self._HASH_TABLE_NAMES:
                        if table in tables:
                            cursor.execute(f"SELECT COUNT(*) FROM [{table}]")
                            count = cursor.fetchone()[0]
                            break

                return count

        except Exception as e:
            self._logger.warning(f"Error counting hashes: {e}")
            return 0

    def _get_hash_counts_path(self, hash_set_info: HashSetInfo) -> str | None:
        """
        Locate the _Documentation/hash_counts.txt for a hash set version.

        The file lives at the version directory level:
        .../RDS_version/_Documentation/hash_counts.txt

        Args:
            hash_set_info: HashSetInfo for the full or delta version

        Returns:
            Path to hash_counts.txt or None if not found
        """
        # ZIP path is like: .../RDS_version/Category/file.zip
        # Go up two levels to the version directory
        version_dir = os.path.dirname(os.path.dirname(hash_set_info["path"]))
        hash_counts_path = os.path.join(version_dir, "_Documentation", "hash_counts.txt")

        if os.path.isfile(hash_counts_path):
            return hash_counts_path

        self._logger.debug(f"  hash_counts.txt not found at: {hash_counts_path}")
        return None

    def _parse_expected_hash_count(
        self,
        hash_counts_path: str,
        category: str,
        is_minimal: bool,
    ) -> int | None:
        """
        Parse hash_counts.txt and return the expected total for a category.

        Args:
            hash_counts_path: Path to hash_counts.txt
            category: Category name (e.g., "modern", "ios")
            is_minimal: Whether this is a minimal variant

        Returns:
            Expected total file count, or None if not found
        """
        # Build the label to match (e.g., "Modern", "Modern Minimal", "iOS Minimal")
        if is_minimal:
            expected_label = f"{category} minimal"
        else:
            expected_label = category

        try:
            with open(hash_counts_path, "r", encoding="utf-8") as f:
                for line in f:
                    match = self._HASH_COUNT_PATTERN.match(line)
                    if not match:
                        continue

                    label = match.group(1).strip()
                    count_str = match.group(2)

                    # Case-insensitive label comparison
                    if label.lower() == expected_label.lower():
                        return int(count_str.replace(",", ""))

        except Exception as e:
            self._logger.warning(f"  Error reading hash_counts.txt: {e}")

        return None

    def _verify_hash_count(
        self,
        hash_count: int,
        hash_set_info: HashSetInfo,
        category: str,
        is_minimal: bool,
    ) -> bool:
        """
        Verify the merged database hash count against hash_counts.txt.

        Args:
            hash_count: Actual row count from the merged database
            hash_set_info: HashSetInfo for the last applied version
            category: Category name
            is_minimal: Whether this is a minimal variant

        Returns:
            True if verified or verification was skipped, False on mismatch
        """
        hash_counts_path = self._get_hash_counts_path(hash_set_info)
        if hash_counts_path is None:
            self._logger.warning(
                "  Cannot verify hash count: hash_counts.txt not found"
            )
            return True

        expected = self._parse_expected_hash_count(
            hash_counts_path, category, is_minimal
        )
        if expected is None:
            label = f"{category} minimal" if is_minimal else category
            self._logger.warning(
                f"  Cannot verify hash count: no entry for '{label}' "
                f"in {hash_counts_path}"
            )
            return True

        if hash_count == expected:
            self._logger.info(
                f"  Hash count verified: {hash_count:,} matches expected count"
            )
            return True

        diff = hash_count - expected
        self._logger.warning(
            f"  Hash count MISMATCH: database has {hash_count:,} rows, "
            f"expected {expected:,} (difference: {diff:+,})"
        )
        return False

    def _calculate_sha256(self, filepath: str) -> str | None:
        """
        Calculate SHA-256 hash of a file with progress indication.

        Args:
            filepath: Path to file

        Returns:
            SHA-256 hex digest string or None on error
        """
        sha256 = hashlib.sha256()
        chunk_size = 1024 * 1024  # 1MB chunks
        try:
            file_size = os.path.getsize(filepath)
            bytes_read = 0
            is_tty = sys.stdout.isatty()

            with open(filepath, "rb") as f:
                while True:
                    chunk = f.read(chunk_size)
                    if not chunk:
                        break
                    sha256.update(chunk)
                    bytes_read += len(chunk)

                    if is_tty and file_size > 0:
                        percent = (bytes_read / file_size) * 100
                        bar_length = 30
                        filled = int(bar_length * bytes_read / file_size)
                        bar = "█" * filled + "░" * (bar_length - filled)
                        size_info = f"{format_size(bytes_read)}/{format_size(file_size)}"
                        line = f"  Hashing: [{bar}] {percent:5.1f}% {size_info}"
                        print(f"\r{line:<79}", end="", flush=True)

            if is_tty and file_size > 0:
                print()

            return sha256.hexdigest()
        except Exception as e:
            if sys.stdout.isatty():
                print()
            self._logger.warning(f"  Failed to calculate SHA-256: {e}")
            return None

    def merge_category(
        self,
        category: str,
        full_info: HashSetInfo,
        delta_infos: list[HashSetInfo],
        output_dir: str,
        work_dir: str,
    ) -> tuple[bool, str | None, int, str | None]:
        """
        Merge a single category's full + delta databases.

        Args:
            category: Category name
            full_info: Info about the full version
            delta_infos: List of delta versions to apply
            output_dir: Output directory for merged database
            work_dir: Temporary working directory

        Returns:
            Tuple of (success, output_path, hash_count, sha256)
        """
        self._logger.info(f"Processing {category}...")
        self._logger.info(f"  Full version: {full_info['version']}")

        if delta_infos:
            delta_vers = [d["version"] for d in delta_infos]
            self._logger.info(f"  Delta versions to apply: {', '.join(delta_vers)}")
        else:
            self._logger.info("  No delta versions to apply")

        # Extract full database
        self._logger.info("  Extracting full database...")
        db_path = self._extract_database(full_info["path"], work_dir)

        if not db_path:
            self._logger.error(f"  Failed to extract database from {full_info['path']}")
            return False, None, 0, None

        # Apply each delta in order
        for delta_info in delta_infos:
            self._logger.info(f"  Applying delta {delta_info['version']}...")

            delta_work = os.path.join(work_dir, f"delta_{delta_info['version']}")
            os.makedirs(delta_work, exist_ok=True)

            sql_files = self._extract_delta_sql(delta_info["path"], delta_work)

            if not sql_files:
                self._logger.warning(
                    f"  No SQL files found in delta {delta_info['version']}, skipping"
                )
                continue

            if not self._apply_delta_sql(db_path, sql_files):
                self._logger.error(f"  Failed to apply delta {delta_info['version']}")
                return False, None, 0, None

        # Count final hashes
        hash_count = self._count_hashes(db_path)
        self._logger.info(f"  Total hashes: {hash_count:,}")

        # Verify hash count against hash_counts.txt from the last applied version
        last_version_info = delta_infos[-1] if delta_infos else full_info
        self._verify_hash_count(
            hash_count, last_version_info, category, full_info["is_minimal"]
        )

        # Determine output filename and subfolder
        if delta_infos:
            final_version = delta_infos[-1]["version"]
        else:
            final_version = full_info["version"]

        output_basename = f"RDS_{final_version}_{category}_merged"
        output_subdir = os.path.join(output_dir, output_basename)
        output_filename = f"{output_basename}.db"
        output_path = os.path.join(output_subdir, output_filename)
        self._logger.info(f"  Copying merged database to: {output_path}")

        # Copy to output with progress
        os.makedirs(output_subdir, exist_ok=True)

        chunk_size = 1024 * 1024  # 1MB chunks for progress updates
        total_size = os.path.getsize(db_path)
        copied = 0
        is_tty = sys.stdout.isatty()

        with open(db_path, "rb") as src, open(output_path, "wb") as dst:
            while True:
                chunk = src.read(chunk_size)
                if not chunk:
                    break
                dst.write(chunk)
                copied += len(chunk)

                # Progress bar (console only, only if TTY)
                if is_tty and total_size > 0:
                    percent = (copied / total_size) * 100
                    bar_length = 30
                    filled = int(bar_length * copied / total_size)
                    bar = "█" * filled + "░" * (bar_length - filled)
                    size_info = f"{format_size(copied)}/{format_size(total_size)}"
                    line = f"  Copying: [{bar}] {percent:5.1f}% {size_info}"
                    print(f"\r{line:<79}", end="", flush=True)

        # New line after progress bar
        if is_tty and total_size > 0:
            print()

        # Preserve metadata (like shutil.copy2)
        shutil.copystat(db_path, output_path)

        # Calculate SHA-256 of the merged database for audit logging
        self._logger.info("  Calculating SHA-256 of merged database...")
        db_sha256 = self._calculate_sha256(output_path)
        if db_sha256:
            self._logger.info(f"  SHA-256: {db_sha256}")

        self._logger.info(f"  Output: {output_path}")

        return True, output_path, hash_count, db_sha256

    def merge_latest(
        self,
        base_dir: str = DEFAULT_OUTPUT_DIR,
        categories: list[str] | None = None,
        output_subdir: str = "Merged",
    ) -> MergeResult:
        """
        Scan for latest hash sets and merge them.

        Args:
            base_dir: Base directory containing downloaded hash sets
            categories: Categories to merge (default: all available)
            output_subdir: Subdirectory name for merged output

        Returns:
            MergeResult with details of the operation
        """
        from nsrl_downloader.reporting.logger import log_section

        log_section(self._logger, "NSRL HASH SET MERGER")

        # Scan for hash sets
        hash_sets = self.scan_hash_sets(base_dir, categories)

        # Find what we have to work with
        latest_full, deltas_to_apply = self.find_latest_versions(hash_sets)

        # Log what we found
        self._logger.info("")
        self._logger.info("Available hash sets:")
        for category in hash_sets:
            full = latest_full.get(category)
            deltas = deltas_to_apply.get(category, [])

            if full:
                self._logger.info(f"  {category.capitalize()}:")
                self._logger.info(f"    Full: {full['version']} ({format_size(full['size'])})")
                if deltas:
                    for d in deltas:
                        self._logger.info(
                            f"    Delta: {d['version']} ({format_size(d['size'])})"
                        )
            else:
                self._logger.info(f"  {category.capitalize()}: No full version found")

        # Check if we have anything to merge
        categories_with_full = [c for c, f in latest_full.items() if f is not None]

        if not categories_with_full:
            self._logger.error("No full hash sets found to merge")
            return MergeResult(
                success=False,
                output_path=None,
                full_version=None,
                delta_versions=[],
                categories_merged=[],
                total_hashes=0,
                merged_databases=[],
                errors=["No full hash sets found"],
                error="No full hash sets found",
            )

        # Create output and work directories
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        output_dir = os.path.join(base_dir, output_subdir)
        work_dir = os.path.join(base_dir, "_temp", f"merge_{timestamp}")

        os.makedirs(output_dir, exist_ok=True)
        os.makedirs(work_dir, exist_ok=True)

        self._logger.info("")
        log_section(self._logger, "MERGING DATABASES")

        merged_categories: list[str] = []
        merged_databases: list[dict] = []
        all_delta_versions: list[str] = []
        total_hashes = 0
        full_version: str | None = None

        try:
            for category in categories_with_full:
                full_info = latest_full[category]
                if full_info is None:
                    continue

                delta_infos = deltas_to_apply.get(category, [])

                success, output_path, hash_count, db_sha256 = self.merge_category(
                    category=category,
                    full_info=full_info,
                    delta_infos=delta_infos,
                    output_dir=output_dir,
                    work_dir=work_dir,
                )

                if success:
                    merged_categories.append(category)
                    merged_databases.append({
                        "category": category,
                        "output_path": output_path,
                        "hash_count": hash_count,
                        "sha256": db_sha256,
                    })
                    total_hashes += hash_count
                    full_version = full_info["version"]
                    all_delta_versions.extend(d["version"] for d in delta_infos)

            # Cleanup work directory
            shutil.rmtree(work_dir, ignore_errors=True)

            # Summary
            self._logger.info("")
            log_section(self._logger, "MERGE SUMMARY")
            self._logger.info(f"Categories merged: {', '.join(merged_categories)}")
            self._logger.info(f"Full version: {full_version}")
            if all_delta_versions:
                unique_deltas = sorted(set(all_delta_versions))
                self._logger.info(f"Delta versions applied: {', '.join(unique_deltas)}")
            self._logger.info(f"Total hashes: {total_hashes:,}")
            self._logger.info(f"Output directory: {output_dir}")

            return MergeResult(
                success=True,
                output_path=output_dir,
                full_version=full_version,
                delta_versions=list(set(all_delta_versions)),
                categories_merged=merged_categories,
                total_hashes=total_hashes,
                merged_databases=merged_databases,
                errors=[],
            )

        except Exception as e:
            self._logger.error(f"Merge failed: {e}")
            shutil.rmtree(work_dir, ignore_errors=True)

            return MergeResult(
                success=False,
                output_path=None,
                full_version=full_version,
                delta_versions=[],
                categories_merged=merged_categories,
                total_hashes=total_hashes,
                merged_databases=merged_databases,
                errors=[str(e)],
                error=str(e),
            )


def merge_hash_sets(
    base_dir: str = DEFAULT_OUTPUT_DIR,
    categories: list[str] | None = None,
    logger: logging.Logger | None = None,
) -> MergeResult:
    """
    Convenience function to merge hash sets.

    Args:
        base_dir: Base directory containing downloaded hash sets
        categories: Categories to merge (default: all)
        logger: Optional logger (creates one if not provided)

    Returns:
        MergeResult with operation details
    """
    if logger is None:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logger = logging.getLogger("NSRL_Merger")

    merger = NSRLMerger(logger)
    return merger.merge_latest(base_dir, categories)
