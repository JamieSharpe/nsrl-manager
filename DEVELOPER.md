# Developer Documentation

Technical documentation for developers working on the NSRL Downloader codebase.

## Table of Contents

- [Architecture Overview](#architecture-overview)
- [Module Structure](#module-structure)
- [Design Patterns](#design-patterns)
- [Data Flow](#data-flow)
- [Key Components](#key-components)
- [Coding Standards](#coding-standards)
- [Testing Strategy](#testing-strategy)
- [Technical Debt & Limitations](#technical-debt--limitations)
- [Future Improvements](#future-improvements)

---

## Architecture Overview

The NSRL Downloader follows a **layered architecture** with clear separation of concerns:

```mermaid
flowchart TB
    subgraph CLI["CLI Layer"]
        cli["cli.py<br/>Argument parsing, user interaction, orchestration"]
    end

    subgraph Core["Core Layer"]
        downloader["core/downloader.py<br/>NSRLDownloader class - main business logic"]
    end

    subgraph Services["Service Modules"]
        discovery["Discovery<br/>(discovery.py)<br/>• Version scraping<br/>• URL building"]
        verification["Verification<br/>(verification.py)<br/>• SHA1 calc<br/>• Hash fetch"]
        reporting["Reporting<br/>(reporting/)<br/>• Logging<br/>• Audit reports"]
    end

    subgraph HTTP["HTTP Layer"]
        http["http/<br/>SessionManager, retry logic, connection pooling"]
    end

    subgraph Infra["Infrastructure Layer"]
        infra["config.py, types.py, utils/<br/>Constants, type definitions, utility functions"]
    end

    CLI --> Core
    Core --> discovery
    Core --> verification
    Core --> reporting
    discovery --> HTTP
    verification --> HTTP
    reporting --> Infra
    HTTP --> Infra
```

### Key Architectural Decisions

1. **No Global State** - All dependencies (session, logger) are passed explicitly via constructor injection
2. **Context Manager Pattern** - `SessionManager` ensures proper resource cleanup
3. **Functional Core** - Pure functions in `utils/` and `verification.py` for easy testing
4. **TypedDict for Results** - Structured return types without class overhead

---

## Module Structure

```
nsrl_downloader/
├── __init__.py          # Public API exports
├── __main__.py          # Module entry point
├── cli.py               # CLI argument parsing and orchestration
├── config.py            # All configuration constants
├── types.py             # TypedDict definitions
│
├── core/
│   ├── __init__.py      # Core module exports
│   ├── downloader.py    # NSRLDownloader class (main logic)
│   ├── discovery.py     # Version scraping, URL construction
│   └── verification.py  # SHA1 calculation and verification
│
├── http/
│   ├── __init__.py      # HTTP module exports
│   ├── session.py       # SessionManager class
│   └── retry.py         # Retry logic with exponential backoff
│
├── reporting/
│   ├── __init__.py      # Reporting module exports
│   ├── logger.py        # Dual logging setup (file + console)
│   └── audit.py         # Audit report generation
│
└── utils/
    ├── __init__.py      # Utils module exports
    └── formatting.py    # format_size(), parse_version()
```

### Module Dependency Graph

```mermaid
flowchart LR
    subgraph Base["No Dependencies"]
        config["config.py"]
        types["types.py"]
    end

    subgraph Utils
        formatting["utils/formatting.py"]
    end

    subgraph HTTP
        retry["http/retry.py"]
        session["http/session.py"]
    end

    subgraph Core
        verification["core/verification.py"]
        discovery["core/discovery.py"]
        downloader["core/downloader.py"]
    end

    subgraph Reporting
        logger["reporting/logger.py"]
        audit["reporting/audit.py"]
    end

    cli["cli.py"]

    retry --> config
    session --> config
    verification --> config
    verification --> retry
    discovery --> config
    discovery --> types
    discovery --> retry
    discovery --> formatting
    audit --> types
    audit --> formatting
    downloader --> verification
    downloader --> discovery
    downloader --> retry
    downloader --> logger
    downloader --> types
    downloader --> formatting
    cli --> downloader
    cli --> session
    cli --> logger
    cli --> audit
    cli --> discovery
```

### Module Responsibilities

| Module | Responsibility | Dependencies |
|--------|---------------|--------------|
| `config.py` | All constants and defaults | None |
| `types.py` | Type definitions | None |
| `utils/formatting.py` | Pure utility functions | None |
| `http/retry.py` | Retry decorator/function | `config` |
| `http/session.py` | HTTP session lifecycle | `config` |
| `core/verification.py` | SHA1 operations | `config`, `http/retry` |
| `core/discovery.py` | Version scraping | `config`, `types`, `http/retry`, `utils` |
| `core/downloader.py` | Download orchestration | All core, http, reporting |
| `reporting/logger.py` | Logging configuration | None |
| `reporting/audit.py` | Report generation | `types`, `utils` |
| `cli.py` | CLI interface | All modules |

---

## Design Patterns

### 1. Dependency Injection

Dependencies are passed via constructors rather than accessed globally:

```python
# Good - explicit dependencies
class NSRLDownloader:
    def __init__(self, session: requests.Session, logger: logging.Logger):
        self._session = session
        self._logger = logger

# Bad - global state (old implementation)
logger = None  # Global
def download():
    global logger
    logger.info("...")  # Hidden dependency
```

**Rationale:** Enables unit testing with mock objects, makes dependencies explicit, eliminates shared mutable state.

### 2. Context Manager (RAII)

`SessionManager` implements the context manager protocol:

```python
class SessionManager:
    def __enter__(self) -> requests.Session:
        return self.get_session()

    def __exit__(self, *args) -> None:
        self.close()

# Usage
with SessionManager() as session:
    # session is automatically closed on exit
    ...
```

**Rationale:** Guarantees resource cleanup even on exceptions, follows Python idioms.

### 3. Factory Function for TypedDicts

```python
def create_empty_result(category: str, version: str, ...) -> DownloadResult:
    return {
        "category": category,
        "version": version,
        "success": False,
        # ... defaults
    }
```

**Rationale:** TypedDicts don't have constructors; factory functions provide default values and type safety.

### 4. Exponential Backoff Retry

```python
def with_retry(func, *args, max_retries=3, retry_delay=2.0, **kwargs):
    for attempt in range(max_retries + 1):
        try:
            return func(*args, **kwargs)
        except RETRYABLE_EXCEPTIONS as e:
            wait_time = retry_delay * (attempt + 1)  # Linear backoff
            time.sleep(wait_time)
```

**Rationale:** Handles transient network failures gracefully without overwhelming the server.

### 5. Atomic File Writes

```python
# Download to temp file, then atomic rename
temp_fd, temp_path = tempfile.mkstemp(dir=dest_dir, prefix=".download_")
# ... write to temp_path ...
os.replace(temp_path, dest_path)  # Atomic on same filesystem
```

**Rationale:** Prevents partial/corrupted files on disk if download fails mid-stream.

---

## Data Flow

### Download Sequence

```mermaid
sequenceDiagram
    participant User
    participant CLI
    participant Downloader
    participant Discovery
    participant NIST as NIST API

    User->>CLI: Run command
    CLI->>Downloader: Initialize
    Downloader->>Discovery: Get versions
    Discovery->>NIST: Scrape webpage
    NIST-->>Discovery: HTML content
    Discovery-->>Downloader: VersionInfo

    loop For each category
        Downloader->>NIST: Fetch SHA hash
        NIST-->>Downloader: .sha file
        Downloader->>NIST: Download ZIP
        NIST-->>Downloader: File stream
        Downloader->>Downloader: Verify SHA1
    end

    Downloader-->>CLI: DownloadResult[]
    CLI->>CLI: Generate Audit Report
    CLI-->>User: Summary + Log files
```

### Version Discovery Flow

```python
# 1. Scrape NIST webpage for version patterns
page_content = session.get(NSRL_PAGE_URL).text

# 2. Extract versions via regex
delta_pattern = r'RDS_(\d{4}\.\d{2}\.\d+)_\w+_delta\.zip'
full_pattern = r'RDS_(\d{4}\.\d{2}\.\d+)_(?:modern|legacy|android|ios)\.zip'

# 3. Sort semantically (newest first)
versions.sort(key=parse_version, reverse=True)
# parse_version("2025.12.1") → (2025, 12, 1)
```

### URL Construction

```python
# Pattern: {S3_BASE}/rds_{version}/RDS_{version}_{category}[_minimal][_delta].zip

build_download_url("2025.12.1", "modern", is_delta=True, is_minimal=False)
# → "https://s3.amazonaws.com/rds.nsrl.nist.gov/RDS/rds_2025.12.1/RDS_2025.12.1_modern_delta.zip"
```

---

## Key Components

```mermaid
classDiagram
    class NSRLDownloader {
        -Session _session
        -Logger _logger
        -list~str~ _categories
        -bool _minimal
        -bool _skip_verification
        -int _max_retries
        +download_file(url, dest_path) tuple
        +download_hash_set(version, category, output_dir, is_delta) DownloadResult
        +download_support_files(version, output_dir) None
        +download_all(output_dir, full_version, delta_version) list~DownloadResult~
    }

    class SessionManager {
        -Session _session
        -bool _verify_ssl
        +get_session() Session
        +close() None
        +__enter__() Session
        +__exit__() None
    }

    class DownloadResult {
        <<TypedDict>>
        +str category
        +str version
        +bool is_delta
        +bool is_minimal
        +bool success
        +bool|None verified
        +str|None filepath
        +str|None url
        +str|None expected_sha1
        +str|None actual_sha1
        +int|None file_size
        +float|None download_duration
        +str|None error
        +int retry_count
    }

    NSRLDownloader --> SessionManager : uses
    NSRLDownloader --> DownloadResult : returns
```

### NSRLDownloader Class

The central orchestrator for download operations.

```python
class NSRLDownloader:
    def __init__(self, session, logger, categories, minimal, skip_verification, max_retries)
    def download_file(url, dest_path) -> (success, bytes, duration, retries)
    def download_hash_set(version, category, output_dir, is_delta) -> DownloadResult
    def download_support_files(version, output_dir) -> None
    def download_all(output_dir, full_version, delta_version) -> list[DownloadResult]
```

**Key behaviors:**
- Checks if file already exists and is verified before downloading
- Creates temp file, writes chunks, then atomic renames
- Handles retries internally with progress indication
- Returns structured `DownloadResult` for each operation

### SessionManager Class

Manages HTTP session lifecycle with connection pooling.

```python
class SessionManager:
    def __init__(verify_ssl: bool = True)
    def get_session() -> requests.Session
    def close() -> None
    def __enter__() / __exit__()  # Context manager
```

**Configuration:**
- Pool connections: 10
- Pool max size: 10
- Custom User-Agent header
- SSL verification configurable

### DownloadResult TypedDict

Structured result for each download attempt:

```python
class DownloadResult(TypedDict):
    category: str           # "modern", "legacy", etc.
    version: str            # "2025.12.1"
    is_delta: bool          # True for delta versions
    is_minimal: bool        # True for minimal DB
    success: bool           # Overall success
    verified: bool | None   # SHA1 verification result
    filepath: str | None    # Local file path
    url: str | None         # Source URL
    sha_url: str | None     # SHA file URL
    expected_sha1: str | None
    actual_sha1: str | None
    file_size: int | None   # Bytes
    download_duration: float | None  # Seconds
    error: str | None       # Error message if failed
    retry_count: int        # Retries needed
```

---

## Coding Standards

### Type Hints

All public functions and methods must have type hints:

```python
# Good
def format_size(size_bytes: int | float | None) -> str:
    ...

# Bad
def format_size(size_bytes):
    ...
```

### Docstrings

Use Google-style docstrings for all public APIs:

```python
def download_file(self, url: str, dest_path: str) -> tuple[bool, int, float, int]:
    """
    Download a file with progress indication and retry logic.

    Args:
        url: URL to download
        dest_path: Destination file path

    Returns:
        Tuple of (success, bytes_downloaded, duration_seconds, retries_used)
    """
```

### Naming Conventions

| Type | Convention | Example |
|------|------------|---------|
| Modules | `snake_case` | `verification.py` |
| Classes | `PascalCase` | `SessionManager` |
| Functions | `snake_case` | `fetch_sha_hash()` |
| Constants | `UPPER_SNAKE` | `DEFAULT_RETRY_COUNT` |
| Private | `_prefixed` | `self._session` |
| TypedDicts | `PascalCase` | `DownloadResult` |

### Import Order

```python
# 1. Future imports
from __future__ import annotations

# 2. Standard library
import logging
import os

# 3. Third-party
import requests

# 4. Local imports (absolute)
from nsrl_downloader.config import DEFAULT_RETRY_COUNT
from nsrl_downloader.types import DownloadResult
```

### Error Handling

- Use specific exception types, not bare `except:`
- Log errors with context before re-raising or returning
- Return structured results rather than raising for expected failures

```python
# Good
except (requests.ConnectionError, requests.Timeout) as e:
    logger.warning(f"Attempt {attempt} failed: {e}")

# Bad
except:
    pass
```

---

## Testing Strategy

### Unit Test Structure (Proposed)

```
tests/
├── test_formatting.py      # Pure function tests
├── test_verification.py    # SHA1 calculation tests
├── test_discovery.py       # URL building, version parsing
├── test_session.py         # SessionManager lifecycle
├── test_downloader.py      # NSRLDownloader with mocks
└── conftest.py             # Shared fixtures
```

### Mocking Strategy

```python
# Mock HTTP responses
@pytest.fixture
def mock_session():
    session = Mock(spec=requests.Session)
    session.get.return_value.status_code = 200
    session.get.return_value.headers = {"content-length": "1000"}
    return session

# Mock logger
@pytest.fixture
def mock_logger():
    return Mock(spec=logging.Logger)

# Test with injected dependencies
def test_download_hash_set(mock_session, mock_logger):
    downloader = NSRLDownloader(mock_session, mock_logger)
    result = downloader.download_hash_set(...)
    assert result["success"] is True
```

### Integration Tests

Test against real NIST servers (sparingly, rate-limited):

```python
@pytest.mark.integration
@pytest.mark.slow
def test_list_versions():
    with SessionManager() as session:
        versions = scrape_versions(session)
        assert len(versions["full_versions"]) > 0
```

---

## Technical Debt & Limitations

### Current Limitations

1. **No Parallel Downloads** - Files are downloaded sequentially. Large full downloads could benefit from concurrent category downloads.

2. **Regex-Based Scraping** - Version discovery relies on regex patterns matching the NIST webpage. Changes to the page structure could break discovery.

3. **No Checksum Caching** - SHA hashes are fetched fresh each run. Could cache `.sha` file contents locally.

4. **Single Hash Algorithm** - Only SHA1 verification. NIST provides SHA1; adding SHA256 would require external verification sources.

5. **No Rate Limiting** - No explicit rate limiting for NIST servers. Relies on connection pooling to be reasonable.

### Known Issues

1. **Progress Bar on Non-TTY** - Progress bar is disabled for non-TTY, but logging still works. Consider adding `--quiet` flag.

2. **Large File Memory** - Downloads stream to temp file; memory usage is O(chunk_size), not O(file_size).

3. **Windows Path Lengths** - Very long paths could exceed Windows MAX_PATH. Consider using `\\?\` prefix for robustness.

---

## Future Improvements

### Short Term

- [ ] Add `--quiet` flag to suppress console output
- [ ] Add `--json` flag for machine-readable output
- [ ] Implement `pyproject.toml` for proper packaging
- [ ] Add unit test suite with pytest

### Medium Term

- [ ] Parallel downloads within categories
- [ ] Local SHA hash caching
- [ ] Resume partial downloads (Range headers)
- [ ] Configuration file support (YAML/TOML)

### Long Term

- [ ] Plugin architecture for custom verification algorithms
- [ ] Database integration for tracking download history
- [ ] Web UI for download management
- [ ] Docker container for isolated execution

---

## Build & Release

### Package Structure (Proposed)

```toml
# pyproject.toml
[project]
name = "nsrl-downloader"
version = "2.0.0"
requires-python = ">=3.10"
dependencies = ["requests>=2.28.0"]

[project.scripts]
nsrl-downloader = "nsrl_downloader.cli:main"
```

### Release Checklist

1. Update `__version__` in `__init__.py`
2. Update CHANGELOG.md
3. Run full test suite
4. Tag release in git
5. Build and publish to PyPI (if applicable)

---

## Contact & Support

For questions about the codebase, open an issue in the repository or contact the maintainers directly.
