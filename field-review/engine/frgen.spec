# PyInstaller spec: one-file frgen(.exe) used as the Field Review desktop sidecar.
# pyinstaller --noconfirm frgen.spec
from PyInstaller.utils.hooks import collect_all, collect_submodules

datas, binaries, hidden = [("frgen/resources", "frgen/resources")], [], collect_submodules("frgen")
for pkg in ("pymupdf", "fitz", "anthropic", "docx", "openpyxl"):
    d, b, h = collect_all(pkg)
    datas += d; binaries += b; hidden += h

EXCLUDES = ["tkinter", "matplotlib", "pytest", "IPython", "scipy", "pandas", "torch", "tensorflow", "sklearn",
            "PyQt5", "PyQt6", "PySide2", "PySide6", "numba", "sympy", "boto3", "botocore", "google", "jupyter",
            "notebook", "lxml.html.clean", "pyarrow", "h5py", "sqlalchemy", "playwright", "docutils", "setuptools", "cv2"]

a = Analysis(["frgen_entry.py"], pathex=["."], binaries=binaries, datas=datas, hiddenimports=hidden,
             excludes=EXCLUDES, noarchive=False)
pyz = PYZ(a.pure)
exe = EXE(pyz, a.scripts, a.binaries, a.datas, [], name="frgen", console=True, upx=False, strip=False)
