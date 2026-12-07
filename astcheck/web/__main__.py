import threading
import webbrowser

import uvicorn

from .app import app

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}/"


def _open_browser():
    webbrowser.open(URL)


def main():
    threading.Timer(1.0, _open_browser).start()
    print(f"ASTCheck: {URL} (зупинити — Ctrl+C)")
    uvicorn.run(app, host=HOST, port=PORT, log_level="info")


if __name__ == "__main__":
    main()
