# -*- coding: utf-8 -*-
# AutoFFmpegGui v2 - PyQt6
# SPDX-License-Identifier: EUPL-1.2
# Licensed under the EUPL v1.2 (see LICENSE file in the project root).
"""Main application window for AutoFFmpegGui."""

import copy
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import tempfile
import threading
import time
from collections import deque
from pathlib import Path

from PyQt6.QtCore import (Qt, QThread, QTimer, QSettings, QSize, QUrl,
                          QByteArray, QProcess, QSaveFile, QIODevice,
                          QTranslator, QLocale, QCoreApplication, QEvent,
                          pyqtSignal, pyqtSlot)
from PyQt6.QtGui import (QDesktopServices, QFont, QIcon, QIntValidator,
                         QDoubleValidator, QFontDatabase, QAction,
                         QKeySequence, QShortcut, QTextCursor, QColor,
                         QTextCharFormat, QGuiApplication)
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QPushButton, QLineEdit, QLabel,
    QGroupBox, QTabWidget, QComboBox, QSlider, QCheckBox, QSpinBox,
    QDoubleSpinBox, QAbstractButton,
    QPlainTextEdit, QListWidget, QListWidgetItem, QFileDialog,
    QMessageBox, QProgressBar, QTextBrowser, QHBoxLayout, QVBoxLayout,
    QGridLayout, QFormLayout, QTableWidget, QTableWidgetItem, QHeaderView,
    QScrollArea, QFrame, QMenu, QSizePolicy, QAbstractItemView, QDialog,
    QDialogButtonBox,
)

from . import config as _config
from .i18n import (effective_language as _effective_language,
                    translate_text as _translate_text,
                    translate_label as _translate_label)
from . import core as _core
from .config import (
    APP_DIR,
    APP_VERSION,
    BINARY_DIR,
    CONFIG_FILE,
    CODECS,
    EUPL_BANNER,
    ENCODER_OPTION_SPECS,
    HW_ACCELS,
    HW_ENCODERS,
    HDR_MODES,
    LOG_FILE,
    PAYPAL_URL,
    AUDIO_CODECS,
    AUDIO_BITRATES,
    AUDIO_ENCODERS,
    BUILTIN_PRESETS,
    THEMES,
    QUEUE_FILE,
    PROFILE_FILE,
    app_settings,
    detect_system_theme,
    lang_name,
    make_style,
    safe_int,
    safe_bool,
    sync_settings,
    static_dovi_source,
    static_ffmpeg_source,
    static_ffplay_sources,
    default_avisynth_plugin_paths,
    dovi_x265_supported,
    Binaries,
)
from .core import (
    AudioSelection,
    AvisynthOptions,
    EncodeJob,
    EncodeOptions,
    Measure,
    ProbeInfo,
    SubtitleSelection,
    build_filter_args,
    build_avisynth_script,
    build_input_plan,
    build_ffmpeg_mux_command,
    build_jobs,
    build_mkvmerge_command,
    calc_bitrate_mb,
    cropdetect_command,
    default_output,
    detect_family,
    effective_duration,
    encoder_option_catalog,
    estimate_audio_bitrate_kbps,
    estimate_subtitle_bitrate_kbps,
    extract_frames_command,
    input_args,
    job_from_dict,
    job_to_dict,
    normalize_output,
    pb_profile_parse,
    probe_duration,
    round_by,
    stream_language,
)
from .workers import (
    CropThread,
    DownloadThread,
    EncodeThread,
    HwDetectThread,
)
try:
    from .validation import preflight, PreflightIssue
    from . import validation as _validation
except ImportError:  # pragma: no cover - defensive for older validation.py
    from .validation import preflight
    _validation = None

    class PreflightIssue:
        def __init__(self, severity, code, message, fix=""):
            self.severity = severity
            self.code = code
            self.message = message
            self.fix = fix
from .wizard import QuickEncodeWizard
from .bluray import (BlurayOptions, bluray_input_options, bluray_root,
                     bluray_url, is_bluray_path, scan_bluray)

CHANNEL_CHOICES = [
    ("original", "original"),
    ("mono (1)", "1"),
    ("stereo (2)", "2"),
    ("5.1 (6)", "6"),
    ("7.1 (8)", "8"),
]

TRACK_LANGUAGE_CODES = [
    "", "und", "ita", "eng", "fra", "deu", "spa", "por", "jpn", "kor",
    "zho", "rus", "ara", "hin", "tur", "pol", "nld", "swe", "dan",
    "fin", "ell", "heb", "ces", "ron", "hun", "ukr", "bul", "hrv", "srp",
]
POST_ACTIONS = ["None", "Notify when done", "Open output folder", "Shut down"]
AVS_FILTERS = [
    ("FFVideoSource", 'src = FFVideoSource("{{INPUT}}")'),
    ("LWLibavVideoSource", 'src = LWLibavVideoSource("{{INPUT}}")'),
    ("QTGMC Fast", 'src = src.QTGMC(preset="Fast")'),
    ("Spline36 resize", "src = src.Spline36Resize(1280, 720)"),
    ("AssumeFPS 23.976", "src = src.AssumeFPS(24000, 1001)"),
    ("Trim frames", "src = src.Trim(0, 1000)"),
    ("Sharpen", "src = src.LimitedSharpenFaster()"),
    ("RemoveGrain", "src = src.RemoveGrain(mode=17)"),
    ("KNLMeansCL", "src = src.KNLMeansCL(d=1, a=2, s=4)"),
]
MEDIA_EXTENSIONS = {
    ".mp4", ".mkv", ".avi", ".mov", ".ts", ".mts", ".m2ts", ".vob", ".mpg",
    ".mpeg", ".wmv", ".flv", ".webm", ".ogm", ".m2v", ".m2t", ".vro",
    ".m4v", ".3gp", ".3g2", ".mka", ".mp3", ".flac", ".wav", ".aac",
    ".ogg", ".ac3", ".dts", ".avs",
}

_FALLBACK_CONTAINERS = [
    ("MP4", "mp4"), ("MKV", "mkv"), ("MOV", "mov"), ("AVI", "avi"),
    ("WebM", "webm"), ("MPEG-TS", "ts"),
]
_FALLBACK_HWACCEL_MODES = [
    ("Nessuna", ""), ("Auto", "auto"), ("NVIDIA CUDA/NVDEC", "cuda"),
    ("Intel QSV", "qsv"), ("VAAPI", "vaapi"), ("AMD AMF", "amf"),
    ("VideoToolbox", "videotoolbox"), ("DXVA2", "dxva2"),
]
_FALLBACK_DENOISE_PRESETS = [
    ("Off", "off"), ("Light", "light"), ("Medium", "medium"),
    ("Strong", "strong"),
]
_FALLBACK_QUALITY_METRICS = [
    ("None", ""), ("SSIM", "ssim"), ("PSNR", "psnr"), ("VMAF", "vmaf"),
]
_FALLBACK_DEVICE_PROFILES = {
    "Web / Streaming 1080p": {
        "family": "x264", "xpreset": "veryfast", "quality": 23,
        "mode": "Quality (CRF)", "container": "mp4", "width": 1920,
        "height": 1080, "hdr_mode": "SDR (tone map to BT.709)",
        "audio_codec": "AAC", "audio_bitrate": 160,
    },
    "Archivio HEVC 10-bit": {
        "family": "x265", "xpreset": "medium", "quality": 20,
        "mode": "Quality (CRF)", "container": "mkv",
        "hdr_mode": "Auto (match source)", "audio_codec": "Copy",
    },
    "Mobile 720p": {
        "family": "x264", "xpreset": "fast", "quality": 26,
        "mode": "Quality (CRF)", "container": "mp4", "width": 1280,
        "height": 720, "audio_codec": "AAC", "audio_bitrate": 128,
    },
    "AV1 WebM": {
        "family": "av1", "preset": "AV1 - 8", "quality": 30,
        "mode": "Quality (CRF)", "container": "webm",
        "audio_codec": "Opus", "audio_bitrate": 128,
    },
}


def _known_container_value(text):
    lowered = str(text or "").strip().lower()
    mapping = {
        "mp4": "mp4", "mkv": "mkv", "mov": "mov", "avi": "avi",
        "webm": "webm", "ts": "ts", "mpeg-ts": "ts", "mpegts": "ts",
        "mpegts (ts)": "ts", "m2ts": "ts",
    }
    return mapping.get(lowered, lowered)


def container_entries():
    raw = getattr(_config, "CONTAINERS", None) or _FALLBACK_CONTAINERS
    entries = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            key_s = str(key)
            val_s = "" if value is None else str(value)
            if _known_container_value(key_s) in ("mp4", "mkv", "mov", "avi",
                                                 "webm", "ts") and \
                    _known_container_value(val_s) not in ("mp4", "mkv", "mov",
                                                          "avi", "webm", "ts"):
                label, val = val_s, _known_container_value(key_s)
            else:
                label, val = key_s, _known_container_value(val_s or key_s)
            entries.append((label, val))
    else:
        for item in raw:
            if isinstance(item, str):
                label = item
                val = _known_container_value(item)
            elif isinstance(item, dict):
                label = str(item.get("label") or item.get("name") or
                            item.get("text") or item.get("value") or
                            item.get("id") or "")
                val = item.get("value", item.get("id", item.get("code",
                                                                   label)))
                val = _known_container_value(val or label)
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                label = str(item[0])
                val = _known_container_value(item[1] or item[0])
            elif isinstance(item, (tuple, list)) and len(item) == 1:
                label = str(item[0])
                val = _known_container_value(label)
            else:
                continue
            entries.append((label, val))
    if not entries:
        entries = list(_FALLBACK_CONTAINERS)
    seen = set()
    unique = []
    for label, val in entries:
        if val in seen:
            continue
        seen.add(val)
        unique.append((label, val))
    return unique


def _normalize_choice_entries(raw, fallback, kind=""):
    if not raw:
        raw = fallback
    entries = []
    if isinstance(raw, dict):
        for key, value in raw.items():
            if isinstance(value, dict):
                label = value.get("label") or value.get("name") or \
                    value.get("text") or key
                val = value.get("value", value.get("id", value.get("code", "")))
            else:
                label, val = key, value
            entries.append((str(label), "" if val is None else str(val)))
    else:
        for item in raw:
            if isinstance(item, str):
                label = item
                val = "" if item.lower() in ("none", "nessuna", "off", "") \
                    else item.lower()
                entries.append((label, val))
            elif isinstance(item, dict):
                label = item.get("label") or item.get("name") or \
                    item.get("text") or item.get("title") or \
                    item.get("value") or item.get("id") or ""
                val = item.get("value", item.get("id", item.get("code",
                                                                   item.get("key", ""))))
                entries.append((str(label), "" if val is None else str(val)))
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                label, val = item[0], item[1]
                entries.append((str(label), "" if val is None else str(val)))
            elif isinstance(item, (tuple, list)) and len(item) == 1:
                label = str(item[0])
                val = "" if label.lower() in ("none", "nessuna", "off") \
                    else label.lower()
                entries.append((label, val))
    if kind == "hwaccel":
        cleaned = []
        for label, val in entries:
            v = str(val or "").strip().lower()
            if v in ("none", "nessuna", "off", "disabled"):
                v = ""
            elif v in ("nvenc", "nvdec", "cuda/nvdec"):
                v = "cuda"
            cleaned.append((label, v))
        entries = cleaned
    elif kind == "metric":
        cleaned = []
        for label, val in entries:
            v = str(val or "").strip().lower()
            if v in ("none", "nessuna", "off", "disabled", ""):
                if str(label).strip().lower() in ("none", "nessuna", "off"):
                    v = ""
                elif not v:
                    v = ""
            cleaned.append((label, v))
        entries = cleaned
    elif kind == "denoise":
        cleaned = []
        for label, val in entries:
            v = str(val or "").strip().lower()
            if not v:
                lv = str(label).strip().lower()
                v = lv if lv in ("off", "light", "medium", "strong") else "off"
            cleaned.append((label, v))
        entries = cleaned
    if not entries:
        entries = list(fallback)
    return entries


def hwaccel_entries():
    return _normalize_choice_entries(
        getattr(_config, "HWACCEL_MODES", None), _FALLBACK_HWACCEL_MODES,
        kind="hwaccel")


def denoise_entries():
    return _normalize_choice_entries(
        getattr(_config, "DENOISE_PRESETS", None), _FALLBACK_DENOISE_PRESETS,
        kind="denoise")


def quality_metric_entries():
    return _normalize_choice_entries(
        getattr(_config, "QUALITY_METRICS", None), _FALLBACK_QUALITY_METRICS,
        kind="metric")


def device_profile_entries():
    raw = getattr(_config, "DEVICE_PROFILES", None)
    entries = [("Personalizzato", {})]
    if isinstance(raw, dict):
        iterable = list(raw.items())
    elif isinstance(raw, (list, tuple)):
        iterable = []
        for item in raw:
            if isinstance(item, (tuple, list)) and len(item) >= 2:
                iterable.append((item[0], item[1]))
            elif isinstance(item, dict):
                name = item.get("name") or item.get("label") or \
                    item.get("title") or item.get("id") or ""
                settings = item.get("settings") or item.get("options") or {
                    k: v for k, v in item.items()
                    if k not in ("name", "label", "title", "id")}
                iterable.append((name, settings))
    else:
        iterable = list(_FALLBACK_DEVICE_PROFILES.items())
    if not iterable:
        iterable = list(_FALLBACK_DEVICE_PROFILES.items())
    for name, settings in iterable:
        name_s = str(name or "").strip()
        if not name_s or name_s.lower() in ("personalizzato", "custom"):
            continue
        if isinstance(settings, dict):
            entries.append((name_s, dict(settings)))
        else:
            entries.append((name_s, {}))
    return entries


# --------------------------------------------------------------------------- #
# Quality / adaptive CRF fallbacks (contracts may arrive from core.py)
# --------------------------------------------------------------------------- #
def _fallback_build_quality_measure_command(
        ffmpeg, reference, distorted, metrics=("ssim", "psnr", "vmaf"),
        log_path=None, **kwargs):
    metric_list = [str(m).strip().lower() for m in (metrics or ())
                   if str(m).strip()]
    cmd = [str(ffmpeg or "ffmpeg"), "-hide_banner", "-nostdin", "-y",
           "-i", str(distorted), "-i", str(reference)]
    filters = []
    for metric in metric_list:
        if metric == "ssim":
            filters.append("[0:v][1:v]ssim")
        elif metric == "psnr":
            filters.append("[0:v][1:v]psnr")
        elif metric in ("vmaf", "libvmaf"):
            filt = "[0:v][1:v]libvmaf"
            if log_path:
                filt += f":log_path={log_path}:log_fmt=json"
            filters.append(filt)
    if filters:
        cmd += ["-lavfi", ";".join(filters)]
    cmd += ["-f", "null", "-"]
    return cmd


def _fallback_parse_quality_metrics(raw):
    text = str(raw or "")
    result = {}
    try:
        data = json.loads(text.strip())
        if isinstance(data, dict):
            for key, value in data.items():
                lk = str(key).lower()
                if lk in ("ssim", "psnr", "vmaf"):
                    try:
                        result[lk] = float(value)
                    except (TypeError, ValueError):
                        pass
            if result:
                return result
    except (ValueError, TypeError):
        pass
    patterns = {
        "ssim": (r"SSIM[^\n]*?All:\s*([0-9]+(?:\.[0-9]+)?)",
                 r"SSIM[^0-9]*([0-9]+(?:\.[0-9]+)?)"),
        "psnr": (r"PSNR[^\n]*?average:\s*([0-9]+(?:\.[0-9]+)?)",
                 r"PSNR[^0-9]*([0-9]+(?:\.[0-9]+)?)"),
        "vmaf": (r"VMAF[^\n]*?score[:\s]+([0-9]+(?:\.[0-9]+)?)",
                 r'"vmaf"\s*:\s*([0-9]+(?:\.[0-9]+)?)',
                 r"VMAF[^0-9]*([0-9]+(?:\.[0-9]+)?)"),
    }
    for key, regexes in patterns.items():
        for pattern in regexes:
            match = re.search(pattern, text, re.I)
            if match:
                try:
                    result[key] = float(match.group(1))
                except (TypeError, ValueError):
                    pass
                break
    return result


def _fallback_adaptive_crf_bounds(family):
    fam = str(family or "").lower()
    if fam in ("vp9", "av1"):
        return (0, 63)
    if fam in ("x264", "x265", "x266"):
        return (0, 51)
    return (2, 31)


def _fallback_next_adaptive_crf(low, high):
    low = int(low)
    high = int(high)
    if high < low:
        return low
    return (low + high) // 2


def _fallback_choose_adaptive_crf(samples, target, family):
    if not samples:
        return None
    try:
        target_v = float(target)
    except (TypeError, ValueError):
        target_v = 95.0
    valid = [(crf, vmaf) for crf, vmaf in samples.items()
             if float(vmaf) >= target_v]
    if valid:
        return max(valid, key=lambda item: int(item[0]))[0]
    best = max(samples.items(), key=lambda item: float(item[1]))
    return best[0]


def _fallback_build_adaptive_crf_probe_command(
        ffmpeg, input_path, crf, family, preset, sample_duration=4.0,
        trim_start="", extra_input_args=None, output_path=None, hwaccel=""):
    fam = str(family or "x264").lower()
    encoder = CODECS.get(fam, "libx264")
    if isinstance(preset, dict):
        preset_name = (preset.get("xpreset") or preset.get("preset") or
                       "medium")
    else:
        preset_name = str(preset or "medium")
    cmd = [str(ffmpeg or "ffmpeg"), "-hide_banner", "-nostdin", "-y"]
    if trim_start:
        cmd += ["-ss", str(trim_start)]
    if extra_input_args:
        cmd += [str(a) for a in extra_input_args]
    else:
        cmd += ["-i", str(input_path)]
    cmd += ["-t", str(sample_duration)]
    cmd += ["-c:v", str(encoder)]
    if fam in ("x264", "x265") and preset_name:
        cmd += ["-preset", str(preset_name)]
    cmd += ["-crf", str(int(crf))]
    cmd += ["-an", "-sn"]
    cmd += [str(output_path or os.path.join(
        tempfile.gettempdir(), f"autoffmpeg_probe_{int(crf)}.mkv"))]
    return cmd


def build_quality_measure_command(*args, **kwargs):
    fn = getattr(_core, "build_quality_measure_command", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_build_quality_measure_command(*args, **kwargs)


def parse_quality_metrics(*args, **kwargs):
    fn = getattr(_core, "parse_quality_metrics", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_parse_quality_metrics(*args, **kwargs)


def adaptive_crf_bounds(*args, **kwargs):
    fn = getattr(_core, "adaptive_crf_bounds", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_adaptive_crf_bounds(*args, **kwargs)


def next_adaptive_crf(*args, **kwargs):
    fn = getattr(_core, "next_adaptive_crf", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_next_adaptive_crf(*args, **kwargs)


def choose_adaptive_crf(*args, **kwargs):
    fn = getattr(_core, "choose_adaptive_crf", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_choose_adaptive_crf(*args, **kwargs)


def build_adaptive_crf_probe_command(*args, **kwargs):
    fn = getattr(_core, "build_adaptive_crf_probe_command", None)
    if callable(fn):
        return fn(*args, **kwargs)
    return _fallback_build_adaptive_crf_probe_command(*args, **kwargs)

MODE_DISPLAY_TO_ID = {
    "quality (crf)": "crf",
    "1-pass bitrate": "bitrate1",
    "2-pass bitrate": "bitrate2",
    "copy video": "copy",
    "remux (copy all)": "remux",
    "audio only": "audio",
    "crf": "crf",
    "bitrate1": "bitrate1",
    "bitrate2": "bitrate2",
    "copy": "copy",
    "remux": "remux",
    "audio": "audio",
}


def mode_id(value):
    """Return a stable identifier for a mode combo/row/display string."""
    if value is None:
        return ""
    if hasattr(value, "currentData"):
        try:
            data = value.currentData()
            if data in ("crf", "bitrate1", "bitrate2", "copy", "remux", "audio"):
                return data
        except Exception:
            pass
        try:
            value = value.currentText()
        except Exception:
            value = str(value)
    if isinstance(value, dict):
        value = value.get("mode") or value.get("mode_id") or ""
    text = str(value).strip().lower()
    return MODE_DISPLAY_TO_ID.get(text, text)


def mode_is(row, mode):
    """True if *row* (combo/display text/dict) represents *mode*."""
    if isinstance(mode, (tuple, list, set)):
        target = {mode_id(m) for m in mode}
    else:
        target = {mode_id(mode)}
    return mode_id(row) in target


def monospace_font():
    """Return the platform fixed-width font without hard-coding a family."""
    font = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
    if font.pointSizeF() <= 0:
        font.setPointSize(9)
    return font


def format_command(argv):
    """Quote an argv list for display/logging without shell injection."""
    if not argv:
        return ""
    if os.name == "nt":
        return subprocess.list2cmdline([str(a) for a in argv])
    return shlex.join([str(a) for a in argv])


def atomic_write_text(path, content):
    """Atomically write UTF-8 text using QSaveFile with a safe fallback."""
    path = str(path)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    data = content.encode("utf-8") if isinstance(content, str) else content
    save_file = QSaveFile(path)
    if save_file.open(QIODevice.OpenModeFlag.WriteOnly):
        save_file.write(data)
        if save_file.commit():
            return True
    tmp_path = None
    try:
        fd, tmp_path = tempfile.mkstemp(
            prefix=".autoffmpeg-", dir=parent or ".")
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            try:
                os.fsync(handle.fileno())
            except OSError:
                pass
        os.replace(tmp_path, path)
        tmp_path = None
        return True
    except OSError:
        return False
    finally:
        if tmp_path:
            try:
                os.remove(tmp_path)
            except OSError:
                pass


def parse_time_value(text):
    """Parse HH:MM:SS(.ms), MM:SS or seconds. Returns (ok, seconds|None)."""
    raw = str(text or "").strip()
    if not raw:
        return True, None
    if re.fullmatch(r"[+-]?\d+(?:\.\d+)?", raw):
        value = float(raw)
        return (value >= 0), (value if value >= 0 else None)
    parts = raw.split(":")
    if len(parts) in (2, 3):
        try:
            nums = [float(p) for p in parts]
        except ValueError:
            return False, None
        if any(n < 0 for n in nums):
            return False, None
        if len(parts) == 2:
            return True, nums[0] * 60 + nums[1]
        return True, nums[0] * 3600 + nums[1] * 60 + nums[2]
    return False, None


def format_duration(seconds):
    try:
        total = max(0, int(round(float(seconds or 0))))
    except (TypeError, ValueError):
        return "00:00"
    if total >= 3600:
        return f"{total // 3600:d}:{(total % 3600) // 60:02d}:{total % 60:02d}"
    return f"{total // 60:02d}:{total % 60:02d}"


def _norm_path(path):
    try:
        return os.path.realpath(os.path.abspath(str(path))).replace("\\", "/").lower()
    except Exception:
        return str(path or "").replace("\\", "/").lower()


def same_file_path(first, second):
    if not first or not second:
        return False
    try:
        if os.path.exists(first) and os.path.exists(second):
            if os.path.samefile(first, second):
                return True
    except OSError:
        pass
    return _norm_path(first) == _norm_path(second)


def _job_output_path(job):
    final_output = str(getattr(job, "final_output", "") or "")
    if final_output:
        return final_output
    cmd = list(getattr(job, "cmd", []) or [])
    if not cmd and getattr(job, "pipeline", None):
        cmd = list(job.pipeline[-1] or [])
    if not cmd:
        return ""
    for index, token in enumerate(cmd):
        if token in ("-o", "--output") and index + 1 < len(cmd):
            value = str(cmd[index + 1])
            if value in (os.devnull, "/dev/null", "NUL", "-"):
                continue
            return value
    last = str(cmd[-1])
    if not last or last == "-" or last.startswith("-"):
        return ""
    if last in (os.devnull, "/dev/null", "NUL"):
        return ""
    if re.match(r"^[a-zA-Z]+://", last):
        return ""
    return last


def _job_input_paths(job):
    paths = []
    cmd = list(getattr(job, "cmd", []) or [])
    for index, token in enumerate(cmd):
        if token in ("-i", "-input") and index + 1 < len(cmd):
            paths.append(str(cmd[index + 1]))
    if getattr(job, "pipeline", None):
        first = list(job.pipeline[0] or [])
        for index, token in enumerate(first):
            if token in ("-i", "-input") and index + 1 < len(first):
                paths.append(str(first[index + 1]))
    return paths


def _ci_get(mapping, key, default=None):
    if not isinstance(mapping, dict):
        return default
    if key in mapping:
        return mapping[key]
    lowered = str(key).lower()
    for k, v in mapping.items():
        if str(k).lower() == lowered:
            return v
    return default


def _set_probe_attr(probe, name, value):
    if value is None or value == "":
        return False
    fields = getattr(probe, "__dataclass_fields__", {}) or {}
    if name in fields or hasattr(probe, name):
        try:
            setattr(probe, name, value)
            return True
        except Exception:
            return False
    return False


def _is_attached_pic(stream):
    disposition = stream.get("disposition", {}) or {}
    try:
        if int(_ci_get(disposition, "attached_pic", 0) or 0):
            return True
    except (TypeError, ValueError):
        pass
    tags = stream.get("tags", {}) or {}
    lowered = {str(k).lower(): v for k, v in tags.items()}
    if str(lowered.get("cover", "")).lower() in ("1", "true", "yes"):
        return True
    if "attached_pic" in lowered:
        return True
    return False


def parse_probe_data(data):
    """Convert ffprobe JSON into ProbeInfo including HDR/colour metadata."""
    probe = ProbeInfo()
    if not isinstance(data, dict):
        return probe
    probe.duration = probe_duration(data)
    streams = data.get("streams", []) or []
    main_video = None
    for stream in streams:
        if stream.get("codec_type") != "video":
            continue
        if _is_attached_pic(stream):
            continue
        main_video = stream
        break
    if main_video is not None:
        s = main_video
        probe.has_video = True
        try:
            probe.vwidth = int(s.get("width", 0) or 0)
            probe.vheight = int(s.get("height", 0) or 0)
        except (TypeError, ValueError):
            probe.vwidth = probe.vheight = 0
        rfr = s.get("r_frame_rate") or s.get("avg_frame_rate") or ""
        try:
            num, den = map(int, str(rfr).split("/"))
            probe.framerate = num / den if den else 0.0
        except (ValueError, ZeroDivisionError):
            try:
                probe.framerate = float(rfr)
            except (TypeError, ValueError):
                probe.framerate = 0.0
        tags = {str(k).lower(): v for k, v in (s.get("tags", {}) or {}).items()}
        side_data = s.get("side_data_list", []) or []
        dv_profile = None
        source_dv = False
        hdr10plus = False
        master_display = ""
        max_cll = ""
        max_fall = ""
        rotation = 0
        for sd in side_data:
            if not isinstance(sd, dict):
                continue
            sd_type = str(_ci_get(sd, "side_data_type", "") or "").lower()
            if "dovi" in sd_type or "dolby vision" in sd_type:
                source_dv = True
                try:
                    dv_profile = int(_ci_get(sd, "dv_profile", 0) or 0) or None
                except (TypeError, ValueError):
                    dv_profile = None
            if ("hdr10+" in sd_type or "hdr10 plus" in sd_type or
                    "dynamic metadata" in sd_type or "itu-t t.35" in sd_type):
                hdr10plus = True
            if "mastering display" in sd_type:
                md = _ci_get(sd, "master_display") or _ci_get(sd, "raw")
                if not md:
                    try:
                        rx = _ci_get(sd, "red_x")
                        ry = _ci_get(sd, "red_y")
                        gx = _ci_get(sd, "green_x")
                        gy = _ci_get(sd, "green_y")
                        bx = _ci_get(sd, "blue_x")
                        by = _ci_get(sd, "blue_y")
                        wx = _ci_get(sd, "white_point_x")
                        wy = _ci_get(sd, "white_point_y")
                        lum = _ci_get(sd, "max_luminance")
                        min_lum = _ci_get(sd, "min_luminance")
                        if None not in (rx, ry, gx, gy, bx, by, wx, wy,
                                        lum, min_lum):
                            md = (f"G({int(gx)},{int(gy)})"
                                  f"B({int(bx)},{int(by)})"
                                  f"R({int(rx)},{int(ry)})"
                                  f"WP({int(wx)},{int(wy)})"
                                  f"L({int(lum)},{int(min_lum)})")
                    except (TypeError, ValueError):
                        md = ""
                if md:
                    master_display = str(md)
            if ("hdr10+" in sd_type or "hdr10 plus" in sd_type or
                    "dynamic metadata" in sd_type or "itu-t t.35" in sd_type or
                    "hdr10plus" in str(sd).lower()):
                hdr10plus = True
            if "content light" in sd_type:
                mcll = _ci_get(sd, "max_content") or _ci_get(sd, "max_cll")
                mfall = _ci_get(sd, "max_average") or _ci_get(sd, "max_fall")
                if mcll is not None:
                    max_cll = str(mcll)
                if mfall is not None:
                    max_fall = str(mfall)
            if "display matrix" in sd_type:
                try:
                    rotation = int(round(float(_ci_get(sd, "rotation", 0) or 0)))
                except (TypeError, ValueError):
                    pass
        codec_tag = str(s.get("codec_tag_string", "") or "").lower()
        if any("hdr10plus" in str(k).lower() or "hdr10+" in str(k).lower()
               for k in tags):
            hdr10plus = True
        if not source_dv:
            if codec_tag in ("dvhe", "dvh1", "dva1", "dvav") or codec_tag.startswith("dv"):
                source_dv = True
            for key, value in tags.items():
                if key in ("dv_profile", "dv_level", "dovi_configuration_record",
                           "dovi_configuration_record_version") or key.startswith("dv_"):
                    source_dv = True
                    if key == "dv_profile":
                        try:
                            dv_profile = int(str(value).strip() or 0) or None
                        except (TypeError, ValueError):
                            pass
                    break
        if not source_dv:
            # Some muxers expose DOVI config as a binary side-data key.
            for sd in side_data:
                if not isinstance(sd, dict):
                    continue
                if any("dovi" in str(k).lower() for k in sd.keys()):
                    source_dv = True
                    try:
                        dv_profile = int(_ci_get(sd, "dv_profile", 0) or 0) or None
                    except (TypeError, ValueError):
                        pass
                    break
        probe.source_dv = source_dv
        probe.dv_profile = dv_profile
        trc = s.get("color_transfer")
        if trc in ("smpte2084", "arib-std-b67"):
            probe.source_hdr_info = (
                s.get("color_primaries") or "bt2020", trc,
                s.get("color_space") or "bt2020nc")
        elif probe.source_dv and probe.dv_profile == 5:
            probe.source_hdr_info = ("bt2020", "smpte2084", "bt2020nc")
        if hdr10plus:
            _set_probe_attr(probe, "hdr10plus", True)
        master_display = master_display or str(tags.get("master_display", "") or "")
        max_cll = max_cll or str(tags.get("max_cll", "") or tags.get("max_content", "") or "")
        max_fall = max_fall or str(tags.get("max_fall", "") or tags.get("max_average", "") or "")
        _set_probe_attr(probe, "master_display", master_display)
        _set_probe_attr(probe, "max_cll", max_cll)
        _set_probe_attr(probe, "max_fall", max_fall)
        _set_probe_attr(probe, "pix_fmt", s.get("pix_fmt") or "")
        _set_probe_attr(probe, "color_range", s.get("color_range") or "")
        _set_probe_attr(probe, "chroma_location", s.get("chroma_location") or "")
        _set_probe_attr(probe, "color_primaries", s.get("color_primaries") or "")
        _set_probe_attr(probe, "color_trc", trc or "")
        _set_probe_attr(probe, "colorspace", s.get("color_space") or "")
        if not rotation:
            try:
                rotation = int(round(float(tags.get("rotate", 0) or 0)))
            except (TypeError, ValueError):
                rotation = 0
        _set_probe_attr(probe, "rotation", rotation % 360 if rotation else 0)
        _set_probe_attr(probe, "field_order", s.get("field_order") or "")
    probe.audio_tracks = [s for s in streams if s.get("codec_type") == "audio"]
    probe.subtitle_tracks = [s for s in streams if s.get("codec_type") == "subtitle"]
    attachments = []
    for s in streams:
        if s.get("codec_type") == "attachment" or (
                s.get("codec_type") == "video" and _is_attached_pic(s)):
            attachments.append(s)
    if hasattr(probe, "attachments"):
        try:
            probe.attachments = attachments
        except Exception:
            pass
    return probe


def _terminate_process(proc):
    if proc is None:
        return
    try:
        if proc.poll() is None:
            proc.terminate()
            try:
                proc.wait(timeout=1.5)
            except subprocess.TimeoutExpired:
                proc.kill()
                try:
                    proc.wait(timeout=1.0)
                except subprocess.TimeoutExpired:
                    pass
    except OSError:
        pass
    for stream in (getattr(proc, "stdout", None), getattr(proc, "stderr", None)):
        if stream is not None:
            try:
                stream.close()
            except (OSError, ValueError):
                pass


def _run_capture_cancellable(cmd, timeout=60, cancel_check=None, env=None):
    """Run a command without blocking cancellation; returns (code,out,err,timeout,cancel)."""
    full_env = os.environ.copy()
    full_env["LC_ALL"] = "C"
    if env:
        full_env.update(env)
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, env=full_env)
    except OSError as exc:
        return -1, "", str(exc), False, False
    out_chunks = []
    err_chunks = []

    def drain(stream, target):
        try:
            while True:
                chunk = stream.read(4096)
                if not chunk:
                    break
                target.append(chunk)
        except (OSError, ValueError):
            pass
        finally:
            try:
                stream.close()
            except (OSError, ValueError):
                pass

    t_out = threading.Thread(target=drain, args=(proc.stdout, out_chunks),
                             daemon=True)
    t_err = threading.Thread(target=drain, args=(proc.stderr, err_chunks),
                             daemon=True)
    t_out.start()
    t_err.start()
    deadline = time.monotonic() + max(0.01, float(timeout))
    timed_out = False
    cancelled = False
    while proc.poll() is None:
        if cancel_check and cancel_check():
            cancelled = True
            _terminate_process(proc)
            break
        if time.monotonic() >= deadline:
            timed_out = True
            _terminate_process(proc)
            break
        time.sleep(0.05)
    if proc.poll() is None:
        _terminate_process(proc)
    t_out.join(timeout=1.0)
    t_err.join(timeout=1.0)
    out = b"".join(out_chunks).decode("utf-8", errors="replace")
    err = b"".join(err_chunks).decode("utf-8", errors="replace")
    code = proc.returncode if proc.returncode is not None else -1
    return code, out, err, timed_out, cancelled


def _probe_json_sync(ffprobe, probe_args, timeout=60, cancel_check=None):
    cmd = [ffprobe, "-v", "quiet", "-print_format", "json",
           "-show_format", "-show_streams"] + list(probe_args or [])
    code, out, err, timed_out, cancelled = _run_capture_cancellable(
        cmd, timeout=timeout, cancel_check=cancel_check)
    if cancelled:
        return None, "cancelled"
    if timed_out:
        return None, "ffprobe timed out"
    if code != 0 or not out.strip():
        return None, f"ffprobe returned {code}: {(err or '').strip()[:300]}"
    try:
        return json.loads(out), ""
    except json.JSONDecodeError as exc:
        return None, f"could not parse ffprobe output: {exc}"


def _stream_packet_stats(ffprobe, selector, input_args, tracks,
                         timeout=60, cancel_check=None):
    """Stream ffprobe packet CSV and accumulate packet sizes per stream."""
    if not tracks:
        return
    cmd = [ffprobe, "-v", "error", "-select_streams", selector,
           "-show_entries", "packet=stream_index,size", "-of", "csv=p=0"]
    cmd += list(input_args or [])
    env = os.environ.copy()
    env["LC_ALL"] = "C"
    try:
        proc = subprocess.Popen(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, text=True, encoding="utf-8",
            errors="replace", env=env)
    except OSError:
        return
    stats = {}
    deadline = time.monotonic() + max(0.01, float(timeout))
    try:
        for line in proc.stdout:
            if cancel_check and cancel_check():
                _terminate_process(proc)
                return
            if time.monotonic() >= deadline:
                _terminate_process(proc)
                break
            parts = line.strip().split(",")
            if len(parts) < 2:
                continue
            try:
                index = int(parts[0])
                size = float(parts[1] or 0)
            except (TypeError, ValueError):
                continue
            stats[index] = stats.get(index, 0.0) + max(0.0, size)
        try:
            proc.wait(timeout=1.0)
        except subprocess.TimeoutExpired:
            _terminate_process(proc)
    finally:
        try:
            if proc.stdout:
                proc.stdout.close()
        except (OSError, ValueError):
            pass
    for stream in tracks:
        entry = stats.get(stream.get("index"))
        if entry is not None:
            stream["_packet_size"] = entry


def quick_duration(ffprobe, path):
    try:
        args = [path]
        if Path(path).suffix.lower() == ".avs":
            args = ["-f", "avisynth", path]
        data, _error = _probe_json_sync(ffprobe, args, timeout=30)
        return probe_duration(data) if data else 0.0
    except Exception:
        return 0.0


def quick_track_language(ffprobe, path, kind):
    """Read the first matching audio/subtitle language tag for muxing."""
    codec_type = "subtitle" if kind == "subtitle" else kind
    try:
        data, _error = _probe_json_sync(ffprobe, [path], timeout=10)
        if not data:
            return ""
        for stream in data.get("streams", []):
            if stream.get("codec_type") == codec_type:
                language = stream_language(stream)
                if language:
                    return language
    except (OSError, subprocess.TimeoutExpired, ValueError, TypeError):
        pass
    return ""


class ProbeWorker(QThread):
    """Run ffprobe off the GUI thread with cancellation and generation token."""
    succeeded = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, ffprobe, probe_args, token=0, parent=None):
        super().__init__(parent)
        self.ffprobe = ffprobe
        self.probe_args = list(probe_args or [])
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        data, error = _probe_json_sync(
            self.ffprobe, self.probe_args, timeout=60,
            cancel_check=lambda: self._cancel)
        if self._cancel:
            return
        if data is None:
            self.failed.emit(error)
        else:
            self.succeeded.emit(data)


class BlurayScanWorker(QThread):
    done = pyqtSignal(object)

    def __init__(self, path, token=0, parent=None):
        super().__init__(parent)
        self.path = path
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            result = scan_bluray(self.path)
        except Exception as exc:
            result = {"ok": False, "error": str(exc), "raw": "", "titles": []}
        if not self._cancel:
            self.done.emit(result)


class VersionWorker(QThread):
    done = pyqtSignal(str)

    def __init__(self, ffmpeg, parent=None):
        super().__init__(parent)
        self.ffmpeg = ffmpeg

    def run(self):
        first = ""
        try:
            code, out, _err, _to, _cancel = _run_capture_cancellable(
                [self.ffmpeg, "-version"], timeout=10)
            if code == 0:
                lines = [line for line in out.splitlines() if line.strip()]
                first = lines[0] if lines else ""
        except Exception:
            first = ""
        self.done.emit(first)


class FolderScanWorker(QThread):
    """Probe each media file and build per-file jobs in the background."""
    log_line = pyqtSignal(str)
    progress = pyqtSignal(int, int, str)
    done = pyqtSignal(object)
    failed = pyqtSignal(str)

    def __init__(self, ffprobe, files, base_options, binaries,
                 available_encoders, token=0, parent=None):
        super().__init__(parent)
        self.ffprobe = ffprobe
        self.files = list(files)
        self.base_options = base_options
        self.binaries = binaries
        self.available_encoders = set(available_encoders or set())
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        all_jobs = []
        total = len(self.files)
        try:
            for index, path in enumerate(self.files):
                if self._cancel:
                    break
                self.progress.emit(index, total, path)
                args = [path]
                if Path(path).suffix.lower() == ".avs":
                    args = ["-f", "avisynth", path]
                data, error = _probe_json_sync(
                    self.ffprobe, args, timeout=30,
                    cancel_check=lambda: self._cancel)
                if self._cancel:
                    break
                if data:
                    probe = parse_probe_data(data)
                else:
                    probe = ProbeInfo()
                    self.log_line.emit(
                        f"[warning] could not probe {Path(path).name}: {error}")
                options = copy.deepcopy(self.base_options)
                options.inputfile = path
                options.output_base = ""
                options.outputfile = ""
                options.batch = True
                options.nomux = False
                options.bluray = BlurayOptions(enabled=False)
                logs = []
                jobs = build_jobs(options, probe, self.binaries,
                                  self.available_encoders, logs.append)
                for line in logs:
                    self.log_line.emit(line)
                for job in jobs:
                    item = job_to_dict(job)
                    item["_state"] = "pending"
                    item["_source"] = path
                    item["_output"] = _job_output_path(job)
                    if getattr(job, "final_output", ""):
                        item["final_output"] = job.final_output
                    all_jobs.append(item)
            if not self._cancel:
                self.done.emit(all_jobs)
        except Exception as exc:  # pragma: no cover - defensive
            if not self._cancel:
                self.failed.emit(str(exc))


class BitrateWorker(QThread):
    done = pyqtSignal(object)

    def __init__(self, ffprobe, probe_input, options, audio_tracks,
                 subtitle_tracks, duration, mb, token=0, parent=None):
        super().__init__(parent)
        self.ffprobe = ffprobe
        self.probe_input = list(probe_input)
        self.options = options
        self.audio_tracks = [dict(t) for t in audio_tracks]
        self.subtitle_tracks = [dict(t) for t in subtitle_tracks]
        self.duration = duration
        self.mb = mb
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            if self._cancel:
                return
            audio_copy = any(r.enabled and r.codec == "Copy"
                             for r in self.options.audio)
            sub_copy = any(s.enabled and not s.burn for s in self.options.subs)
            if audio_copy:
                _stream_packet_stats(
                    self.ffprobe, "a", self.probe_input,
                    self.audio_tracks, timeout=60,
                    cancel_check=lambda: self._cancel)
            if self._cancel:
                return
            if sub_copy:
                _stream_packet_stats(
                    self.ffprobe, "s", self.probe_input,
                    self.subtitle_tracks, timeout=60,
                    cancel_check=lambda: self._cancel)
            if self._cancel:
                return
            audio = estimate_audio_bitrate_kbps(
                self.options.audio, self.audio_tracks, self.duration)
            subtitles = estimate_subtitle_bitrate_kbps(
                self.options.subs, self.subtitle_tracks, self.duration)
            non_video = audio + subtitles
            video_kbps = calc_bitrate_mb(self.mb, self.duration, non_video)
            target_kbps = self.mb * 8192 / self.duration if self.duration > 0 else 0
            self.done.emit({
                "token": self.token, "mb": self.mb,
                "duration": self.duration, "audio": audio,
                "subtitles": subtitles, "video": video_kbps,
                "target": target_kbps,
            })
        except Exception as exc:  # pragma: no cover - defensive
            self.done.emit({"token": self.token, "error": str(exc)})


class ShotsWorker(QThread):
    done = pyqtSignal(int, str, str)

    def __init__(self, cmd, outdir, timeout=120, parent=None):
        super().__init__(parent)
        self.cmd = list(cmd)
        self.outdir = outdir
        self.timeout = timeout
        self._cancel = False
        self._proc = None
        self._lock = threading.Lock()

    def cancel(self):
        self._cancel = True
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def run(self):
        code = -1
        error = ""
        try:
            proc = subprocess.Popen(
                self.cmd, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE)
            with self._lock:
                self._proc = proc
            deadline = time.monotonic() + max(0.01, float(self.timeout))
            while proc.poll() is None:
                if self._cancel:
                    _terminate_process(proc)
                    error = "cancelled"
                    break
                if time.monotonic() >= deadline:
                    _terminate_process(proc)
                    error = "timed out"
                    break
                time.sleep(0.05)
            if proc.poll() is None:
                _terminate_process(proc)
            code = proc.returncode if proc.returncode is not None else -1
            if code != 0 and not error:
                try:
                    err = proc.stderr.read().decode("utf-8", errors="replace")
                except Exception:
                    err = ""
                error = (err or f"exit code {code}").strip()[:300]
            for stream in (proc.stdout, proc.stderr):
                try:
                    if stream:
                        stream.close()
                except (OSError, ValueError):
                    pass
        except Exception as exc:
            error = str(exc)
            code = -1
        finally:
            with self._lock:
                self._proc = None
        if not self._cancel:
            self.done.emit(code, self.outdir, error)


def _run_worker_subprocess(cmd, timeout, cancel_check=None):
    """Run a worker command; honor a patched subprocess.run in tests."""
    run_func = subprocess.run
    if getattr(run_func, "__module__", "subprocess") != "subprocess":
        try:
            try:
                result = run_func(cmd, capture_output=True, text=True,
                                  errors="replace", timeout=timeout)
            except TypeError:
                result = run_func(cmd, capture_output=True, text=True,
                                  timeout=timeout)
            return (getattr(result, "returncode", 0) or 0,
                    getattr(result, "stdout", "") or "",
                    getattr(result, "stderr", "") or "",
                    False, False)
        except subprocess.TimeoutExpired as exc:
            return (-1, getattr(exc, "stdout", "") or "",
                    getattr(exc, "stderr", "") or "", True, False)
        except Exception as exc:
            return -1, "", str(exc), False, False
    return _run_capture_cancellable(
        cmd, timeout=timeout, cancel_check=cancel_check)


def _metric_value(metrics, name):
    if not isinstance(metrics, dict):
        return None
    target = str(name).lower()
    for key, value in metrics.items():
        if str(key).lower() == target:
            try:
                return float(value)
            except (TypeError, ValueError):
                if isinstance(value, dict):
                    for sub in ("mean", "average", "score", "value"):
                        if sub in value:
                            try:
                                return float(value[sub])
                            except (TypeError, ValueError):
                                pass
                return None
    return None


class QualityWorker(QThread):
    """Measure SSIM/PSNR/VMAF between reference and distorted output."""
    result = pyqtSignal(object)
    error = pyqtSignal(str)
    log_line = pyqtSignal(str)

    def __init__(self, ffmpeg, reference, distorted, metrics,
                 timeout=900, token=0, parent=None):
        super().__init__(parent)
        self.ffmpeg = ffmpeg
        self.reference = str(reference or "")
        self.distorted = str(distorted or "")
        self.metrics = list(metrics or [])
        self.timeout = timeout
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        log_path = ""
        fd = None
        try:
            fd, log_path = tempfile.mkstemp(
                prefix="autoffmpeg_quality_", suffix=".log")
            os.close(fd)
            fd = None
        except OSError:
            log_path = ""
        try:
            try:
                cmd = build_quality_measure_command(
                    self.ffmpeg, self.reference, self.distorted,
                    metrics=self.metrics, log_path=log_path or None,
                    auto_scale=True)
            except TypeError:
                try:
                    cmd = build_quality_measure_command(
                        self.ffmpeg, self.reference, self.distorted,
                        metrics=self.metrics, log_path=log_path or None)
                except TypeError:
                    cmd = build_quality_measure_command(
                        self.ffmpeg, self.reference, self.distorted,
                        self.metrics)
            cmd = [str(part) for part in (cmd or [])]
            if cmd and "-nostdin" not in cmd:
                cmd.insert(1, "-nostdin")
            if not cmd:
                self.error.emit("Comando di misura qualità non disponibile")
                return
            code, out, err, timed_out, cancelled = _run_worker_subprocess(
                cmd, timeout=self.timeout,
                cancel_check=lambda: self._cancel)
            if cancelled or self._cancel:
                self.error.emit("cancelled")
                return
            if timed_out:
                self.error.emit("Misura qualità: timeout")
                return
            raw = (out or "") + "\n" + (err or "")
            if log_path and os.path.exists(log_path):
                try:
                    with open(log_path, encoding="utf-8",
                              errors="replace") as fh:
                        raw += "\n" + fh.read()
                except OSError:
                    pass
            if code != 0:
                tail = (err or out or "").strip()[-500:]
                self.log_line.emit(tail)
                self.error.emit(
                    f"Misura qualità fallita (exit {code})"
                    + (f": {tail}" if tail else ""))
                return
            try:
                parsed = parse_quality_metrics(raw)
            except Exception as exc:
                self.error.emit(f"Parsing qualità fallito: {exc}")
                return
            if not isinstance(parsed, dict):
                parsed = {}
            self.log_line.emit(
                "[quality] " + ", ".join(
                    f"{k.upper()}: {v}" for k, v in parsed.items()))
            self.result.emit(parsed)
        except Exception as exc:  # pragma: no cover - defensive
            self.error.emit(str(exc))
        finally:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
            if log_path:
                try:
                    if os.path.exists(log_path):
                        os.remove(log_path)
                except OSError:
                    pass


class AdaptiveCrfWorker(QThread):
    """Binary search for the CRF matching a VMAF target on short samples."""
    result = pyqtSignal(object)
    error = pyqtSignal(str)
    log_line = pyqtSignal(str)

    def __init__(self, ffmpeg, input_path, family, preset, target,
                 trim_start="", hwaccel="", max_iterations=5,
                 sample_duration=4.0, token=0, parent=None):
        super().__init__(parent)
        self.ffmpeg = ffmpeg
        self.input_path = str(input_path or "")
        self.family = str(family or "x264")
        self.preset = preset if isinstance(preset, dict) else {}
        self.target = float(target or 95.0)
        self.trim_start = str(trim_start or "")
        self.hwaccel = str(hwaccel or "")
        self.max_iterations = max(1, int(max_iterations))
        self.sample_duration = float(sample_duration)
        self.token = token
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def _run_quality(self, probe_path):
        log_path = ""
        try:
            fd, log_path = tempfile.mkstemp(
                prefix="autoffmpeg_vmaf_", suffix=".log")
            os.close(fd)
        except OSError:
            log_path = ""
        # Compare only the same short sample window used for the CRF probe.
        # Without this the reference would be the full movie (for example a
        # 4K two-minute clip) and libvmaf would time out while decoding it.
        reference_args = []
        distorted_args = []
        if self.trim_start:
            reference_args += ["-ss", str(self.trim_start)]
        if self.sample_duration and float(self.sample_duration) > 0:
            reference_args += ["-t", str(self.sample_duration)]
            distorted_args += ["-t", str(self.sample_duration)]
        try:
            try:
                cmd = build_quality_measure_command(
                    self.ffmpeg, self.input_path, probe_path,
                    metrics=["vmaf"], log_path=log_path or None,
                    reference_args=reference_args,
                    distorted_args=distorted_args)
            except TypeError:
                cmd = build_quality_measure_command(
                    self.ffmpeg, self.input_path, probe_path,
                    metrics=["vmaf"])
            cmd = [str(part) for part in (cmd or [])]
            if cmd and "-nostdin" not in cmd:
                cmd.insert(1, "-nostdin")
            if not cmd:
                return None, "Comando VMAF non disponibile"
            code, out, err, timed_out, cancelled = _run_worker_subprocess(
                cmd, timeout=600, cancel_check=lambda: self._cancel)
            if cancelled or self._cancel:
                return None, "cancelled"
            if timed_out:
                return None, "timeout misura VMAF"
            raw = (out or "") + "\n" + (err or "")
            if log_path and os.path.exists(log_path):
                try:
                    with open(log_path, encoding="utf-8",
                              errors="replace") as fh:
                        raw += "\n" + fh.read()
                except OSError:
                    pass
            if code != 0:
                tail = (err or out or "").strip()[-400:]
                return None, (f"misura VMAF fallita (exit {code})"
                              + (f": {tail}" if tail else ""))
            parsed = parse_quality_metrics(raw)
            vmaf = _metric_value(parsed, "vmaf")
            if vmaf is None:
                return None, ("VMAF non disponibile: verifica che FFmpeg "
                              "includa libvmaf")
            return vmaf, ""
        except Exception as exc:
            return None, str(exc)
        finally:
            if log_path:
                try:
                    if os.path.exists(log_path):
                        os.remove(log_path)
                except OSError:
                    pass

    def run(self):
        probe_dir = tempfile.mkdtemp(prefix="autoffmpeg_adaptive_")
        try:
            try:
                low, high = adaptive_crf_bounds(self.family)
            except Exception:
                low, high = _fallback_adaptive_crf_bounds(self.family)
            low, high = int(low), int(high)
            samples = {}
            seen = set()
            best = None
            iteration = 0
            while low <= high and iteration < self.max_iterations:
                if self._cancel:
                    break
                iteration += 1
                try:
                    mid = int(next_adaptive_crf(low, high))
                except Exception:
                    mid = (low + high) // 2
                if mid < low or mid > high:
                    mid = (low + high) // 2
                if mid in seen:
                    if low == high:
                        break
                    mid = (low + high) // 2
                    if mid in seen:
                        break
                seen.add(mid)
                probe_path = os.path.join(probe_dir, f"probe_{mid}.mkv")
                if isinstance(self.preset, dict):
                    preset_name = (self.preset.get("xpreset") or
                                   self.preset.get("preset") or "medium")
                else:
                    preset_name = str(self.preset or "medium")
                try:
                    probe_cmd = build_adaptive_crf_probe_command(
                        self.ffmpeg, self.input_path, crf=mid,
                        family=self.family, preset=preset_name,
                        sample_duration=self.sample_duration,
                        trim_start=self.trim_start,
                        output_path=probe_path, hwaccel=self.hwaccel)
                except TypeError:
                    probe_cmd = build_adaptive_crf_probe_command(
                        self.ffmpeg, self.input_path, mid, self.family,
                        preset_name)
                probe_cmd = [str(part) for part in (probe_cmd or [])]
                if not probe_cmd:
                    self.error.emit("Comando probe adattivo non disponibile")
                    return
                code, out, err, timed_out, cancelled = \
                    _run_worker_subprocess(
                        probe_cmd, timeout=180,
                        cancel_check=lambda: self._cancel)
                if cancelled or self._cancel:
                    break
                if timed_out:
                    self.error.emit(f"CRF {mid}: timeout encode campione")
                    return
                if code != 0:
                    tail = (err or out or "").strip()[-400:]
                    self.error.emit(
                        f"CRF {mid}: encode campione fallito (exit {code})"
                        + (f": {tail}" if tail else ""))
                    return
                if not os.path.exists(probe_path):
                    self.log_line.emit(
                        f"[warning] CRF {mid}: file campione non trovato "
                        f"({probe_path}); provo comunque la misura VMAF")
                vmaf, qerror = self._run_quality(probe_path)
                try:
                    if os.path.exists(probe_path):
                        os.remove(probe_path)
                except OSError:
                    pass
                if self._cancel:
                    break
                if vmaf is None:
                    self.error.emit(f"CRF {mid}: {qerror}")
                    return
                samples[mid] = float(vmaf)
                self.log_line.emit(
                    f"[adaptive-crf] CRF {mid} -> VMAF {vmaf:.2f} "
                    f"(target {self.target:g})")
                if vmaf >= self.target:
                    best = mid
                    if mid >= high:
                        low = high + 1
                    else:
                        low = mid + 1
                else:
                    high = mid - 1
            if self._cancel:
                self.error.emit("cancelled")
                return
            if not samples:
                self.error.emit(
                    "Nessun campione VMAF valido per il calcolo CRF")
                return
            try:
                chosen = choose_adaptive_crf(
                    samples, self.target, self.family)
            except Exception:
                chosen = _fallback_choose_adaptive_crf(
                    samples, self.target, self.family)
            if chosen is None:
                chosen = best if best is not None else \
                    min(samples, key=lambda crf: abs(
                        float(samples[crf]) - self.target))
            self.result.emit({"crf": int(chosen), "samples": samples})
        except Exception as exc:  # pragma: no cover - defensive
            self.error.emit(str(exc))
        finally:
            shutil.rmtree(probe_dir, ignore_errors=True)


class AutoFfmpegGui(QMainWindow):

    def __init__(self):
        super().__init__()
        self.setObjectName("AutoFfmpegGuiMainWindow")
        self.setWindowTitle(f"AutoFFmpegGui v{APP_VERSION}")
        self.qapp = QApplication.instance()
        self.theme = "dark"
        self.theme_preference = "dark"
        self.translator = None
        self.setMinimumSize(900, 600)
        self.resize(1280, 860)
        self.setAcceptDrops(True)

        self.binaries = Binaries()
        self.available_encoders = set()
        self.inputfile = ""
        self.outputfile = ""
        self.output_base = ""
        self.container = "mp4"
        self.lastdir = ""
        self.auto_output = True
        self.output_user_locked = False
        self.output_user_edited = False
        self.bluray_enabled = False
        self.advanced_mode = False
        self.probe = ProbeInfo()
        self.audio_tracks = []
        self.audio_rows = []
        self.subtitle_tracks = []
        self.subtitle_rows = []
        self.thread = None
        self.download_thread = None
        self.crop_worker = None
        self.hw_thread = None
        self.mux_thread = None
        self.shots_worker = None
        self.analyze_thread = None
        self.bitrate_thread = None
        self.bluray_thread = None
        self.version_thread = None
        self.quality_worker = None
        self.adaptive_worker = None
        self._quality_generation = 0
        self._adaptive_generation = 0
        self._syncing_sidebar = False
        self._loading_settings = False
        self.last_quality_result = {}
        self.last_adaptive_crf = None
        self._language_pref = ""
        self._ui_language = "en"
        self._tab_keys = []
        self._dialog_hooked = False
        self.folder_workers = []
        self._background_workers = []
        self._ffplay_procs = []
        self.mux_rows = []
        self._had_failure = False
        self.encoder_profile_overrides = {}
        self._encoder_profile_name = ""
        self.preflight_issues = []
        self.last_preflight_issues = []
        self._field_errors = {}
        self._collect_int_errors = {}
        self.last_field_error = ""
        self._invalid_widget_styles = {}
        self._load_generation = 0
        self._crop_generation = 0
        self._bitrate_generation = 0
        self._bluray_generation = 0
        self._folder_generation = 0
        self._busy_kind = None
        self._saved_ui_state = None
        self._last_output_dir = ""
        self.last_job_output = ""
        self._job_outputs = []
        self._queue_run_rows = []
        self._queue_running = False
        self._loading_queue = False
        self._log_history = []
        self._log_filter = ""
        self._log_fh = None
        self._log_file_size = 0
        self._log_writes = 0
        self._recent_job_lines = deque(maxlen=100)
        self.recent_files = []
        self._shutdown_timer = None
        self._shutdown_dialog = None
        self.error_dialog = None
        self.tray_icon = None
        self._download_started_at = 0.0
        self._download_cancel_requested = False
        self._capture_capabilities = {}
        self._capabilities_loaded = False
        self._preflight_cache_key = None
        self._preflight_cache_issues = None
        self._escape_shortcut = None

        self._rotate_log()
        self.build_ui()
        self.update_track_heights()
        self.fit_edit_to_content(self.txt_cmd, 26, 60)
        self.fit_edit_to_content(self.txt_mux_cmd, 30, 100)
        self._cmd_timer = QTimer(self)
        self._cmd_timer.setSingleShot(True)
        self._cmd_timer.setInterval(450)
        self._cmd_timer.timeout.connect(self._auto_refresh_command)
        self._wire_command_signals()
        self.load_presets()
        self.load_settings()
        self.apply_language()
        self.load_queue()
        self._sync_auto_output(force=False)
        self._update_effective_output()
        self.show_initial_info()
        self.start_hw_detection()

    # ------------------------------------------------------------------ #
    # UI construction
    # ------------------------------------------------------------------ #
    def _scroll_wrap(self, widget, title=""):
        scroll = QScrollArea()
        scroll.setObjectName(f"scroll_{re.sub(r'[^A-Za-z0-9]+', '_', title)}")
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setWidget(widget)
        scroll.setSizePolicy(QSizePolicy.Policy.Expanding,
                             QSizePolicy.Policy.Expanding)
        if not hasattr(self, "tab_scroll_areas"):
            self.tab_scroll_areas = {}
        if title:
            self.tab_scroll_areas[title] = scroll
        return scroll

    def _build_banners(self, root):
        self.lbl_preflight_banner = QLabel("")
        self.lbl_preflight_banner.setObjectName("preflightBanner")
        self.lbl_preflight_banner.setWordWrap(True)
        self.lbl_preflight_banner.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_preflight_banner.setVisible(False)
        self.preflight_banner = self.lbl_preflight_banner
        root.addWidget(self.lbl_preflight_banner)

        self.btn_resume_jobs = QPushButton("Riprendi job interrotti")
        self.btn_resume_jobs.setObjectName("resumeJobsButton")
        self.btn_resume_jobs.setToolTip(
            "Riprende i job interrotti o non completati dalla coda")
        self.btn_resume_jobs.setAccessibleName("Riprendi job interrotti")
        self.btn_resume_jobs.setVisible(False)
        self.btn_resume_jobs.clicked.connect(
            lambda: self.resume_interrupted_jobs())
        root.addWidget(self.btn_resume_jobs)

        self.banner_binaries = QFrame()
        self.banner_binaries.setObjectName("binariesBanner")
        bl = QHBoxLayout(self.banner_binaries)
        bl.setContentsMargins(8, 4, 8, 4)
        self.lbl_binaries_banner = QLabel("")
        self.lbl_binaries_banner.setWordWrap(True)
        bl.addWidget(self.lbl_binaries_banner, 1)
        self.btn_onboarding_ffmpeg = QPushButton("Apri FFmpeg / Scarica")
        self.btn_onboarding_ffmpeg.setObjectName("primary")
        self.btn_onboarding_ffmpeg.setToolTip(
            "Open the FFmpeg tab to install or download missing binaries")
        bl.addWidget(self.btn_onboarding_ffmpeg)
        self.banner_binaries.setVisible(False)
        self.binaries_banner = self.banner_binaries
        root.addWidget(self.banner_binaries)

        self.error_banner = QFrame()
        self.error_banner.setObjectName("errorBanner")
        el = QVBoxLayout(self.error_banner)
        el.setContentsMargins(8, 3, 8, 3)
        el.setSpacing(2)
        header = QHBoxLayout()
        header.setSpacing(4)
        self.lbl_encode_error = QLabel("")
        self.lbl_encode_error.setWordWrap(False)
        self.lbl_encode_error.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        header.addWidget(self.lbl_encode_error, 1)
        self.btn_error_details = QPushButton("Dettagli")
        self.btn_error_details.setToolTip(
            "Mostra o nascondi le ultime righe di log dell'errore")
        self.btn_error_details.clicked.connect(self.toggle_encode_error_details)
        header.addWidget(self.btn_error_details)
        self.btn_open_log = QPushButton("Apri Log")
        self.btn_open_log.setToolTip("Show the Log tab and the last error lines")
        header.addWidget(self.btn_open_log)
        self.btn_error_close = QPushButton("Chiudi")
        self.btn_error_close.setToolTip("Nascondi il pannello errore")
        self.btn_error_close.clicked.connect(self.hide_encode_error)
        header.addWidget(self.btn_error_close)
        el.addLayout(header)
        self.txt_encode_error = QPlainTextEdit()
        self.txt_encode_error.setReadOnly(True)
        self.txt_encode_error.setMaximumHeight(120)
        self.txt_encode_error.setFont(monospace_font())
        self.txt_encode_error.setVisible(False)
        el.addWidget(self.txt_encode_error)
        self.error_banner.setVisible(False)
        self.encode_error_banner = self.error_banner
        root.addWidget(self.error_banner)

    def build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)
        root.setContentsMargins(6, 4, 6, 4)
        root.setSpacing(4)

        self.files_group = self.build_files_group()
        root.addWidget(self.files_group)
        self._build_banners(root)
        root.addWidget(self.build_encoding_group())

        self.tabs = QTabWidget()
        self.tabs.setObjectName("mainTabs")
        builders = [
            (self.build_video_tab, "Video"),
            (self.build_avisynth_tab, "AviSynth+"),
            (self.build_bluray_tab, "Blu-ray"),
            (self.build_tracks_tab, "Tracks"),
            (self.build_info_tab, "Info"),
            (self.build_queue_tab, "Queue"),
            (self.build_ffmpeg_tab, "FFmpeg"),
            (self.build_profiles_tab, "Profiles"),
            (self.build_encoder_options_tab, "Encoder options"),
            (self.build_mux_tab, "Tools - Muxing"),
            (self.build_manual_tab, "Manual"),
            (self.build_log_tab, "Log"),
        ]
        for builder, title in builders:
            content = builder()
            self._tab_keys.append(title)
            self.tabs.addTab(self._scroll_wrap(content, title), self.tr(title))
        self.set_advanced_mode(False)
        self._build_nav_sidebar()
        content_row = QHBoxLayout()
        content_row.setSpacing(6)
        content_row.addWidget(self.nav_sidebar)
        content_row.addWidget(self.tabs, 1)
        root.addLayout(content_row, 1)

        root.addWidget(self.build_command_group())

        self.build_statusbar()
        self.connect_signals()
        self.build_menus()
        self._configure_accessibility()

    def _build_nav_sidebar(self):
        self.nav_sidebar = QListWidget()
        self.nav_sidebar.setObjectName("navSidebar")
        self.nav_sidebar.setFixedWidth(136)
        self.nav_sidebar.setSpacing(1)
        self.nav_sidebar.setUniformItemSizes(True)
        self.nav_sidebar.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_sidebar.setVerticalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.nav_sidebar.setToolTip("Navigazione rapida tra le sezioni")
        self.nav_sidebar.setAccessibleName("Navigazione sezioni")
        self.nav_sidebar.setAccessibleDescription(
            "Seleziona una sezione principale dell'applicazione")
        steps = [
            ("1 Sorgente", ["Info"]),
            ("2 Video", ["Video"]),
            ("3 Tracce", ["Tracks", "Tracce"]),
            ("4 Output/Coda", ["Queue", "Coda"]),
            ("5 Strumenti", ["Encoder options", "FFmpeg", "Profiles",
                             "Tools - Muxing"]),
            ("6 Log", ["Log"]),
            ("Avanzate", ["Encoder options", "Profiles", "FFmpeg",
                          "AviSynth+", "Blu-ray", "Manual"]),
        ]
        for label, titles in steps:
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, list(titles))
            item.setToolTip("Vai a: " + " / ".join(titles))
            self.nav_sidebar.addItem(item)
        self.nav_sidebar.currentRowChanged.connect(
            self._on_nav_sidebar_changed)

    def _tab_index(self, title):
        wanted = str(title or "").strip().lower()
        for index, key in enumerate(getattr(self, "_tab_keys", [])):
            if key.strip().lower() == wanted:
                return index
        for index, key in enumerate(getattr(self, "_tab_keys", [])):
            if wanted and wanted in key.strip().lower():
                return index
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index).strip().lower() == wanted:
                return index
        return -1

    def _tab_index_for_titles(self, titles):
        wanted = [str(t).strip().lower() for t in (titles or [])]
        for title in wanted:
            for index, key in enumerate(getattr(self, "_tab_keys", [])):
                if key.strip().lower() == title:
                    return index
        for title in wanted:
            for index in range(self.tabs.count()):
                text = self.tabs.tabText(index).strip().lower()
                if text == title or title in text:
                    return index
        return -1

    def _on_nav_sidebar_changed(self, row):
        if self._syncing_sidebar or row < 0:
            return
        item = self.nav_sidebar.item(row)
        if item is None:
            return
        titles = item.data(Qt.ItemDataRole.UserRole) or []
        index = self._tab_index_for_titles(titles)
        if index < 0:
            return
        # Prefer a visible tab if the first match is hidden.
        if not self.tabs.isTabVisible(index):
            for title in titles:
                candidate = self._tab_index_for_titles([title])
                if candidate >= 0 and self.tabs.isTabVisible(candidate):
                    index = candidate
                    break
        if index >= 0 and index != self.tabs.currentIndex():
            self.tabs.setCurrentIndex(index)

    def _on_tab_changed(self, index):
        if self._syncing_sidebar or not hasattr(self, "nav_sidebar"):
            return
        if 0 <= index < len(self._tab_keys):
            title = self._tab_keys[index].strip().lower()
        else:
            title = self.tabs.tabText(index).strip().lower()
        matched = -1
        fallback_advanced = -1
        for row in range(self.nav_sidebar.count()):
            item = self.nav_sidebar.item(row)
            titles = [str(t).strip().lower() for t in
                      (item.data(Qt.ItemDataRole.UserRole) or [])]
            if title in titles:
                if "avanzate" in item.text().lower():
                    fallback_advanced = row
                else:
                    matched = row
                    break
        if matched < 0:
            matched = fallback_advanced
        self._syncing_sidebar = True
        try:
            self.nav_sidebar.setCurrentRow(matched)
        finally:
            self._syncing_sidebar = False

    def build_files_group(self):
        fg = QGroupBox("Source File")
        grid = QGridLayout(fg)
        grid.setContentsMargins(6, 4, 6, 4)
        grid.setVerticalSpacing(3)
        grid.setHorizontalSpacing(4)
        lbl_input = QLabel("Input:")
        self.inp_input = QLineEdit()
        self.inp_input.setReadOnly(True)
        self.inp_input.setToolTip("Source media file to convert")
        lbl_input.setBuddy(self.inp_input)
        grid.addWidget(lbl_input, 0, 0)
        grid.addWidget(self.inp_input, 0, 1, 1, 3)
        self.btn_open = QPushButton("Browse...")
        self.btn_open.setToolTip("Select the input media file (Ctrl+O)")
        grid.addWidget(self.btn_open, 0, 4)
        self.btn_advanced = QPushButton("Advanced options")
        self.btn_advanced.setToolTip(
            "Show Blu-ray, profiles, FFmpeg and log tabs")
        grid.addWidget(self.btn_advanced, 0, 5)

        self.btn_play = QPushButton("Play")
        self.btn_play.setToolTip("Play the input file with ffplay")
        grid.addWidget(self.btn_play, 1, 0)
        self.btn_preview = QPushButton("Preview")
        self.btn_preview.setToolTip(
            "Preview with resize/crop/deinterlace filters applied")
        grid.addWidget(self.btn_preview, 1, 1)
        self.btn_shots = QPushButton("Shots")
        self.btn_shots.setToolTip("Extract preview thumbnails with ffmpeg")
        grid.addWidget(self.btn_shots, 1, 2)
        self.btn_wizard = QPushButton("Quick wizard")
        self.btn_wizard.setToolTip(
            "Guided setup for a complete encode job (Ctrl+W)")
        grid.addWidget(self.btn_wizard, 1, 3)
        self.btn_folder = QPushButton("Add folder")
        self.btn_folder.setToolTip("Add every media file in a folder to the queue")
        grid.addWidget(self.btn_folder, 1, 4)
        self.btn_bluray = QPushButton("Blu-ray...")
        self.btn_bluray.setToolTip("Open a Blu-ray ISO or BDMV folder")
        grid.addWidget(self.btn_bluray, 1, 5)

        lbl_output = QLabel("Output name:")
        self.inp_output = QLineEdit()
        self.inp_output.setToolTip(
            "Final output path without extension; choose the container next")
        lbl_output.setBuddy(self.inp_output)
        grid.addWidget(lbl_output, 2, 0)
        grid.addWidget(self.inp_output, 2, 1, 1, 3)
        self.cmb_container = QComboBox()
        for label, value in container_entries():
            self.cmb_container.addItem(label, value)
        self.cmb_container.setToolTip(
            "Output container: MP4/MKV/MOV/AVI/WebM/MPEG-TS. "
            "MKV uses mkvmerge when available")
        grid.addWidget(self.cmb_container, 2, 4)
        self.btn_save = QPushButton("Browse...")
        self.btn_save.setToolTip("Choose the output base name")
        grid.addWidget(self.btn_save, 2, 5)
        self.lbl_effective_output = QLabel("Output effettivo: (non impostato)")
        self.lbl_effective_output.setObjectName("effectiveOutputLabel")
        self.effective_output_label = self.lbl_effective_output
        self.lbl_output_effective = self.lbl_effective_output
        self.lbl_effective_output.setWordWrap(True)
        self.lbl_effective_output.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_effective_output.setToolTip(
            "Final output path that will be used for encoding")
        grid.addWidget(self.lbl_effective_output, 3, 0, 1, 4)
        self.lbl_drop = QLabel("Drag & drop a file or folder here")
        self.lbl_drop.setStyleSheet("color: #6c7086;")
        self.lbl_drop.setAlignment(Qt.AlignmentFlag.AlignCenter)
        grid.addWidget(self.lbl_drop, 3, 4, 1, 2)
        grid.setColumnStretch(1, 2)
        grid.setColumnStretch(2, 1)
        grid.setColumnStretch(3, 1)
        return fg

    def build_command_group(self):
        g = QGroupBox("Generated command")
        lay = QVBoxLayout(g)
        lay.setContentsMargins(8, 4, 8, 4)
        lay.setSpacing(2)
        self.txt_cmd = QPlainTextEdit()
        self.txt_cmd.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.txt_cmd.setPlaceholderText(
            "The generated ffmpeg command appears here automatically. "
            "You can edit it and run it directly.")
        self.txt_cmd.setFont(monospace_font())
        self.txt_cmd.setToolTip(
            "The generated ffmpeg command. It updates automatically as you "
            "change options; you can edit it and run it directly.")
        self.txt_cmd.setFixedHeight(34)
        self.txt_cmd.textChanged.connect(
            lambda: self.fit_edit_to_content(self.txt_cmd, 26, 60))
        lay.addWidget(self.txt_cmd)
        row = QHBoxLayout()
        self.lbl_cmd_info = QLabel("")
        self.btn_toggle_cmd = QPushButton("Nascondi comando")
        self.btn_toggle_cmd.setToolTip("Collapse or expand the command panel")
        self.btn_preview_cmd = QPushButton("Preview command")
        self.btn_preview_cmd.setToolTip("Regenerate the command preview now")
        self.btn_run_edited = QPushButton("Run edited command")
        self.btn_run_edited.setToolTip("Run the command exactly as edited above")
        row.addWidget(self.lbl_cmd_info)
        row.addStretch(1)
        row.addWidget(self.btn_toggle_cmd)
        row.addWidget(self.btn_preview_cmd)
        row.addWidget(self.btn_run_edited)
        lay.addLayout(row)
        self._cmd_row = row
        return g

    def build_encoding_group(self):
        pg = QGroupBox("Encoding")
        prow = QHBoxLayout(pg)
        prow.setContentsMargins(6, 2, 6, 3)
        prow.setSpacing(5)
        vcol = QVBoxLayout()
        vcol.setSpacing(1)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.setFixedHeight(10)
        self.progress.setTextVisible(False)
        self.lbl_stats = QLabel("")
        self.lbl_stats.setFont(monospace_font())
        self.lbl_stats.setStyleSheet(
            f"color: {THEMES[self.theme]['success']};")
        self.lbl_stats.setFixedHeight(14)
        vcol.addWidget(self.progress)
        vcol.addWidget(self.lbl_stats)
        prow.addLayout(vcol, 1)
        self.lbl_status = QLabel("Ready")
        self.lbl_status.setSizePolicy(QSizePolicy.Policy.Preferred,
                                      QSizePolicy.Policy.Preferred)
        prow.addWidget(self.lbl_status)
        self.cmb_after = QComboBox()
        self.cmb_after.addItems(POST_ACTIONS)
        self.cmb_after.setToolTip("Action to run when the queue finishes")
        prow.addWidget(self.cmb_after)
        self.btn_open_output = QPushButton("Apri output")
        self.btn_open_output.setToolTip(
            "Open the folder of the last completed output")
        prow.addWidget(self.btn_open_output)
        self.btn_cancel = QPushButton("Cancel")
        self.btn_cancel.setObjectName("danger")
        self.btn_cancel.setEnabled(False)
        self.btn_cancel.setToolTip("Cancel the running jobs (Esc)")
        self.btn_encode = QPushButton("Encode")
        self.btn_encode.setObjectName("primary")
        self.btn_encode.setShortcut("Ctrl+E")
        self.btn_encode.setToolTip("Start encoding the current file (Ctrl+E)")
        self.btn_addqueue = QPushButton("Add to Queue")
        self.btn_addqueue.setToolTip("Add the current job to the queue without starting it")
        self.btn_startqueue = QPushButton("Start Queue")
        self.btn_startqueue.setToolTip("Start all the queued jobs")
        prow.addWidget(self.btn_cancel)
        prow.addWidget(self.btn_encode)
        prow.addWidget(self.btn_addqueue)
        prow.addWidget(self.btn_startqueue)
        return pg

    def build_statusbar(self):
        self.statusBar().showMessage("Ready")
        self.paypal_btn = QPushButton()
        logo = os.path.join(APP_DIR, "_paypal_logo.png")
        if os.path.exists(logo):
            self.paypal_btn.setIcon(QIcon(logo))
            self.paypal_btn.setIconSize(QSize(85, 25))
            self.paypal_btn.setFixedSize(105, 35)
        else:
            self.paypal_btn.setText("Donate")
        self.paypal_btn.setToolTip("Support AutoFFmpegGui with PayPal")
        self.paypal_btn.setAccessibleName("Donate with PayPal")
        self.statusBar().addPermanentWidget(self.paypal_btn)
        self.paypal_btn.clicked.connect(self.open_paypal)
        self.theme_btn = QPushButton()
        self.theme_btn.setMinimumWidth(88)
        self.theme_btn.setToolTip(
            "Cambia tema: Scuro / Chiaro / Segui sistema")
        self.theme_btn.setAccessibleName("Tema applicazione")
        self.statusBar().addPermanentWidget(self.theme_btn)
        self.theme_btn.clicked.connect(self.toggle_theme)
        self.update_theme_button()

    def connect_signals(self):
        self.btn_open.clicked.connect(self.openinputfile)
        self.btn_save.clicked.connect(self.savefile)
        self.btn_play.clicked.connect(self.play)
        self.btn_preview.clicked.connect(self.preview)
        self.btn_shots.clicked.connect(self.screenshots)
        self.btn_wizard.clicked.connect(self.open_wizard)
        self.btn_bluray.clicked.connect(self.choose_bluray_source)
        self.btn_advanced.clicked.connect(
            lambda: self.set_advanced_mode(not self.advanced_mode))
        self.btn_folder.clicked.connect(self.add_folder)
        self.btn_encode.clicked.connect(self.do_encode)
        self.btn_addqueue.clicked.connect(self.addtoqueue)
        self.btn_startqueue.clicked.connect(self.startqueue)
        self.btn_cancel.clicked.connect(self.cancel_encode)
        self.btn_preview_cmd.clicked.connect(lambda: self.preview_command())
        self.btn_run_edited.clicked.connect(self.run_edited)
        self.btn_toggle_cmd.clicked.connect(self.toggle_command_panel)
        self.btn_onboarding_ffmpeg.clicked.connect(
            self._open_ffmpeg_onboarding)
        self.btn_open_log.clicked.connect(self.show_log_tab)
        self.btn_open_output.clicked.connect(
            lambda: self.open_output_folder())
        self.cmb_processor.currentIndexChanged.connect(
            lambda *_: self.on_processor_changed())
        self.cmb_preset.currentIndexChanged.connect(self.on_preset_changed)
        self.cmb_mode.currentIndexChanged.connect(self.on_mode_changed)
        self.cmb_external_encoder.currentIndexChanged.connect(
            lambda *_: self.on_external_encoder_changed())
        self.cmb_hw.currentIndexChanged.connect(self.on_mode_changed)
        self.cmb_hdr.currentIndexChanged.connect(self.on_hdr_changed)
        self.btn_hdr_meta.clicked.connect(self.choose_hdr_meta)
        self.sld_quality.valueChanged.connect(self.on_quality_changed)
        self.spin_quality.valueChanged.connect(self.sld_quality.setValue)
        self.chk_resize.toggled.connect(self.on_resize_toggled)
        self.btn_autocrop.clicked.connect(self.autocrop)
        self.btn_calc.clicked.connect(self.calc_bitrate)
        self.inp_cds.returnPressed.connect(self.calc_bitrate)
        self.chk_nomux.toggled.connect(self.on_nomux_toggled)
        self.inp_output.textEdited.connect(
            self.on_output_base_changed)
        self.cmb_container.currentIndexChanged.connect(
            lambda *_: self.on_container_changed())
        self.sld_trackwidth.valueChanged.connect(lambda _: self.on_size_pct())
        self.inp_width.textEdited.connect(lambda _: self.silentscale())
        self.tbl_encoder_options.cellChanged.connect(
            lambda *_: self.schedule_command_refresh())
        if hasattr(self, "tabs"):
            self.tabs.currentChanged.connect(self._on_tab_changed)
        if hasattr(self, "nav_sidebar"):
            self._on_tab_changed(self.tabs.currentIndex())
        for widget, signal_name in (
                (getattr(self, "cmb_hwaccel", None), "currentIndexChanged"),
                (getattr(self, "cmb_denoise", None), "currentIndexChanged"),
                (getattr(self, "chk_deband", None), "toggled"),
                (getattr(self, "inp_lut", None), "textChanged"),
                (getattr(self, "cmb_quality_metric", None),
                 "currentIndexChanged")):
            if widget is not None:
                try:
                    getattr(widget, signal_name).connect(
                        lambda *_: self.schedule_command_refresh())
                except Exception:
                    pass
        if hasattr(self, "cmb_hwaccel"):
            self.cmb_hwaccel.currentIndexChanged.connect(
                lambda *_: self.on_mode_changed())
        if hasattr(self, "cmb_device_profile"):
            self.cmb_device_profile.currentIndexChanged.connect(
                lambda *_: self.on_device_profile_changed())
        if hasattr(self, "btn_quality_measure"):
            self.btn_quality_measure.clicked.connect(self.measure_quality)
        if hasattr(self, "btn_adaptive_crf"):
            self.btn_adaptive_crf.clicked.connect(self.run_adaptive_crf)

    def build_menus(self):
        bar = self.menuBar()
        self.menu_file = bar.addMenu(self.tr("&File"))
        self.action_open = QAction(self.tr("Apri"), self)
        self.action_open.setShortcut(QKeySequence("Ctrl+O"))
        self.action_open.setToolTip("Open a media file (Ctrl+O)")
        self.action_open.triggered.connect(self.openinputfile)
        self.menu_file.addAction(self.action_open)
        self.action_add_folder = QAction(self.tr("Aggiungi cartella"), self)
        self.action_add_folder.triggered.connect(self.add_folder)
        self.menu_file.addAction(self.action_add_folder)
        self.recent_menu = QMenu(self.tr("File recenti"), self)
        self.menu_file.addMenu(self.recent_menu)
        self.menu_file.addSeparator()
        self.action_quit = QAction(self.tr("Esci"), self)
        self.action_quit.setShortcut(QKeySequence("Ctrl+Q"))
        self.action_quit.setToolTip("Close AutoFFmpegGui (Ctrl+Q)")
        self.action_quit.triggered.connect(self.close)
        self.menu_file.addAction(self.action_quit)

        self.menu_edit = bar.addMenu(self.tr("&Modifica"))
        self.action_reset_command = QAction(
            self.tr("Ripristina comando"), self)
        self.action_reset_command.setShortcut(QKeySequence("Ctrl+R"))
        self.action_reset_command.setToolTip(
            "Regenerate the command from the current options (Ctrl+R)")
        self.action_reset_command.triggered.connect(self.reset_command)
        self.menu_edit.addAction(self.action_reset_command)
        self.action_clear_log = QAction(self.tr("Pulisci log"), self)
        self.action_clear_log.triggered.connect(self.clear_log)
        self.menu_edit.addAction(self.action_clear_log)

        self.menu_view = bar.addMenu(self.tr("&Visualizza"))
        self.action_toggle_theme = QAction(self.tr("Cambia tema"), self)
        self.action_toggle_theme.triggered.connect(self.toggle_theme)
        self.menu_view.addAction(self.action_toggle_theme)
        self.action_system_theme = QAction(
            self.tr("Segui tema di sistema"), self)
        self.action_system_theme.setCheckable(True)
        self.action_system_theme.triggered.connect(
            lambda: self.set_theme_preference("system"))
        self.menu_view.addAction(self.action_system_theme)
        self.action_advanced = QAction(
            self.tr("Opzioni avanzate"), self)
        self.action_advanced.setCheckable(True)
        self.action_advanced.toggled.connect(self.set_advanced_mode)
        self.menu_view.addAction(self.action_advanced)
        self.action_toggle_cmd = QAction(
            self.tr("Mostra/nascondi comando"), self)
        self.action_toggle_cmd.triggered.connect(self.toggle_command_panel)
        self.menu_view.addAction(self.action_toggle_cmd)
        self.language_menu = self.menu_view.addMenu(self.tr("Lingua"))
        self.action_language_system = QAction(self.tr("Sistema"), self)
        self.action_language_system.setCheckable(True)
        self.action_language_system.setData("system")
        self.action_language_system.triggered.connect(
            lambda: self.set_language_preference("system"))
        self.action_language_en = QAction("English", self)
        self.action_language_en.setCheckable(True)
        self.action_language_en.setData("en")
        self.action_language_en.triggered.connect(
            lambda: self.set_language_preference("en"))
        self.action_language_it = QAction("Italiano", self)
        self.action_language_it.setCheckable(True)
        self.action_language_it.setData("it")
        self.action_language_it.triggered.connect(
            lambda: self.set_language_preference("it"))
        for action in (self.action_language_system, self.action_language_en,
                       self.action_language_it):
            self.language_menu.addAction(action)
        self._update_language_actions()
        self.menu_view.addSeparator()
        for title in ("Video", "AviSynth+", "Tracks", "Queue", "FFmpeg",
                      "Encoder options", "Tools - Muxing", "Log"):
            action = QAction(self.tr(title), self)
            action.triggered.connect(
                lambda checked=False, t=title: self.show_tab(t))
            self.menu_view.addAction(action)

        self.menu_tools = bar.addMenu(self.tr("S&trumenti"))
        self.action_wizard = QAction(self.tr("Procedura guidata"), self)
        self.action_wizard.setShortcut(QKeySequence("Ctrl+W"))
        self.action_wizard.setToolTip("Open the Quick wizard (Ctrl+W)")
        self.action_wizard.triggered.connect(self.open_wizard)
        self.menu_tools.addAction(self.action_wizard)
        self.action_autocrop = QAction(self.tr("Auto crop"), self)
        self.action_autocrop.triggered.connect(self.autocrop)
        self.menu_tools.addAction(self.action_autocrop)
        self.action_calc = QAction(self.tr("Calcola bitrate"), self)
        self.action_calc.triggered.connect(self.calc_bitrate)
        self.menu_tools.addAction(self.action_calc)

        self.menu_help = bar.addMenu(self.tr("&Aiuto"))
        self.action_manual = QAction(self.tr("Manuale"), self)
        self.action_manual.setShortcut(QKeySequence("F1"))
        self.action_manual.setToolTip("Open the manual (F1)")
        self.action_manual.triggered.connect(
            lambda: self.show_tab("Manual"))
        self.menu_help.addAction(self.action_manual)
        self.action_about = QAction(self.tr("Informazioni"), self)
        self.action_about.triggered.connect(self.show_about)
        self.menu_help.addAction(self.action_about)
        self._rebuild_recent_menu()
        self._escape_shortcut = QShortcut(QKeySequence("Esc"), self)
        self._escape_shortcut.setContext(
            Qt.ShortcutContext.WindowShortcut)
        self._escape_shortcut.activated.connect(self._escape_pressed)

    def _configure_accessibility(self):
        names = {
            self.inp_input: ("File di input", "Percorso del file sorgente"),
            self.btn_open: ("Apri file", "Seleziona il file di input (Ctrl+O)"),
            self.btn_folder: ("Aggiungi cartella",
                              "Aggiungi i media di una cartella alla coda"),
            self.btn_play: ("Riproduci", "Riproduci il file con ffplay"),
            self.btn_preview: ("Anteprima",
                               "Anteprima con filtri applicati"),
            self.btn_shots: ("Screenshot",
                             "Estrai anteprime con ffmpeg"),
            self.btn_wizard: ("Procedura guidata",
                              "Configurazione guidata del job (Ctrl+W)"),
            self.btn_bluray: ("Blu-ray", "Apri ISO o cartella BDMV"),
            self.btn_advanced: ("Opzioni avanzate",
                                "Mostra o nascondi le schede avanzate"),
            self.inp_output: ("Nome output",
                              "Percorso base del file di output"),
            self.lbl_effective_output: ("Output effettivo",
                                        "Percorso finale di output"),
            self.cmb_container: ("Container di output",
                                 "Formato contenitore di output"),
            self.btn_save: ("Scegli output",
                            "Scegli il nome base del file di output"),
            self.cmb_processor: ("Motore di elaborazione",
                                 "FFmpeg oppure AviSynth+"),
            self.cmb_external_encoder: ("Encoder video esterno",
                                        "Encoder x264/x265 esterno"),
            self.cmb_preset: ("Preset video", "Profilo di codifica video"),
            self.cmb_mode: ("Modalità di codifica",
                            "Qualità, bitrate, copia o remux"),
            self.cmb_hw: ("Accelerazione hardware",
                          "Encoder hardware disponibili"),
            self.sld_quality: ("Qualità", "Valore di qualità (CRF/QP)"),
            self.spin_quality: ("Qualità numerica",
                                "Valore di qualità (CRF/QP)"),
            self.inp_bitrate: ("Bitrate video",
                               "Bitrate video in kbit/s"),
            self.inp_cds: ("Dimensione target",
                           "Dimensione totale desiderata in MB"),
            self.cmb_framerate: ("Frame rate",
                                 "Frame rate di output o automatic"),
            self.inp_trim_start: ("Inizio trim",
                                  "Tempo di inizio (HH:MM:SS)"),
            self.inp_trim_end: ("Fine trim",
                                "Tempo di fine (HH:MM:SS)"),
            self.audio_list: ("Tracce audio",
                              "Seleziona e configura le tracce audio"),
            self.subtitle_list: ("Sottotitoli",
                                 "Seleziona e configura i sottotitoli"),
            self.txt_cmd: ("Comando generato",
                           "Comando ffmpeg generato, modificabile"),
            self.btn_preview_cmd: ("Anteprima comando",
                                   "Rigenera l'anteprima del comando"),
            self.btn_run_edited: ("Esegui comando modificato",
                                  "Esegui il comando come modificato"),
            self.progress: ("Progresso codifica",
                            "Avanzamento del job corrente"),
            self.lbl_status: ("Stato", "Stato corrente dell'applicazione"),
            self.cmb_after: ("Azione finale",
                             "Azione da eseguire al termine della coda"),
            self.btn_cancel: ("Annulla",
                              "Annulla i job in esecuzione (Esc)"),
            self.btn_encode: ("Avvia codifica",
                              "Avvia la codifica del file corrente (Ctrl+E)"),
            self.btn_addqueue: ("Aggiungi alla coda",
                                "Aggiungi il job corrente alla coda"),
            self.btn_startqueue: ("Avvia coda",
                                  "Avvia tutti i job in coda"),
            self.btn_open_output: ("Apri cartella output",
                                   "Apri la cartella dell'ultimo output"),
            self.txt_avs: ("Script AviSynth+",
                           "Editor dello script AviSynth+"),
            self.txt_log: ("Log applicazione",
                           "Messaggi di log e output dei worker"),
            self.txt_mux_cmd: ("Comando muxing",
                               "Comando mkvmerge/ffmpeg per il muxing"),
            self.inp_mux_output: ("Output muxing",
                                  "Percorso del file MKV di output"),
            self.inp_bluray_path: ("Sorgente Blu-ray",
                                   "Percorso ISO o cartella BDMV"),
            self.inp_avs_path: ("Script AviSynth+ esterno",
                                "Percorso del file .avs"),
            self.ffmpeg_info: ("Informazioni FFmpeg",
                               "Sorgenti download e binari rilevati"),
            self.ffmpeg_progress: ("Progresso download",
                                   "Avanzamento del download"),
            self.ffmpeg_status: ("Stato download",
                                 "Stato del download dei binari"),
        }
        for widget, (name, desc) in names.items():
            try:
                widget.setAccessibleName(name)
                widget.setAccessibleDescription(desc)
                if not widget.toolTip():
                    widget.setToolTip(desc)
            except Exception:
                pass
        # Labels with buddies for the main fields.
        for label in self.findChildren(QLabel):
            text = label.text().strip().lower()
            buddy = None
            if text.startswith("bitrate"):
                buddy = getattr(self, "inp_bitrate", None)
            elif text.startswith("target mb"):
                buddy = getattr(self, "inp_cds", None)
            elif text.startswith("fps"):
                buddy = getattr(self, "cmb_framerate", None)
            elif text.startswith("trim"):
                buddy = getattr(self, "inp_trim_start", None)
            elif text.startswith("size:"):
                buddy = getattr(self, "inp_width", None)
            if buddy is not None:
                try:
                    label.setBuddy(buddy)
                except Exception:
                    pass
        # Fallback names/tooltips for every interactive control.
        for widget in self.findChildren(QWidget):
            if isinstance(widget, (QPushButton, QLineEdit, QComboBox,
                                   QCheckBox, QSlider, QSpinBox)):
                try:
                    if not widget.accessibleName():
                        widget.setAccessibleName(
                            widget.text().strip() if hasattr(widget, "text")
                            else widget.objectName() or widget.__class__.__name__)
                    if not widget.toolTip():
                        widget.setToolTip(
                            widget.accessibleName() or
                            widget.accessibleDescription() or
                            widget.__class__.__name__)
                    if not widget.accessibleDescription():
                        widget.setAccessibleDescription(widget.toolTip())
                except Exception:
                    pass
        tab_order = [
            self.inp_input, self.btn_open, self.btn_folder, self.btn_play,
            self.btn_preview, self.btn_shots, self.btn_wizard,
            self.btn_bluray, self.btn_advanced, self.cmb_processor,
            self.cmb_external_encoder, self.cmb_preset, self.cmb_mode,
            self.cmb_hw, self.sld_quality, self.spin_quality,
            self.inp_bitrate, self.inp_cds, self.cmb_framerate,
            self.inp_trim_start, self.inp_trim_end, self.audio_list,
            self.subtitle_list, self.inp_output, self.cmb_container,
            self.btn_save, self.btn_preview_cmd, self.btn_run_edited,
            self.btn_encode, self.btn_addqueue, self.btn_startqueue,
            self.btn_cancel,
        ]
        for first, second in zip(tab_order, tab_order[1:]):
            try:
                QWidget.setTabOrder(first, second)
            except Exception:
                pass

    def _wire_command_signals(self):
        """Regenerate the command preview whenever a relevant option changes."""
        for w in (self.cmb_preset, self.cmb_mode, self.cmb_hw, self.cmb_hdr,
                  self.cmb_framerate, self.cmb_mod):
            w.currentIndexChanged.connect(
                lambda *_: self.schedule_command_refresh())
        self.cmb_framerate.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        for w in (self.sld_quality, self.sld_trackwidth, self.spin_gain,
                  self.spin_quality):
            w.valueChanged.connect(lambda *_: self.schedule_command_refresh())
        for w in (self.inp_bitrate, self.inp_vframes, self.inp_trim_start,
                  self.inp_trim_end, self.inp_width, self.inp_height,
                  self.inp_leftcrop, self.inp_rightcrop, self.inp_topcrop,
                  self.inp_bottomcrop, self.inp_masterdisplay, self.inp_maxcll):
            w.textEdited.connect(lambda *_: self.schedule_command_refresh())
        self.inp_hdr_meta.textChanged.connect(
            lambda *_: self.schedule_command_refresh())
        self.cmb_avs_source.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        self.cmb_avs_filter_mode.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        self.inp_avs_plugins.textChanged.connect(
            lambda *_: self.schedule_command_refresh())
        for w in (self.chk_deinterlace, self.chk_nomux, self.chk_chapters,
                  self.chk_metadata, self.chk_keep_generated, self.chk_resize,
                  self.chk_normalize):
            w.toggled.connect(lambda *_: self.schedule_command_refresh())

    def schedule_command_refresh(self):
        if hasattr(self, "_cmd_timer"):
            self._cmd_timer.start()

    def _auto_refresh_command(self):
        if self.inputfile and self._busy_kind not in ("encode", "mux"):
            self.preview_command(silent=True)
        else:
            self._update_preflight_banner(self._validate_fields())

    def toggle_command_panel(self):
        visible = bool(self.txt_cmd.isHidden())
        self.txt_cmd.setVisible(visible)
        self.btn_toggle_cmd.setText(
            "Nascondi comando" if visible else "Mostra comando")

    def show_tab(self, title):
        index = self._tab_index(title)
        if index >= 0:
            self.tabs.setCurrentIndex(index)
            return
        for index in range(self.tabs.count()):
            if self.tabs.tabText(index).lower() == str(title).lower():
                self.tabs.setCurrentIndex(index)
                return

    def show_log_tab(self):
        self.show_tab("Log")
        self.txt_log.verticalScrollBar().setValue(
            self.txt_log.verticalScrollBar().maximum())

    def reset_command(self):
        self.preview_command(silent=True)
        self.log("[info] command preview reset")

    def show_about(self):
        QMessageBox.about(
            self, self._dialog_title("Informazioni"),
            f"AutoFFmpegGui v{APP_VERSION}\n{EUPL_BANNER}")

    def _dialog_title(self, title):
        return f"AutoFFmpegGui - {title}" if title else "AutoFFmpegGui"

    def open_paypal(self):
        QMessageBox.information(
            self, self._dialog_title("Grazie per il supporto"),
            "Without your donation AutoFFmpegGui will be never a better application!")
        QDesktopServices.openUrl(QUrl(PAYPAL_URL))

    def open_wizard(self):
        if self._busy_kind in ("encode", "mux"):
            return
        if getattr(self, "wizard", None) is not None:
            try:
                if self.wizard.isVisible():
                    self.wizard.raise_()
                    self.wizard.activateWindow()
                    return
            except RuntimeError:
                self.wizard = None
        wizard = QuickEncodeWizard(self)
        self._retranslate_widget_tree(wizard, getattr(self, "_ui_language", "en"))
        self.wizard = wizard
        try:
            wizard.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
            wizard.setWindowModality(Qt.WindowModality.ApplicationModal)
            self.btn_wizard.setEnabled(False)
            self.action_wizard.setEnabled(False)
            wizard.exec()
        finally:
            self.btn_wizard.setEnabled(True)
            if hasattr(self, "action_wizard"):
                self.action_wizard.setEnabled(True)
            if self.wizard is wizard:
                self.wizard = None
            self.schedule_command_refresh()

    def set_advanced_mode(self, enabled):
        self.advanced_mode = bool(enabled)
        missing_bins = not (self.binaries.has("ffmpeg") and
                            self.binaries.has("ffprobe") and
                            self.binaries.has("ffplay"))
        # Muxing and encoder options are part of the normal encode workflow.
        # FFmpeg stays visible in base mode when binaries are missing.
        for title in ("Blu-ray", "Profiles", "FFmpeg"):
            index = self._tab_index(title)
            if index >= 0:
                visible = self.advanced_mode or (
                    title == "FFmpeg" and missing_bins)
                self.tabs.setTabVisible(index, visible)
        self.update_avisynth_tab_visibility(
            hasattr(self, "chk_avisynth") and self.chk_avisynth.isChecked())
        if hasattr(self, "btn_advanced"):
            self.btn_advanced.setText(
                "Hide advanced options" if self.advanced_mode
                else "Advanced options")
        if hasattr(self, "action_advanced"):
            self.action_advanced.blockSignals(True)
            self.action_advanced.setChecked(self.advanced_mode)
            self.action_advanced.blockSignals(False)

    # ------------------------------------------------------------------ #
    # Tabs
    # ------------------------------------------------------------------ #
    def build_video_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setContentsMargins(6, 4, 6, 4)
        lay.setSpacing(6)

        profile_row = QHBoxLayout()
        profile_row.setSpacing(6)
        profile_label = QLabel("Device profile:")
        self.cmb_device_profile = QComboBox()
        self._device_profiles = {}
        for label, settings in device_profile_entries():
            data_value = "" if str(label).strip().lower() in (
                "personalizzato", "custom") else label
            self.cmb_device_profile.addItem(label, data_value)
            self._device_profiles[label] = settings
        self.cmb_device_profile.setToolTip(
            "Applica un profilo di destinazione (preset, qualità, container, "
            "audio, dimensioni). Scegli 'Personalizzato' per non applicare "
            "alcun profilo.")
        self.cmb_device_profile.setAccessibleName("Profilo dispositivo")
        self.cmb_device_profile.setMinimumWidth(180)
        profile_label.setBuddy(self.cmb_device_profile)
        profile_row.addWidget(profile_label)
        profile_row.addWidget(self.cmb_device_profile)
        profile_row.addSpacing(10)
        self.source_box = QGroupBox("Source file")
        self.source_box.setVisible(False)
        self.lbl_source_summary = QLabel("No file loaded")
        self.lbl_source_summary.setWordWrap(False)
        self.lbl_source_summary.setSizePolicy(
            QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        profile_row.addWidget(self.lbl_source_summary, 1)
        lay.addLayout(profile_row)

        columns = QHBoxLayout()
        columns.setSpacing(6)
        left = QVBoxLayout()
        left.setSpacing(4)
        right = QVBoxLayout()
        right.setSpacing(4)

        # --- left column: video encoding + filters ----------------------
        vg = QGroupBox("Video encoding")
        gl = QGridLayout(vg)
        gl.setContentsMargins(6, 3, 6, 3)
        gl.setVerticalSpacing(1)
        gl.setHorizontalSpacing(5)
        gl.addWidget(QLabel("Process with:"), 0, 0)
        self.cmb_processor = QComboBox()
        self.cmb_processor.addItem("FFmpeg (filters and encoding)", "ffmpeg")
        self.cmb_processor.addItem("AviSynth+ (script and filters)", "avisynth")
        self.cmb_processor.setToolTip(
            "Choose the video processing engine. AviSynth+ enables the "
            "AviSynth+ tab with its script editor and filters.")
        gl.addWidget(self.cmb_processor, 0, 1, 1, 3)

        gl.addWidget(QLabel("Video encoder:"), 1, 0)
        self.cmb_external_encoder = QComboBox()
        self.cmb_external_encoder.addItem("FFmpeg (internal)", "")
        self.cmb_external_encoder.addItem("x264 CLI (external)", "x264")
        self.cmb_external_encoder.addItem("x265 CLI (external)", "x265")
        self.cmb_external_encoder.setToolTip(
            "Explicitly select an external encoder. FFmpeg/AviSynth decode "
            "the video and pipe Y4M frames to the selected CLI encoder.")
        gl.addWidget(self.cmb_external_encoder, 1, 1)
        gl.addWidget(QLabel("Preset:"), 1, 2)
        self.cmb_preset = QComboBox()
        self.cmb_preset.setToolTip("Video encoding preset / profile")
        gl.addWidget(self.cmb_preset, 1, 3)

        gl.addWidget(QLabel("Mode:"), 2, 0)
        self.cmb_mode = QComboBox()
        self.cmb_mode.setToolTip(
            "Quality (CRF) targets a visual quality, bitrate modes target a "
            "size, and copy/remux/audio-only avoid re-encoding")
        for label, mid in (
                ("Quality (CRF)", "crf"),
                ("1-pass bitrate", "bitrate1"),
                ("2-pass bitrate", "bitrate2"),
                ("Copy video", "copy"),
                ("Remux (copy all)", "remux"),
                ("Audio only", "audio")):
            self.cmb_mode.addItem(label, mid)
        gl.addWidget(self.cmb_mode, 2, 1)
        gl.addWidget(QLabel("HW accel:"), 2, 2)
        self.cmb_hw = QComboBox()
        self.cmb_hw.setToolTip(
            "Hardware accelerated encoders actually present in your ffmpeg build")
        gl.addWidget(self.cmb_hw, 2, 3)
        self.populate_hw()

        gl.addWidget(QLabel("HW decode:"), 3, 0)
        self.cmb_hwaccel = QComboBox()
        for label, value in hwaccel_entries():
            self.cmb_hwaccel.addItem(label, value)
        self.cmb_hwaccel.setToolTip(
            "Decodifica hardware opzionale; può richiedere driver/GPU "
            "compatibili; non usata per audio-only/remux")
        self.cmb_hwaccel.setAccessibleName("Decodifica hardware")
        gl.addWidget(self.cmb_hwaccel, 3, 1, 1, 3)

        self.lbl_quality = QLabel("Quality:")
        gl.addWidget(self.lbl_quality, 4, 0)
        self.sld_quality = QSlider(Qt.Orientation.Horizontal)
        self.sld_quality.setRange(0, 51)
        self.sld_quality.setValue(23)
        gl.addWidget(self.sld_quality, 4, 1, 1, 2)
        self.spin_quality = QSpinBox()
        self.spin_quality.setRange(0, 51)
        self.spin_quality.setValue(23)
        gl.addWidget(self.spin_quality, 4, 3)

        gl.addWidget(QLabel("Bitrate:"), 5, 0)
        bitrate_row = QHBoxLayout()
        bitrate_row.setSpacing(3)
        self.inp_bitrate = QLineEdit("2000")
        self.inp_bitrate.setValidator(QIntValidator(0, 100000, self))
        self.inp_bitrate.setToolTip("Target video bitrate in kbit/s")
        bitrate_row.addWidget(self.inp_bitrate, 1)
        bitrate_row.addWidget(QLabel("kbit/s"))
        gl.addLayout(bitrate_row, 5, 1)
        gl.addWidget(QLabel("Target MB:"), 5, 2)
        target_row = QHBoxLayout()
        target_row.setSpacing(3)
        self.inp_cds = QLineEdit("700")
        self.inp_cds.setValidator(QIntValidator(0, 100000, self))
        self.inp_cds.setToolTip("Desired total file size in MB")
        target_row.addWidget(self.inp_cds, 1)
        self.btn_calc = QPushButton("Calculate")
        self.btn_calc.setToolTip(
            "Compute the video bitrate from the target size and audio bitrates")
        target_row.addWidget(self.btn_calc)
        gl.addLayout(target_row, 5, 3)

        gl.addWidget(QLabel("FPS:"), 6, 0)
        self.cmb_framerate = QComboBox()
        self.cmb_framerate.setEditable(True)
        self.cmb_framerate.setToolTip(
            "Output frame rate (\"automatic\" keeps the source rate)")
        self.cmb_framerate.addItems(
            ["automatic", "23.976", "24", "25", "29.97", "30", "50",
             "59.94", "60"])
        self.cmb_framerate.setCurrentIndex(0)
        gl.addWidget(self.cmb_framerate, 6, 1)
        gl.addWidget(QLabel("Frames:"), 6, 2)
        self.inp_vframes = QLineEdit()
        self.inp_vframes.setValidator(QIntValidator(0, 999999999, self))
        self.inp_vframes.setToolTip(
            "Maximum number of frames to encode (empty = all frames)")
        gl.addWidget(self.inp_vframes, 6, 3)

        gl.addWidget(QLabel("Trim:"), 7, 0)
        trim_row = QHBoxLayout()
        trim_row.setSpacing(3)
        self.inp_trim_start = QLineEdit()
        self.inp_trim_start.setPlaceholderText("start (HH:MM:SS)")
        self.inp_trim_start.setToolTip("Start time (HH:MM:SS or seconds)")
        trim_row.addWidget(self.inp_trim_start, 1)
        self.inp_trim_end = QLineEdit()
        self.inp_trim_end.setPlaceholderText("end (HH:MM:SS)")
        self.inp_trim_end.setToolTip("End time (HH:MM:SS or seconds)")
        trim_row.addWidget(self.inp_trim_end, 1)
        gl.addLayout(trim_row, 7, 1, 1, 3)

        self.chk_deinterlace = QCheckBox("Deinterlace")
        self.chk_deinterlace.setToolTip("Deinterlace interlaced video (yadif)")
        gl.addWidget(self.chk_deinterlace, 8, 0, 1, 2)
        self.chk_chapters = QCheckBox("Chapters")
        self.chk_chapters.setToolTip("Copy the chapters from the source")
        gl.addWidget(self.chk_chapters, 8, 2, 1, 1)
        self.chk_metadata = QCheckBox("Metadata")
        self.chk_metadata.setToolTip("Copy the global metadata from the source")
        gl.addWidget(self.chk_metadata, 8, 3, 1, 1)

        self.chk_nomux = QCheckBox("Separate streams")
        self.chk_nomux.setToolTip(
            "Write each stream (video, per-track audio, per-track subtitle) "
            "to its own file instead of muxing them into one container")
        gl.addWidget(self.chk_nomux, 9, 0, 1, 2)
        self.chk_keep_generated = QCheckBox("Keep generated files")
        self.chk_keep_generated.setToolTip(
            "Keep generated video, audio, subtitle and intermediate files in "
            "a folder named after the input file")
        gl.addWidget(self.chk_keep_generated, 9, 2, 1, 2)

        self.lbl_mode_warning = QLabel("")
        self.lbl_mode_warning.setWordWrap(True)
        gl.addWidget(self.lbl_mode_warning, 10, 0, 1, 4)
        gl.setColumnStretch(1, 1)
        gl.setColumnStretch(3, 1)
        left.addWidget(vg)

        fg = QGroupBox("Filtri")
        fl = QGridLayout(fg)
        fl.setContentsMargins(6, 4, 6, 4)
        fl.setVerticalSpacing(2)
        fl.setHorizontalSpacing(5)
        fl.addWidget(QLabel("Denoise:"), 0, 0)
        self.cmb_denoise = QComboBox()
        for label, value in denoise_entries():
            self.cmb_denoise.addItem(label, value)
        self.cmb_denoise.setToolTip(
            "Riduzione rumore video (denoise) applicata prima della codifica")
        self.cmb_denoise.setAccessibleName("Denoise")
        fl.addWidget(self.cmb_denoise, 0, 1)
        self.chk_deband = QCheckBox("Deband (gradienti)")
        self.chk_deband.setToolTip(
            "Riduce il banding nei gradienti (filtro deband)")
        self.chk_deband.setAccessibleName("Deband")
        fl.addWidget(self.chk_deband, 0, 2, 1, 2)
        fl.addWidget(QLabel("LUT:"), 1, 0)
        self.inp_lut = QLineEdit()
        self.inp_lut.setPlaceholderText(".cube / .3dl")
        self.inp_lut.setToolTip(
            "File LUT 3D opzionale (.cube/.3dl) applicato con lut3d")
        self.inp_lut.setAccessibleName("File LUT")
        self.btn_lut_browse = QPushButton("...")
        self.btn_lut_browse.setMinimumWidth(32)
        self.btn_lut_browse.setToolTip("Scegli un file LUT (.cube/.3dl)")
        self.btn_lut_browse.setAccessibleName("Sfoglia LUT")
        self.btn_lut = self.btn_lut_browse
        self.btn_browse_lut = self.btn_lut_browse
        self.btn_lut_browse.clicked.connect(self.choose_lut_file)
        fl.addWidget(self.inp_lut, 1, 1, 1, 2)
        fl.addWidget(self.btn_lut_browse, 1, 3)
        fl.setColumnStretch(1, 1)
        left.addWidget(fg)
        left.addStretch(1)

        # --- right column: resize, HDR, quality -------------------------
        rg = QGroupBox("Resize / crop")
        rl = QGridLayout(rg)
        rl.setContentsMargins(6, 4, 6, 4)
        rl.setVerticalSpacing(2)
        rl.setHorizontalSpacing(5)
        top_resize = QHBoxLayout()
        top_resize.setSpacing(4)
        self.chk_resize = QCheckBox("Resize / crop")
        self.chk_resize.setChecked(True)
        self.chk_resize.setToolTip("Enable resize and crop of the video")
        top_resize.addWidget(self.chk_resize)
        top_resize.addStretch(1)
        self.btn_autocrop = QPushButton("Auto crop")
        self.btn_autocrop.setToolTip("Detect black borders with ffmpeg cropdetect")
        top_resize.addWidget(self.btn_autocrop)
        rl.addLayout(top_resize, 0, 0, 1, 3)
        self.inp_width = QLineEdit()
        self.inp_width.setValidator(QIntValidator(1, 99999, self))
        self.inp_width.setToolTip("Target width in pixels")
        self.inp_height = QLineEdit()
        self.inp_height.setValidator(QIntValidator(1, 99999, self))
        self.inp_height.setToolTip("Target height in pixels")
        self.cmb_mod = QComboBox()
        self.cmb_mod.addItems(["2", "4", "8", "16", "32"])
        self.cmb_mod.setCurrentText("16")
        self.cmb_mod.setToolTip("Dimension modulus used to round the size")
        wrow = QHBoxLayout()
        wrow.setSpacing(3)
        wrow.addWidget(QLabel("Size:"))
        wrow.addWidget(self.inp_width, 1)
        wrow.addWidget(QLabel("x"))
        wrow.addWidget(self.inp_height, 1)
        wrow.addWidget(QLabel("MOD:"))
        wrow.addWidget(self.cmb_mod)
        rl.addLayout(wrow, 1, 0, 1, 3)
        self.sld_trackwidth = QSlider(Qt.Orientation.Horizontal)
        self.sld_trackwidth.setRange(10, 200)
        self.sld_trackwidth.setValue(100)
        self.sld_trackwidth.setToolTip("Resize percentage (100% = original size)")
        rl.addWidget(QLabel("Size %:"), 2, 0)
        rl.addWidget(self.sld_trackwidth, 2, 1)
        self.inp_dar = QLineEdit()
        self.inp_dar.setReadOnly(True)
        self.inp_dar.setPlaceholderText("DAR")
        self.inp_dar.setToolTip("Display aspect ratio of the output size")
        self.inp_dar.setMaximumWidth(62)
        rl.addWidget(self.inp_dar, 2, 2)
        rl.addWidget(QLabel("Crop:"), 3, 0)
        croprow = QHBoxLayout()
        croprow.setSpacing(2)
        self.inp_leftcrop = QLineEdit("0")
        self.inp_rightcrop = QLineEdit("0")
        self.inp_topcrop = QLineEdit("0")
        self.inp_bottomcrop = QLineEdit("0")
        for e, tip in ((self.inp_leftcrop, "Crop pixels from the left"),
                       (self.inp_rightcrop, "Crop pixels from the right"),
                       (self.inp_topcrop, "Crop pixels from the top"),
                       (self.inp_bottomcrop, "Crop pixels from the bottom")):
            e.setValidator(QIntValidator(0, 99999, self))
            e.setToolTip(tip)
            e.setMinimumWidth(24)
            e.setMaximumWidth(40)
        for wdg, lbl in ((self.inp_leftcrop, "L"), (self.inp_rightcrop, "R"),
                         (self.inp_topcrop, "T"), (self.inp_bottomcrop, "B")):
            croprow.addWidget(wdg)
            croprow.addWidget(QLabel(lbl))
        rl.addLayout(croprow, 3, 1, 1, 2)
        right.addWidget(rg)

        hg = QGroupBox("HDR / Color")
        hl = QGridLayout(hg)
        hl.setContentsMargins(6, 4, 6, 4)
        hl.setVerticalSpacing(2)
        hl.setHorizontalSpacing(5)
        hl.addWidget(QLabel("Mode:"), 0, 0)
        self.cmb_hdr = QComboBox()
        self.cmb_hdr.addItems(HDR_MODES)
        self.cmb_hdr.setToolTip(
            "HDR10 / HLG: 10-bit BT.2020 with PQ/HLG.\n"
            "HDR10+: needs a JSON metadata file.\n"
            "Dolby Vision: re-encodes using the source DV RPU (dovi_tool).")
        hl.addWidget(self.cmb_hdr, 0, 1, 1, 2)
        hl.addWidget(QLabel("HDR10+ file:"), 1, 0)
        self.inp_hdr_meta = QLineEdit()
        self.inp_hdr_meta.setToolTip("HDR10+ JSON metadata file")
        self.btn_hdr_meta = QPushButton("...")
        self.btn_hdr_meta.setMinimumWidth(32)
        self.btn_hdr_meta.setToolTip("Browse for the HDR10+ JSON file")
        self.btn_hdr_meta.setAccessibleName("Sfoglia metadati HDR10+")
        row = QHBoxLayout()
        row.setSpacing(3)
        row.addWidget(self.inp_hdr_meta, 1)
        row.addWidget(self.btn_hdr_meta)
        hl.addLayout(row, 1, 1, 1, 2)
        hl.addWidget(QLabel("Master display:"), 2, 0)
        self.inp_masterdisplay = QLineEdit()
        self.inp_masterdisplay.setToolTip("x265 master-display metadata (BT.2020/P3)")
        hl.addWidget(self.inp_masterdisplay, 2, 1, 1, 2)
        hl.addWidget(QLabel("MaxCLL/FALL:"), 3, 0)
        self.inp_maxcll = QLineEdit()
        self.inp_maxcll.setToolTip("MaxCLL,MaxFALL in nits, e.g. 1000,400")
        hl.addWidget(self.inp_maxcll, 3, 1, 1, 2)
        self.lbl_hdrinfo = QLabel("")
        self.lbl_hdrinfo.setWordWrap(True)
        self.lbl_hdrinfo.setVisible(False)
        hl.addWidget(self.lbl_hdrinfo, 4, 0, 1, 3)
        hl.setColumnStretch(1, 1)
        right.addWidget(hg)

        qg = QGroupBox("Qualità / analisi")
        ql = QGridLayout(qg)
        ql.setContentsMargins(6, 4, 6, 4)
        ql.setVerticalSpacing(2)
        ql.setHorizontalSpacing(5)
        ql.addWidget(QLabel("Metrica:"), 0, 0)
        self.cmb_quality_metric = QComboBox()
        for label, value in quality_metric_entries():
            self.cmb_quality_metric.addItem(label, value)
        self.cmb_quality_metric.setToolTip(
            "Metrica per Misura qualità e Misura dopo la codifica "
            "(SSIM, PSNR o VMAF). La CRF adattiva usa sempre VMAF.")
        self.cmb_quality_metric.setAccessibleName("Metrica qualità")
        ql.addWidget(self.cmb_quality_metric, 0, 1)
        self.chk_quality_auto = QCheckBox("Misura dopo la codifica")
        self.chk_quality_auto.setToolTip(
            "Esegue automaticamente la misura di qualità al termine "
            "dell'encode")
        self.chk_quality_auto.setAccessibleName("Misura qualità automatica")
        ql.addWidget(self.chk_quality_auto, 0, 2)
        self.btn_quality_measure = QPushButton("Misura qualità")
        self.btn_quality_measure.setToolTip(
            "Misura SSIM/PSNR/VMAF tra sorgente e output corrente")
        self.btn_quality_measure.setAccessibleName("Misura qualità output")
        self.btn_adaptive_crf = QPushButton("Calcola CRF")
        self.btn_adaptive_crf.setToolTip(
            "Esegue un breve campione e cerca il CRF che raggiunge il target "
            "VMAF")
        self.btn_adaptive_crf.setAccessibleName("Calcola CRF adattiva")
        acts = QHBoxLayout()
        acts.setSpacing(3)
        acts.addWidget(self.btn_quality_measure)
        acts.addWidget(self.btn_adaptive_crf)
        self.chk_adaptive_crf = QCheckBox("CRF adattiva (target VMAF)")
        self.chk_adaptive_crf.setChecked(True)
        self.chk_adaptive_crf.setToolTip(
            "Abilita i controlli di ricerca CRF adattiva. La ricerca usa "
            "sempre VMAF, indipendentemente dalla metrica selezionata sopra.")
        self.chk_adaptive_crf.setAccessibleName("CRF adattiva")
        self.chk_adaptive_crf.toggled.connect(self.on_adaptive_crf_toggled)
        ql.addWidget(self.chk_adaptive_crf, 1, 0, 1, 3)
        ql.addWidget(QLabel("Target VMAF:"), 2, 0)
        self.spin_vmaf_target = QDoubleSpinBox()
        self.spin_vmaf_target.setRange(50.0, 100.0)
        self.spin_vmaf_target.setDecimals(1)
        self.spin_vmaf_target.setSingleStep(0.5)
        self.spin_vmaf_target.setValue(95.0)
        self.spin_vmaf_target.setSuffix(" VMAF")
        self.spin_vmaf_target.setToolTip(
            "Valore VMAF target per la ricerca CRF adattiva (50-100)")
        self.spin_vmaf_target.setAccessibleName("Target VMAF")
        ql.addWidget(self.spin_vmaf_target, 2, 1)
        ql.setColumnStretch(1, 1)
        ql.addLayout(acts, 3, 0, 1, 3)
        self.lbl_quality_result = QLabel("")
        self.lbl_quality_result.setWordWrap(True)
        self.lbl_quality_result.setTextInteractionFlags(
            Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lbl_quality_result.setToolTip(
            "Risultato dell'ultima misura di qualità")
        self.lbl_quality_result.setVisible(False)
        ql.addWidget(self.lbl_quality_result, 4, 0, 1, 3)
        right.addWidget(qg)
        right.addStretch(1)

        columns.addLayout(left, 5)
        columns.addLayout(right, 4)
        columns.setStretch(0, 5)
        columns.setStretch(1, 4)
        lay.addLayout(columns, 0)
        lay.addStretch(1)
        for combo in w.findChildren(QComboBox):
            combo.setSizeAdjustPolicy(
                QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(4)
        for edit in w.findChildren(QLineEdit):
            edit.setMinimumWidth(24)
        for label in w.findChildren(QLabel):
            if not label.wordWrap() and label.text():
                label.setMinimumWidth(0)
                label.setSizePolicy(QSizePolicy.Policy.Preferred,
                                     QSizePolicy.Policy.Preferred)
        return w

    def build_avisynth_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(7)
        info = QLabel(
            "AviSynth+ is an executable video source. AutoFFmpeg keeps audio "
            "and subtitles from the original file when it generates a script; "
            "an external .avs script is used as the complete source.")
        info.setWordWrap(True)
        lay.addWidget(info)

        cfg = QGroupBox("AviSynth source")
        gl = QGridLayout(cfg)
        self.chk_avisynth = QCheckBox("Enable AviSynth+ processing")
        self.chk_avisynth.setToolTip(
            "Generate/use an .avs video source before the FFmpeg encoder")
        gl.addWidget(self.chk_avisynth, 0, 0, 1, 3)
        gl.addWidget(QLabel("Source filter:"), 1, 0)
        self.cmb_avs_source = QComboBox()
        self.cmb_avs_source.addItems(
            ["FFVideoSource", "LWLibavVideoSource", "AviSource"])
        self.cmb_avs_source.setToolTip(
            "Function used by the generated template; its plugin must be installed")
        gl.addWidget(self.cmb_avs_source, 1, 1)
        gl.addWidget(QLabel("Filter ownership:"), 1, 2)
        self.cmb_avs_filter_mode = QComboBox()
        self.cmb_avs_filter_mode.addItem("AviSynth script", "script")
        self.cmb_avs_filter_mode.addItem("FFmpeg GUI filters", "ffmpeg")
        self.cmb_avs_filter_mode.addItem("Both (advanced)", "both")
        self.cmb_avs_filter_mode.setToolTip(
            "Avoid duplicate resize/deinterlace processing unless Both is intentional")
        gl.addWidget(self.cmb_avs_filter_mode, 1, 3)
        gl.addWidget(QLabel("External script:"), 2, 0)
        self.inp_avs_path = QLineEdit()
        self.inp_avs_path.setToolTip(
            "Optional existing .avs file. Leave empty to generate one from the editor")
        self.btn_avs_browse = QPushButton("Browse...")
        gl.addWidget(self.inp_avs_path, 2, 1, 1, 2)
        gl.addWidget(self.btn_avs_browse, 2, 3)
        gl.addWidget(QLabel("Plugin paths:"), 3, 0)
        self.inp_avs_plugins = QLineEdit()
        self.inp_avs_plugins.setPlaceholderText("path1.dll;path2.dll")
        self.inp_avs_plugins.setToolTip("Optional DLL paths, separated by ;")
        self.inp_avs_plugins.setText(";".join(default_avisynth_plugin_paths()))
        gl.addWidget(self.inp_avs_plugins, 3, 1, 1, 3)
        lay.addWidget(cfg)

        self.txt_avs = QPlainTextEdit()
        self.txt_avs.setFont(monospace_font())
        self.txt_avs.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.txt_avs.setPlaceholderText(
            "Use {{INPUT}}, {{SOURCE_FILTER}}, {{PLUGIN_LOADS}} and "
            "{{VIDEO_FILTERS}} in a generated script")
        lay.addWidget(self.txt_avs, 1)
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Insert filter:"))
        self.cmb_avs_filter = QComboBox()
        self.cmb_avs_filter.setEditable(True)
        self.cmb_avs_filter.setInsertPolicy(QComboBox.InsertPolicy.NoInsert)
        self.cmb_avs_filter.lineEdit().setPlaceholderText(
            "Filter name or AviSynth line")
        self.cmb_avs_filter.setToolTip(
            "Choose a preset or type a custom filter, for example "
            "TemporalDegrain2 or TemporalDegrain2()")
        for name, snippet in AVS_FILTERS:
            self.cmb_avs_filter.addItem(name, snippet)
        self.btn_avs_insert_filter = QPushButton("Insert")
        filter_row.addWidget(self.cmb_avs_filter, 1)
        filter_row.addWidget(self.btn_avs_insert_filter)
        lay.addLayout(filter_row)
        row = QHBoxLayout()
        self.btn_avs_template = QPushButton("Generate template")
        self.btn_avs_load = QPushButton("Load script")
        self.btn_avs_save = QPushButton("Save script")
        self.btn_avs_validate = QPushButton("Validate")
        self.btn_avs_preview = QPushButton("Preview")
        for button in (self.btn_avs_template, self.btn_avs_load,
                       self.btn_avs_save, self.btn_avs_validate,
                       self.btn_avs_preview, self.cmb_avs_filter,
                       self.btn_avs_insert_filter):
            row.addWidget(button)
        row.addStretch(1)
        self.lbl_avs_status = QLabel("Disabled")
        row.addWidget(self.lbl_avs_status)
        lay.addLayout(row)
        self.btn_avs_browse.clicked.connect(self.choose_avs_script)
        self.btn_avs_template.clicked.connect(self.generate_avs_template)
        self.btn_avs_load.clicked.connect(self.load_avs_script)
        self.btn_avs_save.clicked.connect(self.save_avs_script)
        self.btn_avs_validate.clicked.connect(self.validate_avs)
        self.btn_avs_preview.clicked.connect(self.preview)
        self.btn_avs_insert_filter.clicked.connect(self.insert_avs_filter)
        self.chk_avisynth.toggled.connect(self.on_avisynth_toggled)
        self.txt_avs.textChanged.connect(lambda: self.schedule_command_refresh())
        self.inp_avs_path.textChanged.connect(lambda: self.schedule_command_refresh())
        self.generate_avs_template()
        self.on_avisynth_toggled(False)
        return w

    def insert_avs_filter(self):
        name = self.cmb_avs_filter.currentText().strip()
        snippet = self.cmb_avs_filter.currentData() or ""
        current_index = self.cmb_avs_filter.currentIndex()
        current_name = (self.cmb_avs_filter.itemText(current_index)
                        if current_index >= 0 else "")
        if name != current_name:
            snippet = ""
        if not snippet and name:
            if name.startswith("src ="):
                snippet = name
            elif name.startswith("src."):
                snippet = "src = " + name
            elif "(" in name and name.endswith(")"):
                snippet = "src = src." + name
            else:
                snippet = f"src = src.{name}()"
            self.cmb_avs_filter.addItem(name, snippet)
            self.cmb_avs_filter.setCurrentIndex(
                self.cmb_avs_filter.count() - 1)
        if snippet:
            self.txt_avs.insertPlainText("\n" + snippet + "\n")
            self.lbl_avs_status.setText("Filter inserted")

    def generate_avs_template(self):
        if not self.txt_avs.toPlainText().strip() or \
                self.sender() == self.btn_avs_template:
            self.txt_avs.setPlainText(
                '# AutoFFmpegGui AviSynth+ script\n'
                '# Replace/add filters below as needed.\n'
                '{{PLUGIN_LOADS}}\n'
                'src = {{SOURCE_FILTER}}("{{INPUT}}")\n'
                '{{VIDEO_FILTERS}}\n'
                'src\n')
        self.lbl_avs_status.setText("Template ready")

    def on_avisynth_toggled(self, enabled):
        for widget in (self.cmb_avs_source, self.cmb_avs_filter_mode,
                       self.inp_avs_path, self.btn_avs_browse,
                       self.inp_avs_plugins, self.txt_avs,
                       self.btn_avs_template, self.btn_avs_load,
                       self.btn_avs_save, self.btn_avs_validate,
                       self.btn_avs_preview):
            widget.setEnabled(enabled)
        self.lbl_avs_status.setText("Enabled" if enabled else "Disabled")
        if hasattr(self, "cmb_processor"):
            target = "avisynth" if enabled else "ffmpeg"
            index = self.cmb_processor.findData(target)
            if index >= 0 and self.cmb_processor.currentIndex() != index:
                self.cmb_processor.blockSignals(True)
                self.cmb_processor.setCurrentIndex(index)
                self.cmb_processor.blockSignals(False)
        self.update_avisynth_tab_visibility(enabled)
        self.schedule_command_refresh()

    def update_avisynth_tab_visibility(self, enabled):
        """Show AviSynth controls only when AviSynth is the selected engine."""
        if not hasattr(self, "tabs"):
            return
        index = self._tab_index("AviSynth+")
        if index < 0:
            return
        self.tabs.setTabVisible(index, bool(enabled))
        if not enabled and self.tabs.currentIndex() == index:
            self.tabs.setCurrentIndex(0)

    def on_processor_changed(self):
        enabled = self.cmb_processor.currentData() == "avisynth"
        if self.chk_avisynth.isChecked() != enabled:
            self.chk_avisynth.setChecked(enabled)
        else:
            self.update_avisynth_tab_visibility(enabled)
            self.schedule_command_refresh()

    def choose_avs_script(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "Open AviSynth script", self.lastdir,
            "AviSynth scripts (*.avs);;All files (*.*)")
        if f:
            self.inp_avs_path.setText(f)
            self.load_avs_script()

    def load_avs_script(self):
        path = self.get_text(self.inp_avs_path).strip()
        if not path:
            return
        try:
            with open(path, encoding="utf-8", errors="replace") as fh:
                self.txt_avs.setPlainText(fh.read())
            self.lbl_avs_status.setText(f"Loaded {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, self._dialog_title("AviSynth+"),
                                f"Could not load script: {exc}")

    def save_avs_script(self):
        path = self.get_text(self.inp_avs_path).strip()
        if not path:
            path, _ = QFileDialog.getSaveFileName(
                self, "Save AviSynth script", self.lastdir,
                "AviSynth scripts (*.avs);;All files (*.*)")
        if not path:
            return
        try:
            Path(path).write_text(self.txt_avs.toPlainText(), encoding="utf-8")
            self.inp_avs_path.setText(path)
            self.lbl_avs_status.setText(f"Saved {Path(path).name}")
        except OSError as exc:
            QMessageBox.warning(self, self._dialog_title("AviSynth+"),
                                f"Could not save script: {exc}")

    def validate_avs(self):
        if not self.chk_avisynth.isChecked():
            self.lbl_avs_status.setText("Disabled")
            return
        text = self.txt_avs.toPlainText().strip()
        path = self.get_text(self.inp_avs_path).strip()
        if path and not os.path.exists(path):
            self.lbl_avs_status.setText("Script path does not exist")
            return
        if not text and not path:
            self.lbl_avs_status.setText("Script is empty")
            return
        self.lbl_avs_status.setText(
            "Syntax is evaluated by AviSynth/FFmpeg at preview or encode time")
        self.log("[avisynth] script structure accepted; runtime validation deferred")

    def build_bluray_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        info = QLabel(
            "Blu-ray sources use FFmpeg's libbluray protocol. Choose an ISO or "
            "BDMV folder, then select a playlist/title before analyzing it.")
        info.setWordWrap(True)
        lay.addWidget(info)
        form = QFormLayout()
        row = QHBoxLayout()
        self.inp_bluray_path = QLineEdit()
        self.inp_bluray_path.setToolTip("ISO image or folder containing BDMV")
        self.btn_bluray_choose = QPushButton("Browse...")
        row.addWidget(self.inp_bluray_path, 1)
        row.addWidget(self.btn_bluray_choose)
        form.addRow("Source:", row)
        self.cmb_bluray_titles = QComboBox()
        self.cmb_bluray_titles.addItem("Automatic playlist", -1)
        self.cmb_bluray_titles.currentIndexChanged.connect(
            lambda *_: hasattr(self, "spin_bluray_playlist") and
            self.spin_bluray_playlist.setValue(
                self.cmb_bluray_titles.currentData() or -1))
        form.addRow("Detected title:", self.cmb_bluray_titles)
        self.spin_bluray_playlist = QSpinBox()
        self.spin_bluray_playlist.setRange(-1, 99999)
        self.spin_bluray_playlist.setValue(-1)
        self.spin_bluray_playlist.setSpecialValueText("Automatic")
        form.addRow("Playlist:", self.spin_bluray_playlist)
        self.spin_bluray_angle = QSpinBox()
        self.spin_bluray_angle.setRange(0, 254)
        self.spin_bluray_angle.setSpecialValueText("Default")
        form.addRow("Angle:", self.spin_bluray_angle)
        self.spin_bluray_chapter = QSpinBox()
        self.spin_bluray_chapter.setRange(1, 65534)
        self.spin_bluray_chapter.setValue(1)
        form.addRow("Chapter:", self.spin_bluray_chapter)
        lay.addLayout(form)
        buttons = QHBoxLayout()
        self.btn_bluray_scan = QPushButton("Scan playlists")
        self.btn_bluray_analyze = QPushButton("Use and analyze")
        buttons.addWidget(self.btn_bluray_scan)
        buttons.addWidget(self.btn_bluray_analyze)
        buttons.addStretch(1)
        lay.addLayout(buttons)
        self.txt_bluray_info = QPlainTextEdit()
        self.txt_bluray_info.setReadOnly(True)
        self.txt_bluray_info.setPlaceholderText(
            "Playlist scan details and libbluray diagnostics appear here.")
        lay.addWidget(self.txt_bluray_info, 1)
        self.btn_bluray_choose.clicked.connect(self.choose_bluray_source)
        self.btn_bluray_scan.clicked.connect(self.scan_bluray_source)
        self.btn_bluray_analyze.clicked.connect(self.use_bluray_source)
        return w

    def choose_bluray_source(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Open Blu-ray ISO", self.lastdir,
            "Blu-ray image (*.iso);;All files (*.*)")
        if not path:
            path = QFileDialog.getExistingDirectory(
                self, "Open Blu-ray BDMV folder", self.lastdir)
        if path:
            self.set_bluray_source(path)

    def set_bluray_source(self, path):
        if not is_bluray_path(path):
            QMessageBox.warning(self._dialog_title("Blu-ray"),
                                "Select an ISO or a folder containing BDMV.")
            return
        self.bluray_enabled = True
        self._crop_generation += 1
        self.set_advanced_mode(True)
        index = self._tab_index("Blu-ray")
        if index >= 0:
            self.tabs.setCurrentIndex(index)
        self.inp_bluray_path.setText(path)
        self.inp_input.setText(f"Blu-ray: {path}")
        self.inputfile = path
        self.lastdir = os.path.dirname(path) if os.path.isfile(path) else path
        self._add_recent_file(path)
        if not self.output_user_locked:
            self._sync_auto_output(force=True)
        self._update_effective_output()
        self.scan_bluray_source()

    def scan_bluray_source(self, wait=False):
        path = self.get_text(self.inp_bluray_path).strip()
        if not path:
            return None
        if self.bluray_thread is not None and self.bluray_thread.isRunning():
            try:
                self.bluray_thread.cancel()
            except Exception:
                pass
        self._bluray_generation += 1
        token = self._bluray_generation
        worker = BlurayScanWorker(path, token=token, parent=self)
        worker.done.connect(self._on_bluray_scan_done)
        worker.finished.connect(self._on_bluray_thread_finished)
        self._track_worker(worker)
        self.bluray_thread = worker
        if hasattr(self, "btn_bluray_scan"):
            self.btn_bluray_scan.setEnabled(False)
        if hasattr(self, "txt_bluray_info"):
            self.txt_bluray_info.setPlainText("Scansione Blu-ray in corso...")
        worker.start()
        if wait:
            worker.wait(65000)
            if self.qapp is not None:
                self.qapp.processEvents()
        return worker

    def _apply_bluray_scan(self, result):
        if not isinstance(result, dict):
            result = {"ok": False, "error": "invalid scan result",
                      "raw": "", "titles": []}
        text = result.get("raw") or result.get("error") or "No metadata returned."
        self.txt_bluray_info.setPlainText(text)
        self.cmb_bluray_titles.blockSignals(True)
        self.cmb_bluray_titles.clear()
        self.cmb_bluray_titles.addItem("Automatic playlist", -1)
        for title in result.get("titles", []):
            label = f"Playlist {title['playlist']}"
            if title.get("duration"):
                label += f" ({title['duration']})"
            if title.get("chapters"):
                label += f", {title['chapters']} chapters"
            self.cmb_bluray_titles.addItem(label, title["playlist"])
        self.cmb_bluray_titles.blockSignals(False)
        if result.get("ok"):
            self.log("[bluray] libbluray scan completed")
        else:
            self.log(f"[bluray] scan failed: {result.get('error', 'unknown error')}")

    def _on_bluray_scan_done(self, result):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._bluray_generation:
            return
        self._apply_bluray_scan(result)

    def _on_bluray_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.bluray_thread is worker:
            self.bluray_thread = None
        if hasattr(self, "btn_bluray_scan"):
            self.btn_bluray_scan.setEnabled(True)

    def use_bluray_source(self):
        path = self.get_text(self.inp_bluray_path).strip()
        if not path:
            self.choose_bluray_source()
            return
        self.set_bluray_source(path)
        self.analyze_async()

    def build_encoder_options_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        info = QLabel(
            "Configure codec-specific options like MeGUI/StaxRip. Empty values "
            "keep defaults; unsupported options are disabled for the selected "
            "external encoder. The custom row accepts any FFmpeg option.")
        info.setWordWrap(True)
        lay.addWidget(info)
        row = QHBoxLayout()
        row.addWidget(QLabel("Profile family:"))
        self.cmb_encoder_family = QComboBox()
        self.cmb_encoder_family.addItems(
            ["x264", "x265", "x266", "av1", "vp9", "xvid", "mpeg4",
             "mpeg2", "wmv", "prores", "dnxhd", "ffv1"])
        self.cmb_encoder_family.setEnabled(False)
        self.cmb_encoder_family.setToolTip(
            "Selected automatically from the active video profile")
        row.addWidget(self.cmb_encoder_family)
        self.btn_encoder_catalog = QPushButton("Load catalog")
        self.btn_encoder_clear = QPushButton("Clear overrides")
        row.addWidget(self.btn_encoder_catalog)
        row.addWidget(self.btn_encoder_clear)
        row.addStretch(1)
        lay.addLayout(row)
        self.tbl_encoder_options = QTableWidget(0, 4)
        self.tbl_encoder_options.setHorizontalHeaderLabels(
            ["Group", "Option", "Value", "Description"])
        self.tbl_encoder_options.horizontalHeader().setSectionResizeMode(
            0, QHeaderView.ResizeMode.ResizeToContents)
        self.tbl_encoder_options.horizontalHeader().setSectionResizeMode(
            1, QHeaderView.ResizeMode.Stretch)
        self.tbl_encoder_options.horizontalHeader().setSectionResizeMode(
            2, QHeaderView.ResizeMode.Stretch)
        self.tbl_encoder_options.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch)
        self.tbl_encoder_options.setToolTip(
            "FFmpeg encoder options without the leading dash")
        lay.addWidget(self.tbl_encoder_options, 1)
        self.cmb_encoder_family.currentTextChanged.connect(
            lambda *_: self.load_encoder_catalog())
        self.btn_encoder_catalog.clicked.connect(self.load_encoder_catalog)
        self.btn_encoder_clear.clicked.connect(self.clear_encoder_overrides)
        self.load_encoder_catalog()
        return w

    def load_encoder_catalog(self):
        family = self.get_text(self.cmb_encoder_family)
        current = self.encoder_profile_overrides.get(self._encoder_profile_name)
        if current is None:
            preset = self.current_preset()
            current = {}
            if preset.get("xpreset"):
                current["preset"] = preset["xpreset"]
            raw = list(preset.get("rawargs", []))
            for index, token in enumerate(raw):
                if not token.startswith("-") or token in ("-c:v", "-c"):
                    continue
                key = token.lstrip("-")
                if index + 1 < len(raw) and not raw[index + 1].startswith("-"):
                    current[key] = raw[index + 1]
        catalog = encoder_option_catalog(family)
        self.tbl_encoder_options.setRowCount(0)
        for key, hint in catalog.items():
            row = self.tbl_encoder_options.rowCount()
            self.tbl_encoder_options.insertRow(row)
            spec = ENCODER_OPTION_SPECS.get(family, {}).get(key, {})
            self.tbl_encoder_options.setItem(
                row, 0, QTableWidgetItem(self.encoder_option_group(key)))
            self.tbl_encoder_options.setItem(row, 1, QTableWidgetItem(key))
            widget = self.encoder_option_widget(
                spec, current.get(key, ""))
            external = self.cmb_external_encoder.currentData() or ""
            unsupported = ((external and spec.get("ffmpeg_only")) or
                           (not external and spec.get("external_only")))
            if unsupported:
                widget.setEnabled(False)
                if external:
                    widget.setToolTip(
                        "FFmpeg-only option; disabled for external " + external)
                else:
                    widget.setToolTip(
                        "External-encoder option; disabled for FFmpeg")
            self.tbl_encoder_options.setCellWidget(
                row, 2, widget)
            self.tbl_encoder_options.setItem(
                row, 3, QTableWidgetItem(
                    self.encoder_option_help(key, hint)))
        self.tbl_encoder_options.insertRow(self.tbl_encoder_options.rowCount())
        row = self.tbl_encoder_options.rowCount() - 1
        self.tbl_encoder_options.setItem(row, 0, QTableWidgetItem("Advanced"))
        custom_key = QTableWidgetItem("custom-option")
        custom_key.setToolTip("Replace this name with any FFmpeg option")
        self.tbl_encoder_options.setItem(row, 1, custom_key)
        custom_value = QLineEdit()
        custom_value.setPlaceholderText("value")
        custom_value.textChanged.connect(lambda *_: self.schedule_command_refresh())
        self.tbl_encoder_options.setCellWidget(row, 2, custom_value)
        self.tbl_encoder_options.setItem(row, 3, QTableWidgetItem("Add any FFmpeg option"))

    def encoder_option_group(self, key):
        groups = {
            "rate": {"crf", "qp", "b:v", "bitrate", "maxrate", "bufsize",
                     "qmin", "qmax", "qscale:v", "aq-mode", "aq-strength",
                     "qcomp", "cplxblur", "psy-rd", "psy-rdoq", "cutree",
                     "qpmin", "qpmax", "qpstep", "ratetol", "ipratio", "pbratio"},
            "gop": {"g", "keyint", "min-keyint", "keyint_min", "bf", "bframes",
                    "b-bias", "b-pyramid", "b_strategy", "scenecut", "sc_threshold",
                    "b-adapt", "b-intra", "forced-idr", "open-gop"},
            "analysis": {"me", "me_method", "motion-est", "subme", "subq", "rd",
                          "ref", "refs", "mixed-refs", "partitions", "direct-pred",
                          "rect", "amp", "limit-refs", "limit-modes", "early-skip",
                          "rskip", "rdoq-level", "trellis", "mbd", "fast-pskip"},
            "quality": {"psy", "8x8dct", "weightb", "weightp", "deblock", "sao",
                        "ctu", "min-cu-size", "tu-intra-depth", "tu-inter-depth",
                        "chromaoffset", "coder", "intra_vlc", "context"},
            "performance": {"preset", "tune", "threads", "frame-threads", "wpp",
                             "row-mt", "pmode", "pme", "cpu-used", "deadline"},
            "compatibility": {"profile:v", "profile", "level", "level-idc", "vtag",
                               "nal-hrd", "aud", "slice-max-size", "vendor", "alpha_bits"},
            "advanced": {"x264-params", "x265-params", "svtav1-params", "stats",
                         "x265-stats", "passlogfile", "fastfirstpass", "noise_reduction"},
        }
        return next((name.title() for name, keys in groups.items() if key in keys),
                    "Advanced")

    def encoder_option_help(self, key, hint):
        help_text = {
            "preset": "Speed versus compression efficiency",
            "tune": "Optimize for content or latency",
            "profile:v": "Decoder compatibility profile",
            "crf": "Constant quality; lower is higher quality",
            "bframes": "Maximum consecutive B-frames",
            "ref": "Reference frame count",
            "keyint": "Maximum GOP length in frames",
            "min-keyint": "Minimum GOP length in frames",
            "aq-mode": "Adaptive quantization mode",
            "aq-strength": "Adaptive quantization intensity",
            "cabac": "Enable CABAC entropy coding",
            "sao": "Enable sample adaptive offset",
            "me": "Motion estimation algorithm",
            "subme": "Sub-pixel motion estimation effort",
            "qp": "Constant quantizer value",
            "usage": "AV1 usage mode",
            "cpu-used": "AV1 speed versus quality preset",
            "film-grain": "AV1 film grain synthesis strength",
        }
        return help_text.get(key, f"Encoder option; profile hint: {hint or 'default'}")

    def encoder_option_widget(self, spec, value):
        kind = spec.get("type", "text")
        value = "" if value is None else str(value)
        if kind == "choice":
            widget = QComboBox()
            for choice in spec.get("choices", []):
                widget.addItem(choice or "Profile default", choice)
            idx = widget.findData(value)
            widget.setCurrentIndex(idx if idx >= 0 else 0)
            widget.currentIndexChanged.connect(
                lambda *_: self.schedule_command_refresh())
            return widget
        if kind == "bool":
            widget = QCheckBox("Enabled")
            widget.setTristate(True)
            if value in ("1", "true", "yes", "on"):
                widget.setCheckState(Qt.CheckState.Checked)
            elif value in ("0", "false", "no", "off"):
                widget.setCheckState(Qt.CheckState.Unchecked)
            else:
                widget.setCheckState(Qt.CheckState.PartiallyChecked)
            widget.setToolTip("Partially checked = profile/FFmpeg default")
            widget.stateChanged.connect(lambda *_: self.schedule_command_refresh())
            return widget
        widget = QLineEdit(value)
        widget.setPlaceholderText("Profile default")
        if kind == "int":
            widget.setValidator(QIntValidator(
                int(spec.get("min", -999999)), int(spec.get("max", 999999)),
                widget))
        elif kind == "float":
            widget.setValidator(QDoubleValidator(
                float(spec.get("min", -999999)), float(spec.get("max", 999999)),
                3, widget))
        widget.textChanged.connect(lambda *_: self.schedule_command_refresh())
        return widget

    def clear_encoder_overrides(self):
        for row in range(self.tbl_encoder_options.rowCount()):
            widget = self.tbl_encoder_options.cellWidget(row, 2)
            if isinstance(widget, QComboBox):
                idx = widget.findData("")
                if idx >= 0:
                    widget.setCurrentIndex(idx)
            elif isinstance(widget, QCheckBox):
                widget.setCheckState(Qt.CheckState.PartiallyChecked)
            elif isinstance(widget, QLineEdit):
                widget.clear()
        self.schedule_command_refresh()

    def encoder_options_from_table(self, include_disabled=False):
        values = {}
        for row in range(self.tbl_encoder_options.rowCount()):
            key = self.tbl_encoder_options.item(row, 1)
            widget = self.tbl_encoder_options.cellWidget(row, 2)
            if not key or not widget or not key.text().strip():
                continue
            if not include_disabled and not widget.isEnabled():
                continue
            value = ""
            if isinstance(widget, QComboBox):
                value = str(widget.currentData() or "")
            elif isinstance(widget, QCheckBox):
                if widget.checkState() == Qt.CheckState.Checked:
                    value = "1"
                elif widget.checkState() == Qt.CheckState.Unchecked:
                    value = "0"
            elif isinstance(widget, QLineEdit):
                value = widget.text().strip()
            if value:
                values[key.text().strip()] = value
        return values

    def build_tracks_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)
        info = QLabel(
            "Select the audio and subtitle tracks to keep. For each audio "
            "track you can choose the codec, bitrate, channels and sampling "
            "rate plus its language tag; copy leaves the stream untouched. "
            "The detected language is prefilled and can be overridden.")
        info.setWordWrap(True)
        lay.addWidget(info)

        ag = QGroupBox("Tracks")
        gl2 = QGridLayout(ag)
        gl2.setVerticalSpacing(2)
        gl2.setHorizontalSpacing(6)
        tracks_label = QLabel("Audio:")
        tracks_label.setMinimumWidth(42)
        gl2.addWidget(tracks_label, 0, 0, Qt.AlignmentFlag.AlignTop)
        self.audio_list = QListWidget()
        self.audio_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.audio_list.setToolTip(
            "Audio tracks: tick to include, then choose codec, bitrate, "
            "channels and sampling rate")
        gl2.addWidget(self.audio_list, 0, 1, 1, 3)

        subs_label = QLabel("Subs:")
        subs_label.setMinimumWidth(42)
        gl2.addWidget(subs_label, 1, 0, Qt.AlignmentFlag.AlignTop)
        self.subtitle_list = QListWidget()
        self.subtitle_list.setHorizontalScrollBarPolicy(
            Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.subtitle_list.setToolTip(
            "Subtitle tracks: tick to include, or tick \"Burn\" to hardcode "
            "a text subtitle into the video")
        gl2.addWidget(self.subtitle_list, 1, 1, 1, 3)

        self.chk_normalize = QCheckBox("Normalize loudness (loudnorm)")
        self.chk_normalize.setToolTip(
            "Normalize loudness with a two-pass loudnorm filter")
        gl2.addWidget(self.chk_normalize, 2, 0, 1, 2)
        gl2.addWidget(QLabel("Gain:"), 2, 2)
        self.spin_gain = QSpinBox()
        self.spin_gain.setRange(-30, 30)
        self.spin_gain.setValue(0)
        self.spin_gain.setSuffix(" dB")
        self.spin_gain.setToolTip("Volume adjustment applied to encoded audio")
        gl2.addWidget(self.spin_gain, 2, 3)
        # loudnorm targets: integrated loudness (LUFS), true peak (dBTP), LRA.
        loud_targets = QWidget()
        lt = QHBoxLayout(loud_targets)
        lt.setContentsMargins(0, 0, 0, 0)
        lt.addWidget(QLabel("Loudnorm I:"))
        self.spin_ln_i = QDoubleSpinBox()
        self.spin_ln_i.setRange(-40.0, 0.0)
        self.spin_ln_i.setDecimals(1)
        self.spin_ln_i.setSingleStep(0.5)
        self.spin_ln_i.setValue(-16.0)
        self.spin_ln_i.setSuffix(" LUFS")
        self.spin_ln_i.setToolTip("Target integrated loudness (e.g. -16 streaming, -23 broadcast)")
        lt.addWidget(self.spin_ln_i)
        lt.addWidget(QLabel("TP:"))
        self.spin_ln_tp = QDoubleSpinBox()
        self.spin_ln_tp.setRange(-9.0, 0.0)
        self.spin_ln_tp.setDecimals(1)
        self.spin_ln_tp.setSingleStep(0.1)
        self.spin_ln_tp.setValue(-1.5)
        self.spin_ln_tp.setSuffix(" dBTP")
        self.spin_ln_tp.setToolTip("Target true peak")
        lt.addWidget(self.spin_ln_tp)
        lt.addWidget(QLabel("LRA:"))
        self.spin_ln_lra = QDoubleSpinBox()
        self.spin_ln_lra.setRange(1.0, 50.0)
        self.spin_ln_lra.setDecimals(1)
        self.spin_ln_lra.setValue(11.0)
        self.spin_ln_lra.setToolTip("Target loudness range")
        lt.addWidget(self.spin_ln_lra)
        gl2.addWidget(loud_targets, 3, 0, 1, 4)
        gl2.setColumnStretch(0, 0)
        gl2.setColumnStretch(1, 1)
        gl2.setColumnStretch(2, 0)
        gl2.setColumnStretch(3, 1)
        lay.addWidget(ag)
        return w

    def build_mux_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(6)
        info = QLabel(
            "Mux separate video, audio and subtitle files into one MKV. Set "
            "language, forced/default flag and delay (ms) per track. Streams "
            "are copied, not re-encoded.")
        info.setWordWrap(True)
        lay.addWidget(info)

        self.mux_video_list = QListWidget()
        self.mux_audio_list = QListWidget()
        self.mux_sub_list = QListWidget()
        self.mux_lists = {"video": self.mux_video_list,
                          "audio": self.mux_audio_list,
                          "subtitle": self.mux_sub_list}

        def make_group(title, kind, lst):
            g = QGroupBox(title)
            gl = QVBoxLayout(g)
            gl.setContentsMargins(6, 6, 6, 6)
            gl.setSpacing(4)
            h = QHBoxLayout()
            btn = QPushButton("Add " + kind)
            btn.setToolTip(f"Add a {kind} file as a track")
            h.addWidget(btn)
            h.addStretch(1)
            gl.addLayout(h)
            lst.setMinimumHeight(130)
            lst.setToolTip(f"Loaded {kind} tracks")
            gl.addWidget(lst)
            cols.addWidget(g, 1)
            return btn

        cols = QHBoxLayout()
        cols.setSpacing(8)
        self.btn_mux_video = make_group("Video", "video", self.mux_video_list)
        self.btn_mux_audio = make_group("Audio", "audio", self.mux_audio_list)
        self.btn_mux_sub = make_group("Subtitles", "subtitle",
                                      self.mux_sub_list)
        lay.addLayout(cols, 1)

        arow = QHBoxLayout()
        self.btn_mux_remove = QPushButton("Remove selected")
        self.btn_mux_remove.setToolTip("Remove the selected tracks")
        self.btn_mux_clear = QPushButton("Clear")
        self.btn_mux_clear.setToolTip("Remove all tracks")
        arow.addWidget(self.btn_mux_remove)
        arow.addWidget(self.btn_mux_clear)
        arow.addStretch(1)
        lay.addLayout(arow)

        outrow = QHBoxLayout()
        outrow.addWidget(QLabel("Output:"))
        self.inp_mux_output = QLineEdit()
        self.inp_mux_output.setToolTip("Output MKV file path")
        self.btn_mux_save = QPushButton("Browse...")
        self.btn_mux_save.setToolTip("Choose the output MKV file")
        outrow.addWidget(self.inp_mux_output, 1)
        outrow.addWidget(self.btn_mux_save)
        lay.addLayout(outrow)

        lay.addWidget(QLabel("Generated mux command:"))
        self.txt_mux_cmd = QPlainTextEdit()
        self.txt_mux_cmd.setReadOnly(True)
        self.txt_mux_cmd.setLineWrapMode(QPlainTextEdit.LineWrapMode.NoWrap)
        self.txt_mux_cmd.setFont(monospace_font())
        self.txt_mux_cmd.setToolTip(
            "The mkvmerge / ffmpeg command used to mux the selected tracks")
        self.txt_mux_cmd.textChanged.connect(
            lambda: self.fit_edit_to_content(self.txt_mux_cmd, 30, 100))
        lay.addWidget(self.txt_mux_cmd)

        muxrow = QHBoxLayout()
        self.btn_mux_mkvmerge = QPushButton("Mux with mkvmerge")
        self.btn_mux_mkvmerge.setObjectName("primary")
        self.btn_mux_mkvmerge.setToolTip(
            "Mux with mkvmerge (MKVToolNix), best delay support")
        self.btn_mux_ffmpeg = QPushButton("Mux with ffmpeg")
        self.btn_mux_ffmpeg.setToolTip("Mux with ffmpeg stream copy")
        self.lbl_mux_status = QLabel("")
        muxrow.addWidget(self.btn_mux_mkvmerge)
        muxrow.addWidget(self.btn_mux_ffmpeg)
        muxrow.addWidget(self.lbl_mux_status, 1)
        lay.addLayout(muxrow)

        self.btn_mux_video.clicked.connect(lambda: self.add_mux_file("video"))
        self.btn_mux_audio.clicked.connect(lambda: self.add_mux_file("audio"))
        self.btn_mux_sub.clicked.connect(lambda: self.add_mux_file("subtitle"))
        self.btn_mux_remove.clicked.connect(self.remove_mux_item)
        self.btn_mux_clear.clicked.connect(self.clear_mux)
        self.btn_mux_save.clicked.connect(self.choose_mux_output)
        self.btn_mux_mkvmerge.clicked.connect(lambda: self.do_mux("mkvmerge"))
        self.btn_mux_ffmpeg.clicked.connect(lambda: self.do_mux("ffmpeg"))
        self.inp_mux_output.textChanged.connect(
            lambda *_: self.update_mux_command())

        self.refresh_mux_binary()
        return w

    def refresh_mux_binary(self):
        found = ""
        for candidate in (getattr(self.binaries, "mkvmerge", ""),
                          getattr(self, "mkvmerge", ""),
                          shutil.which("mkvmerge")):
            if not candidate:
                continue
            if (os.path.exists(candidate) or shutil.which(candidate) or
                    os.path.dirname(str(candidate))):
                found = candidate
                break
        self.mkvmerge = found
        if hasattr(self, "btn_mux_mkvmerge"):
            self.btn_mux_mkvmerge.setEnabled(
                bool(self.mkvmerge) and self._busy_kind != "mux")
            if self.mkvmerge:
                self.btn_mux_mkvmerge.setToolTip(
                    f"Mux with mkvmerge ({self.mkvmerge})")
            else:
                self.btn_mux_mkvmerge.setToolTip(
                    "mkvmerge (MKVToolNix) not found in PATH")
        if hasattr(self, "inp_mux_output") and hasattr(self, "txt_mux_cmd"):
            self.update_mux_command()

    def build_queue_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.lbl_queue_summary = QLabel("Coda vuota")
        self.lbl_queue_summary.setWordWrap(True)
        lay.addWidget(self.lbl_queue_summary)
        self.list_queue = QListWidget()
        self.list_queue.setSelectionMode(
            QAbstractItemView.SelectionMode.ExtendedSelection)
        self.list_queue.setDragDropMode(
            QAbstractItemView.DragDropMode.InternalMove)
        self.list_queue.setDefaultDropAction(Qt.DropAction.MoveAction)
        self.list_queue.setAlternatingRowColors(True)
        self.list_queue.setToolTip(
            "Coda job: stato, durata, output. Trascina per riordinare.")
        self.list_queue.setAccessibleName("Coda dei job")
        lay.addWidget(self.list_queue, 1)
        row = QHBoxLayout()
        row.setSpacing(4)
        row2 = QHBoxLayout()
        row2.setSpacing(4)
        self.btn_remove_queue = QPushButton("Remove selected")
        self.btn_clear_queue = QPushButton("Clear")
        self.btn_queue_up = QPushButton("Move up")
        self.btn_queue_down = QPushButton("Move down")
        self.btn_queue_duplicate = QPushButton("Duplicate")
        self.btn_queue_inspect = QPushButton("Inspect command")
        self.btn_queue_retry = QPushButton("Retry failed")
        self.btn_queue_remove_completed = QPushButton("Remove completed")
        self.btn_save_queue = QPushButton("Save queue")
        self.btn_load_queue = QPushButton("Load queue")
        for button in (self.btn_remove_queue, self.btn_clear_queue,
                       self.btn_queue_up, self.btn_queue_down,
                       self.btn_queue_duplicate):
            row.addWidget(button)
        row.addStretch(1)
        for button in (self.btn_queue_inspect, self.btn_queue_retry,
                       self.btn_queue_remove_completed,
                       self.btn_save_queue, self.btn_load_queue):
            row2.addWidget(button)
        row2.addStretch(1)
        lay.addLayout(row)
        lay.addLayout(row2)
        self.btn_remove_queue.clicked.connect(self.remove_queue_item)
        self.btn_clear_queue.clicked.connect(self.clear_queue)
        self.btn_queue_up.clicked.connect(lambda: self.move_queue_item(-1))
        self.btn_queue_down.clicked.connect(lambda: self.move_queue_item(1))
        self.btn_queue_duplicate.clicked.connect(self.duplicate_queue_item)
        self.btn_queue_inspect.clicked.connect(self.inspect_queue_item)
        self.btn_queue_retry.clicked.connect(self.retry_failed_queue)
        self.btn_queue_remove_completed.clicked.connect(
            self.remove_completed_queue)
        self.btn_save_queue.clicked.connect(self.save_queue)
        self.btn_load_queue.clicked.connect(
            lambda: self.load_queue(interactive=True))
        try:
            self.list_queue.model().rowsMoved.connect(
                self._on_queue_rows_moved)
            self.list_queue.model().rowsInserted.connect(
                self._on_queue_rows_changed)
            self.list_queue.model().rowsRemoved.connect(
                self._on_queue_rows_changed)
        except Exception:
            pass
        self._update_queue_summary()
        return w

    def build_info_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.txt_info = QPlainTextEdit()
        self.txt_info.setReadOnly(True)
        lay.addWidget(self.txt_info, 1)
        return w

    def build_manual_tab(self):
        browser = QTextBrowser()
        browser.setOpenExternalLinks(True)
        browser.setOpenLinks(True)
        readme = os.path.join(APP_DIR, "MANUAL.md")
        try:
            with open(readme, encoding="utf-8", errors="replace") as fh:
                browser.setMarkdown(fh.read())
        except OSError as exc:
            browser.setPlainText(f"Unable to load the manual:\n{exc}")
        return browser

    def build_log_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        filter_row = QHBoxLayout()
        filter_row.addWidget(QLabel("Filtro:"))
        self.inp_log_filter = QLineEdit()
        self.inp_log_filter.setPlaceholderText("Cerca nel log...")
        self.inp_log_filter.setClearButtonEnabled(True)
        self.inp_log_filter.setToolTip("Filtra le righe visualizzate nel log")
        self.inp_log_filter.setAccessibleName("Filtro log")
        filter_row.addWidget(self.inp_log_filter, 1)
        self.btn_export_log = QPushButton("Export log")
        self.btn_export_log.setToolTip("Salva il log corrente in un file")
        filter_row.addWidget(self.btn_export_log)
        lay.addLayout(filter_row)
        self.txt_log = QPlainTextEdit()
        self.txt_log.setReadOnly(True)
        self.txt_log.setMaximumBlockCount(20000)
        self.txt_log.setFont(monospace_font())
        lay.addWidget(self.txt_log, 1)
        row = QHBoxLayout()
        btn = QPushButton("Clear log")
        btn.clicked.connect(self.clear_log)
        row.addStretch(1)
        row.addWidget(btn)
        lay.addLayout(row)
        self.inp_log_filter.textChanged.connect(self._on_log_filter_changed)
        self.btn_export_log.clicked.connect(self.export_log)
        return w

    def build_ffmpeg_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.setSpacing(8)
        title = QLabel("Static binaries")
        title.setStyleSheet("font-size: 16px; font-weight: 600;")
        lay.addWidget(title)
        info = QLabel(
            "Download the latest static FFmpeg build and the optional "
            "dovi_tool for Dolby Vision RPU processing. Binaries are stored "
            "in applications/ and take priority over the system installation.")
        info.setWordWrap(True)
        lay.addWidget(info)
        self.ffmpeg_info = QTextBrowser()
        self.ffmpeg_info.setOpenExternalLinks(True)
        self.ffmpeg_info.setMinimumHeight(100)
        lay.addWidget(self.ffmpeg_info, 1)
        self.ffmpeg_progress = QProgressBar()
        self.ffmpeg_progress.setRange(0, 100)
        self.ffmpeg_progress.setValue(0)
        lay.addWidget(self.ffmpeg_progress)
        self.ffmpeg_status = QLabel("Ready")
        self.ffmpeg_status.setWordWrap(True)
        lay.addWidget(self.ffmpeg_status)
        row = QHBoxLayout()
        self.btn_download_ffmpeg = QPushButton("Download static FFmpeg")
        self.btn_download_ffmpeg.setObjectName("primary")
        self.btn_download_dovi = QPushButton("Download dovi_tool")
        self.btn_open_ffmpeg_dir = QPushButton("Open applications folder")
        self.btn_cancel_download = QPushButton("Cancel download")
        self.btn_cancel_download.setEnabled(False)
        self.btn_cancel_download.setToolTip(
            "Annulla il download in corso")
        for button in (self.btn_download_ffmpeg, self.btn_download_dovi,
                       self.btn_open_ffmpeg_dir, self.btn_cancel_download):
            row.addWidget(button)
        row.addStretch(1)
        lay.addLayout(row)

        self.btn_download_ffmpeg.clicked.connect(self.download_ffmpeg)
        self.btn_download_dovi.clicked.connect(self.download_dovi)
        self.btn_open_ffmpeg_dir.clicked.connect(self.open_ffmpeg_dir)
        self.btn_cancel_download.clicked.connect(self.cancel_download)
        self.update_ffmpeg_info()
        return w

    def update_ffmpeg_info(self):
        url, label = static_ffmpeg_source()
        dovi_url, dovi_label = static_dovi_source()
        lines = []
        lines.append("## Download sources")
        lines.append(f"- FFmpeg ({label}):\n  {url if url else 'not available'}")
        for source_url, source_label in static_ffplay_sources():
            lines.append(f"- ffplay fallback ({source_label}):\n  {source_url}")
        lines.append(f"- dovi_tool ({dovi_label}):\n  "
                     f"{dovi_url if dovi_url else 'not available'}")
        lines.append("")
        lines.append("## Detected binaries")
        for name in ("ffmpeg", "ffprobe", "ffplay", "dovi", "mkvmerge",
                     "lame", "faac", "oggenc"):
            path = getattr(self.binaries, name, None)
            ok = bool(path and os.path.exists(path))
            state = "OK" if ok else "missing"
            lines.append(f"- {name}: {state} ({path if ok else path or 'not found'})")
        if not self.binaries.has("dovi"):
            lines.append("\nDolby Vision needs `dovi_tool`: download it above "
                         "or put it in applications/.")
        lines.append("\nMKV muxing uses mkvmerge when available; otherwise FFmpeg "
                     "muxes with stream copy.")
        lines.append("External audio encoders are optional: LAME, FAAC and oggenc.")
        self.ffmpeg_info.setMarkdown("\n".join(lines))
        self.btn_download_ffmpeg.setEnabled(bool(url))
        self.btn_download_dovi.setEnabled(bool(dovi_url))

    def build_profiles_tab(self):
        w = QWidget()
        lay = QVBoxLayout(w)
        self.lbl_profile_summary = QLabel()
        self.lbl_profile_summary.setWordWrap(True)
        lay.addWidget(self.lbl_profile_summary)
        lay.addWidget(QLabel(
            "Edit profile.txt directly. One profile per line: "
            "Name;ffmpeg video arguments"))
        self.txt_profiles = QPlainTextEdit()
        lay.addWidget(self.txt_profiles, 1)
        row = QHBoxLayout()
        btn_save = QPushButton("Save & reload")
        btn_reload = QPushButton("Reload from disk")
        row.addWidget(btn_save)
        row.addWidget(btn_reload)
        row.addStretch(1)
        lay.addLayout(row)
        btn_save.clicked.connect(self.save_profiles)
        btn_reload.clicked.connect(self.reload_profiles)
        self.reload_profiles_text()
        self.update_profile_summary()
        return w

    def update_profile_summary(self):
        if not hasattr(self, "lbl_profile_summary"):
            return
        preset = self.current_preset()
        family = preset.get("family", "x264")
        encoder = preset.get("encoder") or CODECS.get(family, family)
        intent = {
            "x264": "compatibility and broad device support",
            "x265": "high quality and efficient HEVC compression",
            "x266": "next-generation VVC compression",
            "av1": "modern web and archival delivery",
            "ffv1": "lossless archival video",
            "prores": "editing mezzanine media",
        }.get(family, "general-purpose conversion")
        rawargs = " ".join(str(a) for a in preset.get("rawargs", []))
        self.lbl_profile_summary.setText(
            f"Active profile: {self.get_text(self.cmb_preset)}\n"
            f"Encoder: {encoder}    Goal: {intent}\n"
            f"Description: {rawargs or 'preset defaults'}\n"
            "Use Encoder options only when you need to override the profile.")

    # ------------------------------------------------------------------ #
    # Logging
    # ------------------------------------------------------------------ #
    def _rotate_log(self):
        try:
            path = LOG_FILE
            if os.path.exists(path) and os.path.getsize(path) > 2_000_000:
                if self._log_fh is not None:
                    try:
                        self._log_fh.close()
                    except OSError:
                        pass
                    self._log_fh = None
                os.replace(path, path + ".old")
                self._log_file_size = 0
        except OSError:
            pass

    def _write_log(self, msg):
        try:
            path = LOG_FILE
            if self._log_fh is None:
                parent = os.path.dirname(os.path.abspath(path))
                if parent:
                    os.makedirs(parent, exist_ok=True)
                self._log_fh = open(path, "a", encoding="utf-8",
                                    errors="replace", buffering=1)
                try:
                    self._log_file_size = os.path.getsize(path)
                except OSError:
                    self._log_file_size = 0
            line = f"[{time.strftime('%Y-%m-%d %H:%M:%S')}] {msg}\n"
            self._log_fh.write(line)
            self._log_file_size += len(line.encode("utf-8"))
            self._log_writes += 1
            if self._log_writes % 50 == 0 or self._log_file_size > 2_000_000:
                self._rotate_log()
                if self._log_fh is not None:
                    self._log_fh.flush()
        except OSError:
            try:
                if self._log_fh is not None:
                    self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None

    def close_log_file(self):
        if self._log_fh is not None:
            try:
                self._log_fh.flush()
                self._log_fh.close()
            except OSError:
                pass
            self._log_fh = None

    def log(self, msg):
        self._append_log_line(msg)
        if hasattr(self, "statusBar"):
            self.statusBar().showMessage(str(msg))
        self._write_log(msg)

    def _log_level(self, text):
        lowered = str(text).strip().lower()
        if ("[error]" in lowered or "[preflight:error]" in lowered or
                lowered.startswith("error")):
            return "error"
        if ("[warning]" in lowered or "[preflight:warning]" in lowered or
                lowered.startswith("warning")):
            return "warning"
        if ("[info]" in lowered or "[preflight:info]" in lowered):
            return "info"
        return ""

    def _append_log_line(self, text, level=None):
        """Append a log line without interrupting upward scrolling."""
        text = str(text)
        level = level if level is not None else self._log_level(text)
        for line in text.splitlines() or [""]:
            self._log_history.append((line, level))
        if len(self._log_history) > 20000:
            self._log_history = self._log_history[-20000:]
        if self._log_filter and self._log_filter.lower() not in text.lower():
            return
        if not hasattr(self, "txt_log"):
            return
        scrollbar = self.txt_log.verticalScrollBar()
        old_value = scrollbar.value()
        follow_tail = old_value >= scrollbar.maximum() - 2
        if level and hasattr(self, "txt_log"):
            p = THEMES.get(self.theme, THEMES["dark"])
            color = {"error": p["danger"], "warning": "#e5c07b",
                     "info": p["accent"]}.get(level, p["text"])
            safe = html.escape(text).replace("\n", "<br>")
            self.txt_log.appendHtml(
                f'<span style="color:{color};">{safe}</span>')
        else:
            self.txt_log.appendPlainText(text)
        if follow_tail:
            scrollbar.setValue(scrollbar.maximum())
        else:
            scrollbar.setValue(old_value)

    def _on_log_filter_changed(self, text):
        self._log_filter = str(text or "").strip()
        self._render_log()

    def _render_log(self):
        if not hasattr(self, "txt_log"):
            return
        self.txt_log.clear()
        for line, level in self._log_history:
            if self._log_filter and self._log_filter.lower() not in line.lower():
                continue
            if level:
                p = THEMES.get(self.theme, THEMES["dark"])
                color = {"error": p["danger"], "warning": "#e5c07b",
                         "info": p["accent"]}.get(level, p["text"])
                self.txt_log.appendHtml(
                    f'<span style="color:{color};">{html.escape(line)}</span>')
            else:
                self.txt_log.appendPlainText(line)
        scrollbar = self.txt_log.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def clear_log(self):
        self._log_history = []
        if hasattr(self, "txt_log"):
            self.txt_log.clear()

    def export_log(self, path=None):
        if path is None:
            path, _ = QFileDialog.getSaveFileName(
                self, self._dialog_title("Export log"),
                os.path.join(self.lastdir or "", "autoffmpeg.log"),
                "Log files (*.log *.txt);;All files (*.*)")
        if not path:
            return False
        if self._log_history:
            content = "\n".join(line for line, _level in self._log_history) + "\n"
        else:
            content = self.txt_log.toPlainText()
        try:
            with open(path, "w", encoding="utf-8") as fh:
                fh.write(content)
            self.log(f"[info] log exported to {path}")
            return True
        except OSError as exc:
            QMessageBox.warning(self, self._dialog_title("Export log"),
                                f"Could not export log: {exc}")
            return False

    # ------------------------------------------------------------------ #
    # Theme
    # ------------------------------------------------------------------ #
    def apply_theme(self, name):
        if name == "system":
            pref = "system"
            resolver = getattr(_config, "detect_system_theme",
                               detect_system_theme)
            try:
                actual = resolver()
            except Exception:
                actual = detect_system_theme()
            if actual not in THEMES:
                actual = "dark"
        elif name in THEMES:
            pref = name
            actual = name
        else:
            pref = "dark"
            actual = "dark"
        self.theme = actual
        self.theme_preference = pref
        style = make_style(THEMES[self.theme])
        if self.qapp is not None:
            try:
                if self.qapp.styleSheet() != style:
                    self.qapp.setStyleSheet(style)
            except Exception:
                pass
        else:
            self.setStyleSheet(style)
        p = THEMES[self.theme]
        if hasattr(self, "lbl_stats"):
            self.lbl_stats.setStyleSheet(f"color: {p['success']};")
        if hasattr(self, "lbl_hdrinfo"):
            self.lbl_hdrinfo.setStyleSheet(f"color: {p['muted']};")
        if hasattr(self, "lbl_drop"):
            self.lbl_drop.setStyleSheet(f"color: {p['dim']};")
        if hasattr(self, "lbl_mode_warning"):
            self.lbl_mode_warning.setStyleSheet(f"color: {p['danger']};")
        self._style_banners()
        self.update_theme_button()
        if hasattr(self, "action_system_theme"):
            self.action_system_theme.blockSignals(True)
            self.action_system_theme.setChecked(
                self.theme_preference == "system")
            self.action_system_theme.blockSignals(False)

    def _style_banners(self):
        if not hasattr(self, "lbl_preflight_banner"):
            return
        p = THEMES.get(self.theme, THEMES["dark"])
        issues = getattr(self, "preflight_issues", []) or []
        has_errors = any(i.severity == "error" for i in issues)
        color = p["danger"] if has_errors else "#e5c07b"
        self.lbl_preflight_banner.setStyleSheet(
            f"QLabel {{ color: {color}; background: {p['panel']}; "
            f"border: 1px solid {color}; border-radius: 6px; padding: 5px; }}")
        if hasattr(self, "banner_binaries"):
            self.banner_binaries.setStyleSheet(
                f"QFrame#binariesBanner {{ background: {p['panel']}; "
                f"border: 1px solid {p['accent']}; border-radius: 6px; }}")
        if hasattr(self, "error_banner"):
            self.error_banner.setStyleSheet(
                f"QFrame#errorBanner {{ background: {p['panel']}; "
                f"border: 1px solid {p['danger']}; border-radius: 6px; }}")
            self.lbl_encode_error.setStyleSheet(
                f"color: {p['danger']}; font-weight: 600;")
            if hasattr(self, "txt_encode_error"):
                self.txt_encode_error.setStyleSheet(
                    f"color: {p['text']}; background: {p['field']};")

    def set_theme_preference(self, preference):
        self.apply_theme(preference)
        try:
            s = app_settings()
            s.setValue("theme", self.theme_preference)
            sync = getattr(_config, "sync_settings", sync_settings)
            sync()
        except Exception:
            pass
        if hasattr(self, "action_system_theme"):
            self.action_system_theme.blockSignals(True)
            self.action_system_theme.setChecked(
                self.theme_preference == "system")
            self.action_system_theme.blockSignals(False)
        self.log(f"[info] tema: {self.theme_preference} ({self.theme})")

    def toggle_theme(self):
        order = ["dark", "light", "system"]
        try:
            index = order.index(self.theme_preference)
        except ValueError:
            index = 0
        self.set_theme_preference(order[(index + 1) % len(order)])

    def update_theme_button(self):
        if not hasattr(self, "theme_btn"):
            return
        labels = {"dark": "Tema: Scuro", "light": "Tema: Chiaro",
                  "system": "Tema: Sistema"}
        pref = getattr(self, "theme_preference", self.theme)
        self.theme_btn.setText(self._t(labels.get(pref, pref)))
        if self._ui_language == "it":
            self.theme_btn.setToolTip(
                f"Tema attuale: {pref} ({self.theme}). "
                "Clicca per Scuro / Chiaro / Segui sistema")
        else:
            self.theme_btn.setToolTip(
                f"Current theme: {pref} ({self.theme}). "
                "Click for Dark / Light / Follow system")

    def show_initial_info(self):
        ok = True
        missing = []
        for name in ("ffmpeg", "ffprobe", "ffplay"):
            if not self.binaries.has(name):
                ok = False
                missing.append(name)
                self.log(f"[warning] {name} not found. "
                         "Install it or put it in applications/.")
        if not self.binaries.has("dovi"):
            self.log("[info] " + self._t("dovi_tool not found (optional, for Dolby Vision)"))
        if missing:
            text = ("Binari mancanti: " + ", ".join(missing) +
                    ". Installa FFmpeg o scarica i binari statici.")
            if hasattr(self, "banner_binaries"):
                self.lbl_binaries_banner.setText(text)
                self.banner_binaries.setVisible(True)
            self.log("[warning] " + text)
            # Make the FFmpeg tab reachable even in base mode.
            self.set_advanced_mode(self.advanced_mode)
        elif hasattr(self, "banner_binaries"):
            self.banner_binaries.setVisible(False)
        self._version_first_line = "ffmpeg"
        self._render_initial_info("ffmpeg")
        if ok and self.binaries.has("ffmpeg"):
            if self.version_thread is not None and self.version_thread.isRunning():
                return
            worker = VersionWorker(self.binaries.ffmpeg, self)
            worker.done.connect(self._on_version_done)
            self._track_worker(worker)
            self.version_thread = worker
            worker.finished.connect(self._on_version_thread_finished)
            worker.start()

    def _render_initial_info(self, first):
        self.txt_info.setPlainText(
            f"AutoFFmpegGui v{APP_VERSION} (PyQt6)\n\n"
            "1. Open a file with Browse (or drag & drop)\n"
            "2. Choose a preset, HDR mode and settings\n"
            "3. Press Encode, or add the job to the queue\n\n"
            "Live progress, ETA and full ffmpeg output are shown.\n"
            "HDR: HDR10, HLG, HDR10+ (JSON), Dolby Vision (dovi_tool).\n\n"
            f"{EUPL_BANNER}\n\n"
            f"Using: {first}\n"
            f"ffmpeg  : {self.binaries.ffmpeg}\n"
            f"ffprobe : {self.binaries.ffprobe}\n"
            f"ffplay  : {self.binaries.ffplay}\n"
            f"dovi_tool: {self.binaries.dovi}\n")

    def _on_version_done(self, first):
        if first:
            self._version_first_line = first
            self._render_initial_info(first)

    def _on_version_thread_finished(self):
        worker = self.sender()
        if self.version_thread is worker:
            self.version_thread = None
        self._untrack_worker(worker)

    def _open_ffmpeg_onboarding(self):
        self.set_advanced_mode(self.advanced_mode)
        index = self._tab_index("FFmpeg")
        if index >= 0:
            self.tabs.setTabVisible(index, True)
            self.tabs.setCurrentIndex(index)
        self.update_ffmpeg_info()
        if hasattr(self, "ffmpeg_status"):
            self.ffmpeg_status.setText(
                "Scarica i binari statici o installa FFmpeg nel sistema.")

    # ------------------------------------------------------------------ #
    # Hardware detection (async)
    # ------------------------------------------------------------------ #
    def start_hw_detection(self):
        if self.hw_thread is not None and self.hw_thread.isRunning():
            return
        if not self.binaries.has("ffmpeg"):
            return
        worker = HwDetectThread(self.binaries.ffmpeg, self)
        worker.result.connect(self.on_hw_detected)
        worker.finished.connect(self._on_hw_thread_finished)
        self._track_worker(worker)
        self.hw_thread = worker
        worker.start()

    def _on_hw_thread_finished(self):
        worker = self.sender()
        if self.hw_thread is worker:
            self.hw_thread = None
        self._untrack_worker(worker)

    def on_hw_detected(self, encoders):
        self.available_encoders = encoders or set()
        self.populate_hw()
        self.on_mode_changed()
        detected = [HW_ENCODERS[(f, k)] for (f, k) in HW_ENCODERS
                    if HW_ENCODERS[(f, k)] in self.available_encoders]
        if detected:
            self.log("[info] " + self._t("detected hardware encoders:") + " " + ", ".join(sorted(detected)))

    def populate_hw(self):
        previous_text = self.cmb_hw.currentText() if hasattr(self, "cmb_hw") else "None"
        self.cmb_hw.blockSignals(True)
        self.cmb_hw.clear()
        self.cmb_hw.addItem("None")
        for label, key in HW_ACCELS.items():
            if not key:
                continue
            if any(HW_ENCODERS.get((f, key)) in self.available_encoders
                   for f in ("x264", "x265", "vp9", "av1")):
                self.cmb_hw.addItem(label)
        if previous_text:
            idx = self.cmb_hw.findText(previous_text)
            if idx >= 0:
                self.cmb_hw.setCurrentIndex(idx)
        self.cmb_hw.blockSignals(False)
        if len(self.cmb_hw) == 1:
            self.cmb_hw.setToolTip(
                self._t("No hardware encoder detected in this ffmpeg build"))
        else:
            self.cmb_hw.setToolTip(
                "Hardware accelerated encoders actually present in your ffmpeg build")

    # ------------------------------------------------------------------ #
    # Presets
    # ------------------------------------------------------------------ #
    def refresh_preset_filter(self, preferred=None):
        """Show only profiles compatible with the selected video encoder."""
        encoder = self.cmb_external_encoder.currentData() or ""
        preferred = preferred or self.get_text(self.cmb_preset)
        names = [name for name, source in self.preset_sources.items()
                 if not encoder or source.get("family") == encoder]
        self.cmb_preset.blockSignals(True)
        self.cmb_preset.clear()
        family_order = ["x264", "x265", "x266", "av1", "vp9", "xvid",
                        "mpeg4", "mpeg2", "wmv", "prores", "dnxhd", "ffv1"]
        grouped = {}
        for name in names:
            family = self.preset_sources.get(name, {}).get("family", "x264")
            grouped.setdefault(family, []).append(name)
        first = True
        for family in family_order + sorted(set(grouped) - set(family_order)):
            if family not in grouped:
                continue
            if not first:
                self.cmb_preset.insertSeparator(self.cmb_preset.count())
            first = False
            for name in grouped[family]:
                self.cmb_preset.addItem(name, name)
                idx = self.cmb_preset.count() - 1
                src = self.preset_sources.get(name, {})
                args = " ".join(str(a) for a in src.get("rawargs", []))
                self.cmb_preset.setItemData(
                    idx,
                    f"{name} ({family})" + (f"\n{args}" if args else ""),
                    Qt.ItemDataRole.ToolTipRole)
        if names:
            index = self.cmb_preset.findText(preferred)
            if index < 0:
                index = next((i for i in range(self.cmb_preset.count())
                              if self.cmb_preset.itemData(i) == preferred), -1)
            self.cmb_preset.setCurrentIndex(index if index >= 0 else 0)
        self.cmb_preset.blockSignals(False)
        self.on_preset_changed()

    def on_external_encoder_changed(self):
        if hasattr(self, "preset_sources"):
            self.refresh_preset_filter()
        self.schedule_command_refresh()

    def load_presets(self):
        self.preset_sources = {}
        self.cmb_preset.clear()
        for name, src in BUILTIN_PRESETS:
            self.preset_sources[name] = src

        profile_file = PROFILE_FILE
        if os.path.exists(profile_file):
            try:
                with open(profile_file, encoding="utf-8",
                          errors="replace") as fh:
                    lines = fh.read().splitlines()
            except OSError as exc:
                self.log(f"[warning] could not read profile.txt: {exc}")
                lines = []
            added = 0
            for name, args in pb_profile_parse(lines):
                family = detect_family(args)
                src = {"family": family, "rawargs": args.split()}
                self.preset_sources["[custom] " + name] = src
                added += 1
            if added:
                self.log(f"[info] loaded {added} custom presets from profile.txt")
        self.refresh_preset_filter("H.264 - medium")
        self.on_mode_changed()
        self.on_hdr_changed()

    def current_preset(self):
        name = self.get_text(self.cmb_preset)
        return getattr(self, "preset_sources", {}).get(name, {"family": "x264"})

    def reload_profiles_text(self):
        profile_file = PROFILE_FILE
        try:
            with open(profile_file, encoding="utf-8", errors="replace") as fh:
                self.txt_profiles.setPlainText(fh.read())
        except OSError:
            pass

    def save_profiles(self):
        profile_file = PROFILE_FILE
        if not atomic_write_text(profile_file, self.txt_profiles.toPlainText()):
            QMessageBox.warning(self, self._dialog_title("Profili"),
                                f"Could not save: {profile_file}")
            return
        self.load_presets()
        self.log("[info] profile.txt saved and reloaded")

    def reload_profiles(self):
        self.reload_profiles_text()
        self.load_presets()
        self.log("[info] profile.txt reloaded")

    # ------------------------------------------------------------------ #
    # Widget helpers
    # ------------------------------------------------------------------ #
    def get_text(self, widget):
        if isinstance(widget, QComboBox):
            return widget.currentText()
        return widget.text()

    def set_text(self, widget, value):
        if isinstance(widget, QComboBox):
            if widget.isEditable():
                widget.setEditText(str(value))
            else:
                idx = widget.findText(str(value))
                if idx >= 0:
                    widget.setCurrentIndex(idx)
        else:
            widget.setText(str(value))

    def _auto_output_path(self):
        if self.bluray_enabled:
            source = self.get_text(self.inp_bluray_path).strip()
        else:
            source = self.inputfile
        if not source:
            return ""
        path = Path(source)
        directory = str(path.parent) if str(path.parent) not in ("", ".") else ""
        stem = path.stem or "output"
        container = self.container or "mp4"
        mode = mode_id(self.cmb_mode) if hasattr(self, "cmb_mode") else "crf"
        if mode == "remux":
            container = "mkv"
        elif mode == "audio":
            container = "mka"
        return os.path.join(directory, f"autoffmpeg_{stem}.{container}")

    def _set_auto_output(self, path, base=None):
        path = str(path or "").strip()
        if not path:
            return
        suffix = Path(path).suffix.lower().lstrip(".")
        if base is None:
            if suffix in {"mp4", "mkv", "mov", "avi", "mka", "webm", "ts"}:
                base = str(Path(path).with_suffix(""))
                if suffix in {"mp4", "mkv", "mov", "avi", "webm", "ts"} and \
                        self.cmb_container.findData(suffix) >= 0 and \
                        self.container != suffix:
                    self.cmb_container.blockSignals(True)
                    self.cmb_container.setCurrentIndex(
                        self.cmb_container.findData(suffix))
                    self.cmb_container.blockSignals(False)
                    self.container = suffix
            else:
                base = path
                path = base + "." + (self.container or "mp4")
        self.output_base = base
        self.outputfile = path
        self.auto_output = True
        self.output_user_locked = False
        self.output_user_edited = False
        if hasattr(self, "inp_output"):
            self.inp_output.blockSignals(True)
            self.inp_output.setText(base)
            self.inp_output.blockSignals(False)
        self._update_effective_output()

    def _sync_auto_output(self, force=False):
        if hasattr(self, "chk_nomux") and self.chk_nomux.isChecked():
            self._update_effective_output()
            return
        if self.output_user_locked:
            if not (self.output_base or self.outputfile or
                    self.inp_output.text().strip()):
                self.output_user_locked = False
                self.output_user_edited = False
                self.auto_output = True
            else:
                return
        path = self._auto_output_path()
        if not path:
            self._update_effective_output()
            return
        if force or path != self.outputfile or not self.inp_output.text().strip():
            self._set_auto_output(path)
        else:
            self.auto_output = True
            self._update_effective_output()

    def _effective_output_path(self):
        if hasattr(self, "chk_nomux") and self.chk_nomux.isChecked():
            return ""
        if self.output_base:
            return self.output_base + "." + (self.container or "mp4")
        if self.outputfile:
            return self.outputfile
        if not self.output_user_locked:
            return self._auto_output_path()
        return ""

    def _update_effective_output(self):
        if not hasattr(self, "lbl_effective_output"):
            return
        if hasattr(self, "chk_nomux") and self.chk_nomux.isChecked():
            text = self._t("Output effettivo: (file separati, nessun mux)")
        else:
            path = self._effective_output_path()
            text = (f"{self._t('Output effettivo:')} {path}" if path else
                    self._t("Output effettivo: (non impostato)"))
        self.lbl_effective_output.setText(text)
        self.lbl_effective_output.setToolTip(text)

    def on_output_base_changed(self, value):
        self.output_user_locked = True
        self.output_user_edited = True
        self.auto_output = False
        self.output_base = value.strip()
        self.outputfile = (self.output_base + "." + self.container
                           if self.output_base else "")
        self._update_effective_output()
        self._update_preflight_banner(self._validate_fields())
        self.schedule_command_refresh()

    def on_container_changed(self):
        self.container = self.cmb_container.currentData() or "mp4"
        if self.output_user_locked and self.output_base:
            self.outputfile = self.output_base + "." + self.container
        elif not self.output_user_locked:
            path = self._auto_output_path()
            if path:
                self._set_auto_output(path)
        self._update_effective_output()
        self.schedule_command_refresh()

    def set_output_base(self, path, auto=False, internal=False, user=None):
        """Set a base path; auto/internal keep it unlocked as generated output."""
        if internal or user is False:
            auto = True
        path = str(path or "").strip()
        suffix = Path(path).suffix.lower().lstrip(".")
        if suffix in {"mp4", "mkv", "mov", "avi", "webm", "ts"}:
            idx = self.cmb_container.findData(suffix)
            if idx >= 0:
                self.cmb_container.blockSignals(True)
                self.cmb_container.setCurrentIndex(idx)
                self.cmb_container.blockSignals(False)
                self.container = suffix
            path = str(Path(path).with_suffix(""))
        if auto:
            self._set_auto_output(path + "." + (self.container or "mp4"),
                                  base=path)
            self.schedule_command_refresh()
            return
        self.output_base = path
        self.outputfile = (path + "." + self.container if path else "")
        if hasattr(self, "inp_output"):
            self.inp_output.blockSignals(True)
            self.inp_output.setText(path)
            self.inp_output.blockSignals(False)
        self.auto_output = False
        self.output_user_locked = True
        self.output_user_edited = True
        self._update_effective_output()
        self._update_preflight_banner(self._validate_fields())
        self.schedule_command_refresh()

    def _record_field_error(self, widget, message):
        self.last_field_error = message
        if widget is not None:
            self._field_errors[widget] = message
            self._collect_int_errors[widget] = message
            self._mark_field_invalid(widget, True)
        issue = PreflightIssue("error", "invalid-field", message)
        self.log(f"[error] {message}")
        if hasattr(self, "lbl_preflight_banner"):
            current = [i for i in (self.preflight_issues or [])
                       if getattr(i, "code", "") != "invalid-field"]
            current.append(issue)
            self.preflight_issues = current
            self._update_preflight_banner(current)

    def _mark_field_invalid(self, widget, invalid):
        try:
            if invalid:
                if widget not in self._invalid_widget_styles:
                    self._invalid_widget_styles[widget] = widget.styleSheet()
                p = THEMES.get(self.theme, THEMES["dark"])
                base = self._invalid_widget_styles.get(widget, "")
                widget.setStyleSheet(
                    base + f" border: 1px solid {p['danger']};")
                widget.setProperty("invalid", True)
            else:
                if widget in self._invalid_widget_styles:
                    widget.setStyleSheet(
                        self._invalid_widget_styles.pop(widget))
                widget.setProperty("invalid", False)
        except Exception:
            pass

    def _clear_invalid_fields(self):
        for widget in list(self._invalid_widget_styles):
            self._mark_field_invalid(widget, False)

    def get_int(self, widget, default=0):
        if isinstance(widget, QComboBox):
            raw = str(widget.currentText()).strip()
        else:
            raw = str(widget.text()).strip()
        if raw == "":
            return default
        try:
            return int(float(raw))
        except (TypeError, ValueError):
            message = f"Valore numerico non valido: '{raw}'"
            self._record_field_error(widget, message)
            return default

    def _parse_int_field(self, widget, label, issues, errors,
                         minimum=None, allow_empty=True):
        if isinstance(widget, QComboBox):
            raw = str(widget.currentText()).strip()
        else:
            raw = str(widget.text()).strip()
        if raw == "":
            if allow_empty:
                return None
            message = f"{label}: valore obbligatorio"
            errors[widget] = message
            issues.append(PreflightIssue("error", "invalid-field", message))
            self._mark_field_invalid(widget, True)
            return None
        try:
            value = int(float(raw))
        except (TypeError, ValueError):
            message = f"{label}: '{raw}' non è un numero valido"
            errors[widget] = message
            issues.append(PreflightIssue("error", "invalid-field", message))
            self._mark_field_invalid(widget, True)
            return None
        if minimum is not None and value < minimum:
            message = f"{label}: valore minimo {minimum}"
            errors[widget] = message
            issues.append(PreflightIssue("error", "invalid-field", message))
            self._mark_field_invalid(widget, True)
            return None
        return value

    def _validate_fields(self):
        """Live field validation; returns PreflightIssue list and marks fields."""
        issues = []
        errors = {}
        self._clear_invalid_fields()

        # Trim start/end
        start_ok, start_val = parse_time_value(self.get_text(self.inp_trim_start))
        end_ok, end_val = parse_time_value(self.get_text(self.inp_trim_end))
        if not start_ok:
            msg = "Trim start: formato non valido (usa HH:MM:SS o secondi)"
            errors[self.inp_trim_start] = msg
            issues.append(PreflightIssue("error", "invalid-trim", msg))
            self._mark_field_invalid(self.inp_trim_start, True)
        if not end_ok:
            msg = "Trim end: formato non valido (usa HH:MM:SS o secondi)"
            errors[self.inp_trim_end] = msg
            issues.append(PreflightIssue("error", "invalid-trim", msg))
            self._mark_field_invalid(self.inp_trim_end, True)
        if start_ok and end_ok and start_val is not None and end_val is not None:
            if end_val <= start_val:
                msg = "Trim end deve essere maggiore di trim start"
                errors[self.inp_trim_end] = msg
                issues.append(PreflightIssue("error", "invalid-trim", msg))
                self._mark_field_invalid(self.inp_trim_end, True)

        # FPS
        fps_text = self.get_text(self.cmb_framerate).strip()
        if fps_text and fps_text.lower() not in ("automatic", "auto"):
            fps_ok = False
            try:
                if "/" in fps_text:
                    num, den = fps_text.split("/", 1)
                    fps_ok = float(num) > 0 and float(den) > 0
                else:
                    fps_ok = float(fps_text) > 0
            except (TypeError, ValueError, ZeroDivisionError):
                fps_ok = False
            if not fps_ok:
                msg = "FPS: usa 'automatic' oppure un numero maggiore di 0"
                errors[self.cmb_framerate] = msg
                issues.append(PreflightIssue("error", "invalid-fps", msg))
                self._mark_field_invalid(self.cmb_framerate, True)

        # Audio editable numeric fields
        for row in self.audio_rows:
            codec = row["codec"].currentText()
            if row["bitrate"].isEnabled() and codec not in ("Copy", "FLAC"):
                raw = str(row["bitrate"].currentText()).strip()
                try:
                    value = int(float(raw))
                    if value <= 0:
                        raise ValueError
                except (TypeError, ValueError):
                    msg = f"Audio bitrate non valido: '{raw}'"
                    errors[row["bitrate"]] = msg
                    issues.append(PreflightIssue("error", "invalid-audio-bitrate", msg))
                    self._mark_field_invalid(row["bitrate"], True)
            if row["sampling"].isEnabled():
                raw = str(row["sampling"].currentText()).strip()
                if raw and raw.lower() != "auto":
                    try:
                        value = int(float(raw))
                        if value <= 0:
                            raise ValueError
                    except (TypeError, ValueError):
                        msg = f"Audio sampling non valido: '{raw}'"
                        errors[row["sampling"]] = msg
                        issues.append(PreflightIssue(
                            "error", "invalid-audio-sampling", msg))
                        self._mark_field_invalid(row["sampling"], True)

        # Bitrate / target size fields
        self._parse_int_field(self.inp_bitrate, "Bitrate video", issues,
                              errors, minimum=0)
        self._parse_int_field(self.inp_cds, "Dimensione target", issues,
                              errors, minimum=0)

        # Output path / directory / same-as-input
        nomux = self.chk_nomux.isChecked()
        if not nomux:
            output = self._effective_output_path()
            if not output:
                if self.inputfile or self.bluray_enabled:
                    msg = "Scegli un file di output prima di codificare"
                    errors[self.inp_output] = msg
                    issues.append(PreflightIssue("error", "missing-output", msg))
                    self._mark_field_invalid(self.inp_output, True)
            else:
                input_path = (self.get_text(self.inp_bluray_path).strip()
                              if self.bluray_enabled else self.inputfile)
                if input_path and same_file_path(input_path, output):
                    msg = "Il file di output non può coincidere con l'input"
                    errors[self.inp_output] = msg
                    issues.append(PreflightIssue(
                        "error", "output-equals-input", msg))
                    self._mark_field_invalid(self.inp_output, True)
                parent = os.path.dirname(os.path.abspath(output))
                if parent and not os.path.isdir(parent):
                    msg = f"La cartella di output non esiste: {parent}"
                    errors[self.inp_output] = msg
                    issues.append(PreflightIssue(
                        "error", "missing-output-dir", msg))
                    self._mark_field_invalid(self.inp_output, True)
                elif parent and not os.access(parent, os.W_OK):
                    msg = f"La cartella di output non è scrivibile: {parent}"
                    errors[self.inp_output] = msg
                    issues.append(PreflightIssue(
                        "error", "readonly-output-dir", msg))
                    self._mark_field_invalid(self.inp_output, True)
                if (output and os.path.exists(output) and
                        not (input_path and same_file_path(input_path, output))):
                    issues.append(PreflightIssue(
                        "warning", "output-exists",
                        f"Il file di output esiste già e verrà sovrascritto: {output}"))

        # Crop and size validation
        crop_l = self._parse_int_field(self.inp_leftcrop, "Crop left", issues,
                                       errors, minimum=0)
        crop_r = self._parse_int_field(self.inp_rightcrop, "Crop right", issues,
                                       errors, minimum=0)
        crop_t = self._parse_int_field(self.inp_topcrop, "Crop top", issues,
                                       errors, minimum=0)
        crop_b = self._parse_int_field(self.inp_bottomcrop, "Crop bottom", issues,
                                       errors, minimum=0)
        if self.probe.vwidth and self.probe.vheight:
            l, r = crop_l or 0, crop_r or 0
            t, b = crop_t or 0, crop_b or 0
            if l + r >= self.probe.vwidth or t + b >= self.probe.vheight:
                msg = "Il crop supera le dimensioni del video sorgente"
                issues.append(PreflightIssue("error", "invalid-crop", msg))
                self._mark_field_invalid(self.inp_leftcrop, True)
                self._mark_field_invalid(self.inp_topcrop, True)
        width = self._parse_int_field(self.inp_width, "Larghezza", issues,
                                      errors, minimum=0)
        height = self._parse_int_field(self.inp_height, "Altezza", issues,
                                       errors, minimum=0)
        if self.chk_resize.isChecked() and (self.probe.has_video or
                                            self.inputfile):
            for value, widget, label in ((width, self.inp_width, "Larghezza"),
                                         (height, self.inp_height, "Altezza")):
                if value is not None:
                    if value <= 0:
                        msg = f"{label} deve essere maggiore di 0"
                        errors[widget] = msg
                        issues.append(PreflightIssue("error", "invalid-size", msg))
                        self._mark_field_invalid(widget, True)
                    elif value % 2:
                        msg = f"{label} deve essere pari (valore attuale {value})"
                        errors[widget] = msg
                        issues.append(PreflightIssue("error", "odd-size", msg))
                        self._mark_field_invalid(widget, True)
            mod = self.get_int(self.cmb_mod, 16)
            for value, widget, label in ((width, self.inp_width, "Larghezza"),
                                         (height, self.inp_height, "Altezza")):
                if value and mod and value % mod:
                    same_as_source = (
                        (widget is self.inp_width and value == self.probe.vwidth)
                        or (widget is self.inp_height and value == self.probe.vheight))
                    if not same_as_source:
                        issues.append(PreflightIssue(
                            "warning", "size-mod",
                            f"{label} {value} non è multipla di {mod}"))

        # LUT file validation
        if hasattr(self, "inp_lut"):
            lut_path = self.get_text(self.inp_lut).strip()
            if lut_path and not os.path.isfile(lut_path):
                msg = f"File LUT non trovato: {lut_path}"
                errors[self.inp_lut] = msg
                issues.append(PreflightIssue("error", "missing-lut", msg))
                self._mark_field_invalid(self.inp_lut, True)

        # Copy/remux with filters or HDR conversion
        mode = mode_id(self.cmb_mode)
        if mode in ("copy", "remux"):
            denoise_active = (
                hasattr(self, "cmb_denoise") and
                (self.cmb_denoise.currentData() or "off") != "off")
            deband_active = (hasattr(self, "chk_deband") and
                             self.chk_deband.isChecked())
            lut_active = (hasattr(self, "inp_lut") and
                          bool(self.get_text(self.inp_lut).strip()))
            active_filters = (
                self.chk_deinterlace.isChecked() or
                self.chk_avisynth.isChecked() or
                denoise_active or deband_active or lut_active or
                any((self.get_int(w, 0) or 0) > 0 for w in
                    (self.inp_leftcrop, self.inp_rightcrop,
                     self.inp_topcrop, self.inp_bottomcrop)) or
                (self.chk_resize.isChecked() and self.probe.has_video and
                 ((width and width != self.probe.vwidth) or
                  (height and height != self.probe.vheight))))
            hdr_mode = self.get_text(self.cmb_hdr)
            if active_filters or hdr_mode != "Auto (match source)":
                issues.append(PreflightIssue(
                    "warning", "copy-filters",
                    "Copy/Remux non applica filtri video o conversione HDR: "
                    "le opzioni verranno ignorate."))
            if hasattr(self, "cmb_hwaccel") and \
                    (self.cmb_hwaccel.currentData() or ""):
                issues.append(PreflightIssue(
                    "warning", "copy-hwaccel",
                    "La decodifica hardware non è usata con Copy/Remux."))

        # Errors reported by get_int during collect_options.
        for widget, msg in list(self._collect_int_errors.items()):
            if widget in errors:
                continue
            errors[widget] = msg
            issues.append(PreflightIssue("error", "invalid-field", msg))
            self._mark_field_invalid(widget, True)
        self._field_errors = errors
        return issues

    def _update_preflight_banner(self, issues):
        if issues is not None:
            self.preflight_issues = list(issues)
        if not hasattr(self, "lbl_preflight_banner"):
            return
        issues = self.preflight_issues or []
        visible = [i for i in issues
                   if getattr(i, "severity", "error") in ("error", "warning")]
        if not visible:
            self.lbl_preflight_banner.clear()
            self.lbl_preflight_banner.setVisible(False)
            self._style_banners()
            return
        lines = []
        for issue in visible:
            prefix = "Errore" if issue.severity == "error" else "Avviso"
            text = f"{prefix}: {issue.message}"
            if getattr(issue, "fix", ""):
                text += f" — {issue.fix}"
            lines.append(text)
        self.lbl_preflight_banner.setText("\n".join(lines))
        self.lbl_preflight_banner.setVisible(True)
        self._style_banners()

    def current_preflight_issues(self):
        return list(self.preflight_issues or [])

    def mode_id(self, value):
        return mode_id(value)

    def mode_is(self, row, mode):
        return mode_is(row, mode)

    def _t(self, text):
        """Translate a dynamic display string into the current UI language."""
        return _translate_label(text, getattr(self, "_ui_language", "en"))

    def _resolve_hwaccel(self, mode):
        """Resolve ``auto`` to a usable decode API, or software when none."""
        mode = str(mode or "").strip().lower()
        if mode != "auto":
            return mode
        encoders = getattr(self, "available_encoders", set()) or set()
        if any(str(name).endswith("_nvenc") for name in encoders):
            return "cuda"
        if any(str(name).endswith("_qsv") for name in encoders):
            return "qsv"
        if any(str(name).endswith("_vaapi") for name in encoders):
            try:
                device = _config.detect_vaapi_device()
            except Exception:
                device = None
            if device and os.path.exists(device):
                return "vaapi"
        if any(str(name).endswith("_videotoolbox") for name in encoders):
            return "videotoolbox"
        # Never force FFmpeg's -hwaccel auto here: it probes CUDA first and
        # emits noisy failures on systems without a CUDA driver.
        return ""

    def _set_quality_result(self, text):
        if not hasattr(self, "lbl_quality_result"):
            return
        self.lbl_quality_result.setText(self._t(text))
        self.lbl_quality_result.setVisible(bool(text))

    def _i18n_source(self, obj, attr, getter):
        key = "_i18n_src_" + attr
        if not hasattr(obj, key):
            try:
                setattr(obj, key, getter())
            except Exception:
                return ""
        return getattr(obj, key, "")

    def _i18n_set(self, obj, attr, getter, setter, lang):
        src = self._i18n_source(obj, attr, getter)
        if not isinstance(src, str) or not src:
            return
        value = _translate_label(src, lang)
        try:
            if getter() != value:
                setter(value)
        except Exception:
            pass

    def _retranslate_widget_tree(self, root, lang):
        """Translate static texts of *root* and its children in place."""
        if root is None:
            return
        widgets = [root]
        try:
            widgets += root.findChildren(QWidget)
        except Exception:
            pass
        for obj in widgets:
            if isinstance(obj, QLabel):
                self._i18n_set(obj, "text", obj.text, obj.setText, lang)
            elif isinstance(obj, QAbstractButton):
                self._i18n_set(obj, "text", obj.text, obj.setText, lang)
            elif isinstance(obj, QGroupBox):
                self._i18n_set(obj, "title", obj.title, obj.setTitle, lang)
            if isinstance(obj, QLineEdit):
                self._i18n_set(obj, "placeholder", obj.placeholderText,
                               obj.setPlaceholderText, lang)
            elif isinstance(obj, QPlainTextEdit):
                self._i18n_set(obj, "placeholder", obj.placeholderText,
                               obj.setPlaceholderText, lang)
            if isinstance(obj, QWidget):
                self._i18n_set(obj, "toolTip", obj.toolTip, obj.setToolTip, lang)
                self._i18n_set(obj, "accessibleName", obj.accessibleName,
                               obj.setAccessibleName, lang)
                self._i18n_set(obj, "accessibleDescription",
                               obj.accessibleDescription,
                               obj.setAccessibleDescription, lang)
            if isinstance(obj, QAction):
                self._i18n_set(obj, "text", obj.text, obj.setText, lang)
                self._i18n_set(obj, "toolTip", obj.toolTip, obj.setToolTip, lang)
                self._i18n_set(obj, "statusTip", obj.statusTip,
                               obj.setStatusTip, lang)
            if isinstance(obj, QMenu):
                self._i18n_set(obj, "title", obj.title, obj.setTitle, lang)
        try:
            actions = root.findChildren(QAction)
        except Exception:
            actions = []
        for action in actions:
            self._i18n_set(action, "text", action.text, action.setText, lang)
            self._i18n_set(action, "toolTip", action.toolTip,
                           action.setToolTip, lang)
            self._i18n_set(action, "statusTip", action.statusTip,
                           action.setStatusTip, lang)
        if root is self and hasattr(self, "tabs"):
            for index, key in enumerate(getattr(self, "_tab_keys", [])):
                if index < self.tabs.count():
                    self.tabs.setTabText(index, _translate_text(key, lang))
        if root is self and hasattr(self, "nav_sidebar"):
            for row in range(self.nav_sidebar.count()):
                item = self.nav_sidebar.item(row)
                if item is None:
                    continue
                if not hasattr(item, "_i18n_source_text"):
                    item._i18n_source_text = item.text()
                item.setText(_translate_text(item._i18n_source_text, lang))

    def _retranslate_ui(self, lang=None):
        lang = lang or getattr(self, "_ui_language", "en")
        self._ui_language = lang
        self._retranslate_widget_tree(self, lang)
        for method in ("_update_effective_output", "update_source_summary",
                       "update_theme_button", "_update_preflight_banner"):
            callback = getattr(self, method, None)
            if callback is None:
                continue
            try:
                if method == "_update_preflight_banner":
                    callback(self.preflight_issues)
                else:
                    callback()
            except Exception:
                pass

    def apply_language(self, language=None):
        """Install the .qm catalogue (if present) and retranslate the UI."""
        app = self.qapp or QApplication.instance()
        if app is None:
            return False
        if self.translator is not None:
            try:
                app.removeTranslator(self.translator)
            except Exception:
                pass
            self.translator = None
        explicit = language is not None
        pref = str(language if explicit else
                   (getattr(self, "_language_pref", "") or "")).strip()
        if explicit:
            self._language_pref = pref
            try:
                settings = app_settings()
                settings.setValue("language", pref)
                sync = getattr(_config, "sync_settings", sync_settings)
                sync()
            except Exception:
                pass
        if not pref:
            pref = "system"
        self._update_language_actions()
        resolved = _effective_language(pref)
        self._ui_language = resolved
        found_file = False
        loaded = False
        if resolved == "it":
            translator = QTranslator(self)
            candidates = []
            roots = [os.path.join(APP_DIR, "assets", "i18n"),
                     os.path.join(APP_DIR, "i18n")]
            cfg_i18n = getattr(_config, "I18N_DIR", None)
            if cfg_i18n:
                roots.insert(0, cfg_i18n)
            for root in roots:
                candidates += [
                    os.path.join(root, "autoffmpeg_it.qm"),
                    os.path.join(root, "autoffmpeg_it.qm.qm")]
            for path in candidates:
                if not os.path.exists(path):
                    continue
                found_file = True
                try:
                    if translator.load(path):
                        loaded = True
                        break
                except Exception:
                    pass
            if loaded:
                app.installTranslator(translator)
                self.translator = translator
        self._retranslate_ui(resolved)
        if resolved != "it":
            return False
        return bool(loaded or found_file)

    def _update_language_actions(self):
        pref = (getattr(self, "_language_pref", "") or "system").strip().lower()
        if pref not in ("system", "en", "it"):
            pref = "system"
        for name, action in (
                ("system", getattr(self, "action_language_system", None)),
                ("en", getattr(self, "action_language_en", None)),
                ("it", getattr(self, "action_language_it", None))):
            if action is not None:
                action.blockSignals(True)
                action.setChecked(name == pref)
                action.blockSignals(False)

    def set_language_preference(self, language):
        pref = str(language or "system").strip().lower()
        if pref not in ("system", "en", "it"):
            pref = "system"
        self._language_pref = pref
        loaded = self.apply_language(pref)
        self._update_language_actions()
        try:
            settings = app_settings()
            settings.setValue("language", pref)
            sync = getattr(_config, "sync_settings", sync_settings)
            sync()
        except Exception:
            pass
        self.log(f"[info] language preference: {pref} "
                 f"(translator={'loaded' if loaded else 'not loaded'})")
        return loaded

    def _update_audio_row_enabled(self, codec, bitrate, channels, sampling):
        c = codec.currentText()
        is_copy = c == "Copy"
        bitrate.setEnabled(not is_copy and c != "FLAC")
        channels.setEnabled(not is_copy)
        sampling.setEnabled(not is_copy)

    def make_language_combo(self, language=""):
        combo = QComboBox()
        combo.setEditable(True)
        combo.addItems(TRACK_LANGUAGE_CODES)
        combo.setEditText((language or "").strip().lower())
        combo.setMinimumWidth(52)
        combo.setMaximumWidth(84)
        combo.setSizePolicy(QSizePolicy.Policy.Preferred,
                            QSizePolicy.Policy.Fixed)
        combo.setToolTip("Track language (ISO 639-2 code, e.g. ita, eng)")
        combo.setAccessibleName("Lingua traccia")
        return combo

    def add_audio_row(self, stream_index, label, language=""):
        item = QListWidgetItem(self.audio_list)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(2, 1, 2, 1)
        layout.setSpacing(5)
        check = QCheckBox()
        check.setChecked(True)
        check.setToolTip("Include this audio track")
        check.setAccessibleName("Includi traccia audio")
        check.setAccessibleDescription("Abilita o escludi questa traccia audio")
        text = QLabel(label)
        text.setAccessibleName(label)
        lang = self.make_language_combo(language)
        codec = QComboBox()
        codec.addItems(AUDIO_CODECS)
        codec.setToolTip("Encoding for this audio track")
        codec.setAccessibleName("Codec audio")
        codec.setAccessibleDescription("Codec di codifica per questa traccia")
        encoder = QComboBox()
        encoder.addItems(AUDIO_ENCODERS)
        encoder.setToolTip("FFmpeg or an external audio encoder")
        encoder.setAccessibleName("Encoder audio")
        encoder.setMinimumWidth(64)
        encoder.setSizePolicy(QSizePolicy.Policy.Preferred,
                              QSizePolicy.Policy.Fixed)
        encoder_options = QLineEdit()
        encoder_options.setPlaceholderText("extra args")
        encoder_options.setToolTip(
            "Optional external encoder arguments, for example --quality 5")
        encoder_options.setAccessibleName("Argomenti encoder audio")
        encoder_options.setMinimumWidth(60)
        encoder_options.setSizePolicy(QSizePolicy.Policy.Preferred,
                                      QSizePolicy.Policy.Fixed)
        bitrate = QComboBox()
        bitrate.setEditable(True)
        bitrate.addItems(AUDIO_BITRATES)
        bitrate.setToolTip("Bitrate for this audio track in kbit/s")
        bitrate.setAccessibleName("Bitrate audio")
        bitrate.setAccessibleDescription("Bitrate audio in kbit/s")
        channels = QComboBox()
        for label_text, value in CHANNEL_CHOICES:
            channels.addItem(label_text, value)
        channels.setToolTip("Output channel count (original or downmix)")
        channels.setAccessibleName("Canali audio")
        sampling = QComboBox()
        sampling.setEditable(True)
        sampling.addItems(["auto", "22050", "44100", "48000", "96000"])
        sampling.setToolTip("Output sampling rate in Hz")
        sampling.setAccessibleName("Campionamento audio")
        sampling.setAccessibleDescription("Frequenza di campionamento in Hz")
        codec.setMinimumWidth(80)
        bitrate.setMinimumWidth(50)
        channels.setMinimumWidth(70)
        sampling.setMinimumWidth(56)
        for widget in (codec, bitrate, channels, sampling):
            widget.setSizePolicy(QSizePolicy.Policy.Preferred,
                                 QSizePolicy.Policy.Fixed)
        layout.addWidget(check)
        layout.addWidget(text, 1)
        layout.addWidget(QLabel("lang"))
        layout.addWidget(lang)
        layout.addWidget(codec)
        layout.addWidget(encoder)
        layout.addWidget(encoder_options)
        layout.addWidget(bitrate)
        layout.addWidget(channels)
        layout.addWidget(sampling)
        item.setSizeHint(row.sizeHint())
        self.audio_list.setItemWidget(item, row)
        self.audio_rows.append({
            "input_index": stream_index,
            "check": check,
            "lang": lang,
            "codec": codec,
            "encoder": encoder,
            "encoder_options": encoder_options,
            "bitrate": bitrate,
            "channels": channels,
            "sampling": sampling,
        })
        # Gray out bitrate/channels/sampling when the track is stream-copied.
        codec.currentIndexChanged.connect(
            lambda *_, b=bitrate, ch=channels, s=sampling:
            self._update_audio_row_enabled(codec, b, ch, s))
        for w in (codec, bitrate, channels, sampling):
            w.currentIndexChanged.connect(
                lambda *_: self.schedule_command_refresh())
        bitrate.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        sampling.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        lang.currentTextChanged.connect(
            lambda *_: self.schedule_command_refresh())
        encoder.currentIndexChanged.connect(
            lambda *_: self.on_audio_encoder_changed(
                codec, encoder, bitrate, channels, sampling))
        encoder_options.textChanged.connect(
            lambda *_: self.schedule_command_refresh())
        check.toggled.connect(lambda *_: self.schedule_command_refresh())
        self._update_audio_row_enabled(codec, bitrate, channels, sampling)

    def on_audio_encoder_changed(self, codec, encoder, bitrate, channels,
                                 sampling):
        forced = {"LAME": "MP3", "FAAC": "AAC",
                  "oggenc": "OGG (Vorbis)"}.get(encoder.currentText())
        if forced:
            idx = codec.findText(forced)
            if idx >= 0:
                codec.setCurrentIndex(idx)
        self._update_audio_row_enabled(codec, bitrate, channels, sampling)
        self.schedule_command_refresh()

    def add_subtitle_row(self, stream_index, label, language=""):
        item = QListWidgetItem(self.subtitle_list)
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(2, 0, 2, 0)
        check = QCheckBox()
        check.setChecked(True)
        check.setToolTip("Include this subtitle track")
        check.setAccessibleName("Includi sottotitolo")
        lang = self.make_language_combo(language)
        burn = QCheckBox("Burn")
        burn.setToolTip("Burn this subtitle into the video (text subs only)")
        burn.setAccessibleName("Masterizza sottotitolo")
        burn.setAccessibleDescription("Incorpora il sottotitolo nel video")
        layout.addWidget(check)
        layout.addWidget(QLabel(label), 1)
        layout.addWidget(QLabel("lang"))
        layout.addWidget(lang)
        layout.addWidget(burn)
        item.setSizeHint(row.sizeHint())
        self.subtitle_list.setItemWidget(item, row)
        self.subtitle_rows.append({"input_index": stream_index, "check": check,
                                   "lang": lang, "burn": burn})
        check.toggled.connect(lambda *_: self.schedule_command_refresh())
        lang.currentTextChanged.connect(lambda *_: self.schedule_command_refresh())
        burn.toggled.connect(lambda *_: self.schedule_command_refresh())

    def update_track_heights(self):
        """Size the audio/subtitle lists to fit their track count.

        Fewer tracks free vertical space for the resize/crop and HDR panels,
        which keeps those panels from being compressed on smaller windows.
        """
        audio_n = len(self.audio_rows)
        sub_n = len(self.subtitle_rows)
        self.audio_list.setMinimumHeight(min(max(audio_n, 1), 4) * 30 + 4)
        self.audio_list.setMaximumHeight(min(max(audio_n, 1), 8) * 40 + 12)
        self.subtitle_list.setMinimumHeight(min(max(sub_n, 1), 3) * 24 + 4)
        self.subtitle_list.setMaximumHeight(min(max(sub_n, 1), 7) * 32 + 10)
        self.audio_list.setSizePolicy(QSizePolicy.Policy.Expanding,
                                      QSizePolicy.Policy.Preferred)
        self.subtitle_list.setSizePolicy(QSizePolicy.Policy.Expanding,
                                         QSizePolicy.Policy.Preferred)

    def fit_edit_to_content(self, edit, min_h=34, max_h=200):
        """Resize a QPlainTextEdit to fit the lines it currently contains."""
        text = edit.toPlainText()
        n_lines = text.count("\n") + 1 if text.strip() else 1
        line_h = edit.fontMetrics().lineSpacing()
        doc = edit.document()
        extra = 2 * int(doc.documentMargin()) + 2 * edit.frameWidth() + 4
        h = n_lines * line_h + extra
        edit.setFixedHeight(max(min_h, min(max_h, int(h))))

    # ------------------------------------------------------------------ #
    # Analysis
    # ------------------------------------------------------------------ #
    def _clear_analysis_state(self):
        self.audio_tracks = []
        self.subtitle_tracks = []
        self.audio_rows = []
        self.subtitle_rows = []
        self.probe = ProbeInfo()
        if hasattr(self, "audio_list"):
            self.audio_list.clear()
        if hasattr(self, "subtitle_list"):
            self.subtitle_list.clear()
        if hasattr(self, "audio_list"):
            self.update_track_heights()

    def _input_plan_options(self):
        """Return EncodeOptions sufficient to build the current input plan."""
        av = AvisynthOptions(
            enabled=self.chk_avisynth.isChecked(),
            script_path=self.get_text(self.inp_avs_path).strip(),
            script_text=self.txt_avs.toPlainText(),
            source_filter=self.get_text(self.cmb_avs_source),
            plugin_paths=[p.strip() for p in
                          self.get_text(self.inp_avs_plugins).split(";")
                          if p.strip()],
            filter_mode=self.cmb_avs_filter_mode.currentData() or "script")
        bluray = BlurayOptions(
            enabled=self.bluray_enabled,
            path=self.get_text(self.inp_bluray_path).strip(),
            playlist=self.spin_bluray_playlist.value(),
            angle=self.spin_bluray_angle.value(),
            chapter=self.spin_bluray_chapter.value())
        return EncodeOptions(
            inputfile=self.inputfile, container=self.container,
            avisynth=av, bluray=bluray,
            outputfile=self._effective_output_path() or "")

    def _current_input_plan(self):
        try:
            options = self._input_plan_options()
            return build_input_plan(options, self.probe), options
        except Exception as exc:
            self.log(f"[warning] could not build input plan: {exc}")
            return None, None

    def _probe_args_for_analyze(self):
        plan, _options = self._current_input_plan()
        if plan and plan.inputs:
            index = 0 if (self.bluray_enabled or plan.video_index == 0) \
                else 0
            # For an external AviSynth script paired with a media file,
            # probe the original media so audio/subtitle metadata is available.
            if (not self.bluray_enabled and
                    Path(self.inputfile).suffix.lower() != ".avs" and
                    len(plan.inputs) > 1):
                index = 0
            elif plan.video_index < len(plan.inputs):
                index = plan.video_index
            path = plan.inputs[index]
            args = list(plan.input_options.get(index, []))
            if Path(path).suffix.lower() == ".avs":
                args += ["-f", "avisynth"]
            args += ["-i", path]
            return args
        if self.bluray_enabled:
            av = BlurayOptions(
                enabled=True,
                path=self.get_text(self.inp_bluray_path),
                playlist=self.spin_bluray_playlist.value(),
                angle=self.spin_bluray_angle.value(),
                chapter=self.spin_bluray_chapter.value())
            return bluray_input_options(av) + ["-i", bluray_url(av)]
        if Path(self.inputfile).suffix.lower() == ".avs":
            return ["-f", "avisynth", "-i", self.inputfile]
        return ["-i", self.inputfile]

    def analyze(self):
        """Synchronous probe (kept for callers/tests); load_file uses async."""
        self._load_generation += 1
        generation = self._load_generation
        self._clear_analysis_state()
        if not os.path.exists(self.inputfile):
            if not self.bluray_enabled or not os.path.exists(
                    self.get_text(self.inp_bluray_path)):
                return False
        data, error = _probe_json_sync(
            self.binaries.ffprobe, self._probe_args_for_analyze(), timeout=60)
        if data is None:
            self.log(f"[error] ffprobe failed: {error}")
            self.update_info()
            self.update_source_summary()
            return False
        return self._apply_probe_data(data, generation)

    def analyze_async(self):
        """Start analysis in a worker thread; stale results are discarded."""
        self._load_generation += 1
        generation = self._load_generation
        self._clear_analysis_state()
        if not os.path.exists(self.inputfile):
            if not self.bluray_enabled or not os.path.exists(
                    self.get_text(self.inp_bluray_path)):
                return False
        args = self._probe_args_for_analyze()
        if self.analyze_thread is not None and self.analyze_thread.isRunning():
            try:
                self.analyze_thread.cancel()
            except Exception:
                pass
        worker = ProbeWorker(self.binaries.ffprobe, args, token=generation,
                             parent=self)
        worker.succeeded.connect(self._on_probe_succeeded)
        worker.failed.connect(self._on_probe_failed)
        worker.finished.connect(self._on_analyze_thread_finished)
        self._track_worker(worker)
        self.analyze_thread = worker
        self.lbl_status.setText("Analisi sorgente...")
        self.log(f"[info] analyzing {Path(self.inputfile or self.get_text(self.inp_bluray_path)).name}...")
        worker.start()
        return True

    def _on_probe_succeeded(self, data):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._load_generation:
            return
        if not self._apply_probe_data(data, token):
            return
        self.lbl_status.setText("Ready")

    def _on_probe_failed(self, message):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._load_generation:
            return
        if message and message != "cancelled":
            self.log(f"[error] ffprobe failed: {message}")
        self.lbl_status.setText("Analisi fallita")

    def _on_analyze_thread_finished(self):
        worker = self.sender()
        if self.analyze_thread is worker:
            self.analyze_thread = None
        self._untrack_worker(worker)

    def _apply_probe_data(self, data, generation=None):
        if generation is not None and generation != self._load_generation:
            return False
        self.audio_list.clear()
        self.subtitle_list.clear()
        self.audio_rows = []
        self.subtitle_rows = []
        self.probe = parse_probe_data(data)
        self.audio_tracks = list(self.probe.audio_tracks)
        self.subtitle_tracks = list(self.probe.subtitle_tracks)
        for aidx, s in enumerate(self.audio_tracks):
            tags = s.get("tags", {}) or {}
            lang = tags.get("language") or tags.get("LANGUAGE") or ""
            title = tags.get("title") or tags.get("Title") or ""
            label = (f"Track {aidx}: {s.get('codec_name', '?')} "
                     f"{s.get('channel_layout', '')} "
                     f"{s.get('sample_rate', '')} Hz")
            if lang:
                label += f"  [{lang_name(lang)}]"
            if title:
                label += f"  -  {title}"
            self.add_audio_row(aidx, label, stream_language(s) or "")
        for sidx, s in enumerate(self.subtitle_tracks):
            tags = s.get("tags", {}) or {}
            lang = tags.get("language") or tags.get("LANGUAGE") or ""
            title = tags.get("title") or tags.get("Title") or ""
            label = f"Track {sidx}: {s.get('codec_name', '?')}"
            if lang:
                label += f"  [{lang_name(lang)}]"
            if title:
                label += f"  -  {title}"
            self.add_subtitle_row(sidx, label, stream_language(s) or "")
        if getattr(self.probe, "master_display", "") and \
                not self.inp_masterdisplay.text().strip():
            self.inp_masterdisplay.setText(str(self.probe.master_display))
        max_cll = getattr(self.probe, "max_cll", "")
        max_fall = getattr(self.probe, "max_fall", "")
        if (max_cll or max_fall) and not self.inp_maxcll.text().strip():
            self.inp_maxcll.setText(
                f"{max_cll},{max_fall}" if max_cll and max_fall
                else str(max_cll or max_fall))
        self.update_track_heights()
        self.update_size_from_source()
        self.update_info()
        self.update_source_summary()
        source_name = Path(self.inputfile).name if self.inputfile else \
            self.get_text(self.inp_bluray_path)
        self.log(f"[info] analyzed {source_name}: "
                 f"{self.probe.vwidth}x{self.probe.vheight} @ "
                 f"{self.probe.framerate:.2f} fps, {self.probe.duration:.1f}s, "
                 f"{len(self.audio_tracks)} audio, {len(self.subtitle_tracks)} subs")
        self.schedule_command_refresh()
        return True

    def update_info(self):
        if not self.probe.has_video and not self.audio_tracks:
            lines = [f"File      : {self.inputfile}",
                     f"Duration  : {self.probe.duration:.2f} s"]
        else:
            lines = [f"File      : {self.inputfile}",
                     f"Duration  : {self.probe.duration:.2f} s"]
            if self.probe.has_video:
                lines.append(
                    f"Video     : {self.probe.vwidth}x{self.probe.vheight} "
                    f"@ {self.probe.framerate:.3f} fps")
            for attr, label in (
                    ("pix_fmt", "Pixel fmt"), ("color_range", "Range"),
                    ("color_primaries", "Primaries"),
                    ("color_trc", "Transfer"),
                    ("chroma_location", "Chroma loc"),
                    ("field_order", "Field order"),
                    ("rotation", "Rotation"),
                    ("master_display", "Master display"),
                    ("max_cll", "MaxCLL"), ("max_fall", "MaxFALL"),
                    ("hdr10plus", "HDR10+")):
                value = getattr(self.probe, attr, "")
                if value not in ("", 0, None, False):
                    lines.append(f"{label:<10}: {value}")
            for s in (self.probe.audio_tracks or []):
                tags = s.get("tags", {}) or {}
                lang = tags.get("language") or tags.get("LANGUAGE") or ""
                lines.append(
                    f"Audio     : {s.get('codec_name')} "
                    f"{s.get('channel_layout', '')} "
                    f"{s.get('sample_rate', '')} Hz"
                    + (f"  [{lang_name(lang)}]" if lang else ""))
            self.txt_info.setPlainText("\n".join(lines))
        if self.probe.has_video:
            if self.probe.source_dv:
                prof = (f" profile {self.probe.dv_profile}"
                        if self.probe.dv_profile else "")
                label = (f"Source: Dolby Vision{prof} detected. "
                         f"Select \"Dolby Vision\" to re-encode with RPU.")
            elif self.probe.source_hdr_info:
                trc = self.probe.source_hdr_info[1]
                label = (f"Source: HDR detected ({trc}). "
                         f"\"Auto\" will preserve HDR.")
            else:
                label = "Source: SDR (no HDR metadata)."
        else:
            label = "No video stream."
        self.lbl_hdrinfo.setText(self._t(label))
        self.lbl_hdrinfo.setVisible(bool(label))

    def update_source_summary(self):
        if not self.probe.has_video:
            self.lbl_source_summary.setText(
                self.inputfile or self._t("No file loaded"))
            self._fit_source_box(1)
            return
        if self.probe.duration >= 3600:
            duration = f"{self.probe.duration / 3600:.1f} h"
        elif self.probe.duration >= 60:
            duration = f"{self.probe.duration / 60:.1f} min"
        else:
            duration = f"{self.probe.duration:.1f} s"
        video = (f"{self.probe.vwidth}x{self.probe.vheight} @ "
                 f"{self.probe.framerate:.2f} fps")
        if self.probe.source_dv:
            color = "Dolby Vision" + (
                f" profile {self.probe.dv_profile}" if self.probe.dv_profile else "")
        elif self.probe.source_hdr_info:
            color = f"HDR ({self.probe.source_hdr_info[1]})"
        else:
            color = "SDR"
        summary = (f"{Path(self.inputfile).name} · {self._t('Video:')} "
                   f"{video} · {len(self.audio_tracks)} {self._t('Audio:')} "
                   f"· {len(self.subtitle_tracks)} {self._t('Subs:')} · {color}")
        self.lbl_source_summary.setText(summary)
        self.lbl_source_summary.setToolTip(
            f"{Path(self.inputfile).name}\n{self._t('Video:')} {video} · "
            f"{self._t('Duration:')} {duration}\n"
            f"{self._t('Audio:')} {len(self.audio_tracks)} · "
            f"{self._t('Subtitles:')} {len(self.subtitle_tracks)} · "
            f"{self._t('Color:')} {color}")
        self._fit_source_box(1)

    def _fit_source_box(self, n_lines):
        if not hasattr(self, "source_box") or self.source_box is None:
            return
        self.source_box.setMaximumHeight(40)

    def update_size_from_source(self):
        if self.probe.vwidth and self.probe.vheight:
            self.inp_width.setText(str(self.probe.vwidth))
            self.inp_height.setText(str(self.probe.vheight))
            self.silentscale()

    # ------------------------------------------------------------------ #
    # HDR / hardware helpers
    # ------------------------------------------------------------------ #
    def on_hdr_changed(self):
        m = self.get_text(self.cmb_hdr)
        enable_meta = (m == "HDR10+ (dynamic metadata)")
        self.inp_hdr_meta.setEnabled(enable_meta)
        self.btn_hdr_meta.setEnabled(enable_meta)
        hard_hdr = m in ("HDR10 (BT.2020 / PQ)", "HLG (BT.2020 / HLG)",
                         "HDR10+ (dynamic metadata)",
                         "Dolby Vision (source RPU)")
        if hard_hdr and self.get_text(self.cmb_hw) != "None":
            self.set_text(self.cmb_hw, "None")
        self.cmb_hw.setEnabled(not hard_hdr)

    def choose_hdr_meta(self):
        f, _ = QFileDialog.getOpenFileName(
            self, "HDR10+ JSON metadata", self.lastdir,
            "JSON (*.json);;All files (*.*)")
        if f:
            self.inp_hdr_meta.setText(f)

    def choose_lut_file(self):
        f, _ = QFileDialog.getOpenFileName(
            self, self._dialog_title("Scegli LUT"), self.lastdir,
            "LUT 3D (*.cube *.3dl);;All files (*.*)")
        if f:
            self.inp_lut.setText(f)
            self.lastdir = os.path.dirname(os.path.abspath(f))

    # ------------------------------------------------------------------ #
    # Device profiles
    # ------------------------------------------------------------------ #
    def _combo_find_text_ci(self, combo, text):
        if combo is None or text is None:
            return -1
        wanted = str(text).strip().lower()
        if not wanted:
            return -1
        for index in range(combo.count()):
            if combo.itemText(index).strip().lower() == wanted:
                return index
        for index in range(combo.count()):
            if combo.itemData(index) is not None and \
                    str(combo.itemData(index)).strip().lower() == wanted:
                return index
        return -1

    def _preset_name_for_profile(self, settings):
        preferred = (settings.get("preset") or settings.get("preset_name")
                     or settings.get("profile") or
                     settings.get("profile_name") or "")
        sources = getattr(self, "preset_sources", {}) or {}
        if preferred:
            pref = str(preferred)
            if pref in sources:
                return pref
            for name in sources:
                if name.lower() == pref.lower():
                    return name
            for index in range(self.cmb_preset.count()):
                if self.cmb_preset.itemText(index).strip().lower() == \
                        pref.strip().lower():
                    return self.cmb_preset.itemText(index)
        family = settings.get("family") or settings.get("video_encoder") or \
            settings.get("codec") or ""
        family = detect_family(str(family)) if family else ""
        xpreset = settings.get("xpreset") or settings.get("preset_speed") or ""
        candidates = []
        if family in ("x264", "x265"):
            if xpreset:
                candidates.append(
                    ("H.264 - " if family == "x264" else "H.265 - ") +
                    str(xpreset))
            candidates += [
                ("H.264 - CRF" if family == "x264" else "H.265 - CRF"),
                ("H.264 - medium" if family == "x264" else "H.265 - medium"),
            ]
        elif family == "av1":
            candidates += ["AV1 - 8", "AV1 - libaom", "AV1 - rav1e"]
        elif family == "vp9":
            candidates += ["VP9 - good", "VP9 - best", "VP9 - realtime"]
        elif family == "ffv1":
            candidates += ["FFV1"]
        elif family == "prores":
            candidates += ["ProRes 422", "ProRes HQ"]
        elif family == "x266":
            candidates += ["VVC / x266 - libvvenc"]
        for candidate in candidates:
            if candidate in sources:
                return candidate
            for name in sources:
                if name.lower() == candidate.lower():
                    return name
        for name, src in sources.items():
            if family and src.get("family") == family:
                if xpreset and src.get("xpreset") and \
                        src.get("xpreset") != xpreset:
                    continue
                return name
        for name, src in sources.items():
            if family and src.get("family") == family:
                return name
        return ""

    def _apply_device_profile(self, name, settings):
        if not isinstance(settings, dict) or not settings:
            return
        preset_name = self._preset_name_for_profile(settings)
        if preset_name:
            if self.cmb_preset.findText(preset_name) < 0:
                # The preset may be hidden by an external-encoder filter.
                ext_idx = self.cmb_external_encoder.findData("")
                if ext_idx >= 0:
                    self.cmb_external_encoder.blockSignals(True)
                    self.cmb_external_encoder.setCurrentIndex(ext_idx)
                    self.cmb_external_encoder.blockSignals(False)
                self.refresh_preset_filter(preset_name)
            idx = self.cmb_preset.findText(preset_name)
            if idx < 0:
                for i in range(self.cmb_preset.count()):
                    if self.cmb_preset.itemText(i).lower() == \
                            preset_name.lower():
                        idx = i
                        break
            if idx >= 0:
                self.cmb_preset.setCurrentIndex(idx)
        mode_value = settings.get("mode")
        if mode_value:
            idx = self.cmb_mode.findData(mode_id(mode_value))
            if idx < 0:
                idx = self._combo_find_text_ci(self.cmb_mode, mode_value)
            if idx >= 0:
                self.cmb_mode.setCurrentIndex(idx)
        container_value = settings.get("container")
        if container_value:
            container_val = _known_container_value(container_value)
            idx = self.cmb_container.findData(container_val)
            if idx < 0:
                idx = self._combo_find_text_ci(
                    self.cmb_container, container_value)
            if idx >= 0:
                self.cmb_container.setCurrentIndex(idx)
        quality = settings.get("quality", settings.get("crf",
                                                        settings.get("qp")))
        if quality is not None:
            try:
                q = int(round(float(quality)))
                if str(settings.get("family", "")).lower() == "ffv1" and \
                        q < self.sld_quality.minimum():
                    self.sld_quality.setRange(0, max(31, self.sld_quality.maximum()))
                    self.spin_quality.setRange(0, max(31, self.spin_quality.maximum()))
                lo = self.sld_quality.minimum()
                hi = self.sld_quality.maximum()
                q = max(lo, min(hi, q))
                self.sld_quality.setValue(q)
                self.spin_quality.setValue(q)
            except (TypeError, ValueError):
                pass
        hdr = settings.get("hdr_mode") or settings.get("hdr")
        if hdr:
            idx = self._combo_find_text_ci(self.cmb_hdr, hdr)
            if idx >= 0:
                self.cmb_hdr.setCurrentIndex(idx)
        framerate = settings.get("framerate") or settings.get("fps")
        if framerate:
            self.cmb_framerate.setEditText(str(framerate))
        video_bitrate = settings.get("video_bitrate", settings.get("bitrate"))
        if video_bitrate is not None:
            self.inp_bitrate.setText(str(video_bitrate))
        denoise = settings.get("denoise")
        if denoise and hasattr(self, "cmb_denoise"):
            idx = self.cmb_denoise.findData(str(denoise).lower())
            if idx < 0:
                idx = self._combo_find_text_ci(self.cmb_denoise, denoise)
            if idx >= 0:
                self.cmb_denoise.setCurrentIndex(idx)
        if "deband" in settings and hasattr(self, "chk_deband"):
            self.chk_deband.setChecked(bool(settings.get("deband")))
        if settings.get("lut_path") and hasattr(self, "inp_lut"):
            self.inp_lut.setText(str(settings.get("lut_path")))
        hwaccel = settings.get("hwaccel")
        if hwaccel and hasattr(self, "cmb_hwaccel"):
            idx = self.cmb_hwaccel.findData(str(hwaccel).lower())
            if idx < 0:
                idx = self._combo_find_text_ci(self.cmb_hwaccel, hwaccel)
            if idx >= 0:
                self.cmb_hwaccel.setCurrentIndex(idx)
        # Audio: list/dict or top-level audio_codec/audio_bitrate.
        audio_spec = settings.get("audio") or settings.get("audio_tracks")
        top_codec = settings.get("audio_codec") or \
            settings.get("audio_codec_name")
        top_bitrate = settings.get("audio_bitrate")
        if isinstance(audio_spec, dict):
            top_codec = top_codec or audio_spec.get("codec") or \
                audio_spec.get("audio_codec")
            top_bitrate = top_bitrate or audio_spec.get("bitrate") or \
                audio_spec.get("audio_bitrate")
        for row_index, row in enumerate(self.audio_rows):
            if not row["check"].isChecked():
                continue
            spec = {}
            if isinstance(audio_spec, list):
                if row_index < len(audio_spec) and isinstance(
                        audio_spec[row_index], dict):
                    spec = audio_spec[row_index]
            elif isinstance(audio_spec, dict):
                spec = audio_spec
            codec = spec.get("codec") or spec.get("audio_codec") or top_codec
            bitrate = spec.get("bitrate") or spec.get("audio_bitrate") or \
                top_bitrate
            if codec:
                idx = self._combo_find_text_ci(row["codec"], codec)
                if idx >= 0:
                    row["codec"].setCurrentIndex(idx)
            if bitrate is not None:
                row["bitrate"].setEditText(str(bitrate))
            encoder = spec.get("encoder")
            if encoder:
                idx = self._combo_find_text_ci(row["encoder"], encoder)
                if idx >= 0:
                    row["encoder"].setCurrentIndex(idx)
        if "resize" in settings:
            self.chk_resize.setChecked(bool(settings.get("resize")))
        width = settings.get("width")
        height = settings.get("height")
        if self.chk_resize.isChecked() and (width or height):
            if width:
                self.inp_width.setText(str(int(width)))
            if height:
                self.inp_height.setText(str(int(height)))
            if width and height:
                try:
                    self.inp_dar.setText(
                        f"{float(width) / float(height):.4f}")
                except (TypeError, ValueError, ZeroDivisionError):
                    pass
            else:
                self.silentscale()
        self.log(f"[info] device profile applied: {name}")
        self._update_effective_output()
        self._update_preflight_banner(self._validate_fields())
        self.schedule_command_refresh()

    def on_device_profile_changed(self):
        if getattr(self, "_loading_settings", False):
            return
        name = self.cmb_device_profile.currentText().strip()
        settings = getattr(self, "_device_profiles", {}).get(name, {})
        if not name or name.lower() in ("personalizzato", "custom") or \
                not settings:
            return
        self._apply_device_profile(name, settings)

    def apply_device_profile(self, name):
        name = str(name or "").strip()
        settings = getattr(self, "_device_profiles", {}).get(name)
        if settings is None:
            for label, values in device_profile_entries():
                if label.lower() == name.lower():
                    settings = values
                    name = label
                    break
        if not settings:
            return False
        self._apply_device_profile(name, settings)
        return True

    # ------------------------------------------------------------------ #
    # Quality metrics / adaptive CRF
    # ------------------------------------------------------------------ #
    def _quality_metric_id(self):
        if not hasattr(self, "cmb_quality_metric"):
            return ""
        return str(self.cmb_quality_metric.currentData() or "").strip().lower()

    def _quality_output_path(self):
        output = self._effective_output_path() or self.outputfile
        if output and os.path.isfile(output):
            return output
        if self.last_job_output and os.path.isfile(self.last_job_output):
            return self.last_job_output
        return output

    def measure_quality(self, output_path=None, auto=False):
        if self._busy_kind in ("encode", "mux"):
            return None
        metric = self._quality_metric_id()
        if not metric:
            message = "Seleziona una metrica di qualità (SSIM/PSNR/VMAF)."
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result(message)
            self.log("[quality] " + message)
            return None
        reference = self.inputfile
        if not reference or not os.path.isfile(reference):
            message = "File di input mancante per la misura qualità."
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result(message)
            self.log("[quality] " + message)
            return None
        distorted = output_path or self._quality_output_path()
        if not distorted or not os.path.isfile(distorted):
            message = "Output non trovato: esegui prima la codifica."
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result(message)
            self.log("[quality] " + message)
            return None
        if self.quality_worker is not None and self.quality_worker.isRunning():
            try:
                self.quality_worker.cancel()
            except Exception:
                pass
        self._quality_generation += 1
        token = self._quality_generation
        worker = QualityWorker(
            self.binaries.ffmpeg, reference, distorted, [metric],
            token=token, parent=self)
        worker.result.connect(self._on_quality_result)
        worker.error.connect(self._on_quality_error)
        worker.log_line.connect(self.append_log)
        worker.finished.connect(self._on_quality_finished)
        self._track_worker(worker)
        self.quality_worker = worker
        if hasattr(self, "btn_quality_measure"):
            self.btn_quality_measure.setEnabled(False)
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result(
                f"Misura {metric.upper()} in corso...")
        self.log(f"[quality] measuring {metric.upper()} on "
                 f"{Path(distorted).name}...")
        worker.start()
        return worker

    def _on_quality_result(self, metrics):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._quality_generation:
            return
        self.last_quality_result = dict(metrics or {})
        parts = []
        for key in ("ssim", "psnr", "vmaf"):
            value = _metric_value(metrics, key)
            if value is None:
                continue
            if key == "ssim":
                parts.append(f"SSIM: {value:.4f}")
            elif key == "psnr":
                parts.append(f"PSNR: {value:.2f} dB")
            else:
                parts.append(f"VMAF: {value:.2f}")
        if not parts:
            parts = [f"{k.upper()}: {v}" for k, v in (metrics or {}).items()]
        text = " | ".join(parts) if parts else "Nessuna metrica rilevata"
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result("Qualità: " + text)
        self.log("[quality] " + text)

    def _on_quality_error(self, message):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._quality_generation:
            return
        message = str(message or "")
        if message == "cancelled":
            self.log("[info] quality measurement cancelled")
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result("Misura qualità annullata")
            return
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result(f"Errore qualità: {message}")
        self.log(f"[error] quality measurement failed: {message}")

    def _on_quality_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.quality_worker is worker:
            self.quality_worker = None
        if hasattr(self, "btn_quality_measure"):
            self.btn_quality_measure.setEnabled(self._busy_kind is None)

    def _maybe_auto_quality_measure(self):
        if not hasattr(self, "chk_quality_auto"):
            return
        if not self.chk_quality_auto.isChecked():
            return
        if not self._quality_metric_id():
            self.log("[quality] Misura dopo la codifica attiva ma nessuna "
                     "metrica selezionata")
            return
        output = self.last_job_output or self._quality_output_path()
        if not output or not os.path.isfile(output):
            return
        self.measure_quality(output_path=output, auto=True)

    def _adaptive_family(self):
        preset = self.current_preset() if hasattr(self, "cmb_preset") else {}
        family = str(preset.get("family", "") or "").lower()
        if family:
            return family
        return detect_family(self.get_text(self.cmb_preset)) \
            if hasattr(self, "cmb_preset") else "x264"

    def on_adaptive_crf_toggled(self, enabled):
        enabled = bool(enabled)
        if hasattr(self, "spin_vmaf_target"):
            self.spin_vmaf_target.setEnabled(enabled)
        if hasattr(self, "btn_adaptive_crf"):
            self.btn_adaptive_crf.setEnabled(
                enabled and getattr(self, "_busy_kind", None) is None)

    def run_adaptive_crf(self):
        if self._busy_kind in ("encode", "mux"):
            return None
        if not self.inputfile or not os.path.isfile(self.inputfile):
            message = "File di input mancante per il calcolo CRF adattiva."
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result(message)
            self.log("[adaptive-crf] " + message)
            return None
        if self.adaptive_worker is not None and \
                self.adaptive_worker.isRunning():
            try:
                self.adaptive_worker.cancel()
            except Exception:
                pass
        family = self._adaptive_family()
        target = float(self.spin_vmaf_target.value())
        options = self.collect_options()
        self._adaptive_generation += 1
        token = self._adaptive_generation
        worker = AdaptiveCrfWorker(
            self.binaries.ffmpeg, self.inputfile, family,
            self.current_preset(), target,
            trim_start=self.get_text(self.inp_trim_start).strip(),
            hwaccel=getattr(options, "hwaccel", ""),
            token=token, parent=self)
        worker.result.connect(self._on_adaptive_result)
        worker.error.connect(self._on_adaptive_error)
        worker.log_line.connect(self.append_log)
        worker.finished.connect(self._on_adaptive_finished)
        self._track_worker(worker)
        self.adaptive_worker = worker
        if hasattr(self, "btn_adaptive_crf"):
            self.btn_adaptive_crf.setEnabled(False)
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result(
                f"Calcolo CRF adattiva (target VMAF {target:g})...")
        self.log(f"[adaptive-crf] starting search: family={family}, "
                 f"target VMAF={target:g}")
        worker.start()
        return worker

    def _on_adaptive_result(self, result):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._adaptive_generation:
            return
        if isinstance(result, dict):
            crf = result.get("crf")
            samples = result.get("samples", {}) or {}
        elif isinstance(result, (tuple, list)) and result:
            crf = result[0]
            samples = result[1] if len(result) > 1 and isinstance(
                result[1], dict) else {}
        else:
            crf = result
            samples = {}
        if crf is None:
            return
        try:
            crf_int = int(crf)
        except (TypeError, ValueError):
            return
        lo = self.sld_quality.minimum()
        hi = self.sld_quality.maximum()
        crf_int = max(lo, min(hi, crf_int))
        self.sld_quality.setValue(crf_int)
        self.spin_quality.setValue(crf_int)
        if mode_id(self.cmb_mode) not in ("copy", "remux", "audio"):
            idx = self.cmb_mode.findData("crf")
            if idx < 0:
                idx = self.cmb_mode.findText("Quality (CRF)")
            if idx >= 0 and self.cmb_mode.currentIndex() != idx:
                self.cmb_mode.setCurrentIndex(idx)
        self.last_adaptive_crf = crf_int
        samples_text = ", ".join(
            f"{k}:{float(v):.2f}" for k, v in sorted(
                samples.items(), key=lambda item: int(item[0])))
        text = f"CRF adattiva: {crf_int}"
        if samples_text:
            text += f"  [{samples_text}]"
        target = getattr(self, "spin_vmaf_target", None)
        try:
            target_value = float(target.value()) if target is not None else 0.0
        except Exception:
            target_value = 0.0
        if samples and target_value > 0:
            best_vmaf = max(float(v) for v in samples.values())
            if best_vmaf < target_value:
                warning = (
                    f"target VMAF {target_value:g} non raggiungibile "
                    f"(massimo {best_vmaf:.2f}); scelto CRF {crf_int}")
                self.log("[warning] adaptive CRF: " + warning)
                if hasattr(self, "lbl_quality_result"):
                    self._set_quality_result(text + " - " + warning)
                    self.log("[adaptive-crf] " + text)
                    self.schedule_command_refresh()
                    return
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result(text)
        self.log("[adaptive-crf] " + text)
        self.schedule_command_refresh()

    def _on_adaptive_error(self, message):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._adaptive_generation:
            return
        message = str(message or "")
        if message == "cancelled":
            self.log("[info] adaptive CRF cancelled")
            if hasattr(self, "lbl_quality_result"):
                self._set_quality_result("CRF adattiva annullata")
            return
        if hasattr(self, "lbl_quality_result"):
            self._set_quality_result(f"Errore CRF adattiva: {message}")
        self.log(f"[error] adaptive CRF failed: {message}")

    def _on_adaptive_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.adaptive_worker is worker:
            self.adaptive_worker = None
        if hasattr(self, "btn_adaptive_crf") and hasattr(self, "chk_adaptive_crf"):
            self.on_adaptive_crf_toggled(self.chk_adaptive_crf.isChecked())

    # ------------------------------------------------------------------ #
    # Resize / crop
    # ------------------------------------------------------------------ #
    def silentscale(self):
        if not self.probe.vwidth or not self.probe.vheight:
            return
        width = self.get_int(self.inp_width)
        height = self.get_int(self.inp_height)
        if not width or not height:
            return
        if width != self.probe.vwidth or height != self.probe.vheight:
            mod = max(2, self.get_int(self.cmb_mod, 16))
            height = round_by(width / (self.probe.vwidth / self.probe.vheight),
                              mod)
            if height <= 0:
                height = mod
            self.inp_height.setText(str(height))
        if height > 0 and width > 0:
            self.inp_dar.setText(f"{width / height:.4f}")

    def on_size_pct(self):
        if not self.probe.vwidth:
            return
        pct = self.sld_trackwidth.value()
        width = round_by(self.probe.vwidth * pct / 100, 2)
        self.inp_width.setText(str(width))
        self.silentscale()

    def on_resize_toggled(self, enabled):
        for wd in (self.inp_width, self.inp_height, self.cmb_mod,
                   self.sld_trackwidth, self.inp_leftcrop, self.inp_rightcrop,
                   self.inp_topcrop, self.inp_bottomcrop):
            wd.setEnabled(enabled)

    def on_preset_changed(self):
        if hasattr(self, "tbl_encoder_options") and self._encoder_profile_name:
            self.encoder_profile_overrides[self._encoder_profile_name] = \
                self.encoder_options_from_table(include_disabled=True)
        family = self.current_preset().get("family", "x264")
        if family in ("x264", "x265", "x266"):
            lo, hi, label = 0, 51, "Quality:"
            tooltip = "CRF quality; lower values mean higher quality"
        elif family in ("vp9", "av1"):
            lo, hi, label = 0, 63, "Quality:"
            tooltip = "CRF quality; lower values mean higher quality"
        else:
            lo, hi, label = 2, 31, "Quality:"
            tooltip = "Qscale quality; lower values mean higher quality"
        self.sld_quality.setRange(lo, hi)
        self.spin_quality.setRange(lo, hi)
        self.lbl_quality.setText(label)
        self.lbl_quality.setToolTip(tooltip)
        if family == "copy":
            idx = self.cmb_mode.findData("copy")
            if idx < 0:
                idx = self.cmb_mode.findText("Copy video")
            if idx >= 0:
                self.cmb_mode.setCurrentIndex(idx)
        if hasattr(self, "cmb_encoder_family") and \
                family in ENCODER_OPTION_SPECS:
            self._encoder_profile_name = self.get_text(self.cmb_preset)
            self.cmb_encoder_family.setCurrentText(family)
            self.load_encoder_catalog()
        self.update_profile_summary()

    def on_quality_changed(self):
        self.spin_quality.setValue(self.sld_quality.value())

    def on_mode_changed(self):
        mode = mode_id(self.cmb_mode)
        hw = HW_ACCELS.get(self.get_text(self.cmb_hw))
        is_copy = mode in ("copy", "remux", "audio")
        is_reencode = mode in ("crf", "bitrate1", "bitrate2")
        self.cmb_preset.setEnabled(not is_copy)
        self.sld_quality.setEnabled(not is_copy)
        self.spin_quality.setEnabled(not is_copy)
        self.lbl_quality.setEnabled(not is_copy)
        self.inp_bitrate.setEnabled(mode in ("bitrate1", "bitrate2"))
        self.cmb_hw.setEnabled(not is_copy)
        if hasattr(self, "cmb_hwaccel"):
            self.cmb_hwaccel.setEnabled(mode != "audio")
        # "No mux" only makes sense when re-encoding; disable it for the
        # copy/remux/audio-only modes.
        if not is_reencode and self.chk_nomux.isChecked():
            self.chk_nomux.setChecked(False)
        self.chk_nomux.setEnabled(is_reencode)
        self.update_mode_warning()
        if not self.output_user_locked:
            self._sync_auto_output(force=True)
        else:
            self._update_effective_output()

    def update_mode_warning(self):
        mode = mode_id(self.cmb_mode)
        hw = self.get_text(self.cmb_hw)
        messages = []
        if mode == "bitrate2" and hw != "None":
            messages.append(
                "Hardware encoders do not support 2-pass: a single pass "
                "will be used.")
        if mode in ("copy", "remux"):
            messages.append(
                "Copy/Remux: filtri video e conversione HDR non verranno applicati.")
            if hasattr(self, "cmb_hwaccel") and \
                    (self.cmb_hwaccel.currentData() or ""):
                messages.append(
                    "HW decode non è usata nelle modalità copy/remux.")
        self.lbl_mode_warning.setText("\n".join(messages))

    def on_nomux_toggled(self, enabled):
        # In no-mux mode there is no single output path, and chapter/metadata
        # flags are left to the user's muxing step.
        self.chk_chapters.setEnabled(not enabled)
        self.chk_metadata.setEnabled(not enabled)
        self.inp_output.setEnabled(not enabled)
        self.btn_save.setEnabled(not enabled)
        if enabled:
            self._nomux_saved = (
                self.output_base, self.outputfile, self.output_user_locked)
            self.inp_output.setText("")
            self.output_base = ""
            self.outputfile = ""
            self.inp_output.setPlaceholderText(
                "One file per stream is written next to the input")
            self.lbl_status.setText(
                "No mux: video/audio/subs written as separate files")
        else:
            self.inp_output.setPlaceholderText("")
            saved = getattr(self, "_nomux_saved", None)
            if saved and saved[0]:
                self.output_base, self.outputfile, locked = saved
                self.output_user_locked = locked
                self.output_user_edited = locked
                self.auto_output = not locked
                self.inp_output.blockSignals(True)
                self.inp_output.setText(self.output_base)
                self.inp_output.blockSignals(False)
            elif not self.output_user_locked:
                self._sync_auto_output(force=True)
        self._update_effective_output()
        self._update_preflight_banner(self._validate_fields())
        self.schedule_command_refresh()

    # ------------------------------------------------------------------ #
    # Encode options
    # ------------------------------------------------------------------ #
    def collect_options(self):
        self._sync_auto_output(force=False)
        o = EncodeOptions()
        o.inputfile = self.inputfile
        o.outputfile = self.outputfile
        o.output_base = self.output_base or self.get_text(self.inp_output).strip()
        o.container = self.container
        o.preset = self.current_preset()
        o.mode = self.get_text(self.cmb_mode)
        o.external_video_encoder = self.cmb_external_encoder.currentData() or ""
        if o.external_video_encoder:
            name = o.external_video_encoder + (".exe" if os.name == "nt" else "")
            o.external_video_binary = shutil.which(o.external_video_encoder) or \
                os.path.join(BINARY_DIR, name)
        o.hw = HW_ACCELS.get(self.get_text(self.cmb_hw))
        o.quality = self.sld_quality.value()
        o.bitrate = self.get_int(self.inp_bitrate, 2000)
        o.hdr_mode = self.get_text(self.cmb_hdr)
        o.masterdisplay = self.get_text(self.inp_masterdisplay)
        o.maxcll = self.get_text(self.inp_maxcll)
        o.hdr_meta = self.get_text(self.inp_hdr_meta)
        o.resize = self.chk_resize.isChecked()
        o.width = self.get_int(self.inp_width)
        o.height = self.get_int(self.inp_height)
        o.mod = self.get_int(self.cmb_mod, 16)
        o.crop_l = self.get_int(self.inp_leftcrop)
        o.crop_r = self.get_int(self.inp_rightcrop)
        o.crop_t = self.get_int(self.inp_topcrop)
        o.crop_b = self.get_int(self.inp_bottomcrop)
        o.deinterlace = self.chk_deinterlace.isChecked()
        o.framerate = self.get_text(self.cmb_framerate)
        o.vframes = self.get_text(self.inp_vframes)
        o.normalize = self.chk_normalize.isChecked()
        o.gain = self.spin_gain.value()
        o.loudnorm_i = self.spin_ln_i.value()
        o.loudnorm_tp = self.spin_ln_tp.value()
        o.loudnorm_lra = self.spin_ln_lra.value()
        raw_hwaccel = (self.cmb_hwaccel.currentData() or ""
                       if hasattr(self, "cmb_hwaccel") else "")
        o.hwaccel = self._resolve_hwaccel(raw_hwaccel)
        o.denoise = (self.cmb_denoise.currentData() or "off"
                     if hasattr(self, "cmb_denoise") else "off")
        o.deband = bool(self.chk_deband.isChecked()) \
            if hasattr(self, "chk_deband") else False
        o.lut_path = self.get_text(self.inp_lut).strip() \
            if hasattr(self, "inp_lut") else ""
        o.quality_metric = self._quality_metric_id()
        o.adaptive_crf_target = float(self.spin_vmaf_target.value()) \
            if hasattr(self, "spin_vmaf_target") else 95.0
        o.audio = [
            AudioSelection(
                input_index=r["input_index"],
                enabled=r["check"].isChecked(),
                codec=r["codec"].currentText(),
                bitrate=(self.get_int(r["bitrate"], 128)
                         if r["bitrate"].isEnabled() else 128),
                channels=r["channels"].currentData() or "original",
                sampling=r["sampling"].currentText(),
                encoder=r["encoder"].currentText().lower(),
                encoder_options={"__raw__": r["encoder_options"].text()}
                if r["encoder_options"].text().strip() else {},
                language=r["lang"].currentText().strip().lower() or None)
            for r in self.audio_rows]
        o.subs = [
            SubtitleSelection(
                input_index=r["input_index"],
                enabled=r["check"].isChecked(),
                burn=r["burn"].isChecked(),
                language=r["lang"].currentText().strip().lower() or None)
            for r in self.subtitle_rows]
        o.trim_start = self.get_text(self.inp_trim_start)
        o.trim_end = self.get_text(self.inp_trim_end)
        o.keep_chapters = self.chk_chapters.isChecked()
        o.keep_metadata = self.chk_metadata.isChecked()
        o.keep_generated_files = self.chk_keep_generated.isChecked()
        o.nomux = self.chk_nomux.isChecked()
        o.available_encoders = self.available_encoders
        o.dovi_tool = self.binaries.dovi
        o.encoder_options = self.encoder_options_from_table()
        o.avisynth = AvisynthOptions(
            enabled=self.chk_avisynth.isChecked(),
            script_path=self.get_text(self.inp_avs_path).strip(),
            script_text=self.txt_avs.toPlainText(),
            source_filter=self.get_text(self.cmb_avs_source),
            plugin_paths=[p.strip() for p in
                          self.get_text(self.inp_avs_plugins).split(";")
                          if p.strip()],
            filter_mode=self.cmb_avs_filter_mode.currentData() or "script")
        o.audio_tools = {
            "lame": self.binaries.lame,
            "faac": self.binaries.faac,
            "oggenc": self.binaries.oggenc,
        }
        o.bluray = BlurayOptions(
            enabled=self.bluray_enabled,
            path=self.get_text(self.inp_bluray_path).strip(),
            playlist=self.spin_bluray_playlist.value(),
            angle=self.spin_bluray_angle.value(),
            chapter=self.spin_bluray_chapter.value())
        return o

    def _preflight_key(self, options):
        try:
            audio_sig = tuple((a.enabled, a.codec, a.bitrate, a.encoder,
                               a.input_index) for a in options.audio)
            sub_sig = tuple((s.enabled, s.burn, s.input_index)
                            for s in options.subs)
            return (
                options.inputfile, options.outputfile, options.mode,
                options.hdr_mode, options.preset.get("family", ""),
                options.external_video_encoder, options.external_video_binary,
                options.hw, options.width, options.height, options.mod,
                options.crop_l, options.crop_r, options.crop_t, options.crop_b,
                options.trim_start, options.trim_end, options.deinterlace,
                options.nomux, options.container, options.video_encoder,
                options.quality, options.bitrate, options.masterdisplay,
                options.maxcll, options.hdr_meta, options.normalize,
                options.gain, options.keep_chapters, options.keep_metadata,
                options.keep_generated_files, options.batch,
                getattr(options, "hwaccel", ""),
                getattr(options, "denoise", "off"),
                getattr(options, "deband", False),
                getattr(options, "lut_path", ""),
                getattr(options, "quality_metric", ""),
                getattr(options, "adaptive_crf_target", 95.0),
                tuple(sorted((str(k), str(v)) for k, v in
                             (options.encoder_options or {}).items())),
                options.dovi_tool,
                options.avisynth.enabled, options.avisynth.script_path,
                options.avisynth.source_filter, options.avisynth.filter_mode,
                tuple(options.avisynth.plugin_paths),
                options.bluray.enabled, options.bluray.path,
                options.bluray.playlist, options.bluray.angle,
                options.bluray.chapter, audio_sig, sub_sig,
                tuple(sorted(str(e) for e in (options.available_encoders or ()))),
                tuple(sorted((k, str(v)) for k, v in
                             (options.audio_tools or {}).items())),
            )
        except Exception:
            return None

    def prepare_jobs(self, log=None, silent=False):
        self._collect_int_errors = {}
        options = self.collect_options()
        normalize_output(options, self.probe)
        field_issues = self._validate_fields()
        self._collect_int_errors = {}
        dovi_supported = None
        if (options.hdr_mode == "Dolby Vision (source RPU)" and
                self.probe.source_dv and self.binaries.has("dovi")):
            dovi_supported = dovi_x265_supported(self.binaries.ffmpeg)
            if not dovi_supported:
                (log or self.log)(
                    "[error] selected FFmpeg/libx265 cannot inject "
                    "Dolby Vision RPU")
        key = self._preflight_key(options)
        if (key is not None and key == self._preflight_cache_key and
                self._preflight_cache_issues is not None):
            issues = [PreflightIssue(i.severity, i.code, i.message, i.fix)
                      for i in self._preflight_cache_issues]
        else:
            capabilities = None
            if _validation is not None:
                collect = getattr(_validation, "collect_capabilities", None)
                if callable(collect):
                    try:
                        capabilities = collect(
                            self.binaries.ffmpeg,
                            list(options.avisynth.plugin_paths or []),
                            binaries=self.binaries,
                            dovi_tool=self.binaries.dovi)
                    except TypeError:
                        try:
                            capabilities = collect(self.binaries.ffmpeg)
                        except Exception:
                            capabilities = None
                    except Exception:
                        capabilities = None
            try:
                issues = preflight(
                    options, self.probe, self.available_encoders,
                    dovi_supported, capabilities=capabilities,
                    binaries=self.binaries)
            except TypeError:
                issues = preflight(options, self.probe,
                                   self.available_encoders, dovi_supported)
            if key is not None:
                self._preflight_cache_key = key
                self._preflight_cache_issues = [
                    PreflightIssue(i.severity, i.code, i.message, i.fix)
                    for i in issues]
        all_issues = list(field_issues) + list(issues)
        # Deduplicate identical messages while keeping order.
        seen = set()
        unique_issues = []
        for issue in all_issues:
            marker = (issue.severity, issue.message)
            if marker in seen:
                continue
            seen.add(marker)
            unique_issues.append(issue)
        self.last_preflight_issues = list(unique_issues)
        self.preflight_issues = list(unique_issues)
        self._update_preflight_banner(unique_issues)
        for issue in unique_issues:
            prefix = issue.severity.upper()
            (log or self.log)(f"[preflight:{prefix}] {issue.message}"
                              + (f" Fix: {issue.fix}" if issue.fix else ""))
        errors = [issue for issue in unique_issues
                  if issue.severity == "error"]
        if errors:
            if not silent:
                details = []
                for issue in errors:
                    text = issue.message
                    if issue.fix:
                        text += f"\nFix: {issue.fix}"
                    details.append(text)
                QMessageBox.warning(
                    self, self._dialog_title("Preflight failed"),
                    "\n\n".join(details))
            return options, []
        jobs = build_jobs(options, self.probe, self.binaries,
                          self.available_encoders, log or self.log)
        if not self.output_user_locked and options.outputfile:
            self._set_auto_output(options.outputfile)
        return options, jobs

    # ------------------------------------------------------------------ #
    # Encoding / queue
    # ------------------------------------------------------------------ #
    def preview_command(self, jobs=None, silent=False):
        if jobs is None:
            _, jobs = self.prepare_jobs(
                log=(lambda m: None) if silent else None, silent=silent)
        if not jobs:
            errors = [i for i in (self.preflight_issues or [])
                      if getattr(i, "severity", "") == "error"]
            if errors:
                lines = ["# Preflight failed:"]
                for issue in errors:
                    lines.append(f"# - {issue.message}")
                    if getattr(issue, "fix", ""):
                        lines.append(f"#   Fix: {issue.fix}")
                self.txt_cmd.setPlainText("\n".join(lines))
                self.lbl_cmd_info.setText(
                    f"Preflight: {len(errors)} errore/i")
            else:
                self.txt_cmd.setPlainText("")
                self.lbl_cmd_info.setText("")
            return list(self.preflight_issues or [])
        lines = []
        for job in jobs:
            if job.pipeline:
                lines.append(" | ".join(format_command(part)
                                        for part in job.pipeline))
            else:
                lines.append(format_command(job.cmd))
        self.txt_cmd.setPlainText("\n".join(lines))
        self.lbl_cmd_info.setText(
            f"{len(jobs)} command(s)" if len(jobs) > 1 else "")
        return list(self.preflight_issues or [])

    def _can_start_encode(self):
        if self.thread is not None and self.thread.isRunning():
            return False
        if self.mux_thread is not None and self.mux_thread.isRunning():
            return False
        if self.download_thread is not None and self.download_thread.isRunning():
            return False
        return True

    def _track_worker(self, worker):
        if worker is None:
            return
        if worker not in self._background_workers:
            self._background_workers.append(worker)

    def _untrack_worker(self, worker):
        if worker is None:
            return
        try:
            self._background_workers.remove(worker)
        except ValueError:
            pass
        try:
            self.folder_workers.remove(worker)
        except ValueError:
            pass

    def _set_busy_ui(self, busy, kind="encode"):
        if busy:
            if self._busy_kind is not None:
                return
            self._busy_kind = kind
            self._saved_ui_state = {}
            widgets = [
                self.files_group, self.btn_encode, self.btn_addqueue,
                self.btn_startqueue, self.btn_open_output,
                self.btn_toggle_cmd, self.btn_preview_cmd,
                self.btn_run_edited, self.btn_cancel,
            ]
            for name in ("action_open", "action_add_folder",
                         "action_wizard", "action_autocrop", "action_calc"):
                action = getattr(self, name, None)
                if action is not None:
                    widgets.append(action)
            for name in ("btn_mux_mkvmerge", "btn_mux_ffmpeg",
                         "btn_mux_video", "btn_mux_audio", "btn_mux_sub",
                         "btn_mux_remove", "btn_mux_clear",
                         "btn_mux_save", "btn_autocrop", "btn_calc",
                         "btn_quality_measure", "btn_adaptive_crf",
                         "btn_resume_jobs",
                         "btn_download_ffmpeg", "btn_download_dovi",
                         "btn_open_ffmpeg_dir"):
                widget = getattr(self, name, None)
                if widget is not None:
                    widgets.append(widget)
            for widget in widgets:
                try:
                    self._saved_ui_state[widget] = widget.isEnabled()
                    widget.setEnabled(False)
                except Exception:
                    pass
            self._saved_tab_state = {}
            for title in ("Video", "AviSynth+", "Blu-ray", "Tracks",
                          "FFmpeg", "Profiles", "Encoder options",
                          "Tools - Muxing"):
                index = self._tab_index(title)
                if index >= 0:
                    self._saved_tab_state[index] = self.tabs.isTabEnabled(index)
                    self.tabs.setTabEnabled(index, False)
            self.btn_cancel.setEnabled(kind == "encode")
            self.lbl_status.setText(
                "Codifica in corso..." if kind == "encode" else
                "Operazione in corso...")
        else:
            self._busy_kind = None
            for widget, enabled in (self._saved_ui_state or {}).items():
                try:
                    widget.setEnabled(enabled)
                except Exception:
                    pass
            self._saved_ui_state = None
            for index, enabled in getattr(self, "_saved_tab_state", {}).items():
                try:
                    self.tabs.setTabEnabled(index, enabled)
                except Exception:
                    pass
            self._saved_tab_state = {}
            self.btn_cancel.setEnabled(False)
            if hasattr(self, "btn_mux_mkvmerge"):
                self.btn_mux_mkvmerge.setEnabled(bool(self.mkvmerge))
            self.on_mode_changed()
            if hasattr(self, "chk_avisynth"):
                self.on_avisynth_toggled(self.chk_avisynth.isChecked())
            if hasattr(self, "chk_adaptive_crf"):
                self.on_adaptive_crf_toggled(self.chk_adaptive_crf.isChecked())

    def confirm_overwrite(self, output_path, inputs=()):
        """Protect existing outputs and refuse output == input."""
        if not output_path:
            return True
        if hasattr(self, "chk_nomux") and self.chk_nomux.isChecked():
            return True
        input_list = [p for p in (inputs or []) if p]
        for input_path in input_list:
            if same_file_path(input_path, output_path):
                QMessageBox.critical(
                    self, self._dialog_title("Output non valido"),
                    "Il file di output coincide con un file di input:\n"
                    f"{output_path}")
                self.log("[error] output equals input: " + str(output_path))
                return False
        if not os.path.exists(output_path):
            return True
        box = QMessageBox(self)
        box.setWindowTitle(self._dialog_title("Sovrascrittura"))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("Il file di output esiste già:\n"
                    f"{output_path}\n\nVuoi sovrascriverlo?")
        cancel_btn = box.addButton("Annulla",
                                   QMessageBox.ButtonRole.RejectRole)
        overwrite_btn = box.addButton("Sovrascrivi",
                                      QMessageBox.ButtonRole.AcceptRole)
        box.setDefaultButton(cancel_btn)
        box.setEscapeButton(cancel_btn)
        result = box.exec()
        clicked = box.clickedButton()
        if clicked is overwrite_btn:
            return True
        if clicked is cancel_btn:
            return False
        return result in (QMessageBox.StandardButton.Yes,
                          QMessageBox.DialogCode.Accepted, 1)

    def confirm_jobs_overwrite(self, jobs):
        checked_outputs = set()
        for job in jobs:
            final_output = str(getattr(job, "final_output", "") or "")
            output = final_output or _job_output_path(job)
            if not output or output in checked_outputs:
                continue
            # Pass-1 / elementary / external-audio jobs write intermediates in
            # the generated work directory; only ask about real deliverables.
            if not final_output:
                parts = os.path.abspath(output).replace("\\", "/").split("/")
                if any(part.endswith(".autoffmpeg") for part in parts):
                    continue
            if output in (os.devnull, "/dev/null", "NUL", "-"):
                continue
            checked_outputs.add(output)
            inputs = _job_input_paths(job)
            if self.inputfile:
                inputs.append(self.inputfile)
            if self.bluray_enabled:
                bp = self.get_text(self.inp_bluray_path).strip()
                if bp:
                    inputs.append(bp)
            for row in getattr(self, "mux_rows", []):
                inputs.append(row.get("path", ""))
            if not self.confirm_overwrite(output, inputs):
                return False
        return True

    def run_jobs(self, jobs, queue_rows=None):
        if not jobs:
            QMessageBox.warning(self, self._dialog_title("Encoding"),
                                "Open a valid input file first.")
            return False
        if not self._can_start_encode():
            self.log("[warning] another operation is already running")
            return False
        if not self.confirm_jobs_overwrite(jobs):
            return False
        for j in jobs:
            if j.pipeline:
                self.log("[pipeline] " + " | ".join(
                    format_command(part) for part in j.pipeline))
            else:
                self.log("[cmd] " + format_command(j.cmd))
        self._job_outputs = [_job_output_path(j) for j in jobs]
        self._current_jobs = jobs
        self._current_job_index = -1
        self._recent_job_lines.clear()
        self._queue_run_rows = list(queue_rows or [])
        self._queue_running = bool(queue_rows)
        worker = EncodeThread(jobs, self)
        worker.log_line.connect(self.append_log)
        worker.progress.connect(self.on_progress)
        worker.stats.connect(self.on_stats)
        worker.job_started.connect(self.on_job_started)
        worker.job_done.connect(self.on_job_done)
        worker.all_done.connect(self.on_all_done)
        worker.finished.connect(self._on_encode_thread_finished)
        self._track_worker(worker)
        self.thread = worker
        self._had_failure = False
        self._set_busy_ui(True, "encode")
        self.progress.setValue(0)
        self.lbl_stats.setText("")
        self.lbl_status.setText("Avvio codifica...")
        worker.start()
        return True

    def append_log(self, s):
        self._recent_job_lines.append(str(s))
        self._append_log_line(s)
        self._write_log(s)

    def do_encode(self):
        if not self._can_start_encode():
            QMessageBox.warning(self, self._dialog_title("Encoding"),
                                "Un'altra operazione è in corso.")
            return
        _, jobs = self.prepare_jobs()
        self.preview_command(jobs)
        if jobs:
            self.run_jobs(jobs)

    def addtoqueue(self):
        _, jobs = self.prepare_jobs()
        if not jobs:
            if not self.preflight_issues:
                QMessageBox.warning(self, self._dialog_title("Queue"),
                                    "Open a valid input file first.")
            return
        for j in jobs:
            data = job_to_dict(j)
            data["_output"] = _job_output_path(j)
            data["_source"] = self.inputfile
            self._add_queue_item(data)
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)
        self.log(f"[queue] added {len(jobs)} job(s)")

    def add_folder(self):
        d = QFileDialog.getExistingDirectory(
            self, self._dialog_title("Add folder to queue"), self.lastdir)
        if not d:
            return
        self.lastdir = d
        try:
            files = [os.path.join(d, f) for f in sorted(os.listdir(d))
                     if Path(f).suffix.lower() in MEDIA_EXTENSIONS]
        except OSError as exc:
            QMessageBox.warning(self, self._dialog_title("Add folder"),
                                f"Could not read folder: {exc}")
            return
        if not files:
            QMessageBox.information(self, self._dialog_title("Add folder"),
                                    "No media files found in this folder.")
            return
        self._enqueue_files_async(files, "folder")

    def _enqueue_files_async(self, files, source_label="folder", wait=False):
        if not files:
            return None
        if not self.binaries.has("ffprobe"):
            self.log("[error] ffprobe not found; cannot scan folder")
            return None
        self._folder_generation += 1
        token = self._folder_generation
        base_options = self.collect_options()
        base_options.bluray = BlurayOptions(enabled=False)
        worker = FolderScanWorker(
            self.binaries.ffprobe, files, base_options, self.binaries,
            self.available_encoders, token=token, parent=self)
        worker.log_line.connect(self.append_log)
        worker.progress.connect(self._on_folder_progress)
        worker.done.connect(self._on_folder_done)
        worker.failed.connect(self._on_folder_failed)
        worker.finished.connect(self._on_folder_worker_finished)
        worker._source_label = source_label
        self._track_worker(worker)
        self.folder_workers.append(worker)
        self.lbl_status.setText(
            f"Analisi {len(files)} file da {source_label}...")
        self.lbl_drop.setText(f"Analisi cartella: 0/{len(files)}")
        worker.start()
        if wait:
            worker.wait(60000)
            if self.qapp is not None:
                self.qapp.processEvents()
        return worker

    def _on_folder_progress(self, index, total, path):
        self.lbl_status.setText(
            f"Analisi cartella {index + 1}/{total}: {Path(path).name}")
        self.lbl_drop.setText(f"Analisi: {index + 1}/{total}")

    def _on_folder_done(self, jobs_data):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._folder_generation:
            return
        count = 0
        for data in jobs_data or []:
            if not isinstance(data, dict):
                continue
            item = self._add_queue_item(data)
            if item is not None:
                count += 1
        self._update_queue_summary()
        if count:
            self.save_queue(log=False, warn=False)
        label = getattr(worker, "_source_label", "folder")
        self.log(f"[queue] added {count} job(s) from {label}")
        self.lbl_status.setText("Ready")
        if hasattr(self, "lbl_drop"):
            self.lbl_drop.setText("Drag & drop a file or folder here")

    def _on_folder_failed(self, message):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._folder_generation:
            return
        self.log(f"[error] folder scan failed: {message}")
        self.lbl_status.setText("Analisi cartella fallita")

    def _on_folder_worker_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)

    def _add_queue_item(self, data):
        if not isinstance(data, dict):
            return None
        if not data.get("cmd") and not data.get("pipeline"):
            return None
        data = dict(data)
        data.setdefault("_state", "pending")
        if not data.get("_output"):
            try:
                data["_output"] = _job_output_path(job_from_dict(data))
            except Exception:
                cmd = data.get("cmd") or []
                data["_output"] = str(cmd[-1]) if cmd and not str(
                    cmd[-1]).startswith("-") else ""
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, data)
        self._refresh_queue_item(item)
        self.list_queue.addItem(item)
        return item

    def queue_item(self, job):
        data = job_to_dict(job)
        data["_state"] = "pending"
        data["_output"] = _job_output_path(job)
        item = QListWidgetItem()
        item.setData(Qt.ItemDataRole.UserRole, data)
        self._refresh_queue_item(item)
        return item

    def _refresh_queue_item(self, item):
        data = item.data(Qt.ItemDataRole.UserRole) or {}
        state = str(data.get("_state", "pending"))
        label = str(data.get("label", "Job"))
        duration = format_duration(data.get("duration", 0))
        output = str(data.get("_output", "") or "")
        progress = data.get("_progress")
        line = f"[{state.upper()}] {label}  |  {duration}"
        if progress is not None and state == "running":
            line += f"  |  {progress}%"
        eta = str(data.get("_eta", "") or "")
        if eta and state == "running":
            line += f"  |  {eta}"
        if output:
            line += f"  ->  {output}"
        error = str(data.get("_error", "") or "")
        if error:
            line += f"\n    {error[:160]}"
        item.setText(line)
        cmd_text = ""
        if data.get("pipeline"):
            cmd_text = " | ".join(format_command(part)
                                  for part in data.get("pipeline", []))
        else:
            cmd_text = format_command(data.get("cmd", []))
        item.setToolTip(cmd_text or label)
        p = THEMES.get(self.theme, THEMES["dark"])
        colors = {"pending": p["text"], "running": p["accent"],
                  "done": p["success"], "failed": p["danger"],
                  "cancelled": "#e5c07b", "interrupted": "#e5c07b"}
        item.setForeground(QColor(colors.get(state, p["text"])))
        if state == "running":
            font = item.font()
            font.setBold(True)
            item.setFont(font)
        else:
            font = item.font()
            font.setBold(False)
            item.setFont(font)

    def _update_queue_item_data(self, item, **updates):
        if item is None:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not isinstance(data, dict):
            return
        data.update(updates)
        item.setData(Qt.ItemDataRole.UserRole, data)
        self._refresh_queue_item(item)

    def _update_queue_summary(self):
        if not hasattr(self, "lbl_queue_summary") or not hasattr(self, "list_queue"):
            return
        counts = {}
        total_duration = 0.0
        for i in range(self.list_queue.count()):
            data = self.list_queue.item(i).data(Qt.ItemDataRole.UserRole) or {}
            state = str(data.get("_state", "pending"))
            counts[state] = counts.get(state, 0) + 1
            try:
                total_duration += float(data.get("duration", 0) or 0)
            except (TypeError, ValueError):
                pass
        interrupted = counts.get("interrupted", 0)
        if hasattr(self, "btn_resume_jobs"):
            self.btn_resume_jobs.setVisible(interrupted > 0)
            if interrupted > 0:
                self.btn_resume_jobs.setText(
                    f"Riprendi {interrupted} job interrotti")
        if not counts:
            self.lbl_queue_summary.setText("Coda vuota")
            return
        parts = [f"{k}: {v}" for k, v in sorted(counts.items())]
        self.lbl_queue_summary.setText(
            f"Job: {self.list_queue.count()}  ({', '.join(parts)})  "
            f"Durata totale: {format_duration(total_duration)}")

    def _on_queue_rows_moved(self, *args):
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def _on_queue_rows_changed(self, *args):
        if self._loading_queue:
            return
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def _queue_row_item(self, row_index):
        if row_index < 0 or row_index >= self.list_queue.count():
            return None
        return self.list_queue.item(row_index)

    def startqueue(self):
        if not self._can_start_encode():
            QMessageBox.warning(
                self, self._dialog_title("Queue"),
                "Un'altra operazione è in corso; attendi o annulla.")
            return False
        jobs = []
        rows = []
        for i in range(self.list_queue.count()):
            item = self.list_queue.item(i)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict):
                continue
            state = str(data.get("_state", "pending"))
            if state == "done":
                continue
            try:
                job = job_from_dict(data)
            except Exception as exc:
                self.log(f"[queue] skipping malformed job {i + 1}: {exc}")
                continue
            if not job.cmd and not job.pipeline:
                continue
            jobs.append(job)
            rows.append((item, data))
        if not jobs:
            QMessageBox.information(self, self._dialog_title("Queue"),
                                    "Queue is empty.")
            return False
        if not self.confirm_jobs_overwrite(jobs):
            return False
        for _item, data in rows:
            if data.get("_state") in ("failed", "cancelled", "running",
                                      "interrupted"):
                data["_state"] = "pending"
                data["_error"] = ""
                data["_progress"] = None
                self._refresh_queue_item(_item)
        self._update_queue_summary()
        return self.run_jobs(jobs, queue_rows=rows)

    def remove_queue_item(self):
        for item in self.list_queue.selectedItems():
            self.list_queue.takeItem(self.list_queue.row(item))
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def clear_queue(self):
        if self._queue_running:
            return
        self.list_queue.clear()
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def move_queue_item(self, direction):
        row = self.list_queue.currentRow()
        target = row + direction
        if row < 0 or target < 0 or target >= self.list_queue.count():
            return
        item = self.list_queue.takeItem(row)
        self.list_queue.insertItem(target, item)
        self.list_queue.setCurrentRow(target)
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def duplicate_queue_item(self):
        item = self.list_queue.currentItem()
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if data:
            clone_data = dict(data)
            clone_data["_state"] = "pending"
            clone_data["_progress"] = None
            clone_data["_error"] = ""
            clone = self._add_queue_item(clone_data)
            if clone is not None:
                self.list_queue.takeItem(self.list_queue.row(clone))
                self.list_queue.insertItem(self.list_queue.row(item) + 1, clone)
                self.list_queue.setCurrentItem(clone)
                self._update_queue_summary()
                self.save_queue(log=False, warn=False)

    def retry_failed_queue(self):
        selected = self.list_queue.selectedItems()
        targets = selected or [self.list_queue.item(i)
                               for i in range(self.list_queue.count())]
        count = 0
        for item in targets:
            data = item.data(Qt.ItemDataRole.UserRole) or {}
            if data.get("_state") in ("failed", "cancelled"):
                self._update_queue_item_data(
                    item, _state="pending", _error="", _progress=None)
                count += 1
        if count:
            self._update_queue_summary()
            self.save_queue(log=False, warn=False)
            self.log(f"[queue] {count} job ripristinati")
        return count

    def remove_completed_queue(self):
        if self._queue_running:
            return
        for i in range(self.list_queue.count() - 1, -1, -1):
            item = self.list_queue.item(i)
            data = item.data(Qt.ItemDataRole.UserRole) or {}
            if data.get("_state") == "done":
                self.list_queue.takeItem(i)
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)

    def inspect_queue_item(self):
        item = self.list_queue.currentItem()
        if not item:
            return
        data = item.data(Qt.ItemDataRole.UserRole)
        if not data:
            return
        if data.get("pipeline"):
            text = " | ".join(format_command(part)
                              for part in data.get("pipeline", []))
        else:
            text = format_command(data.get("cmd", []))
        self.txt_cmd.setPlainText(text)

    def _sanitize_queue_dict(self, data):
        if not isinstance(data, dict):
            self.log("[warning] queue: ignoring non-object entry")
            return None
        label = data.get("label", "Encode")
        if not isinstance(label, str) or not label.strip():
            label = "Encode"
        cmd = data.get("cmd", [])
        pipeline = data.get("pipeline", [])
        if not isinstance(cmd, list) or not all(isinstance(x, str) for x in cmd):
            self.log(f"[warning] queue: invalid cmd for '{label}'")
            return None
        if not isinstance(pipeline, list) or not all(
                isinstance(part, list) and all(isinstance(x, str) for x in part)
                for part in pipeline):
            self.log(f"[warning] queue: invalid pipeline for '{label}'")
            return None
        if not cmd and not pipeline:
            self.log(f"[warning] queue: empty command for '{label}'")
            return None
        if any(not sublist for sublist in pipeline):
            return None
        if any(not str(token).strip() for sublist in pipeline
               for token in sublist):
            return None
        try:
            duration = float(data.get("duration", 0.0) or 0.0)
        except (TypeError, ValueError):
            duration = 0.0
        cleanup = data.get("cleanup", [])
        if not isinstance(cleanup, list):
            cleanup = []
        safe_cleanup = []
        for path in cleanup:
            if not isinstance(path, str) or not path:
                continue
            if self._safe_cleanup_path(path):
                safe_cleanup.append(path)
            else:
                self.log(f"[warning] queue: ignored unsafe cleanup path {path}")
        sanitized = {
            "schema": data.get("schema", 2),
            "label": label,
            "cmd": list(cmd),
            "duration": duration,
            "measures": data.get("measures", []) if isinstance(
                data.get("measures", []), list) else [],
            "cleanup": safe_cleanup,
            "is_video": bool(data.get("is_video", True)),
            "pipeline": [list(part) for part in pipeline],
            "_state": str(data.get("_state", "pending"))
            if data.get("_state") in ("pending", "running", "done", "failed",
                                      "cancelled", "interrupted")
            else "pending",
            "_output": str(data.get("_output", "") or ""),
            "_source": str(data.get("_source", "") or ""),
            "_error": str(data.get("_error", "") or ""),
        }
        for key in ("final_output", "temp_output", "stop_on_failure"):
            if key in data:
                sanitized[key] = data[key]
        if sanitized["_state"] == "running":
            sanitized["_state"] = "interrupted"
        try:
            job_from_dict(sanitized)
        except Exception as exc:
            self.log(f"[warning] queue: malformed job '{label}': {exc}")
            return None
        return sanitized

    def _safe_cleanup_path(self, path):
        try:
            resolved = os.path.realpath(os.path.abspath(str(path)))
        except Exception:
            return False
        parts = resolved.replace("\\", "/").split("/")
        if any(part.endswith(".autoffmpeg") for part in parts):
            return True
        allowed_roots = []
        for candidate in (APP_DIR, BINARY_DIR, os.path.dirname(
                os.path.abspath(CONFIG_FILE))):
            if candidate:
                allowed_roots.append(os.path.realpath(candidate))
        for root in allowed_roots:
            try:
                if os.path.commonpath([resolved, root]) == root:
                    return True
            except ValueError:
                continue
        return False

    def save_queue(self, log=True, warn=True):
        if self._loading_queue:
            return False
        jobs = []
        if hasattr(self, "list_queue"):
            for i in range(self.list_queue.count()):
                data = self.list_queue.item(i).data(Qt.ItemDataRole.UserRole)
                if isinstance(data, dict):
                    jobs.append(data)
        ok = atomic_write_text(QUEUE_FILE, json.dumps(jobs, indent=2))
        if ok:
            if log:
                self.log(f"[queue] saved {len(jobs)} job(s)")
        elif warn:
            self.log(f"[error] could not save queue: {QUEUE_FILE}")
            QMessageBox.warning(self, self._dialog_title("Queue"),
                                f"Could not save: {QUEUE_FILE}")
        return ok

    def _ask_queue_load_mode(self):
        box = QMessageBox(self)
        box.setWindowTitle(self._dialog_title("Load queue"))
        box.setIcon(QMessageBox.Icon.Question)
        box.setText("La coda contiene già dei job. Vuoi aggiungerli o "
                    "sostituirli?")
        append_btn = box.addButton("Aggiungi",
                                   QMessageBox.ButtonRole.AcceptRole)
        replace_btn = box.addButton("Sostituisci",
                                    QMessageBox.ButtonRole.DestructiveRole)
        cancel_btn = box.addButton("Annulla",
                                   QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(cancel_btn)
        result = box.exec()
        clicked = box.clickedButton()
        if clicked is append_btn:
            return "append"
        if clicked is replace_btn:
            return "replace"
        if clicked is cancel_btn:
            return "cancel"
        if result in (QMessageBox.StandardButton.Yes,
                      QMessageBox.DialogCode.Accepted):
            return "append"
        return "cancel"

    def load_queue(self, interactive=None):
        if interactive is None:
            interactive = self.list_queue.count() > 0
        if not os.path.exists(QUEUE_FILE):
            if interactive:
                QMessageBox.information(self, self._dialog_title("Load queue"),
                                        "Nessuna coda salvata trovata.")
            return 0
        try:
            with open(QUEUE_FILE, encoding="utf-8") as fh:
                jobs = json.load(fh)
        except (OSError, ValueError, TypeError) as exc:
            self.log(f"[queue] could not load saved queue: {exc}")
            return 0
        if not isinstance(jobs, list):
            self.log("[queue] invalid queue file: expected a list")
            return 0
        sanitized = []
        for data in jobs:
            item = self._sanitize_queue_dict(data)
            if item is not None:
                sanitized.append(item)
        mode = "replace"
        if interactive and self.list_queue.count() > 0:
            mode = self._ask_queue_load_mode()
            if mode == "cancel":
                return 0
        self._loading_queue = True
        try:
            if mode == "replace":
                self.list_queue.clear()
            for data in sanitized:
                self._add_queue_item(data)
        finally:
            self._loading_queue = False
        self._update_queue_summary()
        if interactive:
            self.save_queue(log=False, warn=False)
        self.log(f"[queue] loaded {len(sanitized)} job(s)"
                 + (f" ({len(jobs) - len(sanitized)} ignored)"
                    if len(sanitized) != len(jobs) else ""))
        return len(sanitized)

    def cancel_encode(self):
        if self.thread and self.thread.isRunning():
            self.thread.cancel()
            self.log("[info] cancel requested...")
            self.lbl_status.setText("Annullamento in corso...")

    def on_stats(self, text):
        if hasattr(self, "lbl_stats"):
            self.lbl_stats.setText(str(text))
        if self._queue_run_rows:
            idx = getattr(self, "_current_job_index", -1)
            if 0 <= idx < len(self._queue_run_rows):
                item, _data = self._queue_run_rows[idx]
                self._update_queue_item_data(item, _eta=str(text))

    def on_progress(self, pct, label):
        self.progress.setValue(pct)
        self.lbl_status.setText(f"{label} ... {pct}%")
        if self._queue_run_rows:
            idx = getattr(self, "_current_job_index", -1)
            for row_index, (item, data) in enumerate(self._queue_run_rows):
                if row_index == idx:
                    self._update_queue_item_data(item, _progress=pct)

    def on_job_started(self, idx, label):
        self._current_job_index = idx
        self._recent_job_lines.clear()
        self.lbl_status.setText(f"[{idx + 1}] {label} ...")
        self.log(f"[job] {label}")
        if self._queue_run_rows and 0 <= idx < len(self._queue_run_rows):
            item, _data = self._queue_run_rows[idx]
            self._update_queue_item_data(
                item, _state="running", _progress=0, _error="", _eta="")
            self._update_queue_summary()
            self.save_queue(log=False, warn=False)

    def on_job_done(self, idx, code):
        self.log(f"[job] finished (exit code {code})")
        worker = self.sender()
        cancelled = bool(getattr(worker, "_cancel", False)) if worker else False
        state = "done"
        if code != 0:
            state = "cancelled" if cancelled else "failed"
            if not cancelled:
                self._had_failure = True
                self.lbl_status.setText(
                    f"Job {idx + 1} failed (exit {code})")
                self._show_encode_error(code)
                self.notify(self._dialog_title("Encoding failed"),
                            f"Job {idx + 1} failed (exit {code})",
                            output_path=self._output_for_job(idx), error=True)
            else:
                self.lbl_status.setText("Cancelled")
        else:
            output = self._output_for_job(idx)
            if output:
                self.last_job_output = output
                self._last_output_dir = os.path.dirname(output) or self.lastdir
        if self._queue_run_rows and 0 <= idx < len(self._queue_run_rows):
            item, _data = self._queue_run_rows[idx]
            self._update_queue_item_data(
                item, _state=state, _progress=100 if state == "done" else None,
                _eta="",
                _output=self._output_for_job(idx) or _data.get("_output", ""))
            self._update_queue_summary()
            self.save_queue(log=False, warn=False)

    def _output_for_job(self, idx):
        if 0 <= idx < len(getattr(self, "_job_outputs", [])):
            return self._job_outputs[idx]
        return ""

    def toggle_encode_error_details(self):
        if not hasattr(self, "txt_encode_error"):
            return
        visible = not self.txt_encode_error.isVisible()
        self.txt_encode_error.setVisible(visible)
        self.btn_error_details.setText(
            self._t("Nascondi dettagli") if visible else self._t("Dettagli"))

    def hide_encode_error(self):
        if hasattr(self, "error_banner"):
            self.error_banner.setVisible(False)

    def _show_encode_error(self, code):
        lines = list(self._recent_job_lines)[-20:]
        tail = "\n".join(lines)
        if not tail:
            tail = f"Exit code {code}"
        summary = f"Codifica fallita (exit {code})."
        for line in reversed(lines):
            if "[error]" in line.lower() or "failed" in line.lower():
                summary = f"Codifica fallita (exit {code}): {line.strip()}"
                break
        if len(summary) > 160:
            summary = summary[:157] + "..."
        if hasattr(self, "lbl_encode_error"):
            self.lbl_encode_error.setText(self._t(summary))
            if hasattr(self, "txt_encode_error"):
                self.txt_encode_error.setPlainText(tail)
                self.txt_encode_error.setVisible(False)
            if hasattr(self, "btn_error_details"):
                self.btn_error_details.setText(self._t("Dettagli"))
            self.error_banner.setVisible(True)
            self._style_banners()

    def _mark_queue_interrupted(self, save=True, clear_rows=False):
        changed = 0
        active_items = set()
        if self._queue_run_rows:
            active_items = {id(item) for item, _data in self._queue_run_rows}
        for i in range(self.list_queue.count()):
            item = self.list_queue.item(i)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict):
                continue
            state = str(data.get("_state", "pending"))
            if state in ("done", "failed"):
                continue
            should_mark = (
                state == "running" or
                (self._queue_running and (
                    id(item) in active_items or
                    state in ("pending", "cancelled", "interrupted")))
            )
            if should_mark and state != "interrupted":
                self._update_queue_item_data(
                    item, _state="interrupted", _progress=None, _eta="")
                changed += 1
        if changed or self._queue_running:
            self._update_queue_summary()
            if save:
                self.save_queue(log=False, warn=False)
        if clear_rows:
            self._queue_run_rows = []
            self._queue_running = False
        return changed

    def resume_interrupted_jobs(self, confirm=False):
        if confirm:
            box = QMessageBox(self)
            box.setWindowTitle(self._dialog_title("Riprendi job"))
            box.setIcon(QMessageBox.Icon.Question)
            box.setText("Riprendere i job interrotti nella coda?")
            yes_btn = box.addButton("Riprendi",
                                    QMessageBox.ButtonRole.AcceptRole)
            no_btn = box.addButton("Annulla",
                                   QMessageBox.ButtonRole.RejectRole)
            box.setDefaultButton(no_btn)
            result = box.exec()
            clicked = box.clickedButton()
            if clicked is no_btn:
                return 0
            if clicked is not yes_btn and result not in (
                    QMessageBox.StandardButton.Yes,
                    QMessageBox.DialogCode.Accepted, 1):
                return 0
        count = 0
        for i in range(self.list_queue.count()):
            item = self.list_queue.item(i)
            data = item.data(Qt.ItemDataRole.UserRole)
            if not isinstance(data, dict):
                continue
            if str(data.get("_state", "")) == "interrupted":
                self._update_queue_item_data(
                    item, _state="pending", _error="", _progress=None,
                    _eta="")
                count += 1
        if not count:
            self.log("[queue] nessun job interrotto da riprendere")
            self._update_queue_summary()
            return 0
        self._update_queue_summary()
        self.save_queue(log=False, warn=False)
        self.log(f"[queue] ripresa {count} job interrotti")
        self.startqueue()
        return count

    def on_all_done(self):
        worker = self.sender() or self.thread
        cancelled = bool(getattr(worker, "_cancel", False)) if worker else False
        success = False
        if self._queue_run_rows:
            for item, data in self._queue_run_rows:
                state = data.get("_state")
                if cancelled and state not in ("done", "failed"):
                    self._update_queue_item_data(
                        item, _state="interrupted", _progress=None,
                        _eta="")
                elif not cancelled and state == "running":
                    self._update_queue_item_data(
                        item, _state="pending", _progress=None)
            self._update_queue_summary()
            self.save_queue(log=False, warn=False)
        self._queue_run_rows = []
        self._queue_running = False
        self.lbl_stats.setText("")
        if cancelled:
            self.lbl_status.setText("Cancelled")
        elif self._had_failure:
            self.lbl_status.setText("Completed with errors")
        else:
            self.lbl_status.setText("Done")
            self.progress.setValue(100)
            self.run_post_action()
            success = True
        self._set_busy_ui(False)
        if success:
            self._maybe_auto_quality_measure()
        if worker is not None and not worker.isRunning() and \
                self.thread is worker:
            self.thread = None

    def _on_encode_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        was_current = self.thread is worker
        if was_current:
            self.thread = None
        if was_current and self._busy_kind == "encode":
            self._set_busy_ui(False)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key.Key_Escape:
            self._escape_pressed()
            event.accept()
            return
        super().keyPressEvent(event)

    def _escape_pressed(self):
        if self.thread is not None and self.thread.isRunning():
            box = QMessageBox(self)
            box.setWindowTitle(self._dialog_title("Annulla codifica"))
            box.setIcon(QMessageBox.Icon.Question)
            box.setText("Annullare la codifica in corso?")
            cancel_btn = box.addButton("Annulla codifica",
                                       QMessageBox.ButtonRole.RejectRole)
            keep_btn = box.addButton("Continua",
                                     QMessageBox.ButtonRole.AcceptRole)
            box.setDefaultButton(keep_btn)
            result = box.exec()
            clicked = box.clickedButton()
            if clicked is cancel_btn or (clicked is None and result in (
                    QMessageBox.StandardButton.Yes,
                    QMessageBox.DialogCode.Accepted, 1)):
                self.cancel_encode()
        elif self.mux_thread is not None and self.mux_thread.isRunning():
            if self.mux_thread is not None:
                self.mux_thread.cancel()

    def open_output_folder(self, path=None):
        target = ""
        if path:
            target = path
        elif self.last_job_output:
            target = self.last_job_output
        elif self._last_output_dir:
            target = self._last_output_dir
        else:
            target = self._effective_output_path()
        if target:
            directory = target if os.path.isdir(target) else \
                os.path.dirname(os.path.abspath(target))
        else:
            directory = self.lastdir
        if not directory or not os.path.isdir(directory):
            self.log("[warning] output folder not available")
            return False
        QDesktopServices.openUrl(QUrl.fromLocalFile(directory))
        return True

    def notify(self, title, message, output_path=None, error=False):
        tray_available = False
        try:
            from PyQt6.QtWidgets import QSystemTrayIcon
            tray_available = QSystemTrayIcon.isSystemTrayAvailable()
        except Exception:
            QSystemTrayIcon = None
        if tray_available and QSystemTrayIcon is not None:
            if self.tray_icon is None:
                self.tray_icon = QSystemTrayIcon(self.windowIcon(), self)
                self.tray_icon.messageClicked.connect(
                    lambda: self.open_output_folder(output_path))
                self.tray_icon.show()
            self._tray_output_path = output_path
            self.tray_icon.showMessage(
                title, message,
                QSystemTrayIcon.MessageIcon.Critical if error
                else QSystemTrayIcon.MessageIcon.Information, 8000)
            return
        box = QMessageBox(self)
        box.setWindowTitle(title)
        box.setIcon(QMessageBox.Icon.Critical if error
                    else QMessageBox.Icon.Information)
        box.setText(message)
        if output_path:
            open_btn = box.addButton("Apri output",
                                     QMessageBox.ButtonRole.ActionRole)
            open_btn.clicked.connect(
                lambda: self.open_output_folder(output_path))
        box.addButton(QMessageBox.StandardButton.Ok)
        box.setWindowModality(Qt.WindowModality.NonModal)
        box.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        box.show()
        self._notify_dialog = box

    def _run_post_action_now(self):
        action = self.get_text(self.cmb_after)
        if action == "Notify when done":
            output = self.last_job_output or self._effective_output_path()
            self.notify(self._dialog_title("Encoding done"),
                        "Encoding queue finished.", output_path=output)
        elif action == "Open output folder":
            self.open_output_folder()
        elif action == "Shut down":
            self.schedule_shutdown()

    def run_post_action(self):
        self._run_post_action_now()

    def schedule_shutdown(self):
        box = QMessageBox(self)
        box.setWindowTitle(self._dialog_title("Shut down"))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("Spegnere il computer al termine?")
        yes_btn = box.addButton("Spegni", QMessageBox.ButtonRole.AcceptRole)
        no_btn = box.addButton("Annulla", QMessageBox.ButtonRole.RejectRole)
        box.setDefaultButton(no_btn)
        result = box.exec()
        clicked = box.clickedButton()
        if clicked is no_btn:
            return
        if clicked is not yes_btn and result not in (
                QMessageBox.StandardButton.Yes,
                QMessageBox.DialogCode.Accepted, 1):
            return
        if self._shutdown_timer is not None:
            self._shutdown_timer.stop()
        self._shutdown_countdown = 60
        self._shutdown_dialog = QMessageBox(self)
        self._shutdown_dialog.setWindowTitle(
            self._dialog_title("Shut down"))
        self._shutdown_dialog.setIcon(QMessageBox.Icon.Warning)
        cancel_btn = self._shutdown_dialog.addButton(
            "Annulla spegnimento", QMessageBox.ButtonRole.RejectRole)
        cancel_btn.clicked.connect(self.cancel_shutdown)
        self._shutdown_dialog.setWindowModality(Qt.WindowModality.NonModal)
        self._shutdown_dialog.setText(
            "Spegnimento tra 60 secondi. Premi Annulla per annullare.")
        self._shutdown_dialog.show()
        timer = QTimer(self)
        timer.setInterval(1000)
        timer.timeout.connect(self._shutdown_tick)
        self._shutdown_timer = timer
        timer.start()
        self.log("[info] shutdown countdown started (60s, cancellable)")

    def _shutdown_tick(self):
        self._shutdown_countdown -= 1
        if self._shutdown_countdown > 0:
            if self._shutdown_dialog is not None:
                self._shutdown_dialog.setText(
                    f"Spegnimento tra {self._shutdown_countdown} secondi. "
                    "Premi Annulla per annullare.")
            return
        self.cancel_shutdown(close_only=True)
        try:
            if os.name == "nt":
                subprocess.Popen(["shutdown", "/s", "/t", "0"])
            else:
                subprocess.Popen(["shutdown", "-h", "now"])
            self.log("[info] shutdown executed")
        except Exception as exc:
            self.log(f"[error] could not schedule shutdown: {exc}")

    def cancel_shutdown(self, close_only=False):
        if self._shutdown_timer is not None:
            self._shutdown_timer.stop()
            self._shutdown_timer = None
        if self._shutdown_dialog is not None:
            try:
                self._shutdown_dialog.close()
            except Exception:
                pass
            self._shutdown_dialog = None
        if not close_only:
            self.log("[info] shutdown cancelled")

    def run_edited(self):
        text = self.txt_cmd.toPlainText().strip()
        if not text:
            return
        jobs = []
        for raw_line in text.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            segments = [part.strip() for part in line.split(" | ")
                        if part.strip()]
            try:
                parsed = [shlex.split(part, posix=os.name != "nt")
                          for part in segments]
            except ValueError as exc:
                QMessageBox.warning(self, self._dialog_title("Comando"),
                                    f"Invalid command: {exc}")
                return
            if not parsed or any(not part for part in parsed):
                continue
            if len(parsed) == 1:
                jobs.append(EncodeJob("Custom command", parsed[0],
                                      self.probe.duration))
            else:
                self.log("[pipeline] custom pipeline from edited command")
                jobs.append(EncodeJob("Custom pipeline", parsed[-1],
                                      self.probe.duration,
                                      pipeline=parsed))
        if not jobs:
            return
        self.run_jobs(jobs)

    # ------------------------------------------------------------------ #
    # Muxing
    # ------------------------------------------------------------------ #
    def add_mux_file(self, kind):
        filters = {
            "video": ("Video (*.mkv *.mp4 *.avi *.mov *.ts *.m2ts *.m4v "
                      "*.webm *.h264 *.hevc *.m2v *.vob *.ivf);;"
                      "All files (*.*)"),
            "audio": ("Audio (*.aac *.ac3 *.eac3 *.mp3 *.flac *.ogg *.opus "
                      "*.wav *.mka *.dts *.thd *.m4a);;All files (*.*)"),
            "subtitle": ("Subtitles (*.srt *.ass *.ssa *.vtt *.sup *.sub "
                         "*.idx);;All files (*.*)"),
        }[kind]
        f, _ = QFileDialog.getOpenFileName(
            self, self._dialog_title(f"Add {kind} track"),
            self.lastdir, filters)
        if f:
            self.add_mux_row(f, kind)
            if not self.get_text(self.inp_mux_output).strip():
                self.inp_mux_output.setText(
                    os.path.join(os.path.dirname(f), "muxed.mkv"))

    def _probe_mux_file(self, path, kind):
        language = ""
        stream_count = 0
        codec_type = "subtitle" if kind == "subtitle" else kind
        data, _error = _probe_json_sync(self.binaries.ffprobe, [path],
                                        timeout=8)
        if data:
            streams = data.get("streams", []) or []
            stream_count = len(streams)
            for stream in streams:
                if stream.get("codec_type") == codec_type:
                    language = stream_language(stream) or ""
                    if language:
                        break
        return language, stream_count

    def add_mux_row(self, path, kind):
        lst = self.mux_lists[kind]
        item = QListWidgetItem(lst)
        row = QWidget()
        outer = QVBoxLayout(row)
        outer.setContentsMargins(4, 3, 4, 3)
        outer.setSpacing(3)

        top = QHBoxLayout()
        top.setSpacing(4)
        check = QCheckBox()
        check.setChecked(True)
        check.setToolTip("Include this track")
        check.setAccessibleName("Includi traccia mux")
        name = QLabel(Path(path).name)
        name.setToolTip(path)
        top.addWidget(check)
        top.addWidget(name, 1)
        outer.addLayout(top)

        language, stream_count = self._probe_mux_file(path, kind)
        stream_note = None
        if stream_count > 1:
            stream_note = QLabel(
                f"File multi-stream ({stream_count} stream): ffmpeg usa il "
                "primo stream; mkvmerge include tutti gli stream.")
            stream_note.setWordWrap(True)
            stream_note.setStyleSheet(
                f"color: {THEMES[self.theme]['danger']};")
            outer.addWidget(stream_note)
            self.log(f"[mux] warning: {Path(path).name} contains "
                     f"{stream_count} streams")

        bottom = QHBoxLayout()
        bottom.setSpacing(3)
        lang = self.make_language_combo(language)
        forced = QCheckBox("forced")
        forced.setToolTip("Mark the track as forced")
        forced.setAccessibleName("Traccia forzata")
        default = QCheckBox("default")
        default.setToolTip("Mark the track as the default track")
        default.setAccessibleName("Traccia predefinita")
        delay = QSpinBox()
        delay.setRange(-3600000, 3600000)
        delay.setValue(0)
        delay.setSuffix(" ms")
        delay.setMinimumWidth(80)
        delay.setToolTip("Track delay in milliseconds (positive = later)")
        delay.setAccessibleName("Ritardo traccia")
        delay.setAccessibleDescription("Ritardo in millisecondi")
        bottom.addWidget(QLabel("lang"))
        bottom.addWidget(lang)
        bottom.addWidget(forced)
        bottom.addWidget(default)
        bottom.addWidget(delay)
        bottom.addStretch(1)
        outer.addLayout(bottom)

        item.setSizeHint(row.sizeHint())
        lst.setItemWidget(item, row)
        self.mux_rows.append({"path": path, "kind": kind, "list": lst,
                              "item": item, "check": check, "lang": lang,
                              "forced": forced, "default": default,
                              "delay": delay, "stream_count": stream_count,
                              "stream_note": stream_note})
        check.toggled.connect(lambda *_: self.update_mux_command())
        lang.currentTextChanged.connect(lambda *_: self.update_mux_command())
        forced.toggled.connect(lambda *_: self.update_mux_command())
        default.toggled.connect(lambda *_: self.update_mux_command())
        delay.valueChanged.connect(lambda *_: self.update_mux_command())
        self.update_mux_command()

    def clear_mux(self):
        for lst in self.mux_lists.values():
            lst.clear()
        self.mux_rows.clear()
        self.update_mux_command()

    def remove_mux_item(self):
        for r in self.mux_rows[:]:
            if r["item"].isSelected():
                r["list"].takeItem(r["list"].row(r["item"]))
                self.mux_rows.remove(r)
        self.update_mux_command()

    def choose_mux_output(self):
        default = self.get_text(self.inp_mux_output) or os.path.join(
            self.lastdir or "", "muxed.mkv")
        f, _ = QFileDialog.getSaveFileName(
            self, self._dialog_title("Save mux output"), default,
            "MKV (*.mkv);;All files (*.*)")
        if f:
            self.inp_mux_output.setText(f)

    def collect_mux_tracks(self):
        order = {"video": 0, "audio": 1, "subtitle": 2}
        rows = sorted((r for r in self.mux_rows if r["check"].isChecked()),
                      key=lambda r: order.get(r["kind"], 9))
        return [{
            "path": r["path"],
            "kind": r["kind"],
            "language": r["lang"].currentText().strip() or None,
            "forced": r["forced"].isChecked(),
            "default": r["default"].isChecked(),
            "delay_ms": r["delay"].value(),
        } for r in rows]

    def update_mux_command(self):
        tracks = self.collect_mux_tracks()
        output = self.get_text(self.inp_mux_output).strip()
        if not tracks or not output:
            self.txt_mux_cmd.setPlainText("")
            return
        lines = []
        mkv_bin = self.mkvmerge or getattr(self.binaries, "mkvmerge", "")
        ffmpeg_bin = getattr(self.binaries, "ffmpeg", "") or "ffmpeg"
        if mkv_bin:
            lines.append("mkvmerge: " + format_command(
                build_mkvmerge_command(tracks, output, mkv_bin)))
        lines.append("ffmpeg: " + format_command(
            build_ffmpeg_mux_command(tracks, output, ffmpeg_bin)))
        self.txt_mux_cmd.setPlainText("\n".join(lines))

    def do_mux(self, engine):
        if (self.thread is not None and self.thread.isRunning()) or \
                (self.mux_thread is not None and self.mux_thread.isRunning()) or \
                (self.download_thread is not None and
                 self.download_thread.isRunning()):
            QMessageBox.warning(self, self._dialog_title("Muxing"),
                                "Un'altra operazione è già in corso.")
            return False
        tracks = self.collect_mux_tracks()
        if not tracks:
            QMessageBox.information(self, self._dialog_title("Muxing"),
                                    "Add at least one file.")
            return False
        missing = [t["path"] for t in tracks if not os.path.isfile(t["path"])]
        if missing:
            QMessageBox.warning(
                self, self._dialog_title("Muxing"),
                "File di input mancante:\n" + "\n".join(missing[:5]))
            return False
        output = self.get_text(self.inp_mux_output).strip()
        if not output:
            QMessageBox.information(self, self._dialog_title("Muxing"),
                                    "Choose an output file.")
            return False
        parent = os.path.dirname(os.path.abspath(output))
        if not os.path.isdir(parent) or not os.access(parent, os.W_OK):
            QMessageBox.warning(
                self, self._dialog_title("Muxing"),
                f"La cartella di output non è valida o scrivibile:\n{parent}")
            return False
        if not self.confirm_overwrite(output, [t["path"] for t in tracks]):
            return False
        if not self.mkvmerge:
            self.refresh_mux_binary()
        if engine == "mkvmerge":
            if not self.mkvmerge:
                QMessageBox.warning(self, self._dialog_title("Muxing"),
                                    "mkvmerge non è disponibile.")
                return False
            cmd = build_mkvmerge_command(tracks, output, self.mkvmerge)
        else:
            cmd = build_ffmpeg_mux_command(
                tracks, output, getattr(self.binaries, "ffmpeg", "ffmpeg"))
        self.log("[mux] " + format_command(cmd))
        job = EncodeJob(f"Mux -> {Path(output).name}", cmd, 0.0, is_video=False)
        job.final_output = output
        worker = EncodeThread([job], self)
        worker.log_line.connect(self.append_log)
        worker.job_done.connect(self._on_mux_job_done)
        worker.all_done.connect(self.on_mux_done)
        worker.finished.connect(self._on_mux_thread_finished)
        self._track_worker(worker)
        self.mux_thread = worker
        self._mux_output_path = output
        self._set_busy_ui(True, "mux")
        self.btn_mux_mkvmerge.setEnabled(False)
        self.btn_mux_ffmpeg.setEnabled(False)
        self.lbl_mux_status.setText("Muxing...")
        worker.start()
        return True

    def _on_mux_job_done(self, index, code):
        self.log(f"[mux] finished (exit {code})")
        if code != 0:
            self._show_encode_error(code)
            self.lbl_mux_status.setText(f"Mux failed (exit {code})")
        else:
            output = getattr(self, "_mux_output_path", "")
            if output:
                self.last_job_output = output
                self._last_output_dir = os.path.dirname(output) or self.lastdir
            self.lbl_mux_status.setText("Done")
            self.notify(self._dialog_title("Muxing done"),
                        "Muxing completed.", output_path=output)

    def on_mux_done(self):
        self.btn_mux_mkvmerge.setEnabled(bool(self.mkvmerge))
        self.btn_mux_ffmpeg.setEnabled(True)
        self._set_busy_ui(False)
        worker = self.sender() or self.mux_thread
        if worker is not None and not worker.isRunning() and \
                self.mux_thread is worker:
            self.mux_thread = None

    def _on_mux_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        was_current = self.mux_thread is worker
        if was_current:
            self.mux_thread = None
        if was_current and self._busy_kind == "mux":
            self._set_busy_ui(False)

    # ------------------------------------------------------------------ #
    # Auto crop
    # ------------------------------------------------------------------ #
    def _video_source_args(self, options, plan):
        """Return ffmpeg/ffplay input args for the video source only."""
        if options.bluray.enabled:
            return input_args(plan)
        if options.avisynth.enabled or \
                Path(options.inputfile).suffix.lower() == ".avs":
            index = plan.video_index
            if index < len(plan.inputs):
                path = plan.inputs[index]
                args = list(plan.input_options.get(index, []))
                if Path(path).suffix.lower() == ".avs":
                    args += ["-f", "avisynth"]
                args += ["-i", path]
                return args
        return ["-i", options.inputfile]

    def _cropdetect_cmd(self, options):
        plan = build_input_plan(options, self.probe)
        if (options.bluray.enabled or
                options.avisynth.enabled or
                Path(options.inputfile).suffix.lower() == ".avs"):
            skip = min(3.0, max(0.0, self.probe.duration * 0.2)) \
                if self.probe.duration > 0 else 2.0
            cmd = [self.binaries.ffmpeg]
            if skip > 0:
                cmd += ["-ss", f"{skip:.2f}"]
            cmd += self._video_source_args(options, plan)
            cmd += ["-vf", "cropdetect=limit=24:round=2",
                    "-frames:v", "120", "-f", "null", "-"]
            return cmd
        return cropdetect_command(self.binaries.ffmpeg, self.inputfile,
                                  self.probe.duration)

    def autocrop(self):
        if not self.inputfile or not os.path.exists(self.inputfile):
            QMessageBox.warning(self, self._dialog_title("Auto crop"),
                                "Open a file first.")
            return
        if self._busy_kind in ("encode", "mux"):
            return
        if self.crop_worker is not None and self.crop_worker.isRunning():
            return
        options = self.collect_options()
        cmd = self._cropdetect_cmd(options)
        self._crop_generation += 1
        token = self._crop_generation
        self.btn_autocrop.setEnabled(False)
        self.lbl_status.setText("Detecting crop ...")
        self.log("[crop] running cropdetect ...")
        worker = CropThread(cmd, self, timeout=90)
        worker.token = token
        worker.inputfile = self.inputfile
        worker.finished_ok.connect(self._autocrop_done)
        worker.finished.connect(self._on_crop_finished)
        self._track_worker(worker)
        self.crop_worker = worker
        worker.start()

    def _on_crop_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.crop_worker is worker:
            self.crop_worker = None
        if hasattr(self, "btn_autocrop"):
            self.btn_autocrop.setEnabled(True)

    def _autocrop_done(self, result):
        worker = self.sender()
        token = getattr(worker, "token", None)
        if token is not None and token != self._crop_generation:
            return
        if getattr(worker, "inputfile", self.inputfile) != self.inputfile:
            return
        if not result:
            self.lbl_status.setText("cropdetect did not report a crop")
            self.log("[crop] cropdetect did not report a crop region")
            return
        w, h, x, y = result
        if w <= 0 or h <= 0:
            for e in (self.inp_leftcrop, self.inp_rightcrop,
                      self.inp_topcrop, self.inp_bottomcrop):
                e.setText("0")
            self.lbl_status.setText("No black borders found")
            return
        self.inp_leftcrop.setText(str(x))
        self.inp_topcrop.setText(str(y))
        self.inp_rightcrop.setText(str(max(0, self.probe.vwidth - x - w)))
        self.inp_bottomcrop.setText(str(max(0, self.probe.vheight - y - h)))
        self.lbl_status.setText(f"Crop: {w}x{h}+{x}+{y}")
        self.log(f"[crop] detected {w}x{h}+{x}+{y}")
        self.silentscale()
        self.schedule_command_refresh()

    # ------------------------------------------------------------------ #
    # Bitrate calculator
    # ------------------------------------------------------------------ #
    def effective_video_duration(self, options):
        duration = self.probe.duration
        if options.avisynth.enabled or \
                Path(options.inputfile).suffix.lower() == ".avs":
            try:
                plan = build_input_plan(options, self.probe)
                script = plan.inputs[plan.video_index]
                if Path(script).suffix.lower() == ".avs":
                    measured = quick_duration(self.binaries.ffprobe, script)
                    if measured > 0:
                        duration = measured
            except (OSError, ValueError, IndexError):
                pass
        try:
            probe_copy = ProbeInfo(duration=duration)
            return effective_duration(probe_copy, options)
        except Exception:
            return duration

    def _load_packet_stats(self, ffprobe, selector, input_args, tracks):
        if not tracks:
            return
        _stream_packet_stats(ffprobe, selector, input_args, tracks,
                             timeout=60)

    def calc_bitrate(self, wait=False):
        if not self.probe.duration:
            QMessageBox.information(self, self._dialog_title("Bitrate"),
                                    "Open a file first to analyze it.")
            return
        raw_mb = self.get_text(self.inp_cds).strip()
        try:
            mb = float(raw_mb)
            if mb <= 0:
                raise ValueError
        except (TypeError, ValueError):
            self._record_field_error(
                self.inp_cds, f"Dimensione target non valida: '{raw_mb}'")
            return
        options = self.collect_options()
        duration = self.effective_video_duration(options)
        if duration <= 0:
            self.log("[error] duration unknown; cannot calculate bitrate")
            return
        if self.bitrate_thread is not None and self.bitrate_thread.isRunning():
            self.bitrate_thread.cancel()
        self._bitrate_generation += 1
        token = self._bitrate_generation
        probe_input = self._probe_args_for_analyze()
        worker = BitrateWorker(
            self.binaries.ffprobe, probe_input, options,
            self.probe.audio_tracks, self.probe.subtitle_tracks,
            duration, mb, token=token, parent=self)
        worker.done.connect(self._on_bitrate_done)
        worker.finished.connect(self._on_bitrate_thread_finished)
        self._track_worker(worker)
        self.bitrate_thread = worker
        self.btn_calc.setEnabled(False)
        self.lbl_status.setText("Calcolo bitrate...")
        self.log("[calc] calcolo bitrate in background...")
        worker.start()
        if wait:
            worker.wait(65000)
            if self.qapp is not None:
                self.qapp.processEvents()
        return worker

    def _on_bitrate_done(self, result):
        if not isinstance(result, dict):
            return
        token = result.get("token")
        if token is not None and token != self._bitrate_generation:
            return
        if result.get("error"):
            self.log(f"[error] bitrate calculation failed: {result['error']}")
            self.btn_calc.setEnabled(True)
            return
        video_kbps = int(result.get("video", 0))
        mb = result.get("mb", 0)
        duration = result.get("duration", 0)
        audio = result.get("audio", 0)
        subtitles = result.get("subtitles", 0)
        self.inp_bitrate.setText(str(video_kbps))
        self.inp_bitrate.setProperty("userEdited", True)
        if mode_id(self.cmb_mode) not in ("bitrate1", "bitrate2",
                                          "copy", "remux", "audio"):
            idx = self.cmb_mode.findData("bitrate1")
            if idx < 0:
                idx = self.cmb_mode.findText("1-pass bitrate")
            if idx >= 0:
                self.cmb_mode.setCurrentIndex(idx)
                self.log("[info] modalità impostata su 1-pass bitrate")
        non_video = audio + subtitles
        target_kbps = result.get("target", 0)
        if target_kbps and non_video >= target_kbps * 0.95:
            self.log("[warning] target size is too small for the selected "
                     f"audio/subtitles ({non_video:.0f} kbit/s)")
        self.log(f"[calc] target {mb:g} MB over {duration:.2f}s; "
                 f"audio {audio:.0f} + subtitles {subtitles:.0f} kbit/s "
                 f"-> video bitrate {video_kbps} kbit/s")
        self.btn_calc.setEnabled(True)
        self.lbl_status.setText("Ready")
        self.schedule_command_refresh()

    def _on_bitrate_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.bitrate_thread is worker:
            self.bitrate_thread = None
        if hasattr(self, "btn_calc"):
            self.btn_calc.setEnabled(True)

    # ------------------------------------------------------------------ #
    # Play / preview / screenshots
    # ------------------------------------------------------------------ #
    def run_ffplay(self, args):
        if not self.inputfile and not self.bluray_enabled:
            return None
        if not self.binaries.has("ffplay"):
            QMessageBox.warning(self, self._dialog_title("ffplay"),
                                "ffplay not found.")
            return None
        proc = QProcess(self)
        proc.setProgram(self.binaries.ffplay)
        proc.setArguments([str(a) for a in args])
        proc.finished.connect(self._on_ffplay_finished)
        proc.errorOccurred.connect(self._on_ffplay_error)
        self._ffplay_procs.append(proc)
        proc.start()
        if not proc.waitForStarted(1500):
            self.log("[warning] could not start ffplay")
        return proc

    def _on_ffplay_finished(self, *_args):
        proc = self.sender()
        if proc in self._ffplay_procs:
            self._ffplay_procs.remove(proc)
        if proc is not None:
            proc.deleteLater()

    def _on_ffplay_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self.log("[warning] ffplay failed to start")

    def _play_input_args(self, options):
        plan = build_input_plan(options, self.probe)
        return self._video_source_args(options, plan)

    def play(self):
        options = self.collect_options()
        args = self._play_input_args(options)
        return self.run_ffplay(args)

    def preview(self):
        o = self.collect_options()
        vf = build_filter_args(o, self.probe)
        args = []
        if vf:
            args += ["-vf", ",".join(vf)]
        args += ["-autoexit"] + self._play_input_args(o)
        return self.run_ffplay(args)

    def screenshots(self):
        if not self.inputfile:
            QMessageBox.warning(self, self._dialog_title("Shots"),
                                "Open a file first.")
            return
        if not self.binaries.has("ffmpeg"):
            QMessageBox.warning(self, self._dialog_title("Shots"),
                                "ffmpeg not found.")
            return
        if self.shots_worker is not None and self.shots_worker.isRunning():
            self.shots_worker.cancel()
        outdir = tempfile.mkdtemp(prefix="autoffmpeg_shots_")
        options = self.collect_options()
        plan = build_input_plan(options, self.probe)
        if (options.bluray.enabled or options.avisynth.enabled or
                Path(self.inputfile).suffix.lower() == ".avs"):
            stem = Path(self.inputfile).stem or "source"
            cmd = [self.binaries.ffmpeg, "-y", "-nostdin"] + \
                self._video_source_args(options, plan) + [
                    "-vf", "fps=1/6",
                    os.path.join(outdir, f"{stem}_thumb_%02d.jpg")]
        else:
            cmd = extract_frames_command(self.binaries.ffmpeg,
                                         self.inputfile, outdir)
        self.log("[shots] extracting thumbnails...")
        self.btn_shots.setEnabled(False)
        worker = ShotsWorker(cmd, outdir, timeout=120, parent=self)
        worker.done.connect(self._shots_done)
        worker.finished.connect(self._on_shots_thread_finished)
        self._track_worker(worker)
        self.shots_worker = worker
        worker.start()

    def _shots_done(self, code, outdir, error):
        self.log(f"[shots] thumbnails saved to {outdir}")
        if code != 0:
            self.log(f"[error] shots failed: {error or code}")
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(outdir))

    def _on_shots_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.shots_worker is worker:
            self.shots_worker = None
        if hasattr(self, "btn_shots"):
            self.btn_shots.setEnabled(True)

    # ------------------------------------------------------------------ #
    # File dialogs + drag & drop
    # ------------------------------------------------------------------ #
    def openinputfile(self):
        filters = ("Media (*.mp4 *.mkv *.avi *.mov *.ts *.mts *.m2ts *.vob "
                   "*.mpg *.mpeg *.wmv *.flv *.webm *.ogm *.m2v *.m2t *.vro "
                   "*.d2v *.dga *.avs *.grf *.mka *.mp3 *.flac *.wav *.aac *.iso);;"
                   "All files (*.*)")
        f, _ = QFileDialog.getOpenFileName(
            self, self._dialog_title("Open File to Encode"),
            self.lastdir, filters)
        if f:
            self.lastdir = os.path.dirname(f)
            if Path(f).suffix.lower() == ".iso":
                self.set_bluray_source(f)
            else:
                self.load_file(f)

    def _add_recent_file(self, path):
        path = str(path or "").strip()
        if not path:
            return
        try:
            self.recent_files = [path] + [p for p in self.recent_files
                                          if p != path]
        except Exception:
            self.recent_files = [path]
        self.recent_files = self.recent_files[:10]
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self):
        if not hasattr(self, "recent_menu"):
            return
        self.recent_menu.clear()
        files = [p for p in self.recent_files if p]
        if not files:
            action = self.recent_menu.addAction("(nessuno)")
            action.setEnabled(False)
            return
        for path in files[:10]:
            action = self.recent_menu.addAction(Path(path).name)
            action.setToolTip(path)
            action.triggered.connect(
                lambda checked=False, p=path: self.load_file(p))

    def load_file(self, f, wait=None):
        if not f:
            return False
        if wait is None:
            wizard = getattr(self, "wizard", None)
            try:
                wait = bool(wizard is not None and wizard.isVisible())
            except RuntimeError:
                wait = False
        self.lastdir = os.path.dirname(os.path.abspath(f))
        self._crop_generation += 1
        self.inp_input.setText(f)
        self.inputfile = f
        self.bluray_enabled = False
        self.inp_bluray_path.clear()
        self._add_recent_file(f)
        if Path(f).suffix.lower() == ".avs":
            self.chk_avisynth.setChecked(True)
            self.inp_avs_path.setText(f)
            self.load_avs_script()
        if not self.output_user_locked:
            self._sync_auto_output(force=True)
        self._update_effective_output()
        if wait:
            return self.analyze()
        return self.analyze_async()

    def savefile(self):
        if self.inputfile:
            default = os.path.join(os.path.dirname(self.inputfile),
                                   Path(self.inputfile).stem + "_autoff")
        else:
            default = os.path.join(self.lastdir or "", "output")
        exts = " ".join(f"*.{value}" for _label, value in
                        container_entries())
        f, _ = QFileDialog.getSaveFileName(
            self, self._dialog_title("Save output file"), default,
            f"Output ({exts});;All files (*.*)")
        if f:
            self.set_output_path_from_user(f)

    def set_output_path_from_user(self, path):
        self.set_output_base(path, auto=False)

    def _set_drop_highlight(self, active):
        if not hasattr(self, "lbl_drop"):
            return
        p = THEMES.get(self.theme, THEMES["dark"])
        if active:
            self.lbl_drop.setStyleSheet(
                f"color: {p['accent']}; border: 2px dashed {p['accent']}; "
                f"border-radius: 6px; padding: 4px;")
            self.lbl_drop.setText("Rilascia qui i file o le cartelle")
        else:
            self.lbl_drop.setStyleSheet(f"color: {p['dim']};")
            self.lbl_drop.setText("Drag & drop a file or folder here")

    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            for url in event.mimeData().urls():
                path = url.toLocalFile()
                if path and (os.path.isdir(path) or os.path.isfile(path)):
                    self._set_drop_highlight(True)
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dragLeaveEvent(self, event):
        self._set_drop_highlight(False)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self._set_drop_highlight(False)
        urls = event.mimeData().urls()
        media_files = []
        folders = []
        bluray_paths = []
        for url in urls:
            path = url.toLocalFile()
            if not path:
                continue
            if os.path.isdir(path):
                if is_bluray_path(path):
                    bluray_paths.append(path)
                else:
                    folders.append(path)
            elif os.path.isfile(path):
                suffix = Path(path).suffix.lower()
                if suffix == ".iso":
                    bluray_paths.append(path)
                elif suffix in MEDIA_EXTENSIONS:
                    media_files.append(path)
                else:
                    self.log(f"[warning] unsupported dropped file: {path}")
        if bluray_paths:
            self.set_bluray_source(bluray_paths[0])
        for folder in folders:
            self.add_folder_from_path(folder)
        if len(media_files) > 1:
            self._enqueue_files_async(media_files, "dropped files")
        elif len(media_files) == 1:
            self.load_file(media_files[0])
        event.acceptProposedAction()

    def add_folder_from_path(self, path, wait=False):
        try:
            files = [os.path.join(path, f) for f in sorted(os.listdir(path))
                     if Path(f).suffix.lower() in MEDIA_EXTENSIONS]
        except OSError as exc:
            self.log(f"[error] could not read folder {path}: {exc}")
            return None
        if not files:
            self.log(f"[queue] no media files in {path}")
            return None
        return self._enqueue_files_async(files, "dropped folder", wait=wait)

    # ------------------------------------------------------------------ #
    # FFmpeg / dovi_tool download
    # ------------------------------------------------------------------ #
    def open_ffmpeg_dir(self):
        os.makedirs(BINARY_DIR, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(BINARY_DIR))

    def download_ffmpeg(self):
        url, label = static_ffmpeg_source()
        if not url:
            return
        self._start_download(url, label, required=("ffmpeg", "ffprobe"),
                             optional=("ffplay",),
                             fallbacks=static_ffplay_sources(),
                             done_msg="FFmpeg installed")

    def download_dovi(self):
        url, label = static_dovi_source()
        if not url:
            return
        self._start_download(url, label, required=("dovi_tool",),
                             optional=(), fallbacks=(),
                             done_msg="dovi_tool installed")

    def _start_download(self, url, label, required, optional, fallbacks,
                        done_msg):
        if self.download_thread and self.download_thread.isRunning():
            return
        if (self.thread and self.thread.isRunning()) or \
                (self.mux_thread and self.mux_thread.isRunning()):
            QMessageBox.warning(self, self._dialog_title("Download"),
                                "Un'altra operazione è in corso.")
            return
        self._download_cancel_requested = False
        self._download_started_at = time.monotonic()
        self._download_done_msg = done_msg
        self.btn_download_ffmpeg.setEnabled(False)
        self.btn_download_dovi.setEnabled(False)
        if "ffmpeg" in required:
            self.btn_download_ffmpeg.setText("Download in corso...")
        if "dovi_tool" in required:
            self.btn_download_dovi.setText("Download in corso...")
        if hasattr(self, "btn_cancel_download"):
            self.btn_cancel_download.setEnabled(True)
        self.ffmpeg_progress.setValue(0)
        self.ffmpeg_progress.setFormat("%p%")
        self.ffmpeg_status.setText("Starting download...")
        self.log(f"[download] started: {url}")
        worker = DownloadThread(url, label, required, optional, fallbacks, self)
        worker.progress.connect(self.ffmpeg_download_progress)
        worker.status.connect(self.ffmpeg_download_status)
        worker.succeeded.connect(self.ffmpeg_download_done)
        worker.failed.connect(self.ffmpeg_download_failed)
        if hasattr(worker, "finished"):
            worker.finished.connect(self._on_download_thread_finished)
        self._track_worker(worker)
        self.download_thread = worker
        worker.start()

    def cancel_download(self):
        if self.download_thread and self.download_thread.isRunning():
            self._download_cancel_requested = True
            self.download_thread.cancel()
            if hasattr(self, "ffmpeg_status"):
                self.ffmpeg_status.setText("Annullamento download...")
            if hasattr(self, "btn_cancel_download"):
                self.btn_cancel_download.setEnabled(False)
            self.log("[download] cancel requested")

    def _restore_download_ui(self):
        if hasattr(self, "btn_download_ffmpeg"):
            url, _label = static_ffmpeg_source()
            self.btn_download_ffmpeg.setEnabled(bool(url))
            self.btn_download_ffmpeg.setText("Download static FFmpeg")
        if hasattr(self, "btn_download_dovi"):
            dovi_url, _label = static_dovi_source()
            self.btn_download_dovi.setEnabled(bool(dovi_url))
            self.btn_download_dovi.setText("Download dovi_tool")
        if hasattr(self, "btn_cancel_download"):
            self.btn_cancel_download.setEnabled(False)

    def ffmpeg_download_progress(self, value):
        self.ffmpeg_progress.setValue(value)
        now = time.monotonic()
        elapsed = max(0.01, now - self._download_started_at)
        last_time = getattr(self, "_download_last_time", None)
        last_value = getattr(self, "_download_last_value", value)
        if last_time is None or now - last_time >= 0.5:
            self._download_last_time = now
            self._download_last_value = value
        rate = value / elapsed
        if last_time is not None and now > last_time:
            delta = value - last_value
            if delta > 0:
                rate = delta / (now - last_time)
        self.ffmpeg_progress.setFormat(
            f"%p%  {rate:.1f}%/s  {elapsed:.1f}s")

    def ffmpeg_download_status(self, message):
        self.ffmpeg_status.setText(message)
        self.log(f"[download] {message}")

    def ffmpeg_download_done(self, directory):
        self.binaries.refresh()
        self.ffmpeg_status.setText(f"Installed in {directory}")
        self.update_ffmpeg_info()
        self.refresh_mux_binary()
        self._restore_download_ui()
        self.log(f"[download] installed in {directory}")
        self.log(f"[info] selected ffmpeg: {self.binaries.ffmpeg}")
        self.log(f"[info] selected ffprobe: {self.binaries.ffprobe}")
        self.log(f"[info] selected ffplay: {self.binaries.ffplay}")
        self.log(f"[info] selected dovi_tool: {self.binaries.dovi}")
        self.show_initial_info()
        if not self.available_encoders:
            self.start_hw_detection()

    def ffmpeg_download_failed(self, message):
        cancelled = self._download_cancel_requested or "cancel" in str(message).lower()
        self.ffmpeg_status.setText(
            "Download annullato" if cancelled else f"Download failed: {message}")
        self.update_ffmpeg_info()
        self._restore_download_ui()
        if cancelled:
            self.log("[info] download cancelled")
        else:
            self.log(f"[error] download failed: {message}")

    def _on_download_thread_finished(self):
        worker = self.sender()
        self._untrack_worker(worker)
        if self.download_thread is worker:
            self.download_thread = None
        self._restore_download_ui()

    # ------------------------------------------------------------------ #
    # Settings persistence
    # ------------------------------------------------------------------ #
    def _setting_raw(self, settings, key, default=None):
        try:
            if not settings.contains(key):
                return default
            return settings.value(key)
        except Exception as exc:
            self.log(f"[warning] setting '{key}' unreadable: {exc}")
            return default

    def _setting_str(self, settings, key, default=""):
        raw = self._setting_raw(settings, key, default)
        if raw is None:
            return default
        try:
            return str(raw)
        except Exception:
            return default

    def _setting_int(self, settings, key, default=0, minimum=None,
                     maximum=None):
        raw = self._setting_raw(settings, key, default)
        try:
            value = int(float(str(raw).strip()))
        except (TypeError, ValueError):
            self.log(f"[warning] invalid integer setting '{key}': {raw!r}")
            value = default
        if minimum is not None:
            value = max(minimum, value)
        if maximum is not None:
            value = min(maximum, value)
        return value
        if maximum is not None:
            value = min(maximum, value)
        return value

    def _setting_float(self, settings, key, default=0.0):
        raw = self._setting_raw(settings, key, default)
        try:
            value = float(str(raw).strip())
            if value != value or value in (float("inf"), float("-inf")):
                raise ValueError
        except (TypeError, ValueError):
            self.log(f"[warning] invalid numeric setting '{key}': {raw!r}")
            value = float(default)
        return value

    def _setting_bool(self, settings, key, default=False):
        raw = self._setting_raw(settings, key, default)
        if isinstance(raw, bool):
            return raw
        if raw is None:
            return default
        text = str(raw).strip().lower()
        if text in ("1", "true", "yes", "on"):
            return True
        if text in ("0", "false", "no", "off", ""):
            return False
        self.log(f"[warning] invalid boolean setting '{key}': {raw!r}")
        return default

    def load_settings(self):
        s = app_settings()
        theme = self._setting_str(s, "theme", "dark")
        if theme not in ("dark", "light", "system"):
            self.log(f"[warning] invalid theme setting '{theme}', using dark")
            theme = "dark"
        self.apply_theme(theme)
        self.lastdir = self._setting_str(s, "lastdir", "")

        def restore_combo(cmb, key):
            if not s.contains(key):
                return
            try:
                v = self._setting_str(s, key, "")
                if cmb.isEditable():
                    cmb.setEditText(v)
                    return
                idx = cmb.findText(v)
                if idx < 0:
                    idx = cmb.findData(v)
                if idx < 0:
                    idx = cmb.findData(v.lower())
                if idx < 0:
                    idx = self._combo_find_text_ci(cmb, v)
                if idx >= 0:
                    cmb.setCurrentIndex(idx)
            except Exception as exc:
                self.log(f"[warning] could not restore '{key}': {exc}")
        self._loading_settings = True
        try:
            restore_combo(self.cmb_preset, "preset")
            restore_combo(self.cmb_mode, "mode")
            restore_combo(self.cmb_external_encoder, "external_encoder")
            restore_combo(self.cmb_hw, "hw")
            restore_combo(self.cmb_hdr, "hdr")
            restore_combo(self.cmb_framerate, "framerate")
            restore_combo(self.cmb_after, "after")
            restore_combo(self.cmb_container, "container")
        finally:
            self._loading_settings = False
        self.container = self.cmb_container.currentData() or "mp4"
        if s.contains("quality"):
            self.sld_quality.setValue(
                self._setting_int(s, "quality", 23, 0, 63))
        for key, widget in (
                ("bitrate", self.inp_bitrate), ("cds", self.inp_cds),
                ("masterdisplay", self.inp_masterdisplay),
                ("maxcll", self.inp_maxcll), ("hdr_meta", self.inp_hdr_meta),
                ("vframes", self.inp_vframes),
                ("trim_start", self.inp_trim_start),
                ("trim_end", self.inp_trim_end)):
            if s.contains(key):
                widget.setText(self._setting_str(s, key, ""))
        if s.contains("resize"):
            self.chk_resize.setChecked(
                self._setting_bool(s, "resize", True))
        if s.contains("deinterlace"):
            self.chk_deinterlace.setChecked(
                self._setting_bool(s, "deinterlace", False))
        if s.contains("normalize"):
            self.chk_normalize.setChecked(
                self._setting_bool(s, "normalize", False))
        if s.contains("gain"):
            self.spin_gain.setValue(
                self._setting_int(s, "gain", 0, -30, 30))
        if s.contains("loudnorm_i"):
            self.spin_ln_i.setValue(self._setting_float(s, "loudnorm_i", -16.0))
        if s.contains("loudnorm_tp"):
            self.spin_ln_tp.setValue(self._setting_float(s, "loudnorm_tp", -1.5))
        if s.contains("loudnorm_lra"):
            self.spin_ln_lra.setValue(self._setting_float(s, "loudnorm_lra", 11.0))
        if s.contains("chapters"):
            self.chk_chapters.setChecked(
                self._setting_bool(s, "chapters", False))
        if s.contains("metadata"):
            self.chk_metadata.setChecked(
                self._setting_bool(s, "metadata", False))
        if s.contains("keep_generated"):
            self.chk_keep_generated.setChecked(
                self._setting_bool(s, "keep_generated", False))
        if hasattr(self, "cmb_hwaccel"):
            restore_combo(self.cmb_hwaccel, "hwaccel")
        if hasattr(self, "cmb_denoise"):
            restore_combo(self.cmb_denoise, "denoise")
        if hasattr(self, "chk_deband") and s.contains("deband"):
            self.chk_deband.setChecked(
                self._setting_bool(s, "deband", False))
        if hasattr(self, "inp_lut") and s.contains("lut_path"):
            self.inp_lut.setText(self._setting_str(s, "lut_path", ""))
        if hasattr(self, "cmb_quality_metric"):
            restore_combo(self.cmb_quality_metric, "quality_metric")
        if hasattr(self, "chk_quality_auto") and s.contains("quality_auto"):
            self.chk_quality_auto.setChecked(
                self._setting_bool(s, "quality_auto", False))
        if hasattr(self, "spin_vmaf_target"):
            if s.contains("adaptive_crf_target"):
                self.spin_vmaf_target.setValue(
                    self._setting_float(
                        s, "adaptive_crf_target", 95.0))
            else:
                self.spin_vmaf_target.setValue(95.0)
        if hasattr(self, "chk_adaptive_crf"):
            if s.contains("adaptive_crf"):
                self.chk_adaptive_crf.setChecked(
                    self._setting_bool(s, "adaptive_crf", True))
            self.on_adaptive_crf_toggled(self.chk_adaptive_crf.isChecked())
        if hasattr(self, "cmb_device_profile") and s.contains("device_profile"):
            value = self._setting_str(s, "device_profile", "")
            idx = self.cmb_device_profile.findData(value)
            if idx < 0:
                idx = self._combo_find_text_ci(self.cmb_device_profile, value)
            if idx >= 0:
                self.cmb_device_profile.blockSignals(True)
                self.cmb_device_profile.setCurrentIndex(idx)
                self.cmb_device_profile.blockSignals(False)
        if s.contains("avisynth_enabled"):
            self.chk_avisynth.setChecked(
                self._setting_bool(s, "avisynth_enabled", False))
        if s.contains("avisynth_source"):
            self.set_text(self.cmb_avs_source,
                          self._setting_str(s, "avisynth_source", ""))
        if s.contains("avisynth_filter_mode"):
            value = self._setting_str(s, "avisynth_filter_mode", "script")
            idx = self.cmb_avs_filter_mode.findData(value)
            if idx >= 0:
                self.cmb_avs_filter_mode.setCurrentIndex(idx)
        if s.contains("avisynth_path"):
            self.inp_avs_path.setText(
                self._setting_str(s, "avisynth_path", ""))
        if s.contains("avisynth_plugins"):
            self.inp_avs_plugins.setText(
                self._setting_str(s, "avisynth_plugins", ""))
        if s.contains("avisynth_script") and not self.inp_avs_path.text():
            self.txt_avs.setPlainText(
                self._setting_str(s, "avisynth_script", ""))
        if s.contains("encoder_profile_overrides"):
            try:
                data = json.loads(self._setting_str(
                    s, "encoder_profile_overrides", "{}"))
                if isinstance(data, dict):
                    self.encoder_profile_overrides = {
                        str(name): {str(k): str(v) for k, v in values.items()}
                        for name, values in data.items()
                        if isinstance(values, dict)}
            except (TypeError, ValueError, json.JSONDecodeError):
                self.log("[warning] invalid saved encoder profile overrides")
        if s.contains("recent_files"):
            try:
                raw = self._setting_str(s, "recent_files", "[]")
                data = json.loads(raw)
                if isinstance(data, list):
                    self.recent_files = [str(p) for p in data
                                         if isinstance(p, str)][:10]
            except (TypeError, ValueError, json.JSONDecodeError):
                self.log("[warning] invalid saved recent files")
        self._rebuild_recent_menu()
        # Window geometry/state, advanced mode, active tab.
        try:
            geometry = self._setting_raw(s, "geometry")
            if isinstance(geometry, QByteArray) and not geometry.isEmpty():
                self.restoreGeometry(geometry)
            state = self._setting_raw(s, "window_state")
            if isinstance(state, QByteArray) and not state.isEmpty():
                self.restoreState(state)
        except Exception as exc:
            self.log(f"[warning] could not restore window state: {exc}")
        advanced = self._setting_bool(s, "advanced_mode", False)
        self.set_advanced_mode(advanced)
        if s.contains("current_tab"):
            tab_index = self._setting_int(s, "current_tab", 0, 0,
                                          max(0, self.tabs.count() - 1))
            if 0 <= tab_index < self.tabs.count():
                self.tabs.setCurrentIndex(tab_index)
        if s.contains("language"):
            self._language_pref = self._setting_str(s, "language", "system")
        self._update_language_actions()
        self.on_preset_changed()
        self.on_mode_changed()
        self.on_hdr_changed()
        self._update_effective_output()
        if hasattr(self, "nav_sidebar") and hasattr(self, "tabs"):
            self._on_tab_changed(self.tabs.currentIndex())

    def _all_workers(self):
        workers = []
        candidates = [
            self.thread, self.mux_thread, self.download_thread,
            self.crop_worker, self.hw_thread, self.shots_worker,
            self.analyze_thread, self.bitrate_thread, self.bluray_thread,
            self.version_thread, self.quality_worker, self.adaptive_worker,
        ] + list(self.folder_workers) + list(self._background_workers)
        for worker in candidates:
            if worker is not None and worker not in workers:
                workers.append(worker)
        return workers

    def _stop_workers_for_close(self):
        still_running = []
        for worker in self._all_workers():
            try:
                if not worker.isRunning():
                    continue
                cancel = getattr(worker, "cancel", None)
                if callable(cancel):
                    try:
                        cancel()
                    except Exception:
                        pass
                if not worker.wait(3000):
                    try:
                        worker.terminate()
                    except Exception:
                        pass
                    if not worker.wait(1500):
                        still_running.append(worker)
            except RuntimeError:
                continue
        for proc in list(self._ffplay_procs):
            try:
                if proc.state() != QProcess.ProcessState.NotRunning:
                    proc.terminate()
                    if not proc.waitForFinished(1000):
                        proc.kill()
                        proc.waitForFinished(500)
            except Exception:
                pass
        self._ffplay_procs.clear()
        return still_running

    def _confirm_close_during_encode(self):
        if not (self.thread is not None and self.thread.isRunning()):
            return True
        box = QMessageBox(self)
        box.setWindowTitle(self._dialog_title("Codifica in corso"))
        box.setIcon(QMessageBox.Icon.Warning)
        box.setText("Una codifica è in corso. Uscire e annullarla?")
        cancel_btn = box.addButton("Annulla",
                                   QMessageBox.ButtonRole.RejectRole)
        quit_btn = box.addButton("Esci",
                                 QMessageBox.ButtonRole.DestructiveRole)
        box.setDefaultButton(cancel_btn)
        result = box.exec()
        clicked = box.clickedButton()
        if clicked is quit_btn:
            return True
        if clicked is cancel_btn:
            return False
        return result in (QMessageBox.StandardButton.Yes,
                          QMessageBox.DialogCode.Accepted, 1)

    def closeEvent(self, e):
        if not self._confirm_close_during_encode():
            e.ignore()
            return
        self.cancel_shutdown()
        encode_active = bool(self.thread and self.thread.isRunning())
        if encode_active or self._queue_running or hasattr(self, "list_queue"):
            self._mark_queue_interrupted(save=True, clear_rows=True)
        if self.thread and self.thread.isRunning():
            self.thread.cancel()
        if self.download_thread and self.download_thread.isRunning():
            self.download_thread.cancel()
        still_running = self._stop_workers_for_close()
        if still_running:
            self.log("[warning] background workers did not stop; close cancelled")
            e.ignore()
            return
        if hasattr(self, "wizard") and self.wizard is not None:
            try:
                self.wizard.close()
            except Exception:
                pass
        for attr in ("error_dialog", "_notify_dialog"):
            dialog = getattr(self, attr, None)
            if dialog is not None:
                try:
                    dialog.close()
                except Exception:
                    pass
        if getattr(self, "tray_icon", None) is not None:
            try:
                self.tray_icon.hide()
            except Exception:
                pass
        self.close_log_file()
        s = app_settings()
        s.setValue("theme", self.theme_preference)
        s.setValue("lastdir", self.lastdir)
        s.setValue("preset", self.get_text(self.cmb_preset))
        s.setValue("mode", self.get_text(self.cmb_mode))
        s.setValue("external_encoder", self.cmb_external_encoder.currentData() or "")
        s.setValue("hw", self.get_text(self.cmb_hw))
        if hasattr(self, "cmb_hwaccel"):
            s.setValue("hwaccel", self.cmb_hwaccel.currentData() or "")
        if hasattr(self, "cmb_denoise"):
            s.setValue("denoise", self.cmb_denoise.currentData() or "off")
        if hasattr(self, "chk_deband"):
            s.setValue("deband", self.chk_deband.isChecked())
        if hasattr(self, "inp_lut"):
            s.setValue("lut_path", self.get_text(self.inp_lut).strip())
        if hasattr(self, "cmb_quality_metric"):
            s.setValue("quality_metric",
                       self.cmb_quality_metric.currentData() or "")
        if hasattr(self, "chk_quality_auto"):
            s.setValue("quality_auto", self.chk_quality_auto.isChecked())
        if hasattr(self, "spin_vmaf_target"):
            s.setValue("adaptive_crf_target",
                       float(self.spin_vmaf_target.value()))
        if hasattr(self, "chk_adaptive_crf"):
            s.setValue("adaptive_crf", self.chk_adaptive_crf.isChecked())
        if hasattr(self, "cmb_device_profile"):
            s.setValue("device_profile",
                       self.cmb_device_profile.currentText() or "")
        s.setValue("hdr", self.get_text(self.cmb_hdr))
        s.setValue("after", self.get_text(self.cmb_after))
        s.setValue("container", self.get_text(self.cmb_container))
        s.setValue("quality", self.sld_quality.value())
        s.setValue("bitrate", self.get_text(self.inp_bitrate))
        s.setValue("cds", self.get_text(self.inp_cds))
        s.setValue("masterdisplay", self.get_text(self.inp_masterdisplay))
        s.setValue("maxcll", self.get_text(self.inp_maxcll))
        s.setValue("hdr_meta", self.get_text(self.inp_hdr_meta))
        s.setValue("framerate", self.get_text(self.cmb_framerate))
        s.setValue("normalize", self.chk_normalize.isChecked())
        s.setValue("gain", self.spin_gain.value())
        s.setValue("loudnorm_i", self.spin_ln_i.value())
        s.setValue("loudnorm_tp", self.spin_ln_tp.value())
        s.setValue("loudnorm_lra", self.spin_ln_lra.value())
        s.setValue("vframes", self.get_text(self.inp_vframes))
        s.setValue("trim_start", self.get_text(self.inp_trim_start))
        s.setValue("trim_end", self.get_text(self.inp_trim_end))
        s.setValue("resize", self.chk_resize.isChecked())
        s.setValue("deinterlace", self.chk_deinterlace.isChecked())
        s.setValue("chapters", self.chk_chapters.isChecked())
        s.setValue("metadata", self.chk_metadata.isChecked())
        s.setValue("keep_generated", self.chk_keep_generated.isChecked())
        s.setValue("avisynth_enabled", self.chk_avisynth.isChecked())
        s.setValue("avisynth_source", self.get_text(self.cmb_avs_source))
        s.setValue("avisynth_filter_mode",
                   self.cmb_avs_filter_mode.currentData() or "script")
        s.setValue("avisynth_path", self.get_text(self.inp_avs_path))
        s.setValue("avisynth_plugins", self.get_text(self.inp_avs_plugins))
        s.setValue("avisynth_script", self.txt_avs.toPlainText())
        if self._encoder_profile_name:
            self.encoder_profile_overrides[self._encoder_profile_name] = \
                self.encoder_options_from_table()
        s.setValue("encoder_profile_overrides",
                   json.dumps(self.encoder_profile_overrides, sort_keys=True))
        s.setValue("recent_files", json.dumps(self.recent_files[:10]))
        s.setValue("geometry", self.saveGeometry())
        s.setValue("window_state", self.saveState())
        s.setValue("advanced_mode", self.advanced_mode)
        s.setValue("current_tab", self.tabs.currentIndex())
        s.setValue("language", getattr(self, "_language_pref", ""))
        self.save_queue(log=False, warn=False)
        sync = getattr(_config, "sync_settings", sync_settings)
        try:
            sync()
        except Exception:
            sync_settings()
        super().closeEvent(e)
