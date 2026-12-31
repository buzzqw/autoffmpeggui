# -*- coding: utf-8 -*-
"""Infrastructure tests: workers, config paths, atomicity and helpers."""

import hashlib
import os
import stat
import subprocess
import sys
import tempfile
import time
import unittest
import zipfile
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import QApplication

from autoffmpeg import config, workers
from autoffmpeg.workers import CropThread, DownloadThread, EncodeThread


_APP_INSTANCE = None


def _app():
    global _APP_INSTANCE
    if _APP_INSTANCE is None:
        _APP_INSTANCE = QApplication.instance() or QApplication([])
    return _APP_INSTANCE


def _drain_events():
    app = _app()
    for _ in range(10):
        app.processEvents()
        time.sleep(0.005)


_APP_INSTANCE = QApplication.instance() or QApplication([])


def _job(label, cmd, **kwargs):
    defaults = dict(duration=0.0, measures=[], cleanup=[], pipeline=[],
                    is_video=True)
    defaults.update(kwargs)
    return SimpleNamespace(label=label, cmd=list(cmd), **defaults)


def _run_cancellable(worker, cancel_after):
    """Start *worker* as a QThread, pump events, cancel after a delay."""
    _app()
    worker.start()
    start = time.monotonic()
    cancelled = False
    app = _app()
    while not worker.isFinished() and time.monotonic() - start < 6.0:
        app.processEvents()
        if not cancelled and time.monotonic() - start >= cancel_after:
            worker.cancel()
            cancelled = True
        time.sleep(0.02)
    worker.wait(2000)
    elapsed = time.monotonic() - start
    _drain_events()
    return elapsed


def _run_worker(worker):
    logs = []
    codes = []
    started = []
    all_done = []
    progress = []
    stats = []
    worker.log_line.connect(lambda line: logs.append(line))
    worker.job_started.connect(lambda i, label: started.append((i, label)))
    worker.job_done.connect(lambda i, code: codes.append((i, code)))
    worker.all_done.connect(lambda: all_done.append(True))
    worker.progress.connect(lambda pct, label: progress.append((pct, label)))
    worker.stats.connect(lambda text: stats.append(text))
    worker.run()
    _drain_events()
    return {
        "logs": logs,
        "codes": codes,
        "started": started,
        "all_done": all_done,
        "progress": progress,
        "stats": stats,
    }


def _contrast_ratio(hex1, hex2):
    def luminance(value):
        value = value.lstrip("#")
        channels = [int(value[i:i + 2], 16) / 255.0
                    for i in (0, 2, 4)]
        linear = [c / 12.92 if c <= 0.03928 else
                  ((c + 0.055) / 1.055) ** 2.4 for c in channels]
        return (0.2126 * linear[0] + 0.7152 * linear[1] +
                0.0722 * linear[2])
    l1, l2 = sorted((luminance(hex1), luminance(hex2)), reverse=True)
    return (l1 + 0.05) / (l2 + 0.05)


class TestConfigImprovements(unittest.TestCase):
    def test_data_dir_paths_and_env_override(self):
        self.assertEqual(os.path.dirname(config.CONFIG_FILE), config.DATA_DIR)
        self.assertEqual(os.path.dirname(config.LOG_FILE), config.DATA_DIR)
        self.assertEqual(os.path.dirname(config.QUEUE_FILE), config.DATA_DIR)
        self.assertEqual(os.path.dirname(config.BINARY_DIR), config.DATA_DIR)
        with tempfile.TemporaryDirectory() as td:
            with mock.patch.dict(os.environ, {"AUTOFFMPEG_DATA_DIR": td}):
                self.assertEqual(config._resolve_data_dir(),
                                 os.path.abspath(td))

    def test_migration_copies_legacy_without_overwriting(self):
        with tempfile.TemporaryDirectory() as legacy, \
                tempfile.TemporaryDirectory() as data:
            for name in ("config.ini", "profile.txt", "autoffmpeg.log",
                         "autoffmpeg_queue.json"):
                Path(legacy, name).write_text(f"legacy {name}")
            Path(data, "config.ini").write_text("existing")
            with mock.patch.object(config, "APP_DIR", legacy), \
                    mock.patch.object(config, "DATA_DIR", data), \
                    mock.patch.object(config, "CONFIG_FILE",
                                      os.path.join(data, "config.ini")), \
                    mock.patch.object(config, "PROFILE_FILE",
                                      os.path.join(data, "profile.txt")), \
                    mock.patch.object(config, "LOG_FILE",
                                      os.path.join(data, "autoffmpeg.log")), \
                    mock.patch.object(config, "QUEUE_FILE",
                                      os.path.join(data,
                                                   "autoffmpeg_queue.json")):
                config._migrate_legacy_data()
            self.assertEqual(Path(data, "config.ini").read_text(), "existing")
            self.assertEqual(Path(data, "profile.txt").read_text(),
                             "legacy profile.txt")
            self.assertEqual(Path(data, "autoffmpeg.log").read_text(),
                             "legacy autoffmpeg.log")
            self.assertEqual(
                Path(data, "autoffmpeg_queue.json").read_text(),
                "legacy autoffmpeg_queue.json")
            # Legacy source files are untouched.
            self.assertEqual(Path(legacy, "config.ini").read_text(),
                             "legacy config.ini")

    def test_shared_settings_and_sync_helper(self):
        with tempfile.TemporaryDirectory() as td:
            config_path = os.path.join(td, "config.ini")
            old_settings = config._settings
            old_key = config._settings_key
            try:
                with mock.patch.object(config, "CONFIG_FILE", config_path), \
                        mock.patch.object(config, "DATA_DIR", td):
                    config._settings = None
                    config._settings_key = None
                    first = config.app_settings()
                    second = config.app_settings()
                    self.assertIs(first, second)
                    first.setValue("probe", "1")
                    config.sync_settings()
                    self.assertTrue(os.path.exists(config_path))
            finally:
                config._settings = old_settings
                config._settings_key = old_key

    def test_pinned_download_urls_and_checksum_helper(self):
        url, label = config.static_ffmpeg_source()
        if url:
            self.assertNotIn("/latest/", url)
            self.assertNotIn("latest-", url)
            self.assertIn(config.FFMPEG_VERSION, url)
        dovi_url, _ = config.static_dovi_source()
        if dovi_url:
            self.assertNotIn("/latest/", dovi_url)
            self.assertIn(config.DOVI_TOOL_VERSION, dovi_url)
            self.assertIn(f"/releases/download/{config.DOVI_TOOL_VERSION}/",
                          dovi_url)
        checksums = config.binary_checksums()
        self.assertIsInstance(checksums, dict)
        with tempfile.TemporaryDirectory() as td:
            path = os.path.join(td, "blob.bin")
            data = b"autoffmpeg-test-payload"
            Path(path).write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            self.assertTrue(config.verify_download(
                "https://example.invalid/x", path, digest))
            self.assertTrue(config.verify_download(
                "https://example.invalid/x", path, digest.upper()))
            self.assertFalse(config.verify_download(
                "https://example.invalid/x", path, "0" * 64))
            self.assertTrue(config.verify_download(
                "https://example.invalid/x", path, ""))
            self.assertFalse(config.verify_download(
                "https://example.invalid/x", os.path.join(td, "missing"),
                digest))

    def test_make_style_accessibility_and_assets(self):
        for name in ("dark", "light"):
            palette = config.THEMES[name]
            for key in ("dim", "muted", "text"):
                self.assertGreaterEqual(
                    _contrast_ratio(palette[key], palette["bg"]), 4.5,
                    (name, key))
                self.assertGreaterEqual(
                    _contrast_ratio(palette[key], palette["panel"]), 4.5,
                    (name, key))
            style = config.make_style(palette)
            self.assertNotIn("outline: none", style)
            self.assertNotIn("font-family", style)
            self.assertIn("9pt", style)
            for selector in ("QPushButton:focus", "QCheckBox:focus",
                             "QTabBar::tab:focus", "QListWidget:focus",
                             "QTableWidget:focus", "QSlider:focus",
                             "QComboBox:focus", "QLineEdit:focus",
                             "QSpinBox:focus", "QPlainTextEdit:focus"):
                self.assertIn(selector, style)
            self.assertIn("QPlainTextEdit[readonly]", style)
            self.assertIn("QMessageBox", style)
            self.assertIn("QHeaderView::section", style)
            self.assertIn("check.svg", style)
        self.assertTrue(os.path.exists(config.CHECK_ASSET))
        self.assertIn(config.detect_system_theme(), ("dark", "light"))

    def test_hw_templates_audio_and_private_keys(self):
        self.assertNotEqual(config.HW_QUALITY_OPT["vaapi"], "-qp")
        args = config.hw_quality_args("vaapi", 24)
        self.assertNotIn("-qp", args)
        self.assertIn("-rc_mode", args)
        self.assertIn("ICQ", args)
        self.assertIn("24", args)
        for accel in ("nvenc", "qsv", "vaapi", "amf", "videotoolbox"):
            result = config.hw_quality_args(accel, 21)
            self.assertIn("21", result)
            self.assertNotIn("{q}", " ".join(result))
        self.assertEqual(config.hw_quality_args("unknown", 20), [])
        self.assertIn("Opus", config.AUDIO_CODECS)
        self.assertIn("E-AC-3", config.AUDIO_CODECS)
        self.assertIn("bframes", config.X264_PRIVATE_KEYS)
        self.assertIn("keyint", config.X264_PRIVATE_KEYS)
        self.assertNotIn("threads", config.X264_PRIVATE_KEYS)
        self.assertIn("sao", config.X265_PRIVATE_KEYS)
        self.assertIn("strong-intra-smoothing", config.X265_PRIVATE_KEYS)
        self.assertNotIn("threads", config.X265_PRIVATE_KEYS)
        self.assertIs(config.ENCODER_PRIVATE_PARAM_KEYS["x264"],
                      config.X264_PRIVATE_KEYS)
        self.assertIs(config.ENCODER_PRIVATE_PARAM_KEYS["x265"],
                      config.X265_PRIVATE_KEYS)

    def test_encoder_parsing_and_probe_helpers(self):
        sample = (
            "Encoders:\n"
            " V..... libx264              libx264 H.264\n"
            " V....D libx265              libx265 H.265\n"
            " V..... libsvtav1            SVT-AV1\n"
            " V..... libvpx-vp9           VP9\n"
            " A....D aac                  AAC\n"
            " A....D libopus               Opus\n"
            " A....D eac3                 E-AC-3\n"
            " S..... srt                  SubRip\n"
        )
        result = SimpleNamespace(stdout=sample, stderr="", returncode=0)
        with mock.patch.object(config.subprocess, "run",
                               return_value=result) as run:
            software = config.detect_software_encoders("/usr/bin/ffmpeg")
            self.assertIn("libx264", software)
            self.assertIn("libopus", software)
            self.assertIn("eac3", software)
            self.assertIn("libvpx-vp9", software)
            cmd = run.call_args[0][0]
            self.assertIn("-nostdin", cmd)
        with mock.patch.object(config, "vaapi_device_available",
                               return_value=False), \
                mock.patch.object(config.subprocess, "run") as run:
            self.assertFalse(config.probe_encoder(
                "/usr/bin/ffmpeg", "h264_vaapi", "vaapi"))
            run.assert_not_called()
        ok = SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(config.subprocess, "run",
                               return_value=ok) as run:
            self.assertTrue(config.probe_encoder(
                "/usr/bin/ffmpeg", "h264_nvenc", "nvenc"))
            cmd = run.call_args[0][0]
            self.assertIn("-nostdin", cmd)

    def test_dovi_and_hdr10plus_probe_parsing(self):
        config.dovi_x265_supported.cache_clear()
        config.x265_hdr10plus_supported.cache_clear()
        seen = {}

        def fake_run(cmd, **kwargs):
            seen["cmd"] = cmd
            param = cmd[cmd.index("-x265-params") + 1]
            temp_path = param.split("=", 1)[1].split(":", 1)[0]
            seen["temp_path"] = temp_path
            self.assertTrue(os.path.exists(temp_path))
            with open(temp_path, "rb") as fh:
                fh.read()
            return SimpleNamespace(returncode=0, stdout="", stderr="")

        with mock.patch.object(config.subprocess, "run",
                               side_effect=fake_run) as run:
            self.assertTrue(config.dovi_x265_supported("/usr/bin/ffmpeg"))
            self.assertIn("-nostdin", seen["cmd"])
            # Temp file is removed after the probe.
            self.assertFalse(os.path.exists(seen["temp_path"]))
            config.dovi_x265_supported.cache_clear()
            self.assertTrue(config.x265_hdr10plus_supported(
                "/usr/bin/ffmpeg"))
            param = seen["cmd"][seen["cmd"].index("-x265-params") + 1]
            self.assertIn("dhdr10-info=", param)
            self.assertIn("-nostdin", seen["cmd"])
            self.assertFalse(os.path.exists(seen["temp_path"]))
        config.dovi_x265_supported.cache_clear()
        with mock.patch.object(config.subprocess, "run", return_value=SimpleNamespace(
                returncode=1, stdout="", stderr="Unknown option: dolby-vision-rpu")):
            self.assertFalse(config.dovi_x265_supported("/usr/bin/ffmpeg"))
        config.dovi_x265_supported.cache_clear()
        with mock.patch.object(config.subprocess, "run", return_value=SimpleNamespace(
                returncode=1, stdout="", stderr="Unknown encoder 'libx265'")):
            self.assertFalse(config.dovi_x265_supported("/usr/bin/ffmpeg"))
        config.dovi_x265_supported.cache_clear()
        with mock.patch.object(config.subprocess, "run", return_value=SimpleNamespace(
                returncode=1, stdout="", stderr="invalid RPU payload")):
            self.assertTrue(config.dovi_x265_supported("/usr/bin/ffmpeg"))
        config.dovi_x265_supported.cache_clear()
        config.x265_hdr10plus_supported.cache_clear()


class TestEncodeThreadImprovements(unittest.TestCase):
    def test_fail_fast_skips_remaining_jobs(self):
        with tempfile.TemporaryDirectory() as td:
            marker = os.path.join(td, "second-ran")
            second = _job("second", [
                sys.executable, "-c",
                "import sys; open(sys.argv[1], 'w').write('x')", marker])
            jobs = [
                _job("fail", [sys.executable, "-c", "import sys; sys.exit(3)"]),
                second,
                _job("third", [sys.executable, "-c", "print('three')"]),
            ]
            result = _run_worker(EncodeThread(jobs))
            self.assertFalse(os.path.exists(marker))
            self.assertEqual(result["codes"],
                             [(0, 3), (1, -1), (2, -1)])
            self.assertEqual(len(result["all_done"]), 1)
            self.assertTrue(any("previous job failed" in line
                                for line in result["logs"]))

    def test_stop_on_failure_false_continues(self):
        with tempfile.TemporaryDirectory() as td:
            marker = os.path.join(td, "second-ran")
            jobs = [
                _job("fail", [sys.executable, "-c", "import sys; sys.exit(2)"],
                     stop_on_failure=False),
                _job("second", [
                    sys.executable, "-c",
                    "import sys; open(sys.argv[1], 'w').write('x')", marker]),
            ]
            result = _run_worker(EncodeThread(jobs))
            self.assertTrue(os.path.exists(marker))
            self.assertEqual(result["codes"], [(0, 2), (1, 0)])
            self.assertEqual(len(result["all_done"]), 1)

    def test_popen_oserror_fails_fast(self):
        jobs = [
            _job("missing", ["/nonexistent/autoffmpeg-binary-xyz"]),
            _job("second", [sys.executable, "-c", "print('should not run')"]),
        ]
        result = _run_worker(EncodeThread(jobs))
        self.assertEqual(result["codes"], [(0, -1), (1, -1)])
        self.assertTrue(any("cannot start command" in line
                            for line in result["logs"]))
        self.assertEqual(len(result["all_done"]), 1)

    def test_failure_logs_command_and_exit_code(self):
        result = _run_worker(EncodeThread([
            _job("fail", [sys.executable, "-c",
                          "import sys; sys.stderr.write('boom'); sys.exit(4)"])]))
        joined = "\n".join(result["logs"])
        self.assertIn("boom", joined)
        self.assertIn("exit code 4", joined)
        self.assertIn(sys.executable, joined)  # failed command itself is logged
        self.assertEqual(len(result["all_done"]), 1)

    def test_cancel_during_direct_command(self):
        worker = EncodeThread([
            _job("sleep", [sys.executable, "-c",
                           "import time; time.sleep(30)"])])
        logs, codes, done = [], [], []
        worker.log_line.connect(logs.append)
        worker.job_done.connect(lambda i, c: codes.append((i, c)))
        worker.all_done.connect(lambda: done.append(True))
        elapsed = _run_cancellable(worker, 0.25)
        self.assertLess(elapsed, 5)
        self.assertFalse(worker.isRunning())
        self.assertEqual(codes, [(0, -1)])
        self.assertEqual(done, [True])

    def test_cancel_during_measure(self):
        with tempfile.TemporaryDirectory() as td:
            marker = os.path.join(td, "job-ran")
            job = _job(
                "measured",
                [sys.executable, "-c",
                 "import sys; open(sys.argv[1], 'w').write('x')", marker],
                measures=[SimpleNamespace(
                    cmd=[sys.executable, "-c",
                         "import time; time.sleep(30)"],
                    tokens={"__I__": "I"})])
            worker = EncodeThread([job])
            worker.job_done.connect(lambda i, c: None)
            elapsed = _run_cancellable(worker, 0.25)
            self.assertLess(elapsed, 5)
            self.assertFalse(worker.isRunning())
            self.assertFalse(os.path.exists(marker))

    def test_cleanup_is_safe_for_user_directories(self):
        with tempfile.TemporaryDirectory() as td:
            owned = os.path.join(td, "owned")
            os.makedirs(owned)
            Path(owned, ".autoffmpeg-owned").write_text("")
            Path(owned, "generated.bin").write_bytes(b"123")
            user_dir = os.path.join(td, "user")
            os.makedirs(user_dir)
            user_file = Path(user_dir, "keep.txt")
            user_file.write_text("important")
            empty_dir = os.path.join(td, "empty")
            os.makedirs(empty_dir)
            temp_file = Path(td, "scratch.tmp")
            temp_file.write_bytes(b"x")
            EncodeThread._cleanup([owned, user_dir, str(empty_dir),
                                   str(temp_file)])
            self.assertFalse(os.path.exists(owned))
            self.assertTrue(user_file.exists())
            self.assertTrue(os.path.isdir(user_dir))
            self.assertFalse(os.path.exists(empty_dir))
            self.assertFalse(temp_file.exists())

    def test_failed_job_does_not_cleanup_but_success_does(self):
        with tempfile.TemporaryDirectory() as td:
            keep_file = Path(td, "debug.log")
            keep_file.write_text("debug")
            fail = _job("fail", [sys.executable, "-c", "import sys; sys.exit(1)"],
                        cleanup=[str(keep_file)])
            _run_worker(EncodeThread([fail]))
            self.assertTrue(keep_file.exists())

            remove_file = Path(td, "remove.log")
            remove_file.write_text("remove")
            ok = _job("ok", [sys.executable, "-c", "pass"],
                      cleanup=[str(remove_file)])
            result = _run_worker(EncodeThread([ok]))
            self.assertEqual(result["codes"], [(0, 0)])
            self.assertFalse(remove_file.exists())

    def test_atomic_output_rename_on_success(self):
        with tempfile.TemporaryDirectory() as td:
            temp_out = os.path.join(td, "temp.part")
            final_out = os.path.join(td, "nested", "final.mp4")
            job = _job("atomic", [
                sys.executable, "-c",
                "import sys; open(sys.argv[1], 'wb').write(b'new-data')",
                temp_out], final_output=final_out)
            result = _run_worker(EncodeThread([job]))
            self.assertEqual(result["codes"], [(0, 0)])
            self.assertFalse(os.path.exists(temp_out))
            self.assertEqual(Path(final_out).read_bytes(), b"new-data")

    def test_failed_atomic_output_removes_temp_keeps_final(self):
        with tempfile.TemporaryDirectory() as td:
            temp_out = os.path.join(td, "temp.part")
            final_out = os.path.join(td, "final.mp4")
            Path(final_out).write_bytes(b"old-data")
            job = _job("atomic-fail", [
                sys.executable, "-c",
                "import sys; open(sys.argv[1], 'wb').write(b'partial'); "
                "sys.exit(5)", temp_out], final_output=final_out)
            result = _run_worker(EncodeThread([job]))
            self.assertEqual(result["codes"], [(0, 5)])
            self.assertEqual(Path(final_out).read_bytes(), b"old-data")
            self.assertFalse(os.path.exists(temp_out))

    def test_loudnorm_substitution_fallback_and_partial(self):
        tokens = {
            "__I__": "I", "__TP__": "TP", "__LRA__": "LRA",
            "__TH__": "TH", "__OFF__": "OFF",
        }
        cmd = ["ffmpeg", "-af",
               "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=__I__:"
               "measured_TP=__TP__:measured_LRA=__LRA__:"
               "measured_thresh=__TH__:offset=__OFF__:linear=true:"
               "print_format=summary"]
        full = EncodeThread._apply_substitutions(cmd, tokens, {
            "I": "-20.00", "TP": "-2.00", "LRA": "5.00",
            "TH": "-30.00", "OFF": "0.10"})
        self.assertIn("measured_I=-20.00", full[2])
        self.assertIn("measured_TP=-2.00", full[2])
        self.assertIn("offset=0.10", full[2])
        self.assertNotIn("__", full[2])

        degraded = EncodeThread._apply_substitutions(cmd, tokens, {})
        self.assertEqual(
            degraded[2],
            "loudnorm=I=-16:TP=-1.5:LRA=11:linear=true:"
            "print_format=summary")
        self.assertNotIn("measured_", degraded[2])
        self.assertNotIn("offset=", degraded[2])
        self.assertNotIn("__", degraded[2])

        partial = EncodeThread._apply_substitutions(cmd, tokens, {
            "I": "-19.00"})
        self.assertIn("measured_I=-19.00", partial[2])
        self.assertNotIn("measured_TP", partial[2])
        self.assertNotIn("offset", partial[2])
        self.assertNotIn("::", partial[2])

    def test_failed_measure_degrades_to_single_pass_loudnorm(self):
        with tempfile.TemporaryDirectory() as td:
            captured = os.path.join(td, "args.txt")
            job = _job(
                "measured",
                [sys.executable, "-c",
                 "import sys; open(sys.argv[1], 'w').write(' '.join(sys.argv[2:]))",
                 captured,
                 "-af",
                 "loudnorm=I=-16:TP=-1.5:LRA=11:measured_I=__I__:"
                 "measured_TP=__TP__:measured_LRA=__LRA__:"
                 "measured_thresh=__TH__:offset=__OFF__:linear=true"],
                measures=[SimpleNamespace(
                    cmd=[sys.executable, "-c", "print('not json')"],
                    tokens={"__I__": "I", "__TP__": "TP",
                            "__LRA__": "LRA", "__TH__": "TH",
                            "__OFF__": "OFF"})])
            result = _run_worker(EncodeThread([job]))
            self.assertEqual(result["codes"], [(0, 0)])
            args = Path(captured).read_text()
            self.assertNotIn("measured_I", args)
            self.assertNotIn("__I__", args)
            self.assertNotIn("offset=", args)
            self.assertIn("linear=true", args)
            self.assertTrue(any("loudnorm measurement failed" in line
                                for line in result["logs"]))

    def test_progress_end_speed_na_and_zero_duration(self):
        script = (
            "import time\n"
            "print('speed=N/A', flush=True)\n"
            "time.sleep(0.45)\n"
            "print('out_time_ms=500000', flush=True)\n"
            "print('progress=continue', flush=True)\n"
            "print('progress=end', flush=True)\n"
        )
        result = _run_worker(EncodeThread([
            _job("zero", [sys.executable, "-c", script], duration=0.0),
            _job("normal", [sys.executable, "-c", script], duration=2.0)]))
        self.assertEqual(result["codes"], [(0, 0), (1, 0)])
        self.assertTrue(result["progress"])
        self.assertEqual(result["progress"][-1][0], 100)
        self.assertFalse(any("N/Ax" in text for text in result["stats"]))
        self.assertTrue(any("N/A" in text for text in result["stats"]))

    def test_pipeline_captures_intermediate_stderr_and_failure(self):
        stage1 = [sys.executable, "-c",
                  "import sys; sys.stderr.write('stage1 diag\\n'); "
                  "sys.stdout.write('hello\\n')"]
        stage2 = [sys.executable, "-c",
                  "import sys; data=sys.stdin.read().strip(); "
                  "sys.stderr.write('stage2 got '+data+'\\n'); "
                  "sys.stdout.write('out\\n')"]
        job = _job("pipe", [], pipeline=[stage1, stage2])
        result = _run_worker(EncodeThread([job]))
        self.assertEqual(result["codes"], [(0, 0)])
        joined = "\n".join(result["logs"])
        self.assertIn("[pipeline 1] stage1 diag", joined)
        self.assertIn("[pipeline 2] stage2 got hello", joined)
        self.assertIn("out", joined)

        failing = _job("pipe-fail", [], pipeline=[
            [sys.executable, "-c", "pass"],
            [sys.executable, "-c",
             "import sys; sys.stderr.write('bad stage\\n'); sys.exit(7)"]])
        skipped = _job("after", [sys.executable, "-c", "print('nope')"])
        result = _run_worker(EncodeThread([failing, skipped]))
        self.assertEqual(result["codes"], [(0, 7), (1, -1)])
        joined = "\n".join(result["logs"])
        self.assertIn("pipeline stage 2 failed", joined)
        self.assertIn("exit code 7", joined)

    def test_pipeline_cancellation(self):
        worker = EncodeThread([
            _job("pipe-sleep", [], pipeline=[
                [sys.executable, "-c",
                 "import time; time.sleep(30)"],
                [sys.executable, "-c", "import sys; sys.stdin.read()"]])])
        done = []
        worker.all_done.connect(lambda: done.append(True))
        elapsed = _run_cancellable(worker, 0.25)
        self.assertLess(elapsed, 5)
        self.assertFalse(worker.isRunning())
        self.assertEqual(done, [True])


class TestCropAndDownloadThreads(unittest.TestCase):
    def test_crop_thread_parses_and_times_out(self):
        cmd = [sys.executable, "-c",
               "import sys; sys.stderr.write('crop=1920:800:0:140\\n')"]
        results = []
        worker = CropThread(cmd)
        worker.finished_ok.connect(results.append)
        worker.run()
        self.assertEqual(results, [(1920, 800, 0, 140)])

        results = []
        timeout_worker = CropThread(
            [sys.executable, "-c", "import time; time.sleep(30)"],
            timeout=0.2)
        timeout_worker.finished_ok.connect(results.append)
        start = time.monotonic()
        timeout_worker.run()
        self.assertLess(time.monotonic() - start, 3)
        self.assertEqual(results, [None])

    def test_download_extracts_atomically_into_unique_temp(self):
        with tempfile.TemporaryDirectory() as td:
            archive_bytes_holder = {}

            with tempfile.TemporaryDirectory() as src:
                archive_path = os.path.join(src, "pkg.zip")
                with zipfile.ZipFile(archive_path, "w") as zf:
                    zf.writestr("bin/dovi_tool", b"#!/bin/sh\necho hi\n")
                archive_bytes_holder["data"] = Path(archive_path).read_bytes()

            dest_seen = []

            def fake_download(url, dest):
                dest_seen.append(dest)
                self.assertTrue(os.path.isdir(os.path.dirname(dest)))
                Path(dest).write_bytes(archive_bytes_holder["data"])

            binary_dir = os.path.join(td, "applications")
            statuses, progress, succeeded, failed = [], [], [], []
            with mock.patch.object(workers, "BINARY_DIR", binary_dir), \
                    mock.patch.object(DownloadThread, "_download",
                                      side_effect=fake_download):
                worker = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool",
                    required=("dovi_tool",))
                worker.status.connect(statuses.append)
                worker.progress.connect(progress.append)
                worker.succeeded.connect(succeeded.append)
                worker.failed.connect(failed.append)
                worker.run()
                second = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool2",
                    required=("dovi_tool",))
                second.run()

            self.assertEqual(failed, [])
            self.assertEqual(succeeded[0], binary_dir)
            target = os.path.join(binary_dir, "dovi_tool")
            self.assertEqual(Path(target).read_bytes(),
                             b"#!/bin/sh\necho hi\n")
            if os.name == "posix":
                self.assertTrue(os.stat(target).st_mode & stat.S_IXUSR)
            self.assertFalse(os.path.exists(target + ".tmp"))
            self.assertIn(100, progress)
            self.assertEqual(len(dest_seen), 2)
            self.assertNotEqual(os.path.dirname(dest_seen[0]),
                                os.path.dirname(dest_seen[1]))
            for dest in dest_seen:
                self.assertFalse(os.path.exists(os.path.dirname(dest)))

    def test_download_failure_preserves_existing_and_cleans_temp(self):
        with tempfile.TemporaryDirectory() as td:
            binary_dir = os.path.join(td, "applications")
            os.makedirs(binary_dir)
            target = os.path.join(binary_dir, "dovi_tool")
            Path(target).write_bytes(b"existing")
            temp_paths = []

            def fake_download(url, dest):
                with zipfile.ZipFile(dest, "w") as zf:
                    zf.writestr("dovi_tool", b"new")
                temp_paths.append(dest)

            failed, succeeded = [], []
            with mock.patch.object(workers, "BINARY_DIR", binary_dir), \
                    mock.patch.object(DownloadThread, "_download",
                                      side_effect=fake_download), \
                    mock.patch.object(
                        DownloadThread, "_atomic_install_from_stream",
                        side_effect=OSError("simulated install failure")):
                worker = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool",
                    required=("dovi_tool",))
                worker.failed.connect(failed.append)
                worker.succeeded.connect(succeeded.append)
                worker.run()
            self.assertEqual(succeeded, [])
            self.assertTrue(failed)
            self.assertIn("simulated install failure", failed[0])
            self.assertEqual(Path(target).read_bytes(), b"existing")
            self.assertFalse(os.path.exists(target + ".tmp"))
            self.assertTrue(temp_paths)
            self.assertFalse(os.path.exists(
                os.path.dirname(temp_paths[0])))

    def test_download_missing_required_cleans_temp(self):
        with tempfile.TemporaryDirectory() as td:
            binary_dir = os.path.join(td, "applications")
            temp_paths = []

            def fake_download(url, dest):
                with zipfile.ZipFile(dest, "w") as zf:
                    zf.writestr("other.txt", b"x")
                temp_paths.append(dest)

            failed, succeeded = [], []
            with mock.patch.object(workers, "BINARY_DIR", binary_dir), \
                    mock.patch.object(DownloadThread, "_download",
                                      side_effect=fake_download):
                worker = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool",
                    required=("dovi_tool",))
                worker.failed.connect(failed.append)
                worker.succeeded.connect(succeeded.append)
                worker.run()
            self.assertEqual(succeeded, [])
            self.assertTrue(failed)
            self.assertIn("required binary not found", failed[0])
            self.assertFalse(os.path.exists(
                os.path.join(binary_dir, "dovi_tool")))
            self.assertFalse(os.path.exists(
                os.path.dirname(temp_paths[0])))

    def test_download_checksum_verification(self):
        with tempfile.TemporaryDirectory() as td, \
                tempfile.TemporaryDirectory() as src:
            archive_path = os.path.join(src, "pkg.zip")
            with zipfile.ZipFile(archive_path, "w") as zf:
                zf.writestr("dovi_tool", b"binary")
            data = Path(archive_path).read_bytes()
            digest = hashlib.sha256(data).hexdigest()

            def fake_download(url, dest):
                Path(dest).write_bytes(data)

            binary_dir = os.path.join(td, "applications")
            failed, succeeded = [], []
            with mock.patch.object(workers, "BINARY_DIR", binary_dir), \
                    mock.patch.object(DownloadThread, "_download",
                                      side_effect=fake_download):
                bad = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool",
                    required=("dovi_tool",), expected_sha256="0" * 64)
                bad.failed.connect(failed.append)
                bad.run()
                self.assertTrue(failed)
                self.assertIn("checksum", failed[0])
                self.assertFalse(os.path.exists(
                    os.path.join(binary_dir, "dovi_tool")))

                good = DownloadThread(
                    "https://example.invalid/tool-1.0.zip", "Tool",
                    required=("dovi_tool",), expected_sha256=digest)
                good.succeeded.connect(succeeded.append)
                good.run()
                self.assertEqual(succeeded, [binary_dir])
                self.assertTrue(os.path.exists(
                    os.path.join(binary_dir, "dovi_tool")))


if __name__ == "__main__":
    unittest.main()
