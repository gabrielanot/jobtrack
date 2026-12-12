# PyInstaller recipe for the JobTrack desktop app.
#
#   pip install -r requirements.txt -r packaging/requirements.txt
#   pyinstaller --noconfirm --clean packaging/jobtrack.spec
#
# Windows and Linux: one file, dist/JobTrack(.exe).
# macOS: an app bundle, dist/JobTrack.app.
#
# The builds are not code-signed, so Windows and macOS warn about an unknown
# developer the first time the app is opened. See README "Download the app".

import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

ROOT = Path(SPECPATH).parent  # noqa: F821 - defined by PyInstaller
VERSION = "0.2.0"

a = Analysis(  # noqa: F821
    [str(ROOT / "packaging" / "jobtrack_desktop.py")],
    pathex=[str(ROOT)],
    datas=[
        # The whole folder: index.html loads app.js and styles.css from /static.
        (str(ROOT / "frontend"), "frontend"),
        # python-docx needs its template files to write and read Word documents.
        *collect_data_files("docx"),
    ],
    # uvicorn picks its event loop and protocol modules by name at runtime.
    hiddenimports=collect_submodules("uvicorn"),
    excludes=["pytest", "_pytest", "ruff"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821

if sys.platform == "darwin":
    exe = EXE(  # noqa: F821
        pyz,
        a.scripts,
        [],
        exclude_binaries=True,
        name="JobTrack",
        console=False,
    )
    coll = COLLECT(exe, a.binaries, a.datas, name="JobTrack")  # noqa: F821
    app = BUNDLE(  # noqa: F821
        coll,
        name="JobTrack.app",
        bundle_identifier="io.github.gabrielanot.jobtrack",
        version=VERSION,
        info_plist={
            "CFBundleDisplayName": "JobTrack",
            "CFBundleShortVersionString": VERSION,
            "NSHighResolutionCapable": True,
        },
    )
else:
    exe = EXE(  # noqa: F821
        pyz,
        a.scripts,
        a.binaries,
        a.datas,
        [],
        name="JobTrack",
        console=False,
        upx=False,
    )
