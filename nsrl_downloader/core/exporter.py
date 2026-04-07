"""
Hash export functionality for NSRL Downloader.

Exports SHA256, SHA1, and MD5 hashes from merged RDSv3 databases
to separate files for ingestion into other tools.
"""

from __future__ import annotations

import logging
import os
import sqlite3
import sys
from dataclasses import dataclass
from datetime import datetime
from typing import TypedDict

from nsrl_downloader.utils.formatting import format_size


class ExportResult(TypedDict):
    """Result of a single hash export operation."""

    hash_type: str
    output_file: str
    hash_count: int
    file_size: int
    success: bool
    error: str | None


@dataclass
class ExportSummary:
    """Summary of all export operations."""

    database: str
    exports: list[ExportResult]
    total_hashes: int
    total_files: int
    success: bool
    timestamp: datetime


# Allowed column names for SQL queries (whitelist to prevent injection)
_VALID_COLUMNS = frozenset({"sha256", "sha1", "md5"})


class NSRLExporter:
    """
    Exports hash values from merged NSRL databases.

    Reads the FILE table and exports SHA256, SHA1, and MD5 hashes
    to separate files with the hash type as the file extension.
    """

    # Hash types available for export (column name, file extension, header)
    HASH_TYPES = [
        ("sha256", "sha256", "SHA256"),
        ("sha1", "sha1", "SHA1"),
        ("md5", "md5", "MD5"),
    ]

    # All valid hash type keys (for CLI choices / validation)
    ALL_HASH_TYPE_KEYS = [ht[0] for ht in HASH_TYPES]

    def __init__(self, logger: logging.Logger | None = None):
        """
        Initialize exporter.

        Args:
            logger: Logger instance
        """
        if logger is None:
            logging.basicConfig(level=logging.INFO, format="%(message)s")
            logger = logging.getLogger("NSRL_Exporter")
        self._logger = logger

    def export_hashes(
        self,
        db_path: str,
        output_dir: str | None = None,
        hash_types: list[str] | None = None,
    ) -> ExportSummary:
        """
        Export hash types from a database.

        Args:
            db_path: Path to merged SQLite database
            output_dir: Output directory (default: same as database)
            hash_types: Hash types to export (default: all). Valid values: sha256, sha1, md5

        Returns:
            ExportSummary with details of all exports
        """
        from nsrl_downloader.reporting.logger import log_subsection

        if output_dir is None:
            output_dir = os.path.dirname(db_path)

        os.makedirs(output_dir, exist_ok=True)

        # Filter hash types to export
        selected = hash_types or self.ALL_HASH_TYPE_KEYS
        types_to_export = [ht for ht in self.HASH_TYPES if ht[0] in selected]

        # Get base name for output files (e.g., "RDS_2025.03.1_modern_merged")
        db_basename = os.path.splitext(os.path.basename(db_path))[0]

        exports: list[ExportResult] = []
        total_hashes = 0
        self._logger.debug(f"  Getting hash counts from database: {db_path}")

        # Get total row count for progress tracking
        try:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()
                cursor.execute("SELECT COUNT(*) FROM FILE")
                total_rows = cursor.fetchone()[0]
            self._logger.info(f"  Database contains {total_rows:,} non-deduplicated hash records")
        except sqlite3.Error as e:
            self._logger.error(f"Failed to read database: {e}")
            return ExportSummary(
                database=db_path,
                exports=[],
                total_hashes=0,
                total_files=0,
                success=False,
                timestamp=datetime.now(),
            )

        for column, extension, header in types_to_export:
            log_subsection(self._logger, f"Exporting {header} unique hashes")

            output_file = os.path.join(output_dir, f"{db_basename}.{extension}")
            result = self._export_hash_type(
                db_path=db_path,
                column=column,
                header=header,
                output_file=output_file,
            )
            exports.append(result)

            if result["success"]:
                total_hashes += result["hash_count"]
                self._logger.info(
                    f"  Exported {result['hash_count']:,} hashes to {os.path.basename(output_file)}"
                )
                self._logger.info(f"  File size: {format_size(result['file_size'])}")
            else:
                self._logger.error(f"  Failed: {result['error']}")

        success = all(r["success"] for r in exports)

        return ExportSummary(
            database=db_path,
            exports=exports,
            total_hashes=total_hashes,
            total_files=len([r for r in exports if r["success"]]),
            success=success,
            timestamp=datetime.now(),
        )

    def _export_hash_type(
        self,
        db_path: str,
        column: str,
        header: str,
        output_file: str,
    ) -> ExportResult:
        """
        Export a single hash type to a file (distinct values only).

        Args:
            db_path: Path to database
            column: Column name to export (must be in _VALID_COLUMNS)
            header: Header text for first line
            output_file: Output file path

        Returns:
            ExportResult with operation details
        """
        result: ExportResult = {
            "hash_type": header,
            "output_file": output_file,
            "hash_count": 0,
            "file_size": 0,
            "success": False,
            "error": None,
        }

        if column.lower() not in _VALID_COLUMNS:
            result["error"] = f"Column '{column}' is not an allowed hash column"
            return result

        is_tty = sys.stdout.isatty()
        batch_size = 100000  # Fetch in batches for memory efficiency

        try:
            with sqlite3.connect(db_path) as conn:
                cursor = conn.cursor()

                # Check if column exists
                cursor.execute("PRAGMA table_info(FILE)")
                columns = [row[1].lower() for row in cursor.fetchall()]
                if column.lower() not in columns:
                    result["error"] = f"Column '{column}' not found in FILE table"
                    return result

                self._logger.info(f"  Calculating distinct {header} count.")
                # Get distinct count for this specific hash type (for accurate progress)
                cursor.execute(
                    f"SELECT COUNT(DISTINCT {column}) FROM FILE WHERE {column} IS NOT NULL "
                    f"AND {column} != ''"
                )
                distinct_count = cursor.fetchone()[0]

                with open(output_file, "w", encoding="utf-8") as f:
                    # Write header line
                    f.write(f"{header}\n")

                    # Single DISTINCT query, streamed via fetchmany for memory efficiency
                    exported = 0
                    cursor.execute(
                        f"SELECT DISTINCT {column} FROM FILE WHERE {column} IS NOT NULL "
                        f"AND {column} != ''"
                    )

                    while True:
                        rows = cursor.fetchmany(batch_size)

                        if not rows:
                            break

                        for (hash_value,) in rows:
                            f.write(f"{hash_value}\n")

                        exported += len(rows)

                        # Progress bar
                        if is_tty and distinct_count > 0:
                            percent = min((exported / distinct_count) * 100, 100)
                            bar_length = 30
                            filled = int(bar_length * min(exported, distinct_count) / distinct_count)
                            bar = "\u2588" * filled + "\u2591" * (bar_length - filled)
                            line = f"  Exporting {header}: [{bar}] {percent:5.1f}% ({exported:,}/{distinct_count:,})"
                            print(f"\r{line:<79}", end="", flush=True)

                    # New line after progress bar
                    if is_tty and distinct_count > 0:
                        print()

                result["hash_count"] = exported
                result["file_size"] = os.path.getsize(output_file)
                result["success"] = True

        except sqlite3.Error as e:
            if is_tty:
                print()
            result["error"] = f"SQLite error: {e}"
        except IOError as e:
            if is_tty:
                print()
            result["error"] = f"IO error: {e}"
        except Exception as e:
            if is_tty:
                print()
            result["error"] = f"Error: {e}"

        return result

    def scan_merged_databases(self, base_dir: str) -> list[dict]:
        """
        Scan for merged databases in a directory.

        Looks for databases in subfolders like:
        Merged/RDS_2025.03.1_modern_merged/RDS_2025.03.1_modern_merged.db

        Args:
            base_dir: Base directory to scan

        Returns:
            List of dicts with database info (path, name, size, subdir)
        """
        databases = []
        merged_dir = os.path.join(base_dir, "Merged")

        if not os.path.isdir(merged_dir):
            return databases

        # Look for subfolders named *_merged containing .db files
        for subdir_name in os.listdir(merged_dir):
            subdir_path = os.path.join(merged_dir, subdir_name)

            if not os.path.isdir(subdir_path):
                continue

            if not subdir_name.endswith("_merged"):
                continue

            # Look for .db file with same name as folder
            db_filename = f"{subdir_name}.db"
            db_path = os.path.join(subdir_path, db_filename)

            if not os.path.isfile(db_path):
                continue

            file_size = os.path.getsize(db_path)

            self._logger.debug(f"Calculating total hashes in database: {db_path} ({format_size(file_size)})")

            # Try to get hash count
            hash_count = 0
            try:
                with sqlite3.connect(db_path) as conn:
                    cursor = conn.cursor()
                    cursor.execute("SELECT COUNT(*) FROM FILE")
                    hash_count = cursor.fetchone()[0]
            except Exception:
                pass

            databases.append({
                "path": db_path,
                "filename": db_filename,
                "subdir": subdir_path,
                "size": file_size,
                "hash_count": hash_count,
            })

        # Sort by filename
        databases.sort(key=lambda x: x["filename"])
        return databases


def export_hashes(
    db_path: str,
    output_dir: str | None = None,
    hash_types: list[str] | None = None,
    logger: logging.Logger | None = None,
) -> ExportSummary:
    """
    Export hashes from a merged database.

    Convenience function that creates an exporter and runs export.

    Args:
        db_path: Path to merged SQLite database
        output_dir: Output directory (default: same as database)
        hash_types: Hash types to export (default: all). Valid values: sha256, sha1, md5
        logger: Optional logger

    Returns:
        ExportSummary with operation details
    """
    if logger is None:
        logging.basicConfig(level=logging.INFO, format="%(message)s")
        logger = logging.getLogger("NSRL_Exporter")

    exporter = NSRLExporter(logger)
    return exporter.export_hashes(db_path, output_dir, hash_types=hash_types)
