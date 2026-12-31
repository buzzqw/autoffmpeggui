# -*- coding: utf-8 -*-
# AutoFFmpegGui v2 - PyQt6
# SPDX-License-Identifier: EUPL-1.2
# Licensed under the EUPL v1.2 (see LICENSE file in the project root).
"""Application entry point."""

import os
import sys

from PyQt6.QtGui import QFont, QFontDatabase
from PyQt6.QtWidgets import QApplication

from .config import APP_DIR
from .ui import AutoFfmpegGui


def _application_font():
    mono = os.path.join(APP_DIR, "DejaVuSansMono.ttf")
    if os.path.exists(mono):
        font_id = QFontDatabase.addApplicationFont(mono)
        families = (QFontDatabase.applicationFontFamilies(font_id)
                    if font_id >= 0 else [])
        if families:
            font = QFont(families[0])
            font.setPointSize(9)
            return font
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
    if font.pointSizeF() <= 0:
        font.setPointSize(10)
    return font


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("AutoFFmpegGui")
    app.setFont(_application_font())
    win = AutoFfmpegGui()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
