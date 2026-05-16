#!/usr/bin/env python3
"""
Onion Scraper — Tor-Aware Directory Listing Downloader
Resume-capable · Duplicate-safe · Progress-tracked
Auto-detects Tor Browser (9150) and Tor Service (9050)

Install:  pip install requests[socks] beautifulsoup4 rich lxml PySocks
Run:      python onion_scraper.py   OR   double-click run.bat
"""

import os, sys, json, time, signal, socket, threading
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote

# ── dependency check ──────────────────────────────────────────────────────────
try:
    import requests
    from bs4 import BeautifulSoup
    from rich.console import Console
    from rich.panel import Panel
    from rich.progress import (
        Progress, SpinnerColumn, BarColumn, TextColumn,
        DownloadColumn, TransferSpeedColumn, TimeRemainingColumn,
    )
    from rich.table import Table
    from rich.prompt import Prompt, Confirm, IntPrompt
    from rich.rule import Rule
    from rich.columns import Columns
    from rich.text import Text
    from rich import box
    from rich.padding import Padding
    from rich.align import Align
    from rich.live import Live
except ImportError:
    print("\n  Missing libraries — please run:  install.bat\n")
    sys.exit(1)

# ── globals ───────────────────────────────────────────────────────────────────
console       = Console(highlight=False)
_stop         = threading.Event()
CHUNK         = 65536            # 64 KB
TIMEOUT       = 60
STATE_FILE    = ".scraper_state.json"
UA            = "Mozilla/5.0 (Windows NT 10.0; rv:109.0) Gecko/20100101 Firefox/115.0"

# Tor Browser uses 9150; standalone Tor daemon uses 9050
TOR_PORTS     = [9150, 9050]

# ── theme colours ─────────────────────────────────────────────────────────────
C_BRAND   = "bright_green"
C_DIM     = "grey50"
C_ACCENT  = "cyan"
C_WARN    = "yellow"
C_ERR     = "bright_red"
C_OK      = "bright_green"
C_STEP    = "bold white"
C_BORDER  = "green"


# ══════════════════════════════════════════════════════════════════════════════
#  BANNER
# ══════════════════════════════════════════════════════════════════════════════
def show_banner():
    console.clear()
    art = Text(justify="center")
    art.append(
        "  █▀▀█ █▀▀▄ ░▀░ █▀▀█ █▀▀▄\n"
        "  █░░█ █░░█ ▀█▀ █░░█ █░░█\n"
        "  ▀▀▀▀ ▀  ▀ ▀▀▀ ▀▀▀▀ ▀  ▀\n",
        style=C_BRAND + " bold"
    )
    art.append(
        "  S C R A P E R\n",
        style="bold " + C_ACCENT
    )
    art.append(
        "  Tor-Aware Directory Downloader\n"
        "  Resume-Capable  ·  Duplicate-Safe  ·  Progress-Tracked",
        style=C_DIM
    )

    console.print()
    console.print(Panel(
        Align(art, align="center"),
        border_style=C_BORDER,
        padding=(1, 4),
        expand=False,
    ), justify="center")
    console.print()


# ══════════════════════════════════════════════════════════════════════════════
#  STEP HEADER
# ══════════════════════════════════════════════════════════════════════════════
def step(n: int, title: str):
    console.print()
    console.print(Rule(
        f"[{C_DIM}]Step {n}[/{C_DIM}]  [{C_STEP}]{title}[/{C_STEP}]",
        style=C_DIM,
        align="left",
    ))
    console.print()


def ok(msg):   console.print(f"  [{C_OK}]✔[/{C_OK}]  {msg}")
def warn(msg): console.print(f"  [{C_WARN}]⚠[/{C_WARN}]  {msg}")
def info(msg): console.print(f"  [{C_ACCENT}]ℹ[/{C_ACCENT}]  {msg}")

def err_panel(title: str, body: str):
    console.print(Panel(
        body,
        title=f"[bold {C_ERR}]{title}[/bold {C_ERR}]",
        border_style=C_ERR,
        padding=(0, 2),
    ))


# ══════════════════════════════════════════════════════════════════════════════
#  TOR AUTO-DETECTION
# ══════════════════════════════════════════════════════════════════════════════
def _port_open(port: int, host: str = "127.0.0.1", timeout: float = 2.0) -> bool:
    """Quick TCP probe — does not need Tor running to test."""
    try:
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def _make_session(port: int) -> requests.Session:
    s = requests.Session()
    s.proxies = {
        "http":  f"socks5h://127.0.0.1:{port}",
        "https": f"socks5h://127.0.0.1:{port}",
    }
    s.headers.update({"User-Agent": UA})
    s.timeout = TIMEOUT
    return s


def detect_tor_port() -> tuple[int | None, requests.Session | None]:
    """
    Try Tor Browser (9150) then Tor daemon (9050).
    Returns (port, session) or (None, None).
    """
    with Progress(
        SpinnerColumn("dots", style=C_BRAND),
        TextColumn("[progress.description]{task.description}"),
        console=console,
        transient=True,
    ) as prog:
        t = prog.add_task("Scanning for Tor proxy …", total=None)

        for port in TOR_PORTS:
            prog.update(t, description=f"Probing port [cyan]{port}[/cyan] …")
            time.sleep(0.3)

            if not _port_open(port):
                continue

            # Port is open — verify it speaks SOCKS5 by hitting Tor check
            try:
                prog.update(t, description=f"Port [cyan]{port}[/cyan] open — verifying …")
                sess = _make_session(port)
                resp = sess.get(
                    "https://check.torproject.org/api/ip",
                    timeout=25,
                )
                if resp.status_code == 200:
                    prog.stop()
                    return port, sess
            except Exception:
                pass

    return None, None


def check_tor_step() -> tuple[int, requests.Session]:
    """
    Step 1 — show Tor detection UI.
    Returns (port, session). Exits if user cancels.
    """
    step(1, "Tor Connection")

    port, sess = detect_tor_port()

    if port:
        label = "[bold]Tor Browser[/bold]" if port == 9150 else "[bold]Tor Daemon[/bold]"
        ok(f"Connected via {label}  [dim](SOCKS5 port [cyan]{port}[/cyan])[/dim]")
        try:
            data = sess.get("https://check.torproject.org/api/ip", timeout=20).json()
            ip   = data.get("IP", "?")
            ok(f"Exit node IP: [{C_ACCENT}]{ip}[/{C_ACCENT}]")
        except Exception:
            pass
        console.print()
        return port, sess

    # ── Not found automatically ───────────────────────────────────────────────
    console.print(Panel(
        f"  [{C_WARN}]Could not auto-detect Tor.[/{C_WARN}]\n\n"
        "  Common causes inside a VM:\n\n"
        f"  [{C_ACCENT}]•[/{C_ACCENT}] Tor Browser uses port [bold]9150[/bold] — not 9050\n"
        f"  [{C_ACCENT}]•[/{C_ACCENT}] Confirm Tor Browser is open and fully connected\n"
        f"  [{C_ACCENT}]•[/{C_ACCENT}] Check that no firewall blocks [bold]127.0.0.1:9150[/bold]\n"
        f"  [{C_ACCENT}]•[/{C_ACCENT}] Inside a VM, Tor must run [bold]inside the VM[/bold] (not the host)",
        title=f"[{C_WARN}]Tor Not Found[/{C_WARN}]",
        border_style=C_WARN,
        padding=(0, 2),
    ))
    console.print()

    # Let user try a custom port or continue without Tor
    choice = Prompt.ask(
        f"  [{C_BRAND}]Options[/{C_BRAND}]",
        choices=["retry", "custom", "skip"],
        default="retry",
        show_choices=True,
    )

    if choice == "retry":
        return check_tor_step()

    if choice == "custom":
        custom_port = IntPrompt.ask(
            f"  [{C_BRAND}]Enter SOCKS5 port[/{C_BRAND}]",
            default=9150,
        )
        sess = _make_session(custom_port)
        ok(f"Using custom port [cyan]{custom_port}[/cyan] — skipping verification")
        console.print()
        return custom_port, sess

    # skip
    warn("Skipping Tor check — continuing without verification")
    console.print()
    default_port = 9150
    return default_port, _make_session(default_port)


# ══════════════════════════════════════════════════════════════════════════════
#  URL HELPERS
# ══════════════════════════════════════════════════════════════════════════════
def clean_url(raw: str) -> str:
    raw = raw.strip()
    if not raw.startswith(("http://", "https://")):
        raw = "http://" + raw
    return raw


def url_to_path(base_url: str, file_url: str, dl_dir: Path) -> Path:
    parsed   = urlparse(file_url)
    rel      = unquote(parsed.path).lstrip("/")
    return dl_dir / rel


def is_dir_url(url: str) -> bool:
    return urlparse(url).path.endswith("/")


def same_host(a: str, b: str) -> bool:
    return urlparse(a).netloc == urlparse(b).netloc


def is_nav_link(href: str) -> bool:
    """True if this is a sort/parent navigation link to skip."""
    low = href.lower().strip()
    return (
        not href
        or href.startswith("#")
        or low.startswith("?c=")
        or low.startswith("?o=")
        or low in ("..", "/", ".")
        or "://javascript" in low
    )


# ══════════════════════════════════════════════════════════════════════════════
#  DIRECTORY LISTING
# ══════════════════════════════════════════════════════════════════════════════
DIR_SIGNALS = [
    "index of /", "directory listing", "directory of /",
    "[to parent directory]", "[parentdir]",
]


def is_dir_listing(resp: requests.Response) -> bool:
    ct = resp.headers.get("Content-Type", "")
    if "text/html" not in ct:
        return False
    snippet = resp.text[:5000].lower()
    return any(s in snippet for s in DIR_SIGNALS)


def parse_links(page_url: str, html: str) -> list[tuple[str, bool]]:
    """Return [(url, is_directory), …] found in a directory listing."""
    soup  = BeautifulSoup(html, "lxml")
    base  = urlparse(page_url).path
    out   = []

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if is_nav_link(href):
            continue

        full = urljoin(page_url, href)

        if not same_host(page_url, full):
            continue

        # Don't crawl above the starting path
        link_path = urlparse(full).path
        if not link_path.startswith(base):
            continue

        out.append((full, is_dir_url(full)))

    return out


# ══════════════════════════════════════════════════════════════════════════════
#  STATE (resume support)
# ══════════════════════════════════════════════════════════════════════════════
def load_state(dl_dir: Path) -> dict:
    p = dl_dir / STATE_FILE
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception:
            pass
    return {"visited": [], "downloaded": {}}


def save_state(dl_dir: Path, state: dict):
    p = dl_dir / STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=2), encoding="utf-8")


# ══════════════════════════════════════════════════════════════════════════════
#  FILE DOWNLOADER  (resume via HTTP Range)
# ══════════════════════════════════════════════════════════════════════════════
def download_file(
    sess: requests.Session,
    url: str,
    dest: Path,
    progress: Progress,
    state: dict,
    dl_dir: Path,
) -> bool:

    existing = dest.stat().st_size if dest.exists() else 0

    # HEAD to get size + range support
    total, accepts_range = 0, False
    try:
        h = sess.head(url, timeout=20, allow_redirects=True)
        total         = int(h.headers.get("Content-Length", 0))
        accepts_range = "bytes" in h.headers.get("Accept-Ranges", "")
    except Exception:
        pass

    # Already complete?
    if total and existing == total:
        state["downloaded"][url] = {"size": existing, "path": str(dest)}
        return True

    # Resume?
    headers, mode, start = {}, "wb", 0
    if existing and accepts_range:
        headers["Range"] = f"bytes={existing}-"
        mode, start      = "ab", existing

    fname  = dest.name[:50]
    task   = progress.add_task(f"[{C_ACCENT}]{fname}[/{C_ACCENT}]",
                               total=total or None, completed=start)
    dest.parent.mkdir(parents=True, exist_ok=True)

    try:
        with sess.get(url, headers=headers, stream=True, timeout=TIMEOUT) as resp:
            resp.raise_for_status()
            with open(dest, mode) as fh:
                for chunk in resp.iter_content(chunk_size=CHUNK):
                    if _stop.is_set():
                        progress.remove_task(task)
                        return False
                    if chunk:
                        fh.write(chunk)
                        progress.advance(task, len(chunk))

        state["downloaded"][url] = {"size": dest.stat().st_size, "path": str(dest)}
        save_state(dl_dir, state)
        progress.remove_task(task)
        return True

    except Exception as e:
        progress.remove_task(task)
        warn(f"Failed [{C_ERR}]{dest.name}[/{C_ERR}] — {e}")
        return False


# ══════════════════════════════════════════════════════════════════════════════
#  CRAWLER
# ══════════════════════════════════════════════════════════════════════════════
def crawl(
    sess: requests.Session,
    url: str,
    dl_dir: Path,
    state: dict,
    progress: Progress,
    outer,
    depth: int = 0,
    counts: dict = None,
):
    if _stop.is_set() or url in state["visited"]:
        return

    state["visited"].append(url)
    save_state(dl_dir, state)

    pad = "  " * depth

    try:
        resp = sess.get(url, timeout=TIMEOUT)
        resp.raise_for_status()
    except Exception as e:
        warn(f"{pad}Skipped {url} — {e}")
        return

    if is_dir_listing(resp):
        console.print(f"{pad}[{C_BRAND}]📂[/{C_BRAND}]  [{C_DIM}]{url}[/{C_DIM}]")
        links = parse_links(url, resp.text)

        for child_url, child_is_dir in links:
            if _stop.is_set():
                break
            if child_is_dir:
                crawl(sess, child_url, dl_dir, state, progress,
                      outer, depth + 1, counts)
            else:
                if child_url in state["downloaded"]:
                    counts["skipped"] += 1
                    progress.advance(outer, 1)
                    continue
                dest = url_to_path(url, child_url, dl_dir)
                console.print(
                    f"{pad}  [{C_DIM}]⬇  {Path(child_url).name}[/{C_DIM}]"
                )
                ok_ = download_file(sess, child_url, dest, progress, state, dl_dir)
                counts["ok" if ok_ else "err"] += 1
                progress.advance(outer, 1)
    else:
        # Single file
        if url not in state["downloaded"]:
            dest = url_to_path(url, url, dl_dir)
            ok_  = download_file(sess, url, dest, progress, state, dl_dir)
            counts["ok" if ok_ else "err"] += 1
            progress.advance(outer, 1)
        else:
            counts["skipped"] += 1


# ══════════════════════════════════════════════════════════════════════════════
#  MAIN
# ══════════════════════════════════════════════════════════════════════════════
def main():
    signal.signal(signal.SIGINT, lambda *_: (
        _stop.set(),
        console.print(f"\n\n  [{C_WARN}]⏸  Paused — re-run to resume where you left off.[/{C_WARN}]\n"),
    ))

    show_banner()

    # ── Step 1: Tor ───────────────────────────────────────────────────────────
    port, sess = check_tor_step()

    # ── Step 2: URL ───────────────────────────────────────────────────────────
    step(2, "Target URL")
    console.print(
        f"  Enter the [{C_ACCENT}].onion[/{C_ACCENT}] URL of the directory you want to download.\n"
        f"  [{C_DIM}]Example: http://example.onion/files/[/{C_DIM}]\n"
    )
    raw = Prompt.ask(f"  [{C_BRAND}]URL[/{C_BRAND}]").strip()
    if not raw:
        err_panel("No URL", "Please enter a URL and try again.")
        sys.exit(1)

    target = clean_url(raw)
    # Strip Apache sort params so we crawl the base directory
    from urllib.parse import urlunparse, parse_qs
    pu = urlparse(target)
    target_clean = urlunparse(pu._replace(query=""))
    ok(f"Target: [{C_ACCENT}]{target_clean}[/{C_ACCENT}]")
    console.print()

    # ── Step 3: Verify ────────────────────────────────────────────────────────
    step(3, "Verifying URL")

    with Progress(SpinnerColumn("dots", style=C_BRAND),
                  TextColumn("{task.description}"),
                  console=console, transient=True) as pr:
        pr.add_task(f"Connecting to [{C_ACCENT}]{urlparse(target_clean).netloc}[/{C_ACCENT}] …",
                    total=None)
        try:
            test = sess.get(target_clean, timeout=TIMEOUT)
            test.raise_for_status()
        except Exception as e:
            pr.stop()
            err_panel(
                "Connection Failed",
                f"  [{C_ERR}]{e}[/{C_ERR}]\n\n"
                f"  [{C_ACCENT}]Tip:[/{C_ACCENT}] Make sure Tor Browser is open "
                f"and fully connected (green onion icon)\n"
                f"  and that the .onion address is correct.",
            )
            sys.exit(1)

    if is_dir_listing(test):
        ok(f"[bold {C_OK}]Directory listing detected[/bold {C_OK}] — ready to scrape!")
    else:
        warn("Page doesn't look like a standard directory listing — will try anyway.")
    console.print()

    # ── Step 4: Save location ─────────────────────────────────────────────────
    step(4, "Download Folder")
    default_dir = str(Path.cwd() / "downloads")
    dl_str  = Prompt.ask(f"  [{C_BRAND}]Save files to[/{C_BRAND}]", default=default_dir)
    dl_dir  = Path(dl_str).expanduser().resolve()
    dl_dir.mkdir(parents=True, exist_ok=True)
    ok(f"Folder: [{C_ACCENT}]{dl_dir}[/{C_ACCENT}]")
    console.print()

    # ── Step 5: Resume state ──────────────────────────────────────────────────
    state = load_state(dl_dir)
    prev_dl  = len(state["downloaded"])
    prev_vis = len(state["visited"])

    if prev_dl or prev_vis:
        console.print(Panel(
            f"  [{C_WARN}]Resume session detected[/{C_WARN}]\n\n"
            f"  [{C_ACCENT}]✔[/{C_ACCENT}]  {prev_vis} director{'ies' if prev_vis != 1 else 'y'} already visited\n"
            f"  [{C_ACCENT}]✔[/{C_ACCENT}]  {prev_dl} file{'s' if prev_dl != 1 else ''} already downloaded\n\n"
            f"  Continuing from where you left off …",
            border_style=C_WARN,
            title=f"[bold {C_WARN}]↩  Resume Mode[/bold {C_WARN}]",
            padding=(0, 2),
        ))
    else:
        info("No previous session found — starting fresh.")
    console.print()

    # ── Step 6: Download ──────────────────────────────────────────────────────
    step(5, "Downloading")

    counts = {"ok": 0, "skipped": 0, "err": 0}

    with Progress(
        SpinnerColumn("dots2", style=C_BRAND),
        TextColumn("[progress.description]{task.description}", no_wrap=False),
        BarColumn(bar_width=28, style=C_DIM, complete_style=C_BRAND),
        DownloadColumn(),
        TransferSpeedColumn(),
        TimeRemainingColumn(),
        console=console,
        expand=True,
    ) as progress:
        outer = progress.add_task(
            f"[bold {C_BRAND}]Overall[/bold {C_BRAND}]", total=None
        )
        crawl(
            sess=sess, url=target_clean, dl_dir=dl_dir,
            state=state, progress=progress,
            outer=outer, depth=0, counts=counts,
        )

    # ── Summary ───────────────────────────────────────────────────────────────
    console.print()
    console.print(Rule(f"[{C_DIM}]Complete[/{C_DIM}]", style=C_DIM))
    console.print()

    tbl = Table(box=box.ROUNDED, border_style=C_BORDER,
                show_header=False, padding=(0, 3), expand=False)
    tbl.add_column("Label", style="bold")
    tbl.add_column("Value", justify="right")

    tbl.add_row(f"[{C_OK}]✔  Downloaded[/{C_OK}]",  f"[{C_OK}]{counts['ok']}[/{C_OK}]")
    tbl.add_row(f"[{C_DIM}]⏭  Skipped[/{C_DIM}]",   f"[{C_DIM}]{counts['skipped']}[/{C_DIM}]")
    tbl.add_row(f"[{C_ERR}]✘  Errors[/{C_ERR}]",    f"[{C_ERR}]{counts['err']}[/{C_ERR}]")
    tbl.add_row(f"[{C_ACCENT}]📁  Saved to[/{C_ACCENT}]",
                f"[{C_ACCENT}]{dl_dir}[/{C_ACCENT}]")

    console.print(Align(tbl, align="left"))
    console.print()

    if _stop.is_set():
        console.print(
            f"  [{C_WARN}]Session paused.[/{C_WARN}]  "
            f"[{C_DIM}]Re-run to continue from where you left off.[/{C_DIM}]\n"
        )
    else:
        console.print(
            f"  [{C_OK}]All done![/{C_OK}]  "
            f"[{C_DIM}]Files saved to[/{C_DIM}] [{C_ACCENT}]{dl_dir}[/{C_ACCENT}]\n"
        )


if __name__ == "__main__":
    main()
