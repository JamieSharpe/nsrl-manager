"""
HTTP Session management with connection pooling for NSRL Downloader.
"""

from __future__ import annotations

from types import TracebackType

import requests

from nsrl_downloader.config import (
    POOL_CONNECTIONS,
    POOL_MAXSIZE,
    REQUEST_HEADERS,
)


class SessionManager:
    """
    Manages HTTP session lifecycle with connection pooling.

    Use as a context manager for automatic cleanup:

        with SessionManager(verify_ssl=True) as session:
            response = session.get(url)

    Or manually manage lifecycle:

        manager = SessionManager()
        session = manager.get_session()
        # ... use session ...
        manager.close()
    """

    def __init__(self, verify_ssl: bool = True) -> None:
        """
        Initialize session manager.

        Args:
            verify_ssl: Whether to verify SSL certificates
        """
        self._session: requests.Session | None = None
        self._verify_ssl = verify_ssl

    def _create_session(self) -> requests.Session:
        """Create and configure a new HTTP session."""
        session = requests.Session()
        session.headers.update(REQUEST_HEADERS)
        session.verify = self._verify_ssl

        # Configure connection pooling
        adapter = requests.adapters.HTTPAdapter(
            pool_connections=POOL_CONNECTIONS,
            pool_maxsize=POOL_MAXSIZE,
            max_retries=0,  # We handle retries ourselves
        )
        session.mount("http://", adapter)
        session.mount("https://", adapter)

        return session

    def get_session(self) -> requests.Session:
        """
        Get the HTTP session, creating one if needed.

        Returns:
            Configured requests.Session instance
        """
        if self._session is None:
            self._session = self._create_session()
        return self._session

    def close(self) -> None:
        """Close the HTTP session and release resources."""
        if self._session is not None:
            self._session.close()
            self._session = None

    def __enter__(self) -> requests.Session:
        """Context manager entry - returns the session."""
        return self.get_session()

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_val: BaseException | None,
        exc_tb: TracebackType | None,
    ) -> None:
        """Context manager exit - closes the session."""
        self.close()
