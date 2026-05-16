#!/usr/bin/env python3
"""
Onion Scraper v3 — Dark-Mode Tkinter GUI
Tor-aware directory downloader with retry, log saving, and summary report.

Requirements:  pip install requests[socks] beautifulsoup4 lxml PySocks
"""

import sys, os, re, json, time, socket, threading, queue
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path
from urllib.parse import urljoin, urlparse, unquote, urlunparse

# ── dependency guard ──────────────────────────────────────────────────────────
try:
    import requests
    from bs4 import BeautifulSoup
except ImportError:
    import tkinter as _tk, tkinter.messagebox as _mb
    _r = _tk.Tk(); _r.withdraw()
    _mb.showerror("Missing Libraries",
        "Run  install.bat  first to install:\n\n"
        "  requests[socks]  beautifulsoup4  lxml  PySocks")
    sys.exit(1)

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

# ═══════════════════════════════════════════════════════════════════
#  THEME
# ═══════════════════════════════════════════════════════════════════
BG       = "#0d1117"   # window bg
SURF     = "#161b22"   # card bg
SURF2    = "#21262d"   # input / lighter surface
BORDER   = "#30363d"
TEXT     = "#e6edf3"
DIM      = "#8b949e"
GREEN    = "#3fb950"
GREEN_D  = "#238636"   # darker green for buttons
BLUE     = "#58a6ff"
YELLOW   = "#d29922"
RED      = "#f85149"
RED_D    = "#da3633"
PURPLE   = "#bc8cff"
TEAL     = "#39d353"

FONT     = ("Segoe UI",  10)
FONT_SM  = ("Segoe UI",   9)
FONT_MD  = ("Segoe UI",  11)
FONT_B   = ("Segoe UI",  10, "bold")
FONT_MB  = ("Segoe UI",  11, "bold")
FONT_LB  = ("Segoe UI",  14, "bold")
MONO     = ("Consolas",  10)
MONO_SM  = ("Consolas",   9)

CHUNK        = 65536
TIMEOUT      = 60
STATE_FILE   = ".scraper_state.json"
HIST_FILE    = ".url_history.json"
UA           = ("Mozilla/5.0 (Windows NT 10.0; rv:109.0) "
                "Gecko/20100101 Firefox/115.0")
TOR_PORTS    = [9150, 9050]
RETRY_DELAYS = [10, 30, 60, 120]   # seconds between retries — Tor needs time to build circuits
MAX_RETRIES  = 4


# ═══════════════════════════════════════════════════════════════════
#  CUSTOM WIDGETS
# ═══════════════════════════════════════════════════════════════════
def _lighten(hex_color: str, amt: int = 18) -> str:
    try:
        h = hex_color.lstrip("#")
        r, g, b = int(h[0:2],16), int(h[2:4],16), int(h[4:6],16)
        return f"#{min(255,r+amt):02x}{min(255,g+amt):02x}{min(255,b+amt):02x}"
    except Exception:
        return hex_color


class Btn(tk.Frame):
    """Flat dark button with hover + disabled state."""
    def __init__(self, parent, text, command=None,
                 color=SURF2, fg=TEXT, font=FONT,
                 padx=14, pady=7, width=None, **kw):
        super().__init__(parent, bg=color, cursor="hand2",
                         highlightthickness=1,
                         highlightbackground=BORDER, **kw)
        self._col   = color
        self._hover = _lighten(color)
        self._cmd   = command
        self._active = True
        lkw = dict(text=text, bg=color, fg=fg, font=font,
                   padx=padx, pady=pady, cursor="hand2")
        if width:
            lkw["width"] = width
        self._lbl = tk.Label(self, **lkw)
        self._lbl.pack()
        for w in (self, self._lbl):
            w.bind("<Enter>",    self._enter)
            w.bind("<Leave>",    self._leave)
            w.bind("<Button-1>", self._click)

    def _enter(self, _):
        if self._active:
            self._lbl.configure(bg=self._hover); self.configure(bg=self._hover)
    def _leave(self, _):
        self._lbl.configure(bg=self._col); self.configure(bg=self._col)
    def _click(self, _):
        if self._active and self._cmd:
            self._cmd()
    def set_color(self, color):
        self._col = color; self._hover = _lighten(color)
        self._lbl.configure(bg=color); self.configure(bg=color)
    def set_text(self, text):
        self._lbl.configure(text=text)
    def enable(self):
        self._active = True
        self._lbl.configure(fg=TEXT, cursor="hand2")
        self.configure(cursor="hand2")
    def disable(self):
        self._active = False
        self._lbl.configure(fg=DIM, cursor="")
        self.configure(cursor="")


class Bar(tk.Canvas):
    """Rounded animated progress bar."""
    def __init__(self, parent, height=14, color=GREEN, **kw):
        super().__init__(parent, height=height, bg=SURF,
                         highlightthickness=0, **kw)
        self._col = color
        self._pct = 0.0
        self._r   = height // 2
        self._pulse_id = None
        self.bind("<Configure>", lambda _: self._draw())

    def set(self, pct: float):
        self._pct = max(0.0, min(1.0, pct))
        self._draw()

    def pulse(self):
        """Animate indeterminate 'working' state."""
        self._pct = -1.0   # sentinel
        self._pulse_pos = 0.0
        self._do_pulse()

    def stop_pulse(self):
        if self._pulse_id:
            try: self.after_cancel(self._pulse_id)
            except Exception: pass
            self._pulse_id = None
        self._pct = 0.0
        self._draw()

    def _do_pulse(self):
        self._pulse_pos = (self._pulse_pos + 0.03) % 1.2
        self._draw_pulse()
        self._pulse_id = self.after(40, self._do_pulse)

    def _draw_pulse(self):
        self.delete("all")
        W, H, r = self.winfo_width(), self.winfo_height(), self._r
        self._rr(0, 0, W, H, r, BORDER)  # track
        # moving highlight
        seg_w = max(2*r, int(W * 0.3))
        x1 = int((self._pulse_pos - 0.3) * W)
        x2 = x1 + seg_w
        x1c, x2c = max(0, x1), min(W, x2)
        if x2c > x1c:
            self._rr(x1c, 0, x2c, H, r, self._col)

    def _draw(self):
        self.delete("all")
        W, H, r = self.winfo_width(), self.winfo_height(), self._r
        self._rr(0, 0, W, H, r, BORDER)
        if self._pct > 0:
            fw = max(2*r, int(W * self._pct))
            self._rr(0, 0, fw, H, r, self._col)

    def _rr(self, x1, y1, x2, y2, r, fill):
        self.create_arc(x1,y1,x1+2*r,y2, start=90,  extent=180, fill=fill, outline="")
        self.create_arc(x2-2*r,y1,x2,y2, start=270, extent=180, fill=fill, outline="")
        self.create_rectangle(x1+r,y1,x2-r,y2, fill=fill, outline="")


def hsep(parent, pad=(4, 6)):
    tk.Frame(parent, bg=BORDER, height=1).pack(fill="x", pady=pad)


def card(parent, **kw) -> tk.Frame:
    return tk.Frame(parent, bg=SURF, padx=14, pady=12,
                    highlightthickness=1,
                    highlightbackground=BORDER, **kw)


# ═══════════════════════════════════════════════════════════════════
#  SCRAPER BACKEND
# ═══════════════════════════════════════════════════════════════════
DIR_SIGNALS = [
    "index of /", "directory listing", "directory of /",
    "[to parent directory]", "[parentdir]",
    "?c=n&o=", "?c=m&o=",
    "data browser", "file name", "parent directory/", "file size",
]


def _port_open(port: int) -> bool:
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=2):
            return True
    except OSError:
        return False


def _make_session(port: int) -> requests.Session:
    s = requests.Session()
    s.proxies = {"http":  f"socks5h://127.0.0.1:{port}",
                 "https": f"socks5h://127.0.0.1:{port}"}
    s.headers.update({"User-Agent": UA})
    s.timeout = TIMEOUT
    return s


def _is_nav(href: str) -> bool:
    low = href.lower().strip()
    return (not href or href.startswith("#")
            or href.startswith("mailto:") or href.startswith("javascript:")
            or low.startswith("?c=") or low.startswith("?o=")
            or low.startswith("?sort")
            or low in ("..", "/", ".", "?"))


def _is_dir_listing(resp: requests.Response, url: str = "") -> bool:
    if "text/html" not in resp.headers.get("Content-Type", ""):
        return False
    if urlparse(url).path.endswith("/"):
        soup  = BeautifulSoup(resp.text[:10000], "lxml")
        hrefs = [a["href"].strip() for a in soup.find_all("a", href=True)
                 if not _is_nav(a["href"].strip())]
        if hrefs:
            return True
    return any(s in resp.text[:8000].lower() for s in DIR_SIGNALS)


def _parse_links(page_url: str, html: str) -> list:
    soup      = BeautifulSoup(html, "lxml")
    base_path = urlparse(page_url).path
    seen, out = set(), []
    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if _is_nav(href):
            continue
        full   = urljoin(page_url, href)
        parsed = urlparse(full)
        if parsed.netloc != urlparse(page_url).netloc:
            continue
        clean = urlunparse(parsed._replace(query="", fragment=""))
        if not parsed.path.startswith(base_path) or clean in seen:
            continue
        seen.add(clean)
        out.append((clean, parsed.path.endswith("/")))
    return out


def _parse_size_str(s: str) -> int:
    """Convert "1.2 MB", "456 KB", "3.5 GB" → bytes. Returns 0 on failure."""
    s = s.strip().upper()
    try:
        if "GB" in s:
            return int(float(re.sub(r"[^\d.]", "", s.split("GB")[0])) * 1_073_741_824)
        if "MB" in s:
            return int(float(re.sub(r"[^\d.]", "", s.split("MB")[0])) * 1_048_576)
        if "KB" in s:
            return int(float(re.sub(r"[^\d.]", "", s.split("KB")[0])) * 1_024)
        digits = re.sub(r"\D", "", s)
        if digits:
            return int(digits)
    except Exception:
        pass
    return 0


def _parse_listing(page_url: str, html: str) -> list:
    """
    Enhanced link parser that returns (url, is_dir, size_bytes, date_str) tuples.
    Tries to extract size + date from table cells (QData / Apache style).
    Falls back to plain anchor scanning if no table rows found.
    """
    soup      = BeautifulSoup(html, "lxml")
    base_path = urlparse(page_url).path
    seen, out = set(), []

    DATE_PAT = re.compile(
        r"\d{4}[-/]\d{2}[-/]\d{2}"     # 2024-05-01
        r"|\d{2}[-/]\w{3}[-/]\d{4}"    # 01-Jan-2024
        r"|\d{2}\.\d{2}\.\d{4}"         # 01.05.2024
    )

    def _accept(href: str, full: str, parsed) -> bool:
        if _is_nav(href):
            return False
        if parsed.netloc != urlparse(page_url).netloc:
            return False
        if not parsed.path.startswith(base_path):
            return False
        return True

    def _clean(parsed) -> str:
        return urlunparse(parsed._replace(query="", fragment=""))

    # ── table-row parsing (QData / IIS style) ─────────────
    rows = soup.find_all("tr")
    for row in rows:
        a = row.find("a", href=True)
        if not a:
            continue
        href   = a["href"].strip()
        full   = urljoin(page_url, href)
        parsed = urlparse(full)
        if not _accept(href, full, parsed):
            continue
        clean = _clean(parsed)
        if clean in seen:
            continue
        seen.add(clean)
        is_dir = parsed.path.endswith("/")

        size_bytes, date_str = 0, ""
        cells = row.find_all("td")
        for cell in cells:
            txt = cell.get_text(separator=" ", strip=True)
            if not txt or txt == a.get_text(strip=True):
                continue
            if DATE_PAT.search(txt) and not size_bytes:
                date_str = txt[:20]
            upper = txt.upper()
            if any(u in upper for u in ("KB", "MB", "GB")) and not size_bytes:
                size_bytes = _parse_size_str(txt)

        out.append((clean, is_dir, size_bytes, date_str))

    if out:
        return out

    # ── fallback: plain anchor scan ────────────────────────
    for a in soup.find_all("a", href=True):
        href   = a["href"].strip()
        full   = urljoin(page_url, href)
        parsed = urlparse(full)
        if not _accept(href, full, parsed):
            continue
        clean = _clean(parsed)
        if clean in seen:
            continue
        seen.add(clean)
        out.append((clean, parsed.path.endswith("/"), 0, ""))

    return out


def _load_state(dl_dir: Path) -> dict:
    p = dl_dir / STATE_FILE
    if p.exists():
        try:
            return json.loads(p.read_text("utf-8"))
        except Exception:
            pass
    return {"visited": [], "downloaded": {}, "failed": []}


def _save_state(dl_dir: Path, state: dict):
    p = dl_dir / STATE_FILE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=2), "utf-8")


def _url_to_path(file_url: str, dl_dir: Path) -> Path:
    rel = unquote(urlparse(file_url).path).lstrip("/")
    return dl_dir / rel


def _short_err(exc: Exception) -> str:
    s = str(exc)
    # Extract the core Windows/SOCKS error
    for marker in ("Failed to establish", "0x", "timed out", "refused"):
        idx = s.lower().find(marker.lower())
        if idx >= 0:
            return s[idx:idx+60].split(")")[0]
    return s[:80]


def _fmt_size(b: int) -> str:
    if b >= 1_073_741_824: return f"{b/1_073_741_824:.2f} GB"
    if b >= 1_048_576:     return f"{b/1_048_576:.1f} MB"
    if b >= 1_024:         return f"{b/1_024:.0f} KB"
    return f"{b} B"


def _fmt_speed(bps: float) -> str:
    if bps >= 1_048_576: return f"{bps/1_048_576:.1f} MB/s"
    if bps >= 1_024:     return f"{bps/1_024:.0f} KB/s"
    return f"{bps:.0f} B/s"


def _fmt_dur(secs: float) -> str:
    secs = int(secs)
    h, m, s = secs // 3600, (secs % 3600) // 60, secs % 60
    if h:   return f"{h}h {m:02d}m {s:02d}s"
    if m:   return f"{m}m {s:02d}s"
    return f"{s}s"


# ═══════════════════════════════════════════════════════════════════
#  SCRAPER THREAD
# ═══════════════════════════════════════════════════════════════════
class Scraper:
    def __init__(self, q: queue.Queue, stop: threading.Event,
                 sess: requests.Session, target: str,
                 dl_dir: Path, log_path: Path):
        self.q        = q
        self.stop     = stop
        self.sess     = sess
        self.target   = target
        self.dl_dir   = dl_dir
        self.log_path = log_path
        self.state    = _load_state(dl_dir)
        self.counts   = {"ok": 0, "skipped": 0, "err": 0,
                         "bytes": 0, "folders": 0}
        self._log_file = open(log_path, "a", encoding="utf-8")
        self._log("info", f"Session started: {datetime.now():%Y-%m-%d %H:%M:%S}")
        self._log("info", f"Target: {target}")

    def _log(self, level: str, text: str):
        ts  = datetime.now().strftime("%H:%M:%S")
        line = f"[{ts}] {text}"
        self.q.put({"type": "log", "level": level, "text": text})
        try:
            self._log_file.write(line + "\n")
            self._log_file.flush()
        except Exception:
            pass

    def _stats(self):
        self.q.put({"type": "stats", **self.counts})

    def run(self):
        """
        BFS crawler — visits all siblings at each level before going deeper.
        This ensures all top-level folders are queued before diving into any one.
        A shared circuit-recovery pause is used so that when Tor drops, ALL
        pending work waits for the circuit to come back rather than each URL
        independently burning through its own retry timers.
        """
        try:
            bfs = deque([(self.target, 0)])
            while bfs and not self.stop.is_set():
                url, depth = bfs.popleft()
                if url in self.state["visited"]:
                    continue

                resp = self._get_safe(url)
                if resp is None:
                    continue          # already logged + saved to failed

                self.state["visited"].append(url)
                _save_state(self.dl_dir, self.state)

                if _is_dir_listing(resp, url):
                    self.counts["folders"] += 1
                    self._log("dir", f"📂  {url}")
                    self.q.put({"type": "folder", "url": url})
                    links = _parse_links(url, resp.text)
                    if not links:
                        self._log("warn", "  (empty folder)")
                        continue
                    for child, is_dir in links:
                        if self.stop.is_set(): break
                        if is_dir:
                            bfs.append((child, depth + 1))   # BFS: queue, don't recurse
                        else:
                            self._download(child)
                elif not urlparse(url).path.endswith("/"):
                    self._download(url)

        finally:
            self._log("info", f"Session ended: {datetime.now():%Y-%m-%d %H:%M:%S}")
            self._log_file.close()
        self.q.put({"type": "done", **self.counts,
                    "failed": list(self.state.get("failed", []))})

    # ── circuit-recovery wait ─────────────────────────────
    def _wait_circuit(self) -> bool:
        """
        Block until Tor circuit is alive again (or stop is set).
        Tests against check.torproject.org every 15 s with backoff.
        Returns True when circuit is back, False if stopped.
        """
        wait = 15
        while not self.stop.is_set():
            for remaining in range(wait, 0, -1):
                if self.stop.is_set():
                    return False
                self.q.put({"type": "countdown",
                            "text": f"🔴 Tor circuit down — checking again in {remaining}s…"})
                time.sleep(1)
            try:
                self.sess.get("https://check.torproject.org/api/ip", timeout=15)
                self._log("ok", "✅ Tor circuit restored — resuming")
                self.q.put({"type": "countdown", "text": ""})
                return True
            except Exception:
                wait = min(wait * 2, 120)   # back off up to 2 min
        return False

    # ── safe GET (circuit-aware, with countdown) ──────────
    def _get_safe(self, url: str) -> "requests.Response | None":
        """
        Fetch url. On 0xf2 / connection error: call _wait_circuit() once
        to block until Tor is back, then do one final attempt.
        Returns None on permanent failure (already logged).
        """
        circuit_recovered = False
        for attempt in range(MAX_RETRIES + 1):
            try:
                return self.sess.get(url, timeout=TIMEOUT)
            except (requests.exceptions.ConnectionError,
                    requests.exceptions.ProxyError,
                    requests.exceptions.Timeout) as exc:
                err = _short_err(exc)

                # First failure: shared circuit-recovery wait
                if not circuit_recovered:
                    self._log("warn", f"  ↺ Circuit error — {err}")
                    if not self._wait_circuit():
                        break   # stopped
                    circuit_recovered = True
                    continue    # retry immediately after recovery

                # Subsequent failures: short countdown between attempts
                if attempt < MAX_RETRIES:
                    delay = RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)]
                    self._log("warn",
                        f"  ↺ Retry {attempt}/{MAX_RETRIES} in {delay}s — {err}")
                    for remaining in range(delay, 0, -1):
                        if self.stop.is_set(): break
                        self.q.put({"type": "countdown",
                                    "text": f"⏳ Retry {attempt}/{MAX_RETRIES}  ({remaining}s)…"})
                        time.sleep(1)
                    self.q.put({"type": "countdown", "text": ""})

        self._log("err", f"Cannot fetch: {url}")
        self.state.setdefault("failed", [])
        if url not in self.state["failed"]:
            self.state["failed"].append(url)
        self.counts["err"] += 1
        self._stats()
        _save_state(self.dl_dir, self.state)
        return None

    # ── file GET (reuses circuit-aware logic) ─────────────
    def _get(self, url: str, **kw) -> requests.Response:
        """Used by _download for streaming file transfers."""
        for attempt in range(MAX_RETRIES + 1):
            try:
                return self.sess.get(url, timeout=TIMEOUT, **kw)
            except (requests.exceptions.ConnectionError,
                    requests.exceptions.ProxyError,
                    requests.exceptions.Timeout) as exc:
                if attempt == 0:
                    self._log("warn", f"  ↺ File transfer circuit error — waiting…")
                    if not self._wait_circuit():
                        raise
                    continue
                if attempt < MAX_RETRIES:
                    delay = RETRY_DELAYS[min(attempt - 1, len(RETRY_DELAYS) - 1)]
                    for remaining in range(delay, 0, -1):
                        if self.stop.is_set(): raise exc
                        self.q.put({"type": "countdown",
                                    "text": f"⏳ File retry {attempt}/{MAX_RETRIES}  ({remaining}s)…"})
                        time.sleep(1)
                    self.q.put({"type": "countdown", "text": ""})
                else:
                    raise

    # ── download ──────────────────────────────────────────
    def _download(self, url: str):
        if self.stop.is_set():
            return
        if url in self.state["downloaded"]:
            self.counts["skipped"] += 1
            self._stats()
            return

        dest     = _url_to_path(url, self.dl_dir)
        existing = dest.stat().st_size if dest.exists() else 0
        fname    = dest.name

        # HEAD for size + range support
        total, can_resume = 0, False
        try:
            h = self.sess.head(url, timeout=20, allow_redirects=True)
            total      = int(h.headers.get("Content-Length", 0))
            can_resume = "bytes" in h.headers.get("Accept-Ranges", "")
        except Exception:
            pass

        if total and existing == total:
            self.counts["skipped"] += 1
            self.state["downloaded"][url] = {"size": existing, "path": str(dest)}
            _save_state(self.dl_dir, self.state)
            self._stats()
            return

        headers, mode, start = {}, "wb", 0
        if existing and can_resume:
            headers["Range"] = f"bytes={existing}-"
            mode, start      = "ab", existing

        size_str = f"  ({_fmt_size(total)})" if total else ""
        self._log("info", f"⬇  {fname}{size_str}")
        dest.parent.mkdir(parents=True, exist_ok=True)

        t0, done = time.time(), start
        try:
            with self._get(url, headers=headers, stream=True) as resp:
                resp.raise_for_status()
                with open(dest, mode) as fh:
                    for chunk in resp.iter_content(chunk_size=CHUNK):
                        if self.stop.is_set(): return
                        if chunk:
                            fh.write(chunk)
                            done += len(chunk)
                            dt    = time.time() - t0 or 0.001
                            speed = done / dt
                            self.q.put({"type": "file_prog",
                                        "name": fname, "done": done,
                                        "total": total, "speed": speed})

            final_size = dest.stat().st_size
            self.state["downloaded"][url] = {"size": final_size, "path": str(dest)}
            _save_state(self.dl_dir, self.state)
            self.counts["ok"]    += 1
            self.counts["bytes"] += final_size
            # remove from failed if it was there
            if url in self.state.get("failed", []):
                self.state["failed"].remove(url)
            self._log("ok", f"✔  {fname}  ({_fmt_size(final_size)})")

        except Exception as e:
            self.counts["err"] += 1
            self.state.setdefault("failed", []).append(url)
            self._log("err", f"✘  {fname}\n  {_short_err(e)}")

        _save_state(self.dl_dir, self.state)
        self._stats()

    # ── direct download (playbook mode) ───────────────────
    def run_direct(self, file_urls: list):
        """
        Download a specific list of file URLs with no crawling.
        Used by the Scan-First Playbook mode.
        """
        try:
            total = len(file_urls)
            self._log("info", f"▶  Playbook mode — downloading {total} selected file(s)")
            for i, url in enumerate(file_urls):
                if self.stop.is_set():
                    break
                fname = unquote(urlparse(url).path.split("/")[-1])
                self._log("info", f"[{i+1}/{total}]  {fname}")
                self._download(url)
                done_count = self.counts["ok"] + self.counts["skipped"]
                self.q.put({"type": "overall_pct",
                            "pct": done_count / total if total else 1.0,
                            "label": f"{done_count}/{total} files"})
        finally:
            self._log("info", f"Session ended: {datetime.now():%Y-%m-%d %H:%M:%S}")
            self._log_file.close()
        self.q.put({"type": "done", **self.counts,
                    "failed": list(self.state.get("failed", []))})


# ═══════════════════════════════════════════════════════════════════
#  SCANNER  (BFS scan — no downloads)
# ═══════════════════════════════════════════════════════════════════
class Scanner:
    """
    Walks the entire directory tree via BFS without downloading anything.
    Puts scan_node / scan_status / scan_done messages on the queue.
    """
    def __init__(self, q: queue.Queue, stop: threading.Event,
                 sess: requests.Session, target: str):
        self.q      = q
        self.stop   = stop
        self.sess   = sess
        self.target = target

    def run(self):
        visited = set()
        bfs     = deque([(self.target, None)])   # (url, parent_url)
        try:
            while bfs and not self.stop.is_set():
                url, parent = bfs.popleft()
                if url in visited:
                    continue
                visited.add(url)

                short = urlparse(url).path.rstrip("/").split("/")[-1] or url
                self.q.put({"type": "scan_status",
                            "text": f"🔍 Scanning {short}…"})
                try:
                    resp = self.sess.get(url, timeout=TIMEOUT)
                except Exception as exc:
                    self.q.put({"type": "scan_node",
                                "url": url, "parent": parent,
                                "is_dir": True, "size": 0, "date": "",
                                "error": _short_err(exc)})
                    continue

                if _is_dir_listing(resp, url):
                    self.q.put({"type": "scan_node",
                                "url": url, "parent": parent,
                                "is_dir": True, "size": 0, "date": "",
                                "error": None})
                    for child_url, is_dir, size, date in _parse_listing(url, resp.text):
                        if self.stop.is_set():
                            break
                        if is_dir:
                            bfs.append((child_url, url))
                        else:
                            self.q.put({"type": "scan_node",
                                        "url": child_url, "parent": url,
                                        "is_dir": False, "size": size, "date": date,
                                        "error": None})
                else:
                    # Bare file at root level
                    self.q.put({"type": "scan_node",
                                "url": url, "parent": parent,
                                "is_dir": False, "size": 0, "date": "",
                                "error": None})
        finally:
            self.q.put({"type": "scan_done",
                        "count": len(visited)})


# ═══════════════════════════════════════════════════════════════════
#  SCAN WINDOW  (interactive tree with checkboxes)
# ═══════════════════════════════════════════════════════════════════
class ScanWindow(tk.Toplevel):
    """
    Shows the scanned directory tree with checkboxes.
    User selects files/folders then hits Download Selected.
    """
    def __init__(self, parent, sess: requests.Session,
                 target: str, on_download):
        super().__init__(parent)
        self.title("🔍  Scan Tree — Playbook Mode")
        self.configure(bg=BG)
        self.geometry("960x680")
        self.minsize(720, 480)
        self.transient(parent)

        self._sess        = sess
        self._target      = target
        self._on_download = on_download
        self._q           = queue.Queue()
        self._stop        = threading.Event()
        self._nodes: dict       = {}     # url → info dict
        self._iid_to_url: dict  = {}
        self._url_to_iid: dict  = {}
        self._checked: set      = set()  # iids currently checked

        self._build_ui()
        self._apply_tree_style()
        self._start_scan()
        self._poll()

        self.protocol("WM_DELETE_WINDOW", self._on_close)

    # ── UI ────────────────────────────────────────────────
    def _build_ui(self):
        # Header
        hdr = tk.Frame(self, bg=BG, padx=14, pady=10)
        hdr.pack(fill="x")
        tk.Label(hdr, text="🔍  Directory Tree Scanner",
                 font=FONT_LB, fg=BLUE, bg=BG).pack(side="left")
        self._scan_lbl = tk.Label(hdr, text="Initialising…",
                                   font=FONT_SM, fg=YELLOW, bg=BG)
        self._scan_lbl.pack(side="right")

        # Scan progress bar (indeterminate)
        self._scan_bar = Bar(self, height=4, color=BLUE)
        self._scan_bar.pack(fill="x", padx=0)
        self._scan_bar.pulse()

        # Toolbar
        tb = tk.Frame(self, bg=SURF, padx=12, pady=7,
                      highlightthickness=1, highlightbackground=BORDER)
        tb.pack(fill="x")

        Btn(tb, "☑  All",        self._select_all,    color=SURF2,  padx=10).pack(side="left", padx=(0, 5))
        Btn(tb, "☐  None",       self._deselect_all,  color=SURF2,  padx=10).pack(side="left", padx=(0, 5))
        Btn(tb, "📄  Files Only", self._files_only,    color=SURF2,  padx=10).pack(side="left", padx=(0, 5))
        Btn(tb, "📂  Folders",   self._expand_all,    color=SURF2,  padx=10).pack(side="left", padx=(0, 16))

        self._btn_dl = Btn(tb, "▶  Download Selected",
                           self._download_selected,
                           color=GREEN_D, fg=TEXT, font=FONT_MB, padx=18, pady=7)
        self._btn_dl.pack(side="right")
        self._btn_dl.disable()

        self._sel_lbl = tk.Label(tb, text="0 files selected",
                                  font=FONT_SM, fg=DIM, bg=SURF)
        self._sel_lbl.pack(side="right", padx=16)

        # Treeview frame
        tv_wrap = tk.Frame(self, bg=SURF,
                            highlightthickness=1, highlightbackground=BORDER)
        tv_wrap.pack(fill="both", expand=True, padx=12, pady=(8, 4))

        self._tree = ttk.Treeview(tv_wrap,
                                   style="ScanTree.Treeview",
                                   columns=("size", "date"),
                                   selectmode="none")
        self._tree.heading("#0",   text="  Name",  anchor="w")
        self._tree.heading("size", text="Size",    anchor="e")
        self._tree.heading("date", text="Modified",anchor="w")
        self._tree.column("#0",   width=520, stretch=True,  minwidth=200)
        self._tree.column("size", width=100, stretch=False, anchor="e")
        self._tree.column("date", width=170, stretch=False, anchor="w")

        vsb = ttk.Scrollbar(tv_wrap, orient="vertical",   command=self._tree.yview)
        hsb = ttk.Scrollbar(tv_wrap, orient="horizontal", command=self._tree.xview)
        self._tree.configure(yscrollcommand=vsb.set, xscrollcommand=hsb.set)
        hsb.pack(side="bottom", fill="x")
        vsb.pack(side="right",  fill="y")
        self._tree.pack(fill="both", expand=True)

        self._tree.tag_configure("dir",     foreground=PURPLE)
        self._tree.tag_configure("file",    foreground=TEXT)
        self._tree.tag_configure("checked", foreground=GREEN)
        self._tree.tag_configure("error",   foreground=RED)

        self._tree.bind("<Button-1>", self._on_click)

        # Status bar
        self._status = tk.Label(self, text="Connecting…",
                                 font=FONT_SM, fg=DIM, bg=SURF2,
                                 padx=12, pady=4, anchor="w")
        self._status.pack(fill="x", side="bottom")

    def _apply_tree_style(self):
        s = ttk.Style(self)
        s.theme_use("default")
        s.configure("ScanTree.Treeview",
                    background=SURF, foreground=TEXT,
                    fieldbackground=SURF, borderwidth=0,
                    rowheight=22, font=MONO_SM)
        s.configure("ScanTree.Treeview.Heading",
                    background=SURF2, foreground=DIM,
                    borderwidth=0, font=FONT_B, relief="flat")
        s.map("ScanTree.Treeview",
              background=[("selected", SURF2)],
              foreground=[("selected", BLUE)])

    # ── scanner thread ────────────────────────────────────
    def _start_scan(self):
        scanner = Scanner(self._q, self._stop, self._sess, self._target)
        threading.Thread(target=scanner.run, daemon=True).start()

    # ── queue poll ────────────────────────────────────────
    def _poll(self):
        if not self.winfo_exists():
            return
        try:
            while True:
                self._handle(self._q.get_nowait())
        except queue.Empty:
            pass
        self.after(80, self._poll)

    def _handle(self, msg: dict):
        t = msg["type"]
        if t == "scan_status":
            self._scan_lbl.configure(text=msg["text"])
            self._status.configure(text=msg["text"])
        elif t == "scan_node":
            self._add_node(msg)
        elif t == "scan_done":
            self._scan_bar.stop_pulse()
            n = msg.get("count", len(self._iid_to_url))
            self._scan_lbl.configure(
                text=f"✔  Scan complete — {n} items", fg=GREEN)
            self._status.configure(
                text=f"Scan complete. {len(self._iid_to_url)} items found. "
                     f"Select what to download, then click  ▶ Download Selected.")
            self._btn_dl.enable()

    # ── tree population ───────────────────────────────────
    def _add_node(self, msg: dict):
        url        = msg["url"]
        parent_url = msg.get("parent") or ""
        is_dir     = msg["is_dir"]
        size       = msg.get("size", 0)
        date       = msg.get("date", "")
        error      = msg.get("error")

        parent_iid = self._url_to_iid.get(parent_url, "")

        path = urlparse(url).path.rstrip("/")
        name = unquote(path.split("/")[-1]) or url
        icon = "📂 " if is_dir else "📄 "
        display  = f"☐ {icon}{name}"
        size_str = _fmt_size(size) if (size and not is_dir) else ""
        tag      = "error" if error else ("dir" if is_dir else "file")

        iid = self._tree.insert(
            parent_iid, "end",
            text=display,
            values=(size_str, date),
            tags=(tag,),
            open=True,
        )
        self._iid_to_url[iid] = url
        self._url_to_iid[url] = iid
        self._nodes[url] = {
            "iid": iid, "parent": parent_url, "is_dir": is_dir,
            "size": size, "date": date, "error": error,
        }

    # ── checkbox helpers ──────────────────────────────────
    def _set_checked(self, iid: str, state: bool):
        """Set one item's checkbox without touching children."""
        url = self._iid_to_url.get(iid)
        if not url:
            return
        node = self._nodes[url]
        if state:
            self._checked.add(iid)
        else:
            self._checked.discard(iid)
        old  = self._tree.item(iid, "text")
        if state:
            new = old.replace("☐ ", "☑ ", 1)
            tag = ("checked",)
        else:
            new = old.replace("☑ ", "☐ ", 1)
            tag = ("error",) if node["error"] else \
                  (("dir",) if node["is_dir"] else ("file",))
        self._tree.item(iid, text=new, tags=tag)

    def _toggle_recursive(self, iid: str, state: bool):
        self._set_checked(iid, state)
        for child in self._tree.get_children(iid):
            self._toggle_recursive(child, state)

    def _on_click(self, event):
        iid = self._tree.identify_row(event.y)
        if iid and iid in self._iid_to_url:
            new_state = iid not in self._checked
            self._toggle_recursive(iid, new_state)
            self._update_sel_count()

    def _select_all(self):
        for iid in list(self._iid_to_url):
            self._set_checked(iid, True)
        self._update_sel_count()

    def _deselect_all(self):
        for iid in list(self._iid_to_url):
            self._set_checked(iid, False)
        self._update_sel_count()

    def _files_only(self):
        for iid, url in self._iid_to_url.items():
            self._set_checked(iid, not self._nodes[url]["is_dir"])
        self._update_sel_count()

    def _expand_all(self):
        for iid in self._iid_to_url:
            try:
                self._tree.item(iid, open=True)
            except Exception:
                pass

    def _update_sel_count(self):
        file_iids = [iid for iid in self._checked
                     if iid in self._iid_to_url
                     and not self._nodes[self._iid_to_url[iid]]["is_dir"]]
        n    = len(file_iids)
        size = sum(self._nodes[self._iid_to_url[iid]]["size"]
                   for iid in file_iids)
        size_str = f"  ({_fmt_size(size)})" if size else ""
        self._sel_lbl.configure(
            text=f"{n} file(s) selected{size_str}",
            fg=GREEN if n else DIM)

    # ── download ──────────────────────────────────────────
    def _download_selected(self):
        file_urls = [
            self._iid_to_url[iid]
            for iid in self._checked
            if iid in self._iid_to_url
            and not self._nodes[self._iid_to_url[iid]]["is_dir"]
        ]
        if not file_urls:
            messagebox.showwarning(
                "Nothing selected",
                "Tick at least one file (📄) to download.\n\n"
                "Click a folder to select all its contents,\n"
                "or use  📄 Files Only  to select every file.",
                parent=self)
            return
        self._stop.set()
        self.destroy()
        self._on_download(file_urls)

    def _on_close(self):
        self._stop.set()
        self.destroy()


# ═══════════════════════════════════════════════════════════════════
#  SUMMARY DIALOG
# ═══════════════════════════════════════════════════════════════════
class SummaryDialog(tk.Toplevel):
    def __init__(self, parent, counts: dict, failed: list,
                 dl_dir: Path, elapsed: float, log_path: Path):
        super().__init__(parent)
        self.title("Download Summary")
        self.configure(bg=BG)
        self.resizable(True, True)
        self.geometry("640x520")
        self.transient(parent)
        self.grab_set()

        self._dl_dir  = dl_dir
        self._failed  = failed
        self._parent  = parent

        # ── headline ──────────────────────────────────────
        ok    = counts["ok"]
        err   = counts["err"]
        color = GREEN if err == 0 else (YELLOW if ok > 0 else RED)
        icon  = "✔" if err == 0 else ("⚠" if ok > 0 else "✘")
        label = "All Done!" if err == 0 else "Completed with errors"

        tk.Label(self, text=f"{icon}  {label}",
                 font=FONT_LB, fg=color, bg=BG,
                 pady=14).pack()

        # ── stats grid ────────────────────────────────────
        g = card(self)
        g.pack(fill="x", padx=16, pady=(0, 8))
        g.columnconfigure((1, 3), weight=1)

        def stat_row(row, lbl, val, fg=TEXT):
            tk.Label(g, text=lbl, font=FONT_SM, fg=DIM, bg=SURF,
                     anchor="w").grid(row=row, column=0, sticky="w", padx=(0,12), pady=3)
            tk.Label(g, text=val, font=FONT_B, fg=fg, bg=SURF,
                     anchor="w").grid(row=row, column=1, sticky="w", pady=3)

        stat_row(0, "Files downloaded", str(ok),                   GREEN)
        stat_row(1, "Total size",       _fmt_size(counts["bytes"]), BLUE)
        stat_row(2, "Folders visited",  str(counts["folders"]),     TEXT)
        stat_row(3, "Files skipped",    str(counts["skipped"]),     DIM)
        stat_row(4, "Errors",           str(err),
                 RED if err else DIM)
        stat_row(5, "Time elapsed",     _fmt_dur(elapsed),          TEXT)
        stat_row(6, "Saved to",
                 str(dl_dir)[:60] + ("…" if len(str(dl_dir)) > 60 else ""),
                 BLUE)
        stat_row(7, "Log file",
                 log_path.name, DIM)

        # ── failed URLs ───────────────────────────────────
        if failed:
            tk.Label(self,
                     text=f"⚠  {len(failed)} URL(s) failed — these can be retried",
                     font=FONT_SM, fg=YELLOW, bg=BG).pack(padx=16, anchor="w")

            ftxt = tk.Text(self, bg=SURF2, fg=RED, font=MONO_SM,
                           height=5, relief="flat", padx=6, pady=4,
                           wrap="none", highlightthickness=1,
                           highlightbackground=BORDER)
            ftxt.pack(fill="x", padx=16, pady=(4, 8))
            for u in failed:
                ftxt.insert("end", u + "\n")
            ftxt.configure(state="disabled")

        # ── buttons ───────────────────────────────────────
        btn_row = tk.Frame(self, bg=BG)
        btn_row.pack(pady=10)

        Btn(btn_row, "📁  Open Folder",
            command=lambda: os.startfile(str(dl_dir)),
            color=SURF2).pack(side="left", padx=6)

        Btn(btn_row, "📄  Open Log",
            command=lambda: os.startfile(str(log_path)),
            color=SURF2).pack(side="left", padx=6)

        if failed:
            Btn(btn_row, f"↺  Retry {len(failed)} Failed",
                command=self._retry_failed,
                color=YELLOW.replace("d2", "a8"), fg=BG).pack(side="left", padx=6)

        Btn(btn_row, "✕  Close",
            command=self.destroy,
            color=RED_D, fg=TEXT).pack(side="left", padx=6)

    def _retry_failed(self):
        """Clear failed URLs from state so they'll be re-attempted on next run."""
        state = _load_state(self._dl_dir)
        for url in self._failed:
            if url in state.get("visited", []):
                state["visited"].remove(url)
        state["failed"] = []
        _save_state(self._dl_dir, state)
        messagebox.showinfo(
            "Ready to Retry",
            f"{len(self._failed)} URL(s) cleared from session state.\n\n"
            "Click  ▶ Start Download  and choose  'Resume'  to retry them.",
            parent=self)
        self.destroy()


# ═══════════════════════════════════════════════════════════════════
#  MAIN APP
# ═══════════════════════════════════════════════════════════════════
class App:
    def __init__(self, root: tk.Tk):
        self.root     = root
        self.q        = queue.Queue()
        self.stop     = threading.Event()
        self.sess     = None
        self.tor_port = None
        self._history = self._load_history()
        self._start_ts: float | None = None
        self._elapsed_id = None
        self._hist_frame = None

        self._build_window()
        self._build_ui()
        self._poll()
        self.root.after(500, self._check_tor_bg)

    # ── window setup ──────────────────────────────────────
    def _build_window(self):
        self.root.title("Onion Scraper  v3")
        self.root.geometry("980x800")
        self.root.minsize(780, 640)
        self.root.configure(bg=BG)

    # ── full UI ───────────────────────────────────────────
    def _build_ui(self):
        wrap = tk.Frame(self.root, bg=BG)
        wrap.pack(fill="both", expand=True, padx=18, pady=12)

        self._build_header(wrap)
        hsep(wrap, (2, 8))
        self._build_inputs(wrap)
        hsep(wrap, (4, 8))
        self._build_controls(wrap)
        hsep(wrap, (4, 8))
        self._build_progress(wrap)
        hsep(wrap, (2, 6))
        self._build_log(wrap)
        self._build_statusbar()

    # ── header ────────────────────────────────────────────
    def _build_header(self, p):
        row = tk.Frame(p, bg=BG)
        row.pack(fill="x")

        logo = tk.Frame(row, bg=BG)
        logo.pack(side="left")
        tk.Label(logo, text="🧅", font=("Segoe UI", 22),
                 fg=GREEN, bg=BG).pack(side="left", padx=(0, 8))
        tk.Label(logo, text="ONION  SCRAPER",
                 font=("Consolas", 20, "bold"),
                 fg=GREEN, bg=BG).pack(side="left")
        tk.Label(logo, text="  v3",
                 font=("Consolas", 12), fg=DIM, bg=BG).pack(side="left")

        # Tor status pill
        pill = tk.Frame(row, bg=SURF, padx=14, pady=6,
                        highlightthickness=1, highlightbackground=BORDER)
        pill.pack(side="right")
        self._tor_dot = tk.Label(pill, text="●", font=("Segoe UI", 14),
                                 fg=YELLOW, bg=SURF)
        self._tor_dot.pack(side="left", padx=(0, 7))
        self._tor_lbl = tk.Label(pill, text="Checking Tor…",
                                 font=FONT_SM, fg=DIM, bg=SURF)
        self._tor_lbl.pack(side="left")
        self._tor_dot_state = 0
        self._animate_tor_dot()

    # ── inputs ────────────────────────────────────────────
    def _build_inputs(self, p):
        c = card(p)
        c.pack(fill="x")
        c.columnconfigure(1, weight=1)

        def row_lbl(txt, r):
            tk.Label(c, text=txt, font=FONT_B, fg=DIM, bg=SURF,
                     width=9, anchor="w").grid(row=r, column=0, sticky="w",
                                               pady=(0 if r else 0, 8))

        # ── URL row ───────────────────────────────────────
        row_lbl("URL", 0)
        url_row = tk.Frame(c, bg=SURF)
        url_row.grid(row=0, column=1, sticky="ew", pady=(0, 8))
        url_row.columnconfigure(0, weight=1)

        self._url_var = tk.StringVar()
        self._url_entry = tk.Entry(url_row, textvariable=self._url_var,
                                   bg=SURF2, fg=TEXT, insertbackground=TEXT,
                                   relief="flat", font=MONO,
                                   highlightthickness=1,
                                   highlightbackground=BORDER,
                                   highlightcolor=BLUE)
        self._url_entry.grid(row=0, column=0, sticky="ew", padx=(0, 6), ipady=6)

        Btn(url_row, "📋 Paste",   self._paste_url,   color=SURF2).grid(row=0, column=1, padx=(0,4))
        Btn(url_row, "▼ History", self._show_history, color=SURF2).grid(row=0, column=2, padx=(0,4))
        Btn(url_row, "✕",         self._clear_url,    color=SURF2, padx=8).grid(row=0, column=3)

        # ── Save path row ─────────────────────────────────
        row_lbl("Save to", 1)
        path_row = tk.Frame(c, bg=SURF)
        path_row.grid(row=1, column=1, sticky="ew", pady=(0, 8))
        path_row.columnconfigure(0, weight=1)

        self._path_var = tk.StringVar(value=str(Path.cwd() / "downloads"))
        tk.Entry(path_row, textvariable=self._path_var,
                 bg=SURF2, fg=TEXT, insertbackground=TEXT,
                 relief="flat", font=MONO,
                 highlightthickness=1, highlightbackground=BORDER,
                 highlightcolor=BLUE).grid(row=0, column=0, sticky="ew",
                                           padx=(0, 6), ipady=6)
        Btn(path_row, "📁 Browse", self._browse, color=SURF2).grid(row=0, column=1)

        # ── Tor port row ──────────────────────────────────
        row_lbl("Tor port", 2)
        port_row = tk.Frame(c, bg=SURF)
        port_row.grid(row=2, column=1, sticky="w")

        self._port_var = tk.StringVar(value="auto")
        for val, lbl in [("auto", "Auto-detect"),
                          ("9150", "9150 (Tor Browser)"),
                          ("9050", "9050 (Tor Daemon)"),
                          ("custom", "Custom…")]:
            tk.Radiobutton(port_row, text=lbl, variable=self._port_var,
                           value=val, font=FONT_SM, fg=DIM, bg=SURF,
                           selectcolor=SURF2, activebackground=SURF,
                           activeforeground=TEXT,
                           command=self._on_port_change
                           ).pack(side="left", padx=(0, 16))

        self._custom_port_var = tk.StringVar(value="9150")
        self._custom_entry = tk.Entry(port_row, textvariable=self._custom_port_var,
                                      bg=SURF2, fg=TEXT, insertbackground=TEXT,
                                      relief="flat", font=MONO, width=6,
                                      highlightthickness=1, highlightbackground=BORDER)

    # ── controls ──────────────────────────────────────────
    def _build_controls(self, p):
        row = tk.Frame(p, bg=BG)
        row.pack(fill="x")

        self._btn_start = Btn(row, "▶  Start Download", self._start,
                              color=GREEN_D, fg=TEXT, font=FONT_MB, padx=20, pady=9)
        self._btn_start.pack(side="left", padx=(0, 8))

        self._btn_scan = Btn(row, "🔍  Scan Tree", self._scan_bg,
                             color=BLUE.replace("58", "1a").replace("ff", "4a"),
                             fg=TEXT, padx=14, pady=9)
        self._btn_scan.pack(side="left", padx=(0, 8))

        self._btn_stop = Btn(row, "⏹  Stop", self._do_stop,
                             color=RED_D, fg=TEXT, padx=14, pady=9)
        self._btn_stop.pack(side="left", padx=(0, 8))
        self._btn_stop.disable()

        Btn(row, "🔄  Check Tor", self._check_tor_bg,
            padx=14, pady=9).pack(side="left", padx=(0, 8))

        Btn(row, "🔌  Test URL", self._test_url_bg,
            color=SURF2, padx=14, pady=9).pack(side="left", padx=(0, 8))

        Btn(row, "🗑  Clear Log", self._clear_log,
            padx=14, pady=9).pack(side="right")

        # ── current folder indicator ──────────────────────
        self._folder_lbl = tk.Label(row, text="",
                                    font=FONT_SM, fg=DIM, bg=BG,
                                    anchor="w")
        self._folder_lbl.pack(side="left", padx=16, fill="x", expand=True)

    # ── progress ──────────────────────────────────────────
    def _build_progress(self, p):
        c = card(p)
        c.pack(fill="x")
        c.columnconfigure(1, weight=1)

        tk.Label(c, text="Overall", font=FONT_B, fg=DIM, bg=SURF,
                 width=9, anchor="w").grid(row=0, column=0, sticky="w")
        self._bar_all = Bar(c, color=GREEN)
        self._bar_all.grid(row=0, column=1, sticky="ew", padx=(8, 12))
        self._lbl_all = tk.Label(c, text="—", font=FONT_SM, fg=DIM, bg=SURF, width=30, anchor="e")
        self._lbl_all.grid(row=0, column=2, sticky="e")

        tk.Label(c, text="File", font=FONT_B, fg=DIM, bg=SURF,
                 width=9, anchor="w").grid(row=1, column=0, sticky="w", pady=(8, 0))
        self._bar_file = Bar(c, color=BLUE)
        self._bar_file.grid(row=1, column=1, sticky="ew", padx=(8, 12), pady=(8, 0))
        self._lbl_file = tk.Label(c, text="—", font=FONT_SM, fg=DIM, bg=SURF, width=30, anchor="e")
        self._lbl_file.grid(row=1, column=2, sticky="e", pady=(8, 0))

    # ── log ───────────────────────────────────────────────
    def _build_log(self, p):
        hdr = tk.Frame(p, bg=BG)
        hdr.pack(fill="x", pady=(0, 4))
        tk.Label(hdr, text="Activity Log", font=FONT_MB,
                 fg=DIM, bg=BG).pack(side="left")
        self._autoscroll = tk.BooleanVar(value=True)
        tk.Checkbutton(hdr, text="Auto-scroll", variable=self._autoscroll,
                       fg=DIM, bg=BG, selectcolor=SURF2, font=FONT_SM,
                       activebackground=BG).pack(side="right")

        frame = tk.Frame(p, bg=SURF, highlightthickness=1,
                         highlightbackground=BORDER)
        frame.pack(fill="both", expand=True)

        self._log_box = tk.Text(frame, bg=SURF, fg=TEXT, font=MONO_SM,
                                relief="flat", wrap="word", state="disabled",
                                insertbackground=TEXT, padx=8, pady=6)
        sb = ttk.Scrollbar(frame, command=self._log_box.yview)
        self._log_box.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self._log_box.pack(fill="both", expand=True)

        for tag, fg in [("ok", GREEN), ("err", RED), ("warn", YELLOW),
                        ("info", BLUE), ("dir", PURPLE), ("dim", DIM)]:
            self._log_box.tag_configure(tag, foreground=fg)

    # ── status bar ────────────────────────────────────────
    def _build_statusbar(self):
        bar = tk.Frame(self.root, bg=SURF, pady=5,
                       highlightthickness=1, highlightbackground=BORDER)
        bar.pack(fill="x", side="bottom")

        self._stat_dl  = tk.Label(bar, text="Downloaded: 0", font=FONT_SM,
                                   fg=GREEN, bg=SURF, padx=12)
        self._stat_dl.pack(side="left")
        self._stat_sk  = tk.Label(bar, text="Skipped: 0", font=FONT_SM,
                                   fg=DIM, bg=SURF, padx=12)
        self._stat_sk.pack(side="left")
        self._stat_err = tk.Label(bar, text="Errors: 0", font=FONT_SM,
                                   fg=DIM, bg=SURF, padx=12)
        self._stat_err.pack(side="left")
        self._stat_size = tk.Label(bar, text="", font=FONT_SM,
                                    fg=BLUE, bg=SURF, padx=12)
        self._stat_size.pack(side="left")

        self._stat_elapsed = tk.Label(bar, text="", font=FONT_SM,
                                       fg=DIM, bg=SURF, padx=12)
        self._stat_elapsed.pack(side="right")
        self._stat_spd = tk.Label(bar, text="", font=FONT_SM,
                                   fg=TEAL, bg=SURF, padx=12)
        self._stat_spd.pack(side="right")

    # ── queue polling ─────────────────────────────────────
    def _poll(self):
        try:
            while True:
                self._handle(self.q.get_nowait())
        except queue.Empty:
            pass
        self.root.after(80, self._poll)

    def _handle(self, msg: dict):
        t = msg["type"]

        if t == "log":
            self._append_log(msg["level"], msg["text"])

        elif t == "tor_checking":
            self._tor_dot.configure(fg=YELLOW)
            self._tor_lbl.configure(text=msg.get("text", "Checking…"), fg=DIM)

        elif t == "tor_status":
            if msg["connected"]:
                self._tor_dot.configure(fg=GREEN)
                self._tor_lbl.configure(
                    text=f"Tor :{msg['port']}  IP: {msg['ip']}",
                    fg=TEXT)
            else:
                self._tor_dot.configure(fg=RED)
                self._tor_lbl.configure(text="Not connected", fg=RED)

        elif t == "countdown":
            txt = msg.get("text", "")
            self._folder_lbl.configure(
                text=txt,
                fg=YELLOW if txt else DIM)

        elif t == "folder":
            short = "/" + "/".join(urlparse(msg["url"]).path.strip("/").split("/")[-2:]) + "/"
            self._folder_lbl.configure(text=f"📂 {short}", fg=BLUE)

        elif t == "file_prog":
            fname, done, total, speed = (msg["name"], msg["done"],
                                          msg["total"], msg["speed"])
            pct = done / total if total else 0
            self._bar_file.set(pct)
            size_str  = (f"{_fmt_size(done)} / {_fmt_size(total)}"
                         if total else _fmt_size(done))
            self._lbl_file.configure(
                text=f"{fname[:28]}  {size_str}  {_fmt_speed(speed)}")
            self._stat_spd.configure(text=_fmt_speed(speed))

        elif t == "stats":
            ok, sk, err, byt = (msg["ok"], msg["skipped"],
                                 msg["err"], msg["bytes"])
            self._stat_dl.configure(text=f"Downloaded: {ok}", fg=GREEN)
            self._stat_sk.configure(text=f"Skipped: {sk}",   fg=DIM)
            self._stat_err.configure(
                text=f"Errors: {err}",
                fg=RED if err else DIM)
            self._stat_size.configure(text=_fmt_size(byt) if byt else "")
            total = ok + sk + err
            if total:
                self._bar_all.set(ok / total)
                self._lbl_all.configure(
                    text=f"{ok} ✔  {sk} ⏭  {err} ✘  {_fmt_size(byt)}")

        elif t == "overall_pct":
            self._bar_all.set(msg["pct"])
            self._lbl_all.configure(text=msg.get("label", ""))

        elif t == "done":
            elapsed = time.time() - (self._start_ts or time.time())
            self._bar_file.stop_pulse()
            self._bar_file.set(0)
            self._lbl_file.configure(text="Done")
            self._folder_lbl.configure(text="")
            self._btn_start.enable()
            self._btn_scan.enable()
            self._btn_stop.disable()
            self._stop_elapsed()

            # show summary
            SummaryDialog(
                self.root,
                counts=msg,
                failed=msg.get("failed", []),
                dl_dir=Path(self._path_var.get()).expanduser().resolve(),
                elapsed=elapsed,
                log_path=self._current_log,
            )

    # ── log widget ────────────────────────────────────────
    def _append_log(self, level: str, text: str):
        self._log_box.configure(state="normal")
        ts = datetime.now().strftime("%H:%M:%S")
        self._log_box.insert("end", f"[{ts}] ", "dim")
        self._log_box.insert("end", text + "\n", level)
        self._log_box.configure(state="disabled")
        if self._autoscroll.get():
            self._log_box.see("end")

    def _clear_log(self):
        self._log_box.configure(state="normal")
        self._log_box.delete("1.0", "end")
        self._log_box.configure(state="disabled")

    # ── animations ────────────────────────────────────────
    def _animate_tor_dot(self):
        """Pulse yellow dot while checking."""
        if self._tor_dot.cget("fg") == YELLOW:
            states = [YELLOW, "#7a6400", YELLOW]
            self._tor_dot_state = (self._tor_dot_state + 1) % len(states)
            self._tor_dot.configure(fg=states[self._tor_dot_state])
        self.root.after(600, self._animate_tor_dot)

    def _start_elapsed(self):
        self._start_ts = time.time()
        self._tick_elapsed()

    def _tick_elapsed(self):
        if self._start_ts and not self.stop.is_set():
            secs = time.time() - self._start_ts
            self._stat_elapsed.configure(text=f"⏱ {_fmt_dur(secs)}", fg=DIM)
            self._elapsed_id = self.root.after(1000, self._tick_elapsed)

    def _stop_elapsed(self):
        if self._elapsed_id:
            try: self.root.after_cancel(self._elapsed_id)
            except Exception: pass
        self._elapsed_id = None

    # ── Tor check ─────────────────────────────────────────
    def _check_tor_bg(self):
        self.q.put({"type": "tor_checking", "text": "Probing Tor…"})
        threading.Thread(target=self._check_tor_worker, daemon=True).start()

    def _check_tor_worker(self):
        pref = self._port_var.get()
        ports = ([int(self._custom_port_var.get())] if pref == "custom"
                 else [int(pref)] if pref in ("9150", "9050")
                 else TOR_PORTS)
        for port in ports:
            self.q.put({"type": "tor_checking",
                        "text": f"Probing port {port}…"})
            if not _port_open(port):
                continue
            try:
                sess = _make_session(port)
                r    = sess.get("https://check.torproject.org/api/ip", timeout=25)
                if r.status_code == 200:
                    ip = r.json().get("IP", "?")
                    self.sess, self.tor_port = sess, port
                    self.q.put({"type": "tor_status",
                                "connected": True, "port": port, "ip": ip})
                    self.q.put({"type": "log", "level": "ok",
                                "text": f"Tor connected on port {port}  (exit IP: {ip})"})
                    return
            except Exception:
                continue
        self.sess = None
        self.q.put({"type": "tor_status", "connected": False})
        self.q.put({"type": "log", "level": "err",
                    "text": "Tor not found on " + "/".join(str(p) for p in ports)
                    + "\n  • Open Tor Browser (green onion = connected)\n"
                    "  • Tor Browser SOCKS port is 9150 by default"})

    # ── Test URL (quick reachability check) ───────────────
    def _test_url_bg(self):
        raw = self._url_var.get().strip()
        if not raw:
            messagebox.showwarning("No URL", "Paste a URL first.")
            return
        self._append_log("info", "🔌  Testing URL reachability via Tor…")
        threading.Thread(target=self._test_url_worker,
                         args=(raw,), daemon=True).start()

    def _test_url_worker(self, raw: str):
        url  = raw if raw.startswith("http") else "http://" + raw
        url  = urlunparse(urlparse(url)._replace(query="", fragment=""))
        sess = self.sess or _make_session(9150)
        t0   = time.time()
        try:
            r    = sess.get(url, timeout=40)
            ms   = int((time.time() - t0) * 1000)
            ct   = r.headers.get("Content-Type", "?")
            self.q.put({"type": "log", "level": "ok",
                        "text": (f"✔  URL reachable  —  HTTP {r.status_code}  "
                                 f"({ms} ms)  type: {ct[:40]}")})
        except Exception as e:
            ms = int((time.time() - t0) * 1000)
            self.q.put({"type": "log", "level": "err",
                        "text": (f"✘  URL not reachable ({ms} ms)\n"
                                 f"  {_short_err(e)}\n"
                                 f"  Tip: wait 30–60s for Tor to build a circuit, "
                                 f"then try again.")})

    # ── start / stop ──────────────────────────────────────
    def _start(self):
        raw = self._url_var.get().strip()
        if not raw:
            messagebox.showwarning("No URL", "Paste a .onion URL first.")
            return
        if not self.sess:
            if not messagebox.askyesno("Tor not verified",
                "Tor connection not confirmed.\nContinue anyway?"):
                return

        url    = raw if raw.startswith("http") else "http://" + raw
        url    = urlunparse(urlparse(url)._replace(query="", fragment=""))
        dl_dir = Path(self._path_var.get()).expanduser().resolve()
        dl_dir.mkdir(parents=True, exist_ok=True)

        # Log folder
        log_dir = dl_dir / "logs"
        log_dir.mkdir(exist_ok=True)
        self._current_log = log_dir / f"session_{datetime.now():%Y%m%d_%H%M%S}.log"

        # Resume / fresh-start dialog
        state_path = dl_dir / STATE_FILE
        start_fresh = False
        if state_path.exists():
            state_data = _load_state(dl_dir)
            nv = len(state_data.get("visited", []))
            nd = len(state_data.get("downloaded", {}))
            if nv or nd:
                ans = messagebox.askyesnocancel(
                    "Previous Session",
                    f"Previous session found:\n\n"
                    f"  • {nv} folder(s) visited\n"
                    f"  • {nd} file(s) downloaded\n\n"
                    f"Yes → Resume (skip already-downloaded files)\n"
                    f"No  → Start fresh (re-scan everything)\n"
                    f"Cancel → Abort",
                )
                if ans is None: return
                start_fresh = (ans is False)

        if start_fresh:
            state_path.unlink(missing_ok=True)
            self._append_log("warn", "🗑  Starting fresh — previous session cleared.")

        # Save to history
        if url not in self._history:
            self._history.append(url); self._save_history()

        sess = self.sess or _make_session(9150)
        self.stop.clear()
        self._btn_start.disable()
        self._btn_scan.disable()
        self._btn_stop.enable()
        for lbl in (self._stat_dl, self._stat_sk, self._stat_err,
                    self._stat_size, self._stat_spd):
            lbl.configure(text="")
        self._stat_dl.configure(text="Downloaded: 0")
        self._stat_sk.configure(text="Skipped: 0")
        self._stat_err.configure(text="Errors: 0")
        self._bar_all.set(0)
        self._bar_file.pulse()
        self._lbl_all.configure(text="—")
        self._lbl_file.configure(text="Starting…")

        self._append_log("info",
            f"\n▶  Starting download\n"
            f"   URL: {url}\n"
            f"   To:  {dl_dir}\n"
            f"   Log: {self._current_log.name}")
        self._start_elapsed()

        scraper = Scraper(self.q, self.stop, sess, url, dl_dir,
                          self._current_log)
        threading.Thread(target=scraper.run, daemon=True).start()

    # ── Scan-First Playbook ───────────────────────────────
    def _scan_bg(self):
        """Open the Scan Tree window — scans without downloading."""
        raw = self._url_var.get().strip()
        if not raw:
            messagebox.showwarning("No URL", "Paste a .onion URL first.")
            return
        if not self.sess:
            if not messagebox.askyesno("Tor not verified",
                "Tor connection not confirmed.\nOpen Scan Tree anyway?"):
                return

        url  = raw if raw.startswith("http") else "http://" + raw
        url  = urlunparse(urlparse(url)._replace(query="", fragment=""))
        sess = self.sess or _make_session(9150)

        self._append_log("info", f"🔍  Opening Scan Tree for: {url}")
        ScanWindow(self.root, sess, url, self._start_direct_download)

    def _start_direct_download(self, file_urls: list):
        """
        Called by ScanWindow when user clicks Download Selected.
        Launches a Scraper in run_direct mode.
        """
        dl_dir = Path(self._path_var.get()).expanduser().resolve()
        dl_dir.mkdir(parents=True, exist_ok=True)

        log_dir = dl_dir / "logs"
        log_dir.mkdir(exist_ok=True)
        self._current_log = log_dir / f"session_{datetime.now():%Y%m%d_%H%M%S}.log"

        sess = self.sess or _make_session(9150)
        self.stop.clear()
        self._btn_start.disable()
        self._btn_scan.disable()
        self._btn_stop.enable()

        for lbl in (self._stat_dl, self._stat_sk, self._stat_err,
                    self._stat_size, self._stat_spd):
            lbl.configure(text="")
        self._stat_dl.configure(text="Downloaded: 0")
        self._stat_sk.configure(text="Skipped: 0")
        self._stat_err.configure(text="Errors: 0")
        self._bar_all.set(0)
        self._bar_file.pulse()
        self._lbl_all.configure(text="—")
        self._lbl_file.configure(text="Starting playbook…")

        self._append_log("info",
            f"\n▶  Playbook download — {len(file_urls)} file(s)\n"
            f"   To:  {dl_dir}\n"
            f"   Log: {self._current_log.name}")
        self._start_elapsed()

        scraper = Scraper(self.q, self.stop, sess,
                          file_urls[0] if file_urls else "",
                          dl_dir, self._current_log)
        threading.Thread(target=scraper.run_direct,
                         args=(file_urls,), daemon=True).start()

    def _do_stop(self):
        self.stop.set()
        self._bar_file.stop_pulse()
        self._append_log("warn", "⏸  Stopping… session saved, re-run to resume.")
        self._btn_stop.disable()
        self._btn_start.enable()
        self._btn_scan.enable()
        self._stop_elapsed()

    # ── URL input helpers ─────────────────────────────────
    def _paste_url(self):
        try:
            t = self.root.clipboard_get().strip()
            if t: self._url_var.set(t)
        except Exception: pass

    def _clear_url(self):
        self._url_var.set("")

    def _browse(self):
        d = filedialog.askdirectory(title="Choose download folder",
                                    initialdir=self._path_var.get())
        if d: self._path_var.set(d)

    def _on_port_change(self):
        if self._port_var.get() == "custom":
            self._custom_entry.pack(side="left")
        else:
            self._custom_entry.pack_forget()

    def _show_history(self):
        if self._hist_frame:
            self._hist_frame.destroy(); self._hist_frame = None; return
        if not self._history:
            self._append_log("dim", "No history yet."); return

        self._hist_frame = tk.Frame(self._url_entry.master, bg=SURF2,
                                     highlightthickness=1,
                                     highlightbackground=BORDER)
        self._hist_frame.grid(row=1, column=0, columnspan=4, sticky="ew")
        for url in reversed(self._history[-12:]):
            lbl = tk.Label(self._hist_frame, text=url, font=MONO_SM,
                           fg=BLUE, bg=SURF2, anchor="w", padx=8, pady=4,
                           cursor="hand2")
            lbl.pack(fill="x")
            def _pick(u=url):
                self._url_var.set(u)
                self._hist_frame.destroy(); self._hist_frame = None
            lbl.bind("<Button-1>", lambda _, f=_pick: f())
            lbl.bind("<Enter>",    lambda _, w=lbl: w.configure(bg=SURF))
            lbl.bind("<Leave>",    lambda _, w=lbl: w.configure(bg=SURF2))

    def _load_history(self) -> list:
        p = Path(HIST_FILE)
        if p.exists():
            try: return json.loads(p.read_text("utf-8"))
            except Exception: pass
        return []

    def _save_history(self):
        try:
            Path(HIST_FILE).write_text(
                json.dumps(self._history[-20:], indent=2), "utf-8")
        except Exception: pass


# ═══════════════════════════════════════════════════════════════════
#  ENTRY POINT
# ═══════════════════════════════════════════════════════════════════
if __name__ == "__main__":
    root = tk.Tk()
    App(root)
    root.mainloop()
