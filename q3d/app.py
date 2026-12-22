"""Точка входа приложения Q-3D: управление стартовым экраном и главным окном."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_API", "pyside6")

from PySide6.QtCore import QObject, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from . import APP_NAME, __version__
from .core import config
from .core.document import Document
from .ui import theme
from .ui.main_window import MainWindow
from .ui.start_screen import StartScreen


class Q3DApp(QObject):
    def __init__(self, argv: list[str]):
        super().__init__()
        self.qapp = QApplication(argv)
        self.qapp.setApplicationName(APP_NAME)
        self.qapp.setApplicationVersion(__version__)
        self.qapp.setStyle("Fusion")
        try:
            self.qapp.setFont(QFont("Segoe UI", 9))
        except Exception:
            pass
        self.settings = config.load_settings()
        self.start: StartScreen | None = None
        self.win: MainWindow | None = None
        self.apply_theme()

    # ------------------------------------------------------------------ тема
    def apply_theme(self) -> None:
        name = self.settings.get("theme", "dark")
        theme.ensure_assets(name)
        self.qapp.setStyleSheet(theme.stylesheet(name))

    # ------------------------------------------------------------------ окна
    def _open_window(self, doc: Document, path: str | None = None) -> MainWindow:
        win = MainWindow(self, doc, path)
        self.win = win
        if self.start is not None:
            self.start.close()
            self.start.deleteLater()
            self.start = None
        win.show()
        win.raise_()
        win.activateWindow()
        return win

    def show_start(self) -> None:
        self.start = StartScreen(self)
        self.start.show()
        self.start.raise_()
        self.start.activateWindow()

    def return_to_start(self, win=None) -> None:
        if win is not None and self.win is not win:
            return
        self.win = None
        QTimer.singleShot(0, self.show_start)

    def on_main_closed(self, win) -> None:
        if self.win is win:
            self.win = None
            self.qapp.quit()

    def quit(self) -> None:
        if self.win is not None:
            self.win.close()
        else:
            self.qapp.quit()

    # ------------------------------------------------------------------ действия стартового экрана
    def new_project(self) -> None:
        self._open_window(Document())

    def _dir(self) -> str:
        d = self.settings.get("last_dir")
        if d and os.path.isdir(d):
            return d
        return str(Path.home())

    def load_project_dialog(self) -> None:
        parent = self.win or self.start
        path, _ = QFileDialog.getOpenFileName(parent, "Загрузить проект", self._dir(),
                                              "Проекты Q-3D (*.q3d);;Все файлы (*.*)")
        if path:
            self.open_path(path)

    def open_path(self, path: str) -> bool:
        parent = self.win or self.start
        if not os.path.exists(path):
            QMessageBox.critical(parent, "Загрузить проект", f"Файл не найден:\n{path}")
            return False
        doc = Document()
        try:
            doc.load(path)
        except Exception as e:  # noqa: BLE001
            QMessageBox.critical(parent, "Загрузить проект",
                                 f"Не удалось открыть проект:\n{path}\n\n{e}\n\n"
                                 "Файл повреждён или создан несовместимой версией Q-3D.")
            return False
        config.add_recent(self.settings, path)
        win = self._open_window(doc, path)
        if win is not None:
            win.hint_label.setText(f"Открыт проект: {path}")
        return True

    def import_files_dialog(self) -> None:
        parent = self.win or self.start
        path, _ = QFileDialog.getOpenFileName(parent, "Импорт STEP/STL", self._dir(),
                                              "STEP и STL (*.step *.stp *.stl);;STEP (*.step *.stp);;STL (*.stl);;Все файлы (*.*)")
        if not path:
            return
        if self.win is None:
            win = self._open_window(Document())
        else:
            win = self.win
        win.import_path(path)

    def open_library_new(self) -> None:
        win = self.win if self.win is not None else self._open_window(Document())
        QTimer.singleShot(0, win.action_library)


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    args = list(argv[1:])
    selftest_report: str | None = None
    if "--selftest" in args:
        k = args.index("--selftest")
        selftest_report = args[k + 1] if k + 1 < len(args) else os.path.join(os.getcwd(), "q3d_selftest.json")
        del args[k:k + 2 if k + 1 < len(args) else k + 1]
    file_arg = None
    qt_argv = [argv[0]]
    for a in args:
        if file_arg is None and os.path.exists(a):
            file_arg = a
        else:
            qt_argv.append(a)
    app = Q3DApp(qt_argv)
    if selftest_report is not None:
        from .selftest import run as run_selftest

        return run_selftest(app, selftest_report)
    if file_arg:
        ext = Path(file_arg).suffix.lower()
        if ext == ".q3d":
            if not app.open_path(file_arg):
                if app.win is None:
                    app.show_start()
        else:
            win = app._open_window(Document())
            QTimer.singleShot(0, lambda p=file_arg: win.import_path(p))
    else:
        app.show_start()
    return app.qapp.exec()
