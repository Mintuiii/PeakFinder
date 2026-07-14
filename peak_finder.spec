from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)

# pywebview is installed for Windows builds. Browser-mode builds on other
# platforms remain valid when the optional package is unavailable.
try:
    webview_datas, webview_binaries, webview_hiddenimports = collect_all("webview")
except Exception:
    webview_datas, webview_binaries, webview_hiddenimports = [], [], []

frontend = root / "frontend" / "dist"
if not (frontend / "index.html").exists():
    raise SystemExit("Build the frontend first: cd frontend && npm ci && npm run build")

a = Analysis(
    [str(root / "launcher.py")],
    pathex=[str(root)],
    binaries=webview_binaries,
    datas=[(str(frontend), "frontend/dist"), *webview_datas],
    hiddenimports=webview_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.datas,
    [],
    name="PeakFinder",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(root / "assets" / "peak-finder.ico"),
)
