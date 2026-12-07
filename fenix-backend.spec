# PyInstaller recipe for the bundled Fenix backend (no Python needed on the target PC).
# Build:  .venv\Scripts\pyinstaller.exe fenix-backend.spec --noconfirm
# Output: dist\fenix-backend\fenix-backend.exe  (the Electron app ships this folder)
from PyInstaller.utils.hooks import collect_all, collect_data_files

datas = [("web", "web"), ("models", "models")]
binaries = []
hiddenimports = ["agent", "voice", "fenix_tools.computer", "fenix_tools.flights", "fenix_tools.location",
                 "fenix_tools.schedules", "fenix_tools.weather", "fenix_tools.registry", "fenix_tools.config",
                 "fenix_tools.store", "fenix_tools.memory", "fenix_tools.reminders", "fenix_tools.media",
                 "fenix_tools.watches", "fenix_tools.homeassistant",
                 "fenix_tools.screen", "fenix_tools.events", "fenix_tools.shifts", "fenix_tools.spreadsheets", "fenix_tools.artifacts", "fenix_tools.dash", "fenix_tools.bank", "fenix_tools.terminal", "fenix_tools.editor", "fenix_tools.attachments", "fenix_tools.library", "fenix_tools.camera", "fenix_tools.presence", "fenix_tools.views"]

# Packages with native libraries or data files PyInstaller can't discover on its own.
for pkg in ("faster_whisper", "ctranslate2", "onnxruntime", "tokenizers", "av", "edge_tts", "anthropic",
            "pycaw", "comtypes", "winrt", "openpyxl", "winpty", "fido2", "cryptography", "cv2"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hiddenimports += h
datas += collect_data_files("certifi")

a = Analysis(
    ["app.py"],
    pathex=["."],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "mcp", "PyInstaller", "pytest", "IPython", "matplotlib"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz, a.scripts, [],
    exclude_binaries=True,
    name="fenix-backend",
    icon="web/phoenix.ico",
    console=False,  # no console window
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="fenix-backend", upx=False)
