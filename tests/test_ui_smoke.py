# -*- coding: utf-8 -*-
"""Headless GUI path checks for settings and first-job construction."""

import os
import shutil
import tempfile
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_ORIGINAL_DATA_ENV = os.environ.get("AUTOFFMPEG_DATA_DIR")
_IMPORT_TMP = tempfile.mkdtemp(prefix="autoffmpeg-ui-import-")
if not _ORIGINAL_DATA_ENV:
    os.environ["AUTOFFMPEG_DATA_DIR"] = _IMPORT_TMP

from PyQt6.QtWidgets import QApplication

from autoffmpeg import config, ui, workers
from autoffmpeg.config import app_settings, sync_settings
from autoffmpeg.ui import AutoFfmpegGui

_MISSING = object()


class TestGuiSmoke(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.data_dir = tempfile.mkdtemp(prefix="autoffmpeg-ui-smoke-")
        cls._old_env = _ORIGINAL_DATA_ENV
        os.environ["AUTOFFMPEG_DATA_DIR"] = cls.data_dir
        cls._patches = []

        def patch(target, name, value):
            old = getattr(target, name, _MISSING)
            cls._patches.append((target, name, old))
            setattr(target, name, value)

        data_files = {
            "CONFIG_FILE": os.path.join(cls.data_dir, "config.ini"),
            "LOG_FILE": os.path.join(cls.data_dir, "autoffmpeg.log"),
            "QUEUE_FILE": os.path.join(cls.data_dir, "autoffmpeg_queue.json"),
            "PROFILE_FILE": os.path.join(cls.data_dir, "profile.txt"),
            "BINARY_DIR": os.path.join(cls.data_dir, "applications"),
            "DATA_DIR": cls.data_dir,
        }
        for name, value in data_files.items():
            patch(config, name, value)
        for name in ("CONFIG_FILE", "LOG_FILE", "QUEUE_FILE", "PROFILE_FILE",
                     "BINARY_DIR"):
            if hasattr(ui, name):
                patch(ui, name, data_files[name])
        patch(workers, "BINARY_DIR", data_files["BINARY_DIR"])
        # Keep hardware detection deterministic and fast for smoke tests.
        patch(workers, "detect_hw_encoders", lambda _ffmpeg: set())
        patch(workers, "detect_software_encoders", lambda _ffmpeg: set())

    @classmethod
    def tearDownClass(cls):
        sync_settings()
        for target, name, old in reversed(cls._patches):
            if old is _MISSING:
                try:
                    delattr(target, name)
                except AttributeError:
                    pass
            else:
                setattr(target, name, old)
        if cls._old_env is None:
            os.environ.pop("AUTOFFMPEG_DATA_DIR", None)
        else:
            os.environ["AUTOFFMPEG_DATA_DIR"] = cls._old_env
        cls.app.quit()
        cls.app.processEvents()
        shutil.rmtree(cls.data_dir, ignore_errors=True)
        shutil.rmtree(_IMPORT_TMP, ignore_errors=True)

    def _close_window(self, window):
        hw = getattr(window, "hw_thread", None)
        if hw is not None and hw.isRunning():
            hw.wait(3000)
        window.close()
        self.app.processEvents()
        if hw is not None and hw.isRunning():
            hw.wait(3000)
        self.app.processEvents()

    def test_output_base_container_and_default_job(self):
        window = AutoFfmpegGui()
        settings = app_settings()
        old_container = settings.value("container", "MP4")
        old_avisynth = settings.value("avisynth_enabled", False, type=bool)
        try:
            window.cmb_processor.setCurrentText("FFmpeg (filters and encoding)")
            window.cmb_container.setCurrentText("MP4")
            output_base = os.path.join(self.data_dir, "gui-smoke")
            window.set_output_base(output_base)
            options = window.collect_options()
            self.assertEqual(options.outputfile, output_base + ".mp4")

            window.inputfile = os.path.join(
                os.path.dirname(os.path.dirname(__file__)), "aaa.vob")
            window.inp_input.setText(window.inputfile)
            self.assertTrue(window.analyze())
            if window.audio_rows:
                window.audio_rows[0]["lang"].setEditText("ita")
                self.assertEqual(window.collect_options().audio[0].language,
                                 "ita")
            window.output_base = ""
            window.outputfile = ""
            window.inp_output.clear()
            options, jobs = window.prepare_jobs(silent=True)
            self.assertTrue(options.outputfile.endswith(".mp4"))
            self.assertTrue(jobs)
            self.assertFalse(any(".avs" in arg for arg in jobs[0].cmd))
        finally:
            self._close_window(window)
            settings.setValue("container", old_container)
            settings.setValue("avisynth_enabled", old_avisynth)
            sync_settings()

    def test_processing_engine_controls_avisynth_tab(self):
        window = AutoFfmpegGui()
        settings = app_settings()
        old_avisynth = settings.value("avisynth_enabled", False, type=bool)

        def tab_index(title):
            return window._tab_index(title)

        try:
            window.cmb_processor.setCurrentText("FFmpeg (filters and encoding)")
            self.assertTrue(window.tabs.isTabVisible(tab_index("Log")))
            self.assertTrue(
                window.tabs.isTabVisible(tab_index("Tools - Muxing")))
            self.assertTrue(
                window.tabs.isTabVisible(tab_index("Encoder options")))
            self.assertLess(tab_index("Encoder options"),
                            tab_index("Tools - Muxing"))
            self.assertFalse(window.tabs.isTabVisible(tab_index("AviSynth+")))

            window.cmb_processor.setCurrentText(
                "AviSynth+ (script and filters)")
            self.assertTrue(window.chk_avisynth.isChecked())
            self.assertTrue(window.tabs.isTabVisible(tab_index("AviSynth+")))

            window.cmb_avs_filter.setEditText("TemporalDegrain2")
            window.insert_avs_filter()
            self.assertGreaterEqual(
                window.cmb_avs_filter.findText("TemporalDegrain2"), 0)
            self.assertIn("src = src.TemporalDegrain2()",
                          window.txt_avs.toPlainText())
        finally:
            window.cmb_processor.setCurrentText("FFmpeg (filters and encoding)")
            self._close_window(window)
            settings.setValue("avisynth_enabled", old_avisynth)
            sync_settings()

    def test_encoder_option_capabilities_follow_backend(self):
        window = AutoFfmpegGui()
        try:
            def disabled_options():
                return {
                    window.tbl_encoder_options.item(row, 1).text()
                    for row in range(window.tbl_encoder_options.rowCount())
                    if window.tbl_encoder_options.item(row, 1)
                    and window.tbl_encoder_options.cellWidget(row, 2)
                    and not window.tbl_encoder_options.cellWidget(row, 2).isEnabled()
                }

            self.assertEqual(window.tbl_encoder_options.columnCount(), 4)
            self.assertNotIn("stats", disabled_options())
            window.cmb_external_encoder.setCurrentText("x264 CLI (external)")
            self.assertIn("stats", disabled_options())
            window.cmb_external_encoder.setCurrentText("FFmpeg (internal)")
            self.assertNotIn("stats", disabled_options())
            window.cmb_preset.setCurrentText("H.265 - medium")
            self.assertIn("bitrate", disabled_options())
            window.cmb_external_encoder.setCurrentText("x265 CLI (external)")
            self.assertNotIn("bitrate", disabled_options())
        finally:
            self._close_window(window)

    def test_log_keeps_user_scroll_position(self):
        window = AutoFfmpegGui()
        try:
            window.txt_log.setPlainText("\n".join(f"line {i}" for i in range(100)))
            scrollbar = window.txt_log.verticalScrollBar()
            scrollbar.setValue(scrollbar.maximum())
            window.append_log("tail")
            self.assertEqual(scrollbar.value(), scrollbar.maximum())

            scrollbar.setValue(max(0, scrollbar.maximum() - 20))
            old_value = scrollbar.value()
            window.append_log("new message")
            self.assertEqual(scrollbar.value(), old_value)
        finally:
            self._close_window(window)


if __name__ == "__main__":
    unittest.main()
