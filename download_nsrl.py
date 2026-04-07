#!/usr/bin/env python3
"""
NIST-NSRL Hash Set Downloader, Merger & Exporter - Interactive Menu

This script provides an interactive menu to access the downloader,
merger, and exporter functionality. It also supports direct CLI usage:

    python download_nsrl.py              # Interactive menu
    python download_nsrl.py --help       # Downloader help
    python download_nsrl.py --complete   # Complete workflow (download + merge + export)

Or use the package directly:

    python -m nsrl_downloader --help
    python -m nsrl_downloader --complete
"""

import sys


def print_menu() -> None:
    """Print the interactive menu."""
    print()
    print("=" * 60)
    print("  NIST-NSRL Hash Set Downloader, Merger & Exporter")
    print("=" * 60)
    print()
    print("  1. Complete workflow (download + merge + export)")
    print("     Download full + all deltas, merge, and export hashes")
    print()
    print("  2. Download hash sets")
    print("     Download full and/or delta versions from NIST")
    print()
    print("  3. Merge hash sets")
    print("     Combine full + delta versions into consolidated databases")
    print()
    print("  4. Export hashes")
    print("     Export SHA256, SHA1, MD5 to text files for other tools")
    print()
    print("  5. List available downloads")
    print("     Show versions available on NIST server")
    print()
    print("  6. Show local inventory")
    print("     List hash sets already downloaded")
    print()
    print("  7. Help")
    print("     Show command-line options")
    print()
    print("  0. Exit")
    print()
    print("-" * 60)


def get_choice() -> str:
    """Get user's menu choice."""
    try:
        return input("Enter choice [0-7]: ").strip()
    except EOFError:
        return "0"


def prompt_hash_types() -> list[str] | None:
    """Prompt the user for which hash types to export.

    Returns:
        List of --hash-types args, or None to skip.
    """
    print()
    print("Hash types to export:")
    print("  1. All (SHA256, SHA1, MD5) [default]")
    print("  2. SHA256 only")
    print("  3. Custom selection")
    print()

    try:
        choice = input("Enter choice [1-3] (press Enter for all): ").strip()
    except EOFError:
        return []

    if choice in ("", "1"):
        return []  # empty means default (all)
    elif choice == "2":
        return ["--hash-types", "sha256"]
    elif choice == "3":
        print()
        print("Available hash types: sha256, sha1, md5")
        try:
            types = input("Enter hash types (space-separated): ").strip()
        except EOFError:
            return None
        if types:
            valid = {"sha256", "sha1", "md5"}
            selected = [t.lower() for t in types.split() if t.lower() in valid]
            if selected:
                return ["--hash-types"] + selected
            else:
                print("No valid hash types entered, using all.")
                return []
        return []
    else:
        return []


def run_complete_workflow() -> None:
    """Run the complete workflow (download + merge + export)."""
    print()
    print("Complete Workflow Options:")
    print("  1. All categories (modern, legacy, android, ios)")
    print("  2. Modern PC only")
    print("  3. Custom categories")
    print("  0. Back to main menu")
    print()

    try:
        choice = input("Enter choice [0-3]: ").strip()
    except EOFError:
        return

    if choice == "0":
        return

    if choice == "1":
        sys.argv = ["download_nsrl.py", "--complete"]
    elif choice == "2":
        sys.argv = ["download_nsrl.py", "--complete", "--categories", "modern"]
    elif choice == "3":
        print()
        print("Available categories: modern, legacy, android, ios")
        try:
            cats = input("Enter categories (space-separated): ").strip()
        except EOFError:
            return
        if cats:
            sys.argv = ["download_nsrl.py", "--complete", "--categories"] + cats.split()
        else:
            return
    else:
        print("Invalid choice")
        return

    # Ask which hash types to export
    ht_args = prompt_hash_types()
    if ht_args is None:
        return
    sys.argv.extend(ht_args)

    from nsrl_downloader.cli import main
    main()


def run_downloader_interactive() -> None:
    """Run the downloader in interactive mode."""
    print()
    print("Download Options:")
    print("  1. Fresh install (full + all deltas) [recommended]")
    print("  2. Update only (all deltas for latest full)")
    print("  3. Full version only")
    print("  4. Latest delta only")
    print("  5. Custom (enter your own options)")
    print("  0. Back to main menu")
    print()

    try:
        choice = input("Enter choice [0-5]: ").strip()
    except EOFError:
        return

    if choice == "0":
        return

    # Map choices to CLI arguments
    args_map = {
        "1": ["--full", "--delta"],
        "2": ["--delta", "--all-deltas"],
        "3": ["--full"],
        "4": ["--delta"],
    }

    if choice in args_map:
        sys.argv = ["download_nsrl.py"] + args_map[choice]
        from nsrl_downloader.cli import main
        main()
    elif choice == "5":
        print()
        print("Enter additional options (e.g., --categories modern --minimal):")
        try:
            custom = input("> ").strip()
        except EOFError:
            return
        if custom:
            sys.argv = ["download_nsrl.py"] + custom.split()
            from nsrl_downloader.cli import main
            main()
    else:
        print("Invalid choice")


def run_merger_interactive() -> None:
    """Run the merger in interactive mode."""
    print()
    print("Merge Options:")
    print("  1. Merge all categories")
    print("  2. Merge specific categories")
    print("  0. Back to main menu")
    print()

    try:
        choice = input("Enter choice [0-2]: ").strip()
    except EOFError:
        return

    if choice == "0":
        return

    if choice == "1":
        sys.argv = ["download_nsrl.py", "--merge"]
        from nsrl_downloader.cli import main
        main()
    elif choice == "2":
        print()
        print("Available categories: modern, legacy, android, ios")
        try:
            cats = input("Enter categories (space-separated): ").strip()
        except EOFError:
            return
        if cats:
            sys.argv = ["download_nsrl.py", "--merge", "--categories"] + cats.split()
            from nsrl_downloader.cli import main
            main()
    else:
        print("Invalid choice")


def run_exporter_interactive() -> None:
    """Run the exporter in interactive mode."""
    print()
    print("Export Options:")
    print("  1. Export all merged databases")
    print("  2. Export specific categories")
    print("  0. Back to main menu")
    print()

    try:
        choice = input("Enter choice [0-2]: ").strip()
    except EOFError:
        return

    if choice == "0":
        return

    if choice == "1":
        sys.argv = ["download_nsrl.py", "--export"]
    elif choice == "2":
        print()
        print("Available categories: modern, legacy, android, ios")
        try:
            cats = input("Enter categories (space-separated): ").strip()
        except EOFError:
            return
        if not cats:
            return
        sys.argv = ["download_nsrl.py", "--export", "--categories"] + cats.split()
    else:
        print("Invalid choice")
        return

    # Ask which hash types to export
    ht_args = prompt_hash_types()
    if ht_args is None:
        return
    sys.argv.extend(ht_args)

    from nsrl_downloader.cli import main
    main()


def run_list() -> None:
    """Run the list command."""
    sys.argv = ["download_nsrl.py", "--list"]
    from nsrl_downloader.cli import main
    main()


def run_inventory() -> None:
    """Run the inventory command."""
    sys.argv = ["download_nsrl.py", "--inventory"]
    from nsrl_downloader.cli import main
    main()


def show_help() -> None:
    """Show help for the CLI."""
    print()
    print("=" * 60)
    print("COMMAND-LINE OPTIONS")
    print("=" * 60)
    sys.argv = ["download_nsrl.py", "--help"]
    try:
        from nsrl_downloader.cli import main
        main()
    except SystemExit:
        pass


def interactive_menu() -> None:
    """Run the interactive menu loop."""
    while True:
        print_menu()
        choice = get_choice()

        if choice == "0":
            print("\nGoodbye!")
            sys.exit(0)
        elif choice == "1":
            run_complete_workflow()
        elif choice == "2":
            run_downloader_interactive()
        elif choice == "3":
            run_merger_interactive()
        elif choice == "4":
            run_exporter_interactive()
        elif choice == "5":
            run_list()
        elif choice == "6":
            run_inventory()
        elif choice == "7":
            show_help()
        else:
            print("\nInvalid choice. Please enter 0-7.")


def main() -> None:
    """Main entry point with menu or CLI pass-through."""
    # If arguments provided, pass through to CLI
    if len(sys.argv) > 1:
        from nsrl_downloader.cli import main as cli_main
        cli_main()
    else:
        # No arguments - show interactive menu
        interactive_menu()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        print("\n\nInterrupted by user")
        sys.exit(130)
