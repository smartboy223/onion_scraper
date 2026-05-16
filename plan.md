# Onion Scraper — Project Plan

## Overview

A Tor-aware desktop application for recursively downloading directory listings from `.onion` hidden services. Built with Python and Tkinter (dark-mode GUI), it automates what would otherwise be hundreds of manual clicks through a browser.

---

## Goals

- Connect through the Tor network (Tor Browser or Tor Daemon)
- Detect directory listing pages automatically (Apache, QData, IIS styles)
- Download all files and sub-folders recursively
- Resume interrupted sessions without re-downloading completed files
- Recover gracefully when the Tor circuit drops mid-session
- Provide a "Scan First" playbook mode: inspect the tree before downloading

---

## Project Files

| File | Purpose |
|---|---|
| `onion_scraper_gui.py` | Main application — all logic and UI |
| `install.bat` | One-click dependency installer (Windows) |
| `run.bat` | Launcher — runs the GUI |
| `plan.md` | This document |

### Runtime files (auto-created)

| File / Folder | Purpose |
|---|---|
| `downloads/` | Default save location for all downloaded files |
| `downloads/logs/session_YYYYMMDD_HHMMSS.log` | Per-session activity log |
| `downloads/.scraper_state.json` | Resume state — visited folders, downloaded files, failed URLs |
| `.url_history.json` | Saved URL history for the dropdown |

---

## Architecture

### Backend (threading)

```
App (main thread / Tkinter)
 └── queue.Queue  ←─────────────────────────┐
      │                                      │
      ▼                                      │
 Scraper / Scanner (daemon thread)    sends messages
      │                                      │
      ├── run()          BFS full download ──┘
      ├── run_direct()   Playbook download ──┘
      └── Scanner.run()  BFS scan only ──────┘
```

All worker threads communicate back to the UI via a `queue.Queue`. The main thread polls the queue every 80 ms with `root.after()`.

### Key Classes

**`Scraper`**
- BFS crawler using `collections.deque`
- `run()` — full recursive download
- `run_direct(file_urls)` — downloads a specific list (playbook mode)
- `_wait_circuit()` — shared Tor circuit recovery (blocks all work, prevents retry storms)
- `_get_safe()` — circuit-aware GET for directory pages
- `_get()` — circuit-aware GET for file streaming
- `_download()` — resume via HTTP Range header, size tracking

**`Scanner`**
- BFS scan without any downloading
- Sends `scan_node` messages for each discovered item
- Used exclusively by `ScanWindow`

**`ScanWindow`** (Toplevel)
- Dark-themed `ttk.Treeview` with checkbox prefix (☐ / ☑)
- Checkbox propagates to all children on click
- Toolbar: Select All, Deselect All, Files Only, Expand All
- Shows file size and modified date columns (extracted from HTML tables)
- "Download Selected" closes window and triggers `run_direct`

**`SummaryDialog`** (Toplevel)
- Post-download stats: files, size, folders, skipped, errors, elapsed time
- Lists failed URLs with option to retry
- Buttons: Open Folder, Open Log, Retry Failed, Close

**`App`**
- Builds and owns the main window
- Manages Tor connection state and port detection
- Dispatches queue messages to UI widgets
- Two download entry points: `_start()` (full BFS) and `_start_direct_download()` (playbook)

---

## Workflows

### Workflow 1 — Full Download

```
1. Open Tor Browser (or start Tor Daemon)
2. Launch run.bat
3. Wait for Tor status pill to turn green
4. Paste .onion directory URL
5. Choose save folder
6. Click ▶ Start Download
7. Choose Resume or Start Fresh (if prior session exists)
8. Watch BFS progress in log + progress bars
9. Summary dialog appears when done
```

### Workflow 2 — Scan First (Playbook Mode)

```
1. Open Tor Browser → confirm Tor is connected
2. Paste .onion URL
3. Click 🔍 Scan Tree
4. Watch tree populate in real time (BFS, no downloading)
5. Tick files / folders you want
6. Click ▶ Download Selected
7. Main window downloads only the selected files
8. Summary dialog appears when done
```

### Workflow 3 — Resume After Interruption

```
1. Re-launch the app (or click ▶ Start Download again)
2. Choose "Yes → Resume" in the dialog
3. Already-downloaded files are skipped (size-verified)
4. Failed URLs are retried automatically
```

---

## Tor Connection Logic

- Auto-detects port 9150 (Tor Browser) then 9050 (Tor Daemon)
- Custom port option available
- TCP probe before SOCKS verification
- `🔄 Check Tor` button — manual re-check at any time
- `🔌 Test URL` button — quick reachability test before starting

### Circuit Recovery

When a `0xf2` SOCKS error or `ConnectionError` occurs:

1. Shared `_wait_circuit()` blocks the worker thread
2. Pings `check.torproject.org` every 15 s (backoff up to 120 s)
3. Live countdown shown in the UI
4. All queued BFS work waits for ONE recovery — no independent retry storms

---

## Directory Detection

The app recognises a page as a directory listing if:

- URL path ends with `/` **and** the page contains navigable `<a>` links, **or**
- Page text contains any of: `index of /`, `directory listing`, `data browser`, `file name`, `file size`, `[parentdir]`, etc.

Supported server styles: Apache, QData Data Browser, IIS, nginx autoindex.

---

## Resume & Deduplication

State is persisted to `downloads/.scraper_state.json`:

```json
{
  "visited":    ["http://...dir1/", "http://...dir2/"],
  "downloaded": { "http://.../file.pdf": { "size": 102400, "path": "..." } },
  "failed":     ["http://.../broken.zip"]
}
```

- Visited directories are never re-fetched
- Downloaded files are skipped if local size matches `Content-Length`
- Partial files are resumed using HTTP `Range: bytes=X-`
- Failed URLs are tracked separately and can be retried from the Summary dialog

---

## Retry Policy

| Attempt | Delay |
|---|---|
| 0 | Immediate circuit recovery wait |
| 1 | 10 s |
| 2 | 30 s |
| 3 | 60 s |
| 4 | 120 s |

`MAX_RETRIES = 4` — after all attempts, URL goes to `failed` list.

---

## UI Components

| Widget | Description |
|---|---|
| `Btn` | Custom flat button with hover + disabled state |
| `Bar` | Rounded canvas progress bar with `pulse()` animation |
| `ScanWindow` | Scan tree toplevel with dark-themed Treeview |
| `SummaryDialog` | Post-session stats and retry options |
| Activity Log | Colour-coded text widget (green=ok, red=err, yellow=warn, blue=info, purple=dir) |
| Status bar | Live counters: downloaded, skipped, errors, size, speed, elapsed |
| Tor status pill | Animated dot — yellow=checking, green=connected, red=failed |

---

## Dependencies

```
requests[socks]    HTTP + SOCKS5 proxy support
beautifulsoup4     HTML parsing
lxml               Fast HTML parser backend
PySocks            SOCKS5 support for requests
```

Install: run `install.bat` (or `pip install requests[socks] beautifulsoup4 lxml PySocks`)

Python 3.9+ required.

---

## Known Limitations & Future Ideas

- **No authentication support** — sites requiring HTTP Basic Auth are not handled
- **Single-threaded downloads** — files are downloaded one at a time (Tor bandwidth is the bottleneck anyway)
- **Windows-only launcher** — `run.bat` / `install.bat` are `.bat` files; Linux/macOS users can run `python onion_scraper_gui.py` directly
- **No bandwidth throttling** — could be added via `time.sleep()` between chunks
- **Scan window has no retry** — if the Tor circuit drops mid-scan, failed folders show in red but are not retried automatically
- **Tree not saveable** — scan results are lost when the window closes; could be serialised to JSON for later

---

## Version History

| Version | Changes |
|---|---|
| v1 | CLI tool — Tor check, directory detection, recursive download, resume |
| v2 | Tkinter GUI — dark mode, URL history, folder browser, progress bars, log view |
| v3 | Log file saving, summary dialog, retry policy, BFS crawler, shared circuit recovery, Scan Tree playbook mode |
