# -*- coding: utf-8 -*-
# AutoFFmpegGui v2 - PyQt6
# SPDX-License-Identifier: EUPL-1.2
# Licensed under the EUPL v1.2 (see LICENSE file in the project root).
"""Configuration, constants and binary discovery for AutoFFmpegGui."""

import hashlib
import os
import re
import shutil
import stat
import subprocess
import platform
import tempfile
from concurrent.futures import ThreadPoolExecutor
from functools import lru_cache

from PyQt6.QtCore import QSettings

APP_VERSION = "2.1.4"

APP_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
IS_WINDOWS = os.name == "nt"
APP_ASSETS_DIR = os.path.join(APP_DIR, "assets")
CHECK_ASSET = os.path.join(APP_ASSETS_DIR, "check.svg")


def _resolve_data_dir():
    override = os.environ.get("AUTOFFMPEG_DATA_DIR", "").strip()
    if override:
        return os.path.abspath(os.path.expanduser(override))
    if IS_WINDOWS:
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
        return os.path.join(base, "AutoFFmpegGui")
    if platform.system() == "Darwin":
        return os.path.join(
            os.path.expanduser("~"), "Library", "Application Support",
            "AutoFFmpegGui")
    base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
        os.path.expanduser("~"), ".config")
    return os.path.join(base, "autoffmpeg")


DATA_DIR = _resolve_data_dir()
CONFIG_FILE = os.path.join(DATA_DIR, "config.ini")
LOG_FILE = os.path.join(DATA_DIR, "autoffmpeg.log")
QUEUE_FILE = os.path.join(DATA_DIR, "autoffmpeg_queue.json")
PROFILE_FILE = os.path.join(DATA_DIR, "profile.txt")
BINARY_DIR = os.path.join(DATA_DIR, "applications")


def _migrate_legacy_data():
    """Copy legacy mutable files from APP_DIR to DATA_DIR, non-destructively."""
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        return
    legacy = (
        ("config.ini", CONFIG_FILE),
        ("profile.txt", PROFILE_FILE),
        ("autoffmpeg.log", LOG_FILE),
        ("autoffmpeg_queue.json", QUEUE_FILE),
    )
    for name, target in legacy:
        source = os.path.join(APP_DIR, name)
        try:
            if (os.path.isfile(source) and not os.path.exists(target) and
                    os.path.abspath(source) != os.path.abspath(target)):
                os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
                shutil.copy2(source, target)
        except OSError:
            pass


def ensure_data_dir():
    try:
        os.makedirs(DATA_DIR, exist_ok=True)
    except OSError:
        pass


_migrate_legacy_data()

PAYPAL_URL = ("https://www.paypal.com/cgi-bin/webscr"
              "?cmd=_s-xclick&hosted_button_id=4278562")

EUPL_BANNER = (
    "Licensed under the EUPL v1.2. See the LICENSE file in the project root "
    "for the full licence text."
)

# --------------------------------------------------------------------------- #
# Static binary download sources (pinned versions, optional SHA256)
# --------------------------------------------------------------------------- #

FFMPEG_VERSION = "7.1"
FFMPEG_BTBN_TAG = "autobuild-2025-01-12-12-03"
FFMPEG_SHA256 = ""
FFMPEG_FFPLAY_SHA256 = ""
DOVI_TOOL_VERSION = "2.3.3"
DOVI_TOOL_SHA256 = ""


def static_ffmpeg_source():
    """Return (url, label) for the main static FFmpeg archive, or (None, reason)."""
    v = FFMPEG_VERSION
    if IS_WINDOWS:
        return (f"https://www.gyan.dev/ffmpeg/builds/packages/"
                f"ffmpeg-{v}-essentials_build.zip",
                f"Windows 64-bit ZIP ({v})")
    if platform.system() == "Linux" and platform.machine().lower() in (
            "x86_64", "amd64"):
        return (f"https://johnvansickle.com/ffmpeg/releases/"
                f"ffmpeg-{v}-amd64-static.tar.xz",
                f"Linux amd64 TAR.XZ ({v})")
    return None, "unsupported platform"


def static_ffplay_sources():
    """Return list of (url, label) fallback archives containing ffplay."""
    v = FFMPEG_VERSION
    if IS_WINDOWS:
        return [
            (f"https://www.gyan.dev/ffmpeg/builds/packages/"
             f"ffmpeg-{v}-full_build.zip",
             f"Windows stable full ZIP ({v})"),
        ]
    if platform.system() == "Linux" and platform.machine().lower() in (
            "x86_64", "amd64"):
        return [
            (f"https://github.com/BtbN/FFmpeg-Builds/releases/download/"
             f"{FFMPEG_BTBN_TAG}/ffmpeg-n{v}-latest-linux64-gpl-{v}.tar.xz",
             f"Linux amd64 GPL TAR.XZ fallback ({v})"),
        ]
    return []


def static_dovi_source():
    """Return (url, label) for the dovi_tool archive, or (None, reason)."""
    v = DOVI_TOOL_VERSION
    base = ("https://github.com/quietvoid/dovi_tool/releases/download/"
            f"{v}/")
    if IS_WINDOWS:
        return (base + f"dovi_tool-{v}-x86_64-pc-windows-msvc.zip",
                "dovi_tool Windows x64 ZIP")
    if platform.system() == "Darwin":
        return (base + f"dovi_tool-{v}-universal-macOS.zip",
                "dovi_tool macOS ZIP")
    machine = platform.machine().lower()
    if platform.system() == "Linux" and machine in ("x86_64", "amd64"):
        return (base + f"dovi_tool-{v}-x86_64-unknown-linux-musl.tar.gz",
                "dovi_tool Linux x64 TAR.GZ")
    if platform.system() == "Linux" and machine in ("aarch64", "arm64"):
        return (base + f"dovi_tool-{v}-aarch64-unknown-linux-musl.tar.gz",
                "dovi_tool Linux ARM64 TAR.GZ")
    return None, "unsupported platform"


def binary_checksums():
    """Return optional SHA256 checksums keyed by download URL ('' = unknown)."""
    checksums = {}
    main_url, _label = static_ffmpeg_source()
    if main_url:
        checksums[main_url] = FFMPEG_SHA256
    for url, _label in static_ffplay_sources():
        if url:
            checksums[url] = FFMPEG_FFPLAY_SHA256
    v = DOVI_TOOL_VERSION
    base = ("https://github.com/quietvoid/dovi_tool/releases/download/"
            f"{v}/")
    for suffix in (
            f"dovi_tool-{v}-x86_64-pc-windows-msvc.zip",
            f"dovi_tool-{v}-universal-macOS.zip",
            f"dovi_tool-{v}-x86_64-unknown-linux-musl.tar.gz",
            f"dovi_tool-{v}-aarch64-unknown-linux-musl.tar.gz"):
        checksums[base + suffix] = DOVI_TOOL_SHA256
    return checksums


BINARY_CHECKSUMS = binary_checksums()


def expected_sha256_for_url(url):
    """Return the expected SHA256 for *url*, or '' when unavailable."""
    if not url:
        return ""
    value = BINARY_CHECKSUMS.get(url, "")
    return value.strip() if isinstance(value, str) else ""


def verify_download(url, path, expected_sha256=None):
    """Verify *path* against an expected SHA256; True if unknown/empty."""
    expected = (expected_sha256 or
                expected_sha256_for_url(url) or "").strip().lower()
    if not expected:
        return True
    try:
        digest = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                digest.update(chunk)
        return digest.hexdigest().lower() == expected
    except OSError:
        return False


_settings = None
_settings_key = None


def app_settings():
    """Return the shared QSettings instance for the data dir config file."""
    global _settings, _settings_key
    ensure_data_dir()
    key = os.path.abspath(CONFIG_FILE)
    if _settings is None or _settings_key != key:
        _settings = QSettings(CONFIG_FILE, QSettings.Format.IniFormat)
        _settings_key = key
    return _settings


def sync_settings():
    if _settings is not None:
        try:
            _settings.sync()
        except Exception:
            pass


def safe_int(value, default=0):
    try:
        return int(str(value).strip())
    except (TypeError, ValueError):
        return default


def safe_bool(value, default=False):
    if isinstance(value, bool):
        return value
    if value is None:
        return default
    if isinstance(value, (int, float)):
        return bool(value)
    text = str(value).strip().lower()
    if text in ("1", "true", "yes", "on"):
        return True
    if text in ("0", "false", "no", "off", ""):
        return False
    return default


def default_avisynth_plugin_paths():
    """Return common system AviSynth+ plugin locations without guessing files."""
    candidates = [
        os.path.join("/usr", "lib", "avisynth", "libffms2.so"),
        os.path.join(BINARY_DIR, "avisynth", "libffms2.so"),
    ]
    return [path for path in candidates if os.path.exists(path)]


def _x265_param_supported(ffmpeg_bin, extra_params, suffix, content):
    """Probe whether FFmpeg's libx265 accepts *extra_params*."""
    temp_path = None
    try:
        handle = tempfile.NamedTemporaryFile(
            suffix=suffix, delete=False)
        temp_path = handle.name
        handle.write(content)
        handle.close()
        cmd = [ffmpeg_bin, "-hide_banner", "-nostdin", "-y",
               "-loglevel", "warning",
               "-f", "lavfi", "-i", "color=black:s=64x64:d=0.04",
               "-frames:v", "1", "-c:v", "libx265",
               "-pix_fmt", "yuv420p10le", "-x265-params",
               f"{extra_params}={temp_path}:dolby-vision-profile=8.1"
               if extra_params == "dolby-vision-rpu" else
               f"{extra_params}={temp_path}",
               "-f", "null", "-"]
        result = subprocess.run(cmd, capture_output=True, text=True,
                                errors="replace", timeout=30)
        output = ((result.stdout or "") + "\n" +
                  (result.stderr or "")).lower()
        bad_markers = (
            "unknown option", "unrecognized option", "unrecognised option",
            "invalid option", "error parsing option", "unknown encoder",
            "encoder not found", "not found",
        )
        return not any(marker in output for marker in bad_markers)
    except (OSError, subprocess.TimeoutExpired):
        return False
    finally:
        if temp_path:
            try:
                os.remove(temp_path)
            except OSError:
                pass


@lru_cache(maxsize=8)
def dovi_x265_supported(ffmpeg_bin):
    """Check whether FFmpeg's libx265 accepts external Dolby Vision RPUs.

    Standard x265 accepts the profile signalling option but not the
    ``dolby-vision-rpu`` file option used by this workflow. FFmpeg otherwise
    only emits a warning and continues with a plain HDR10 encode, so probing
    the option prevents a false Dolby Vision success.
    """
    return _x265_param_supported(
        ffmpeg_bin, "dolby-vision-rpu", ".bin", b"")


@lru_cache(maxsize=8)
def x265_hdr10plus_supported(ffmpeg_bin):
    """Check whether FFmpeg's libx265 accepts ``dhdr10-info`` metadata."""
    return _x265_param_supported(
        ffmpeg_bin, "dhdr10-info", ".json", b'{"scenes": []}')


# --------------------------------------------------------------------------- #
# Codec / encoder tables
# --------------------------------------------------------------------------- #

CODECS = {
    "x264": "libx264", "x265": "libx265",
    "x266": "libvvenc",
    "vp9": "libvpx-vp9", "av1": "libsvtav1",
    "mpeg4": "mpeg4", "xvid": "libxvid",
    "mpeg2": "mpeg2video", "wmv": "wmv2", "prores": "prores_ks",
    "dnxhd": "dnxhd", "ffv1": "ffv1",
}

# Common options exposed by the encoder profile editor.  The editor is not
# limited to this list: users can add any FFmpeg option in the custom rows.
# Values are defaults shown as hints, not options forced on every encode.
ENCODER_OPTION_CATALOG = {
    "x264": {
        "preset": "medium", "tune": "", "profile:v": "", "crf": "23",
        "bframes": "", "ref": "", "keyint": "", "min-keyint": "",
        "scenecut": "", "me": "", "subme": "", "aq-mode": "",
        "aq-strength": "", "psy-rd": "", "deblock": "", "cabac": "",
        "threads": "", "level": "",
    },
    "x265": {
        "preset": "medium", "tune": "", "profile:v": "", "crf": "23",
        "bitrate": "", "keyint": "", "min-keyint": "", "bframes": "",
        "ref": "", "rd": "", "subme": "", "aq-mode": "",
        "aq-strength": "", "psy-rd": "", "sao": "", "deblock": "",
        "ctu": "", "qcomp": "", "level-idc": "",
    },
    "x266": {
        "preset": "medium", "profile:v": "", "qp": "", "b:v": "",
        "gop-size": "", "ref": "", "threads": "", "level": "",
    },
    "av1": {
        "preset": "", "crf": "30", "b:v": "", "keyint": "",
        "tiles": "", "svtav1-params": "", "cpu-used": "",
        "usage": "", "tune": "", "film-grain": "",
    },
}

# UI metadata for the guided encoder editor. ``choices`` use an empty first
# value to mean "leave the profile/FFmpeg default unchanged".
ENCODER_OPTION_SPECS = {
    "x264": {
        "preset": {"type": "choice", "choices": ["", "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow"]},
        "tune": {"type": "choice", "choices": ["", "film", "animation", "grain", "stillimage", "psnr", "ssim", "fastdecode", "zerolatency"]},
        "profile:v": {"type": "choice", "choices": ["", "baseline", "main", "high", "high10", "high422", "high444"]},
        "me": {"type": "choice", "choices": ["", "dia", "hex", "umh", "esa", "tesa"]},
        "aq-mode": {"type": "choice", "choices": ["", "0", "1", "2", "3"]},
        "cabac": {"type": "bool"},
        "crf": {"type": "int", "min": 0, "max": 51},
        "bframes": {"type": "int", "min": 0, "max": 16},
        "ref": {"type": "int", "min": 1, "max": 16},
        "keyint": {"type": "int", "min": 0, "max": 100000},
        "min-keyint": {"type": "int", "min": 0, "max": 100000},
        "scenecut": {"type": "int", "min": 0, "max": 100},
        "subme": {"type": "int", "min": 0, "max": 11},
        "aq-strength": {"type": "float", "min": 0, "max": 3},
        "threads": {"type": "int", "min": 0, "max": 999},
    },
    "x265": {
        "preset": {"type": "choice", "choices": ["", "ultrafast", "superfast", "veryfast", "faster", "fast", "medium", "slow", "slower", "veryslow", "placebo"]},
        "tune": {"type": "choice", "choices": ["", "psnr", "ssim", "grain", "fastdecode", "zerolatency"]},
        "profile:v": {"type": "choice", "choices": ["", "main", "main10", "main12", "main444-8", "main444-10"]},
        "aq-mode": {"type": "choice", "choices": ["", "0", "1", "2", "3", "4"]},
        "sao": {"type": "bool"},
        "crf": {"type": "int", "min": 0, "max": 51},
        "bitrate": {"type": "int", "min": 0, "max": 1000000,
                     "external_only": True},
        "bframes": {"type": "int", "min": 0, "max": 16},
        "ref": {"type": "int", "min": 1, "max": 16},
        "keyint": {"type": "int", "min": 0, "max": 100000},
        "min-keyint": {"type": "int", "min": 0, "max": 100000},
        "subme": {"type": "int", "min": 0, "max": 7},
        "aq-strength": {"type": "float", "min": 0, "max": 3},
        "ctu": {"type": "int", "min": 8, "max": 64},
        "qcomp": {"type": "float", "min": 0, "max": 1},
    },
    "x266": {
        "preset": {"type": "choice", "choices": ["", "faster", "fast", "medium", "slow", "slower"]},
        "profile:v": {"type": "choice", "choices": ["", "main", "main10"]},
        "qp": {"type": "int", "min": 0, "max": 63},
        "gop-size": {"type": "int", "min": 0, "max": 100000},
        "ref": {"type": "int", "min": 1, "max": 16},
        "threads": {"type": "int", "min": 0, "max": 999},
    },
    "av1": {
        "preset": {"type": "choice", "choices": ["", "0", "1", "2", "3", "4", "5", "6", "7", "8", "9", "10", "11", "12", "13"]},
        "usage": {"type": "choice", "choices": ["", "good", "realtime", "allintra"]},
        "tune": {"type": "choice", "choices": ["", "psnr", "ssim", "vmaf"]},
        "crf": {"type": "int", "min": 0, "max": 63},
        "b:v": {"type": "int", "min": 0, "max": 1000000},
        "cpu-used": {"type": "int", "min": 0, "max": 10},
        "keyint": {"type": "int", "min": 0, "max": 100000},
        "film-grain": {"type": "int", "min": 0, "max": 50},
    },
}

# Additional controls exposed by the guided panel.  They intentionally remain
# FFmpeg option names so the generated command can still be edited directly.
ENCODER_OPTION_CATALOG["x264"].update({
    "qp": "Constant quantizer", "b:v": "Target bitrate", "maxrate": "VBV maximum bitrate",
    "bufsize": "VBV buffer size", "fastfirstpass": "Fast first pass",
    "wpredp": "Weighted P prediction", "crf_max": "Maximum CRF quality",
    "psy": "Psychovisual optimizations", "weightb": "Weighted B prediction",
    "weightp": "Weighted P prediction", "b-bias": "B-frame bias",
    "b-pyramid": "B-frame pyramid", "mixed-refs": "Mixed references",
    "8x8dct": "8x8 transform", "fast-pskip": "Fast P-skip",
    "aud": "Access unit delimiters", "mbtree": "Macroblock tree",
    "cplxblur": "Ratecontrol curve blur", "partitions": "Analysis partitions",
    "direct-pred": "Direct motion prediction", "slice-max-size": "Slice size limit",
    "stats": "Two-pass statistics file", "nal-hrd": "HRD signaling",
    "motion-est": "Motion estimation", "forced-idr": "Force IDR frames",
    "coder": "Entropy coder", "b_strategy": "B-frame strategy",
    "chromaoffset": "Chroma QP offset", "sc_threshold": "Scene threshold",
    "noise_reduction": "Noise reduction", "x264-params": "Raw x264 parameters",
})
ENCODER_OPTION_SPECS["x264"].update({
    "qp": {"type": "int", "min": 0, "max": 51},
    "b:v": {"type": "int", "min": 0, "max": 1000000},
    "maxrate": {"type": "int", "min": 0, "max": 1000000},
    "bufsize": {"type": "int", "min": 0, "max": 1000000},
    "fastfirstpass": {"type": "bool", "ffmpeg_only": True}, "psy": {"type": "bool"},
    "weightb": {"type": "bool"}, "mixed-refs": {"type": "bool"},
    "8x8dct": {"type": "bool"}, "fast-pskip": {"type": "bool"},
    "aud": {"type": "bool"}, "mbtree": {"type": "bool"},
    "weightp": {"type": "choice", "choices": ["", "0", "1", "2"]},
    "b-pyramid": {"type": "choice", "choices": ["", "0", "1", "2"]},
    "partitions": {"type": "text"}, "direct-pred": {"type": "choice", "choices": ["", "0", "1", "2", "3"]},
    "coder": {"type": "choice", "choices": ["", "-1", "0", "1"]},
    "b_strategy": {"type": "int", "min": 0, "max": 2},
    "b-bias": {"type": "int", "min": -100, "max": 100},
    "cplxblur": {"type": "float", "min": 0, "max": 999},
    "slice-max-size": {"type": "int", "min": 0, "max": 10000000},
    "nal-hrd": {"type": "choice", "choices": ["", "0", "1", "2"]},
    "motion-est": {"type": "choice", "choices": ["", "0", "1", "2", "3", "4"]},
    "forced-idr": {"type": "bool"}, "chromaoffset": {"type": "int", "min": -51, "max": 51},
    "sc_threshold": {"type": "int", "min": -1, "max": 100},
    "noise_reduction": {"type": "int", "min": 0, "max": 100000,
                         "ffmpeg_only": True},
    "stats": {"type": "text", "ffmpeg_only": True},
    "x264-params": {"type": "text"},
})
ENCODER_OPTION_CATALOG["x265"].update({
    "qp": "Constant quantizer", "b:v": "Target bitrate", "maxrate": "VBV maximum bitrate",
    "bufsize": "VBV buffer size", "refs": "Reference frames", "g": "Maximum GOP length",
    "keyint_min": "Minimum GOP length", "sc_threshold": "Scene threshold",
    "rect": "Rectangular partitions", "amp": "Asymmetric partitions",
    "limit-refs": "Reference limiting", "limit-modes": "Mode limiting",
    "early-skip": "Early skip", "rskip": "Recursive skip", "rd": "RDO level",
    "rdoq-level": "RDO quantization", "b-intra": "Intra in B frames",
    "tu-intra-depth": "Intra TU depth", "tu-inter-depth": "Inter TU depth",
    "min-cu-size": "Minimum CU size", "frame-threads": "Frame threads",
    "wpp": "Wavefront parallel processing", "pmode": "Parallel mode decision",
    "pme": "Parallel motion estimation", "aq-mode": "AQ mode",
    "aq-strength": "AQ strength", "psy-rd": "Psycho-visual RDO",
    "psy-rdoq": "Psycho-visual RDOQ", "sao": "Sample adaptive offset",
    "deblock": "Deblocking filter", "qcomp": "Quantizer curve compression",
    "cutree": "CU-tree ratecontrol", "weightb": "Weighted B prediction",
    "weightp": "Weighted P prediction", "x265-params": "Raw x265 parameters",
})
ENCODER_OPTION_SPECS["x265"].update({
    "qp": {"type": "int", "min": 0, "max": 63},
    "b:v": {"type": "int", "min": 0, "max": 1000000},
    "maxrate": {"type": "int", "min": 0, "max": 1000000},
    "bufsize": {"type": "int", "min": 0, "max": 1000000},
    "refs": {"type": "int", "min": 1, "max": 16},
    "g": {"type": "int", "min": 0, "max": 100000},
    "keyint_min": {"type": "int", "min": 0, "max": 100000},
    "sc_threshold": {"type": "int", "min": 0, "max": 100},
    "rect": {"type": "bool"}, "amp": {"type": "bool"},
    "limit-refs": {"type": "choice", "choices": ["", "0", "1", "2", "3"]},
    "limit-modes": {"type": "bool"}, "early-skip": {"type": "bool"},
    "rskip": {"type": "choice", "choices": ["", "0", "1", "2"]},
    "rd": {"type": "int", "min": 1, "max": 6},
    "rdoq-level": {"type": "choice", "choices": ["", "0", "1", "2"]},
    "b-intra": {"type": "bool"}, "tu-intra-depth": {"type": "int", "min": 1, "max": 4},
    "tu-inter-depth": {"type": "int", "min": 1, "max": 4},
    "min-cu-size": {"type": "choice", "choices": ["", "8", "16", "32"]},
    "frame-threads": {"type": "int", "min": 0, "max": 16},
    "wpp": {"type": "bool"}, "pmode": {"type": "bool"}, "pme": {"type": "bool"},
    "cutree": {"type": "bool"}, "weightb": {"type": "bool"}, "weightp": {"type": "bool"},
    "psy-rdoq": {"type": "float", "min": 0, "max": 50},
    "x265-params": {"type": "text"},
    "x265-stats": {"type": "text", "ffmpeg_only": True},
})
ENCODER_OPTION_CATALOG["av1"].update({
    "qp": "Constant quantizer", "b:v": "Target bitrate", "maxrate": "VBV maximum bitrate",
    "bufsize": "VBV buffer size", "keyint": "Maximum GOP length", "g": "Maximum GOP length",
    "svtav1-params": "Raw SVT-AV1 parameters", "tile-columns": "Tile columns",
    "tile-rows": "Tile rows", "row-mt": "Row multithreading", "threads": "Thread count",
})
ENCODER_OPTION_SPECS["av1"].update({
    "qp": {"type": "int", "min": 0, "max": 63}, "b:v": {"type": "int", "min": 0, "max": 1000000},
    "maxrate": {"type": "int", "min": 0, "max": 1000000}, "bufsize": {"type": "int", "min": 0, "max": 1000000},
    "keyint": {"type": "int", "min": 0, "max": 100000}, "g": {"type": "int", "min": 0, "max": 100000},
    "tile-columns": {"type": "int", "min": 0, "max": 6}, "tile-rows": {"type": "int", "min": 0, "max": 6},
    "row-mt": {"type": "bool"}, "threads": {"type": "int", "min": 0, "max": 999},
})

ENCODER_OPTION_CATALOG["vp9"] = {
    "deadline": "Encoding deadline", "cpu-used": "Speed versus quality",
    "crf": "Constant quality", "b:v": "Target bitrate", "qmin": "Minimum quantizer",
    "qmax": "Maximum quantizer", "g": "Maximum GOP length", "aq-mode": "Adaptive quantization",
    "row-mt": "Row multithreading", "tile-columns": "Tile columns", "tile-rows": "Tile rows",
    "frame-parallel": "Frame parallel decoding", "lossless": "Lossless mode",
}
ENCODER_OPTION_SPECS["vp9"] = {
    "deadline": {"type": "choice", "choices": ["", "good", "best", "realtime"]},
    "cpu-used": {"type": "int", "min": 0, "max": 8}, "crf": {"type": "int", "min": 0, "max": 63},
    "b:v": {"type": "int", "min": 0, "max": 1000000}, "qmin": {"type": "int", "min": 0, "max": 63},
    "qmax": {"type": "int", "min": 0, "max": 63}, "g": {"type": "int", "min": 0, "max": 100000},
    "aq-mode": {"type": "int", "min": 0, "max": 4}, "row-mt": {"type": "bool"},
    "tile-columns": {"type": "int", "min": 0, "max": 6}, "tile-rows": {"type": "int", "min": 0, "max": 6},
    "frame-parallel": {"type": "bool"}, "lossless": {"type": "bool"},
}
ENCODER_OPTION_CATALOG.update({
    "xvid": {
        "qscale:v": "Constant quantizer", "b:v": "Target bitrate",
        "maxrate": "Maximum bitrate", "bufsize": "VBV buffer size",
        "g": "GOP length", "bf": "B-frames", "b_strategy": "B-frame strategy",
        "mbd": "Macroblock decision", "trellis": "Trellis quantization",
        "me_method": "Motion estimation", "dia_size": "Diamond search size",
        "qmin": "Minimum quantizer", "qmax": "Maximum quantizer",
        "vtag": "Video tag", "threads": "Thread count",
    },
    "mpeg4": {
        "qscale:v": "Constant quantizer", "b:v": "Target bitrate",
        "maxrate": "Maximum bitrate", "bufsize": "VBV buffer size",
        "g": "GOP length", "bf": "B-frames", "qmin": "Minimum quantizer",
        "qmax": "Maximum quantizer", "mbd": "Macroblock decision",
        "trellis": "Trellis quantization", "me_method": "Motion estimation",
        "threads": "Thread count",
    },
    "mpeg2": {
        "qscale:v": "Constant quantizer", "b:v": "Target bitrate",
        "maxrate": "Maximum bitrate", "bufsize": "VBV buffer size",
        "g": "GOP length", "bf": "B-frames", "qmin": "Minimum quantizer",
        "qmax": "Maximum quantizer", "dc": "Intra DC precision",
        "intra_vlc": "Intra VLC", "trellis": "Trellis quantization",
        "threads": "Thread count",
    },
    "prores": {
        "profile:v": "ProRes profile", "quant_mat": "Quantization matrix",
        "bits_per_mb": "Bits per macroblock", "mbs_per_slice": "Macroblocks per slice",
        "vendor": "Encoder vendor tag", "alpha_bits": "Alpha channel bits",
    },
    "dnxhd": {
        "profile:v": "DNxHR/DNxHD profile", "b:v": "Target bitrate",
        "mbd": "Macroblock decision", "threads": "Thread count",
    },
    "ffv1": {
        "level": "FFV1 version", "coder": "Entropy coder", "context": "Context model",
        "g": "GOP size", "slicecrc": "Slice CRC", "slices": "Slice count",
    },
    "wmv": {
        "qscale:v": "Constant quantizer", "b:v": "Target bitrate",
        "g": "GOP length", "bf": "B-frames", "qmin": "Minimum quantizer",
        "qmax": "Maximum quantizer", "threads": "Thread count",
    },
})
ENCODER_OPTION_SPECS.update({
    "xvid": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["xvid"]},
    "mpeg4": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["mpeg4"]},
    "mpeg2": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["mpeg2"]},
    "prores": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["prores"]},
    "dnxhd": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["dnxhd"]},
    "ffv1": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["ffv1"]},
    "wmv": {key: {"type": "text"} for key in ENCODER_OPTION_CATALOG["wmv"]},
})

# Options which are not FFmpeg AVOptions for libx264/libx265 and must be
# routed through ``-x264-params`` / ``-x265-params`` instead.
X264_PRIVATE_KEYS = frozenset({
    "bframes", "ref", "keyint", "min-keyint", "scenecut", "me", "subme",
    "aq-mode", "aq-strength", "psy-rd", "deblock", "cabac", "qcomp",
    "b-adapt", "rc-lookahead", "weightb", "weightp", "direct", "partitions",
    "trellis", "mb-tree", "mbtree", "b-pyramid", "level", "8x8dct",
    "mixed-refs", "fast-pskip", "aud", "nal-hrd",
}) - frozenset({"threads"})

X265_PRIVATE_KEYS = frozenset({
    "keyint", "min-keyint", "scenecut", "bframes", "ref", "rd", "subme",
    "aq-mode", "aq-strength", "psy-rd", "psy-rdoq", "sao", "deblock", "ctu",
    "qcomp", "rdoq-level", "rc-lookahead", "b-adapt", "weightb", "weightp",
    "rect", "amp", "limit-refs", "limit-modes", "early-skip", "rskip",
    "b-intra", "tu-intra-depth", "tu-inter-depth", "min-cu-size",
    "frame-threads", "wpp", "pmode", "pme", "cutree",
    "strong-intra-smoothing", "constrained-intra", "open-gop",
}) - frozenset({"threads"})

ENCODER_PRIVATE_PARAM_KEYS = {
    "x264": X264_PRIVATE_KEYS,
    "x265": X265_PRIVATE_KEYS,
}

SOFTWARE_ENCODER_FAMILIES = {
    "x264": ["libx264"],
    "x265": ["libx265"],
    # libvvenc is the FFmpeg VVC backend commonly used for x266-class output.
    "x266": ["libvvenc", "libx266"],
    "av1": ["libsvtav1", "libaom-av1", "librav1e"],
}
X_PRESETS = ["ultrafast", "superfast", "veryfast", "faster", "fast",
             "medium", "slow", "slower", "veryslow"]
# (name, family, raw ffmpeg args) for profiles built on raw command lines.
RAW_PRESETS = [
    ("VP9 - best", "vp9", "-c:v libvpx-vp9 -deadline best"),
    ("VP9 - good", "vp9", "-c:v libvpx-vp9 -deadline good"),
    ("VP9 - realtime", "vp9",
     "-c:v libvpx-vp9 -deadline realtime -cpu-used 8"),
    ("AV1 - 0", "av1", "-c:v libsvtav1 -preset 0"),
    ("AV1 - 4", "av1", "-c:v libsvtav1 -preset 4"),
    ("AV1 - 8", "av1", "-c:v libsvtav1 -preset 8"),
    ("AV1 - 10", "av1", "-c:v libsvtav1 -preset 10"),
    ("AV1 - 12", "av1", "-c:v libsvtav1 -preset 12"),
    ("ProRes Proxy", "prores", "-c:v prores_ks -profile:v proxy"),
    ("ProRes LT", "prores", "-c:v prores_ks -profile:v lt"),
    ("ProRes 422", "prores", "-c:v prores_ks -profile:v 422"),
    ("ProRes HQ", "prores", "-c:v prores_ks -profile:v hq"),
    ("ProRes 4444", "prores", "-c:v prores_ks -profile:v 4444"),
    ("ProRes 4444 XQ", "prores", "-c:v prores_ks -profile:v 4444xq"),
    ("DNxHR LB", "dnxhd", "-c:v dnxhd -profile:v dnxhr_lb"),
    ("DNxHR SQ", "dnxhd", "-c:v dnxhd -profile:v dnxhr_sq"),
    ("DNxHR HQ", "dnxhd", "-c:v dnxhd -profile:v dnxhr_hq"),
    ("DNxHR HQX", "dnxhd", "-c:v dnxhd -profile:v dnxhr_hqx"),
    ("DNxHR 444", "dnxhd", "-c:v dnxhd -profile:v dnxhr_444"),
    ("FFV1", "ffv1", "-c:v ffv1 -level 3"),
]
BUILTIN_PRESETS = (
    [(f"H.264 - {p}", {"family": "x264", "xpreset": p}) for p in X_PRESETS]
    + [(f"H.265 - {p}", {"family": "x265", "xpreset": p}) for p in X_PRESETS]
    + [
        ("H.264 - CRF", {"family": "x264"}),
        ("H.265 - CRF", {"family": "x265"}),
        ("MPEG-4", {"family": "mpeg4"}),
        ("Xvid", {"family": "xvid"}),
        ("MPEG-2", {"family": "mpeg2"}),
        ("WMV", {"family": "wmv"}),
        ("H.264 - Copy video", {"family": "copy"}),
    ]
    + [(name, {"family": fam, "rawargs": args.split()})
       for name, fam, args in RAW_PRESETS]
    + [
        ("VVC / x266 - libvvenc", {"family": "x266", "encoder": "libvvenc"}),
        ("AV1 - libaom", {"family": "av1", "encoder": "libaom-av1"}),
        ("AV1 - rav1e", {"family": "av1", "encoder": "librav1e"}),
    ]
)
HW_ACCELS = {
    "None": None,
    "NVIDIA NVENC": "nvenc",
    "Intel QSV": "qsv",
    "AMD AMF": "amf",
    "VAAPI": "vaapi",
    "Apple VideoToolbox": "videotoolbox",
}
HW_ENCODERS = {
    ("x264", "nvenc"): "h264_nvenc", ("x264", "qsv"): "h264_qsv",
    ("x264", "amf"): "h264_amf", ("x264", "vaapi"): "h264_vaapi",
    ("x264", "videotoolbox"): "h264_videotoolbox",
    ("x265", "nvenc"): "hevc_nvenc", ("x265", "qsv"): "hevc_qsv",
    ("x265", "amf"): "hevc_amf", ("x265", "vaapi"): "hevc_vaapi",
    ("x265", "videotoolbox"): "hevc_videotoolbox",
    ("vp9", "vaapi"): "vp9_vaapi",
    ("av1", "nvenc"): "av1_nvenc", ("av1", "qsv"): "av1_qsv",
    ("av1", "vaapi"): "av1_vaapi",
}
HW_QUALITY_OPT = {"nvenc": "-cq", "qsv": "-global_quality",
                  "amf": "-qp", "vaapi": "-global_quality",
                  "videotoolbox": "-q:v"}

# Per-accelerator quality argument templates.  ``{q}`` is replaced with the
# requested quality value.  VAAPI uses ICQ mode, not the invalid -qp flag.
HW_ARG_TEMPLATES = {
    "nvenc": ["-preset", "p5", "-rc", "vbr", "-cq", "{q}", "-b:v", "0"],
    "qsv": ["-preset", "slower", "-global_quality", "{q}",
            "-look_ahead", "1"],
    "vaapi": ["-rc_mode", "ICQ", "-global_quality", "{q}"],
    "amf": ["-rc", "vbr", "-cq", "{q}"],
    "videotoolbox": ["-q:v", "{q}"],
}


def hw_quality_args(accel, quality):
    """Return FFmpeg arguments for hardware quality encoding."""
    template = HW_ARG_TEMPLATES.get(accel)
    if not template:
        return []
    q = str(quality)
    return [part.replace("{q}", q) for part in template]


# QSV/VAAPI require an explicit hardware device and upload filter.
HW_INIT = {
    "qsv": ["-init_hw_device", "qsv=hw", "-filter_hw_device", "hw"],
}
AUDIO_CODECS = ["AAC", "MP3", "FLAC", "OGG (Vorbis)", "AC-3", "E-AC-3",
                "Opus", "Copy"]
AUDIO_BITRATES = ["320", "256", "224", "192", "160", "128", "96", "64", "48"]
AUDIO_ENCODERS = ["FFmpeg", "LAME", "FAAC", "oggenc"]
AUDIO_ENCODER_TOOLS = {"LAME": "lame", "FAAC": "faac", "oggenc": "oggenc"}
AUDIO_DOWNMIX_PRESETS = [
    ("original", ""),
    ("mono (1)", "1"),
    ("stereo (2)", "2"),
    ("5.1 (6)", "6"),
    ("7.1 (8)", "8"),
    ("5.1 -> stereo", "2"),
]

HDR_MODES = [
    "Auto (match source)",
    "SDR (tone map to BT.709)",
    "HDR10 (BT.2020 / PQ)",
    "HLG (BT.2020 / HLG)",
    "HDR10+ (dynamic metadata)",
    "Dolby Vision (source RPU)",
]
DEFAULT_MASTER = ("G(13250,34500)B(7500,3000)R(34000,16000)"
                  "WP(15635,16450)L(10000000,1)")
DEFAULT_CL = "1000,400"

# --------------------------------------------------------------------------- #
# Guided UI choices (label, value pairs) and device target profiles
# --------------------------------------------------------------------------- #

CONTAINERS = [
    ("MP4", "mp4"),
    ("MKV", "mkv"),
    ("MOV", "mov"),
    ("AVI", "avi"),
    ("WebM", "webm"),
    ("MPEG-TS", "ts"),
]
CONTAINER_VALUES = [value for _label, value in CONTAINERS]

HWACCEL_MODES = [
    ("None", ""),
    ("Auto", "auto"),
    ("CUDA (NVIDIA)", "cuda"),
    ("Intel QSV", "qsv"),
    ("VAAPI", "vaapi"),
    ("D3D11VA", "d3d11va"),
    ("DXVA2", "dxva2"),
    ("Apple VideoToolbox", "videotoolbox"),
    ("Vulkan", "vulkan"),
]

DENOISE_PRESETS = [
    ("Off", "off"),
    ("Light", "light"),
    ("Medium", "medium"),
    ("Strong", "strong"),
]
DENOISE_LABELS = {value: label for label, value in DENOISE_PRESETS}

QUALITY_METRICS = [
    ("None", ""),
    ("SSIM", "ssim"),
    ("PSNR", "psnr"),
    ("VMAF", "vmaf"),
]

DEVICE_PROFILES = {
    "Compatibilità universale (H.264/AAC MP4)": {
        "family": "x264", "xpreset": "medium", "quality": 22,
        "container": "mp4", "audio_codec": "AAC", "audio_bitrate": 192,
        "mode": "Quality (CRF)",
    },
    "Streaming web (AV1/Opus MKV)": {
        "family": "av1", "xpreset": "8", "quality": 30,
        "container": "mkv", "audio_codec": "Opus", "audio_bitrate": 128,
        "mode": "Quality (CRF)",
    },
    "WebM (VP9/Opus)": {
        "family": "vp9", "quality": 31, "container": "webm",
        "audio_codec": "Opus", "audio_bitrate": 128,
        "mode": "Quality (CRF)",
    },
    "Smart TV / media server (H.265/AAC MKV)": {
        "family": "x265", "xpreset": "medium", "quality": 24,
        "container": "mkv", "audio_codec": "AAC", "audio_bitrate": 192,
        "mode": "Quality (CRF)",
    },
    "Mobile / social 1080p (H.264/AAC MP4)": {
        "family": "x264", "xpreset": "medium", "quality": 23,
        "container": "mp4", "audio_codec": "AAC", "audio_bitrate": 128,
        "width": 1920, "height": 1080, "mode": "Quality (CRF)",
    },
    "Broadcast / MPEG-TS (H.264/AAC)": {
        "family": "x264", "xpreset": "medium", "quality": 21,
        "container": "ts", "audio_codec": "AAC", "audio_bitrate": 192,
        "mode": "Quality (CRF)",
    },
    "Archivio senza perdita (FFV1/FLAC MKV)": {
        "family": "ffv1", "quality": 0, "container": "mkv",
        "audio_codec": "FLAC", "audio_bitrate": 0,
        "mode": "Quality (CRF)",
    },
    "Archivio (H.265 10-bit CRF MKV)": {
        "family": "x265", "xpreset": "slow", "quality": 18,
        "container": "mkv", "audio_codec": "FLAC", "audio_bitrate": 0,
        "mode": "Quality (CRF)",
    },
    "Cinema HDR10 (HEVC 10-bit MKV)": {
        "family": "x265", "xpreset": "slow", "quality": 22,
        "container": "mkv", "audio_codec": "E-AC-3", "audio_bitrate": 640,
        "hdr_mode": "Auto (match source)", "mode": "Quality (CRF)",
    },
}
"""Ordered target/device profiles for the guided UI.

Each profile maps a user-facing target name to a dictionary of preset values.
Required keys are ``family``, ``quality``, ``container``, ``audio_codec`` and
``audio_bitrate`` (``xpreset`` is present for x264/x265/av1 profiles).
Optional keys may include ``mode``, ``width``, ``height``, ``hdr_mode``,
``hwaccel``, ``denoise`` and ``deband``; the UI must apply only the keys
actually present so unspecified options keep their current/default values.
"""

LANG_NAMES = {
    "eng": "English", "ita": "Italian", "fra": "French", "fre": "French",
    "spa": "Spanish", "deu": "German", "ger": "German", "por": "Portuguese",
    "jpn": "Japanese", "kor": "Korean", "chi": "Chinese", "zho": "Chinese",
    "rus": "Russian", "ara": "Arabic", "hin": "Hindi", "tur": "Turkish",
    "pol": "Polish", "nld": "Dutch", "dut": "Dutch", "swe": "Swedish",
    "nor": "Norwegian", "dan": "Danish", "fin": "Finnish", "ces": "Czech",
    "cze": "Czech", "ell": "Greek", "gre": "Greek", "heb": "Hebrew",
    "tha": "Thai", "vie": "Vietnamese", "ind": "Indonesian",
    "msa": "Malay", "may": "Malay", "cat": "Catalan", "ron": "Romanian",
    "rum": "Romanian", "hun": "Hungarian", "ukr": "Ukrainian",
    "bul": "Bulgarian", "hrv": "Croatian", "srp": "Serbian",
    "slk": "Slovak", "slo": "Slovak", "slv": "Slovenian",
    "est": "Estonian", "lav": "Latvian", "lit": "Lithuanian",
    "isl": "Icelandic", "afr": "Afrikaans", "lat": "Latin",
    "mul": "Multiple", "und": "Unknown", "zxx": "No linguistic content",
}


def lang_name(code):
    code = (code or "").strip().lower().split("-")[0]
    return LANG_NAMES.get(code, code.capitalize() if code else "")


THEMES = {
    "dark": {
        "bg": "#1e1e2e", "panel": "#181825", "field": "#313244",
        "border": "#45475a", "hover": "#585b70", "pressed": "#313244",
        "disabled": "#292c3c", "accent": "#89b4fa", "accent_hover": "#a6adc8",
        "accent_fg": "#11111b", "danger": "#f38ba8", "danger_hover": "#eba0ac",
        "text": "#cdd6f4", "muted": "#a6adc8", "dim": "#9399b2",
        "success": "#a6e3a1", "slider_track": "#313244",
    },
    "light": {
        "bg": "#eef1f6", "panel": "#ffffff", "field": "#ffffff",
        "border": "#c9d2e0", "hover": "#e3e9f2", "pressed": "#d5deea",
        "disabled": "#e6eaf0", "accent": "#2563eb", "accent_hover": "#1d4ed8",
        "accent_fg": "#ffffff", "danger": "#dc2626", "danger_hover": "#b91c1c",
        "text": "#1f2430", "muted": "#4b5563", "dim": "#5b6472",
        "success": "#16a34a", "slider_track": "#d5deea",
    },
}


def detect_system_theme():
    """Detect the OS/Qt colour scheme, returning 'dark' or 'light'."""
    try:
        from PyQt6.QtCore import Qt
        from PyQt6.QtGui import QGuiApplication
        app = QGuiApplication.instance()
        if app is None:
            return "dark"
        hints = app.styleHints() if hasattr(app, "styleHints") else None
        if hints is not None and hasattr(hints, "colorScheme"):
            try:
                scheme = hints.colorScheme()
                if hasattr(Qt, "ColorScheme"):
                    if scheme == Qt.ColorScheme.Dark:
                        return "dark"
                    if scheme == Qt.ColorScheme.Light:
                        return "light"
            except Exception:
                pass
        color = app.palette().window().color()
        luminance = (0.2126 * color.redF() + 0.7152 * color.greenF() +
                     0.0722 * color.blueF())
        return "dark" if luminance < 0.5 else "light"
    except Exception:
        return "dark"


def make_style(p):
    check_icon = CHECK_ASSET.replace("\\", "/")
    focus_border = f"2px solid {p['accent']}"
    return f"""
QMainWindow, QWidget {{ background-color: {p['bg']}; color: {p['text']}; font-size: 9pt; }}
QGroupBox {{ border: 1px solid {p['border']}; border-radius: 8px; margin-top: 0.65em;
            padding-top: 0.15em; background: {p['panel']}; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 5px; color: {p['accent']}; }}
QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QListWidget, QTableWidget {{
    background: {p['field']}; border: 1px solid {p['border']}; border-radius: 6px;
    padding: 2px 5px; color: {p['text']}; selection-background-color: {p['accent']};
    selection-color: {p['accent_fg']}; }}
QPlainTextEdit[readonly] {{ background: {p['panel']}; color: {p['muted']}; }}
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QListWidget:focus,
QTableWidget:focus, QPlainTextEdit:focus, QPushButton:focus {{
    border: {focus_border}; }}
QCheckBox:focus, QSlider:focus {{ border: {focus_border}; border-radius: 4px;
                                  padding: 1px; }}
QTabBar::tab:focus {{ border: {focus_border}; }}
QLineEdit:disabled, QComboBox:disabled, QSpinBox:disabled,
QPlainTextEdit:disabled {{ color: {p['dim']}; background: {p['disabled']}; }}
QPushButton {{ background: {p['field']}; border: 1px solid {p['border']}; border-radius: 6px;
              padding: 2px 8px; color: {p['text']}; }}
QPushButton:hover {{ background: {p['hover']}; }}
QPushButton:pressed {{ background: {p['pressed']}; }}
QPushButton:disabled {{ background: {p['disabled']}; color: {p['dim']}; border-color: {p['border']}; }}
QPushButton#primary {{ background: {p['accent']}; color: {p['accent_fg']}; font-weight: 600; }}
QPushButton#primary:hover {{ background: {p['accent_hover']}; }}
QPushButton#danger {{ background: {p['danger']}; color: {p['accent_fg']}; }}
QPushButton#danger:hover {{ background: {p['danger_hover']}; }}
QTabWidget::pane {{ border: 1px solid {p['border']}; border-radius: 6px; background: {p['panel']}; }}
QTabBar::tab {{ background: {p['field']}; color: {p['muted']}; padding: 4px 12px;
               border-top-left-radius: 6px; border-top-right-radius: 6px;
               margin-right: 2px; border: 2px solid transparent; }}
QTabBar::tab:selected {{ background: {p['accent']}; color: {p['accent_fg']}; font-weight: 600; }}
QSlider::groove:horizontal {{ height: 6px; background: {p['slider_track']}; border-radius: 3px; }}
QSlider::handle:horizontal {{ width: 14px; margin: -5px 0; border-radius: 7px;
                             background: {p['accent']}; }}
QCheckBox {{ spacing: 6px; }}
QCheckBox::indicator {{ width: 15px; height: 15px; border-radius: 4px;
                       border: 1px solid {p['border']}; background: {p['field']}; }}
QCheckBox::indicator:checked {{ background: {p['accent']}; border-color: {p['accent']};
                               image: url("{check_icon}"); }}
QCheckBox::indicator:disabled {{ background: {p['disabled']}; }}
QTableWidget {{ gridline-color: {p['border']}; alternate-background-color: {p['panel']}; }}
QHeaderView::section {{ background: {p['panel']}; color: {p['muted']};
                        border: 1px solid {p['border']}; padding: 3px 6px;
                        font-weight: 600; }}
QTableCornerButton::section {{ background: {p['panel']}; border: 1px solid {p['border']}; }}
QScrollBar:vertical, QScrollBar:horizontal {{ background: {p['panel']}; border: none;
    margin: 0; }}
QScrollBar::handle:vertical, QScrollBar::handle:horizontal {{
    background: {p['border']}; border-radius: 4px; min-height: 24px; min-width: 24px; }}
QScrollBar::handle:hover {{ background: {p['accent']}; }}
QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
QMenuBar {{ background: {p['panel']}; color: {p['text']}; }}
QMenuBar::item:selected {{ background: {p['hover']}; }}
QMenu {{ background: {p['field']}; color: {p['text']}; border: 1px solid {p['border']}; }}
QMenu::item:selected {{ background: {p['accent']}; color: {p['accent_fg']}; }}
QDialog, QMessageBox, QWizard {{ background: {p['bg']}; color: {p['text']}; }}
QMessageBox QLabel, QDialog QLabel {{ color: {p['text']}; }}
QProgressBar {{ border: 1px solid {p['border']}; border-radius: 6px; background: {p['field']};
               text-align: center; color: {p['text']}; }}
QProgressBar::chunk {{ background: {p['success']}; border-radius: 5px; }}
QStatusBar {{ background: {p['panel']}; color: {p['muted']}; }}
QStatusBar::item {{ border: none; }}
QComboBox QAbstractItemView {{ background: {p['field']}; color: {p['text']};
                              selection-background-color: {p['accent']}; }}
QToolTip {{ background: {p['field']}; color: {p['text']}; border: 1px solid {p['border']}; }}
QListWidget#navSidebar {{ background: {p['panel']}; border: 1px solid {p['border']};
    border-radius: 8px; padding: 4px; outline: 0; }}
QListWidget#navSidebar::item {{ color: {p['text']}; background: transparent;
    padding: 6px 7px; margin: 1px 0; border-radius: 6px; }}
QListWidget#navSidebar::item:hover {{ background: {p['hover']}; }}
QListWidget#navSidebar::item:selected {{ background: {p['accent']};
    color: {p['accent_fg']}; font-weight: 600; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
"""


# --------------------------------------------------------------------------- #
# Binary discovery
# --------------------------------------------------------------------------- #


def find_binary(name):
    local = os.path.join(BINARY_DIR, name + (".exe" if IS_WINDOWS else ""))
    if os.path.exists(local):
        return local
    found = shutil.which(name)
    return found if found else name


class Binaries:
    """Resolved paths for the external tools used by the application."""

    def __init__(self, ffmpeg=None, ffprobe=None, ffplay=None, dovi=None,
                 lame=None, faac=None, oggenc=None, mkvmerge=None):
        self.ffmpeg = ffmpeg or find_binary("ffmpeg")
        self.ffprobe = ffprobe or find_binary("ffprobe")
        self.ffplay = ffplay or find_binary("ffplay")
        self.dovi = dovi or find_binary("dovi_tool")
        self.lame = lame or find_binary("lame")
        self.faac = faac or find_binary("faac")
        self.oggenc = oggenc or find_binary("oggenc")
        self.mkvmerge = mkvmerge or find_binary("mkvmerge")

    def refresh(self):
        self.ffmpeg = find_binary("ffmpeg")
        self.ffprobe = find_binary("ffprobe")
        self.ffplay = find_binary("ffplay")
        self.dovi = find_binary("dovi_tool")
        self.lame = find_binary("lame")
        self.faac = find_binary("faac")
        self.oggenc = find_binary("oggenc")
        self.mkvmerge = find_binary("mkvmerge")

    def has(self, name):
        path = getattr(self, name, None)
        return bool(path and os.path.exists(path))

    def all_ffmpeg_tools(self):
        return (self.has("ffmpeg") and self.has("ffprobe")
                and self.has("ffplay"))


_ENCODER_LINE_RE = re.compile(r"^\s*[VAS][A-Z.]{5}\s+(\S+)", re.MULTILINE)


def probe_encoder(ffmpeg_bin, encoder, accel):
    """Return True if *encoder* actually works on this machine.

    Merely being listed by ``ffmpeg -encoders`` only means the encoder is
    compiled in; the underlying device (GPU / DRM node) must also be present.
    A short real encode validates that the hardware is truly usable.
    """
    if accel == "vaapi" and not vaapi_device_available():
        return False
    cmd = [ffmpeg_bin, "-hide_banner", "-nostdin", "-y"]
    if accel == "qsv":
        cmd += ["-init_hw_device", "qsv=hw", "-filter_hw_device", "hw"]
    elif accel == "vaapi":
        cmd += ["-vaapi_device", detect_vaapi_device()]
    cmd += ["-f", "lavfi", "-i", "color=black:s=320x240:d=0.2"]
    if accel == "qsv":
        cmd += ["-vf", "format=nv12,hwupload=extra_hw_frames=64"]
    elif accel == "vaapi":
        cmd += ["-vf", "format=nv12,hwupload"]
    cmd += ["-c:v", encoder, "-b:v", "200k", "-f", "null", "-"]
    try:
        p = subprocess.run(cmd, capture_output=True, text=True,
                           errors="replace", timeout=8)
        return p.returncode == 0
    except Exception:
        return False


def _compiled_encoders(ffmpeg_bin):
    try:
        p = subprocess.run(
            [ffmpeg_bin, "-hide_banner", "-nostdin", "-encoders"],
            capture_output=True, text=True, errors="replace", timeout=8)
    except Exception:
        return set()
    return set(_ENCODER_LINE_RE.findall(p.stdout or ""))


def _accel_applicable(accel):
    if accel == "videotoolbox" and platform.system() != "Darwin":
        return False
    if accel == "vaapi" and not vaapi_device_available():
        return False
    return True


def detect_hw_encoders(ffmpeg_bin):
    """Return the set of hardware encoders actually usable on this machine.

    Each encoder is probed individually: being compiled into FFmpeg is not
    enough, and different codecs on the same device are not all guaranteed to
    work (for example AMD Vega supports H.264/HEVC VAAPI but not AV1).
    """
    compiled = _compiled_encoders(ffmpeg_bin)
    if not compiled:
        return set()

    probes = []
    for accel in ("nvenc", "qsv", "amf", "vaapi", "videotoolbox"):
        if not _accel_applicable(accel):
            continue
        for family in ("x264", "x265", "vp9", "av1"):
            encoder = HW_ENCODERS.get((family, accel))
            if encoder and encoder in compiled:
                probes.append((encoder, accel))
    if not probes:
        return set()

    result = set()
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = {pool.submit(probe_encoder, ffmpeg_bin, encoder, accel):
                   encoder for encoder, accel in probes}
        for future, encoder in futures.items():
            try:
                if future.result():
                    result.add(encoder)
            except Exception:
                pass
    return result


def detect_software_encoders(ffmpeg_bin):
    """Return compiled software encoders relevant to the profile editor."""
    wanted = {
        "libx264", "libx265", "libvvenc", "libx266", "libsvtav1",
        "libaom-av1", "librav1e", "libvpx-vp9", "libmp3lame", "libvorbis",
        "libopus", "opus", "aac", "flac", "ac3", "eac3", "libx265",
        "libx264", "text",
    }
    return {name for name in _compiled_encoders(ffmpeg_bin)
            if name in wanted}


def detect_vaapi_device():
    """Return the first existing VAAPI render node, else the default path."""
    candidates = []
    try:
        for entry in sorted(os.listdir("/dev/dri")):
            if entry.startswith("renderD"):
                candidates.append(os.path.join("/dev/dri", entry))
    except OSError:
        pass
    for dev in candidates:
        if os.path.exists(dev):
            return dev
    return "/dev/dri/renderD128"


def vaapi_device_available():
    """Return True when a usable VAAPI render node exists."""
    return os.path.exists(detect_vaapi_device())


def make_executable(path):
    if path and os.path.exists(path) and not IS_WINDOWS:
        try:
            os.chmod(path, os.stat(path).st_mode | stat.S_IXUSR)
        except OSError:
            pass
