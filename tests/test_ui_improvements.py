# -*- coding: utf-8 -*-
"""Headless tests for the UI improvements (auto output, validation, queue...)."""

import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_IMPORT_TMP = tempfile.mkdtemp(prefix="autoffmpeg-ui-import-")
os.environ.setdefault("AUTOFFMPEG_DATA_DIR", _IMPORT_TMP)

from PyQt6.QtCore import Qt, QThread, pyqtSignal
from PyQt6.QtWidgets import QApplication, QMessageBox, QScrollArea

from autoffmpeg import config, ui, workers
from autoffmpeg.config import app_settings, sync_settings
from autoffmpeg.core import EncodeJob, job_to_dict
from autoffmpeg.ui import AutoFfmpegGui, mode_id, mode_is, parse_probe_data

_MISSING = object()


class TestUiImprovements(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])
        cls.data_dir = tempfile.mkdtemp(prefix="autoffmpeg-ui-improvements-")
        cls._old_env = os.environ.get("AUTOFFMPEG_DATA_DIR")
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
        patch(workers, "detect_hw_encoders", lambda _ffmpeg: set())
        patch(workers, "detect_software_encoders", lambda _ffmpeg: set())
        cls.work = tempfile.mkdtemp(prefix="autoffmpeg-ui-work-")
        cls.media = os.path.abspath(
            os.path.join(os.path.dirname(os.path.dirname(__file__)), "aaa.vob"))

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
        shutil.rmtree(cls.work, ignore_errors=True)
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

    def _new_window(self):
        window = AutoFfmpegGui()
        return window

    def _fake_media(self, name):
        path = os.path.join(self.work, name)
        with open(path, "wb") as fh:
            fh.write(b"")
        return path

    # ------------------------------------------------------------------ #
    def test_auto_output_follows_input_and_user_lock(self):
        window = self._new_window()
        try:
            window.cmb_container.setCurrentText("MP4")
            first = self._fake_media("first.mkv")
            second = self._fake_media("second.mkv")
            third = self._fake_media("third.mkv")
            window.load_file(first)
            out1 = window.outputfile
            self.assertTrue(out1.endswith("first.mp4"))
            self.assertIn("first", window.lbl_effective_output.text())
            window.load_file(second)
            out2 = window.outputfile
            self.assertTrue(out2.endswith("second.mp4"))
            self.assertNotEqual(out1, out2)
            self.assertFalse(window.output_user_locked)
            # User editing locks the output path.
            window.on_output_base_changed(
                os.path.join(self.work, "custom"))
            self.assertTrue(window.output_user_locked)
            self.assertTrue(window.output_user_edited)
            window.load_file(third)
            self.assertEqual(window.outputfile,
                             os.path.join(self.work, "custom.mp4"))
            self.assertIn("Output effettivo:", window.lbl_effective_output.text())
            self.assertIn("custom.mp4", window.lbl_effective_output.text())
        finally:
            self._close_window(window)

    def test_preflight_banner_and_effective_output_and_get_int(self):
        window = self._new_window()
        window.show()
        try:
            self.assertIn("Output effettivo:", window.lbl_effective_output.text())
            missing_dir = os.path.join(self.work, "no-such-dir", "out")
            window.set_output_base(missing_dir)
            opts, jobs = window.prepare_jobs(silent=True)
            self.assertEqual(jobs, [])
            self.assertTrue(window.lbl_preflight_banner.isVisible())
            self.assertIn("cartella di output non esiste",
                          window.lbl_preflight_banner.text().lower())
            self.assertTrue(window.current_preflight_issues())
            # preview_command(silent=True) keeps the reason visible.
            window.preview_command(silent=True)
            self.assertIn("Preflight failed", window.txt_cmd.toPlainText())
            # Invalid numeric get_int records an error instead of silently
            # inventing a value.
            window.inp_bitrate.setText("abc")
            value = window.get_int(window.inp_bitrate, 2000)
            self.assertEqual(value, 2000)
            self.assertTrue(window.last_field_error)
            self.assertIn(window.inp_bitrate, window._field_errors)
            window.inp_bitrate.setText("2000")
            # Field validation: trim, fps, crop and odd dimensions.
            window.inputfile = self.media
            window.inp_input.setText(self.media)
            window.probe.vwidth = 100
            window.probe.vheight = 100
            window.inp_trim_start.setText("00:00:10")
            window.inp_trim_end.setText("00:00:05")
            window.cmb_framerate.setCurrentText("nope")
            window.inp_leftcrop.setText("90")
            window.inp_rightcrop.setText("90")
            window.inp_width.setText("101")
            messages = [i.message for i in window._validate_fields()]
            joined = " ".join(messages).lower()
            self.assertIn("trim end", joined)
            self.assertIn("fps", joined)
            self.assertIn("crop", joined)
            self.assertIn("pari", joined)
        finally:
            self._close_window(window)

    def test_overwrite_confirmation_and_same_file(self):
        window = self._new_window()
        try:
            input_path = self._fake_media("input.mp4")
            output_path = self._fake_media("existing.mp4")
            with mock.patch.object(QMessageBox, "exec",
                                   return_value=QMessageBox.DialogCode.Rejected):
                self.assertFalse(window.confirm_overwrite(
                    output_path, [input_path]))
            with mock.patch.object(QMessageBox, "exec",
                                   return_value=QMessageBox.DialogCode.Accepted):
                self.assertTrue(window.confirm_overwrite(
                    output_path, [input_path]))
            with mock.patch.object(QMessageBox, "critical",
                                   return_value=None) as critical:
                self.assertFalse(window.confirm_overwrite(
                    input_path, [input_path]))
                self.assertTrue(critical.called)
            # New output path does not ask.
            new_output = os.path.join(self.work, "new-output.mp4")
            self.assertTrue(window.confirm_overwrite(new_output, [input_path]))
        finally:
            self._close_window(window)

    def test_disabled_ui_during_encode(self):
        class FakeEncodeThread(QThread):
            log_line = pyqtSignal(str)
            progress = pyqtSignal(int, str)
            stats = pyqtSignal(str)
            job_started = pyqtSignal(int, str)
            job_done = pyqtSignal(int, int)
            all_done = pyqtSignal()

            def __init__(self, jobs, parent=None):
                super().__init__(parent)
                self.jobs = jobs
                self._cancel = False
                self._release = threading.Event()
                self._finished_emitted = False

            def cancel(self):
                self._cancel = True
                self._release.set()

            def run(self):
                self.job_started.emit(0, "Fake job")
                self._release.wait(5)
                self.job_done.emit(0, -1 if self._cancel else 0)
                self.all_done.emit()
                self._finished_emitted = True

        window = self._new_window()
        try:
            output_path = os.path.join(self.work, "encode-out.mp4")
            job = EncodeJob("Fake job", ["ffmpeg", "-i", self.media,
                                         output_path], 1.0)
            with mock.patch.object(ui, "EncodeThread", FakeEncodeThread):
                started = window.run_jobs([job])
                self.assertTrue(started)
                self.assertFalse(window.btn_encode.isEnabled())
                self.assertFalse(window.btn_addqueue.isEnabled())
                self.assertFalse(window.btn_startqueue.isEnabled())
                self.assertTrue(window.btn_cancel.isEnabled())
                self.assertFalse(window.cmb_preset.isEnabled())
                self.assertFalse(window.btn_wizard.isEnabled())
                self.assertFalse(window.btn_mux_mkvmerge.isEnabled())
                window.thread._release.set()
                self.assertTrue(window.thread.wait(5000))
                self.app.processEvents()
                self.app.processEvents()
            self.assertTrue(window.btn_encode.isEnabled())
            self.assertTrue(window.btn_addqueue.isEnabled())
            self.assertFalse(window.btn_cancel.isEnabled())
        finally:
            self._close_window(window)

    def test_queue_atomic_save_state_and_load_sanitize(self):
        window = self._new_window()
        try:
            window.list_queue.clear()
            data = job_to_dict(EncodeJob(
                "Queue job", ["ffmpeg", "-i", self.media, "out.mp4"], 12.0))
            data["_output"] = "out.mp4"
            window._add_queue_item(data)
            window._update_queue_summary()
            self.assertTrue(window.save_queue(log=False, warn=False))
            with open(ui.QUEUE_FILE, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(len(saved), 1)
            self.assertEqual(saved[0]["_state"], "pending")
            item = window.list_queue.item(0)
            self.assertIn("[PENDING]", item.text())
            window._update_queue_item_data(item, _state="failed", _error="boom")
            self.assertIn("[FAILED]", item.text())
            self.assertEqual(window.retry_failed_queue(), 1)
            self.assertEqual(
                item.data(Qt.ItemDataRole.UserRole)["_state"], "pending")
            window._update_queue_item_data(item, _state="done")
            window.save_queue(log=False, warn=False)
            # Malformed entries and unsafe cleanup paths are rejected.
            good = job_to_dict(EncodeJob(
                "Good", ["ffmpeg", "-i", self.media, "good.mp4"], 5.0))
            good["cleanup"] = ["/etc/passwd",
                               os.path.join(self.data_dir, "safe.tmp")]
            bad = {"label": "Broken", "cmd": []}
            with open(ui.QUEUE_FILE, "w", encoding="utf-8") as fh:
                json.dump([good, bad, "not-an-object"], fh)
            loaded = window.load_queue(interactive=False)
            self.assertEqual(loaded, 1)
            self.assertEqual(window.list_queue.count(), 1)
            stored = window.list_queue.item(0).data(Qt.ItemDataRole.UserRole)
            self.assertNotIn("/etc/passwd", stored["cleanup"])
            self.assertIn(os.path.join(self.data_dir, "safe.tmp"),
                          stored["cleanup"])
            # Interactive load supports Append/Sostituisci.
            with mock.patch.object(window, "_ask_queue_load_mode",
                                   return_value="replace"):
                loaded = window.load_queue(interactive=True)
            self.assertEqual(loaded, 1)
            self.assertEqual(window.list_queue.count(), 1)
            window._update_queue_item_data(window.list_queue.item(0),
                                           _state="done")
            window.remove_completed_queue()
            self.assertEqual(window.list_queue.count(), 0)
        finally:
            self._close_window(window)

    def test_accessibility_scroll_log_shortcuts_and_theme(self):
        window = self._new_window()
        try:
            for widget in (window.inp_input, window.inp_output,
                           window.cmb_preset, window.sld_quality,
                           window.inp_bitrate, window.audio_list,
                           window.subtitle_list, window.btn_encode,
                           window.btn_wizard, window.txt_cmd):
                self.assertTrue(widget.accessibleName())
                self.assertTrue(widget.toolTip())
            self.assertEqual(window.txt_log.maximumBlockCount(), 20000)
            for index in range(window.tabs.count()):
                self.assertIsInstance(window.tabs.widget(index), QScrollArea)
            self.assertEqual(window.action_open.shortcut().toString(),
                             "Ctrl+O")
            self.assertEqual(window.action_quit.shortcut().toString(),
                             "Ctrl+Q")
            self.assertEqual(window.action_manual.shortcut().toString(), "F1")
            self.assertEqual(window.action_reset_command.shortcut().toString(),
                             "Ctrl+R")
            self.assertTrue(window.qapp.styleSheet())
            self.assertEqual(mode_id("Copy video"), "copy")
            self.assertTrue(mode_is(window.cmb_mode, "crf"))
            self.assertEqual(window.mode_id("Remux (copy all)"), "remux")
            # Log levels, filter and export.
            window.log("[error] something broke")
            window.append_log("[warning] careful")
            self.assertTrue(window._log_history)
            window.inp_log_filter.setText("broke")
            self.assertIn("something broke", window.txt_log.toPlainText())
            export_path = os.path.join(self.work, "exported.log")
            self.assertTrue(window.export_log(export_path))
            with open(export_path, encoding="utf-8") as fh:
                self.assertIn("something broke", fh.read())
            window.inp_log_filter.clear()
            # Log file receives worker lines as well.
            window.append_log("worker line written to file")
            window.close_log_file()
            if os.path.exists(ui.LOG_FILE):
                with open(ui.LOG_FILE, encoding="utf-8",
                          errors="replace") as fh:
                    self.assertIn("worker line written to file", fh.read())
            # Theme preference including "system" is saved and applied.
            with mock.patch.object(window.qapp, "setStyleSheet") as set_ss:
                window.set_theme_preference("system")
                self.assertTrue(set_ss.called)
                self.assertEqual(window.theme_preference, "system")
                self.assertIn(window.theme, ("dark", "light"))
                self.assertTrue(window.theme_btn.text())
                window.set_theme_preference("dark")
        finally:
            self._close_window(window)

    def test_wizard_modal_single_instance(self):
        instances = []

        class FakeWizard:
            def __init__(self, window):
                self.window = window
                self.visible = False
                self.attributes = []
                self.modality = None
                instances.append(self)

            def setAttribute(self, attr, value):
                self.attributes.append((attr, value))

            def setWindowModality(self, modality):
                self.modality = modality

            def exec(self):
                self.visible = True
                assert not self.window.btn_wizard.isEnabled()
                assert self.window.wizard is self
                return 0

            def isVisible(self):
                return self.visible

        window = self._new_window()
        try:
            with mock.patch.object(ui, "QuickEncodeWizard", FakeWizard):
                window.open_wizard()
            self.assertEqual(len(instances), 1)
            wizard = instances[0]
            self.assertIn((Qt.WidgetAttribute.WA_DeleteOnClose, True),
                          wizard.attributes)
            self.assertEqual(wizard.modality,
                             Qt.WindowModality.ApplicationModal)
            self.assertTrue(window.btn_wizard.isEnabled())
            self.assertIsNone(window.wizard)
        finally:
            self._close_window(window)

    def test_probe_metadata_and_dv_false_positive(self):
        data = {
            "format": {"duration": "10.0"},
            "streams": [
                {"codec_type": "video", "codec_name": "mjpeg",
                 "width": 600, "height": 600,
                 "disposition": {"attached_pic": 1}},
                {"codec_type": "video", "codec_name": "hevc",
                 "width": 3840, "height": 2160,
                 "r_frame_rate": "24000/1001",
                 "pix_fmt": "yuv420p10le", "color_range": "tv",
                 "chroma_location": "topleft", "field_order": "progressive",
                 "tags": {"title": "Dolby Vision trailer", "language": "eng"},
                 "side_data_list": [
                     {"side_data_type": "DOVI configuration record",
                      "dv_profile": 8},
                     {"side_data_type": "Display Matrix", "rotation": -90},
                     {"side_data_type": "HDR Dynamic Metadata ITU-T T.35"},
                 ]},
                {"codec_type": "audio", "codec_name": "aac",
                 "tags": {"language": "ita"}},
            ],
        }
        probe = parse_probe_data(data)
        self.assertTrue(probe.has_video)
        self.assertEqual((probe.vwidth, probe.vheight), (3840, 2160))
        self.assertEqual(probe.pix_fmt, "yuv420p10le")
        self.assertEqual(probe.color_range, "tv")
        self.assertEqual(probe.chroma_location, "topleft")
        self.assertEqual(probe.field_order, "progressive")
        self.assertEqual(probe.rotation, 270)
        self.assertTrue(probe.source_dv)
        self.assertEqual(probe.dv_profile, 8)
        self.assertTrue(probe.hdr10plus)
        self.assertEqual(len(probe.audio_tracks), 1)
        # A title containing "Dolby" alone must not trigger DV detection.
        plain = {
            "format": {"duration": "5"},
            "streams": [{"codec_type": "video", "codec_name": "h264",
                         "width": 1280, "height": 720,
                         "tags": {"title": "Dolby surround"}}],
        }
        plain_probe = parse_probe_data(plain)
        self.assertFalse(plain_probe.source_dv)

        window = self._new_window()
        try:
            window.audio_tracks = [{"codec_type": "audio"}]
            window.inputfile = os.path.join(self.work, "missing-file.mkv")
            self.assertFalse(window.analyze())
            self.assertEqual(window.audio_tracks, [])
            self.assertEqual(window.audio_rows, [])
            self.assertEqual(window.audio_list.count(), 0)
        finally:
            self._close_window(window)

    def test_new_controls_collect_options_and_persist(self):
        window = self._new_window()
        try:
            containers = [window.cmb_container.itemData(i)
                          for i in range(window.cmb_container.count())]
            self.assertIn("webm", containers)
            self.assertIn("ts", containers)
            self.assertIn("Decodifica hardware", window.cmb_hwaccel.toolTip())
            self.assertIsNotNone(window.cmb_denoise)
            self.assertEqual(window.chk_deband.text(), "Deband (gradienti)")
            self.assertTrue(hasattr(window, "inp_lut"))
            self.assertTrue(hasattr(window, "btn_lut_browse"))
            self.assertIsNotNone(window.cmb_quality_metric)
            self.assertIsNotNone(window.chk_quality_auto)
            self.assertIsNotNone(window.btn_quality_measure)
            self.assertIsNotNone(window.lbl_quality_result)
            self.assertIsNotNone(window.chk_adaptive_crf)
            self.assertIsNotNone(window.spin_vmaf_target)
            self.assertIsNotNone(window.btn_adaptive_crf)
            self.assertGreaterEqual(window.spin_vmaf_target.minimum(), 50)
            self.assertLessEqual(window.spin_vmaf_target.maximum(), 100)
            # Container WebM/TS and automatic output extension.
            window.cmb_container.setCurrentText("WebM")
            self.assertEqual(window.container, "webm")
            clip = self._fake_media("clip.mkv")
            window.load_file(clip)
            self.assertTrue(window.outputfile.endswith(".webm"))
            window.cmb_container.setCurrentText("MPEG-TS")
            self.assertEqual(window.container, "ts")
            self.assertTrue(window.outputfile.endswith(".ts"))
            # New options.
            window.cmb_hwaccel.setCurrentIndex(
                window.cmb_hwaccel.findData("cuda"))
            window.cmb_denoise.setCurrentIndex(
                window.cmb_denoise.findData("medium"))
            window.chk_deband.setChecked(True)
            lut = os.path.join(self.work, "look.cube")
            with open(lut, "w", encoding="utf-8") as fh:
                fh.write("LUT_3D_SIZE 2\n")
            window.inp_lut.setText(lut)
            window.cmb_quality_metric.setCurrentIndex(
                window.cmb_quality_metric.findData("vmaf"))
            window.chk_quality_auto.setChecked(True)
            window.spin_vmaf_target.setValue(93.5)
            options = window.collect_options()
            self.assertEqual(options.hwaccel, "cuda")
            self.assertEqual(options.denoise, "medium")
            self.assertTrue(options.deband)
            self.assertEqual(options.lut_path, lut)
            self.assertEqual(options.quality_metric, "vmaf")
            self.assertAlmostEqual(options.adaptive_crf_target, 93.5)
            # Missing LUT is reported as a field error.
            window.inp_lut.setText(os.path.join(self.work, "missing.cube"))
            issues = window._validate_fields()
            self.assertTrue(any("LUT" in issue.message for issue in issues))
            window.inp_lut.setText(lut)
        finally:
            self._close_window(window)
        # Persistence across a new window.
        window2 = self._new_window()
        try:
            self.assertEqual(window2.container, "ts")
            self.assertEqual(window2.cmb_hwaccel.currentData(), "cuda")
            self.assertEqual(window2.cmb_denoise.currentData(), "medium")
            self.assertTrue(window2.chk_deband.isChecked())
            self.assertEqual(window2.inp_lut.text(), lut)
            self.assertEqual(window2.cmb_quality_metric.currentData(), "vmaf")
            self.assertTrue(window2.chk_quality_auto.isChecked())
            self.assertAlmostEqual(window2.spin_vmaf_target.value(), 93.5)
        finally:
            self._close_window(window2)

    def test_device_profile_applies_settings(self):
        window = self._new_window()
        try:
            window.load_file(self.media, wait=True)
            self.assertTrue(window.audio_rows)
            profiles = getattr(window, "_device_profiles", {})
            self.assertTrue(profiles)
            name = next((n for n in profiles if "Mobile" in n), None)
            if name is None:
                name = next(n for n in profiles if n != "Personalizzato")
            settings = profiles[name]
            window.cmb_device_profile.setCurrentText(name)
            self.assertIn("device profile applied", " ".join(
                line for line, _lvl in window._log_history))
            if settings.get("family") == "x264":
                self.assertTrue(window.cmb_preset.currentText().startswith(
                    "H.264"))
            if settings.get("container"):
                self.assertEqual(window.container,
                                 str(settings["container"]).lower())
            if settings.get("quality") is not None:
                self.assertEqual(window.sld_quality.value(),
                                 int(settings["quality"]))
            if settings.get("width"):
                self.assertEqual(window.inp_width.text(),
                                 str(settings["width"]))
            codec = settings.get("audio_codec")
            if codec:
                self.assertEqual(window.audio_rows[0]["codec"].currentText(),
                                 codec)
            before = (window.cmb_preset.currentText(),
                      window.sld_quality.value(), window.container)
            window.cmb_device_profile.setCurrentText("Personalizzato")
            self.assertEqual(before, (window.cmb_preset.currentText(),
                                      window.sld_quality.value(),
                                      window.container))
            # Log message also available via apply_device_profile helper.
            if name != "Personalizzato":
                self.assertTrue(window.apply_device_profile(name))
        finally:
            self._close_window(window)

    def test_quality_metrics_and_workers(self):
        parsed = ui.parse_quality_metrics(
            "SSIM All:0.9812 PSNR average:44.5 VMAF score: 95.25")
        self.assertAlmostEqual(parsed.get("ssim"), 0.9812, places=3)
        self.assertAlmostEqual(parsed.get("psnr"), 44.5, places=1)
        self.assertAlmostEqual(parsed.get("vmaf"), 95.25, places=1)

        results = []
        errors = []
        worker = ui.QualityWorker("ffmpeg", "ref.mkv", "out.mkv", ["vmaf"])
        worker.result.connect(results.append)
        worker.error.connect(errors.append)
        with mock.patch.object(
                ui, "_run_worker_subprocess",
                return_value=(0, "VMAF score: 96.1", "", False, False)):
            worker.start()
            self.assertTrue(worker.wait(5000))
        self.app.processEvents()
        self.assertFalse(errors)
        self.assertEqual(len(results), 1)
        self.assertAlmostEqual(results[0].get("vmaf"), 96.1, places=1)

        window = self._new_window()
        try:
            window.inputfile = self.media
            base = os.path.join(self.work, "quality-out")
            window.set_output_base(base)
            output = base + "." + window.container
            with open(output, "wb") as fh:
                fh.write(b"fake")
            window.cmb_quality_metric.setCurrentIndex(
                window.cmb_quality_metric.findData("psnr"))
            with mock.patch.object(
                    ui, "_run_worker_subprocess",
                    return_value=(0, "PSNR average: 41.7", "", False, False)):
                started = window.measure_quality()
                self.assertIsNotNone(started)
                self.assertTrue(started.wait(5000))
                self.app.processEvents()
                self.app.processEvents()
            self.assertAlmostEqual(
                window.last_quality_result.get("psnr"), 41.7, places=1)
            self.assertIn("PSNR", window.lbl_quality_result.text())
            # Missing output is reported without blocking.
            window.set_output_base(os.path.join(self.work, "no-output"))
            window.cmb_quality_metric.setCurrentIndex(
                window.cmb_quality_metric.findData("ssim"))
            self.assertIsNone(window.measure_quality())
            self.assertIn("Output non trovato",
                          window.lbl_quality_result.text())
        finally:
            self._close_window(window)

    def test_adaptive_crf_checkbox_controls_controls(self):
        window = self._new_window()
        try:
            self.assertTrue(window.chk_adaptive_crf.isChecked())
            self.assertTrue(window.btn_adaptive_crf.isEnabled())
            self.assertTrue(window.spin_vmaf_target.isEnabled())
            window.chk_adaptive_crf.setChecked(False)
            self.assertFalse(window.btn_adaptive_crf.isEnabled())
            self.assertFalse(window.spin_vmaf_target.isEnabled())
            window.chk_adaptive_crf.setChecked(True)
            self.assertTrue(window.btn_adaptive_crf.isEnabled())
            self.assertTrue(window.spin_vmaf_target.isEnabled())
        finally:
            self._close_window(window)

    def test_adaptive_crf_worker_and_ui(self):
        state = {"crf": None}

        def fake_run(cmd, timeout=0, cancel_check=None):
            if any("libvmaf" in str(part) for part in cmd):
                crf = state.get("crf", 23)
                vmaf = 99.0 - max(0, crf - 14) * 1.5
                return 0, f"VMAF score: {vmaf:.2f}", "", False, False
            for i, part in enumerate(cmd):
                if part == "-crf" and i + 1 < len(cmd):
                    state["crf"] = int(cmd[i + 1])
            return 0, "", "", False, False

        results = []
        errors = []
        worker = ui.AdaptiveCrfWorker(
            "ffmpeg", self.media, "x264",
            {"family": "x264", "xpreset": "veryfast"}, 95.0)
        worker.result.connect(results.append)
        worker.error.connect(errors.append)
        with mock.patch.object(ui, "_run_worker_subprocess",
                               side_effect=fake_run):
            worker.start()
            self.assertTrue(worker.wait(10000))
        self.app.processEvents()
        self.assertFalse(errors)
        self.assertEqual(len(results), 1)
        self.assertIn("crf", results[0])
        self.assertTrue(results[0]["samples"])
        chosen = results[0]["crf"]
        self.assertGreaterEqual(chosen, 0)
        self.assertLessEqual(chosen, 51)

        window = self._new_window()
        try:
            window.inputfile = self.media
            window.cmb_preset.setCurrentText("H.264 - medium")
            window.cmb_mode.setCurrentText("Quality (CRF)")
            window.spin_vmaf_target.setValue(95.0)
            state["crf"] = None
            with mock.patch.object(ui, "_run_worker_subprocess",
                                   side_effect=fake_run):
                started = window.run_adaptive_crf()
                self.assertIsNotNone(started)
                self.assertTrue(started.wait(10000))
                self.app.processEvents()
                self.app.processEvents()
            self.assertIsNotNone(window.last_adaptive_crf)
            self.assertEqual(window.sld_quality.value(),
                             window.last_adaptive_crf)
            self.assertEqual(ui.mode_id(window.cmb_mode), "crf")
            self.assertIn("CRF adattiva", window.lbl_quality_result.text())
        finally:
            self._close_window(window)

    def test_resume_interrupted_queue(self):
        window = self._new_window()
        try:
            window.list_queue.clear()
            running = job_to_dict(EncodeJob(
                "Interrupted job",
                ["ffmpeg", "-i", self.media, "out1.mp4"], 10.0))
            running["_state"] = "running"
            running["_output"] = "out1.mp4"
            done = job_to_dict(EncodeJob(
                "Done job", ["ffmpeg", "-i", self.media, "out2.mp4"], 5.0))
            done["_state"] = "done"
            done["_output"] = "out2.mp4"
            with open(ui.QUEUE_FILE, "w", encoding="utf-8") as fh:
                json.dump([running, done], fh)
            loaded = window.load_queue(interactive=False)
            self.assertEqual(loaded, 2)
            self.assertEqual(window.list_queue.count(), 2)
            states = [window.list_queue.item(i).data(
                Qt.ItemDataRole.UserRole)["_state"] for i in range(2)]
            self.assertEqual(states, ["interrupted", "done"])
            self.assertFalse(window.btn_resume_jobs.isHidden())
            self.assertIn("Riprendi 1 job interrotti",
                          window.btn_resume_jobs.text())
            with mock.patch.object(window, "startqueue",
                                   return_value=True) as start_mock:
                count = window.resume_interrupted_jobs(confirm=False)
                self.assertEqual(count, 1)
                self.assertTrue(start_mock.called)
            states = [window.list_queue.item(i).data(
                Qt.ItemDataRole.UserRole)["_state"] for i in range(2)]
            self.assertEqual(states, ["pending", "done"])
            # Saving keeps the per-item state and marks active jobs interrupted
            # on close/cancel.
            window._update_queue_item_data(
                window.list_queue.item(0), _state="running")
            window.save_queue(log=False, warn=False)
            with open(ui.QUEUE_FILE, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved[0]["_state"], "running")
            window._queue_running = True
            window._queue_run_rows = [(window.list_queue.item(0),
                                       saved[0])]
            with mock.patch.object(window, "_confirm_close_during_encode",
                                   return_value=True), \
                    mock.patch.object(window, "_stop_workers_for_close",
                                      return_value=[]):
                window.close()
                self.app.processEvents()
            with open(ui.QUEUE_FILE, encoding="utf-8") as fh:
                saved = json.load(fh)
            self.assertEqual(saved[0]["_state"], "interrupted")
            self.assertEqual(saved[1]["_state"], "done")
        finally:
            self._close_window(window)

    def test_language_menu_and_apply_language(self):
        window = self._new_window()
        try:
            self.assertTrue(hasattr(window, "language_menu"))
            self.assertEqual(window.action_language_system.data(), "system")
            self.assertEqual(window.action_language_en.data(), "en")
            self.assertEqual(window.action_language_it.data(), "it")
            temp_app = tempfile.mkdtemp(prefix="autoffmpeg-lang-")
            try:
                i18n = os.path.join(temp_app, "assets", "i18n")
                os.makedirs(i18n, exist_ok=True)
                qm = os.path.join(i18n, "autoffmpeg_it.qm")
                with open(qm, "wb") as fh:
                    fh.write(b"fake-qm")
                with mock.patch.object(ui, "APP_DIR", temp_app), \
                        mock.patch.object(ui.QTranslator, "load",
                                          return_value=True):
                    loaded = window.apply_language("it")
                self.assertTrue(loaded)
                self.assertEqual(window._language_pref, "it")
                self.assertEqual(app_settings().value("language"), "it")
                self.assertTrue(window.action_language_it.isChecked())
                window.set_language_preference("en")
                self.assertEqual(window._language_pref, "en")
                self.assertEqual(app_settings().value("language"), "en")
                self.assertTrue(window.action_language_en.isChecked())
                window.set_language_preference("system")
                self.assertEqual(window._language_pref, "system")
                self.assertTrue(window.action_language_system.isChecked())
            finally:
                shutil.rmtree(temp_app, ignore_errors=True)
        finally:
            self._close_window(window)

    def test_sidebar_navigation_changes_tabs(self):
        window = self._new_window()
        try:
            self.assertTrue(hasattr(window, "nav_sidebar"))
            self.assertEqual(window.nav_sidebar.objectName(), "navSidebar")
            self.assertGreaterEqual(window.nav_sidebar.count(), 5)
            # Clicking a sidebar item selects the corresponding main tab.
            for row in range(window.nav_sidebar.count()):
                window.nav_sidebar.setCurrentRow(row)
                self.app.processEvents()
                self.assertGreaterEqual(window.tabs.currentIndex(), 0)
            labels = [window.nav_sidebar.item(i).text()
                      for i in range(window.nav_sidebar.count())]
            tracks_row = next(i for i, text in enumerate(labels)
                              if "Tracce" in text)
            window.nav_sidebar.setCurrentRow(tracks_row)
            self.app.processEvents()
            self.assertEqual(
                window._tab_keys[window.tabs.currentIndex()], "Tracks")
            log_row = next(i for i, text in enumerate(labels)
                           if "Log" in text)
            window.nav_sidebar.setCurrentRow(log_row)
            self.app.processEvents()
            self.assertEqual(
                window._tab_keys[window.tabs.currentIndex()], "Log")
            # Selecting a tab synchronizes the sidebar.
            queue_index = window._tab_index("Queue")
            window.tabs.setCurrentIndex(queue_index)
            self.app.processEvents()
            current_item = window.nav_sidebar.currentItem()
            self.assertIsNotNone(current_item)
            self.assertIn("Output", current_item.text())
        finally:
            self._close_window(window)

    def test_batch_folder_per_file_outputs_async(self):
        window = self._new_window()
        try:
            window.cmb_container.setCurrentText("MP4")
            window.cmb_mode.setCurrentText("Quality (CRF)")
            window.cmb_preset.setCurrentText("H.264 - medium")
            folder = os.path.join(self.work, "batch")
            os.makedirs(folder, exist_ok=True)
            a = os.path.join(folder, "clip_a.vob")
            b = os.path.join(folder, "clip_b.vob")
            shutil.copyfile(self.media, a)
            shutil.copyfile(self.media, b)
            window.list_queue.clear()
            worker = window.add_folder_from_path(folder, wait=True)
            self.assertIsNotNone(worker)
            self.app.processEvents()
            count = window.list_queue.count()
            self.assertGreaterEqual(count, 2)
            outputs = set()
            for i in range(count):
                data = window.list_queue.item(i).data(
                    Qt.ItemDataRole.UserRole)
                outputs.add(data.get("_output", ""))
            outputs.discard("")
            self.assertGreaterEqual(len(outputs), 2)
            joined = " ".join(outputs)
            self.assertIn("clip_a", joined)
            self.assertIn("clip_b", joined)
        finally:
            self._close_window(window)


    def test_language_switch_retranslates_whole_ui(self):
        window = self._new_window()
        try:
            window.set_language_preference("it")
            self.app.processEvents()
            self.assertEqual(window._ui_language, "it")
            self.assertEqual(window.btn_encode.text(), "Codifica")
            self.assertEqual(window._tab_keys[3], "Tracks")
            self.assertEqual(window.tabs.tabText(3), "Tracce")
            self.assertEqual(window.nav_sidebar.item(0).text(), "1 Sorgente")
            self.assertIn("Output effettivo", window.lbl_effective_output.text())
            window.set_language_preference("en")
            self.app.processEvents()
            self.assertEqual(window._ui_language, "en")
            self.assertEqual(window.btn_encode.text(), "Encode")
            self.assertEqual(window.tabs.tabText(3), "Tracks")
            self.assertEqual(window.nav_sidebar.item(0).text(), "1 Source")
            self.assertIn("Effective output", window.lbl_effective_output.text())
            window.set_language_preference("it")
            self.app.processEvents()
            self.assertEqual(window.btn_encode.text(), "Codifica")
            self.assertEqual(window.tabs.tabText(3), "Tracce")
        finally:
            self._close_window(window)

    def test_adaptive_crf_measures_only_the_sample_window(self):
        window = self._new_window()
        try:
            calls = []

            def fake_run(cmd, timeout, cancel_check=None):
                calls.append(list(cmd))
                if "libvmaf" in " ".join(cmd):
                    return (0, '[libvmaf] VMAF score: 96.5', "", False, False)
                # probe encode: write a tiny file so the worker sees it
                if cmd and cmd[-1] not in ("-",) and not cmd[-1].startswith("-"):
                    try:
                        with open(cmd[-1], "wb") as fh:
                            fh.write(b"x")
                    except OSError:
                        pass
                return (0, "", "", False, False)

            worker = ui.AdaptiveCrfWorker(
                "ffmpeg", self._fake_media("src.mkv"), "x264",
                {"xpreset": "ultrafast"}, 95.0, trim_start="10",
                max_iterations=1, sample_duration=2.0)
            results = []
            errors = []
            worker.result.connect(results.append)
            worker.error.connect(errors.append)
            with mock.patch.object(ui, "_run_worker_subprocess",
                                   side_effect=fake_run):
                worker.run()
            self.assertFalse(errors, errors)
            self.assertTrue(results, calls)
            vmaf_cmds = [c for c in calls if "libvmaf" in " ".join(c)]
            self.assertTrue(vmaf_cmds)
            cmd = vmaf_cmds[0]
            # Reference and distorted must both be limited to the probe window.
            self.assertEqual(cmd.count("-ss"), 1)
            self.assertEqual(cmd.count("-t"), 2)
            self.assertEqual(cmd[cmd.index("-ss") + 1], "10")
        finally:
            self._close_window(window)


    def test_external_pass1_devnull_not_treated_as_output_and_auto_hwaccel(self):
        window = self._new_window()
        try:
            from autoffmpeg.core import EncodeJob
            pass1 = EncodeJob("Pass 1", [], pipeline=[[
                "ffmpeg", "-i", "a.mkv", "-f", "yuv4mpegpipe", "-"],
                ["x264", "--stats", "s", "--output", "/dev/null", "-"]])
            self.assertEqual(ui._job_output_path(pass1), "")
            real = EncodeJob("Mux", ["tool", "-o", "out.mkv"],
                             final_output="out.mkv")
            self.assertEqual(ui._job_output_path(real), "out.mkv")
            # confirm_jobs_overwrite must not ask about pass-1 /dev/null
            with mock.patch.object(window, "confirm_overwrite",
                                   return_value=True) as confirm:
                self.assertTrue(window.confirm_jobs_overwrite([pass1, real]))
            self.assertEqual(confirm.call_count, 1)
            self.assertEqual(confirm.call_args[0][0], "out.mkv")
            # Auto hwaccel resolves to a real backend or software, never
            # FFmpeg's noisy "-hwaccel auto" CUDA probe.
            window.available_encoders = {"h264_vaapi"}
            with mock.patch.object(config, "detect_vaapi_device",
                                   return_value="/dev/dri/renderD128"), \
                    mock.patch.object(os.path, "exists", return_value=True):
                self.assertEqual(window._resolve_hwaccel("auto"), "vaapi")
            window.available_encoders = {"h264_nvenc"}
            self.assertEqual(window._resolve_hwaccel("auto"), "cuda")
            window.available_encoders = set()
            self.assertEqual(window._resolve_hwaccel("auto"), "")
            self.assertEqual(window._resolve_hwaccel("cuda"), "cuda")
        finally:
            self._close_window(window)

    def test_error_banner_is_compact_and_collapsible(self):
        window = self._new_window()
        window.show()
        window.tabs.setCurrentIndex(window._tab_index("Video"))
        try:
            window._recent_job_lines.extend(
                f"[pipeline 1] error line {i}" for i in range(20))
            window._show_encode_error(1)
            self.app.processEvents()
            self.assertTrue(window.error_banner.isVisible())
            self.assertFalse(window.txt_encode_error.isVisible())
            self.assertLess(window.error_banner.height(), 80)
            window.toggle_encode_error_details()
            self.assertTrue(window.txt_encode_error.isVisible())
            self.assertLess(window.error_banner.height(), 200)
            window.toggle_encode_error_details()
            self.assertFalse(window.txt_encode_error.isVisible())
            window.hide_encode_error()
            self.assertFalse(window.error_banner.isVisible())
            # Error banner collapsed must keep the Video tab usable without
            # scrolling at the standard window size.
            window.resize(1100, 820)
            self.app.processEvents()
            scroll = window.tabs.currentWidget()
            self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
        finally:
            self._close_window(window)


    def test_video_tab_compact_without_scroll(self):
        window = self._new_window()
        window.show()
        window.tabs.setCurrentIndex(window._tab_index("Video"))
        try:
            for size in ((1100, 820), (960, 900)):
                window.resize(*size)
                self.app.processEvents()
                scroll = window.tabs.currentWidget()
                scroll.ensureVisible(0, 0)
                self.app.processEvents()
                self.assertEqual(scroll.horizontalScrollBar().maximum(), 0)
                self.assertEqual(scroll.verticalScrollBar().maximum(), 0)
            self.assertIsNotNone(window.nav_sidebar.currentItem())
            self.assertTrue(window.nav_sidebar.currentItem().text())
            self.assertGreaterEqual(window.cmb_device_profile.minimumWidth(), 160)
        finally:
            self._close_window(window)

if __name__ == "__main__":
    unittest.main()
