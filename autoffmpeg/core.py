# -*- coding: utf-8 -*-
# AutoFFmpegGui v2 - PyQt6
# SPDX-License-Identifier: EUPL-1.2
# Licensed under the EUPL v1.2 (see LICENSE file in the project root).
"""Pure, testable command-building logic for AutoFFmpegGui.

This module intentionally has no Qt dependency so that it can be unit tested
without a display or an installed FFmpeg. Every FFmpeg command is built as a
list of arguments (never through a shell) to avoid shell injection.
"""

import json
import math
import os
import re
import shlex
import shutil
import uuid
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Callable, Dict, List, Optional

from .config import (
    CODECS,
    DEFAULT_CL,
    DEFAULT_MASTER,
    ENCODER_OPTION_CATALOG,
    HW_ACCELS,
    HW_ENCODERS,
    HW_INIT,
    HW_QUALITY_OPT,
    detect_vaapi_device,
)
from .bluray import BlurayOptions, bluray_input_options, bluray_url

TEXT_SUB_CODECS = {"subrip", "srt", "ass", "ssa", "webvtt", "mov_text",
                   "subtitle", "text", "eia_608", "microdvd", "sami"}
BITMAP_SUB_CODECS = {"hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle",
                     "xsub", "pgssub"}

# Elementary (no-mux) output formats: family/codec -> (ffmpeg format, suffix).
VIDEO_RAW_FORMATS = {
    "x264": ("h264", ".h264"),
    "x265": ("hevc", ".hevc"),
    "vp9": ("ivf", ".ivf"),
    "av1": ("ivf", ".ivf"),
    "mpeg4": ("m4v", ".m4v"),
    "xvid": ("m4v", ".m4v"),
    "mpeg2": ("mpeg2video", ".m2v"),
    "wmv": ("asf", ".asf"),
    "prores": ("mov", ".mov"),
    "dnxhd": ("mxf", ".mxf"),
    "ffv1": ("matroska", ".mkv"),
    "x266": ("matroska", ".mkv"),
}
AUDIO_RAW_FORMATS = {
    "AAC": ("adts", ".aac"),
    "MP3": ("mp3", ".mp3"),
    "FLAC": ("flac", ".flac"),
    "OGG (Vorbis)": ("ogg", ".ogg"),
    "AC-3": ("ac3", ".ac3"),
    "Opus": ("opus", ".opus"),
    "OGG (Opus)": ("opus", ".opus"),
    "E-AC-3": ("eac3", ".eac3"),
    "DTS": ("dts", ".dts"),
    "MP2": ("mp2", ".mp2"),
}
SOURCE_AUDIO_FORMATS = {
    "aac": ("adts", ".aac"),
    "ac3": ("ac3", ".ac3"),
    "eac3": ("eac3", ".eac3"),
    "mp2": ("mp2", ".mp2"),
    "mp3": ("mp3", ".mp3"),
    "flac": ("flac", ".flac"),
    "opus": ("opus", ".opus"),
    "vorbis": ("ogg", ".ogg"),
    "dts": ("dts", ".dts"),
    "truehd": ("truehd", ".thd"),
    "alac": ("ipod", ".m4a"),
    "pcm_s16le": ("s16le", ".pcm"),
    "pcm_s24le": ("s24le", ".pcm"),
    "pcm_s32le": ("s32le", ".pcm"),
    "pcm_s16be": ("s16be", ".pcm"),
    "pcm_s24be": ("s24be", ".pcm"),
    "pcm_u8": ("u8", ".pcm"),
    "pcm_f32le": ("f32le", ".pcm"),
}
GENERATED_DIR_MARKER = ".autoffmpeg-owned"

SUPPORTED_CONTAINERS = {"mp4", "mkv", "mov", "avi", "webm", "ts", "mka", "m4v"}
CONTAINER_SUFFIXES = SUPPORTED_CONTAINERS

VALID_HWACCEL_MODES = {
    "", "auto", "cuda", "qsv", "vaapi", "d3d11va", "dxva2",
    "videotoolbox", "vulkan",
}

DENOISE_FILTERS = {
    "off": "",
    "light": "hqdn3d=1.5:1.5:6:6",
    "medium": "hqdn3d=3:3:9:9",
    "strong": "hqdn3d=6:6:12:12",
}
DEBAND_FILTER = "deband=1thr=0.02:2thr=0.02:3thr=0.02:range=16"

QUALITY_METRIC_FILTERS = {
    "ssim": "ssim",
    "psnr": "psnr",
    "vmaf": "libvmaf",
}
# text subtitle codec -> (ffmpeg format, suffix, encoder)
TEXT_SUB_FORMATS = {
    "subrip": ("srt", ".srt", "srt"),
    "srt": ("srt", ".srt", "srt"),
    "mov_text": ("srt", ".srt", "srt"),
    "text": ("srt", ".srt", "srt"),
    "subtitle": ("srt", ".srt", "srt"),
    "microdvd": ("srt", ".srt", "srt"),
    "sami": ("srt", ".srt", "srt"),
    "webvtt": ("webvtt", ".vtt", "webvtt"),
    "ass": ("ass", ".ass", "ass"),
    "ssa": ("ass", ".ass", "ass"),
}


# --------------------------------------------------------------------------- #
# Data structures
# --------------------------------------------------------------------------- #


@dataclass
class Measure:
    """A loudness measurement to run before a job and its placeholder tokens."""
    cmd: List[str]
    tokens: dict  # token -> loudnorm key ('I', 'TP', 'LRA', 'TH', 'OFF')
    # Optional single-pass fallback command (kept for future workers).
    fallback_cmd: List[str] = field(default_factory=list)


@dataclass
class EncodeJob:
    label: str
    cmd: List[str]
    duration: float = 0.0
    measures: List[Measure] = field(default_factory=list)
    cleanup: List[str] = field(default_factory=list)
    is_video: bool = True
    # Optional argv-only pipeline for external tools.  Each item is an argv
    # list; workers connect stdout to stdin without invoking a shell.
    pipeline: List[List[str]] = field(default_factory=list)
    stop_on_failure: bool = True
    final_output: str = ""
    temp_output: str = ""


@dataclass
class ProbeInfo:
    duration: float = 0.0
    vwidth: int = 0
    vheight: int = 0
    framerate: float = 0.0
    has_video: bool = False
    source_hdr_info: Optional[tuple] = None  # (primaries, transfer, colorspace)
    source_dv: bool = False
    dv_profile: Optional[int] = None
    audio_tracks: List[dict] = field(default_factory=list)
    subtitle_tracks: List[dict] = field(default_factory=list)
    master_display: str = ""
    max_cll: str = ""
    max_fall: str = ""
    hdr10plus: bool = False
    pix_fmt: str = ""
    color_range: str = ""
    chroma_location: str = ""
    color_primaries: str = ""
    color_trc: str = ""
    colorspace: str = ""
    rotation: int = 0
    field_order: str = ""
    attachments: List[dict] = field(default_factory=list)


@dataclass
class AudioSelection:
    input_index: int
    enabled: bool = True
    codec: str = "AAC"
    bitrate: int = 128
    channels: str = "original"
    sampling: str = "auto"
    encoder: str = "ffmpeg"
    encoder_options: Dict[str, str] = field(default_factory=dict)
    language: Optional[str] = None


@dataclass
class SubtitleSelection:
    input_index: int
    enabled: bool = True
    burn: bool = False
    language: Optional[str] = None


@dataclass
class AvisynthOptions:
    """Configuration for an AviSynth+ video source/processing script."""
    enabled: bool = False
    script_path: str = ""
    script_text: str = ""
    source_filter: str = "FFVideoSource"
    plugin_paths: List[str] = field(default_factory=list)
    # script: AviSynth owns resize/crop/deinterlace; ffmpeg: keep current GUI
    # filters; both: apply both deliberately.
    filter_mode: str = "script"
    keep_generated_script: bool = True


@dataclass
class InputPlan:
    """Input indices used by generated FFmpeg commands."""
    inputs: List[str] = field(default_factory=list)
    video_index: int = 0
    audio_index: int = 0
    subtitle_index: int = 0
    generated_script: str = ""
    input_options: Dict[int, List[str]] = field(default_factory=dict)


def stream_language(stream: Optional[dict]) -> Optional[str]:
    """Return the source stream language in a container-friendly form."""
    stream = stream or {}
    tags = stream.get("tags", {}) or {}
    language = (stream.get("language") or tags.get("language") or
                tags.get("LANGUAGE") or "")
    language = str(language).strip().lower()
    return language or None


def source_path(options: "EncodeOptions") -> str:
    return bluray_url(options.bluray) if options.bluray.enabled else options.inputfile


def generated_files_dir(options: "EncodeOptions", create: bool = False) -> str:
    """Return the per-input directory used for generated intermediate files."""
    source = options.inputfile or options.bluray.path
    pathname = Path(source)
    base_dir = str(pathname.parent) if str(pathname.parent) != "." else ""
    stem = pathname.stem or "source"
    directory = os.path.join(base_dir, f"{stem}.autoffmpeg")
    if create:
        existed = os.path.isdir(directory)
        os.makedirs(directory, exist_ok=True)
        if not existed:
            try:
                Path(os.path.join(directory, GENERATED_DIR_MARKER)).write_text(
                    "AutoFFmpegGui generated files\n", encoding="utf-8")
            except OSError:
                pass
    return directory


def safe_cleanup_paths(paths) -> None:
    """Remove known generated files and only empty owned directories.

    Never recursively delete a directory: it may be shared or contain files
    the user put there.  A directory is only removed when it carries our
    ownership marker and has no remaining entries besides that marker.
    """
    for raw in paths or []:
        path = str(raw or "")
        if not path:
            continue
        try:
            if os.path.isdir(path):
                marker = os.path.join(path, GENERATED_DIR_MARKER)
                if not os.path.isfile(marker):
                    continue
                entries = [e for e in os.listdir(path)
                           if e != GENERATED_DIR_MARKER]
                if entries:
                    continue
                os.remove(marker)
                os.rmdir(path)
            elif os.path.exists(path):
                os.remove(path)
        except OSError:
            pass


def cleanup_paths(paths, root: Optional[str] = None,
                  owned_files=None) -> None:
    """Safe cleanup helper for generated files and owned empty directories.

    ``owned_files`` are relative file names under ``root``; only regular
    files strictly inside ``root`` are removed.  Directories are never
    removed recursively.
    """
    targets = list(paths or [])
    if root and owned_files:
        root_abs = os.path.abspath(str(root))
        for name in owned_files or []:
            candidate = os.path.abspath(os.path.join(root_abs, str(name)))
            if os.path.commonpath([root_abs, candidate]) != root_abs:
                continue
            if os.path.isfile(candidate) or os.path.islink(candidate):
                targets.append(candidate)
    if root:
        targets.append(str(root))
    safe_cleanup_paths(targets)


def source_exists(options: "EncodeOptions") -> bool:
    if options.bluray.enabled:
        return bool(options.bluray.path and os.path.exists(options.bluray.path))
    return bool(options.inputfile and os.path.exists(options.inputfile))


def _hwaccel_args_for_mode(mode: str) -> List[str]:
    mode = str(mode or "").strip().lower()
    if not mode or mode not in VALID_HWACCEL_MODES:
        return []
    if mode == "vaapi":
        return ["-hwaccel", "vaapi", "-hwaccel_device",
                detect_vaapi_device()]
    return ["-hwaccel", mode]


def hwaccel_input_args(options: "EncodeOptions") -> List[str]:
    """Return FFmpeg hardware-decode options for the source video input."""
    mode = str(getattr(options, "hwaccel", "") or "").strip().lower()
    if not mode:
        return []
    if getattr(options, "mode", "") in ("Remux (copy all)", "Audio only"):
        return []
    return _hwaccel_args_for_mode(mode)


def _parse_rate(value) -> float:
    try:
        if isinstance(value, str) and "/" in value:
            num, den = value.split("/", 1)
            num_f, den_f = float(num.strip()), float(den.strip())
            if den_f == 0 or not math.isfinite(num_f / den_f):
                return 0.0
            return num_f / den_f
        result = float(value or 0)
        return result if math.isfinite(result) else 0.0
    except (TypeError, ValueError, ZeroDivisionError, OverflowError):
        return 0.0


def _parse_clock(value) -> float:
    """Parse seconds or HH:MM:SS(.ms) timestamps into seconds."""
    if value is None:
        return 0.0
    if isinstance(value, (int, float)):
        try:
            val = float(value)
            return val if math.isfinite(val) else 0.0
        except (TypeError, ValueError):
            return 0.0
    text = str(value).strip()
    if not text:
        return 0.0
    try:
        val = float(text)
        return val if math.isfinite(val) else 0.0
    except ValueError:
        pass
    if ":" not in text:
        return 0.0
    parts = text.split(":")
    try:
        total = 0.0
        for part in parts:
            total = total * 60.0 + float(part)
        return total if math.isfinite(total) else 0.0
    except (TypeError, ValueError):
        return 0.0


def probe_duration(data: dict) -> float:
    """Return a useful duration even when ffprobe reports ``N/A``."""
    if not isinstance(data, dict):
        return 0.0
    fmt = data.get("format", {}) or {}
    candidates = []
    try:
        duration = float(fmt.get("duration", 0) or 0)
        if math.isfinite(duration) and duration > 0:
            return duration
    except (TypeError, ValueError):
        pass
    fmt_tags = fmt.get("tags", {}) or {}
    for key in ("DURATION", "duration", "DURATION-eng"):
        if key in fmt_tags:
            val = _parse_clock(fmt_tags.get(key))
            if val > 0:
                candidates.append(val)
    for stream in data.get("streams", []) or []:
        if not isinstance(stream, dict):
            continue
        try:
            duration = float(stream.get("duration", 0) or 0)
            if math.isfinite(duration) and duration > 0:
                candidates.append(duration)
        except (TypeError, ValueError):
            pass
        try:
            ts = float(stream.get("duration_ts", 0) or 0)
        except (TypeError, ValueError):
            ts = 0.0
        if ts > 0:
            tb = _parse_rate(stream.get("time_base"))
            if tb > 0:
                candidates.append(ts * tb)
        try:
            frames = float(stream.get("nb_frames", 0) or 0)
        except (TypeError, ValueError):
            frames = 0.0
        rate = _parse_rate(stream.get("avg_frame_rate") or
                           stream.get("r_frame_rate"))
        if frames > 0 and rate > 0:
            candidates.append(frames / rate)
        stags = stream.get("tags", {}) or {}
        for key in ("DURATION", "duration", "DURATION-eng"):
            if key in stags:
                val = _parse_clock(stags.get(key))
                if val > 0:
                    candidates.append(val)
    return max(candidates) if candidates else 0.0


def _trim_seconds_start(options: "EncodeOptions") -> float:
    return max(0.0, _parse_clock(getattr(options, "trim_start", "")))


def _trim_seconds_end(options: "EncodeOptions") -> float:
    return max(0.0, _parse_clock(getattr(options, "trim_end", "")))


def trim_input_args(options: "EncodeOptions") -> List[str]:
    """Return input-side ``-ss``/``-to`` options for the source stream."""
    args = []
    if getattr(options, "trim_start", ""):
        args += ["-ss", str(options.trim_start)]
    if getattr(options, "trim_end", ""):
        args += ["-to", str(options.trim_end)]
    return args


def effective_duration(probe: ProbeInfo, options: "EncodeOptions") -> float:
    """Return the source duration after input-side trim_start/trim_end."""
    duration = float(getattr(probe, "duration", 0.0) or 0.0)
    start = _trim_seconds_start(options)
    end = _trim_seconds_end(options)
    if duration <= 0:
        if start or end:
            return max(0.0, (end if end > 0 else 0.0) - start)
        return 0.0
    if end > 0:
        stop = min(duration, end)
    else:
        stop = duration
    return max(0.0, stop - start)


@dataclass
class EncodeOptions:
    inputfile: str = ""
    outputfile: str = ""
    # UI-facing output selection. outputfile remains the resolved final path.
    output_base: str = ""
    container: str = ""
    preset: dict = field(default_factory=lambda: {"family": "x264"})
    mode: str = "Quality (CRF)"
    hw: Optional[str] = None
    quality: int = 23
    bitrate: int = 2000
    hdr_mode: str = "Auto (match source)"
    masterdisplay: str = DEFAULT_MASTER
    maxcll: str = DEFAULT_CL
    hdr_meta: str = ""
    resize: bool = True
    width: int = 0
    height: int = 0
    mod: int = 16
    crop_l: int = 0
    crop_r: int = 0
    crop_t: int = 0
    crop_b: int = 0
    deinterlace: bool = False
    framerate: str = "automatic"
    vframes: str = ""
    normalize: bool = False
    gain: int = 0
    loudnorm_i: float = -16.0
    loudnorm_tp: float = -1.5
    loudnorm_lra: float = 11.0
    audio: List[AudioSelection] = field(default_factory=list)
    subs: List[SubtitleSelection] = field(default_factory=list)
    trim_start: str = ""
    trim_end: str = ""
    keep_chapters: bool = False
    keep_metadata: bool = False
    keep_generated_files: bool = False
    batch: bool = False
    nomux: bool = False
    available_encoders: set = field(default_factory=set)
    dovi_tool: Optional[str] = None
    avisynth: AvisynthOptions = field(default_factory=AvisynthOptions)
    # Overrides are FFmpeg output options (without the leading dash), e.g.
    # {"aq-mode": "3", "psy-rd": "2.0"}. Empty values represent flags.
    encoder_options: Dict[str, str] = field(default_factory=dict)
    video_encoder: str = ""
    external_video_encoder: str = ""
    external_video_binary: str = ""
    audio_tools: Dict[str, str] = field(default_factory=dict)
    bluray: BlurayOptions = field(default_factory=BlurayOptions)
    hwaccel: str = ""
    denoise: str = "off"
    deband: bool = False
    lut_path: str = ""
    quality_metric: str = ""
    adaptive_crf_target: float = 95.0


# --------------------------------------------------------------------------- #
# Preset / profile parsing
# --------------------------------------------------------------------------- #


def detect_family(args):
    a = (args or "").lower()
    if "x266" in a or "libvvenc" in a or "libx266" in a or "vvc" in a:
        return "x266"
    if "libsvtav1" in a or "libaom" in a or "av1" in a:
        return "av1"
    if "libvpx-vp9" in a or "vp9" in a:
        return "vp9"
    if "h265" in a or "x265" in a or "libx265" in a or "hevc" in a:
        return "x265"
    if "h264" in a or "x264" in a or "libx264" in a:
        return "x264"
    if "xvid" in a:
        return "xvid"
    if "mpeg2" in a:
        return "mpeg2"
    if "wmv" in a or "wmav2" in a or "vc1" in a:
        return "wmv"
    if "mpeg4" in a:
        return "mpeg4"
    if "prores" in a:
        return "prores"
    if "dnxhr" in a or "dnxhd" in a:
        return "dnxhd"
    if "ffv1" in a:
        return "ffv1"
    return "x264"


def pb_profile_parse(lines):
    out, seen = [], set()
    for line in lines:
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split(";")
        name = parts[0].strip()
        if not name or name in seen:
            continue
        args = parts[3].strip() if len(parts) > 3 and parts[3].strip() else (
            parts[1].strip() if len(parts) > 1 else "")
        out.append((name, args))
        seen.add(name)
    return out


# --------------------------------------------------------------------------- #
# HDR / family resolution
# --------------------------------------------------------------------------- #

HARD_HDR_MODES = (
    "HDR10 (BT.2020 / PQ)",
    "HLG (BT.2020 / HLG)",
    "HDR10+ (dynamic metadata)",
    "Dolby Vision (source RPU)",
)


def hdr_active(options: EncodeOptions, probe: ProbeInfo) -> bool:
    m = options.hdr_mode
    if m in HARD_HDR_MODES:
        return True
    if m == "Auto (match source)":
        return probe.source_hdr_info is not None
    return False


HDR_CAPABLE_FAMILIES = ("x265", "av1", "vp9")
HW_HDR_ACCELS = ("nvenc", "qsv", "vaapi")


def family_supports_hdr(family: str) -> bool:
    return family in HDR_CAPABLE_FAMILIES


def hw_supports_hdr(family: str, hw: Optional[str]) -> bool:
    """Return whether a hardware encoder can carry a 10-bit HDR stream."""
    if not hw or hw not in HW_HDR_ACCELS:
        return False
    return family in ("x265", "av1")


def effective_hw(options: EncodeOptions, probe: ProbeInfo) -> Optional[str]:
    hw = options.hw
    if not hw:
        return None
    if not hdr_active(options, probe):
        return hw
    if options.hdr_mode in ("HDR10+ (dynamic metadata)",
                            "Dolby Vision (source RPU)"):
        return None
    family = effective_family(options, probe)
    if not hw_supports_hdr(family, hw):
        return None
    enc = HW_ENCODERS.get((family, hw))
    if not enc or enc not in (options.available_encoders or set()):
        return None
    return hw


def effective_family(options: EncodeOptions, probe: ProbeInfo) -> str:
    family = options.preset.get("family", "x264")
    if family == "copy":
        return family
    if hdr_active(options, probe) and not family_supports_hdr(family):
        return "x265"
    return family


def default_quality_for_family(family: str) -> int:
    """Return a sensible default CRF/quality value for an encoder family."""
    return {
        "x264": 23, "x265": 28, "x266": 28, "av1": 30, "vp9": 31,
        "mpeg4": 5, "xvid": 5, "mpeg2": 5, "wmv": 5,
    }.get(family, 23)


def family_supports_quality(family):
    return family in ("x264", "x265", "x266", "vp9", "av1", "mpeg4", "xvid",
                      "mpeg2", "wmv")


def family_supports_bitrate(family):
    return family in ("x264", "x265", "x266", "vp9", "av1", "mpeg4", "xvid",
                      "mpeg2", "wmv")


def family_supports_two_pass(family: str, encoder: str = "") -> bool:
    if family in ("x264", "x265", "vp9"):
        return True
    if family == "av1":
        enc = (encoder or "").lower()
        # Only libaom-av1 has a real FFmpeg two-pass mode; SVT-AV1 and rav1e
        # do not, so they are degraded to a single pass.
        return "libaom" in enc
    return False


def _parse_rawargs(value) -> List[str]:
    if isinstance(value, str):
        try:
            return shlex.split(value, posix=os.name != "nt")
        except ValueError:
            return []
    if isinstance(value, (list, tuple)):
        return [str(item) for item in value]
    return []


def _rawargs_encoder(preset: Optional[dict]) -> str:
    preset = preset or {}
    args = _parse_rawargs(preset.get("rawargs"))
    for i, item in enumerate(args):
        if item in ("-c:v", "-vcodec") and i + 1 < len(args):
            return args[i + 1]
        if item.startswith("-c:v=") or item.startswith("-vcodec="):
            return item.split("=", 1)[1]
    return ""


def two_pass_supported(options: EncodeOptions, family: Optional[str] = None) -> bool:
    family = family or options.preset.get("family", "x264")
    encoder = (options.video_encoder or options.preset.get("encoder") or
               _rawargs_encoder(options.preset) or CODECS.get(family, ""))
    return family_supports_two_pass(family, encoder)


def encoder_option_catalog(family: str) -> Dict[str, str]:
    """Return a copy of the profile editor catalog for an encoder family."""
    return dict(ENCODER_OPTION_CATALOG.get(family, {}))


def _encoder_override_args(args: List[str], options: Dict[str, str]) -> List[str]:
    """Apply profile overrides once, replacing generated duplicate options."""
    out = list(args)
    for key, value in (options or {}).items():
        flag = str(key).strip()
        if not flag:
            continue
        if not flag.startswith("-"):
            flag = "-" + flag
        # Remove the previous flag and its value. FFmpeg options represented
        # as flags (empty/true) are also supported.
        cleaned = []
        i = 0
        while i < len(out):
            if out[i] == flag:
                i += 1
                if i < len(out) and (not out[i].startswith("-") or
                                     re.match(r"-\d", out[i])):
                    i += 1
                continue
            cleaned.append(out[i])
            i += 1
        out = cleaned
        value = "" if value is None else str(value).strip()
        out.append(flag)
        if value and value.lower() not in ("true", "yes"):
            out.append(value)
    return out


# --------------------------------------------------------------------------- #
# Filter chain
# --------------------------------------------------------------------------- #


def escape_filter_arg(path):
    """Escape a path for use inside an ffmpeg filter graph argument."""
    p = str(path or "").replace("\\", "/")
    for char in ("'", ":", ",", ";", "[", "]"):
        p = p.replace(char, "\\" + char)
    return p


def _dimension_factor(options: EncodeOptions) -> int:
    try:
        factor = int(getattr(options, "mod", 2) or 2)
    except (TypeError, ValueError):
        factor = 2
    if factor < 2:
        factor = 2
    if factor % 2:
        factor = 2
    return factor


def _round_dim(value: int, factor: int) -> int:
    value = int(value)
    if value <= 0:
        return max(2, factor)
    rounded = int(value / factor + 0.5) * factor
    return max(2, rounded)


def _round_offset(value: int) -> int:
    return max(0, int(value) // 2 * 2)


def _round_within(value: int, factor: int, maximum: int) -> int:
    """Round to the dimension factor while never exceeding maximum."""
    maximum = max(2, int(maximum))
    rounded = _round_dim(min(int(value), maximum), factor)
    while rounded > maximum and rounded > 2:
        rounded -= factor
        if rounded < 2:
            rounded = maximum - (maximum % 2)
            break
    if rounded < 2:
        rounded = 2
    return rounded


def _rotation_value(probe: ProbeInfo) -> int:
    try:
        return int(round(float(getattr(probe, "rotation", 0) or 0))) % 360
    except (TypeError, ValueError):
        return 0


def _rotation_filter(probe: ProbeInfo) -> Optional[str]:
    rotation = _rotation_value(probe)
    if rotation == 90:
        return "transpose=1"
    if rotation == 270:
        return "transpose=2"
    return None


def build_extra_filters(options: EncodeOptions) -> List[str]:
    """Return denoise/deband/lut3d filters in their fixed processing order."""
    filters: List[str] = []
    denoise = str(getattr(options, "denoise", "off") or "off").strip().lower()
    denoise_filter = DENOISE_FILTERS.get(denoise, "")
    if denoise_filter:
        filters.append(denoise_filter)
    if bool(getattr(options, "deband", False)):
        filters.append(DEBAND_FILTER)
    lut_path = str(getattr(options, "lut_path", "") or "").strip()
    if lut_path:
        filters.append(f"lut3d='{escape_filter_arg(lut_path)}'")
    return filters


def build_filter_args(options: EncodeOptions, probe: ProbeInfo) -> List[str]:
    if (options.avisynth.enabled and options.avisynth.filter_mode == "script") or \
            Path(options.inputfile).suffix.lower() == ".avs":
        return []
    rotation = _rotation_filter(probe)
    extra = build_extra_filters(options)
    if not options.resize and not options.deinterlace and not extra:
        return [rotation] if rotation else []
    vf = []
    if rotation:
        vf.append(rotation)
    if options.resize:
        factor = _dimension_factor(options)
        rotated = _rotation_value(probe) in (90, 270)
        src_w = probe.vheight if rotated else probe.vwidth
        src_h = probe.vwidth if rotated else probe.vheight
        l, r, t, b = (options.crop_l, options.crop_r,
                      options.crop_t, options.crop_b)
        l = _round_offset(l)
        t = _round_offset(t)
        cw = _round_within(max(2, src_w - l - (r or 0)), factor, src_w - l)
        ch = _round_within(max(2, src_h - t - (b or 0)), factor, src_h - t)
        if l or r or t or b:
            vf.append(f"crop={cw}:{ch}:{l}:{t}")
        w, h = options.width, options.height
        if w and h:
            rw = _round_dim(w, factor)
            rh = _round_dim(h, factor)
            if rw != src_w or rh != src_h:
                vf.append(f"scale={rw}:{rh}:flags=lanczos")
    if options.deinterlace:
        vf.append("bwdif=mode=send_frame:parity=auto:deint=interlaced")
    vf.extend(extra)
    return vf


def _avs_quote(path: str) -> str:
    """Quote a Windows/POSIX path for an AviSynth string literal."""
    return (path or "").replace("\\", "\\\\").replace('"', '\\"')


def _avisynth_filter_lines(options: EncodeOptions, probe: ProbeInfo) -> List[str]:
    """Translate the safe GUI resize/deinterlace controls to AviSynth calls."""
    if not options.resize and not options.deinterlace:
        return []
    lines = []
    factor = _dimension_factor(options)
    l, r, t, b = (options.crop_l, options.crop_r,
                  options.crop_t, options.crop_b)
    l = _round_offset(l)
    t = _round_offset(t)
    if options.resize and (l or r or t or b):
        cw = _round_within(max(2, probe.vwidth - l - (r or 0)), factor,
                           probe.vwidth - l)
        ch = _round_within(max(2, probe.vheight - t - (b or 0)), factor,
                           probe.vheight - t)
        lines.append(f"src = src.Crop({l}, {t}, {cw}, {ch})")
    if options.resize and options.width and options.height:
        rw = _round_dim(options.width, factor)
        rh = _round_dim(options.height, factor)
        if rw != probe.vwidth or rh != probe.vheight:
            lines.append(f"src = src.Spline36Resize({rw}, {rh})")
    if options.deinterlace:
        lines.append('src = src.QTGMC(preset="Fast")')
    return lines


def build_avisynth_script(options: EncodeOptions, probe: ProbeInfo) -> str:
    """Return a complete or templated AviSynth+ script for this encode."""
    av = options.avisynth
    template = av.script_text.strip()
    if not template:
        template = (
            '# AutoFFmpegGui AviSynth+ script\n'
            '# Edit this script to add any AviSynth filter or plugin.\n'
            '{{PLUGIN_LOADS}}\n'
            'src = {{SOURCE_FILTER}}("{{INPUT}}")\n'
            '{{VIDEO_FILTERS}}\n'
            'src\n')
    loads = "\n".join(
        f'LoadPlugin("{_avs_quote(p)}")' for p in av.plugin_paths if p)
    filters = ("\n".join(_avisynth_filter_lines(options, probe))
               if av.filter_mode in ("script", "both") else "")
    return (template.replace("{{PLUGIN_LOADS}}", loads)
            .replace("{{SOURCE_FILTER}}", av.source_filter or "FFVideoSource")
            .replace("{{INPUT}}", _avs_quote(source_path(options)))
            .replace("{{VIDEO_FILTERS}}", filters))


def avisynth_active(options: EncodeOptions) -> bool:
    return bool(options.avisynth.enabled or
                Path(options.inputfile).suffix.lower() == ".avs")


def build_input_plan(options: EncodeOptions, probe: ProbeInfo) -> InputPlan:
    """Materialize an AviSynth script and describe FFmpeg stream indices."""
    input_path = source_path(options)
    source_opts = ({0: bluray_input_options(options.bluray)}
                   if options.bluray.enabled else {})
    if not avisynth_active(options):
        return InputPlan(inputs=[input_path], input_options=source_opts)

    av = options.avisynth
    script_path = av.script_path.strip()
    if not script_path and Path(options.inputfile).suffix.lower() == ".avs":
        script_path = options.inputfile
    if script_path:
        if script_path != options.inputfile and \
                Path(options.inputfile).suffix.lower() != ".avs":
            # A script selected for a normal media file usually exposes video
            # only. Keep the original input for audio and subtitles.
            return InputPlan(inputs=[input_path, script_path],
                             video_index=1, audio_index=0, subtitle_index=0,
                             input_options=source_opts)
        # A standalone script is the only reliable source for both streams.
        return InputPlan(inputs=[script_path], video_index=0, audio_index=0,
                         subtitle_index=0)

    script = build_avisynth_script(options, probe)
    script_path = ""
    try:
        if options.outputfile:
            script_path = os.path.join(
                generated_files_dir(options, create=True),
                Path(options.outputfile).stem + ".avs")
        else:
            script_path = os.path.join(
                generated_files_dir(options, create=True),
                Path(options.inputfile).stem + ".autoffmpeg.avs")
        Path(script_path).write_text(script, encoding="utf-8")
    except OSError as exc:
        raise RuntimeError(
            f"Cannot write AviSynth script '{script_path}': {exc}") from exc
    return InputPlan(inputs=[input_path, script_path], video_index=1,
                     audio_index=0, subtitle_index=0,
                     generated_script=script_path, input_options=source_opts)


def input_args(plan: InputPlan,
               trim_options: Optional[List[str]] = None) -> List[str]:
    args = []
    trim_options = list(trim_options or [])
    for index, path in enumerate(plan.inputs):
        args += list(plan.input_options.get(index, []))
        args += trim_options
        if Path(path).suffix.lower() == ".avs":
            args += ["-f", "avisynth"]
        args += ["-i", path]
    return args


def original_stream_plan(plan: InputPlan) -> InputPlan:
    """Return the source-only plan used for audio and subtitle jobs.

    A generated or explicit AviSynth script is a video input. Opening it for
    an audio/subtitle-only job is unnecessary and can make those jobs fail
    when the AviSynth runtime or one of its plugins is unavailable.
    """
    if len(plan.inputs) <= 1:
        return plan
    source_index = plan.audio_index
    if source_index >= len(plan.inputs):
        source_index = 0
    return InputPlan(
        inputs=[plan.inputs[source_index]],
        video_index=0,
        audio_index=0,
        subtitle_index=0,
        input_options={0: list(plan.input_options.get(source_index, []))},
    )


def stream_ref(plan: InputPlan, kind: str, index: str = "0") -> str:
    source = {"v": plan.video_index, "a": plan.audio_index,
              "s": plan.subtitle_index}[kind]
    return f"{source}:{kind}:{index}"


def build_burn_filter(options: EncodeOptions, probe: ProbeInfo,
                      input_plan: Optional[InputPlan] = None,
                      source: Optional[str] = None):
    """Return a subtitles filter argument for text-subtitle burn-in, or None."""
    burned = [s for s in options.subs
              if s.enabled and s.burn and s.input_index < len(probe.subtitle_tracks)]
    if not burned:
        return None
    if source is None:
        if input_plan is not None and input_plan.inputs:
            idx = input_plan.subtitle_index
            source = (input_plan.inputs[idx]
                      if 0 <= idx < len(input_plan.inputs)
                      else input_plan.inputs[0])
        else:
            source = source_path(options)
    filters = []
    for sub in burned:
        track = probe.subtitle_tracks[sub.input_index] or {}
        codec = (track.get("codec_name") or "").lower()
        if codec in BITMAP_SUB_CODECS:
            continue
        filters.append(
            f"subtitles=filename='{escape_filter_arg(source)}'"
            f":si={sub.input_index}")
    if not filters:
        return None
    return ",".join(filters)


# --------------------------------------------------------------------------- #
# Video arguments
# --------------------------------------------------------------------------- #


def _resolve_encoder(options: EncodeOptions, family: str,
                     preset: Optional[dict] = None) -> str:
    preset = preset if preset is not None else options.preset
    return (options.video_encoder or preset.get("encoder") or
            _rawargs_encoder(preset) or CODECS.get(family, "libx264"))


def _add_default_preset(args: List[str], family: str, encoder: str,
                        preset: dict) -> None:
    if "-preset" in args:
        return
    if family in ("x264", "x265", "x266"):
        args += ["-preset", preset.get("xpreset", "medium")]
    elif family == "av1":
        enc = (encoder or "").lower()
        if "svtav1" in enc or enc == "libsvtav1":
            args += ["-preset", "8"]


def _hw_override_options(options: EncodeOptions, hw: str) -> Dict[str, str]:
    """Filter encoder overrides that make no sense for a hardware encoder."""
    out = {}
    for key, value in (options.encoder_options or {}).items():
        flag = str(key).strip().lstrip("-")
        if hw in ("vaapi", "videotoolbox") and flag in (
                "preset", "tune", "x264-params", "x265-params", "crf",
                "qp", "aq-mode", "psy-rd", "deblock", "ref", "bframes"):
            continue
        out[key] = value
    return out


def build_video_args(options: EncodeOptions, probe: ProbeInfo, passno: int = 0,
                     log: Callable[[str], None] = lambda m: None) -> List[str]:
    preset = options.preset
    family = effective_family(options, probe)
    mode = options.mode
    hw = effective_hw(options, probe)
    quality = options.quality
    bitrate = options.bitrate

    def finish(args):
        return _encoder_override_args(args, options.encoder_options)

    if mode == "Copy video" or mode == "Remux (copy all)" or family == "copy":
        return finish(["-c:v", "copy"])

    if hw:
        enc = HW_ENCODERS.get((family, hw))
        if enc and enc in (options.available_encoders or set()):
            args = ["-c:v", enc]
            if mode == "Quality (CRF)":
                if hw == "nvenc":
                    args += ["-preset", "p5", "-rc", "vbr",
                             "-cq", str(quality), "-b:v", "0"]
                elif hw == "qsv":
                    args += ["-preset", "slower",
                             "-global_quality", str(quality),
                             "-look_ahead", "1"]
                elif hw == "vaapi":
                    args += ["-rc_mode", "ICQ",
                             "-global_quality", str(quality)]
                elif hw == "amf":
                    args += ["-rc", "vbr", "-cq", str(quality)]
                elif hw == "videotoolbox":
                    args += ["-q:v", str(quality)]
                else:
                    args += [HW_QUALITY_OPT[hw], str(quality)]
            else:
                if hw == "nvenc":
                    args += ["-preset", "p5", "-rc", "vbr",
                             "-b:v", f"{bitrate}k"]
                elif hw == "qsv":
                    args += ["-preset", "slower", "-b:v", f"{bitrate}k"]
                elif hw == "vaapi":
                    # -b:v selects VBR by default for VAAPI encoders.
                    args += ["-b:v", f"{bitrate}k"]
                elif hw == "amf":
                    args += ["-rc", "vbr", "-b:v", f"{bitrate}k"]
                else:
                    args += ["-b:v", f"{bitrate}k"]
            if options.mode == "2-pass bitrate":
                if hw == "nvenc":
                    args += ["-multipass", "2pass-full"]
                else:
                    log(f"[info] {hw} hardware encoding has no true 2-pass "
                        "mode; using single-pass multipass/QVBR settings")
            return _encoder_override_args(args,
                                          _hw_override_options(options, hw))
        if enc:
            log(f"[info] {enc} not available: falling back to software "
                f"{CODECS.get(family, 'encoder')}")

    preset_family = preset.get("family", "x264")
    forced = preset_family in CODECS and family != preset_family
    if "rawargs" in preset and not forced:
        args = _parse_rawargs(preset["rawargs"])
        encoder = _resolve_encoder(options, family, preset)
        if mode == "Quality (CRF)" and family_supports_quality(family):
            if family in ("x264", "x265", "vp9", "av1"):
                if "-crf" not in args:
                    args += ["-crf", str(quality)]
                if family == "vp9" and "-b:v" not in args:
                    args += ["-b:v", "0"]
            elif family == "x266" and "-qp" not in args:
                args += ["-qp", str(quality)]
            elif family in ("mpeg4", "xvid", "mpeg2", "wmv") and \
                    "-qscale:v" not in args:
                args += ["-qscale:v", str(quality)]
        elif mode in ("1-pass bitrate", "2-pass bitrate") and \
                family_supports_bitrate(family):
            if ("-b:v" not in args and "-crf" not in args and
                    "-qscale:v" not in args):
                args += ["-b:v", f"{bitrate}k"]
            if mode == "2-pass bitrate":
                if two_pass_supported(options, family):
                    if "-pass" not in args:
                        args += ["-pass", str(passno)]
                else:
                    log(f"[info] {family} encoder '{encoder}' does not "
                        "support 2-pass; using 1-pass bitrate")
        _add_default_preset(args, family, encoder, preset)
        return finish(args)

    encoder = _resolve_encoder(options, family, preset)
    if mode == "Quality (CRF)":
        if family in ("x264", "x265"):
            args = ["-c:v", encoder,
                    "-preset", preset.get("xpreset", "medium"),
                    "-crf", str(quality)]
        elif family == "x266":
            args = ["-c:v", encoder,
                    "-preset", preset.get("xpreset", "medium"),
                    "-qp", str(quality)]
        elif family == "av1":
            args = ["-c:v", encoder]
            _add_default_preset(args, family, encoder, preset)
            args += ["-crf", str(quality)]
        elif family == "vp9":
            # libvpx-vp9 needs an explicit zero bitrate to enable CRF mode.
            args = ["-c:v", encoder, "-crf", str(quality), "-b:v", "0"]
        else:
            args = ["-c:v", CODECS[family], "-qscale:v", str(quality)]
        return finish(args)

    if mode in ("1-pass bitrate", "2-pass bitrate"):
        args = ["-c:v", encoder]
        if family in ("x264", "x265", "x266"):
            args += ["-preset", preset.get("xpreset", "medium")]
        elif family == "av1":
            _add_default_preset(args, family, encoder, preset)
        args += ["-b:v", f"{bitrate}k"]
        if family in ("x264", "x265", "x266", "av1", "vp9"):
            maxr = int(bitrate * 1.25)
            args += ["-maxrate", f"{maxr}k", "-bufsize", f"{maxr * 2}k"]
        if mode == "2-pass bitrate":
            if two_pass_supported(options, family):
                args += ["-pass", str(passno)]
            else:
                log(f"[info] {family} encoder '{encoder}' does not support "
                    "2-pass; using 1-pass bitrate")
        return finish(args)
    return finish(["-c:v", "copy"])


def _split_x265_params(value: str) -> List[str]:
    """Split an x265 parameter string on unescaped colons."""
    parts, current, escaped = [], [], False
    for char in str(value or ""):
        if escaped:
            current.append(char)
            escaped = False
        elif char == "\\":
            current.append(char)
            escaped = True
        elif char == ":":
            parts.append("".join(current))
            current = []
        else:
            current.append(char)
    if current or parts:
        parts.append("".join(current))
    return [part for part in parts if part]


def _external_param_args(value: str) -> List[str]:
    """Translate an FFmpeg x264/x265 parameter list to CLI options."""
    args = []
    for item in _split_x265_params(value):
        if not item:
            continue
        key, separator, parameter = item.partition("=")
        args.append("--" + key.lstrip("-"))
        if separator:
            parameter = parameter.strip()
            if len(parameter) >= 2 and parameter[0] == parameter[-1] and \
                    parameter[0] in ("'", '"'):
                parameter = parameter[1:-1]
            args.append(parameter)
    return args


def build_external_video_args(options: EncodeOptions, probe: ProbeInfo,
                              encoder: str,
                              passno: int = 0,
                              log: Callable[[str], None] = lambda m: None):
    """Adapt the selected FFmpeg profile to the x264/x265 CLI syntax."""
    family = effective_family(options, probe)
    if family not in ("x264", "x265"):
        log(f"[info] profile family '{family}' cannot be adapted to external "
            f"{encoder}; using FFmpeg for this job")
        return None
    if family != encoder:
        log(f"[info] adapting {family} profile to explicitly selected "
            f"external {encoder}")

    ff_args = build_video_args(options, probe, passno=passno, log=log)
    translated = []
    mapping = {
        "-preset": "--preset", "-tune": "--tune", "-crf": "--crf",
        "-qp": "--qp", "-b:v": "--bitrate", "-maxrate": "--vbv-maxrate",
        "-bufsize": "--vbv-bufsize", "-profile:v": "--profile",
        "-level": "--level-idc", "-level:v": "--level-idc",
        "-pass": "--pass", "-threads": "--pools",
    }
    allowed = set(ENCODER_OPTION_CATALOG.get(encoder, {}))
    for key in ("preset", "tune", "crf", "qp", "b:v", "maxrate", "bufsize",
                "profile:v", "level", "pass"):
        allowed.add(key)
    i = 0
    while i < len(ff_args):
        option = ff_args[i]
        value = ff_args[i + 1] if i + 1 < len(ff_args) else None
        if option in ("-c:v", "-pix_fmt", "-tag:v", "-movflags", "-vf",
                      "-map", "-r", "-frames:v"):
            i += 2 if value is not None else 1
            continue
        if option in ("-x264-params", "-x265-params"):
            if value is None:
                return None
            source_encoder = option[1:5]
            if source_encoder == encoder:
                translated += _external_param_args(value)
            else:
                log(f"[info] skipping {option} while adapting the profile "
                    f"to {encoder}")
            i += 2
            continue
        if option in mapping:
            if value is None:
                return None
            translated += [mapping[option], str(value).removesuffix("k")]
            i += 2
            continue
        if option.startswith("-") and value is not None:
            flag = option.lstrip("-")
            if flag in allowed:
                translated += ["--" + flag, str(value)]
            else:
                log(f"[info] ignoring FFmpeg option {option} for external "
                    f"{encoder}")
            i += 2
            continue
        if option.startswith("-") and value is None:
            i += 1
            continue
        return None
    if options.mode == "2-pass bitrate" and not any(
            item == "--pass" for item in translated):
        translated += ["--pass", str(passno)]
    return translated


# --------------------------------------------------------------------------- #
# Audio arguments
# --------------------------------------------------------------------------- #

AUDIO_ENCODER = {"AAC": "aac", "MP3": "libmp3lame", "FLAC": "flac",
                 "OGG (Vorbis)": "libvorbis", "AC-3": "ac3", "Copy": "copy",
                 "Opus": "libopus", "OGG (Opus)": "libopus",
                 "E-AC-3": "eac3", "DTS": "dca", "MP2": "mp2"}
EXTERNAL_AUDIO_ENCODERS = {"lame": ("MP3", ".mp3"),
                           "faac": ("AAC", ".aac"),
                           "oggenc": ("OGG (Vorbis)", ".ogg")}


def _external_audio_args(row: AudioSelection, output: str) -> List[str]:
    """Build an argv-only command for LAME, FAAC or oggenc."""
    tool = row.encoder.lower()
    opts = row.encoder_options or {}
    raw = opts.get("__raw__", "")
    if raw:
        try:
            extra = shlex.split(raw, posix=os.name != "nt")
        except ValueError:
            extra = []
    else:
        extra = []
    bitrate = str(row.bitrate)
    if tool == "lame":
        return ["lame", "-b", bitrate] + extra + ["-", output]
    if tool == "faac":
        return ["faac", "-b", bitrate, "-o", output] + extra + ["-"]
    if tool == "oggenc":
        return ["oggenc", "-b", bitrate, "-o", output] + extra + ["-"]
    return []


def _source_channels(probe: ProbeInfo, input_index: int) -> int:
    try:
        track = probe.audio_tracks[input_index]
        return int(track.get("channels", 0) or 0)
    except (IndexError, TypeError, ValueError, AttributeError):
        return 0


def stereo_downmix_filter(source_channels: int) -> Optional[str]:
    """Return a deterministic pan filter for >2 channel stereo downmix."""
    try:
        channels = int(source_channels or 0)
    except (TypeError, ValueError):
        return None
    if channels <= 2:
        return None
    if channels >= 6:
        return ("pan=stereo|c0=0.5*c0+0.5*c2+0.5*c4"
                "|c1=0.5*c1+0.5*c2+0.5*c5")
    return "pan=stereo|c0=0.5*c0+0.5*c2|c1=0.5*c1+0.5*c2"


def _audio_pan_filter(row: AudioSelection, probe: ProbeInfo) -> Optional[str]:
    if (row.codec or "") == "Copy":
        return None
    if str(row.channels) != "2":
        return None
    return stereo_downmix_filter(_source_channels(probe, row.input_index))


def _external_audio_downmix(row: AudioSelection, probe: ProbeInfo) -> Optional[str]:
    if str(row.channels) != "2":
        return None
    return stereo_downmix_filter(_source_channels(probe, row.input_index))


def build_external_audio_jobs(options: EncodeOptions, probe: ProbeInfo,
                              input_plan: InputPlan, binaries=None,
                              output_dir: Optional[str] = None,
                              cleanup_outputs: bool = False):
    """Build external audio encoder jobs and return ``(jobs, files)``.

    ``files`` contains ``(output_audio_index, path)`` entries for the final
    mux. WAV is streamed through an argv-only subprocess pipeline, avoiding
    temporary PCM files and shell quoting problems.
    """
    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    selected = [r for r in options.audio if r.enabled]
    base_dir = output_dir
    stem = Path(options.outputfile or options.inputfile).stem
    jobs = []
    files = []
    source_plan = original_stream_plan(input_plan)
    duration = effective_duration(probe, options)
    for output_index, row in enumerate(selected):
        tool = (row.encoder or "ffmpeg").lower()
        if tool == "ffmpeg":
            continue
        fmt_ext = EXTERNAL_AUDIO_ENCODERS.get(tool)
        if not fmt_ext:
            continue
        if not base_dir:
            base_dir = generated_files_dir(options, create=True)
        codec, ext = fmt_ext
        out = os.path.join(base_dir, f"{stem}.autoffmpeg_audio{output_index}{ext}")
        external = _external_audio_args(row, out)
        if not external:
            continue
        tool_path = options.audio_tools.get(row.encoder,
                                            options.audio_tools.get(tool, tool))
        external[0] = tool_path
        extract = ([ffmpeg, "-nostdin", "-hide_banner", "-y"] +
                   input_args(source_plan, trim_input_args(options)))
        extract += ["-map", f"{source_plan.audio_index}:a:{row.input_index}",
                    "-vn", "-sn"]
        pan = _external_audio_downmix(row, probe)
        if pan:
            extract += ["-af", pan]
        if row.channels in ("1", "2", "6", "8"):
            extract += ["-ac", row.channels]
        elif tool == "lame" and row.input_index < len(probe.audio_tracks):
            source_channels = _source_channels(probe, row.input_index)
            if source_channels > 2:
                extract += ["-ac", "2"]
        if row.sampling != "auto":
            extract += ["-ar", row.sampling]
        extract += ["-f", "wav", "-"]
        jobs.append(EncodeJob(
            f"Audio {output_index} -> {Path(out).name} ({row.encoder})",
            external, duration, is_video=False,
            pipeline=[extract, external],
            cleanup=[out] if cleanup_outputs else []))
        files.append((output_index, out))
    return jobs, files


def compute_loudnorm(raw: str) -> dict:
    """Parse loudnorm JSON measurement and return measured values.

    The returned I/TP values are the *initial* measured values.  Applying
    ``target_offset`` is the job of the loudnorm filter itself; adding it
    here would make two-pass normalisation over-compensate.
    """
    if not isinstance(raw, str) or not raw:
        return {}
    blocks = re.findall(r"\{[^{}]*\}", raw, re.S)
    if not blocks:
        return {}
    try:
        data = json.loads(blocks[-1])
    except (ValueError, TypeError, json.JSONDecodeError):
        return {}
    if not isinstance(data, dict):
        return {}
    try:
        input_i = float(data["input_i"])
        input_tp = float(data["input_tp"])
        input_lra = float(data["input_lra"])
        input_thresh = float(data["input_thresh"])
        target_offset = float(data.get("target_offset", 0.0))
    except (KeyError, ValueError, TypeError):
        return {}
    values = (input_i, input_tp, input_lra, input_thresh, target_offset)
    if not all(math.isfinite(v) for v in values):
        return {}
    return {
        "I": f"{input_i:.2f}",
        "TP": f"{input_tp:.2f}",
        "LRA": f"{input_lra:.2f}",
        "TH": f"{input_thresh:.2f}",
        "OFF": f"{target_offset:.2f}",
    }


_UNRESOLVED_PARAM_RE = re.compile(
    r":(?:measured_I|measured_TP|measured_LRA|measured_thresh|offset|"
    r"measured_i|measured_tp|measured_lra|measured_thresh)=[^:,\[\]'\"]*"
    r"__LN_[A-Z]+_\d+__")


def strip_unresolved_loudnorm(cmd):
    """Remove measured/offset loudnorm parameters whose tokens are unresolved.

    Safe to call on any command list: only filter arguments containing
    ``__LN_`` placeholders are modified.  The result is a valid single-pass
    loudnorm filter rather than one with literal placeholders or bogus zeros.
    """
    if not isinstance(cmd, list):
        return cmd
    out = []
    for part in cmd:
        if isinstance(part, str) and "__LN_" in part:
            part = _UNRESOLVED_PARAM_RE.sub("", part)
            if "__LN_" in part:
                # Remove any other parameter carrying an unresolved token.
                part = re.sub(
                    r":(?:measured_I|measured_TP|measured_LRA|"
                    r"measured_thresh|offset)=[^:,\[\]'\"]*__LN_"
                    r"[A-Z]+_\d+__", "", part)
        out.append(part)
    return out


def _fmt_param(value, default) -> str:
    try:
        val = float(value if value is not None else default)
    except (TypeError, ValueError):
        val = float(default)
    if not math.isfinite(val):
        val = float(default)
    return f"{val:g}"


def loudnorm_base_filter(options: EncodeOptions) -> str:
    """Return the configurable loudnorm target filter fragment."""
    target_i = _fmt_param(getattr(options, "loudnorm_i", -16.0), -16.0)
    target_tp = _fmt_param(getattr(options, "loudnorm_tp", -1.5), -1.5)
    target_lra = _fmt_param(getattr(options, "loudnorm_lra", 11.0), 11.0)
    return f"loudnorm=I={target_i}:TP={target_tp}:LRA={target_lra}"


def _loudnorm_measure_filter(options: EncodeOptions) -> str:
    return ("aresample=48000," + loudnorm_base_filter(options) +
            ":print_format=json")


def _loudnorm_encode_filter(options: EncodeOptions, output_index: int,
                            pan: Optional[str] = None) -> str:
    tokens = {
        f"__LN_I_{output_index}__": "I",
        f"__LN_TP_{output_index}__": "TP",
        f"__LN_LRA_{output_index}__": "LRA",
        f"__LN_TH_{output_index}__": "TH",
        f"__LN_OFF_{output_index}__": "OFF",
    }
    filt = (loudnorm_base_filter(options) +
            f":measured_I=__LN_I_{output_index}__"
            f":measured_TP=__LN_TP_{output_index}__"
            f":measured_LRA=__LN_LRA_{output_index}__"
            f":measured_thresh=__LN_TH_{output_index}__"
            f":offset=__LN_OFF_{output_index}__"
            ":linear=true:print_format=summary")
    if pan:
        filt = pan + "," + filt
    return "aresample=48000," + filt


def _build_measure(options: EncodeOptions, probe: ProbeInfo, binaries,
                   source_plan: InputPlan, row: AudioSelection,
                   output_index: int, pan: Optional[str] = None) -> Measure:
    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    tokens = {
        f"__LN_I_{output_index}__": "I",
        f"__LN_TP_{output_index}__": "TP",
        f"__LN_LRA_{output_index}__": "LRA",
        f"__LN_TH_{output_index}__": "TH",
        f"__LN_OFF_{output_index}__": "OFF",
    }
    measure_filter = _loudnorm_measure_filter(options)
    if pan:
        measure_filter = pan + "," + measure_filter
    cmd = ([ffmpeg, "-nostdin", "-hide_banner"] +
           input_args(source_plan, trim_input_args(options)) + [
               "-map", f"{source_plan.audio_index}:a:{row.input_index}",
               "-vn", "-sn",
               "-af", measure_filter,
               "-f", "null", "-"])
    # Build a clean single-pass fallback command (without empty args).
    fallback = ([ffmpeg, "-nostdin", "-hide_banner"] +
                input_args(source_plan, trim_input_args(options)) + [
                    "-map", f"{source_plan.audio_index}:a:{row.input_index}",
                    "-vn", "-sn"])
    if pan:
        fallback += ["-af", pan]
    fallback += ["-f", "null", "-"]
    return Measure(cmd=cmd, tokens=tokens, fallback_cmd=fallback)


def build_audio_plan(options: EncodeOptions, probe: ProbeInfo,
                     binaries=None, input_plan: Optional[InputPlan] = None,
                     external_files=None, log: Callable[[str], None] = lambda m: None) -> (
                         List[str], List[str], List[Measure], List[str]):
    """Return (codec_args, filter_complex, measures, audio_maps).

    Audio filters (volume / loudnorm) are emitted through ``-filter_complex``
    with explicit ``[0:a:N]`` input labels instead of ``-af:a:N``, because the
    ``-af`` stream specifier does not index audio streams reliably when a video
    stream is present and would otherwise apply filters to ``copy`` tracks.
    """
    codec_args: List[str] = []
    filter_complex: List[str] = []
    measures: List[Measure] = []
    audio_maps: List[str] = []
    plan = input_plan or InputPlan(inputs=[options.inputfile])
    source_plan = original_stream_plan(plan)
    if options.batch:
        return (["-c:a", "copy"], [], [],
                ["-map", f"{plan.audio_index}:a?"])
    selected = [r for r in options.audio if r.enabled]
    if not selected:
        return (["-an"], [], [], [])

    external_by_output = {
        output_index: path for output_index, path in (external_files or [])}
    external_position = {
        output_index: position
        for position, (output_index, _path) in enumerate(external_files or [])}

    for output_index, row in enumerate(selected):
        codec = row.codec
        if (row.encoder or "ffmpeg").lower() != "ffmpeg":
            # External encoders are materialized by build_external_audio_jobs
            # and muxed as a copied pre-encoded input.
            if output_index in external_by_output:
                source_index = len(plan.inputs) + external_position[output_index]
                audio_maps += ["-map", f"{source_index}:a:0"]
                codec_args += [f"-c:a:{output_index}", "copy"]
            continue
        if codec not in AUDIO_ENCODER:
            log(f"[warning] audio {output_index}: unsupported codec "
                f"'{codec}'; skipping track")
            continue
        is_copy = codec == "Copy"
        label = f"a{output_index}"

        parts = []
        pan = _audio_pan_filter(row, probe)
        if pan:
            parts.append(pan)
        if not is_copy:
            if options.gain:
                parts.append(f"volume={options.gain}dB")
            elif options.normalize:
                parts.append(_loudnorm_encode_filter(
                    options, output_index, pan=None))
                measures.append(_build_measure(
                    options, probe, binaries, source_plan, row,
                    output_index, pan=pan))
        af = ",".join(parts) if parts else None

        if af:
            filter_complex.append(
                f"[{plan.audio_index}:a:{row.input_index}]{af}[{label}]")
            audio_maps += ["-map", f"[{label}]"]
        else:
            audio_maps += ["-map", f"{plan.audio_index}:a:{row.input_index}"]

        codec_args += [f"-c:a:{output_index}", AUDIO_ENCODER[codec]]
        if codec not in ("Copy", "FLAC"):
            codec_args += [f"-b:a:{output_index}", f"{row.bitrate}k"]
        if not is_copy:
            if row.channels in ("1", "2", "6", "8"):
                codec_args += [f"-ac:a:{output_index}", row.channels]
            if row.sampling != "auto":
                codec_args += [f"-ar:a:{output_index}", row.sampling]

    return codec_args, filter_complex, measures, audio_maps


def selection_language(row, source: Optional[dict]) -> Optional[str]:
    """Return a user override, falling back to the source stream tag."""
    override = str(getattr(row, "language", "") or "").strip().lower()
    return override or stream_language(source)


def build_language_metadata(options: EncodeOptions, probe: ProbeInfo) -> List[str]:
    """Tag encoded output audio and subtitle streams with source languages."""
    args: List[str] = []
    selected_audio = [row for row in options.audio if row.enabled]
    for output_index, row in enumerate(selected_audio):
        source = (probe.audio_tracks[row.input_index]
                  if row.input_index < len(probe.audio_tracks) else {})
        language = selection_language(row, source)
        if language:
            args += [f"-metadata:s:a:{output_index}",
                     f"language={language}"]

    selected_subs = [row for row in options.subs
                     if row.enabled and not row.burn]
    for output_index, row in enumerate(selected_subs):
        source = (probe.subtitle_tracks[row.input_index]
                  if row.input_index < len(probe.subtitle_tracks) else {})
        language = selection_language(row, source)
        if language:
            args += [f"-metadata:s:s:{output_index}",
                     f"language={language}"]
    return args


# --------------------------------------------------------------------------- #
# Stream mapping
# --------------------------------------------------------------------------- #


def build_stream_args(options: EncodeOptions, probe: ProbeInfo,
                      out_is_mp4: bool,
                      input_plan: Optional[InputPlan] = None) -> (
                          List[str], List[str], List[str]):
    """Return (video_maps, sub_maps, sub_args).

    Audio mapping is handled by build_audio_plan so that filtered audio tracks
    can be routed through -filter_complex.
    """
    video_maps = []
    sub_maps = []
    sub_args = []
    plan = input_plan or InputPlan(inputs=[options.inputfile])
    if options.batch:
        # In batch mode map video even if the probe did not report one yet
        # (streams may arrive from a script/playlist) and use :V to exclude
        # attached cover-art pictures.
        video_maps += ["-map", f"{plan.video_index}:V:0"]
        sub_maps += ["-map", f"{plan.subtitle_index}:s?"]
        sub_args += ["-c:s", "copy"]
        return video_maps, sub_maps, sub_args
    if probe.has_video:
        video_maps += ["-map", f"{plan.video_index}:V:0"]

    burned = {s.input_index for s in options.subs if s.enabled and s.burn}
    selected_subs = [s for s in options.subs if s.enabled and s.input_index not in burned]
    if selected_subs:
        scodec = "mov_text" if out_is_mp4 else "copy"
        for output_index, row in enumerate(selected_subs):
            sub_maps += ["-map", f"{plan.subtitle_index}:s:{row.input_index}"]
            sub_args += [f"-c:s:{output_index}", scodec]
    elif not burned:
        sub_args += ["-sn"]
    return video_maps, sub_maps, sub_args


# --------------------------------------------------------------------------- #
# HDR parts
# --------------------------------------------------------------------------- #


def _normalize_color_range(value: str, zscale: bool = False) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    if text in ("tv", "limited", "mpeg"):
        return "limited" if zscale else "tv"
    if text in ("pc", "full", "jpeg"):
        return "full" if zscale else "pc"
    return text


def _hdr_pix_fmt(probe: ProbeInfo) -> str:
    pf = str(getattr(probe, "pix_fmt", "") or "").lower()
    if "444" in pf or pf.startswith("gbr"):
        return "yuv444p10le"
    if "422" in pf:
        return "yuv422p10le"
    return "yuv420p10le"


def _color_metadata_opts(probe: ProbeInfo, prim: str = "", trc: str = "",
                         space: str = "", include_chroma: bool = True) -> List[str]:
    opts: List[str] = []
    if prim:
        opts += ["-color_primaries", prim]
    if trc:
        opts += ["-color_trc", trc]
    if space:
        opts += ["-colorspace", space]
    rng = _normalize_color_range(getattr(probe, "color_range", ""))
    if rng:
        opts += ["-color_range", rng]
    chroma = str(getattr(probe, "chroma_location", "") or "").strip()
    if include_chroma and chroma:
        opts += ["-chroma_sample_location", chroma]
    return opts


def sdr_color_opts(probe: ProbeInfo) -> List[str]:
    """Return SDR color tags from explicit probe metadata when present."""
    prim = str(getattr(probe, "color_primaries", "") or "").strip()
    trc = str(getattr(probe, "color_trc", "") or "").strip()
    space = str(getattr(probe, "colorspace", "") or "").strip()
    opts = _color_metadata_opts(probe, prim, trc, space)
    return opts


def escape_x265_path(path: str) -> str:
    """Escape a filesystem path for use inside x265's colon-separated params."""
    p = str(path or "").replace("\\", "/")
    # A colon separates x265 parameters, so it must be escaped.  This is also
    # what protects Windows drive letters (C:/...) passed in the params.
    p = p.replace(":", "\\:")
    return p


def _tree_x265_metrics(options: EncodeOptions, probe: ProbeInfo):
    md = (getattr(probe, "master_display", "") or "").strip() or \
        (options.masterdisplay or "").strip() or DEFAULT_MASTER
    cl = (getattr(probe, "max_cll", "") or "").strip() or \
        (options.maxcll or "").strip() or DEFAULT_CL
    fall = (getattr(probe, "max_fall", "") or "").strip()
    if fall:
        if "," in str(cl):
            first = str(cl).split(",", 1)[0].strip()
            cl = f"{first},{fall}"
        else:
            cl = f"{cl},{fall}"
    return md, cl


def _x265_hdr_params(options: EncodeOptions, probe: ProbeInfo, prim: str,
                     trc: str, space: str,
                     dovi_x265_params: Optional[List[str]] = None,
                     extra_params: Optional[List[str]] = None) -> str:
    md, cl = _tree_x265_metrics(options, probe)
    params = [
        f"colorprim={prim}",
        f"transfer={trc}",
        f"colormatrix={space}",
        f"master-display={md}",
        f"max-cll={cl}",
        "hdr10=1",
        "repeat-headers=1",
        "hdr10-opt=1",
    ]
    if dovi_x265_params:
        params.extend(dovi_x265_params)
    if extra_params:
        params.extend(extra_params)
    return ":".join(str(p) for p in params if p)


def _dovi_profile_label(value):
    """Return (major_profile, real_label, convert_to_81_label_or_None)."""
    if value is None:
        return 8, "8.1", "8.1"
    text = str(value).strip()
    if not text:
        return 8, "8.1", "8.1"
    try:
        number = float(text)
    except ValueError:
        return 8, "8.1", "8.1"
    major = int(number)
    if number == 8.4 or text.startswith("8.4"):
        return major, "8.4", None
    if number in (5, 7):
        return major, "8.1", "8.1"
    if number in (9, 10):
        return major, str(major), None
    if major == 8 or text in ("8", "8.1"):
        return 8, "8.1", None
    return major, text, None


def hdr_parts(options: EncodeOptions, probe: ProbeInfo, family: str,
              bitrate: int, dovi_x265_params: Optional[List[str]] = None) -> dict:
    m = options.hdr_mode
    out = {"pix": None, "opts": [], "vf": [], "note": None, "force": None}
    md, cl = _tree_x265_metrics(options, probe)

    if m == "Auto (match source)":
        if not probe.source_hdr_info:
            return out
        prim, trc, space = probe.source_hdr_info
        out["pix"] = _hdr_pix_fmt(probe)
        out["opts"] += _color_metadata_opts(probe, prim, trc, space)
        target_family = family
        if not family_supports_hdr(family):
            out["force"] = "x265"
            out["note"] = "HDR requires x265/AV1/VP9 (10-bit); using x265."
            target_family = "x265"
        if target_family == "x265":
            out["opts"] += [
                "-x265-params",
                _x265_hdr_params(options, probe, prim, trc, space,
                                 dovi_x265_params)]
        return out

    if m == "SDR (tone map to BT.709)":
        prim, trc, space = probe.source_hdr_info or (
            "bt2020", "smpte2084", "bt2020nc")
        rng = _normalize_color_range(
            getattr(probe, "color_range", ""), zscale=True) or "limited"
        out["pix"] = "yuv420p"
        out["vf"] = [
            (f"zscale=matrixin={space}:primariesin={prim}:transferin={trc}:"
             f"rangein={rng}:transfer=linear:npl=100"),
            "format=gbrpf32le",
            "tonemap=mobius",
            "zscale=matrix=bt709:transfer=bt709:primaries=bt709:range=limited",
            "format=yuv420p",
        ]
        out["opts"] += ["-color_primaries", "bt709", "-color_trc", "bt709",
                        "-colorspace", "bt709", "-color_range", "tv"]
        out["note"] = ("SDR tone mapping uses zscale/tonemap; ensure FFmpeg "
                       "was built with zimg/zscale support.")
        return out

    if m in HARD_HDR_MODES:
        trc = "smpte2084"
        if m == "HLG (BT.2020 / HLG)":
            trc = "arib-std-b67"
        out["pix"] = _hdr_pix_fmt(probe)
        out["opts"] += _color_metadata_opts(probe, "bt2020", trc, "bt2020nc")
        target_family = family
        if not family_supports_hdr(family):
            target_family = "x265"
            out["force"] = "x265"
            out["note"] = "HDR requires x265/AV1/VP9 (10-bit); using x265."

        if target_family == "x265":
            extra = []
            if m == "HDR10+ (dynamic metadata)":
                jf = (options.hdr_meta or "").strip()
                if jf and os.path.exists(jf) and os.path.getsize(jf) > 0:
                    extra += [f"dhdr10-info={escape_x265_path(jf)}",
                              "dhdr10-opt=1"]
                else:
                    out["note"] = ("HDR10+ metadata file missing or empty: "
                                   "encoding static HDR10 instead.")
            elif m == "Dolby Vision (source RPU)":
                if dovi_x265_params:
                    pass
                else:
                    out["note"] = ("Dolby Vision RPU not available: encoding "
                                   "static HDR10 instead.")
                b = max(int(bitrate or 0), 1000)
                out["opts"] += ["-maxrate", f"{b}k", "-bufsize", f"{b * 2}k"]
            out["opts"] += [
                "-x265-params",
                _x265_hdr_params(options, probe, "bt2020", trc, "bt2020nc",
                                 dovi_x265_params if m ==
                                 "Dolby Vision (source RPU)" else None,
                                 extra)]
        elif target_family == "av1":
            # libsvtav1/11+ and libaom use explicit 10-bit pix_fmt and standard
            # color tags; no x265-specific options are emitted.
            pass
        elif target_family == "vp9":
            pass
    return out


def _split_x265_param_string(value: str) -> List[str]:
    return _split_x265_params(value)


def merge_video_option_args(video_args: List[str],
                            hdr_opts: List[str]) -> List[str]:
    """Merge HDR/look options into video args with a single x265-params.

    ``-x265-params`` from encoder overrides (in ``video_args``) is merged with
    HDR/DV generated parameters using key=value deduplication where the user
    override wins.  Duplicate maxrate/bufsize and color flags are also removed.
    """
    video_args = list(video_args or [])
    hdr_opts = list(hdr_opts or [])
    existing_x265 = []
    cleaned_video = []
    i = 0
    while i < len(video_args):
        item = video_args[i]
        if item == "-x265-params" and i + 1 < len(video_args):
            existing_x265.extend(_split_x265_param_string(video_args[i + 1]))
            i += 2
            continue
        cleaned_video.append(item)
        i += 1
    hdr_x265 = []
    cleaned_hdr = []
    hdr_flags = set()
    i = 0
    while i < len(hdr_opts):
        item = hdr_opts[i]
        if item == "-x265-params" and i + 1 < len(hdr_opts):
            hdr_x265.extend(_split_x265_param_string(hdr_opts[i + 1]))
            i += 2
            continue
        if item.startswith("-") and i + 1 < len(hdr_opts) and \
                not hdr_opts[i + 1].startswith("-"):
            if item in ("-maxrate", "-bufsize") and item in cleaned_video:
                i += 2
                continue
        cleaned_hdr.append(item)
        hdr_flags.add(item)
        i += 1

    # Remove HDR flags already explicitly supplied by video_args.
    final_hdr = []
    i = 0
    video_flags = {a for a in cleaned_video if isinstance(a, str) and
                   a.startswith("-")}
    while i < len(cleaned_hdr):
        item = cleaned_hdr[i]
        if item in video_flags and i + 1 < len(cleaned_hdr) and \
                not cleaned_hdr[i + 1].startswith("-"):
            i += 2
            continue
        if item in video_flags and item not in ("-color_range",):
            i += 1
            continue
        final_hdr.append(item)
        i += 1

    merged = list(cleaned_video)
    if hdr_x265 or existing_x265:
        ordered: Dict[str, str] = {}
        for entry in hdr_x265 + existing_x265:
            if not entry:
                continue
            key, sep, value = entry.partition("=")
            if sep:
                ordered[key] = value
            else:
                ordered[entry] = ""
        parts = [f"{k}={v}" if v != "" else k for k, v in ordered.items()]
        merged += ["-x265-params", ":".join(parts)]
    merged += final_hdr
    return merged


def plan_dovi(options: EncodeOptions, probe: ProbeInfo, binaries=None,
              log: Callable[[str], None] = lambda m: None):
    """Plan RPU extraction / conversion jobs and x265 params, or return None.

    Returns a dict with keys: pre_jobs, cleanup, x265_params, note.
    """
    empty = {"pre_jobs": [], "cleanup": [], "x265_params": [], "note": None}
    if options.hdr_mode != "Dolby Vision (source RPU)":
        return empty
    if not probe.source_dv:
        log("[info] Dolby Vision: source has no DV RPU; encoding static HDR10")
        return empty
    dovi = options.dovi_tool
    if not dovi or not os.path.exists(dovi):
        log("[info] Dolby Vision: dovi_tool not found; encoding static HDR10. "
            "Use the FFmpeg tab to install it.")
        return empty

    major, final_profile, converted_label = _dovi_profile_label(probe.dv_profile)
    profile_raw = probe.dv_profile
    resizing = bool(options.resize and (
        options.crop_l or options.crop_r or options.crop_t or options.crop_b or
        (options.width and options.width != (getattr(probe, "vwidth", 0) or options.width)) or
        (options.height and options.height != (getattr(probe, "vheight", 0) or options.height))))
    note = None
    if resizing or options.deinterlace:
        note = ("Dolby Vision RPU will not match a resized/cropped/deinterlaced "
                "video stream; disable those filters or use a non-DV workflow.")
        log(f"[warning] Dolby Vision: {note}")
    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    token = uuid.uuid4().hex[:8]
    tmp = generated_files_dir(options, create=True)
    hevc_path = os.path.join(tmp, f"autoffmpeg_dovi_{token}.hevc")
    rpu_path = os.path.join(tmp, f"autoffmpeg_dovi_{token}.bin")
    cleanup = [hevc_path, rpu_path]
    if options.bluray.enabled:
        source_opts = bluray_input_options(options.bluray)
        source_url = bluray_url(options.bluray)
    else:
        source_opts = []
        source_url = options.inputfile
    source_input = (["-nostdin", "-hide_banner", "-y"] + list(source_opts) +
                    trim_input_args(options) + ["-i", source_url])

    pre_jobs = [
        EncodeJob("Extract HEVC elementary stream",
                  [ffmpeg] + source_input + ["-map", "0:v:0",
                   "-c:v", "copy", "-bsf:v", "hevc_mp4toannexb",
                   "-f", "hevc", hevc_path],
                  duration=effective_duration(options=options, probe=probe),
                  is_video=False),
    ]

    # dovi_tool conversion modes: profile 5 uses mode 5 (preserve mapping),
    # profile 7 uses mode 2; profile 8.4 and 9/10 keep their real labelling.
    extract_cmd = [dovi]
    mode = None
    if major == 5:
        mode = "5"
    elif major == 7:
        mode = "2"
    if mode:
        extract_cmd += ["--mode", mode]
    extract_cmd += ["extract-rpu", hevc_path, "-o", rpu_path]
    label = "Extract Dolby Vision RPU"
    if converted_label:
        label += f" (convert to {converted_label})"
    pre_jobs.append(EncodeJob(label, extract_cmd,
                              duration=0.0, is_video=False))

    final_rpu = rpu_path
    if converted_label:
        log(f"[info] Dolby Vision profile {profile_raw if profile_raw is not None else 8}: "
            f"converting RPU to {converted_label} (HDR10 base)")
    else:
        log(f"[info] Dolby Vision profile {profile_raw}: keeping profile "
            f"{final_profile}")
    x265_params = [f"dolby-vision-rpu={escape_x265_path(final_rpu)}",
                   f"dolby-vision-profile={final_profile}"]
    log(f"[info] Dolby Vision: injecting RPU (profile {final_profile}) via dovi_tool")
    return {"pre_jobs": pre_jobs, "cleanup": cleanup,
            "x265_params": x265_params, "note": note}


# --------------------------------------------------------------------------- #
# Job assembly
# --------------------------------------------------------------------------- #


def _is_mp4_family_output(path) -> bool:
    return Path(str(path or "")).suffix.lower() in (".mp4", ".mov", ".m4v")


def default_output(options: EncodeOptions, probe: ProbeInfo) -> str:
    stem = Path(options.bluray.path if options.bluray.enabled else options.inputfile).stem
    family = effective_family(options, probe)
    if options.mode == "Remux (copy all)":
        container = "mkv"
    elif options.mode == "Audio only":
        container = "mka"
    elif options.container:
        container = options.container.lower().lstrip(".")
    elif family in ("x264", "x265"):
        container = "mp4"
    elif family in ("x266", "vp9", "av1", "ffv1", "dnxhd"):
        container = "mkv"
    elif family == "prores":
        container = "mov"
    else:
        container = "avi"
    return os.path.join(os.path.dirname(options.inputfile),
                        "autoffmpeg_" + stem + "." + container)


def resolve_outputfile(options: EncodeOptions, probe: ProbeInfo) -> str:
    """Resolve the user-selected base name and container to one final path."""
    if not options.output_base and not options.outputfile:
        return default_output(options, probe)
    if options.output_base:
        base = options.output_base
    else:
        current = Path(options.outputfile)
        base = str(current.with_suffix("")) if current.suffix else str(current)
    container = options.container.lower().lstrip(".") if options.container else ""
    if not container and Path(options.outputfile).suffix:
        container = Path(options.outputfile).suffix.lstrip(".").lower()
    if not container:
        container = "mkv"
    return base + "." + container


def atomic_output_path(output: str) -> str:
    """Return a sibling temporary path keeping the final extension.

    The worker renames it over *output* only after a successful exit code,
    so a failed or cancelled encode never truncates an existing file.
    """
    if not output:
        return output
    path = Path(output)
    return str(path.with_name(path.stem + ".part" + path.suffix))


def normalize_output(options: EncodeOptions, probe: ProbeInfo) -> str:
    options.outputfile = resolve_outputfile(options, probe)
    if not options.output_base:
        options.output_base = str(Path(options.outputfile).with_suffix(""))
    return options.outputfile


def _explicit_profile(video_args: List[str]) -> str:
    for i, item in enumerate(video_args or []):
        if item == "-profile:v" and i + 1 < len(video_args):
            return str(video_args[i + 1]).strip().lower()
    return ""


def default_pix_fmt_for(options: EncodeOptions, probe: ProbeInfo,
                        family: str, hw: Optional[str],
                        video_args: List[str], hdr: dict) -> Optional[str]:
    """Choose an output pixel format, preserving 10-bit/HDR sources."""
    if "-pix_fmt" in (video_args or []):
        return None
    if hdr and hdr.get("pix"):
        if hw in ("vaapi", "qsv"):
            return None
        return hdr["pix"]
    if hw:
        return None
    if family not in ("x264", "x265", "x266", "vp9", "av1"):
        return None
    pf = str(getattr(probe, "pix_fmt", "") or "").lower()
    profile = _explicit_profile(video_args)
    eight_bit_profile = profile in (
        "main", "baseline", "high", "main444-8", "0", "1")
    if profile in ("main10", "main12", "main422-10", "main444-10",
                   "high10", "high422", "high444", "2", "3"):
        eight_bit_profile = False
    source_10 = ("10" in pf or "12" in pf) and not eight_bit_profile
    if source_10:
        if "444" in pf or pf.startswith("gbr"):
            return "yuv444p10le"
        if "422" in pf:
            return "yuv422p10le"
        return "yuv420p10le"
    if family in ("x265", "av1", "vp9") and not eight_bit_profile:
        if "444" in pf or pf.startswith("gbr"):
            return "yuv444p10le"
        if "422" in pf:
            return "yuv422p10le"
        return "yuv420p10le"
    if family == "x264":
        return "yuv420p"
    return "yuv420p"


def _video_core(options: EncodeOptions, probe: ProbeInfo, binaries, family,
                hw, vf, passlog, hdr, video_args,
                input_plan: Optional[InputPlan] = None,
                extra_inputs: Optional[List[str]] = None) -> List[str]:
    """Common video-encoding prefix shared by muxed and raw outputs."""
    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    cmd = [ffmpeg, "-nostdin", "-hide_banner", "-y",
           "-progress", "pipe:1", "-nostats"]
    init = HW_INIT.get(hw, []) if hw else []
    if init:
        cmd += init
    if hw == "vaapi":
        cmd += ["-vaapi_device", detect_vaapi_device()]
    cmd += hwaccel_input_args(options)
    cmd += input_args(input_plan or InputPlan(inputs=[options.inputfile]),
                      trim_input_args(options))
    for path in extra_inputs or []:
        cmd += ["-i", path]

    all_vf = list(vf)
    if hw in ("vaapi", "qsv") and "hwupload" not in ",".join(all_vf):
        ten_bit = (hdr_active(options, probe) or
                   "10" in str(hdr.get("pix") or "") or
                   "10" in str(getattr(probe, "pix_fmt", "") or ""))
        upload_fmt = "p010le" if ten_bit else "nv12"
        all_vf.append(f"format={upload_fmt},hwupload")
    if all_vf:
        cmd += ["-vf", ",".join(all_vf)]
    if options.framerate != "automatic":
        cmd += ["-r", options.framerate]
    if options.vframes:
        cmd += ["-frames:v", options.vframes]

    hdr_opts = list(hdr.get("opts") or [])
    sdr_opts = []
    if "-color_primaries" not in hdr_opts:
        sdr_opts = sdr_color_opts(probe)
    merged = merge_video_option_args(video_args, hdr_opts + sdr_opts)
    if hw:
        filtered = []
        idx = 0
        while idx < len(merged):
            if merged[idx] == "-x265-params" and idx + 1 < len(merged):
                idx += 2
                continue
            filtered.append(merged[idx])
            idx += 1
        merged = filtered
    cmd += merged
    if passlog:
        cmd += ["-passlogfile", passlog]
    pix = default_pix_fmt_for(options, probe, family, hw, merged, hdr)
    if pix:
        cmd += ["-pix_fmt", pix]
    return cmd


def _base_cmd(options: EncodeOptions, probe: ProbeInfo, binaries,
              family, hw, mode, vf, passlog, hdr, video_args, audio_args,
              filter_complex, maps, sub_args, out_is_mp4,
              input_plan: Optional[InputPlan] = None,
              extra_inputs: Optional[List[str]] = None) -> List[str]:
    cmd = _video_core(options, probe, binaries, family, hw, vf, passlog,
                      hdr, video_args, input_plan, extra_inputs)
    if family == "x265" and out_is_mp4:
        cmd += ["-tag:v", "hvc1"]
    if filter_complex:
        cmd += ["-filter_complex", ";".join(filter_complex)]
    cmd += audio_args + sub_args + maps
    cmd += build_language_metadata(options, probe)
    if out_is_mp4 and family != "copy":
        cmd += ["-movflags", "+faststart"]
    if options.keep_metadata:
        cmd += ["-map_metadata", "0"]
    else:
        cmd += ["-map_metadata", "-1"]
    if options.keep_chapters:
        cmd += ["-map_chapters", "0"]
    else:
        cmd += ["-map_chapters", "-1"]
    cmd += ["-threads", "0", atomic_output_path(options.outputfile)]
    return cmd


def _unique_passlog(base_dir: str) -> str:
    return os.path.join(base_dir, f"autoffmpeg2pass_{uuid.uuid4().hex[:8]}")


def _passlog_cleanup(passlog: Optional[str]) -> List[str]:
    if not passlog:
        return []
    return [passlog + suffix for suffix in (
        "-0.log", "-0.log.mbtree", "-0.log.cutree", "-0.log.mbtree.temp")]


def build_elementary_jobs(options: EncodeOptions, probe: ProbeInfo,
                          binaries=None, available_encoders: Optional[set] = None,
                          log: Callable[[str], None] = lambda m: None) -> List[EncodeJob]:
    """Build per-stream jobs (video/audio/subtitle) without muxing them."""
    if not source_exists(options):
        return []
    if available_encoders is not None:
        options.available_encoders = available_encoders
    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    input_plan = build_input_plan(options, probe)
    script_cleanup = ([input_plan.generated_script]
                      if input_plan.generated_script and
                      (not options.avisynth.keep_generated_script and
                       not options.keep_generated_files) else [])
    base_dir = generated_files_dir(options, create=True)
    stem = Path(options.outputfile or options.inputfile).stem
    jobs: List[EncodeJob] = []
    duration = effective_duration(probe, options)

    family = effective_family(options, probe)
    mode = options.mode
    hw = effective_hw(options, probe)
    bitrate = options.bitrate

    # --- video elementary stream ---
    if not probe.has_video:
        log("[info] no video stream; skipping video extraction")
    elif family == "copy" or mode == "Copy video":
        log("[info] copy video is not supported in elementary mode; "
            "re-encode or use Remux")
    else:
        vfmt, vext = VIDEO_RAW_FORMATS.get(family, ("matroska", ".mkv"))
        vout = os.path.join(base_dir, f"{stem}_video{vext}")
        dovi = plan_dovi(options, probe, binaries, log)
        if dovi.get("note"):
            log(f"[info] HDR: {dovi['note']}")
        hdr = hdr_parts(options, probe, family, bitrate, dovi["x265_params"])
        if hdr.get("note"):
            log(f"[info] HDR: {hdr['note']}")
        if hdr.get("force"):
            log(f"[warning] HDR: forcing family {hdr['force']}")
        vf = build_filter_args(options, probe) + hdr["vf"]
        burn = build_burn_filter(options, probe, input_plan)
        if burn:
            vf.append(burn)
        elif any(s.enabled and s.burn for s in options.subs):
            log("[info] burn-in of bitmap subtitles is not supported; "
                "select a text subtitle track")
        actual_two_pass = (mode == "2-pass bitrate" and
                           two_pass_supported(options, family) and not hw)
        if mode == "2-pass bitrate" and not actual_two_pass:
            if not two_pass_supported(options, family):
                log(f"[info] {family} encoder does not support 2-pass; "
                    "using 1-pass bitrate")
            elif hw:
                log(f"[info] hardware encoder ({hw}) uses single-pass "
                    "multipass encoding instead of 2-pass")
        passlog = _unique_passlog(base_dir) if actual_two_pass else None
        cleanup = [] if options.keep_generated_files else list(dovi["cleanup"])
        cleanup += script_cleanup
        if passlog and not options.keep_generated_files:
            cleanup += _passlog_cleanup(passlog)

        def vcmd(video_args, passno=0):
            core = _video_core(options, probe, binaries, family, hw, vf,
                               passlog, hdr, video_args, input_plan)
            if passno == 1:
                return core + [
                    "-map", f"{input_plan.video_index}:V:0",
                    "-an", "-sn", "-dn", "-f", "null", os.devnull]
            return core + [
                "-map", f"{input_plan.video_index}:V:0",
                "-an", "-sn", "-f", vfmt, "-threads", "0", vout]

        jobs = list(dovi["pre_jobs"])
        if actual_two_pass:
            jobs.append(EncodeJob(
                f"Pass 1 -> {Path(vout).name}",
                vcmd(build_video_args(options, probe, 1, log), 1),
                duration))
            jobs.append(EncodeJob(
                f"Pass 2 -> {Path(vout).name}",
                vcmd(build_video_args(options, probe, 2, log), 2),
                duration, cleanup=cleanup))
        else:
            jobs.append(EncodeJob(
                f"Video -> {Path(vout).name}",
                vcmd(build_video_args(options, probe, 0, log), 0),
                duration, cleanup=cleanup))

    external_jobs, _ = build_external_audio_jobs(
        options, probe, input_plan, binaries, output_dir=base_dir,
        cleanup_outputs=False)
    jobs.extend(external_jobs)

    # --- audio elementary streams ---
    source_plan = original_stream_plan(input_plan)
    for i, row in enumerate([r for r in options.audio if r.enabled]):
        if (row.encoder or "ffmpeg").lower() != "ffmpeg":
            continue
        codec = row.codec
        if codec == "Copy":
            src_codec = ""
            if row.input_index < len(probe.audio_tracks):
                src_codec = (probe.audio_tracks[row.input_index]
                             .get("codec_name", "") or "").lower()
            fmt, ext = SOURCE_AUDIO_FORMATS.get(src_codec, (None, None))
            if fmt is None:
                log(f"[warning] audio {i}: cannot extract codec "
                    f"'{src_codec or 'unknown'}'; skipping track")
                continue
            aargs = ["-c:a", "copy"]
        else:
            if codec not in AUDIO_ENCODER:
                log(f"[warning] audio {i}: unsupported codec '{codec}'; "
                    "skipping track")
                continue
            fmt, ext = AUDIO_RAW_FORMATS.get(codec, (None, None))
            if fmt is None:
                log(f"[warning] audio {i}: no raw output format for "
                    f"'{codec}'; skipping track")
                continue
            aargs = ["-c:a", AUDIO_ENCODER[codec]]
            if codec != "FLAC":
                aargs += ["-b:a", f"{row.bitrate}k"]
            if row.channels in ("1", "2", "6", "8"):
                aargs += ["-ac", row.channels]
            if row.sampling != "auto":
                aargs += ["-ar", row.sampling]

        aout = os.path.join(base_dir, f"{stem}_audio{i}{ext}")
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-y", "-progress",
               "pipe:1", "-nostats"]
        cmd += input_args(source_plan, trim_input_args(options))
        cmd += ["-map", f"{source_plan.audio_index}:a:{row.input_index}"] + aargs
        measures: List[Measure] = []
        if codec != "Copy":
            filters = []
            pan = _audio_pan_filter(row, probe)
            if pan:
                filters.append(pan)
            if options.gain:
                filters.append(f"volume={options.gain}dB")
            elif options.normalize:
                filters.append("aresample=48000," +
                               _loudnorm_encode_filter(options, i, pan=None))
                tokens = {
                    f"__LN_I_{i}__": "I", f"__LN_TP_{i}__": "TP",
                    f"__LN_LRA_{i}__": "LRA", f"__LN_TH_{i}__": "TH",
                    f"__LN_OFF_{i}__": "OFF",
                }
                measure_filter = _loudnorm_measure_filter(options)
                if pan:
                    measure_filter = pan + "," + measure_filter
                measures.append(Measure(
                    cmd=[ffmpeg, "-nostdin", "-hide_banner"] +
                    input_args(source_plan, trim_input_args(options)) + [
                        "-map", f"{source_plan.audio_index}:a:{row.input_index}",
                        "-vn", "-sn",
                        "-af", measure_filter,
                        "-f", "null", "-"],
                    tokens=tokens))
            if filters:
                cmd += ["-af", ",".join(filters)]
        cmd += ["-f", fmt, "-threads", "0", aout]
        jobs.append(EncodeJob(f"Audio {i} -> {Path(aout).name}", cmd,
                              duration, measures=measures,
                              is_video=False))

    # --- subtitle elementary streams ---
    for i, s in enumerate([s for s in options.subs if s.enabled]):
        if s.burn:
            continue
        src = {}
        if s.input_index < len(probe.subtitle_tracks):
            src = probe.subtitle_tracks[s.input_index]
        codec = (src.get("codec_name") or "").lower()
        if codec in TEXT_SUB_FORMATS:
            fmt, ext, sub_enc = TEXT_SUB_FORMATS[codec]
            sargs = ["-c:s", sub_enc]
        elif codec == "hdmv_pgs_subtitle":
            fmt, ext, sargs = "sup", ".sup", ["-c:s", "copy"]
        else:
            log(f"[warning] subtitle {i}: cannot extract codec "
                f"'{codec or 'unknown'}'; skipping track")
            continue
        sout = os.path.join(base_dir, f"{stem}_sub{i}{ext}")
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-y", "-progress",
               "pipe:1", "-nostats"]
        cmd += input_args(source_plan, trim_input_args(options)) + [
               "-map", f"{source_plan.subtitle_index}:s:{s.input_index}",
               "-vn", "-an"] + sargs + ["-f", fmt, sout]
        jobs.append(EncodeJob(f"Subtitle {i} -> {Path(sout).name}", cmd,
                              duration, is_video=False))
    return jobs


def _build_direct_jobs(options: EncodeOptions, probe: ProbeInfo, binaries=None,
                       available_encoders: Optional[set] = None,
                       log: Callable[[str], None] = lambda m: None) -> List[EncodeJob]:
    if not source_exists(options):
        return []
    if options.nomux:
        return build_elementary_jobs(options, probe, binaries,
                                     available_encoders, log)
    if not options.outputfile:
        options.outputfile = default_output(options, probe)
    if available_encoders is not None:
        options.available_encoders = available_encoders

    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    input_plan = build_input_plan(options, probe)
    script_cleanup = ([input_plan.generated_script]
                      if input_plan.generated_script and
                      (not options.avisynth.keep_generated_script and
                       not options.keep_generated_files) else [])
    duration = effective_duration(probe, options)

    # --- Remux (copy all streams) ---
    if options.mode == "Remux (copy all)":
        if avisynth_active(options):
            log("[warning] Remux is not compatible with AviSynth processing; "
                "choose an encoding mode instead.")
            return []
        out_is_mp4 = _is_mp4_family_output(options.outputfile)
        cmd = ([ffmpeg, "-nostdin", "-hide_banner", "-y", "-progress",
                "pipe:1", "-nostats"] +
               input_args(input_plan, trim_input_args(options)) +
               ["-map", "0", "-c", "copy"])
        if out_is_mp4:
            cmd += ["-movflags", "+faststart"]
        temp_output = atomic_output_path(options.outputfile)
        cmd += [temp_output]
        return [EncodeJob(f"Remux -> {Path(options.outputfile).name}",
                          cmd, duration, final_output=options.outputfile,
                          temp_output=temp_output)]

    # --- Audio only ---
    if options.mode == "Audio only":
        external_jobs, external_files = build_external_audio_jobs(
            options, probe, input_plan, binaries,
            output_dir=None,
            cleanup_outputs=False)
        aargs, filter_complex, measures, audio_maps = build_audio_plan(
            options, probe, binaries, input_plan, external_files, log)
        extra_inputs = [path for _, path in external_files]
        cmd = [ffmpeg, "-nostdin", "-hide_banner", "-y", "-progress",
               "pipe:1", "-nostats"]
        cmd += input_args(input_plan, trim_input_args(options))
        for path in extra_inputs:
            cmd += ["-i", path]
        cmd += ["-vn"]
        if filter_complex:
            cmd += ["-filter_complex", ";".join(filter_complex)]
        cmd += aargs
        cmd += audio_maps
        cmd += ["-sn"]
        cmd += build_language_metadata(options, probe)
        if options.keep_metadata:
            cmd += ["-map_metadata", "0"]
        else:
            cmd += ["-map_metadata", "-1"]
        if options.keep_chapters:
            cmd += ["-map_chapters", "0"]
        else:
            cmd += ["-map_chapters", "-1"]
        temp_output = atomic_output_path(options.outputfile)
        cmd += [temp_output]
        cleanup = script_cleanup + ([] if options.keep_generated_files
                                    else extra_inputs)
        return external_jobs + [EncodeJob(
            f"Audio -> {Path(options.outputfile).name}",
            cmd, duration, measures=measures,
            cleanup=cleanup, is_video=False,
            final_output=options.outputfile, temp_output=temp_output)]

    family0 = options.preset.get("family", "x264")
    family = effective_family(options, probe)
    mode = options.mode
    rawargs = _parse_rawargs(options.preset.get("rawargs"))
    if "-crf" in rawargs or "-qscale:v" in rawargs:
        mode = "Quality (CRF)"
    if "rawargs" in options.preset and not family_supports_bitrate(family) and \
            mode in ("1-pass bitrate", "2-pass bitrate"):
        log(f"[info] {family} profile: bitrate mode uses profile settings")
        mode = "Quality (CRF)"
    hw = effective_hw(options, probe)
    bitrate = options.bitrate

    if options.hw and hdr_active(options, probe) and hw is None:
        log(f"[warning] HDR is not supported with hardware encoder "
            f"'{options.hw}' for {family}; using software {CODECS[family]}")
    if hw and mode == "2-pass bitrate":
        mode = "1-pass bitrate"
        log("[info] hardware encoders: 2-pass not supported, using 1-pass")
    if hdr_active(options, probe) and family != family0:
        log(f"[warning] HDR requires a 10-bit capable family; switched "
            f"encoder from {family0} to {CODECS.get(family, family)}")

    dovi = plan_dovi(options, probe, binaries, log)
    if dovi.get("note"):
        log(f"[info] HDR: {dovi['note']}")
    hdr = hdr_parts(options, probe, family, bitrate, dovi["x265_params"])
    if hdr.get("note"):
        log(f"[info] HDR: {hdr['note']}")
    if hdr.get("force"):
        log(f"[warning] HDR: forcing family {hdr['force']}")

    burn_filter = build_burn_filter(options, probe, input_plan)
    if burn_filter is None and any(s.enabled and s.burn for s in options.subs):
        log("[info] burn-in of bitmap subtitles is not supported; "
            "select a text subtitle track")

    vf = build_filter_args(options, probe) + hdr["vf"]
    if burn_filter:
        vf.append(burn_filter)

    external_jobs, external_files = build_external_audio_jobs(
        options, probe, input_plan, binaries,
        output_dir=None, cleanup_outputs=False)
    aargs, filter_complex, measures, audio_maps = build_audio_plan(
        options, probe, binaries, input_plan, external_files, log)
    extra_inputs = [path for _, path in external_files]
    out_is_mp4 = _is_mp4_family_output(options.outputfile)
    actual_two_pass = (mode == "2-pass bitrate" and
                       two_pass_supported(options, family) and not hw)
    if mode == "2-pass bitrate" and not actual_two_pass:
        if not two_pass_supported(options, family):
            log(f"[info] {family} encoder does not support 2-pass; using "
                "1-pass bitrate")
        elif hw:
            log(f"[info] hardware encoder ({hw}) uses single-pass multipass "
                "encoding instead of 2-pass")
    passlog = (_unique_passlog(generated_files_dir(options, create=True))
               if actual_two_pass else None)
    video_maps, sub_maps, sub_args = build_stream_args(
        options, probe, out_is_mp4, input_plan)
    maps = video_maps + audio_maps + sub_maps

    def base(video_args, audio_args):
        return _base_cmd(options, probe, binaries, family, hw, mode, vf,
                         passlog, hdr, video_args, audio_args, filter_complex,
                         maps, sub_args, out_is_mp4, input_plan, extra_inputs)

    jobs = list(dovi["pre_jobs"])
    jobs += external_jobs
    cleanup = [] if options.keep_generated_files else list(dovi["cleanup"])
    cleanup += script_cleanup
    if not options.keep_generated_files:
        cleanup += extra_inputs
    if passlog and not options.keep_generated_files:
        cleanup += _passlog_cleanup(passlog)

    if actual_two_pass:
        p1_core = _video_core(
            options, probe, binaries, family, hw, vf, passlog, hdr,
            build_video_args(options, probe, 1, log), input_plan)
        p1 = p1_core + [
            "-map", f"{input_plan.video_index}:V:0",
            "-an", "-sn", "-dn", "-f", "null", os.devnull]
        p2 = base(build_video_args(options, probe, 2, log), aargs)
        jobs.append(EncodeJob(
            f"Pass 1 -> {Path(options.outputfile).name}", p1, duration,
            cleanup=[]))
        jobs.append(EncodeJob(
            f"Pass 2 -> {Path(options.outputfile).name}", p2, duration,
            measures=measures, cleanup=cleanup,
            final_output=options.outputfile,
            temp_output=atomic_output_path(options.outputfile)))
    else:
        jobs.append(EncodeJob(
            f"Encode -> {Path(options.outputfile).name}",
            base(build_video_args(options, probe, 0, log), aargs),
            duration, measures=measures, cleanup=cleanup,
            final_output=options.outputfile,
            temp_output=atomic_output_path(options.outputfile)))
    return jobs


def _track_metadata(src: dict) -> dict:
    """Extract disposition/name/delay metadata from a probe track dict."""
    src = src or {}
    disp = src.get("disposition") or {}
    tags = src.get("tags") or {}
    out = {}
    default = src.get("default", disp.get("default", False))
    forced = src.get("forced", disp.get("forced", False))
    out["default"] = bool(default)
    out["forced"] = bool(forced)
    delay = src.get("delay_ms", src.get("delay", 0))
    try:
        delay_val = int(delay or 0)
    except (TypeError, ValueError):
        delay_val = 0
    if delay_val:
        out["delay_ms"] = delay_val
    title = (src.get("title") or tags.get("title") or tags.get("TITLE") or "")
    if title:
        out["title"] = str(title)
    return out


def elementary_track_details(options: EncodeOptions, probe: ProbeInfo) -> List[dict]:
    """Return raw track paths and source metadata for an MKV encode."""
    base_dir = generated_files_dir(options)
    stem = Path(options.outputfile or options.inputfile).stem
    family = effective_family(options, probe)
    video_family = family
    ext_encoder = (getattr(options, "external_video_encoder", "") or "").lower()
    if ext_encoder in ("x264", "x265") and options.mode not in (
            "Copy video", "Remux (copy all)"):
        video_family = ext_encoder
    tracks = []
    if probe.has_video and video_family != "copy" and options.mode != "Copy video":
        _fmt, ext = VIDEO_RAW_FORMATS.get(video_family, ("matroska", ".mkv"))
        track = {"path": os.path.join(base_dir, f"{stem}_video{ext}"),
                 "kind": "video"}
        tracks.append(track)
    selected = [row for row in options.audio if row.enabled]
    for output_index, row in enumerate(selected):
        tool = (row.encoder or "ffmpeg").lower()
        src = (probe.audio_tracks[row.input_index]
               if row.input_index < len(probe.audio_tracks) else {})
        if tool != "ffmpeg":
            ext = EXTERNAL_AUDIO_ENCODERS.get(tool, ("", ""))[1]
        elif row.codec == "Copy":
            ext = SOURCE_AUDIO_FORMATS.get(
                (src.get("codec_name") or "").lower(), ("", ""))[1]
        else:
            ext = AUDIO_RAW_FORMATS.get(row.codec, ("", ""))[1]
        if ext:
            if tool != "ffmpeg":
                name = f"{stem}.autoffmpeg_audio{output_index}{ext}"
            else:
                name = f"{stem}_audio{output_index}{ext}"
            track = {"path": os.path.join(base_dir, name),
                     "kind": "audio",
                     "language": selection_language(row, src)}
            track.update(_track_metadata(src))
            tracks.append(track)
    for output_index, row in enumerate([s for s in options.subs if s.enabled]):
        if row.burn:
            continue
        src = probe.subtitle_tracks[row.input_index] \
            if row.input_index < len(probe.subtitle_tracks) else {}
        codec = (src.get("codec_name") or "").lower()
        if codec in TEXT_SUB_FORMATS:
            ext = TEXT_SUB_FORMATS[codec][1]
        elif codec == "hdmv_pgs_subtitle":
            ext = ".sup"
        else:
            continue
        track = {"path": os.path.join(base_dir,
                                      f"{stem}_sub{output_index}{ext}"),
                 "kind": "subtitle",
                 "language": selection_language(row, src)}
        track.update(_track_metadata(src))
        tracks.append(track)
    return tracks


def elementary_track_paths(options: EncodeOptions, probe: ProbeInfo) -> List[str]:
    """Return the raw track paths produced for an MKV encode."""
    return [track["path"] for track in elementary_track_details(options, probe)]


def build_external_video_jobs(options: EncodeOptions, probe: ProbeInfo,
                              binaries=None,
                              available_encoders: Optional[set] = None,
                              log: Callable[[str], None] = lambda m: None):
    """Encode video through an explicitly selected x264/x265 CLI binary."""
    encoder = options.external_video_encoder.lower().strip()
    binary = options.external_video_binary or encoder
    if not encoder or encoder not in ("x264", "x265"):
        return None
    if (not binary or
            (os.path.sep in binary and not os.path.exists(binary)) or
            (os.path.sep not in binary and not shutil.which(binary))):
        log(f"[error] external video encoder not found: {binary or encoder}")
        return []
    if options.mode == "2-pass bitrate":
        passnos = (1, 2)
    else:
        passnos = (0,)

    ffmpeg = binaries.ffmpeg if binaries else "ffmpeg"
    input_plan = build_input_plan(options, probe)
    family = effective_family(options, probe)
    hdr = hdr_parts(options, probe, family, options.bitrate)
    if hdr.get("note"):
        log(f"[info] HDR: {hdr['note']}")
    decoder = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error"]
    decoder += hwaccel_input_args(options)
    decoder += input_args(input_plan, trim_input_args(options))
    decoder += ["-map", f"{input_plan.video_index}:V:0"]
    video_filters = build_filter_args(options, probe) + hdr["vf"]
    burn = build_burn_filter(options, probe, input_plan)
    if burn:
        video_filters.append(burn)
    if video_filters:
        decoder += ["-vf", ",".join(video_filters)]
    if options.framerate != "automatic":
        decoder += ["-r", options.framerate]
    if options.vframes:
        decoder += ["-frames:v", options.vframes]
    pix = hdr["pix"]
    if not pix:
        if "10" in str(getattr(probe, "pix_fmt", "") or ""):
            pix = _hdr_pix_fmt(probe)
        else:
            pix = "yuv420p"
    # The bundled/typical x264 CLI builds are 8-bit only; y4m high bit-depth
    # would make them fail with a cryptic sequence header error.  x265 accepts
    # high bit-depth y4m when FFmpeg is told -strict -1.
    if encoder == "x264":
        pix = "yuv420p"
    strict_args = [] if pix in ("yuv420p", "yuv422p", "yuv444p") and "10" not in pix and "12" not in pix \
        else ["-strict", "-1"]
    decoder += ["-pix_fmt", pix] + strict_args + ["-f", "yuv4mpegpipe", "-"]

    generated = generated_files_dir(options, create=True)
    stem = Path(options.outputfile or options.inputfile).stem
    extension = ".h264" if encoder == "x264" else ".hevc"
    video_path = os.path.join(generated, f"{stem}_video{extension}")
    passlog = _unique_passlog(generated)
    x265_cli_extra = []
    if encoder == "x265":
        for idx, item in enumerate(hdr.get("opts") or []):
            if item == "-x265-params" and idx + 1 < len(hdr["opts"]):
                x265_cli_extra += _external_param_args(hdr["opts"][idx + 1])
    duration = effective_duration(probe, options)
    video_jobs = []
    for passno in passnos:
        encoder_args = build_external_video_args(
            options, probe, encoder, passno=passno, log=log)
        if encoder_args is None:
            return None
        if x265_cli_extra:
            encoder_args = encoder_args + x265_cli_extra
        if encoder == "x264":
            encode_cmd = [binary, "--demuxer", "y4m"]
        else:
            encode_cmd = [binary, "--y4m"]
        output = (os.devnull if passno == 1 else video_path)
        if passno:
            encode_cmd += ["--stats", passlog]
        encode_cmd += encoder_args + ["--output", output, "-"]
        label = (f"Video pass {passno} -> {Path(video_path).name} ({encoder})"
                 if passno else f"Video -> {Path(video_path).name} ({encoder})")
        job_cleanup = []
        if passno == 2 and not options.keep_generated_files:
            job_cleanup = _passlog_cleanup(passlog)
        video_jobs.append(EncodeJob(
            label, encode_cmd, duration, is_video=True,
            cleanup=job_cleanup,
            pipeline=[decoder, encode_cmd]))

    # Reuse the existing per-track elementary builders for audio/subtitles,
    # but suppress their normal FFmpeg video job.
    audio_probe = replace(probe, has_video=False)
    jobs = video_jobs + build_elementary_jobs(
        options, audio_probe, binaries, available_encoders, log)
    if options.nomux:
        return jobs

    produced = set()
    for job in jobs:
        produced.update(job.cmd)
        for command in job.pipeline:
            produced.update(command)
    tracks = [track for track in elementary_track_details(options, probe)
              if track["path"] in produced]
    if not tracks:
        return jobs
    temp_output = atomic_output_path(options.outputfile)
    if (Path(options.outputfile).suffix.lower() == ".mkv" and binaries and
            binaries.has("mkvmerge")):
        mux_cmd = build_mkvmerge_command(
            tracks, temp_output, binaries.mkvmerge,
            chapters=(source_path(options) if options.keep_chapters else None),
            attachments=getattr(probe, "attachments", None),
            options=options)
        tool = "mkvmerge"
    else:
        mux_cmd = build_ffmpeg_mux_command(
            tracks, temp_output,
            binaries.ffmpeg if binaries else "ffmpeg",
            options=options)
        tool = "ffmpeg"
    cleanup = ([] if options.keep_generated_files else
               [track["path"] for track in tracks])
    jobs.append(EncodeJob(
        f"Mux -> {Path(options.outputfile).name} ({tool})", mux_cmd,
        duration, cleanup=cleanup, is_video=False,
        final_output=options.outputfile, temp_output=temp_output))
    return jobs


def build_mkv_encode_jobs(options: EncodeOptions, probe: ProbeInfo,
                          binaries=None,
                          available_encoders: Optional[set] = None,
                          log: Callable[[str], None] = lambda m: None) -> List[EncodeJob]:
    """Encode elementary streams, then mux them into the selected MKV."""
    raw_jobs = build_elementary_jobs(options, probe, binaries,
                                     available_encoders, log)
    if not raw_jobs:
        return []
    produced = set()
    for job in raw_jobs:
        produced.update(job.cmd)
        for command in job.pipeline:
            produced.update(command)
    tracks = [track for track in elementary_track_details(options, probe)
              if track["path"] in produced]
    if not tracks:
        return raw_jobs
    chapters = source_path(options) if options.keep_chapters else None
    attachments = getattr(probe, "attachments", None)
    temp_output = atomic_output_path(options.outputfile)
    if binaries and binaries.has("mkvmerge"):
        cmd = build_mkvmerge_command(
            tracks, temp_output, binaries.mkvmerge,
            chapters=chapters, attachments=attachments, options=options)
        tool = "mkvmerge"
    else:
        cmd = build_ffmpeg_mux_command(
            tracks, temp_output,
            binaries.ffmpeg if binaries else "ffmpeg", options=options)
        tool = "ffmpeg"
    cleanup = ([] if options.keep_generated_files else
               [track["path"] for track in tracks])
    raw_jobs.append(EncodeJob(
        f"Mux -> {Path(options.outputfile).name} ({tool})", cmd,
        effective_duration(probe, options), cleanup=cleanup,
        is_video=False, final_output=options.outputfile,
        temp_output=temp_output))
    return raw_jobs


def build_jobs(options: EncodeOptions, probe: ProbeInfo, binaries=None,
               available_encoders: Optional[set] = None,
               log: Callable[[str], None] = lambda m: None) -> List[EncodeJob]:
    normalize_output(options, probe)
    if (options.external_video_encoder and
            options.mode not in ("Remux (copy all)", "Audio only", "Copy video") and
            effective_family(options, probe) != "copy"):
        external_jobs = build_external_video_jobs(
            options, probe, binaries, available_encoders, log)
        if external_jobs is not None:
            return external_jobs
    if (Path(options.outputfile).suffix.lower() == ".mkv" and
            options.mode not in ("Remux (copy all)", "Audio only",
                                 "Copy video") and
            effective_family(options, probe) != "copy" and not options.nomux
            and not options.batch):
        return build_mkv_encode_jobs(options, probe, binaries,
                                     available_encoders, log)
    return _build_direct_jobs(options, probe, binaries, available_encoders, log)


# --------------------------------------------------------------------------- #
# Bitrate calculator
# --------------------------------------------------------------------------- #


_COPY_AUDIO_FALLBACK_KBPS = {
    "aac": 192,
    "ac3": 640,
    "eac3": 768,
    "dts": 1536,
    "truehd": 3000,
    "flac": 1000,
    "mp3": 192,
    "mp2": 192,
    "opus": 128,
    "vorbis": 192,
}


def stream_bitrate_kbps(stream: dict, fallback: float = 0.0) -> float:
    """Read a stream bitrate from ffprobe, including BPS metadata tags."""
    tags = stream.get("tags", {}) or {}
    for value in (stream.get("bit_rate"), tags.get("BPS"),
                  tags.get("BPS-eng"), tags.get("BPS-ita")):
        try:
            bitrate = float(value)
        except (TypeError, ValueError):
            continue
        if bitrate > 0:
            return bitrate / 1000.0
    return float(fallback)


def _active_duration_factor(stream: dict, duration: float) -> float:
    if duration <= 0:
        return 1.0
    try:
        active = float(stream.get("_packet_duration") or
                       stream.get("duration") or 0)
    except (TypeError, ValueError):
        active = 0.0
    return min(1.0, active / duration) if active > 0 else 1.0


def _measured_stream_rate(stream: dict, duration: float):
    try:
        packet_size = float(stream.get("_packet_size") or 0)
    except (TypeError, ValueError):
        packet_size = 0.0
    if packet_size > 0 and duration > 0:
        return packet_size * 8.0 / (duration * 1000.0)
    return None


def estimate_audio_bitrate_kbps(selections, tracks, duration: float = 0.0) -> float:
    """Estimate the bitrate of selected output audio streams."""
    total = 0.0
    for row in selections or []:
        if not row.enabled:
            continue
        source = tracks[row.input_index] if row.input_index < len(tracks) else {}
        source_codec = (source.get("codec_name") or "").lower()
        if row.codec == "Copy":
            fallback = _COPY_AUDIO_FALLBACK_KBPS.get(source_codec, row.bitrate)
            measured = _measured_stream_rate(source, duration)
            if measured is None:
                rate = (stream_bitrate_kbps(source, fallback) *
                        _active_duration_factor(source, duration))
            else:
                rate = measured
            total += rate
        elif row.codec == "FLAC":
            # FLAC has no fixed target bitrate; reserve a conservative amount.
            rate = max(stream_bitrate_kbps(source), 1000.0)
            total += rate * _active_duration_factor(source, duration)
        else:
            rate = max(float(row.bitrate or 0), 0.0)
            total += rate * _active_duration_factor(source, duration)
    return total


def estimate_subtitle_bitrate_kbps(selections, tracks, duration: float = 0.0) -> float:
    """Estimate selected subtitle stream overhead for the target size."""
    total = 0.0
    for row in selections or []:
        if not row.enabled or row.burn:
            continue
        source = tracks[row.input_index] if row.input_index < len(tracks) else {}
        codec = (source.get("codec_name") or "").lower()
        fallback = 256.0 if codec in BITMAP_SUB_CODECS else 0.25
        measured = _measured_stream_rate(source, duration)
        total += (measured if measured is not None else
                  stream_bitrate_kbps(source, fallback))
    return total


def calc_bitrate_mb(target_mb: float, duration: float,
                    audio_kbps: float) -> int:
    """Calculate video bitrate after reserving audio/subtitle bitrate."""
    if duration <= 0:
        return 0
    video_kbps = (target_mb * 8192 / duration) * 0.95 - audio_kbps
    return max(64, int(video_kbps))


# --------------------------------------------------------------------------- #
# Preview / crop helpers (pure)
# --------------------------------------------------------------------------- #


def round_by(base, factor):
    return int(base / factor + 0.5) * factor


def cropdetect_command(ffmpeg, inputfile, duration, frames=120, limit=24):
    skip = (min(3.0, max(0.0, duration * 0.2)) if duration > 0 else 2.0)
    cmd = [ffmpeg, "-nostdin", "-hide_banner"]
    if skip > 0:
        cmd += ["-ss", f"{skip:.2f}"]
    cmd += ["-i", inputfile, "-vf", f"cropdetect=limit={limit}:round=2",
            "-frames:v", str(frames), "-f", "null", "-"]
    return cmd


def parse_cropdetect(raw: str):
    matches = re.findall(r"crop=(-?\d+):(-?\d+):(-?\d+):(-?\d+)",
                         str(raw or ""))
    for match in reversed(matches):
        values = tuple(map(int, match))
        if values[0] > 0 and values[1] > 0:
            return values
    return None


def extract_frames_command(ffmpeg, inputfile, outdir, count=6, duration=0.0):
    stem = Path(inputfile).stem
    count = max(1, int(count or 1))
    if duration and float(duration) > 0:
        fps = count / float(duration)
        fps_arg = f"{fps:.6f}".rstrip("0").rstrip(".")
        vf = f"fps={fps_arg}"
    else:
        vf = f"fps=1/{count}"
    return [ffmpeg, "-nostdin", "-hide_banner", "-y", "-i", inputfile,
            "-vf", vf, "-frames:v", str(count),
            os.path.join(outdir, f"{stem}_thumb_%02d.jpg")]


def quality_metric_name(value) -> str:
    """Normalize a quality-metric name (ssim/psnr/vmaf) or return ''."""
    name = str(value or "").strip().lower()
    if not name or name in ("none", "off", "false", "0"):
        return ""
    aliases = {"libvmaf": "vmaf"}
    name = aliases.get(name, name)
    return name if name in QUALITY_METRIC_FILTERS else ""


def _iter_json_objects(text: str):
    decoder = json.JSONDecoder()
    index = 0
    while True:
        start = text.find("{", index)
        if start < 0:
            break
        try:
            obj, end = decoder.raw_decode(text, start)
        except (ValueError, json.JSONDecodeError):
            index = start + 1
            continue
        yield obj
        index = end if end > start else start + 1


def _finite_float(value):
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def parse_quality_metrics(raw: str) -> dict:
    """Extract SSIM/PSNR/VMAF values from FFmpeg/quality filter output."""
    out = {}
    if not isinstance(raw, str) or not raw:
        return out

    ssim_values = []
    for match in re.finditer(
            r"\bSSIM\b[^\n]*?\bAll:\s*([0-9]+(?:\.[0-9]+)?)",
            raw, re.IGNORECASE):
        value = _finite_float(match.group(1))
        if value is not None:
            ssim_values.append(value)
    if ssim_values:
        out["ssim"] = ssim_values[-1]

    psnr_values = []
    for match in re.finditer(
            r"\bPSNR\b[^\n]*?\baverage:\s*([0-9]+(?:\.[0-9]+)?)",
            raw, re.IGNORECASE):
        value = _finite_float(match.group(1))
        if value is not None:
            psnr_values.append(value)
    if psnr_values:
        out["psnr"] = psnr_values[-1]

    vmaf_values = []
    for obj in _iter_json_objects(raw):
        if not isinstance(obj, dict):
            continue
        pooled = obj.get("pooled_metrics")
        if isinstance(pooled, dict):
            vmaf = pooled.get("vmaf")
            if isinstance(vmaf, dict):
                value = _finite_float(vmaf.get("mean"))
                if value is not None:
                    vmaf_values.append(value)
    if vmaf_values:
        out["vmaf"] = vmaf_values[-1]
    else:
        scores = []
        for match in re.finditer(
                r"\bVMAF\s+score:\s*([0-9]+(?:\.[0-9]+)?)",
                raw, re.IGNORECASE):
            value = _finite_float(match.group(1))
            if value is not None:
                scores.append(value)
        if scores:
            out["vmaf"] = scores[-1]
    return out


def build_quality_measure_command(ffmpeg, reference, distorted,
                                  metrics=("ssim", "psnr"),
                                  log_path: Optional[str] = None,
                                  reference_args=None, distorted_args=None,
                                  extra_reference_args=None,
                                  extra_distorted_args=None,
                                  auto_scale: bool = False) -> List[str]:
    """Build a pure FFmpeg quality-measurement command (SSIM/PSNR/VMAF)."""
    if isinstance(metrics, str):
        raw_metrics = [part for part in re.split(r"[,;\s]+", metrics)
                       if part]
    else:
        raw_metrics = list(metrics or ())
    filters = []
    for metric in raw_metrics:
        name = quality_metric_name(metric)
        if not name:
            continue
        filter_name = QUALITY_METRIC_FILTERS[name]
        if name == "vmaf":
            opts = "log_fmt=json"
            if log_path:
                opts += f":log_path={escape_filter_arg(log_path)}"
            filters.append(f"[0:v][1:v]{filter_name}={opts}")
        else:
            if log_path:
                filters.append(
                    f"[0:v][1:v]{filter_name}="
                    f"stats_file={escape_filter_arg(log_path)}")
            else:
                filters.append(f"[0:v][1:v]{filter_name}")
    if not filters:
        filters = ["[0:v][1:v]ssim"]
    if auto_scale and len(filters) == 1 and filters[0].startswith("[0:v][1:v]"):
        # Scale the distorted stream to the reference geometry so a resized
        # output can still be compared with the original source.
        tail = filters[0][len("[0:v][1:v]"):]
        filters = [f"[1:v][0:v]scale2ref[d][r];[r][d]{tail}"]
    ref_pre = list(reference_args or []) + list(extra_reference_args or [])
    dist_pre = list(distorted_args or []) + list(extra_distorted_args or [])
    cmd = [ffmpeg, "-nostdin", "-hide_banner"]
    cmd += ref_pre + ["-i", reference]
    cmd += dist_pre + ["-i", distorted]
    cmd += ["-filter_complex", ";".join(filters),
            "-an", "-sn", "-f", "null", "-"]
    return cmd


build_measure_quality_command = build_quality_measure_command


def adaptive_crf_bounds(family) -> tuple:
    """Return the valid CRF range for an encoder family."""
    fam = str(family or "").strip().lower()
    if fam not in ("x264", "x265", "vp9", "av1", "x266"):
        fam = detect_family(fam)
    if fam in ("vp9", "av1", "x266"):
        return (0, 63)
    return (0, 51)


def next_adaptive_crf(low, high) -> int:
    """Return the midpoint CRF for binary search (low when converged)."""
    try:
        low_v, high_v = int(low), int(high)
    except (TypeError, ValueError):
        return 0
    if low_v >= high_v:
        return low_v
    return (low_v + high_v) // 2


def choose_adaptive_crf(samples: dict, target: float,
                        family: str = "x264") -> int:
    """Pick the highest CRF whose quality meets target, else best effort."""
    clean = {}
    for crf, score in (samples or {}).items():
        try:
            crf_val = int(crf)
        except (TypeError, ValueError):
            continue
        score_val = _finite_float(score)
        if score_val is None:
            continue
        clean[crf_val] = score_val
    if not clean:
        low, high = adaptive_crf_bounds(family)
        return next_adaptive_crf(low, high)
    try:
        target_val = float(target)
    except (TypeError, ValueError):
        target_val = 0.0
    passing = [crf for crf, score in clean.items() if score >= target_val]
    if passing:
        return max(passing)
    best_score = max(clean.values())
    return min(crf for crf, score in clean.items() if score == best_score)


def build_adaptive_crf_probe_command(ffmpeg, input_path, crf,
                                     family="x264", preset="medium",
                                     sample_duration=4.0, trim_start="",
                                     extra_input_args=None, output_path=None,
                                     hwaccel="") -> List[str]:
    """Build a short encode probe for adaptive CRF search.

    When ``output_path`` is None the probe uses ``-f null -`` (fast analysis
    only, not suitable as a reference for VMAF).  Callers that measure VMAF
    should pass a real ``output_path``.
    """
    fam = str(family or "").strip().lower()
    if fam not in ("x264", "x265", "vp9", "av1", "x266"):
        fam = detect_family(fam)
    encoders = {
        "x264": "libx264", "x265": "libx265", "vp9": "libvpx-vp9",
        "av1": "libsvtav1", "x266": "libvvenc",
    }
    encoder = encoders.get(fam, "libx264")
    cmd = [ffmpeg, "-nostdin", "-hide_banner"]
    cmd += _hwaccel_args_for_mode(hwaccel)
    if trim_start:
        cmd += ["-ss", str(trim_start)]
    if sample_duration is not None:
        try:
            duration = float(sample_duration)
        except (TypeError, ValueError):
            duration = 0.0
        if duration > 0:
            cmd += ["-t", str(sample_duration)]
    cmd += list(extra_input_args or [])
    cmd += ["-i", str(input_path)]
    cmd += ["-c:v", encoder]
    if fam in ("x264", "x265"):
        cmd += ["-preset", str(preset or "medium")]
    cmd += ["-crf", str(crf)]
    if fam == "vp9":
        cmd += ["-b:v", "0"]
    cmd += ["-an", "-sn", "-pix_fmt", "yuv420p"]
    if output_path:
        cmd += ["-y", str(output_path)]
    else:
        cmd += ["-f", "null", "-"]
    return cmd


# --------------------------------------------------------------------------- #
# Muxing (mkvmerge / ffmpeg)
# --------------------------------------------------------------------------- #


def _attachment_path(attachment) -> str:
    if isinstance(attachment, dict):
        return str(attachment.get("path") or attachment.get("filename") or "")
    return str(attachment or "")


def build_mkvmerge_command(tracks, output, binary="mkvmerge",
                           chapters=None, attachments=None,
                           options: Optional["EncodeOptions"] = None) -> List[str]:
    """Build an `mkvmerge` command from a list of track dicts.

    Each track dict: {path, kind, language, forced, default, delay_ms, title}.
    """
    cmd = [binary, "-o", output]
    if chapters:
        cmd += ["--chapters", str(chapters)]
    for attachment in attachments or []:
        path = _attachment_path(attachment)
        if path:
            cmd += ["--attach-file", path]
    for i, t in enumerate(tracks):
        opts = []
        if t.get("language"):
            opts += ["--language", f"0:{t['language']}"]
        title = t.get("title") or t.get("name")
        if title:
            opts += ["--track-name", f"0:{title}"]
        if t.get("default"):
            opts += ["--default-track", "0:yes"]
        if t.get("forced"):
            opts += ["--forced-track", "0:yes"]
        if t.get("delay_ms"):
            opts += ["--sync", f"0:{int(t['delay_ms'])}"]
        cmd += opts + [t["path"]]
    return cmd


def build_ffmpeg_mux_command(tracks, output, binary="ffmpeg",
                             options: Optional["EncodeOptions"] = None) -> List[str]:
    """Build an `ffmpeg -c copy` mux command from a list of track dicts."""
    cmd = [binary, "-nostdin", "-hide_banner", "-y"]
    for t in tracks:
        delay = t.get("delay_ms")
        if delay:
            cmd += ["-itsoffset", f"{delay / 1000.0:.3f}"]
        cmd += ["-i", t["path"]]
    for i, t in enumerate(tracks):
        cmd += ["-map", f"{i}:0"]
    for i, t in enumerate(tracks):
        if t.get("language"):
            cmd += [f"-metadata:s:{i}", f"language={t['language']}"]
        title = t.get("title") or t.get("name")
        if title:
            cmd += [f"-metadata:s:{i}", f"title={title}"]
        disp = []
        if t.get("default"):
            disp.append("default")
        if t.get("forced"):
            disp.append("forced")
        if disp:
            cmd += [f"-disposition:{i}", "+".join(disp)]
    if options is not None:
        if getattr(options, "keep_metadata", False):
            cmd += ["-map_metadata", "0"]
        if getattr(options, "keep_chapters", False):
            cmd += ["-map_chapters", "0"]
    if _is_mp4_family_output(output):
        cmd += ["-movflags", "+faststart"]
    cmd += ["-c", "copy", output]
    return cmd


# --------------------------------------------------------------------------- #
# Queue serialization
# --------------------------------------------------------------------------- #


def job_to_dict(job: EncodeJob) -> dict:
    return {
        "schema": 3,
        "label": job.label,
        "cmd": list(job.cmd),
        "duration": job.duration,
        "measures": [{"cmd": list(m.cmd), "tokens": dict(m.tokens),
                      "fallback_cmd": list(getattr(m, "fallback_cmd", []) or [])}
                     for m in job.measures],
        "cleanup": list(job.cleanup),
        "is_video": job.is_video,
        "pipeline": [list(cmd) for cmd in job.pipeline],
        "stop_on_failure": bool(getattr(job, "stop_on_failure", True)),
        "final_output": str(getattr(job, "final_output", "") or ""),
        "temp_output": str(getattr(job, "temp_output", "") or ""),
    }


def _string_list(value) -> List[str]:
    if not isinstance(value, (list, tuple)):
        return []
    return [str(item) for item in value if isinstance(item, (str, int, float))]


def _pipeline_list(value) -> List[List[str]]:
    if not isinstance(value, (list, tuple)):
        return []
    out = []
    for command in value:
        if isinstance(command, (list, tuple)):
            out.append(_string_list(command))
    return out


def _parse_duration(value) -> float:
    try:
        result = float(value or 0.0)
        return result if math.isfinite(result) else 0.0
    except (TypeError, ValueError):
        return 0.0


def job_from_dict(data: dict) -> EncodeJob:
    if not isinstance(data, dict):
        data = {}
    measures = []
    raw_measures = data.get("measures", [])
    if isinstance(raw_measures, (list, tuple)):
        for item in raw_measures:
            if not isinstance(item, dict):
                continue
            tokens = item.get("tokens", {})
            if not isinstance(tokens, dict):
                tokens = {}
            measures.append(Measure(
                cmd=_string_list(item.get("cmd", [])),
                tokens={str(k): str(v) for k, v in tokens.items()},
                fallback_cmd=_string_list(item.get("fallback_cmd", []))))
    stop_on_failure = data.get("stop_on_failure", True)
    if not isinstance(stop_on_failure, bool):
        stop_on_failure = bool(stop_on_failure)
    return EncodeJob(
        label=str(data.get("label", "Encode") or "Encode"),
        cmd=_string_list(data.get("cmd", [])),
        duration=_parse_duration(data.get("duration", 0.0)),
        measures=measures,
        cleanup=_string_list(data.get("cleanup", [])),
        is_video=bool(data.get("is_video", True)),
        pipeline=_pipeline_list(data.get("pipeline", [])),
        stop_on_failure=stop_on_failure,
        final_output=str(data.get("final_output", "") or ""),
        temp_output=str(data.get("temp_output", "") or ""),
    )
