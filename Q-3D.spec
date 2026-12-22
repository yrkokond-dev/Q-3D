# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller spec для Q-3D: onedir-сборка (dist/Q-3D/Q-3D.exe), без консольного окна."""
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_all, collect_submodules

ROOT = Path(SPECPATH)
PACKAGING = ROOT / "packaging"

datas = []
binaries = []
hiddenimports = []


def add_all(pkg: str) -> None:
    d, b, h = collect_all(pkg)
    datas.extend(d)
    binaries.extend(b)
    hiddenimports.extend(h)


# OpenCASCADE: один большой .pyd + множество python-шимов; собираем целиком
add_all("OCP")
add_all("cadquery_ocp_proxy")

# VTK: только реально используемые модули; их DLL из vtk.libs подтягивают хуки hooks-contrib
# и анализ зависимостей PyInstaller (полный collect_all дал бы лишние ~250 МБ).
hiddenimports.extend(collect_submodules("vtkmodules.qt"))
hiddenimports += [
    "vtkmodules",
    "vtkmodules.util.numpy_support",
    "vtkmodules.vtkCommonCore",
    "vtkmodules.vtkCommonDataModel",
    "vtkmodules.vtkCommonMath",
    "vtkmodules.vtkCommonTransforms",
    "vtkmodules.vtkCommonExecutionModel",
    "vtkmodules.vtkCommonMisc",
    "vtkmodules.vtkFiltersCore",
    "vtkmodules.vtkFiltersSources",
    "vtkmodules.vtkFiltersGeneral",
    "vtkmodules.vtkFiltersGeometry",
    "vtkmodules.vtkRenderingCore",
    "vtkmodules.vtkRenderingOpenGL2",
    "vtkmodules.vtkRenderingFreeType",
    "vtkmodules.vtkRenderingContextOpenGL2",
    "vtkmodules.vtkInteractionStyle",
]

# Явно включаем модуль самопроверки и запуск
hiddenimports += ["q3d.selftest"]

a = Analysis(
    ["run.py"],
    pathex=[str(ROOT)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[str(PACKAGING / "rthook_qtapi.py")],
    excludes=[
        "matplotlib", "PIL", "pytest", "_pytest", "tkinter", "setuptools", "pip",
        "IPython", "PyQt5", "PyQt6", "PySide2", "scipy", "pandas", "sympy",
    ],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="Q-3D",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PACKAGING / "Q-3D.ico"),
    version=str(PACKAGING / "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="Q-3D",
)
