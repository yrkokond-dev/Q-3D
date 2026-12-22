"""Сборка Q-3D.exe (onedir + zip) одной командой.

    .venv\\Scripts\\python.exe tools\\build_exe.py

Шаги: проверка/установка PyInstaller, генерация иконки, сборка по Q-3D.spec,
самопроверка готового exe (--selftest), упаковка dist/Q-3D-win64.zip.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
APP_DIR = DIST / "Q-3D"
EXE = APP_DIR / "Q-3D.exe"
ZIP = DIST / "Q-3D-win64.zip"
BUILD = ROOT / "build"

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass


def run(cmd: list[str], cwd: Path = ROOT, timeout: int | None = None, log: Path | None = None) -> subprocess.CompletedProcess:
    print(">>", " ".join(str(c) for c in cmd[:4]), "..." if len(cmd) > 4 else "", flush=True)
    if log is not None:
        with open(log, "w", encoding="utf-8", errors="replace") as fh:
            proc = subprocess.run(cmd, cwd=str(cwd), stdout=fh, stderr=subprocess.STDOUT, timeout=timeout)
        return proc
    return subprocess.run(cmd, cwd=str(cwd), timeout=timeout)


def ensure_pyinstaller() -> None:
    try:
        import PyInstaller  # noqa: F401
        return
    except Exception:
        pass
    print("Установка PyInstaller в .venv ...", flush=True)
    r = run([sys.executable, "-m", "pip", "install", "pyinstaller"])
    if r.returncode != 0:
        raise SystemExit("Не удалось установить PyInstaller")


def dir_size_mb(path: Path) -> float:
    total = 0
    for p in path.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total / (1024 * 1024)


def make_zip() -> None:
    if ZIP.exists():
        ZIP.unlink()
    print("Упаковка в zip ...", flush=True)
    with zipfile.ZipFile(ZIP, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for p in sorted(APP_DIR.rglob("*")):
            if p.is_file():
                zf.write(p, Path("Q-3D") / p.relative_to(APP_DIR))


def selftest() -> bool:
    report_path = BUILD / "selftest_report.json"
    if report_path.exists():
        report_path.unlink()
    print("Самопроверка exe (--selftest) ...", flush=True)
    try:
        r = run([str(EXE), "--selftest", str(report_path)], timeout=150)
    except subprocess.TimeoutExpired:
        print("ОШИБКА: exe не завершил самопроверку за 150 с")
        return False
    if not report_path.exists():
        print(f"ОШИБКА: отчёт самопроверки не создан (код выхода exe: {r.returncode})")
        return False
    data = json.loads(report_path.read_text(encoding="utf-8"))
    print(f"  ok={data.get('ok')}  версия={data.get('version')}  frozen={data.get('frozen')}  время={data.get('elapsed_s')} с")
    for k, v in (data.get("checks") or {}).items():
        print(f"  {k}: {v}")
    if data.get("error"):
        print("  ошибка:\n" + str(data["error"]))
    return bool(data.get("ok")) and r.returncode == 0


def main() -> int:
    t0 = time.time()
    ensure_pyinstaller()

    sys.path.insert(0, str(ROOT / "tools"))
    import make_icon
    ico = make_icon.generate_icon()
    print(f"Иконка: {ico.relative_to(ROOT)} ({ico.stat().st_size} байт)", flush=True)

    BUILD.mkdir(exist_ok=True)
    log = BUILD / "pyinstaller.log"
    proc = run([sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--log-level", "WARN", str(ROOT / "Q-3D.spec")],
               timeout=2400, log=log)
    if proc.returncode != 0 or not EXE.exists():
        print("ОШИБКА сборки PyInstaller. Последние строки лога:")
        try:
            lines = log.read_text(encoding="utf-8", errors="replace").splitlines()
            print("\n".join(lines[-40:]))
        except Exception:
            pass
        return 1
    print(f"Сборка PyInstaller завершена за {time.time() - t0:.0f} с", flush=True)

    ok = selftest()
    if not ok:
        print("Самопроверка exe НЕ пройдена — см. build/selftest_report.json и build/pyinstaller.log")
        return 1

    make_zip()
    print("")
    print(f"Готово: {EXE}")
    print(f"  папка dist/Q-3D: {dir_size_mb(APP_DIR):.0f} МБ")
    print(f"  архив {ZIP.name}: {ZIP.stat().st_size / (1024 * 1024):.0f} МБ")
    print(f"  всего времени: {time.time() - t0:.0f} с")
    return 0


if __name__ == "__main__":
    sys.exit(main())
