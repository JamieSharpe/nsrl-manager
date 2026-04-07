"""
Entry point for running as a module: python -m nsrl_downloader
"""

from nsrl_downloader.cli import main

if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nDownload interrupted by user")
        import sys
        sys.exit(130)
