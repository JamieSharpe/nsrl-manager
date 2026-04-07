"""
Logging configuration for NSRL Downloader.
"""

from __future__ import annotations

import logging
import os
import sys
from datetime import datetime


def setup_logging(
    output_dir: str,
    log_level: int = logging.INFO,
    console_output: bool = True,
) -> tuple[logging.Logger, str]:
    """
    Set up logging to both file and console.

    Args:
        output_dir: Directory for log file
        log_level: Console logging level (file always logs DEBUG)
        console_output: Whether to output to console

    Returns:
        Tuple of (Logger instance, log file path)
    """
    # Create logs directory
    logs_dir = os.path.join(output_dir, "_Logs")
    os.makedirs(logs_dir, exist_ok=True)

    # Create log filename with timestamp
    timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    log_file = os.path.join(logs_dir, f"nsrl_download_{timestamp}.log")

    # Create logger
    logger = logging.getLogger("NSRL_Downloader")
    logger.setLevel(logging.DEBUG)  # Capture all levels

    # Clear any existing handlers
    logger.handlers.clear()

    # File handler - detailed logging
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG)
    file_format = logging.Formatter(
        "%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler.setFormatter(file_format)
    logger.addHandler(file_handler)

    # Console handler - less verbose
    if console_output:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(log_level)
        console_format = logging.Formatter("%(message)s")
        console_handler.setFormatter(console_format)
        logger.addHandler(console_handler)

    # Log session start
    logger.info("=" * 70)
    logger.info("NIST-NSRL HASH SET DOWNLOADER - SESSION STARTED")
    logger.info("=" * 70)
    logger.debug(f"Log file: {log_file}")
    logger.debug(f"Python version: {sys.version}")
    logger.debug(f"Platform: {sys.platform}")
    logger.debug(f"Working directory: {os.getcwd()}")
    logger.info("")

    return logger, log_file


def log_section(logger: logging.Logger, title: str) -> None:
    """
    Log a section header.

    Args:
        logger: Logger instance
        title: Section title
    """
    logger.info("")
    logger.info("=" * 60)
    logger.info(title)
    logger.info("=" * 60)


def log_subsection(logger: logging.Logger, title: str) -> None:
    """
    Log a subsection header.

    Args:
        logger: Logger instance
        title: Subsection title
    """
    logger.info("")
    logger.info(f"--- {title} ---")
