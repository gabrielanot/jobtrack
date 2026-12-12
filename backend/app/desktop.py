"""
Desktop entry point: JobTrack as an app for people who don't use a terminal.

The packaged app (see packaging/) runs this when someone double-clicks it. It
keeps the data in the user's application-data folder, serves JobTrack on this
computer only and shows it in its own window; closing the window quits.
Opening the app again while it runs brings that window back.

Where no app window can be shown (the window library or, on Windows, Microsoft's
WebView2 engine is missing), JobTrack opens in the default browser instead, with
a small window to reopen it or quit.

`--self-test` starts the server with a temporary data folder, exercises it over
HTTP and exits with 0 on success, so builds can be checked without a screen.
`--check-window` opens the app window on a temporary folder, checks the page
loaded in it, and closes it again.

Settings must be in the environment before the app modules are imported, so
everything from the app is imported inside functions, after configure().
"""

from __future__ import annotations

import argparse
import contextlib
import json
import logging
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import uuid
import webbrowser
from logging.handlers import RotatingFileHandler
from pathlib import Path

APP_NAME = "JobTrack"
HOST = "127.0.0.1"

# How the window check recognises the app's pages; tests/test_desktop_pages.py
# keeps it in step with frontend/index.html.
PAGE_SELECTOR = 'section.page[id^="page-"]'
# A fixed port keeps the address the same between runs (bookmarks, browser
# history). If another program uses it, any free port is taken instead.
PREFERRED_PORT = 51735
HEALTH_MESSAGE = "JobTrack API is running"
STARTUP_TIMEOUT = 30

logger = logging.getLogger("jobtrack.desktop")

# Requests to our own server must never go through a proxy.
_local = urllib.request.build_opener(urllib.request.ProxyHandler({}))


# ==================== SETUP ====================


def data_folder() -> Path:
    """Where the user's data lives: the usual application-data folder of each system."""
    override = os.environ.get("JOBTRACK_DATA_DIR")
    if override:
        return Path(override)
    if sys.platform == "win32":
        base = Path(os.environ.get("APPDATA") or Path.home() / "AppData" / "Roaming")
    elif sys.platform == "darwin":
        base = Path.home() / "Library" / "Application Support"
    else:
        base = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return base / APP_NAME


def configure(folder: Path) -> None:
    """Point the app at the data folder and this computer only. Call before importing it."""
    folder.mkdir(parents=True, exist_ok=True)
    os.environ["DATABASE_PATH"] = str(folder / "jobtrack.db")
    os.environ["UPLOAD_DIR"] = str(folder / "resumes")
    os.environ["SETTINGS_PATH"] = str(folder / "settings.json")
    os.environ["JOBTRACK_ALLOWED_HOSTS"] = f"{HOST},localhost"


def setup_logging(folder: Path) -> Path:
    """Log to a file in the data folder: a windowed app has no terminal to print to."""
    log_file = folder / "jobtrack.log"
    handler = RotatingFileHandler(log_file, maxBytes=1_000_000, backupCount=1, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
    # Without a console (packaged on Windows) these are None, and any library
    # that writes to them would crash the app.
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w")  # noqa: SIM115 - lives as long as the app
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w")  # noqa: SIM115
    return log_file


# ==================== SERVER ====================


def url_for(port: int) -> str:
    return f"http://{HOST}:{port}/"


def is_jobtrack(port: int, timeout: float = 1.0) -> bool:
    """Whether JobTrack is answering on this port."""
    try:
        with _local.open(f"{url_for(port)}api", timeout=timeout) as response:
            return json.load(response).get("message") == HEALTH_MESSAGE
    except (OSError, ValueError, AttributeError):
        return False


def port_is_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        # As the server does: a port the last run just closed is free to reuse.
        # (On Windows this option means something else, and is not needed.)
        if sys.platform != "win32":
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind((HOST, port))
        except OSError:
            return False
    return True


def free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((HOST, 0))
        return sock.getsockname()[1]


def choose_port() -> int:
    return PREFERRED_PORT if port_is_free(PREFERRED_PORT) else free_port()


class Server:
    """The JobTrack web server, running in a background thread."""

    def __init__(self, port: int):
        import uvicorn

        from .main import app

        self.port = port
        self.url = url_for(port)
        # log_config=None keeps uvicorn on the app's logging setup (the log file).
        config = uvicorn.Config(app, host=HOST, port=port, log_config=None, access_log=False)
        self._server = uvicorn.Server(config)
        self._thread = threading.Thread(target=self._server.run, name="server", daemon=True)

    def start(self) -> None:
        self._thread.start()
        deadline = time.monotonic() + STARTUP_TIMEOUT
        while not self._server.started:
            if not self._thread.is_alive() or time.monotonic() > deadline:
                raise RuntimeError("The JobTrack server did not start. See jobtrack.log.")
            time.sleep(0.05)
        logger.info("JobTrack is running at %s", self.url)

    def stop(self) -> None:
        self._server.should_exit = True
        self._thread.join(timeout=10)


# ==================== SINGLE INSTANCE ====================


def instance_file(folder: Path) -> Path:
    return folder / "instance.json"


def running_instance(folder: Path) -> int | None:
    """The port of a JobTrack already running on this data folder, if any."""
    try:
        port = json.loads(instance_file(folder).read_text(encoding="utf-8"))["port"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return port if isinstance(port, int) and is_jobtrack(port) else None


def claim_instance(folder: Path, port: int) -> None:
    instance_file(folder).write_text(json.dumps({"port": port, "pid": os.getpid()}))


def release_instance(folder: Path) -> None:
    with contextlib.suppress(OSError, ValueError):
        path = instance_file(folder)
        if json.loads(path.read_text(encoding="utf-8")).get("pid") == os.getpid():
            path.unlink()


# ==================== APP WINDOW ====================

WINDOW_SIZE = (1280, 820)
WINDOW_MIN_SIZE = (960, 640)


def _web_engine_ready() -> bool:
    """Whether the app window can show JobTrack's pages on this computer."""
    import webview  # noqa: F401 - raises ImportError where the library is missing

    if sys.platform == "win32":
        # Without Microsoft's WebView2 runtime the window library falls back to
        # Internet Explorer's engine, which cannot run JobTrack's pages.
        from webview.platforms import winforms

        return winforms.renderer == "edgechromium"
    return True


class AppWindow:
    """JobTrack in its own window, as a normal program."""

    def __init__(self, url: str, folder: Path):
        import webview

        # Links to other sites (such as Anthropic's key page) open in the browser.
        webview.settings["OPEN_EXTERNAL_LINKS_IN_BROWSER"] = True
        self._webview = webview
        self._folder = folder
        self.window = webview.create_window(
            APP_NAME,
            url,
            width=WINDOW_SIZE[0],
            height=WINDOW_SIZE[1],
            min_size=WINDOW_MIN_SIZE,
            background_color="#FFFFFF",
            text_select=True,
        )

    def bring_to_front(self) -> None:
        with contextlib.suppress(Exception):
            self.window.restore()
            self.window.show()

    def run(self, on_start=None) -> None:
        """Show the window until it is closed."""
        self._webview.start(
            on_start,
            # Keep what the page stores (such as a dismissed welcome) between runs.
            private_mode=False,
            storage_path=str(self._folder / "window-data"),
            gui="gtk" if sys.platform.startswith("linux") else None,
        )


def add_desktop_routes(app_window: list, folder: Path) -> None:
    """
    Routes that exist only in the desktop app: a second launch brings the
    running window to the front, and Settings can open the data folder.
    """
    from .main import app

    def bring_to_front():
        if app_window:
            app_window[0].bring_to_front()
            return {"shown": True}
        return {"shown": False}

    def show_data_folder():
        open_folder(folder)
        return {"opened": True}

    for path, handler in (
        ("/api/desktop/show", bring_to_front),
        ("/api/desktop/open-data-folder", show_data_folder),
    ):
        app.add_api_route(path, handler, methods=["POST"], include_in_schema=False)


def show_app_window(url: str, folder: Path, app_window: list) -> bool:
    """Show JobTrack in its own window until it is closed. False if no window could be shown."""
    try:
        if not _web_engine_ready():
            logger.warning("No modern web engine for the app window; using the browser")
            return False
        window = AppWindow(url, folder)
    except Exception:
        logger.warning("The app window is not available; using the browser", exc_info=True)
        return False
    app_window.append(window)
    try:
        window.run()
    except Exception:
        logger.warning("The app window failed; using the browser", exc_info=True)
        app_window.clear()
        return False
    return True


# ==================== BROWSER FALLBACK ====================


def open_folder(folder: Path) -> None:
    if sys.platform == "win32":
        os.startfile(folder)  # type: ignore[attr-defined]
    elif sys.platform == "darwin":
        subprocess.Popen(["open", str(folder)])
    else:
        subprocess.Popen(["xdg-open", str(folder)])


def _sharp_text_on_windows() -> None:
    """Without this, Windows scales the window up and its text looks blurry."""
    if sys.platform == "win32":
        import ctypes

        with contextlib.suppress(AttributeError, OSError):
            ctypes.windll.shcore.SetProcessDpiAwareness(1)


def show_error(message: str) -> None:
    """Tell the user something went wrong, in a dialog when one can be shown."""
    try:
        import tkinter as tk
        from tkinter import messagebox

        _sharp_text_on_windows()
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror(APP_NAME, message)
        root.destroy()
    except Exception:  # noqa: BLE001 - no window system: the terminal is all there is
        print(message, file=sys.stderr)


def show_window(url: str, folder: Path) -> None:
    """A small window that keeps the app alive; closing it quits JobTrack."""
    import tkinter as tk
    from tkinter import ttk

    _sharp_text_on_windows()
    root = tk.Tk()
    root.title(APP_NAME)
    root.resizable(False, False)

    frame = ttk.Frame(root, padding=24)
    frame.grid()
    ttk.Label(frame, text="JobTrack is running", font=("TkDefaultFont", 14, "bold")).grid(
        column=0, row=0, columnspan=3, sticky="w"
    )
    ttk.Label(
        frame,
        text=(
            "JobTrack opened in your web browser.\n"
            "Keep this window open while you use it.\n"
            "Closing this window stops JobTrack."
        ),
        justify="left",
    ).grid(column=0, row=1, columnspan=3, sticky="w", pady=(8, 16))
    ttk.Button(frame, text="Open JobTrack", command=lambda: webbrowser.open(url)).grid(
        column=0, row=2, padx=(0, 8)
    )
    ttk.Button(frame, text="Open data folder", command=lambda: open_folder(folder)).grid(
        column=1, row=2, padx=(0, 8)
    )
    ttk.Button(frame, text="Quit", command=root.destroy).grid(column=2, row=2)

    root.protocol("WM_DELETE_WINDOW", root.destroy)
    root.lift()
    root.mainloop()


def wait_without_window() -> None:
    """Fallback when no window can be shown: run until interrupted."""
    print("JobTrack is running. Press Ctrl+C to stop it.")
    with contextlib.suppress(KeyboardInterrupt):
        while True:
            time.sleep(1)


# ==================== RUN ====================


def run() -> int:
    folder = data_folder()
    configure(folder)
    setup_logging(folder)

    port = running_instance(folder)
    if port is not None:
        logger.info("JobTrack is already running; bringing it to the front")
        try:
            _, body = _request(f"{url_for(port)}api/desktop/show", "POST")
            shown = json.loads(body).get("shown", False)
        except (OSError, ValueError):
            shown = False
        if not shown:
            webbrowser.open(url_for(port))
        return 0

    app_window: list[AppWindow] = []

    try:
        server = Server(choose_port())
        add_desktop_routes(app_window, folder)
        server.start()
    except Exception:
        logger.exception("JobTrack could not start")
        show_error(
            "JobTrack could not start.\n\n"
            f"Details are in the file jobtrack.log in this folder:\n{folder}"
        )
        return 1

    claim_instance(folder, server.port)
    try:
        if not show_app_window(server.url, folder, app_window):
            webbrowser.open(server.url)
            try:
                show_window(server.url, folder)
            except Exception:
                # No usable window system (a Linux machine without Tk): keep serving.
                logger.warning("No window could be shown; running in the terminal", exc_info=True)
                wait_without_window()
    finally:
        release_instance(folder)
        server.stop()
        logger.info("JobTrack stopped")
    return 0


def _request(url: str, method: str = "GET", data: bytes | None = None, headers=None):
    request = urllib.request.Request(url, data=data, method=method, headers=headers or {})
    with _local.open(request, timeout=30) as response:
        return response.status, response.read()


def _upload(url: str, filename: str, content: bytes):
    boundary = uuid.uuid4().hex
    body = (
        (
            f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"'
            "\r\nContent-Type: application/octet-stream\r\n\r\n"
        ).encode()
        + content
        + f"\r\n--{boundary}--\r\n".encode()
    )
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    return _request(url, "POST", body, headers)


def _sample_docx() -> bytes:
    """A small Word file, written with the library the app reads them with."""
    import io

    import docx

    document = docx.Document()
    document.add_paragraph("Analyst with SQL")
    buffer = io.BytesIO()
    document.save(buffer)
    return buffer.getvalue()


def _pdf_reader_works() -> bool:
    import io

    import pypdf

    from .file_service import extract_text_from_pdf

    writer = pypdf.PdfWriter()
    writer.add_blank_page(width=200, height=200)
    buffer = io.BytesIO()
    writer.write(buffer)
    return extract_text_from_pdf(buffer.getvalue()) == ""


def self_test(report: Path | None) -> int:
    """Start the app on a throwaway data folder and use it over HTTP."""
    lines: list[str] = []

    def check(name: str, condition: bool) -> None:
        lines.append(f"{'ok  ' if condition else 'FAIL'} {name}")
        if not condition:
            raise AssertionError(name)

    with tempfile.TemporaryDirectory(
        prefix="jobtrack-selftest-", ignore_cleanup_errors=True
    ) as temporary:
        folder = Path(temporary)
        configure(folder)
        setup_logging(folder)
        code = 1
        server = None
        try:
            server = Server(free_port())
            server.start()
            base = server.url

            check("health check answers", is_jobtrack(server.port, timeout=5))
            status, page = _request(base)
            check("page is served", status == 200 and b"<title>" in page)
            # The page is unusable without these, and a build can leave them out.
            assets = [_request(base + f"static/{name}") for name in ("app.js", "styles.css")]
            check("page scripts and styles are served", all(code == 200 for code, _ in assets))

            job = json.dumps({"company": "Acme", "position": "Analyst", "status": "applied"})
            status, body = _request(
                f"{base}api/jobs", "POST", job.encode(), {"Content-Type": "application/json"}
            )
            check("job is saved", status == 201 and json.loads(body)["date_applied"] is not None)

            status, body = _upload(f"{base}api/resumes/upload", "resume.docx", _sample_docx())
            check(
                "Word resume is uploaded and read",
                status == 201 and "Analyst with SQL" in json.loads(body)["content_preview"],
            )
            check("PDF reader loads", _pdf_reader_works())

            status, body = _request(f"{base}api/settings")
            settings = json.loads(body)
            check("settings answer", status == 200 and "ai" in settings)
            check(
                "data stays in the data folder",
                Path(settings["data_folder"]).resolve() == folder.resolve(),
            )

            try:
                _request(base, headers={"Host": "example.com"})
                rejected = False
            except urllib.error.HTTPError as error:
                rejected = error.code == 400
            check("other host names are refused", rejected)

            from .ats_service import is_configured

            check("AI client loads (no key set)", is_configured() in (True, False))
            code = 0
        except Exception as error:  # noqa: BLE001 - report any failure, then exit non-zero
            lines.append(f"FAIL {type(error).__name__}: {error}")
        finally:
            if server is not None:
                server.stop()
            logging.shutdown()

    lines.append("SELF-TEST PASSED" if code == 0 else "SELF-TEST FAILED")
    text = "\n".join(lines) + "\n"
    if report is not None:
        report.write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        sys.stdout.write(text)
    return code


def check_window(report: Path | None) -> int:
    """Open the app window on a throwaway data folder, check the page loads, close it."""
    lines: list[str] = []
    code = 1
    with tempfile.TemporaryDirectory(
        prefix="jobtrack-windowcheck-", ignore_cleanup_errors=True
    ) as temporary:
        folder = Path(temporary)
        configure(folder)
        setup_logging(folder)
        server = None
        try:
            server = Server(free_port())
            server.start()
            if not _web_engine_ready():
                raise RuntimeError("no modern web engine for the app window")
            window = AppWindow(server.url, folder)
            result: dict = {}

            def inspect():
                # Close the window whatever happens, so the check always ends.
                threading.Timer(60, window.window.destroy).start()
                try:
                    if window.window.events.loaded.wait(45):
                        result["title"] = window.window.evaluate_js("document.title")
                        result["pages"] = window.window.evaluate_js(
                            f"document.querySelectorAll('{PAGE_SELECTOR}').length"
                        )
                finally:
                    window.window.destroy()

            window.run(inspect)
            lines.append(f"page title in the window: {result.get('title')!r}")
            lines.append(f"pages found: {result.get('pages')!r}")
            if sys.platform == "win32":
                from webview.platforms import winforms

                lines.append(f"web engine: {winforms.renderer}")
            if "JobTrack" in str(result.get("title")) and result.get("pages"):
                code = 0
        except Exception as error:  # noqa: BLE001 - report any failure, then exit non-zero
            lines.append(f"FAIL {type(error).__name__}: {error}")
        finally:
            if server is not None:
                server.stop()
            logging.shutdown()

    lines.append("WINDOW CHECK PASSED" if code == 0 else "WINDOW CHECK FAILED")
    text = "\n".join(lines) + "\n"
    if report is not None:
        report.write_text(text, encoding="utf-8")
    if sys.stdout is not None:
        sys.stdout.write(text)
    return code


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog=APP_NAME, description="Run JobTrack as a desktop app")
    parser.add_argument("--self-test", action="store_true", help="check the app works, then exit")
    parser.add_argument(
        "--check-window", action="store_true", help="check the app window opens, then exit"
    )
    parser.add_argument("--report", type=Path, help="with a check: write the result here")
    # macOS may pass a process serial number when the app is opened from Finder.
    args, _ = parser.parse_known_args(argv)
    if args.self_test:
        return self_test(args.report)
    if args.check_window:
        return check_window(args.report)
    return run()


if __name__ == "__main__":
    sys.exit(main())
