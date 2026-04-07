# Changelog

All notable changes to the NIST-NSRL Hash Set Downloader will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [2.2.0] - 2025-02-04

### Added

#### Multi-Delta Downloads
- New `get_deltas_for_full_version()` function to find all deltas applicable to a full version
- Flexible CLI options for different download scenarios:
  - `--full` - Download latest full version only
  - `--delta` - Download latest delta only
  - `--full --delta` - Download full + ALL applicable deltas
  - `--delta --all-deltas` - Download ALL deltas for latest full (without full itself)
  - `--full --delta --latest-delta-only` - Download full + latest delta only
  - `--delta-version VERSION` - Download specific delta version
  - `--full-version VERSION --delta --all-deltas` - All deltas for specific full version

#### CLI Examples
```bash
# Download latest full version
python -m nsrl_downloader --full

# Download latest delta only
python -m nsrl_downloader --delta

# Download full + ALL applicable deltas (recommended for new installs)
python -m nsrl_downloader --full --delta

# Download ALL deltas for latest full (update existing installation)
python -m nsrl_downloader --delta --all-deltas

# Download full + latest delta only
python -m nsrl_downloader --full --delta --latest-delta-only

# All deltas for a specific full version
python -m nsrl_downloader --full-version 2025.03.1 --delta --all-deltas
```

#### Library API for Multi-Delta Downloads
```python
from nsrl_downloader import get_deltas_for_full_version, scrape_versions

# Get all applicable deltas for a full version
versions = scrape_versions(session)
deltas = get_deltas_for_full_version("2025.03.1", versions["delta_versions"])
# Returns: ["2025.06.1", "2025.09.1", "2025.12.1"] (sorted oldest to newest)

# Download with multiple deltas
downloader.download_all(
    output_dir="./output",
    full_version="2025.03.1",
    delta_versions=["2025.06.1", "2025.09.1", "2025.12.1"],
)
```

#### Comprehensive CLI Help
- Reorganized `--help` output with clear sections for common use cases:
  - **Fresh Install**: `--full --delta` (full + all applicable deltas)
  - **Update Existing**: `--delta --all-deltas` (all deltas without re-downloading full)
  - **Specific Full Version**: `--full --full-version 2025.03.1`
  - **Specific Delta Version**: `--delta --delta-version 2025.12.1`
- Added detailed examples for each scenario with explanations

#### Enhanced Audit Report & Inventory
- New `scan_available_hash_sets()` function to inventory all hash sets on disk
- Audit report now has two distinct sections:
  - **Detailed Results**: Lists only files downloaded in the current session
  - **Available Hash Sets Inventory**: Complete listing of all Full and Delta versions on disk
- Inventory includes file sizes, paths, and version-sorted organization
- Summary counts showing total files and sizes for Full/Delta/Total
- New `--inventory` CLI flag to display local hash sets on disk without downloading

### Changed
- `NSRLDownloader.download_all()` now accepts `delta_versions` (list) instead of `delta_version` (string)
- Download plan now shows all delta versions with individual size estimates
- `--all-deltas` now auto-detects the latest full version when `--full-version` is not specified
- Improved CLI help organization with "COMMON USE CASES" and "MORE EXAMPLES" sections
- Extended package exports to include `scan_available_hash_sets`
- Updated package version to 2.2.0

---

## [2.1.0] - 2025-02-04

### Added

#### Hash Set Merger
- New `NSRLMerger` class for merging RDSv3 SQLite databases
- `nsrl_downloader/core/merger.py` - Complete merger implementation
- `nsrl_downloader/merge_cli.py` - Dedicated CLI for merge operations
- Scans downloaded hash sets to find full and delta versions
- Applies delta SQL files sequentially to full databases
- Creates consolidated merged databases with timestamp-based output
- `MergeResult` dataclass for structured merge operation results
- `merge_hash_sets()` convenience function for simple merging
- `--dry-run` option to preview merge without executing
- Automatic detection of database files and SQL delta files in ZIP archives

#### Merge CLI Commands
```bash
python -m nsrl_downloader.merge_cli              # Merge all categories
python -m nsrl_downloader.merge_cli --dry-run    # Preview only
python -m nsrl_downloader.merge_cli -c modern    # Specific category
```

#### Library API for Merging
```python
from nsrl_downloader import NSRLMerger, merge_hash_sets

# Simple usage
result = merge_hash_sets("./NSRL_HashSets")

# Advanced usage
merger = NSRLMerger(logger)
result = merger.merge_latest(base_dir, categories=["modern"])
```

### Changed
- Updated package version to 2.1.0
- Extended `__init__.py` exports to include merger classes
- Updated README with merge documentation and examples
- Added Merged folder to output structure documentation

---

## [2.0.0] - 2025-02-04

### Added

#### Modular Package Architecture
- Created `nsrl_downloader/` package with organized submodules
- New `NSRLDownloader` class with dependency injection for testability
- `SessionManager` class with context manager support for HTTP session lifecycle
- Type definitions using `TypedDict` for structured results (`DownloadResult`, `VersionInfo`, `DownloadOptions`)
- Factory function `create_empty_result()` for creating default result objects

#### New Modules
- `nsrl_downloader/config.py` - Centralized configuration constants
- `nsrl_downloader/types.py` - Type definitions and type aliases
- `nsrl_downloader/http/session.py` - HTTP session management with connection pooling
- `nsrl_downloader/http/retry.py` - Retry logic with exponential backoff
- `nsrl_downloader/core/downloader.py` - Main download orchestration class
- `nsrl_downloader/core/discovery.py` - Version scraping and URL construction
- `nsrl_downloader/core/verification.py` - SHA1 calculation and verification
- `nsrl_downloader/reporting/logger.py` - Dual logging setup (file + console)
- `nsrl_downloader/reporting/audit.py` - Audit report generation
- `nsrl_downloader/utils/formatting.py` - Utility functions (`format_size`, `parse_version`)
- `nsrl_downloader/cli.py` - Command-line interface

#### Entry Points
- `nsrl_downloader/__init__.py` - Public API exports with `__version__` and `__all__`
- `nsrl_downloader/__main__.py` - Module entry point (`python -m nsrl_downloader`)

#### Documentation
- `README.md` - Comprehensive end-user documentation
  - Installation instructions
  - CLI usage examples
  - Python library usage
  - Configuration options
  - Troubleshooting guide
  - Contributing guidelines
- `DEVELOPER.md` - Internal developer documentation
  - Architecture overview with Mermaid diagrams
  - Module structure and dependency graph
  - Design patterns documentation
  - Data flow diagrams
  - Class diagrams
  - Coding standards
  - Testing strategy
  - Technical debt and limitations
  - Future improvements roadmap
- `CHANGELOG.md` - Version history and migration guide

#### User Experience Improvements
- **Download plan preview** - Before downloading, displays a summary of all planned files:
  - Lists all hash set files with estimated sizes
  - Lists all documentation files to be downloaded
  - Shows total file count and estimated total size
  - Displays output directory path
- **Enhanced SHA1 verification logging** - Successful verifications now log both expected and actual hashes at INFO level for audit trail
- **Improved progress visibility** - Users can see exactly what will be downloaded before the process begins

### Changed

#### Architecture Improvements
- **Eliminated global state** - Logger and HTTP session are now passed via dependency injection
- **Dependency injection** - All dependencies are explicit constructor parameters
- **Context manager pattern** - `SessionManager` ensures proper resource cleanup
- **Atomic file writes** - Downloads use temp files with atomic rename to prevent corruption
- **Structured returns** - Functions return `TypedDict` instead of plain dicts

#### Code Organization
- Separated concerns into dedicated modules (HTTP, core logic, reporting, utilities)
- Moved constants from inline to centralized `config.py`
- Extracted type definitions to `types.py`
- Split CLI logic from business logic

### Fixed

- **Version sorting** - Changed from lexicographic to semantic version sorting
  - `parse_version()` now returns tuple of integers for proper comparison
  - "2025.12.1" now correctly sorts after "2025.9.1"
- **Bare except clause** - Replaced with specific exception types
- **Partial downloads** - Downloads now use temp files to prevent corrupted files on failure
- **Logger initialization** - Logging setup happens before any operations
- **Safe logging** - Added fallback to print when logger not initialized

### Deprecated

- Direct use of `download_nsrl.py` as a standalone script (still works for backward compatibility)

### Backward Compatibility

- `download_nsrl.py` remains as a thin wrapper that imports from the new package
- All CLI arguments remain unchanged
- Output folder structure remains unchanged

---

## [1.x.x] - Previous Versions

### Features (from original implementation)

- Download FULL versions (complete quarterly datasets)
- Download DELTA versions (incremental updates)
- SHA1 verification against official `.sha` files
- Categories: Modern PC, Legacy PC, Android, iOS
- Minimal database variants support
- Dual logging (file + console)
- Audit report generation
- Resume support (skip already downloaded files)
- Retry logic with exponential backoff
- Connection pooling
- Progress bar with TTY detection
- SSL verification toggle for corporate proxies

### CLI Options

```
-o, --output          Output directory
-c, --categories      Categories to download
--full                Download full versions
--delta               Download delta versions
--minimal             Download minimal database versions
--full-version        Specific full version
--delta-version       Specific delta version
-l, --list            List available downloads
--no-docs             Skip documentation files
--no-verify           Skip SHA1 verification
--no-ssl-verify       Disable SSL verification
--retry N             Number of retry attempts
-v, --verbose         Verbose output
```

---

## Migration Guide (1.x to 2.0)

### For CLI Users

No changes required. The CLI interface is identical:

```bash
# These commands work exactly the same
python download_nsrl.py --delta
python -m nsrl_downloader --delta
```

### For Library Users

If you were importing functions directly from `download_nsrl.py`, update your imports:

```python
# Old (1.x)
from download_nsrl import download_hash_set, setup_logging

# New (2.0)
from nsrl_downloader import NSRLDownloader, SessionManager, setup_logging

# New usage pattern
with SessionManager() as session:
    logger, log_file = setup_logging("./output")
    downloader = NSRLDownloader(session, logger)
    results = downloader.download_all("./output", delta_version="2025.12.1")
```

### Key Differences

| Aspect | 1.x | 2.0 |
|--------|-----|-----|
| Architecture | Single file | Modular package |
| State | Global variables | Dependency injection |
| Session | Created per-request | Managed lifecycle |
| Testing | Difficult | Easy with mocks |
| Imports | `from download_nsrl import *` | `from nsrl_downloader import *` |
