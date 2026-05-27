#!/usr/bin/env python3
"""Interactive terminal disk-usage dashboard."""

import os
import sys
import curses
import shutil
from pathlib import Path

try:
    from rich.console import Console
    from rich.table import Table
    from rich.text import Text
    from rich.panel import Panel
    from rich.columns import Columns
    from rich import box
except ImportError:
    sys.exit("Missing dependency: pip3 install rich")

console = Console()

# ── helpers ──────────────────────────────────────────────────────────────────

def human(n):
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024:
            return f"{n:.1f} {unit}"
        n /= 1024
    return f"{n:.1f} PB"

def bar(used, total, width=20):
    if total == 0:
        return "[dim]" + "─" * width + "[/dim]"
    ratio = min(used / total, 1.0)
    filled = int(ratio * width)
    pct = ratio * 100
    color = "green" if pct < 70 else "yellow" if pct < 90 else "red"
    return f"[{color}]{'█' * filled}[/{color}][dim]{'░' * (width - filled)}[/dim]"

def scan_dir(path):
    """Return list of (size_bytes, path) for immediate children, sorted desc."""
    path = Path(path)
    items = []
    try:
        for entry in path.iterdir():
            try:
                if entry.is_symlink():
                    continue
                if entry.is_dir():
                    size = sum(
                        f.stat().st_size
                        for f in entry.rglob("*")
                        if f.is_file() and not f.is_symlink()
                    )
                else:
                    size = entry.stat().st_size
                items.append((size, entry))
            except (PermissionError, OSError):
                pass
    except (PermissionError, OSError) as e:
        console.print(f"[red]Cannot read {path}: {e}[/red]")
    items.sort(reverse=True)
    return items

def disk_info(path):
    usage = shutil.disk_usage(path)
    return usage.used, usage.total

# ── display ──────────────────────────────────────────────────────────────────

DEFAULT_ROOTS = [
    "/Volumes/Media",
    str(Path.home()),
    "/",
]

def pick_root():
    """Let user choose a starting directory."""
    candidates = [p for p in DEFAULT_ROOTS if Path(p).exists()]
    # Always add cwd if not already there
    cwd = os.getcwd()
    if cwd not in candidates:
        candidates.insert(0, cwd)

    console.print(Panel("[bold cyan]Disk Usage Dashboard[/bold cyan]", expand=False))
    console.print()

    for i, p in enumerate(candidates):
        label = ""
        if p == "/Volumes/Media":
            label = "  [dim](RAID volume)[/dim]"
        elif p == str(Path.home()):
            label = "  [dim](home)[/dim]"
        console.print(f"  [yellow]{i + 1}[/yellow]  {p}{label}")

    console.print(f"  [yellow]{len(candidates) + 1}[/yellow]  Enter a custom path")
    console.print()

    while True:
        choice = console.input("[bold]Choose a root ([cyan]1[/cyan]-[cyan]" +
                               str(len(candidates) + 1) + "[/cyan]) > [/bold]").strip()
        if choice.isdigit():
            idx = int(choice) - 1
            if 0 <= idx < len(candidates):
                return candidates[idx]
            if idx == len(candidates):
                custom = console.input("Path: ").strip()
                if Path(custom).exists():
                    return custom
                console.print("[red]Path not found.[/red]")
        else:
            console.print("[red]Invalid choice.[/red]")

def render(path, items, disk_used, disk_total, filter_text="", sort_by="size"):
    """Render the dashboard for the current directory."""
    console.clear()

    # Header
    header = Text()
    header.append("  Disk Usage Dashboard", style="bold cyan")
    header.append("   q", style="bold yellow")
    header.append(" quit  ", style="dim")
    header.append("u", style="bold yellow")
    header.append(" up  ", style="dim")
    header.append("/", style="bold yellow")
    header.append(" filter  ", style="dim")
    header.append("s", style="bold yellow")
    header.append(" sort (size/name)  ", style="dim")
    header.append("Enter", style="bold yellow")
    header.append(" open dir", style="dim")
    console.print(header)
    console.print()

    # Volume bar
    pct = disk_used / disk_total * 100 if disk_total else 0
    b = bar(disk_used, disk_total, 30)
    console.print(
        f"  [bold]Volume[/bold] {path}   "
        f"{b}  [bold]{pct:.1f}%[/bold]  "
        f"{human(disk_used)} / {human(disk_total)}"
    )
    console.print()

    # Filter notice
    visible = [(s, p) for s, p in items if filter_text.lower() in p.name.lower()]
    if filter_text:
        console.print(f"  [yellow]Filter:[/yellow] [bold]{filter_text}[/bold]"
                      f"  ({len(visible)} of {len(items)} items)   "
                      "[dim]Backspace to clear[/dim]")
        console.print()

    # Table
    table = Table(box=box.SIMPLE, show_header=True, header_style="bold magenta",
                  expand=True, pad_edge=True)
    table.add_column("#", style="dim", width=4, no_wrap=True)
    table.add_column("Name", style="", ratio=4)
    table.add_column("Type", width=6, no_wrap=True)
    table.add_column("Size", justify="right", width=10, no_wrap=True)
    table.add_column("Share of disk", ratio=2)

    max_size = visible[0][0] if visible else 1

    for i, (size, entry) in enumerate(visible[:40], 1):
        is_dir = entry.is_dir()
        kind = "[blue]DIR[/blue]" if is_dir else "[dim]FILE[/dim]"
        name = ("[bold blue]" if is_dir else "") + entry.name + ("[/bold blue]" if is_dir else "")
        size_bar = bar(size, disk_total, 16)
        table.add_row(str(i), name, kind, human(size), size_bar)

    console.print(table)

    if len(visible) > 40:
        console.print(f"  [dim]… and {len(visible) - 40} more (use filter to narrow)[/dim]")

    console.print()
    return visible

def run_interactive(start_path):
    """Main interactive loop (no curses — pure rich + input)."""
    path = Path(start_path).resolve()
    filter_text = ""
    sort_by = "size"

    while True:
        console.print(f"  [dim]Scanning {path} …[/dim]", end="\r")
        items = scan_dir(path)
        if sort_by == "name":
            items.sort(key=lambda x: x[1].name.lower())

        try:
            disk_used, disk_total = disk_info(path)
        except OSError:
            disk_used, disk_total = 0, 1

        visible = render(path, items, disk_used, disk_total, filter_text, sort_by)

        # Prompt
        prompt = (
            f"  [bold green]▶[/bold green] [dim]{path}[/dim]  "
            "(number to open, [yellow]u[/yellow]=up, "
            "[yellow]/[/yellow]=filter, [yellow]s[/yellow]=sort, [yellow]q[/yellow]=quit) > "
        )
        try:
            cmd = console.input(prompt).strip()
        except (EOFError, KeyboardInterrupt):
            break

        if cmd.lower() == "q":
            break
        elif cmd.lower() == "u":
            if path.parent != path:
                path = path.parent
            filter_text = ""
        elif cmd.lower() == "s":
            sort_by = "name" if sort_by == "size" else "size"
        elif cmd.startswith("/"):
            filter_text = cmd[1:]
        elif cmd == "":
            filter_text = ""
        elif cmd.isdigit():
            idx = int(cmd) - 1
            if 0 <= idx < len(visible):
                _, entry = visible[idx]
                if entry.is_dir():
                    path = entry
                    filter_text = ""
                else:
                    console.print(f"  [yellow]{entry.name}[/yellow] is a file ({human(visible[idx][0])}). Press Enter.")
                    console.input("")
        else:
            # Treat as filter shorthand
            filter_text = cmd

    console.print("\n[dim]Bye.[/dim]\n")

def main():
    if len(sys.argv) > 1:
        start = sys.argv[1]
        if not Path(start).exists():
            sys.exit(f"Path not found: {start}")
    else:
        start = pick_root()

    run_interactive(start)

if __name__ == "__main__":
    main()
