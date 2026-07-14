"""Launch Peak Finder as a single local desktop process."""

from __future__ import annotations

import socket
import sys
import threading
import time
import urllib.request
import webbrowser

import uvicorn

from .main import app


def _available_port(start: int = 8765, attempts: int = 40) -> int:
    for port in range(start, start + attempts):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            try:
                sock.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _wait_for_server(url: str, timeout: float = 12.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(url + "/api/health", timeout=0.8) as response:
                if response.status == 200:
                    return True
        except Exception:
            time.sleep(0.15)
    return False


def _native_window(server: uvicorn.Server, url: str) -> bool:
    if sys.platform != "win32":
        return False
    try:
        import webview  # type: ignore
    except Exception:
        return False

    thread = threading.Thread(target=server.run, name="peak-finder-server", daemon=True)
    thread.start()
    if not _wait_for_server(url):
        server.should_exit = True
        thread.join(timeout=4)
        return False

    try:
        webview.create_window(
            "Peak Finder",
            url,
            width=1280,
            height=820,
            min_size=(960, 640),
            background_color="#090811",
            text_select=True,
        )
        webview.start(debug=False)
    except Exception:
        # A missing/broken WebView runtime should never prevent browser mode.
        server.should_exit = True
        thread.join(timeout=4)
        return False

    server.should_exit = True
    thread.join(timeout=4)
    return True


def main() -> None:
    port = _available_port()
    url = f"http://127.0.0.1:{port}"
    config = uvicorn.Config(
        app,
        host="127.0.0.1",
        port=port,
        log_level="warning",
        access_log=False,
    )
    server = uvicorn.Server(config)

    if _native_window(server, url):
        return

    # A native-window startup failure marks that Server instance for exit.
    # Recreate it before falling back to the normal browser launcher.
    if server.should_exit:
        server = uvicorn.Server(config)

    timer = threading.Timer(0.9, lambda: webbrowser.open(url))
    timer.daemon = True
    timer.start()
    try:
        server.run()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
