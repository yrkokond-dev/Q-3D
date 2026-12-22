# Runtime-hook PyInstaller: до импорта VTK сообщаем, что Qt-биндинги — PySide6.
import os

os.environ.setdefault("QT_API", "pyside6")
os.environ["QT_API"] = "pyside6"
