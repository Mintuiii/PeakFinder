from pathlib import Path

from PyInstaller.utils.hooks import collect_all

root = Path(SPECPATH)

try:
    webview_datas, webview_binaries, webview_hiddenimports = collect_all("webview")
except Exception:
    webview_datas, webview_binaries, webview_hiddenimports = [], [], []

frontend = root / "frontend" / "dist"
if not (frontend / "index.html").exists():
    raise SystemExit("The bundled frontend is missing. Run build_frontend.bat first.")

a = Analysis(
    [str(root / "launcher.py")],
    pathex=[str(root)],
    binaries=webview_binaries,
    datas=[(str(frontend), "frontend/dist"), *webview_datas],
    hiddenimports=webview_hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(root / "portable_runtime.py")],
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
    name="PeakFinder-Portable",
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
