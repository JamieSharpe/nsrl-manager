"""
Command-line interface for NSRL Hash Set Merger.

Provides a standalone CLI for merging downloaded hash sets.
Can be invoked via:
    python -m nsrl_downloader.merge_cli
    python -m nsrl_downloader merge
"""

from __future__ import annotations

import argparse
import logging
import os
import sys

from nsrl_downloader.config import CATEGORIES, DEFAULT_OUTPUT_DIR
from nsrl_downloader.core.merger import NSRLMerger, MergeResult
from nsrl_downloader.reporting.logger import setup_logging


def parse_arguments() -> argparse.Namespace:
    """Parse command line arguments for merge CLI."""
    parser = argparse.ArgumentParser(
        description="Merge NSRL RDSv3 hash set databases (full + delta versions)",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Description:
  Scans for downloaded NSRL hash sets and merges full versions with
  applicable delta versions to create consolidated databases.

  The merger will:
  1. Find the latest full version for each category
  2. Identify delta versions newer than the full version
  3. Apply deltas sequentially to create an up-to-date database
  4. Save merged databases to the output directory

Examples:
  %(prog)s                              # Merge all categories
  %(prog)s --categories modern android  # Merge specific categories
  %(prog)s --input ./my_hashsets        # Use custom input directory
  %(prog)s --output-subdir Combined     # Custom output subdirectory

Output:
  Merged databases are saved to: <input_dir>/<output_subdir>/merged_<timestamp>/
        """,
    )

    parser.add_argument(
        "-i",
        "--input",
        default=DEFAULT_OUTPUT_DIR,
        help=f"Input directory containing downloaded hash sets (default: {DEFAULT_OUTPUT_DIR})",
    )

    parser.add_argument(
        "-c",
        "--categories",
        nargs="+",
        choices=list(CATEGORIES.keys()),
        default=None,
        help="Categories to merge (default: all available)",
    )

    parser.add_argument(
        "--output-subdir",
        default="Merged",
        help="Subdirectory name for merged output (default: Merged)",
    )

    parser.add_argument(
        "-v",
        "--verbose",
        action="store_true",
        help="Verbose output (show debug messages)",
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Scan and report what would be merged without actually merging",
    )

    return parser.parse_args()


def run_dry_run(
    merger: NSRLMerger,
    base_dir: str,
    categories: list[str] | None,
    logger: logging.Logger,
) -> int:
    """
    Run in dry-run mode - scan and report without merging.

    Returns:
        Exit code (0 for success)
    """
    from nsrl_downloader.reporting.logger import log_section
    from nsrl_downloader.utils.formatting import format_size

    log_section(logger, "DRY RUN - SCAN RESULTS")

    hash_sets = merger.scan_hash_sets(base_dir, categories)
    latest_full, deltas_to_apply = merger.find_latest_versions(hash_sets)

    logger.info("")
    logger.info("What would be merged:")
    logger.info("")

    total_input_size = 0
    categories_found = 0

    for category in hash_sets:
        full = latest_full.get(category)
        deltas = deltas_to_apply.get(category, [])

        if full:
            categories_found += 1
            logger.info(f"{category.capitalize()}:")
            logger.info(f"  Base (full): {full['version']}")
            logger.info(f"    File: {os.path.basename(full['path'])}")
            logger.info(f"    Size: {format_size(full['size'])}")
            total_input_size += full["size"]

            if deltas:
                logger.info(f"  Deltas to apply ({len(deltas)}):")
                for d in deltas:
                    logger.info(f"    + {d['version']} ({format_size(d['size'])})")
                    total_input_size += d["size"]
            else:
                logger.info("  Deltas to apply: None")

            logger.info("")

    if categories_found == 0:
        logger.warning("No hash sets found to merge!")
        return 1

    logger.info("-" * 50)
    logger.info(f"Categories to merge: {categories_found}")
    logger.info(f"Total input size: {format_size(total_input_size)}")
    logger.info("")
    logger.info("Run without --dry-run to perform the merge.")

    return 0


def main() -> None:
    """Main entry point for merge CLI."""
    args = parse_arguments()

    # Ensure input directory exists
    input_dir = os.path.abspath(args.input)
    if not os.path.isdir(input_dir):
        print(f"Error: Input directory does not exist: {input_dir}")
        print(f"Run the downloader first to download hash sets.")
        sys.exit(1)

    # Setup logging
    log_level = logging.DEBUG if args.verbose else logging.INFO
    logger, log_file = setup_logging(input_dir, log_level)

    logger.debug(f"Arguments: {vars(args)}")

    # Create merger
    merger = NSRLMerger(logger)

    # Dry run mode
    if args.dry_run:
        exit_code = run_dry_run(merger, input_dir, args.categories, logger)
        sys.exit(exit_code)

    # Perform merge
    result = merger.merge_latest(
        base_dir=input_dir,
        categories=args.categories,
        output_subdir=args.output_subdir,
    )

    # Final status
    logger.info("")
    if result.success:
        logger.info(f"Merge completed successfully!")
        logger.info(f"Log file: {log_file}")
        sys.exit(0)
    else:
        logger.error(f"Merge failed: {result.error}")
        logger.info(f"Log file: {log_file}")
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nMerge interrupted by user")
        sys.exit(130)
