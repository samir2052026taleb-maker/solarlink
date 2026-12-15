"""Entry point for SolarLink.exe: starts the reader and opens it in its own window.

The window is Microsoft Edge WebView2 (built into Windows 10 and 11) through pywebview.
If that is missing, the program falls back to the default browser.
On every start it also makes sure there is a SolarLink shortcut on the Desktop and in the
Start menu that points at this .exe, so moving the .exe and starting it once fixes them.
"""

import os
import socket
import subprocess
import sys
import time
import webbrowser

from solarlink import server

TITLE = "SolarLink"


def exe_path() -> str:
    return sys.executable if getattr(sys, "frozen", False) else os.path.abspath(__file__)


def icon_path() -> str:
    return os.path.join(server.resource_dir(), "icon.ico")


def ensure_shortcuts() -> None:
    """Create or refresh the Desktop and Start menu shortcuts (Windows, .exe only)."""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    if os.path.exists(os.path.join(os.path.dirname(exe_path()), "installed.flag")):
        return  # the installer made the shortcuts (and the uninstaller removes them)
    target = exe_path().replace("'", "''")
    workdir = os.path.dirname(exe_path()).replace("'", "''")
    script = (
        "$w = New-Object -ComObject WScript.Shell;"
        "$places = @([Environment]::GetFolderPath('Desktop'), (Join-Path ([Environment]::GetFolderPath('Programs')) ''));"
        "foreach ($p in $places) {"
        "  $l = Join-Path $p 'SolarLink.lnk';"
        "  $s = $w.CreateShortcut($l);"
        f"  if ($s.TargetPath -ne '{target}') {{"
        f"    $s.TargetPath = '{target}'; $s.WorkingDirectory = '{workdir}';"
        f"    $s.IconLocation = '{target},0'; $s.Description = 'SolarLink'; $s.Save() }} }}"
    )
    try:
        subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
                       creationflags=0x08000000, timeout=20, check=False)  # CREATE_NO_WINDOW
    except Exception:
        pass


def already_running(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(0.5)
        return s.connect_ex((server.HOST, port)) == 0


def main() -> None:
    port = server.PORT
    srv = None
    if already_running(port):
        url = f"http://{server.HOST}:{port}/"  # a copy is already running: just open another window on it
    else:
        srv, url = server.start(port)
    ensure_shortcuts()
    try:
        import webview  # pywebview

        webview.create_window(TITLE, url, width=1320, height=880, min_size=(960, 620))
        webview.start(gui="edgechromium" if os.name == "nt" else None, icon=icon_path(), private_mode=False,
                      storage_path=os.path.join(server.data_dir(), "webview"))
    except Exception:
        webbrowser.open(url)
        try:
            while True:
                time.sleep(1)
        except KeyboardInterrupt:
            pass
    finally:
        if srv is not None:
            server.stop(srv)


if __name__ == "__main__":
    main()
