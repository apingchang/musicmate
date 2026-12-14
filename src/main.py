""" 2026 MusicMate 練琴寶 - 主程式進入點"""

import os
import sys
from pathlib import Path


def _configure_linux_ime() -> None:
    """Linux PyQt6 輸入法相容橋接：
    PyQt6 官方套件僅內建 ibus / compose 插件而未附帶 fcitx5 插件；
    當系統使用 fcitx5（QT_IM_MODULE=fcitx/fcitx5）且當前 Qt6 插件目錄無 fcitx 插件時，
    自動切換為 QT_IM_MODULE=ibus，透過 fcitx5 內建的 org.freedesktop.IBus 介面正常輸入中文。
    """
    if not sys.platform.startswith("linux"):
        return
    im_mod = os.environ.get("QT_IM_MODULE", "").strip().lower()
    xmod = os.environ.get("XMODIFIERS", "").lower()
    if im_mod in ("fcitx", "fcitx5") or (not im_mod and "fcitx" in xmod):
        try:
            from PyQt6.QtCore import QLibraryInfo
            p_dir = Path(QLibraryInfo.path(QLibraryInfo.LibraryPath.PluginsPath)) / "platforminputcontexts"
            has_fcitx = p_dir.is_dir() and any("fcitx" in f.name.lower() for f in p_dir.iterdir())
            has_ibus = p_dir.is_dir() and any("ibus" in f.name.lower() for f in p_dir.iterdir())
            if not has_fcitx and has_ibus:
                os.environ["QT_IM_MODULE"] = "ibus"
        except Exception:
            os.environ["QT_IM_MODULE"] = "ibus"


def main():
    _configure_linux_ime()
    from PyQt6.QtWidgets import QApplication
    from src.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    # X11 WM_CLASS 僅支援 ASCII/Latin-1，設為英文避免 Ubuntu 工作列游標懸停顯示亂碼
    app.setApplicationName("MusicMate")
    app.setApplicationDisplayName("練琴寶 MusicMate")
    app.setOrganizationName("MusicMate")

    window = MainWindow()
    window.show()

    sys.exit(app.exec())


if __name__ == "__main__":
    main()