# -*- coding: utf-8 -*-
"""Focused tests for pure preflight validation, Blu-ray helpers and wizard."""

import os
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QLineEdit,
)

from autoffmpeg.bluray import (
    BlurayOptions, bluray_root, bluray_url, parse_bluray_info, scan_bluray,
)
from autoffmpeg.config import AUDIO_BITRATES, AUDIO_CODECS, AUDIO_ENCODERS
from autoffmpeg.core import (
    AudioSelection, AvisynthOptions, EncodeOptions, ProbeInfo,
    SubtitleSelection,
)
from autoffmpeg.validation import (
    clear_capabilities_cache, has_blocking_issues, preflight,
)
from autoffmpeg.wizard import (
    CHANNEL_CHOICES, TracksPage, quality_range_for_family,
)


class PreflightCase(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.addCleanup(self.td.cleanup)
        self.input_path = os.path.join(self.td.name, "input.mkv")
        with open(self.input_path, "wb") as handle:
            handle.write(b"fake media")
        self.output_path = os.path.join(self.td.name, "output.mkv")

    def options(self, **kwargs):
        values = {
            "inputfile": self.input_path,
            "outputfile": self.output_path,
            "preset": {"family": "x264"},
        }
        values.update(kwargs)
        return EncodeOptions(**values)

    def probe(self, **kwargs):
        values = {
            "has_video": True, "vwidth": 1920, "vheight": 1080,
            "duration": 10.0, "audio_tracks": [], "subtitle_tracks": [],
        }
        values.update(kwargs)
        return ProbeInfo(**values)

    def codes(self, issues):
        return {issue.code for issue in issues}

    def test_preflight_is_pure_and_does_not_run_ldd(self):
        plugin = os.path.join(self.td.name, "plugin.so")
        with open(plugin, "wb") as handle:
            handle.write(b"plugin")
        from autoffmpeg.core import AvisynthOptions
        options = self.options(
            avisynth=AvisynthOptions(enabled=True, plugin_paths=[plugin]))
        with mock.patch("autoffmpeg.validation.subprocess.run",
                        side_effect=AssertionError("subprocess called")):
            issues = preflight(options, self.probe())
        self.assertNotIn("missing-avs-dependency", self.codes(issues))

    def test_capabilities_avisynth_dependency(self):
        plugin = os.path.join(self.td.name, "plugin.so")
        with open(plugin, "wb") as handle:
            handle.write(b"plugin")
        from autoffmpeg.core import AvisynthOptions
        options = self.options(
            avisynth=AvisynthOptions(enabled=True, plugin_paths=[plugin]))
        issues = preflight(
            options, self.probe(),
            capabilities={"avinynth": None,
                          "avisynth_dependency": ("libfoo.so.1", "plugin.so"),
                          "ffmpeg_encoders": None})
        self.assertIn("missing-avs-dependency", self.codes(issues))

    def test_output_same_as_input_symlink_and_directory_errors(self):
        options = self.options(outputfile=self.input_path)
        issues = preflight(options, self.probe())
        self.assertIn("output-same-as-input", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        link = os.path.join(self.td.name, "link.mkv")
        try:
            os.symlink(self.input_path, link)
        except OSError:
            link = None
        if link:
            options = self.options(outputfile=link)
            issues = preflight(options, self.probe())
            self.assertIn("output-same-as-input", self.codes(issues))

        missing_dir = os.path.join(self.td.name, "missing", "out.mkv")
        issues = preflight(self.options(outputfile=missing_dir),
                           self.probe())
        self.assertIn("missing-output-dir", self.codes(issues))

        issues = preflight(self.options(outputfile=self.td.name),
                           self.probe())
        self.assertIn("output-is-directory", self.codes(issues))

    def test_trim_and_framerate_validation(self):
        issues = preflight(self.options(trim_start="not-a-time"),
                           self.probe())
        self.assertIn("invalid-trim", self.codes(issues))
        issues = preflight(
            self.options(trim_start="00:00:10", trim_end="00:00:05"),
            self.probe())
        self.assertIn("trim-range", self.codes(issues))
        issues = preflight(
            self.options(trim_start="5", trim_end="00:00:10.5",
                         framerate="24000/1001"),
            self.probe())
        self.assertNotIn("invalid-trim", self.codes(issues))
        self.assertNotIn("trim-range", self.codes(issues))
        self.assertNotIn("invalid-framerate", self.codes(issues))
        issues = preflight(self.options(framerate="-2"), self.probe())
        self.assertIn("invalid-framerate", self.codes(issues))

    def test_container_codec_incompatibilities(self):
        mp4 = os.path.join(self.td.name, "out.mp4")
        options = self.options(
            outputfile=mp4,
            subs=[SubtitleSelection(0)],
        )
        issues = preflight(
            options,
            self.probe(subtitle_tracks=[{"codec_name": "hdmv_pgs_subtitle"}]))
        self.assertIn("bitmap-mp4", self.codes(issues))

        options = self.options(
            outputfile=mp4,
            audio=[AudioSelection(0, codec="Copy")])
        issues = preflight(
            options, self.probe(audio_tracks=[{"codec_name": "dts"}]))
        self.assertIn("incompatible-audio-copy", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        options = self.options(
            outputfile=mp4, preset={"family": "ffv1"})
        issues = preflight(options, self.probe())
        self.assertIn("container-codec", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        # AV1/VP9 are rejected in AVI; ProRes is limited to MOV/MKV.
        for family in ("av1", "vp9"):
            issues = preflight(
                self.options(outputfile=os.path.join(self.td.name, "o.avi"),
                             preset={"family": family}),
                self.probe())
            self.assertIn("container-codec", self.codes(issues))
        issues = preflight(
            self.options(outputfile=mp4, preset={"family": "prores"}),
            self.probe())
        self.assertIn("container-codec", self.codes(issues))

    def test_copy_video_rejects_filters_and_hard_hdr(self):
        options = self.options(
            preset={"family": "copy"}, mode="Copy video",
            resize=True, width=1280, height=720)
        issues = preflight(options, self.probe())
        self.assertIn("copy-video-filters", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        options = self.options(
            preset={"family": "copy"}, mode="Copy video",
            hdr_mode="HDR10 (BT.2020 / PQ)")
        issues = preflight(options, self.probe())
        self.assertIn("copy-video-hdr", self.codes(issues))

    def test_dolby_vision_geometry_and_missing_dovi_tool(self):
        dovi = os.path.join(self.td.name, "dovi_tool")
        with open(dovi, "wb") as handle:
            handle.write(b"dovi")
        options = self.options(
            hdr_mode="Dolby Vision (source RPU)", dovi_tool=dovi,
            resize=True, width=1280, height=720)
        issues = preflight(options, self.probe(source_dv=True))
        self.assertIn("dovi-geometry-filters", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        options = self.options(
            hdr_mode="Dolby Vision (source RPU)", dovi_tool=None)
        issues = preflight(options, self.probe(source_dv=True))
        warning = next(i for i in issues if i.code == "dovi-tool-missing")
        self.assertEqual(warning.severity, "warning")
        self.assertIn("HDR10", warning.message)

    def test_hdr10plus_missing_metadata_warning(self):
        options = self.options(
            preset={"family": "x265"},
            hdr_mode="HDR10+ (dynamic metadata)",
            hdr_meta=os.path.join(self.td.name, "missing.json"))
        issues = preflight(options, self.probe())
        warning = next(i for i in issues
                       if i.code == "missing-hdr10plus-metadata")
        self.assertEqual(warning.severity, "warning")
        self.assertIn("missing", warning.message.lower())

    def test_av1_two_pass_svt_warning_but_aom_is_silent(self):
        options = self.options(
            preset={"family": "av1"}, mode="2-pass bitrate",
            video_encoder="libsvtav1")
        issues = preflight(options, self.probe())
        self.assertIn("av1-svt-two-pass", self.codes(issues))
        self.assertEqual(
            next(i for i in issues
                 if i.code == "av1-svt-two-pass").severity, "warning")

        options = self.options(
            preset={"family": "av1"}, mode="2-pass bitrate",
            video_encoder="libaom-av1")
        issues = preflight(options, self.probe())
        self.assertNotIn("av1-svt-two-pass", self.codes(issues))

    def test_encoder_capabilities_none_vs_known_set(self):
        options = self.options(
            preset={"family": "x266"}, outputfile=os.path.join(
                self.td.name, "out.mkv"))
        issues = preflight(options, self.probe(), ffmpeg_encoders=None)
        self.assertNotIn("missing-x266", self.codes(issues))
        issues = preflight(options, self.probe(), ffmpeg_encoders=set())
        self.assertIn("missing-x266", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        options = self.options(preset={"family": "x265"})
        issues = preflight(options, self.probe(),
                           ffmpeg_encoders={"libx264"})
        self.assertIn("missing-video-encoder", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

    def test_rawargs_encoder_availability(self):
        options = self.options(
            preset={"family": "vp9",
                    "rawargs": ["-c:v", "libvpx-vp9", "-crf", "30"]})
        issues = preflight(options, self.probe(),
                           ffmpeg_encoders={"libx264"})
        error = next(i for i in issues
                     if i.code == "missing-video-encoder")
        self.assertEqual(error.severity, "error")
        self.assertIn("libvpx-vp9", error.message)

    def test_missing_filters_and_demuxer_capabilities(self):
        options = self.options(
            preset={"family": "x265"},
            hdr_mode="SDR (tone map to BT.709)")
        issues = preflight(
            options, self.probe(),
            capabilities={"filters": set(), "ffmpeg_encoders": None})
        missing = [i for i in issues if i.code == "missing-filter"]
        self.assertTrue(any("zscale" in i.message for i in missing))
        self.assertTrue(any("tonemap" in i.message for i in missing))

        from autoffmpeg.core import AvisynthOptions
        options = self.options(
            avisynth=AvisynthOptions(enabled=True,
                                     plugin_paths=[]))
        issues = preflight(
            options, self.probe(),
            capabilities={"demuxers": {"matroska"},
                          "ffmpeg_encoders": None})
        self.assertIn("missing-avisynth-demuxer", self.codes(issues))

    def test_private_encoder_options_and_external_two_pass(self):
        external = os.path.join(self.td.name, "x264")
        with open(external, "wb") as handle:
            handle.write(b"binary")
        options = self.options(
            preset={"family": "x264"},
            mode="2-pass bitrate",
            external_video_encoder="x264",
            external_video_binary=external,
            encoder_options={
                "x264-params": "ref=4",
                "x265-params": "ref=4",
                "keyint": "250",
                "private-x264-key": "1",
            })
        issues = preflight(options, self.probe())
        self.assertFalse(any("external-two-pass" in i.code for i in issues))
        self.assertFalse(any("external selection is not used" in i.message
                             for i in issues))
        self.assertFalse(any(i.code.startswith("encoder-option")
                             for i in issues))
        self.assertFalse(has_blocking_issues(issues))


    def test_hwaccel_validation_and_warnings(self):
        valid_modes = ("", "auto", "cuda", "qsv", "vaapi", "d3d11va",
                       "dxva2", "videotoolbox", "vulkan")
        for mode in valid_modes:
            options = self.options()
            options.hwaccel = mode
            issues = preflight(options, self.probe())
            self.assertNotIn("invalid-hwaccel", self.codes(issues), mode)
        options = self.options()
        options.hwaccel = "bogus"
        issues = preflight(options, self.probe())
        error = next(i for i in issues if i.code == "invalid-hwaccel")
        self.assertEqual(error.severity, "error")

        options = self.options(
            avisynth=AvisynthOptions(enabled=True, plugin_paths=[]))
        options.hwaccel = "cuda"
        issues = preflight(options, self.probe())
        self.assertIn("hwaccel-avisynth", self.codes(issues))

        binary = os.path.join(self.td.name, "x264")
        with open(binary, "wb") as handle:
            handle.write(b"tool")
        options = self.options(external_video_encoder="x264",
                               external_video_binary=binary)
        options.hwaccel = "cuda"
        issues = preflight(options, self.probe())
        self.assertIn("hwaccel-external-encoder", self.codes(issues))

        for mode, expected in (("Remux (copy all)", "hwaccel-ignored-remux"),
                               ("Audio only", "hwaccel-ignored-audio")):
            options = self.options(mode=mode)
            options.hwaccel = "cuda"
            issues = preflight(options, self.probe())
            self.assertIn(expected, self.codes(issues))

    def test_denoise_deband_lut_validation_and_copy_warnings(self):
        options = self.options()
        options.denoise = "ultra"
        issues = preflight(options, self.probe())
        self.assertIn("invalid-denoise", self.codes(issues))

        options = self.options(mode="Copy video",
                               preset={"family": "copy"})
        options.denoise = "medium"
        options.deband = True
        issues = preflight(options, self.probe())
        self.assertIn("denoise-copy-mode", self.codes(issues))
        self.assertIn("deband-copy-mode", self.codes(issues))

        options = self.options()
        options.lut_path = os.path.join(self.td.name, "missing.cube")
        issues = preflight(options, self.probe())
        self.assertIn("missing-lut", self.codes(issues))
        self.assertTrue(has_blocking_issues(issues))

        options = self.options()
        options.lut_path = self.td.name
        issues = preflight(options, self.probe())
        self.assertIn("invalid-lut", self.codes(issues))

        lut = os.path.join(self.td.name, "grade.png")
        with open(lut, "wb") as handle:
            handle.write(b"not a lut")
        options = self.options(mode="Copy video",
                               preset={"family": "copy"})
        options.lut_path = lut
        issues = preflight(options, self.probe())
        self.assertIn("lut-extension", self.codes(issues))
        self.assertIn("lut-copy-mode", self.codes(issues))

        cube = os.path.join(self.td.name, "grade.cube")
        with open(cube, "wb") as handle:
            handle.write(b"LUT_3D_SIZE 2\n")
        options = self.options(
            avisynth=AvisynthOptions(enabled=True, filter_mode="script",
                                     plugin_paths=[]))
        options.denoise = "light"
        options.deband = True
        options.lut_path = cube
        issues = preflight(options, self.probe())
        self.assertIn("avisynth-script-filters", self.codes(issues))
        self.assertEqual(
            next(i for i in issues
                 if i.code == "avisynth-script-filters").severity, "warning")

    def test_quality_metric_and_adaptive_crf_target(self):
        options = self.options()
        options.quality_metric = "butteraugli"
        issues = preflight(options, self.probe())
        self.assertIn("invalid-quality-metric", self.codes(issues))

        options = self.options()
        options.quality_metric = "vmaf"
        issues = preflight(
            options, self.probe(),
            capabilities={"filters": {"ssim", "psnr"},
                          "ffmpeg_encoders": None})
        missing = next(i for i in issues
                       if i.code == "missing-quality-filter")
        self.assertEqual(missing.severity, "error")
        self.assertIn("libvmaf", missing.message)
        self.assertTrue(missing.fix)

        issues = preflight(
            options, self.probe(),
            capabilities={"filters": {"libvmaf", "ssim", "psnr"},
                          "ffmpeg_encoders": None})
        self.assertNotIn("missing-quality-filter", self.codes(issues))

        options.quality_metric = "ssim"
        issues = preflight(
            options, self.probe(),
            capabilities={"filters": {"ssim"},
                          "ffmpeg_encoders": None})
        self.assertNotIn("missing-quality-filter", self.codes(issues))

        for value in (0, -1, 100.1):
            options = self.options()
            options.adaptive_crf_target = value
            issues = preflight(options, self.probe())
            self.assertIn("invalid-adaptive-crf-target",
                          self.codes(issues), value)
        for value in (95.0, 100):
            options = self.options()
            options.adaptive_crf_target = value
            issues = preflight(options, self.probe())
            self.assertNotIn("invalid-adaptive-crf-target",
                             self.codes(issues), value)

    def test_webm_container_compatibility(self):
        webm = os.path.join(self.td.name, "out.webm")
        options = self.options(
            outputfile=webm, preset={"family": "vp9"},
            audio=[AudioSelection(0, codec="Opus")],
            subs=[SubtitleSelection(0)])
        probe = self.probe(
            subtitle_tracks=[{"codec_name": "webvtt"}],
            audio_tracks=[{"codec_name": "aac"}])
        issues = preflight(options, probe)
        self.assertNotIn("codec-webm", self.codes(issues))
        self.assertNotIn("audio-webm", self.codes(issues))
        self.assertNotIn("sub-webm", self.codes(issues))

        options = self.options(outputfile=webm,
                               preset={"family": "x264"})
        issues = preflight(options, self.probe())
        self.assertIn("codec-webm", self.codes(issues))

        options = self.options(
            outputfile=webm, preset={"family": "vp9"},
            audio=[AudioSelection(0, codec="AAC")])
        issues = preflight(options, self.probe())
        self.assertIn("audio-webm", self.codes(issues))

        options = self.options(
            outputfile=webm, preset={"family": "vp9"},
            audio=[AudioSelection(0, codec="Copy")])
        issues = preflight(
            options, self.probe(audio_tracks=[{"codec_name": "aac"}]))
        self.assertIn("audio-webm", self.codes(issues))
        issues = preflight(
            options, self.probe(audio_tracks=[{"codec_name": "opus"}]))
        self.assertNotIn("audio-webm", self.codes(issues))

        options = self.options(
            outputfile=webm, preset={"family": "vp9"},
            subs=[SubtitleSelection(0)])
        issues = preflight(
            options, self.probe(subtitle_tracks=[{"codec_name": "subrip"}]))
        self.assertIn("sub-webm", self.codes(issues))
        options = self.options(
            outputfile=webm, preset={"family": "vp9"},
            subs=[SubtitleSelection(0, burn=True)])
        issues = preflight(
            options, self.probe(subtitle_tracks=[{"codec_name": "subrip"}]))
        self.assertNotIn("sub-webm", self.codes(issues))

    def test_ts_container_compatibility(self):
        ts = os.path.join(self.td.name, "out.ts")
        options = self.options(
            outputfile=ts, preset={"family": "x264"},
            audio=[AudioSelection(0, codec="AAC")])
        issues = preflight(options, self.probe())
        self.assertNotIn("codec-ts", self.codes(issues))
        self.assertNotIn("audio-ts", self.codes(issues))

        options = self.options(outputfile=ts, preset={"family": "vp9"})
        issues = preflight(options, self.probe())
        self.assertIn("codec-ts", self.codes(issues))

        for codec in ("FLAC", "Opus"):
            options = self.options(
                outputfile=ts, preset={"family": "x264"},
                audio=[AudioSelection(0, codec=codec)])
            issues = preflight(options, self.probe())
            error = next(i for i in issues if i.code == "audio-ts")
            self.assertEqual(error.severity, "error", codec)

        options = self.options(
            outputfile=ts, preset={"family": "x264"},
            audio=[AudioSelection(0, codec="Copy")])
        issues = preflight(
            options, self.probe(audio_tracks=[{"codec_name": "dts"}]))
        warning = next(i for i in issues if i.code == "audio-ts")
        self.assertEqual(warning.severity, "warning")
        issues = preflight(
            options, self.probe(audio_tracks=[{"codec_name": "aac"}]))
        self.assertNotIn("audio-ts", self.codes(issues))

        options = self.options(
            outputfile=ts, preset={"family": "x264"},
            subs=[SubtitleSelection(0)])
        issues = preflight(
            options, self.probe(subtitle_tracks=[{"codec_name": "subrip"}]))
        self.assertIn("sub-ts", self.codes(issues))
        options = self.options(
            outputfile=ts, preset={"family": "x264"},
            subs=[SubtitleSelection(0, burn=True)])
        issues = preflight(
            options, self.probe(subtitle_tracks=[{"codec_name": "subrip"}]))
        self.assertNotIn("sub-ts", self.codes(issues))


class BlurayHelperCase(unittest.TestCase):
    def test_bluray_url_normalization_and_protocol(self):
        with tempfile.TemporaryDirectory() as td:
            os.mkdir(os.path.join(td, "BDMV"))
            self.assertEqual(bluray_url(BlurayOptions(path=td + os.sep)),
                             "bluray:" + td)
            self.assertEqual(
                bluray_url(BlurayOptions(path=os.path.join(td, "BDMV"))),
                "bluray:" + td)
        self.assertEqual(bluray_url(BlurayOptions(path="bluray:/tmp/x")),
                         "bluray:/tmp/x")
        self.assertEqual(bluray_url(BlurayOptions(path="bd:/tmp/x")),
                         "bd:/tmp/x")
        self.assertEqual(bluray_url(BlurayOptions(path="dvd:/tmp/x")),
                         "dvd:/tmp/x")
        self.assertEqual(bluray_root(""), "")
        self.assertEqual(
            bluray_url(BlurayOptions(path=r"C:\Movies\disc")),
            "bluray:C:/Movies/disc")
        self.assertEqual(
            bluray_url(BlurayOptions(path=r"C:\Movies\disc\BDMV")),
            "bluray:C:/Movies/disc")
        self.assertEqual(
            bluray_url(BlurayOptions(path=r"\\server\share\disc")),
            "bluray://server/share/disc")

    def test_parse_bluray_info_robust(self):
        raw = (
            "Disc information\n"
            "Playlist 00800.mpls\n"
            "Duration: 01:32:10.500\n"
            "Chapters 24\n"
            "Angle count: 2\n"
            "  * Playlist: 00801\n"
            "duration=00:02:00,5\n"
            "chapters=4\n"
            "angles: 1\n"
        )
        titles = parse_bluray_info(raw)
        self.assertEqual(len(titles), 2)
        self.assertEqual(titles[0]["playlist"], 800)
        self.assertEqual(titles[0]["duration"], "01:32:10.500")
        self.assertEqual(titles[0]["chapters"], 24)
        self.assertEqual(titles[0]["angles"], 2)
        self.assertEqual(titles[1]["playlist"], 801)
        self.assertEqual(titles[1]["duration"], "00:02:00.5")
        self.assertEqual(titles[1]["chapters"], 4)
        self.assertEqual(titles[1]["angles"], 1)
        self.assertEqual(parse_bluray_info(""), [])

    def test_scan_bluray_handles_success_failure_and_timeout(self):
        completed = SimpleNamespace(
            returncode=0, stdout="playlist: 00800\nduration: 00:01:00\n",
            stderr="")
        with mock.patch("autoffmpeg.bluray.subprocess.run",
                        return_value=completed) as run:
            result = scan_bluray("/tmp/disc")
        self.assertTrue(result["ok"])
        self.assertEqual(result["titles"][0]["playlist"], 800)
        self.assertEqual(run.call_args.kwargs.get("stdin"), -3)
        failed = SimpleNamespace(returncode=2, stdout="", stderr="boom")
        with mock.patch("autoffmpeg.bluray.subprocess.run",
                        return_value=failed):
            result = scan_bluray("/tmp/disc")
        self.assertFalse(result["ok"])
        self.assertIn("boom", result["error"])
        with mock.patch(
                "autoffmpeg.bluray.subprocess.run",
                side_effect=__import__("subprocess").TimeoutExpired("bd_info", 60)):
            result = scan_bluray("/tmp/disc")
        self.assertFalse(result["ok"])
        self.assertIn("timed out", result["error"])


class WizardCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    @classmethod
    def tearDownClass(cls):
        cls.app.quit()
        cls.app.processEvents()

    def _combo(self, items, current=None, data=None):
        combo = QComboBox()
        combo.addItems(items)
        if current is not None:
            combo.setCurrentText(current)
        if data is not None:
            idx = combo.findData(data)
            if idx >= 0:
                combo.setCurrentIndex(idx)
        return combo

    def _channel_combo(self, value):
        combo = QComboBox()
        for label, data in CHANNEL_CHOICES:
            combo.addItem(label, data)
        idx = combo.findData(value)
        if idx >= 0:
            combo.setCurrentIndex(idx)
        return combo

    def test_quality_range_for_family(self):
        self.assertEqual(quality_range_for_family("x264")[:2], (0, 51))
        self.assertEqual(quality_range_for_family("x265")[:2], (0, 51))
        self.assertEqual(quality_range_for_family("av1")[:2], (0, 63))
        self.assertEqual(quality_range_for_family("vp9")[:2], (0, 63))
        self.assertEqual(quality_range_for_family("prores")[:2], (2, 31))

    def test_tracks_page_preserves_and_applies_main_state(self):
        class FakeWindow:
            pass

        window = FakeWindow()
        window.audio_tracks = [
            {"codec_name": "ac3", "channels": 6},
            {"codec_name": "aac", "channels": 2},
        ]
        window.subtitle_tracks = [
            {"codec_name": "subrip"},
            {"codec_name": "hdmv_pgs_subtitle"},
        ]
        audio_rows = []
        first_check = QCheckBox()
        first_check.setChecked(False)
        first_lang = QLineEdit("eng")
        first_opts = QLineEdit("--quality 5")
        audio_rows.append({
            "input_index": 0, "check": first_check,
            "codec": self._combo(AUDIO_CODECS, "FLAC"),
            "encoder": self._combo(AUDIO_ENCODERS, "FFmpeg"),
            "encoder_options": first_opts,
            "bitrate": self._combo(AUDIO_BITRATES, "256"),
            "channels": self._channel_combo("2"),
            "sampling": self._combo(["auto", "44100", "48000", "96000"],
                                    "48000"),
            "lang": first_lang,
        })
        second_check = QCheckBox()
        second_check.setChecked(True)
        second_lang = QLineEdit("ita")
        audio_rows.append({
            "input_index": 1, "check": second_check,
            "codec": self._combo(AUDIO_CODECS, "AAC"),
            "encoder": self._combo(AUDIO_ENCODERS, "FFmpeg"),
            "encoder_options": QLineEdit(),
            "bitrate": self._combo(AUDIO_BITRATES, "192"),
            "channels": self._channel_combo("original"),
            "sampling": self._combo(["auto", "44100", "48000", "96000"],
                                    "auto"),
            "lang": second_lang,
        })
        window.audio_rows = audio_rows

        sub_rows = []
        sub_check = QCheckBox()
        sub_check.setChecked(True)
        sub_burn = QCheckBox()
        sub_burn.setChecked(True)
        sub_lang = QLineEdit("eng")
        sub_rows.append({
            "input_index": 0, "check": sub_check, "burn": sub_burn,
            "lang": sub_lang,
        })
        sub_check2 = QCheckBox()
        sub_check2.setChecked(False)
        sub_burn2 = QCheckBox()
        sub_burn2.setChecked(False)
        sub_lang2 = QLineEdit("")
        sub_rows.append({
            "input_index": 1, "check": sub_check2, "burn": sub_burn2,
            "lang": sub_lang2,
        })
        window.subtitle_rows = sub_rows

        page = TracksPage(window)
        page.initializePage()
        self.assertEqual(len(page.audio_rows), 2)
        self.assertFalse(page.audio_rows[0]["check"].isChecked())
        self.assertEqual(page.audio_rows[0]["codec"].currentText(), "FLAC")
        self.assertEqual(page.audio_rows[0]["encoder"].currentText(), "FFmpeg")
        self.assertEqual(page.audio_rows[0]["bitrate"].currentText(), "256")
        self.assertEqual(page.audio_rows[0]["channels"].currentData(), "2")
        self.assertEqual(page.audio_rows[0]["sampling"].currentText(), "48000")
        self.assertEqual(page.audio_rows[0]["encoder_options"].text(),
                         "--quality 5")
        self.assertTrue(page.audio_rows[1]["check"].isChecked())
        self.assertEqual(page.audio_rows[1]["codec"].currentText(), "AAC")
        self.assertEqual(len(page.subtitle_rows), 2)
        self.assertTrue(page.subtitle_rows[0]["burn"].isChecked())
        self.assertTrue(page.subtitle_rows[0]["check"].isChecked())
        self.assertFalse(page.subtitle_rows[1]["check"].isChecked())

        # Change wizard state and apply it back to the main window.
        page.audio_rows[0]["check"].setChecked(True)
        page.audio_rows[0]["codec"].setCurrentText("AAC")
        page.audio_rows[0]["bitrate"].setCurrentText("192")
        idx = page.audio_rows[0]["channels"].findData("6")
        page.audio_rows[0]["channels"].setCurrentIndex(idx)
        page.audio_rows[0]["sampling"].setCurrentText("44100")
        page.subtitle_rows[0]["burn"].setChecked(False)
        page.subtitle_rows[1]["check"].setChecked(True)
        page.subtitle_rows[1]["burn"].setChecked(True)
        self.assertTrue(page.validatePage())

        self.assertTrue(first_check.isChecked())
        self.assertEqual(audio_rows[0]["codec"].currentText(), "AAC")
        self.assertEqual(audio_rows[0]["bitrate"].currentText(), "192")
        self.assertEqual(audio_rows[0]["channels"].currentData(), "6")
        self.assertEqual(audio_rows[0]["sampling"].currentText(), "44100")
        self.assertEqual(audio_rows[0]["lang"].text(), "eng")
        self.assertEqual(audio_rows[0]["encoder_options"].text(),
                         "--quality 5")
        # Second track retained its untouched state.
        self.assertTrue(second_check.isChecked())
        self.assertEqual(audio_rows[1]["codec"].currentText(), "AAC")
        self.assertEqual(audio_rows[1]["bitrate"].currentText(), "192")
        self.assertEqual(audio_rows[1]["lang"].text(), "ita")
        self.assertFalse(sub_burn.isChecked())
        self.assertTrue(sub_check.isChecked())
        self.assertTrue(sub_check2.isChecked())
        self.assertTrue(sub_burn2.isChecked())
        page.deleteLater()

    def test_video_and_output_pages_validation(self):
        from autoffmpeg.wizard import OutputPage, VideoPage
        from autoffmpeg.validation import PreflightIssue

        class FakeWindow:
            pass

        with tempfile.TemporaryDirectory() as td:
            window = FakeWindow()
            window.lastdir = td
            window.output_base = ""
            window.container = "mkv"
            window.cmb_preset = QComboBox()
            window.cmb_preset.addItems(["H.264 - medium", "AV1 - 4"])
            window.cmb_mode = QComboBox()
            window.cmb_mode.addItems(["Quality (CRF)", "2-pass bitrate"])
            window.sld_quality = QLineEdit("23")
            # A small stand-in with the slider methods used by VideoPage.
            class Slider:
                def __init__(self):
                    self._v = 23
                    self._lo = 0
                    self._hi = 51
                def value(self):
                    return self._v
                def setValue(self, value):
                    self._v = max(self._lo, min(self._hi, value))
                def setRange(self, lo, hi):
                    self._lo, self._hi = lo, hi
                    self._v = max(lo, min(hi, self._v))
            window.sld_quality = Slider()
            window.inp_bitrate = QLineEdit("2000")
            window.inp_cds = QLineEdit("0")
            window.inp_input = QLineEdit(os.path.join(td, "in.mkv"))
            window.inputfile = os.path.join(td, "in.mkv")
            with open(window.inputfile, "wb") as handle:
                handle.write(b"media")
            window.chk_avisynth = QCheckBox()
            window.cmb_container = QComboBox()
            window.cmb_container.addItems(["MP4", "MKV"])
            window.cmb_container.setCurrentIndex(1)
            window.probe = ProbeInfo(has_video=True, vwidth=1920,
                                     vheight=1080, duration=5)
            window.txt_cmd = QLineEdit()
            window.available_encoders = None
            window.preview_called = False

            def collect_options():
                return EncodeOptions(
                    inputfile=window.inputfile,
                    outputfile=os.path.join(td, "out.mkv"),
                    preset={"family": "x264"})

            def preview_command(jobs=None, silent=False):
                window.preview_called = True
                window.txt_cmd.setText("ffmpeg test-command")
                return []

            window.collect_options = collect_options
            window.preview_command = preview_command

            video = VideoPage(window)
            video.initializePage()
            video.profile.setCurrentText("AV1 - 4")
            self.assertEqual((video.quality.minimum(),
                              video.quality.maximum()), (0, 63))
            self.assertTrue(video.validatePage())
            self.assertEqual(window.cmb_preset.currentText(), "AV1 - 4")

            output = OutputPage(window)
            output.initializePage()
            output.output.setText(os.path.join(td, "in.mkv"))
            self.assertFalse(output.validatePage())
            self.assertIn("different from the input",
                          output.summary.text())

            output.output.setText(os.path.join(td, "missing", "out.mkv"))
            self.assertFalse(output.validatePage())
            self.assertIn("does not exist", output.summary.text())

            output.output.setText(os.path.join(td, "out.mkv"))
            self.assertTrue(output.validatePage())
            self.assertTrue(window.preview_called)
            self.assertIn("ffmpeg test-command", output.summary.text())

            # A blocking preflight issue prevents closing the wizard.
            window.preflight_issues = [
                PreflightIssue("error", "test-block", "blocked by preflight",
                               "fix it")]
            self.assertFalse(output.validatePage())
            self.assertIn("blocked by preflight", output.summary.text())


    def test_output_page_lists_webm_and_ts_and_device_profiles(self):
        from autoffmpeg.wizard import OutputPage, device_profile_choices

        class FakeWindow:
            pass

        window = FakeWindow()
        window.output_base = ""
        window.container = "webm"
        window.chk_avisynth = QCheckBox()
        window.inputfile = os.path.join(tempfile.gettempdir(), "in.mkv")
        output = OutputPage(window)
        self.assertGreaterEqual(output.container.findData("webm"), 0)
        self.assertGreaterEqual(output.container.findData("ts"), 0)
        self.assertTrue(device_profile_choices())
        # OutputPage.initializePage selects the current window container.
        output.initializePage()
        self.assertEqual(output.container.currentData(), "webm")


if __name__ == "__main__":
    unittest.main()
