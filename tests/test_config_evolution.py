# -*- coding: utf-8 -*-
"""Tests for the guided UI choice tables and device profiles in config."""

import unittest

from autoffmpeg import config


class TestConfigEvolution(unittest.TestCase):
    def test_containers(self):
        self.assertIsInstance(config.CONTAINERS, list)
        values = [value for _label, value in config.CONTAINERS]
        labels = [label for label, _value in config.CONTAINERS]
        self.assertEqual(len(values), len(set(values)))
        self.assertEqual(len(labels), len(set(labels)))
        for expected in ("mp4", "mkv", "mov", "avi", "webm", "ts"):
            self.assertIn(expected, values)
        self.assertIn(("MPEG-TS", "ts"), config.CONTAINERS)
        self.assertIn(("WebM", "webm"), config.CONTAINERS)
        self.assertEqual(config.CONTAINER_VALUES, values)

    def test_hwaccel_modes(self):
        self.assertIsInstance(config.HWACCEL_MODES, list)
        for entry in config.HWACCEL_MODES:
            self.assertIsInstance(entry, tuple)
            self.assertEqual(len(entry), 2)
            self.assertIsInstance(entry[0], str)
            self.assertIsInstance(entry[1], str)
        values = [value for _label, value in config.HWACCEL_MODES]
        self.assertEqual(len(values), len(set(values)))
        for expected in ("", "auto", "cuda", "qsv", "vaapi", "d3d11va",
                         "dxva2", "videotoolbox", "vulkan"):
            self.assertIn(expected, values)
        self.assertIn(("None", ""), config.HWACCEL_MODES)
        self.assertIn(("Auto", "auto"), config.HWACCEL_MODES)

    def test_denoise_presets_and_labels(self):
        values = [value for _label, value in config.DENOISE_PRESETS]
        self.assertEqual(values, ["off", "light", "medium", "strong"])
        self.assertEqual(config.DENOISE_LABELS["off"], "Off")
        self.assertEqual(config.DENOISE_LABELS["light"], "Light")
        self.assertEqual(config.DENOISE_LABELS["medium"], "Medium")
        self.assertEqual(config.DENOISE_LABELS["strong"], "Strong")
        self.assertEqual(set(config.DENOISE_LABELS), set(values))

    def test_quality_metrics(self):
        values = [value for _label, value in config.QUALITY_METRICS]
        self.assertEqual(values, ["", "ssim", "psnr", "vmaf"])
        self.assertIn(("None", ""), config.QUALITY_METRICS)
        self.assertIn(("VMAF", "vmaf"), config.QUALITY_METRICS)

    def test_audio_codecs_include_new_codecs(self):
        self.assertIn("Opus", config.AUDIO_CODECS)
        self.assertIn("E-AC-3", config.AUDIO_CODECS)
        self.assertIn("FLAC", config.AUDIO_CODECS)
        self.assertIn("AAC", config.AUDIO_CODECS)

    def test_device_profiles_are_valid_and_ordered(self):
        profiles = config.DEVICE_PROFILES
        self.assertIsInstance(profiles, dict)
        self.assertGreaterEqual(len(profiles), 8)
        self.assertEqual(list(profiles)[0],
                         "Compatibilità universale (H.264/AAC MP4)")
        allowed_keys = {
            "family", "xpreset", "quality", "container", "audio_codec",
            "audio_bitrate", "mode", "width", "height", "hdr_mode",
            "hwaccel", "denoise", "deband",
        }
        required_keys = {"family", "quality", "container", "audio_codec",
                         "audio_bitrate"}
        container_values = {value for _label, value in config.CONTAINERS}
        hwaccel_values = {value for _label, value in config.HWACCEL_MODES}
        denoise_values = {value for _label, value in config.DENOISE_PRESETS}
        for name, profile in profiles.items():
            self.assertIsInstance(name, str)
            self.assertTrue(name.strip())
            self.assertIsInstance(profile, dict)
            self.assertTrue(required_keys.issubset(profile), name)
            self.assertTrue(set(profile).issubset(allowed_keys), name)
            self.assertIn(profile["family"], config.CODECS, name)
            self.assertIn(profile["container"], container_values, name)
            self.assertIn(profile["audio_codec"], config.AUDIO_CODECS, name)
            self.assertIsInstance(profile["quality"], int, name)
            self.assertGreaterEqual(profile["quality"], 0, name)
            self.assertLessEqual(profile["quality"], 63, name)
            self.assertIsInstance(profile["audio_bitrate"], int, name)
            self.assertGreaterEqual(profile["audio_bitrate"], 0, name)
            if profile["audio_codec"] != "FLAC":
                self.assertGreater(profile["audio_bitrate"], 0, name)
            if "xpreset" in profile:
                self.assertIsInstance(profile["xpreset"], str, name)
            if "mode" in profile:
                self.assertIsInstance(profile["mode"], str, name)
                self.assertTrue(profile["mode"], name)
            if "width" in profile:
                self.assertIsInstance(profile["width"], int, name)
                self.assertGreater(profile["width"], 0, name)
            if "height" in profile:
                self.assertIsInstance(profile["height"], int, name)
                self.assertGreater(profile["height"], 0, name)
            if "hdr_mode" in profile:
                self.assertIn(profile["hdr_mode"], config.HDR_MODES, name)
            if "hwaccel" in profile:
                self.assertIn(profile["hwaccel"], hwaccel_values, name)
            if "denoise" in profile:
                self.assertIn(profile["denoise"], denoise_values, name)
            if "deband" in profile:
                self.assertIsInstance(profile["deband"], bool, name)

    def test_expected_device_profiles(self):
        profiles = config.DEVICE_PROFILES
        universal = profiles["Compatibilità universale (H.264/AAC MP4)"]
        self.assertEqual(
            (universal["family"], universal["xpreset"],
             universal["quality"], universal["container"],
             universal["audio_codec"], universal["audio_bitrate"]),
            ("x264", "medium", 22, "mp4", "AAC", 192))

        webm = profiles["WebM (VP9/Opus)"]
        self.assertEqual(webm["family"], "vp9")
        self.assertEqual(webm["container"], "webm")
        self.assertEqual(webm["audio_codec"], "Opus")
        self.assertEqual(webm["quality"], 31)

        mobile = profiles["Mobile / social 1080p (H.264/AAC MP4)"]
        self.assertEqual((mobile["width"], mobile["height"]), (1920, 1080))

        broadcast = profiles["Broadcast / MPEG-TS (H.264/AAC)"]
        self.assertEqual(broadcast["container"], "ts")

        cinema = profiles["Cinema HDR10 (HEVC 10-bit MKV)"]
        self.assertEqual(cinema["family"], "x265")
        self.assertEqual(cinema["audio_codec"], "E-AC-3")
        self.assertEqual(cinema["audio_bitrate"], 640)
        self.assertEqual(cinema["hdr_mode"], "Auto (match source)")


if __name__ == "__main__":
    unittest.main()
