# NIST-NSRL Hash Set Downloader

A Python tool for downloading and managing NIST National Software Reference Library (NSRL) hash sets with automatic verification and audit logging.

## Overview

The NSRL is a collection of digital signatures (hash values) of known software maintained by the National Institute of Standards and Technology. These hash sets are essential for digital forensics, allowing investigators to quickly identify known files and focus on unknown or potentially malicious content.

This tool automates the download process with features designed for enterprise and forensic environments:

- **Automatic version detection** - Discovers and downloads the latest available versions
- **SHA1 verification** - Validates downloads against official checksums
- **Resume support** - Skips already downloaded and verified files
- **Audit logging** - Comprehensive logging for compliance and chain-of-custody requirements
- **Retry logic** - Handles transient network failures gracefully

## Features

| Feature | Description |
|---------|-------------|
| Full Downloads | Complete quarterly datasets (~3-8 GB per category) |
| Delta Downloads | Incremental updates between releases (~50-500 MB) |
| Categories | Modern PC, Legacy PC, Android, iOS |
| Verification | SHA1 hash verification against `.sha` files |
| Minimal DB | Smaller database variants available |
| Connection Pooling | Efficient HTTP session management |
| Progress Display | Real-time download progress with TTY detection |

## Installation

### Prerequisites

- Python 3.10 or higher
- `requests` library

### Install Dependencies

```bash
pip install requests
```

### Download the Tool

```bash
git clone <repository-url>
cd NIST-NSRL
```

## Usage

### Quick Start

```bash
# List available versions
python -m nsrl_downloader --list

# Fresh install: download full + all deltas (recommended)
python -m nsrl_downloader --full --delta

# Update existing: download only new deltas
python -m nsrl_downloader --delta --all-deltas
```

### Common Use Cases

#### Fresh Install (Recommended)

Download the latest full version plus ALL applicable delta updates:

```bash
python -m nsrl_downloader --full --delta
```

Example: If latest full is `2025.03.1`, this downloads:
- **Full:** `2025.03.1`
- **Deltas:** `2025.06.1`, `2025.09.1`, `2025.12.1`

#### Update Existing Installation

If you already have a full version, download only the delta updates:

```bash
python -m nsrl_downloader --delta --all-deltas
```

This auto-detects the latest full version and downloads all its applicable deltas.

#### Specific Full Version

Download a specific full version:

```bash
python -m nsrl_downloader --full --full-version 2025.03.1
```

Download a specific full version with all its deltas:

```bash
python -m nsrl_downloader --full --full-version 2025.03.1 --delta
```

#### Specific Delta Version

Download only a specific delta version:

```bash
python -m nsrl_downloader --delta --delta-version 2025.12.1
```

Download a full version with a specific delta:

```bash
python -m nsrl_downloader --full --delta --delta-version 2025.12.1
```

### More Examples

```bash
# List all available versions and sizes
python -m nsrl_downloader --list

# Download latest full version only
python -m nsrl_downloader --full

# Download latest delta only
python -m nsrl_downloader --delta

# Download specific categories only
python -m nsrl_downloader --full --delta --categories modern ios

# Download minimal database versions (smaller files)
python -m nsrl_downloader --full --delta --minimal

# Download full + only latest delta (not all deltas)
python -m nsrl_downloader --full --delta --latest-delta-only

# Skip SHA1 verification (not recommended)
python -m nsrl_downloader --full --delta --no-verify

# For corporate proxies with SSL inspection
python -m nsrl_downloader --full --delta --no-ssl-verify
```

### All Command Line Options

```
Usage: python -m nsrl_downloader [OPTIONS]

Options:
  -o, --output DIR          Output directory (default: ./NSRL_HashSets)
  -c, --categories CATS     Categories: modern, legacy, android, ios (default: all)
  --full                    Download FULL versions (complete datasets)
  --delta                   Download DELTA versions (incremental updates)
  --minimal                 Download minimal database versions (smaller files)
  --full-version VERSION    Specific full version to download
  --delta-version VERSION   Specific delta version to download
  --all-deltas              Download ALL deltas for the full version (auto-detects full)
  --latest-delta-only       Download only the latest delta (use with --full --delta)
  -l, --list                List available downloads on NIST server
  --inventory               List hash sets already downloaded locally
  --no-docs                 Skip downloading documentation files
  --no-verify               Skip SHA1 verification
  --no-ssl-verify           Disable SSL verification (for corporate proxies)
  --retry N                 Number of retry attempts (default: 3)
  -v, --verbose             Show debug output
  -h, --help                Show comprehensive help with examples
```

### Using as a Python Library

```python
from nsrl_downloader import (
    NSRLDownloader,
    SessionManager,
    setup_logging,
    scrape_versions,
    get_deltas_for_full_version,
)

# Setup
output_dir = "./my_nsrl_data"
logger, log_file = setup_logging(output_dir)

# Download with context manager (recommended)
with SessionManager() as session:
    # Get available versions
    versions = scrape_versions(session, logger=logger)
    full_version = versions["full_versions"][0]  # Latest full

    # Get all deltas that apply to this full version
    delta_versions = get_deltas_for_full_version(
        full_version, versions["delta_versions"]
    )

    downloader = NSRLDownloader(
        session=session,
        logger=logger,
        categories=["modern", "android"],  # Optional: specific categories
        minimal=False,                       # Optional: use minimal DB
        skip_verification=False,             # Optional: skip SHA1 check
        max_retries=3                        # Optional: retry count
    )

    # Download full version and all applicable deltas
    results = downloader.download_all(
        output_dir=output_dir,
        full_version=full_version,
        delta_versions=delta_versions,  # List of delta versions
        include_docs=True
    )

# Check results
for result in results:
    if result["success"]:
        print(f"Downloaded: {result['filepath']}")
        if result["verified"]:
            print(f"  Verified: SHA1 = {result['actual_sha1']}")
    else:
        print(f"Failed: {result['category']} - {result['error']}")
```

### Merging Hash Sets

After downloading full and delta versions, you can merge them into consolidated databases:

#### Merge via Command Line

```bash
# Merge all downloaded hash sets
python -m nsrl_downloader.merge_cli

# Preview what would be merged (dry run)
python -m nsrl_downloader.merge_cli --dry-run

# Merge specific categories only
python -m nsrl_downloader.merge_cli --categories modern android

# Use custom input directory
python -m nsrl_downloader.merge_cli --input ./my_hashsets
```

#### Merge via Python Library

```python
from nsrl_downloader import NSRLMerger, merge_hash_sets, setup_logging

# Simple merge (convenience function)
result = merge_hash_sets("./NSRL_HashSets", categories=["modern"])

# Or with full control
logger, _ = setup_logging("./NSRL_HashSets")
merger = NSRLMerger(logger)

# Scan for available hash sets
hash_sets = merger.scan_hash_sets("./NSRL_HashSets")

# Perform merge
result = merger.merge_latest(
    base_dir="./NSRL_HashSets",
    categories=["modern", "android"],
    output_subdir="Merged"
)

if result.success:
    print(f"Merged {result.total_hashes:,} hashes")
    print(f"Output: {result.output_path}")
```

#### Merge CLI Options

```
Options:
  -i, --input DIR           Input directory with downloaded hash sets
  -c, --categories CATS     Categories to merge (default: all)
  --output-subdir NAME      Output subdirectory name (default: Merged)
  --dry-run                 Preview without merging
  -v, --verbose             Show debug output
```

## Output Structure

```
NSRL_HashSets/
├── Full/
│   └── RDS_2025.03.1/
│       ├── Modern/
│       │   └── RDS_2025.03.1_modern.zip
│       ├── Legacy/
│       │   └── RDS_2025.03.1_legacy.zip
│       ├── Android/
│       │   └── RDS_2025.03.1_android.zip
│       ├── Ios/
│       │   └── RDS_2025.03.1_ios.zip
│       └── _Documentation/
│           ├── README.txt
│           ├── hash_counts.txt
│           └── version.txt
├── Delta/
│   ├── RDS_2025.06.1/
│   │   ├── Modern/
│   │   │   └── RDS_2025.06.1_modern_delta.zip
│   │   └── ...
│   ├── RDS_2025.09.1/
│   │   └── ...
│   └── RDS_2025.12.1/
│       ├── Modern/
│       │   └── RDS_2025.12.1_modern_delta.zip
│       └── ...
├── Merged/
│   └── merged_20250204_150000/
│       ├── RDS_2025.12.1_modern_merged.db
│       ├── RDS_2025.12.1_android_merged.db
│       └── ...
└── _Logs/
    ├── nsrl_download_20250204_143022.log
    └── audit_report_20250204_143522.txt
```

## Configuration

### Environment Variables

The tool does not require environment variables but respects standard proxy settings:

```bash
export HTTP_PROXY=http://proxy.example.com:8080
export HTTPS_PROXY=http://proxy.example.com:8080
```

### Corporate Proxy / SSL Issues

If you're behind a corporate proxy with SSL inspection:

```bash
python -m nsrl_downloader --delta --no-ssl-verify
```

> **Warning:** Only use `--no-ssl-verify` in trusted network environments.

### Default Configuration

| Setting | Default | Description |
|---------|---------|-------------|
| Output Directory | `./NSRL_HashSets` | Where files are saved |
| Retry Count | 3 | Attempts before failure |
| Retry Delay | 2 seconds | Base delay (exponential backoff) |
| Connect Timeout | 30 seconds | Connection timeout |
| Read Timeout | 300 seconds | Download timeout |
| Chunk Size | 8192 bytes | Download chunk size |

## Audit Logging

Every session creates two files in the `_Logs` directory:

### Log File (`nsrl_download_YYYYMMDD_HHMMSS.log`)

Detailed execution log with timestamps:

```
2025-02-04 14:30:22 | INFO     | NIST-NSRL HASH SET DOWNLOADER - SESSION STARTED
2025-02-04 14:30:23 | INFO     | Fetching version information from NIST website...
2025-02-04 14:30:24 | INFO     | Downloading: RDS_2025.12.1_modern_delta.zip (156.42 MB)
2025-02-04 14:32:15 | INFO     | [VERIFIED] SHA1 hash matches
```

### Audit Report (`audit_report_YYYYMMDD_HHMMSS.txt`)

Compliance-ready summary:

```
NIST-NSRL DOWNLOAD AUDIT REPORT
================================================================================
Generated: 2025-02-04 14:35:22
Output directory: E:\NSRL_HashSets

SUMMARY
--------------------------------------------------------------------------------
Total downloads attempted: 4
Successful: 4
  - Verified (SHA1): 4
  - Not verified: 0
Failed: 0

DETAILED RESULTS
--------------------------------------------------------------------------------
[1] MODERN - DELTA (Standard)
    Status: SUCCESS
    Verification: VERIFIED
    Expected SHA1: a1b2c3d4e5f6...
    Actual SHA1: a1b2c3d4e5f6...
```

## Troubleshooting

### Connection Errors

```
requests.exceptions.ConnectionError: Connection refused
```

**Solution:** Check your internet connection and proxy settings. Use `--retry 5` for unstable connections.

### SSL Certificate Errors

```
requests.exceptions.SSLError: certificate verify failed
```

**Solution:** If behind a corporate proxy, use `--no-ssl-verify`. Otherwise, update your system's CA certificates.

### File Not Available

```
[SKIP] RDS_2025.12.1_ios_delta.zip - Not available on server
```

**Solution:** This is normal - not all categories have delta versions for every release. The tool continues with available files.

### Verification Failed

```
[FAILED] SHA1 hash mismatch!
```

**Solution:** The downloaded file may be corrupted. Delete it and re-run the download. If the problem persists, check your network for packet corruption.

### Permission Denied

```
PermissionError: [Errno 13] Permission denied
```

**Solution:** Ensure you have write permissions to the output directory, or specify a different location with `-o`.

## Contributing

Contributions are welcome! Please:

1. Fork the repository
2. Create a feature branch (`git checkout -b feature/improvement`)
3. Make your changes with appropriate tests
4. Ensure code follows the existing style (type hints, docstrings)
5. Submit a pull request

### Development Setup

```bash
git clone <repository-url>
cd NIST-NSRL
pip install requests
python -m nsrl_downloader --list  # Verify installation
```

## License

This project is provided as-is for forensic and security research purposes.

## Links

- [NIST NSRL Official Page](https://www.nist.gov/itl/ssd/software-quality-group/national-software-reference-library-nsrl)
- [NSRL Download Page](https://www.nist.gov/itl/ssd/software-quality-group/national-software-reference-library-nsrl/nsrl-download/current-rds)
- [RDS Documentation (PDF)](https://s3.amazonaws.com/rds.nsrl.nist.gov/RDS/RDSv3_Docs/RDSv3.pdf)

## Version History

- **2.2.0** - Multi-delta download support (download all deltas for a full version)
- **2.1.0** - Hash set merger module for combining full + delta versions
- **2.0.0** - Modular package architecture, dependency injection, improved testability
- **1.0.0** - Initial release with full/delta downloads, SHA1 verification, audit logging
