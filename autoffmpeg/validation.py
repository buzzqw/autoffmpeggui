# -*- coding: utf-8 -*-
"""Pure preflight validation for media jobs.

The GUI and the wizard both use this module so they cannot drift into
generating different notions of a valid job. ``preflight`` itself never starts
a subprocess: optional FFmpeg capabilities are collected once by
:func:`collect_capabilities` and passed in as a plain dictionary/dataclass.
"""

import os
import re
import shlex
import shutil
import subprocess
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import List, Optional

from .bluray import is_bluray_path
from .config import AUDIO_CODECS, HW_ENCODERS
from .core import (
    BITMAP_SUB_CODECS,
    TEXT_SUB_CODECS,
    EncodeOptions,
    ProbeInfo,
    avisynth_active,
)


@dataclass
class PreflightIssue:
    severity: str  # error, warning, info
    code: str
    message: str
    fix: str = ""


_UNSET = object()

HARD_HDR_MODES = (
    "HDR10 (BT.2020 / PQ)",
    "HLG (BT.2020 / HLG)",
    "HDR10+ (dynamic metadata)",
    "Dolby Vision (source RPU)",
)
TONE_MAP_MODE = "SDR (tone map to BT.709)"
SUPPORTED_HDR_FAMILIES = {"x265", "av1", "vp9"}
COPY_MODES = ("Copy video", "Remux (copy all)", "Audio only")

SUBTITLE_BITMAP_CODECS = set(BITMAP_SUB_CODECS) | {
    "pgs", "sup", "hdmv_pgs_subtitle", "dvd_subtitle", "dvb_subtitle",
    "xsub", "pgssub",
}
SUBTITLE_TEXT_CODECS = set(TEXT_SUB_CODECS) | {
    "subrip", "srt", "ass", "ssa", "webvtt", "mov_text", "text",
}

MP4_INCOMPATIBLE_COPY_AUDIO = {
    "vorbis", "flac", "opus", "dts", "truehd", "alac", "mp2", "pcm",
}
MP4_INCOMPATIBLE_AUDIO = {
    "flac", "dts", "truehd", "alac", "mp2", "pcm",
}

_CONTAINER_MUXERS = {
    "mp4": "mp4", "m4v": "mp4", "mov": "mov", "mkv": "matroska",
    "mka": "matroska", "avi": "avi", "webm": "webm", "ts": "mpegts",
}

VALID_HWACCEL = {
    "", "auto", "cuda", "qsv", "vaapi", "d3d11va", "dxva2",
    "videotoolbox", "vulkan",
}
VALID_DENOISE = {"off", "light", "medium", "strong"}
VALID_QUALITY_METRICS = {"", "ssim", "psnr", "vmaf"}
QUALITY_METRIC_FILTERS = {
    "ssim": "ssim", "psnr": "psnr", "vmaf": "libvmaf",
}
WEBM_VIDEO_FAMILIES = {"vp9", "av1", "copy"}
WEBM_AUDIO_CODECS = {"vorbis", "opus"}
TS_VIDEO_FAMILIES = {"x264", "x265", "mpeg2", "x266", "copy"}
TS_AUDIO_CODECS = {"aac", "mp3", "ac3", "eac3", "mp2"}
TS_AUDIO_WARN_CODECS = {"dts", "truehd"}


# --------------------------------------------------------------------------- #
# Capabilities / helper functions
# --------------------------------------------------------------------------- #


def _tool_available(path: Optional[str]) -> bool:
    if not path:
        return False
    try:
        return bool(os.path.exists(path) or shutil.which(str(path)))
    except (OSError, ValueError):
        return False


def _run_probe(cmd, timeout=15):
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            timeout=timeout, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired, ValueError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout or ""


def _parse_ffmpeg_listing(text: str, kind: str):
    """Parse names out of ``ffmpeg -encoders/-filters/-formats/-demuxers``."""
    if text is None:
        return None
    names = set()
    for line in text.splitlines():
        tokens = line.split()
        if not tokens:
            continue
        if kind == "encoders":
            # " V....D libx264  H.264 ..."
            if len(tokens) >= 2 and len(tokens[0]) == 6 and \
                    tokens[0][0] in "VAS":
                names.add(tokens[1])
        elif kind == "filters":
            # " .. scale   V->V  Scale the input video..."
            if len(tokens) >= 2 and tokens[0] and \
                    all(ch in "TSAN|." for ch in tokens[0]) and \
                    tokens[1] not in ("=", "|") and \
                    re.fullmatch(r"[A-Za-z0-9_]+", tokens[1] or ""):
                names.add(tokens[1])
        elif kind in ("formats", "demuxers"):
            # " D   avi   AVI ..." / "  E  matroska ..."
            if len(tokens) >= 2 and set(tokens[0]) <= {"D", "E"} and \
                    tokens[1] not in ("=", "|") and \
                    re.fullmatch(r"[A-Za-z0-9_]+", tokens[1] or ""):
                names.add(tokens[1])
    return names


@lru_cache(maxsize=32)
def _missing_avisynth_dependency_cached(plugin_paths=()):
    """Return ``(library, plugin)`` for a missing Linux plugin dependency."""
    if not plugin_paths or not shutil.which("ldd") or os.name != "posix":
        return None
    candidates = set()
    for path in plugin_paths:
        if not os.path.isfile(path):
            continue
        candidates.add(path)
        # AviSynth+ may autoload other plugins from the same directory.
        try:
            candidates.update(str(item)
                              for item in Path(path).parent.glob("*.so"))
        except OSError:
            pass
    for plugin in sorted(candidates):
        try:
            result = subprocess.run(
                ["ldd", plugin], capture_output=True, text=True,
                errors="replace", timeout=10, stdin=subprocess.DEVNULL)
        except (OSError, subprocess.TimeoutExpired):
            continue
        for line in (result.stdout or "").splitlines():
            match = re.search(r"^\s*(\S+)\s+=>\s+not found\s*$", line)
            if match:
                return match.group(1), Path(plugin).name
    return None


def _missing_avisynth_dependency(plugin_paths):
    """Cached ldd dependency check; accepts any iterable of plugin paths."""
    if isinstance(plugin_paths, str):
        plugin_paths = (plugin_paths,)
    return _missing_avisynth_dependency_cached(tuple(plugin_paths or ()))


# Keep cache helpers reachable on the public helper name.
_missing_avisynth_dependency.cache_clear = \
    _missing_avisynth_dependency_cached.cache_clear
_missing_avisynth_dependency.cache_info = \
    _missing_avisynth_dependency_cached.cache_info


def _probe_x265_hdr10plus(ffmpeg_bin: str):
    """Best-effort detection of libx265 HDR10+ (dhdr10-info) support."""
    cmd = [
        ffmpeg_bin, "-hide_banner", "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", "color=black:s=64x64:d=0.04", "-frames:v", "1",
        "-c:v", "libx265", "-pix_fmt", "yuv420p10le", "-x265-params",
        "dhdr10-info=/nonexistent/autoffmpeg_hdr10plus_probe.json",
        "-f", "null", "-",
    ]
    try:
        result = subprocess.run(
            cmd, capture_output=True, text=True, errors="replace",
            timeout=20, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.TimeoutExpired):
        return None
    output = ((result.stdout or "") + "\n" + (result.stderr or "")).lower()
    if any(token in output for token in (
            "unknown option", "unrecognized option", "invalid option",
            "not compiled", "option not found")):
        return False
    if any(token in output for token in (
            "no such file", "failed to open", "error opening", "cannot open",
            "could not open", "specified file is invalid")):
        return True
    if result.returncode == 0:
        return True
    return None


@lru_cache(maxsize=8)
def _collect_capabilities_cached(ffmpeg_bin="ffmpeg", plugin_paths=(),
                                 dovi_tool=None):
    ffmpeg_bin = ffmpeg_bin or "ffmpeg"
    encoders = _parse_ffmpeg_listing(
        _run_probe([ffmpeg_bin, "-hide_banner", "-encoders"]), "encoders")
    filters = _parse_ffmpeg_listing(
        _run_probe([ffmpeg_bin, "-hide_banner", "-filters"]), "filters")
    formats = _parse_ffmpeg_listing(
        _run_probe([ffmpeg_bin, "-hide_banner", "-formats"]), "formats")
    demuxers = _parse_ffmpeg_listing(
        _run_probe([ffmpeg_bin, "-hide_banner", "-demuxers"]), "demuxers")

    dovi_supported = None
    hdr10plus = None
    if encoders is not None:
        if "libx265" not in encoders:
            dovi_supported = False
            hdr10plus = False
        else:
            try:
                from .config import dovi_x265_supported
                dovi_supported = bool(dovi_x265_supported(ffmpeg_bin))
            except Exception:
                dovi_supported = None
            try:
                from .config import x265_hdr10plus_supported
                hdr10plus = bool(x265_hdr10plus_supported(ffmpeg_bin))
            except Exception:
                hdr10plus = _probe_x265_hdr10plus(ffmpeg_bin)

    dependency = None
    if plugin_paths:
        try:
            dependency = _missing_avisynth_dependency(tuple(plugin_paths))
        except Exception:
            dependency = None
    return {
        "ffmpeg_encoders": encoders,
        "filters": filters,
        "formats": formats,
        "demuxers": demuxers,
        "dovi_encoder_supported": dovi_supported,
        "x265_hdr10plus_supported": hdr10plus,
        "avisynth_dependency": dependency,
        "binaries": {},
    }


def collect_capabilities(ffmpeg_bin="ffmpeg", plugin_paths=None, binaries=None,
                         dovi_tool=None):
    """Collect FFmpeg/tool capabilities once (cached) for ``preflight``.

    The returned dictionary can be passed as ``capabilities=...`` so that
    validation remains pure and never launches external processes itself.
    Passing ``None`` for a capability means "unknown" while an empty set means
    "known to be empty".
    """
    if isinstance(plugin_paths, str):
        plugin_paths = (plugin_paths,)
    caps = _collect_capabilities_cached(
        ffmpeg_bin or "ffmpeg", tuple(plugin_paths or ()), dovi_tool)
    caps = dict(caps)
    for key in ("ffmpeg_encoders", "filters", "formats", "demuxers"):
        if isinstance(caps.get(key), set):
            caps[key] = set(caps[key])
    if binaries is None:
        caps["binaries"] = dict(caps.get("binaries") or {})
        if ffmpeg_bin:
            caps["binaries"].setdefault("ffmpeg", ffmpeg_bin)
        if dovi_tool:
            caps["binaries"].setdefault("dovi", dovi_tool)
    elif isinstance(binaries, dict):
        caps["binaries"] = dict(binaries)
    else:
        caps["binaries"] = {
            name: getattr(binaries, name, None)
            for name in ("ffmpeg", "ffprobe", "ffplay", "dovi", "lame",
                         "faac", "oggenc", "mkvmerge")
            if hasattr(binaries, name)
        }
    return caps


def clear_capabilities_cache():
    _collect_capabilities_cached.cache_clear()
    _missing_avisynth_dependency_cached.cache_clear()
    try:
        from .config import (dovi_x265_supported,
                             x265_hdr10plus_supported)
        dovi_x265_supported.cache_clear()
        x265_hdr10plus_supported.cache_clear()
    except Exception:
        pass


def _cap_get(capabilities, key, default=None):
    if capabilities is None:
        return default
    if isinstance(capabilities, dict):
        return capabilities.get(key, default)
    return getattr(capabilities, key, default)


def _cap_has(capabilities, key):
    if capabilities is None:
        return False
    if isinstance(capabilities, dict):
        return key in capabilities
    return hasattr(capabilities, key)


def _cap_binary(binaries, *names):
    if not binaries:
        return None
    for name in names:
        if isinstance(binaries, dict):
            if name in binaries and binaries.get(name):
                return binaries.get(name)
        else:
            value = getattr(binaries, name, None)
            if value:
                return value
    return None


# --------------------------------------------------------------------------- #
# Small pure helpers
# --------------------------------------------------------------------------- #


def _as_int(value, default=0):
    try:
        return int(float(str(value).strip()))
    except (TypeError, ValueError):
        return default


def _audio_codec_key(codec) -> str:
    text = str(codec or "").strip().lower()
    if not text:
        return ""
    if text.startswith("pcm") or text.startswith("pcm_"):
        return "pcm"
    mapping = {
        "ogg (vorbis)": "vorbis", "ogg": "vorbis", "vorbis": "vorbis",
        "ac-3": "ac3", "e-ac-3": "eac3", "eac3": "eac3",
        "copy": "copy", "aac": "aac", "mp3": "mp3", "flac": "flac",
        "opus": "opus", "dts": "dts", "truehd": "truehd",
        "alac": "alac", "mp2": "mp2",
    }
    return mapping.get(text, text)


def _known_audio_codec_keys():
    keys = {"aac", "mp3", "flac", "vorbis", "ac3", "copy"}
    for name in AUDIO_CODECS:
        keys.add(_audio_codec_key(name))
    keys.update({"opus", "eac3", "dts", "truehd", "alac", "mp2", "pcm"})
    return keys


def _hdr_active(options, probe) -> bool:
    mode = getattr(options, "hdr_mode", "Auto (match source)")
    if mode in HARD_HDR_MODES:
        return True
    if mode == "Auto (match source)":
        return getattr(probe, "source_hdr_info", None) is not None
    return False


def _same_path(first: str, second: str) -> bool:
    if not first or not second:
        return False
    try:
        a = os.path.normcase(os.path.abspath(first))
        b = os.path.normcase(os.path.abspath(second))
        if a == b:
            return True
    except (OSError, ValueError):
        pass
    try:
        if os.path.exists(first) and os.path.exists(second) and \
                os.path.samefile(first, second):
            return True
    except (OSError, ValueError):
        pass
    try:
        if os.path.normcase(os.path.realpath(first)) == \
                os.path.normcase(os.path.realpath(second)):
            return True
    except (OSError, ValueError):
        pass
    return False


def _parse_time_value(value):
    """Return ``(seconds_or_None, valid)``; empty input is valid/None."""
    if value is None:
        return None, True
    text = str(value).strip()
    if not text:
        return None, True
    if re.fullmatch(r"\d+(?:\.\d+)?", text):
        return float(text), True
    if re.fullmatch(r"\d+:\d{1,2}(?:\.\d+)?", text):
        minutes, seconds = text.split(":")
        sec = float(seconds)
        if sec >= 60 or sec < 0:
            return None, False
        return int(minutes) * 60 + sec, True
    if re.fullmatch(r"\d+:\d{1,2}:\d{1,2}(?:\.\d+)?", text):
        hours, minutes, seconds = text.split(":")
        min_i = int(minutes)
        sec = float(seconds)
        if min_i >= 60 or sec >= 60:
            return None, False
        return int(hours) * 3600 + min_i * 60 + sec, True
    return None, False


def _extract_rawargs_tokens(preset):
    raw = (preset or {}).get("rawargs")
    if not raw:
        return []
    if isinstance(raw, str):
        try:
            return shlex.split(raw)
        except ValueError:
            return raw.split()
    try:
        return [str(item) for item in raw]
    except TypeError:
        return []


def _rawargs_encoder(tokens):
    encoder = ""
    flags = ("-c:v", "-vcodec", "-c:v:0")
    for index, token in enumerate(tokens or []):
        if token in flags and index + 1 < len(tokens):
            encoder = tokens[index + 1]
        elif any(token.startswith(flag + "=") for flag in flags):
            encoder = token.split("=", 1)[1]
    return encoder or ""


def _subtitle_codec(probe, row):
    index = _as_int(getattr(row, "input_index", -1), -1)
    tracks = getattr(probe, "subtitle_tracks", []) or []
    if 0 <= index < len(tracks):
        track = tracks[index] or {}
        codec = (track.get("codec_name") or track.get("codec") or "")
        if codec:
            return str(codec).lower()
    codec = getattr(row, "codec", "") or getattr(row, "codec_name", "")
    return str(codec).lower() if codec else None


def _is_bitmap_subtitle(codec: str) -> bool:
    return bool(codec) and (codec in SUBTITLE_BITMAP_CODECS or
                            codec.startswith("hdmv_pgs") or
                            codec.startswith("dvd_sub") or
                            codec.startswith("dvb_sub"))


def _video_container_issue(family: str, container: str):
    """Return ``(severity, message, fix)`` for known bad combinations."""
    family = (family or "").lower()
    container = (container or "").lower()
    if container == "mkv":
        return None
    # WebM and MPEG-TS use dedicated checks with their own issue codes.
    if container in ("webm", "ts"):
        return None
    if family == "x266":
        return ("error",
                "VVC/x266 output is only supported in the MKV container.",
                "Select MKV as the output container.")
    if family == "prores":
        if container not in ("mov", "mkv"):
            return ("error",
                    f"ProRes cannot be stored in {container.upper()}; use MOV or MKV.",
                    "Select MOV or MKV as the output container.")
        return None
    if family == "ffv1":
        if container == "mp4":
            return ("error",
                    "FFV1 lossless video cannot be stored in MP4.",
                    "Select MKV, MOV or AVI for FFV1 output.")
        return None
    if family == "dnxhd":
        if container == "mp4":
            return ("error",
                    "DNxHD/DNxHR cannot be stored in MP4; use MOV or MKV.",
                    "Select MOV or MKV as the output container.")
        if container == "avi":
            return ("warning",
                    "DNxHD/DNxHR in AVI has limited player support; MOV or MKV is recommended.",
                    "Select MOV or MKV.")
        return None
    if family in ("av1", "vp9"):
        if container == "avi":
            return ("error",
                    f"{family.upper()} video cannot be stored in AVI.",
                    "Select MKV, MP4 or WebM for this codec.")
        if container == "mp4" and family == "vp9":
            return ("warning",
                    "VP9 in MP4 is not widely supported; MKV or WebM is recommended.",
                    "Select MKV or WebM.")
        if container == "mov" and family == "vp9":
            return ("warning",
                    "VP9 in MOV is not widely supported; MKV or MP4 is recommended.",
                    "Select MKV or MP4.")
        return None
    if family == "mpeg2":
        if container in ("mp4", "mov"):
            return ("warning",
                    f"MPEG-2 video in {container.upper()} is not widely supported.",
                    "Select MKV, AVI or an MPEG-TS container.")
        return None
    if family == "wmv":
        if container in ("mp4", "mov"):
            return ("error",
                    f"WMV video cannot be stored in {container.upper()}; use AVI or MKV.",
                    "Select AVI or MKV as the output container.")
        return None
    if family == "xvid" and container == "mp4":
        return ("warning",
                "Xvid/MPEG-4 ASP in MP4 has limited player compatibility.",
                "Select AVI/MKV or use the MPEG-4 profile.")
    if family == "x265" and container == "avi":
        return ("warning",
                "HEVC (x265) in AVI is not widely supported; MP4 or MKV is recommended.",
                "Select MP4 or MKV.")
    return None


def _ffmpeg_video_filters_used(options) -> bool:
    av = getattr(options, "avisynth", None)
    if av is not None and getattr(av, "enabled", False) and \
            getattr(av, "filter_mode", "script") == "script":
        return False
    inputfile = str(getattr(options, "inputfile", "") or "")
    return Path(inputfile).suffix.lower() != ".avs"


def _finalize_issues(issues):
    seen = set()
    unique = []
    for issue in issues:
        key = (issue.severity, issue.code, issue.message)
        if key in seen:
            continue
        seen.add(key)
        unique.append(issue)
    rank = {"error": 0, "warning": 1, "info": 2}
    return sorted(unique, key=lambda item: rank.get(item.severity, 3))


def has_blocking_issues(issues) -> bool:
    """Return True when *issues* contains at least one error."""
    return any(getattr(issue, "severity", "") == "error"
               for issue in (issues or []))


# --------------------------------------------------------------------------- #
# Preflight
# --------------------------------------------------------------------------- #


def preflight(options: EncodeOptions, probe: ProbeInfo,
              ffmpeg_encoders=None, dovi_encoder_supported=None, *,
              capabilities=None, avisynth_dependency=_UNSET,
              x265_hdr10plus_supported=None, binaries=None) -> List[PreflightIssue]:
    """Return actionable issues without starting an external process."""
    issues: List[PreflightIssue] = []

    def add(severity, code, message, fix=""):
        issues.append(PreflightIssue(severity, code, message, fix))

    bluray = getattr(options, "bluray", None)
    bluray_enabled = bool(getattr(bluray, "enabled", False)) if bluray else False
    if bluray_enabled:
        bluray_path = getattr(bluray, "path", "")
        if not bluray_path or not os.path.exists(bluray_path):
            add("error", "missing-input",
                "The Blu-ray source does not exist.")
        if not bluray_path or not is_bluray_path(bluray_path):
            add("error", "invalid-bluray",
                "Choose a Blu-ray ISO or a folder containing BDMV.")
        if getattr(options, "avisynth", None) is not None and \
                getattr(options.avisynth, "enabled", False) and \
                not getattr(options.avisynth, "script_path", ""):
            add("error", "bluray-generated-avs",
                "AviSynth cannot generate a source automatically from a Blu-ray playlist.",
                "Select a script that opens a concrete playlist stream.")
    else:
        inputfile = str(getattr(options, "inputfile", "") or "")
        if not inputfile or not os.path.exists(inputfile):
            add("error", "missing-input", "The input file does not exist.")
            return _finalize_issues(issues)
        if os.path.isdir(inputfile):
            add("error", "input-is-directory",
                "The selected input is a directory, not a media file.",
                "Choose a media file or enable Blu-ray input for a BDMV folder.")

    mode = str(getattr(options, "mode", "") or "")
    nomux = bool(getattr(options, "nomux", False))
    outputfile = str(getattr(options, "outputfile", "") or "").strip()
    if not outputfile and getattr(options, "output_base", "") and \
            getattr(options, "container", ""):
        outputfile = (f"{options.output_base}.{options.container}")
    if not nomux and not outputfile:
        add("error", "missing-output",
            "Choose an output file before encoding.")

    # --- output path checks ------------------------------------------------
    container = ""
    if outputfile:
        suffix = Path(outputfile).suffix.lower().lstrip(".")
        if suffix:
            container = suffix
        else:
            container = str(getattr(options, "container", "") or "").lower().lstrip(".")
        if container == "m4v":
            container = "mp4"
        elif container in ("mpegts", "m2ts", "m2t"):
            container = "ts"
        if not container and getattr(options, "container", ""):
            container = str(options.container).lower().lstrip(".")
        parent = None
        if os.path.isdir(outputfile):
            add("error", "output-is-directory",
                "The output path is a directory; choose a file name.",
                "Enter a file name such as output.mkv.")
        else:
            parent = os.path.dirname(os.path.abspath(outputfile)) or os.getcwd()
            if not os.path.exists(parent):
                add("error", "missing-output-dir",
                    f"The output folder does not exist: {parent}",
                    "Create the folder or choose an existing destination.")
            elif not os.path.isdir(parent):
                add("error", "invalid-output-dir",
                    f"The output parent is not a folder: {parent}")
            elif not os.access(parent, os.W_OK | os.X_OK):
                add("error", "output-dir-not-writable",
                    f"The output folder is not writable: {parent}",
                    "Choose a folder where you have write permission.")
        input_for_compare = ""
        if not bluray_enabled:
            input_for_compare = str(getattr(options, "inputfile", "") or "")
        if input_for_compare and _same_path(outputfile, input_for_compare):
            add("error", "output-same-as-input",
                "The output file must be different from the input file.",
                "Choose another output name or destination folder.")

        # Optional low-disk-space estimate for bitrate modes.
        if container and parent and os.path.isdir(parent):
            try:
                duration = float(getattr(probe, "duration", 0) or 0)
            except (TypeError, ValueError):
                duration = 0.0
            bitrate = _as_int(getattr(options, "bitrate", 0), 0)
            if duration > 0 and bitrate > 0 and mode in (
                    "1-pass bitrate", "2-pass bitrate"):
                total_kbps = bitrate
                for row in getattr(options, "audio", []) or []:
                    if not getattr(row, "enabled", False):
                        continue
                    if str(getattr(row, "codec", "")).strip().lower() == "copy":
                        continue
                    total_kbps += max(0, _as_int(getattr(row, "bitrate", 0), 0))
                estimated = int(duration * (total_kbps + 128) * 1000 / 8)
                try:
                    free = shutil.disk_usage(parent).free
                    if estimated > free:
                        add("warning", "low-disk-space",
                            "Estimated output size exceeds the free space on the destination drive.",
                            "Free some disk space or choose another destination.")
                except (OSError, ValueError):
                    pass

    # --- capability resolution --------------------------------------------
    def cap_value(key, fallback=None):
        if capabilities is not None and _cap_has(capabilities, key):
            return _cap_get(capabilities, key, fallback)
        return fallback

    encoders = ffmpeg_encoders
    if encoders is None and capabilities is not None and \
            _cap_has(capabilities, "ffmpeg_encoders"):
        encoders = _cap_get(capabilities, "ffmpeg_encoders")
    if dovi_encoder_supported is None and capabilities is not None and \
            _cap_has(capabilities, "dovi_encoder_supported"):
        dovi_encoder_supported = _cap_get(capabilities, "dovi_encoder_supported")
    if x265_hdr10plus_supported is None and capabilities is not None and \
            _cap_has(capabilities, "x265_hdr10plus_supported"):
        x265_hdr10plus_supported = _cap_get(
            capabilities, "x265_hdr10plus_supported")
    filters_cap = _UNSET
    formats_cap = _UNSET
    demuxers_cap = _UNSET
    if capabilities is not None:
        if _cap_has(capabilities, "filters"):
            filters_cap = _cap_get(capabilities, "filters")
        if _cap_has(capabilities, "formats"):
            formats_cap = _cap_get(capabilities, "formats")
        if _cap_has(capabilities, "demuxers"):
            demuxers_cap = _cap_get(capabilities, "demuxers")
    cap_binaries = cap_value("binaries", None)
    if binaries is not None:
        cap_binaries = binaries

    # --- basic mode / probe checks ----------------------------------------
    has_video = bool(getattr(probe, "has_video", False))
    batch = bool(getattr(options, "batch", False))
    if not has_video and mode not in ("Audio only",) and not batch:
        add("error", "missing-video",
            "The selected mode needs a video stream.")

    avisynth_active_flag = avisynth_active(options)
    if mode == "Remux (copy all)" and avisynth_active_flag:
        add("error", "avisynth-remux",
            "AviSynth changes the video and cannot be used with remux-copy.",
            "Choose an encoding mode.")

    # AviSynth script / plugins / dependency.
    av = getattr(options, "avisynth", None)
    av_script = str(getattr(av, "script_path", "") or "") if av else ""
    if avisynth_active_flag and av_script and not os.path.exists(av_script):
        add("error", "missing-avs",
            "The selected AviSynth script does not exist.")
    plugin_paths = list(getattr(av, "plugin_paths", []) or []) if av and \
        avisynth_active_flag else []
    if avisynth_active_flag and plugin_paths:
        missing_plugins = [p for p in plugin_paths if not os.path.exists(p)]
        if missing_plugins:
            add("error", "missing-avs-plugin",
                f"AviSynth plugin missing: {Path(missing_plugins[0]).name}",
                "Install it or remove it from the plugin list.")
    dependency = _UNSET
    if capabilities is not None and _cap_has(capabilities, "avisynth_dependency"):
        dependency = _cap_get(capabilities, "avisynth_dependency")
    if avisynth_dependency is not _UNSET:
        dependency = avisynth_dependency
    if dependency and avisynth_active_flag and dependency is not _UNSET:
        library, plugin = (dependency if isinstance(dependency, (tuple, list))
                           and len(dependency) >= 2 else
                           (str(dependency), "AviSynth plugin"))
        add("error", "missing-avs-dependency",
            f"AviSynth plugin {plugin} needs missing library {library}.",
            "Install the package providing the library or remove the "
            "plugin from the AviSynth directory.")
    if avisynth_active_flag and demuxers_cap is not _UNSET and \
            demuxers_cap is not None and "avisynth" not in set(demuxers_cap):
        add("error", "missing-avisynth-demuxer",
            "This FFmpeg build does not include the AviSynth demuxer.",
            "Install a full FFmpeg build with AviSynth support or disable AviSynth.")

    # --- trim / framerate -------------------------------------------------
    trim_start_s, start_ok = _parse_time_value(getattr(options, "trim_start", ""))
    trim_end_s, end_ok = _parse_time_value(getattr(options, "trim_end", ""))
    if not start_ok:
        add("error", "invalid-trim",
            "Trim start must be a valid time (HH:MM:SS(.ms)) or a positive number of seconds.",
            "For example 00:01:30 or 90.")
    if not end_ok:
        add("error", "invalid-trim",
            "Trim end must be a valid time (HH:MM:SS(.ms)) or a positive number of seconds.",
            "For example 00:02:00 or 120.")
    if start_ok and end_ok and trim_start_s is not None and trim_end_s is not None:
        if trim_end_s <= trim_start_s:
            add("error", "trim-range",
                "Trim end must be greater than trim start.",
                "Set an end time after the start time.")
    framerate = str(getattr(options, "framerate", "automatic") or "").strip()
    if framerate and framerate.lower() != "automatic":
        valid_fps = False
        if re.fullmatch(r"\d+(?:\.\d+)?", framerate):
            valid_fps = float(framerate) > 0
        elif re.fullmatch(r"\d+\s*/\s*\d+", framerate):
            num, den = framerate.split("/", 1)
            try:
                valid_fps = int(den.strip()) > 0 and int(num.strip()) > 0
            except ValueError:
                valid_fps = False
        if not valid_fps:
            add("error", "invalid-framerate",
                f"Invalid frame rate: {framerate}",
                "Use 'automatic', a positive number such as 23.976, or a fraction such as 24000/1001.")

    # --- video dimensions / crop / parity ---------------------------------
    resize = bool(getattr(options, "resize", True))
    width = _as_int(getattr(options, "width", 0), 0)
    height = _as_int(getattr(options, "height", 0), 0)
    crop_l = _as_int(getattr(options, "crop_l", 0), 0)
    crop_r = _as_int(getattr(options, "crop_r", 0), 0)
    crop_t = _as_int(getattr(options, "crop_t", 0), 0)
    crop_b = _as_int(getattr(options, "crop_b", 0), 0)
    crop_active = any((crop_l, crop_r, crop_t, crop_b))
    if width < 0 or height < 0:
        add("error", "invalid-dimensions",
            "Output width and height must be positive when set.")
    if min(crop_l, crop_r, crop_t, crop_b) < 0:
        add("error", "invalid-crop",
            "Crop values cannot be negative.")
    if resize and ((width > 0) != (height > 0)):
        add("warning", "incomplete-dimensions",
            "Only one of width/height is set; the resize filter needs both to scale.",
            "Set both width and height or clear the single value.")
    if crop_active and not resize:
        add("warning", "crop-without-resize",
            "Crop values are ignored while resizing is disabled.",
            "Enable resizing or clear the crop fields.")

    probe_w = _as_int(getattr(probe, "vwidth", 0), 0)
    probe_h = _as_int(getattr(probe, "vheight", 0), 0)
    crop_fits = True
    if probe_w > 0 and probe_h > 0 and crop_active:
        if crop_l + crop_r >= probe_w or crop_t + crop_b >= probe_h:
            crop_fits = False
            add("error", "crop-too-large",
                f"Crop values exceed the source size ({probe_w}x{probe_h}).",
                "Reduce the crop values so some video remains.")
    crop_w = max(1, probe_w - crop_l - crop_r) if probe_w > 0 else 0
    crop_h = max(1, probe_h - crop_t - crop_b) if probe_h > 0 else 0
    scale_active = bool(
        resize and width > 0 and height > 0 and
        ((probe_w > 0 and width != probe_w) or
         (probe_h > 0 and height != probe_h) or
         (probe_w <= 0 or probe_h <= 0)))
    final_w = width if (width > 0 and height > 0) else crop_w
    final_h = height if (width > 0 and height > 0) else crop_h
    geometry_changed = bool(
        resize and (crop_active or scale_active))
    if geometry_changed and crop_fits and final_w > 0 and final_h > 0:
        if final_w % 2 or final_h % 2:
            add("warning", "odd-dimensions",
                f"Output size {final_w}x{final_h} is not even; many 4:2:0 encoders require even dimensions.",
                "Round the width and height to a multiple of 2.")
        mod = _as_int(getattr(options, "mod", 16), 16)
        if mod > 2 and (final_w % mod or final_h % mod):
            add("warning", "dimension-modulus",
                f"Output size {final_w}x{final_h} is not a multiple of {mod}.",
                f"Round the dimensions to a multiple of {mod} for best encoder compatibility.")

    # --- audio gain / normalization --------------------------------------
    gain = _as_int(getattr(options, "gain", 0), 0)
    normalize = bool(getattr(options, "normalize", False))
    if gain and normalize:
        add("warning", "gain-normalize",
            "Audio gain and loudness normalization are mutually exclusive; gain takes precedence.",
            "Disable one of the two options.")
    if normalize or any(getattr(options, name, None) is not None
                        for name in ("loudnorm_i", "loudnorm_tp", "loudnorm_lra")):
        checks = (
            ("loudnorm_i", -70.0, -5.0, "integrated loudness"),
            ("loudnorm_tp", -9.0, 0.0, "true peak"),
            ("loudnorm_lra", 1.0, 50.0, "loudness range"),
        )
        for attr, low, high, label in checks:
            value = getattr(options, attr, None)
            if value is None:
                continue
            try:
                number = float(value)
            except (TypeError, ValueError):
                add("error", "invalid-loudnorm-target",
                    f"Invalid loudnorm {label} value: {value}")
                continue
            if not (low <= number <= high):
                add("error", "invalid-loudnorm-target",
                    f"Loudnorm {label} must be between {low:g} and {high:g} (got {number:g}).",
                    "Use the default targets or a value inside the valid range.")

    # --- effective family / HDR ------------------------------------------
    preset = getattr(options, "preset", {}) or {}
    base_family = str(preset.get("family", "x264") or "x264")
    hdr_mode = str(getattr(options, "hdr_mode", "Auto (match source)") or "")
    hdr_hard = hdr_mode in HARD_HDR_MODES
    hdr_on = _hdr_active(options, probe)
    tone_map = hdr_mode == TONE_MAP_MODE
    is_copy_mode = mode in ("Copy video", "Remux (copy all)", "Audio only")
    effective_family = base_family
    if not is_copy_mode:
        if hdr_on and base_family not in SUPPORTED_HDR_FAMILIES:
            effective_family = "x265"
        if mode == "Copy video" or (base_family == "copy" and mode not in ("Remux (copy all)", "Audio only")):
            effective_family = "copy"
    else:
        if mode == "Copy video":
            effective_family = "copy"

    selected_encoder = str(
        getattr(options, "video_encoder", "") or
        preset.get("encoder", "") or "").strip()
    raw_tokens = _extract_rawargs_tokens(preset)
    raw_encoder = _rawargs_encoder(raw_tokens)
    hw = getattr(options, "hw", None)
    external_video = str(getattr(options, "external_video_encoder", "") or "")

    # --- hardware decode / filters / quality metrics ---------------------
    hwaccel = str(getattr(options, "hwaccel", "") or "").strip().lower()
    if hwaccel not in VALID_HWACCEL:
        add("error", "invalid-hwaccel",
            f"Invalid hardware acceleration mode: {hwaccel}",
            "Choose auto, cuda, qsv, vaapi, d3d11va, dxva2, videotoolbox, vulkan or leave empty.")
    elif hwaccel:
        if avisynth_active_flag:
            add("warning", "hwaccel-avisynth",
                "Hardware decoding is not used with AviSynth processing: AviSynth supplies software frames.",
                "Set hwaccel to None/Auto or disable AviSynth.")
        if external_video:
            add("info", "hwaccel-external-encoder",
                "Hardware decoding produces a software frame pipeline for the external video encoder.",
                "Verify that the external encoder accepts the decoded frames, or disable hwaccel.")
        if external_video and str(getattr(options, "external_video_encoder", "")).lower() == "x264":
            hdr_requested = (
                options.hdr_mode in ("HDR10 (BT.2020 / PQ)", "HLG (BT.2020 / HLG)",
                                     "HDR10+ (dynamic metadata)",
                                     "Dolby Vision (source RPU)") or
                (options.hdr_mode == "Auto (match source)" and
                 getattr(probe, "source_hdr_info", None)))
            if hdr_requested:
                add("warning", "external-hdr-sdr",
                    "External x264 encodes 8-bit SDR and does not preserve HDR metadata.",
                    "Use external x265, FFmpeg x265/AV1, or set HDR mode to SDR tone map.")
        if mode == "Remux (copy all)":
            add("warning", "hwaccel-ignored-remux",
                "Hardware decoding options are ignored in Remux (copy all) mode.",
                "Use an encoding mode or clear hwaccel.")
        elif mode == "Audio only":
            add("warning", "hwaccel-ignored-audio",
                "Hardware decoding options are ignored in Audio only mode.",
                "Use a video encoding mode or clear hwaccel.")

    denoise = str(getattr(options, "denoise", "off") or "off").strip().lower()
    if denoise not in VALID_DENOISE:
        add("error", "invalid-denoise",
            f"Invalid denoise preset: {denoise}",
            "Use off, light, medium or strong.")
    denoise_active = denoise in ("light", "medium", "strong")
    deband_active = bool(getattr(options, "deband", False))
    lut_path = str(getattr(options, "lut_path", "") or "").strip()
    lut_active = bool(lut_path)
    if lut_active:
        if not os.path.exists(lut_path):
            add("error", "missing-lut",
                f"LUT file does not exist: {lut_path}",
                "Choose an existing .cube LUT file or clear the LUT path.")
        elif not os.path.isfile(lut_path):
            add("error", "invalid-lut",
                f"LUT path is not a file: {lut_path}",
                "Choose a .cube LUT file.")
        elif not os.access(lut_path, os.R_OK):
            add("error", "invalid-lut",
                f"LUT file is not readable: {lut_path}",
                "Check file permissions or choose another LUT file.")
        else:
            try:
                with open(lut_path, "rb"):
                    pass
            except OSError:
                add("error", "invalid-lut",
                    f"LUT file is not readable: {lut_path}",
                    "Check file permissions or choose another LUT file.")
        if Path(lut_path).suffix.lower() != ".cube":
            add("warning", "lut-extension",
                "LUT files usually use the .cube extension.",
                "Use a .cube 3D LUT if FFmpeg fails to load this file.")
    ffmpeg_filters_used = _ffmpeg_video_filters_used(options)
    if denoise_active and mode in ("Copy video", "Remux (copy all)"):
        add("warning", "denoise-copy-mode",
            "Denoise is a video filter and is ignored in copy/remux modes.",
            "Disable denoise or choose a re-encoding mode.")
    if deband_active and mode in ("Copy video", "Remux (copy all)"):
        add("warning", "deband-copy-mode",
            "Deband is a video filter and is ignored in copy/remux modes.",
            "Disable deband or choose a re-encoding mode.")
    if lut_active and mode in ("Copy video", "Remux (copy all)"):
        add("warning", "lut-copy-mode",
            "A LUT is a video filter and is ignored in copy/remux modes.",
            "Clear the LUT path or choose a re-encoding mode.")
    if (denoise_active or deband_active or lut_active) and not ffmpeg_filters_used:
        add("warning", "avisynth-script-filters",
            "Denoise, deband and LUT are FFmpeg video filters and will not be applied when AviSynth owns the filter chain.",
            "Use the AviSynth filter mode that also runs FFmpeg filters (Both/GUI filters) or add the filter to the AviSynth script.")

    quality_metric = str(getattr(options, "quality_metric", "") or "").strip().lower()
    if quality_metric not in VALID_QUALITY_METRICS:
        add("error", "invalid-quality-metric",
            f"Invalid quality metric: {quality_metric}",
            "Use ssim, psnr, vmaf or leave empty.")
    elif quality_metric and filters_cap is not _UNSET and filters_cap is not None:
        metric_filter = QUALITY_METRIC_FILTERS[quality_metric]
        if metric_filter not in set(filters_cap):
            add("error", "missing-quality-filter",
                f"FFmpeg filter '{metric_filter}' is required for the {quality_metric.upper()} quality metric but is not available.",
                f"Install an FFmpeg build with {metric_filter} support or choose another quality metric.")

    adaptive_raw = getattr(options, "adaptive_crf_target", 95.0)
    try:
        adaptive_target = float(adaptive_raw)
    except (TypeError, ValueError):
        add("error", "invalid-adaptive-crf-target",
            f"Invalid adaptive CRF target: {adaptive_raw}",
            "Use a number greater than 0 and at most 100.")
    else:
        if adaptive_target <= 0 or adaptive_target > 100:
            add("error", "invalid-adaptive-crf-target",
                f"Adaptive CRF target must be greater than 0 and at most 100 (got {adaptive_target:g}).",
                "Enter a value between 1 and 100.")

    # --- container / video codec compatibility ---------------------------
    if outputfile and not nomux and mode not in ("Remux (copy all)", "Audio only"):
        if container in ("mp4", "mov", "avi", "mkv") and \
                effective_family not in ("copy",):
            problem = _video_container_issue(effective_family, container)
            if problem:
                severity, message, fix = problem
                add(severity, "container-codec", message, fix)
        if container == "webm" and effective_family not in WEBM_VIDEO_FAMILIES:
            add("error", "codec-webm",
                f"Video codec family '{effective_family}' cannot be stored in WebM; use VP9 or AV1.",
                "Select the VP9/AV1 profile or use MKV/MP4.")
        if container == "ts" and effective_family not in TS_VIDEO_FAMILIES:
            add("error", "codec-ts",
                f"Video codec family '{effective_family}' cannot be stored in MPEG-TS; use H.264, H.265 or MPEG-2.",
                "Select an H.264/H.265/MPEG-2 profile or use MKV/MP4.")

    # --- audio validation -------------------------------------------------
    suffix_container = container
    files_copy_mode = mode == "Remux (copy all)"
    if not files_copy_mode:
        known_codec_keys = _known_audio_codec_keys()
        audio_tracks = getattr(probe, "audio_tracks", []) or []
        for row_index, row in enumerate(getattr(options, "audio", []) or []):
            if not getattr(row, "enabled", False):
                continue
            raw_codec = str(getattr(row, "codec", "") or "").strip()
            if not raw_codec:
                add("error", "missing-audio-codec",
                    f"Audio track {row_index + 1} has no codec selected.",
                    "Choose a codec such as AAC, AC-3 or Copy.")
                continue
            codec_key = _audio_codec_key(raw_codec)
            if codec_key not in known_codec_keys:
                add("warning", "unknown-audio-codec",
                    f"Unknown audio codec '{raw_codec}' selected for track {row_index + 1}.",
                    "Choose a supported codec such as AAC, MP3, FLAC, Vorbis, AC-3 or Copy.")
            tool = str(getattr(row, "encoder", "") or "ffmpeg").strip().lower()
            if tool != "ffmpeg":
                audio_tools = getattr(options, "audio_tools", {}) or {}
                tool_path = (audio_tools.get(getattr(row, "encoder", "")) or
                             audio_tools.get(tool) or
                             audio_tools.get(tool.upper()) or
                             _cap_binary(cap_binaries, tool) or
                             tool)
                if not _tool_available(tool_path):
                    add("error", "missing-audio-tool",
                        f"External audio encoder {tool} is not installed.",
                        "Install it or choose FFmpeg as the audio encoder.")
            source_codec = ""
            track_index = _as_int(getattr(row, "input_index", -1), -1)
            if 0 <= track_index < len(audio_tracks):
                audio_track = audio_tracks[track_index] or {}
                source_codec = str(
                    audio_track.get("codec_name") or
                    audio_track.get("codec") or "").lower()
            is_copy = codec_key == "copy"
            if is_copy:
                output_key = _audio_codec_key(source_codec) if source_codec else "copy"
            else:
                output_key = codec_key
                if tool == "oggenc":
                    output_key = "vorbis"
                elif tool == "lame":
                    output_key = "mp3"
                elif tool == "faac":
                    output_key = "aac"
            if suffix_container == "mp4":
                if output_key == "vorbis":
                    add("error", "vorbis-mp4",
                        "Ogg/Vorbis audio is not compatible with MP4.",
                        "Use MKV or choose AAC.")
                elif is_copy and output_key in MP4_INCOMPATIBLE_COPY_AUDIO:
                    shown = source_codec or "this"
                    add("error", "incompatible-audio-copy",
                        f"Audio track {track_index + 1}: {shown} audio cannot be stream-copied into MP4.",
                        "Use MKV, or re-encode the track to AAC/AC-3/E-AC-3.")
                elif output_key == "flac":
                    add("error", "flac-mp4",
                        "FLAC audio is not compatible with MP4.",
                        "Use MKV or choose AAC/AC-3.")
                elif output_key == "opus":
                    add("warning", "opus-mp4",
                        "Opus in MP4 is experimental and not widely supported.",
                        "Use MKV for Opus audio.")
                elif output_key in MP4_INCOMPATIBLE_AUDIO:
                    add("error", "incompatible-audio-mp4",
                        f"Audio codec '{output_key}' is not compatible with MP4.",
                        "Use MKV or choose AAC/AC-3/E-AC-3.")
            elif suffix_container == "webm":
                if output_key not in WEBM_AUDIO_CODECS:
                    shown = source_codec if is_copy and source_codec else output_key
                    add("error", "audio-webm",
                        f"Audio track {track_index + 1}: '{shown}' audio is not compatible with WebM; only Opus or Vorbis are supported.",
                        "Re-encode to Opus/Vorbis or select MKV/MP4.")
            elif suffix_container == "ts":
                if is_copy:
                    if not source_codec:
                        add("warning", "audio-ts",
                            f"Audio track {track_index + 1}: cannot verify the copied audio codec for MPEG-TS.",
                            "Use AAC, MP3, AC-3, E-AC-3 or MP2 for MPEG-TS output.")
                    elif output_key in TS_AUDIO_WARN_CODECS:
                        add("warning", "audio-ts",
                            f"Audio track {track_index + 1}: {source_codec} in MPEG-TS has limited player compatibility.",
                            "Prefer AAC, AC-3/E-AC-3, MP3 or MP2 for MPEG-TS output.")
                    elif output_key not in TS_AUDIO_CODECS:
                        add("error", "audio-ts",
                            f"Audio track {track_index + 1}: {source_codec or output_key} audio is not compatible with MPEG-TS.",
                            "Re-encode to AAC, AC-3/E-AC-3, MP3 or MP2, or select MKV.")
                elif output_key in TS_AUDIO_WARN_CODECS:
                    add("warning", "audio-ts",
                        f"Audio track {track_index + 1}: {output_key} in MPEG-TS has limited player compatibility.",
                        "Prefer AAC, AC-3/E-AC-3, MP3 or MP2 for MPEG-TS output.")
                elif output_key not in TS_AUDIO_CODECS:
                    add("error", "audio-ts",
                        f"Audio track {track_index + 1}: audio codec '{output_key}' is not compatible with MPEG-TS.",
                        "Re-encode to AAC, AC-3/E-AC-3, MP3 or MP2, or select MKV.")
            if is_copy:
                channels = str(getattr(row, "channels", "original") or "original")
                sampling = str(getattr(row, "sampling", "auto") or "auto")
                if channels.lower() not in ("original", "auto", "") or \
                        sampling.lower() not in ("original", "auto", ""):
                    add("warning", "copy-audio-settings-ignored",
                        f"Audio track {track_index + 1} is stream-copied; channel/sampling overrides will be ignored.",
                        "Select a re-encoding codec to apply channel or sample-rate changes.")

    # Remux copies every stream untouched, so probe-level container
    # incompatibilities must be reported even without explicit track rows.
    if files_copy_mode and suffix_container in ("mp4", "mov", "avi",
                                                "webm", "ts"):
        for index, track in enumerate(getattr(probe, "subtitle_tracks", []) or []):
            codec = str((track or {}).get("codec_name", "") or "").lower()
            if _is_bitmap_subtitle(codec):
                kind = "Blu-ray PGS" if "pgs" in codec else "bitmap"
                if suffix_container == "mp4":
                    add("error", "bitmap-mp4",
                        f"{kind} subtitle track {index + 1} cannot be stored in an MP4 container.",
                        "Select MKV, or deselect this subtitle track before encoding.")
                elif suffix_container == "webm":
                    add("error", "sub-webm",
                        f"{kind} subtitle track {index + 1} cannot be stored in WebM; only WebVTT is supported.",
                        "Select MKV or burn the subtitle into the video.")
                elif suffix_container == "ts":
                    add("error", "sub-ts",
                        f"{kind} subtitle track {index + 1} cannot be stored as a soft subtitle in MPEG-TS.",
                        "Select MKV or burn the subtitle into the video.")
                else:
                    add("error", "bitmap-container",
                        f"{kind} subtitle track {index + 1} cannot be stored in {suffix_container.upper()}.",
                        "Select MKV, or deselect this subtitle track before encoding.")
            elif suffix_container == "webm" and codec not in ("webvtt", "vtt"):
                add("error", "sub-webm",
                    f"Subtitle track {index + 1} ({codec}) cannot be stored in WebM; only WebVTT is supported.",
                    "Select MKV or burn the subtitle into the video.")
            elif suffix_container == "ts" and not _is_bitmap_subtitle(codec):
                add("error", "sub-ts",
                    f"Subtitle track {index + 1} ({codec}) cannot be stored as a soft subtitle in MPEG-TS.",
                    "Select MKV or burn the subtitle into the video.")
        if suffix_container == "mp4":
            for index, track in enumerate(getattr(probe, "audio_tracks", []) or []):
                codec = str((track or {}).get("codec_name", "") or "").lower()
                if _audio_codec_key(codec) in MP4_INCOMPATIBLE_COPY_AUDIO:
                    add("error", "incompatible-audio-copy",
                        f"Audio track {index + 1}: {codec} audio cannot be stream-copied into MP4.",
                        "Use MKV, or re-encode the track to AAC/AC-3/E-AC-3.")
        elif suffix_container == "webm":
            for index, track in enumerate(getattr(probe, "audio_tracks", []) or []):
                codec = _audio_codec_key(
                    (track or {}).get("codec_name", "") or
                    (track or {}).get("codec", "") or "")
                if codec not in WEBM_AUDIO_CODECS:
                    add("error", "audio-webm",
                        f"Audio track {index + 1}: '{codec or 'unknown'}' audio is not compatible with WebM.",
                        "Re-encode to Opus/Vorbis or select MKV.")
        elif suffix_container == "ts":
            for index, track in enumerate(getattr(probe, "audio_tracks", []) or []):
                codec = _audio_codec_key(
                    (track or {}).get("codec_name", "") or
                    (track or {}).get("codec", "") or "")
                if codec in TS_AUDIO_WARN_CODECS:
                    add("warning", "audio-ts",
                        f"Audio track {index + 1}: {codec} in MPEG-TS has limited player compatibility.",
                        "Prefer AAC, AC-3/E-AC-3, MP3 or MP2 for MPEG-TS output.")
                elif codec not in TS_AUDIO_CODECS:
                    add("error", "audio-ts",
                        f"Audio track {index + 1}: '{codec or 'unknown'}' audio is not compatible with MPEG-TS.",
                        "Re-encode to AAC, AC-3/E-AC-3, MP3 or MP2, or select MKV.")

    # Batch copies all subtitle tracks when muxing MP4.
    if batch and suffix_container in ("mp4", "m4v", "mov"):
        tracks = getattr(probe, "subtitle_tracks", []) or []
        for index, track in enumerate(tracks):
            codec = str((track or {}).get("codec_name", "") or "").lower()
            if _is_bitmap_subtitle(codec):
                kind = "Blu-ray PGS" if "pgs" in codec else "bitmap"
                add("error", "batch-bitmap-subtitles",
                    f"Batch copy mode cannot store {kind} subtitle track {index + 1} in {suffix_container.upper()}.",
                    "Choose MKV for batch output or disable subtitle copy.")

    # --- subtitle validation ---------------------------------------------
    subs = getattr(options, "subs", []) or []
    text_burn_count = 0
    burn_any = False
    for row_index, row in enumerate(subs):
        if not getattr(row, "enabled", False):
            continue
        codec = _subtitle_codec(probe, row)
        if codec is None:
            continue
        is_bitmap = _is_bitmap_subtitle(codec)
        burn = bool(getattr(row, "burn", False))
        track_number = _as_int(getattr(row, "input_index", row_index), row_index) + 1
        if burn:
            burn_any = True
            if is_bitmap:
                kind = "Blu-ray PGS" if "pgs" in codec else "bitmap"
                add("error", "bitmap-burn",
                    f"{kind} subtitle track {track_number} cannot be burned into the video.",
                    "Choose a text subtitle or use OCR first.")
            elif bluray_enabled:
                add("error", "bluray-burn",
                    f"Blu-ray subtitle track {track_number} cannot be burned into the video by this pipeline.",
                    "Choose a text subtitle or extract/OCR it first.")
            else:
                text_burn_count += 1
            continue
        if is_bitmap:
            kind = "Blu-ray PGS" if "pgs" in codec else "bitmap"
            if suffix_container in ("mp4", "m4v"):
                add("error", "bitmap-mp4",
                    f"{kind} subtitle track {track_number} cannot be stored in an MP4 container.",
                    "Select MKV, or deselect this subtitle track before encoding.")
            elif suffix_container in ("mov", "avi"):
                add("error", "bitmap-container",
                    f"{kind} subtitle track {track_number} cannot be stored in {suffix_container.upper()}.",
                    "Select MKV, or deselect this subtitle track before encoding.")
            elif suffix_container == "webm":
                add("error", "sub-webm",
                    f"{kind} subtitle track {track_number} cannot be stored in WebM; only WebVTT is supported.",
                    "Burn the subtitle into the video, convert to WebVTT or select MKV.")
            elif suffix_container == "ts":
                add("error", "sub-ts",
                    f"{kind} subtitle track {track_number} cannot be stored as a soft subtitle in MPEG-TS.",
                    "Select MKV or burn the subtitle into the video.")
        else:
            if suffix_container == "avi":
                add("error", "subtitle-avi",
                    f"Text subtitle track {track_number} cannot be stored in AVI.",
                    "Select MKV/MP4, burn the subtitle into the video, or deselect it.")
            elif suffix_container == "webm" and codec not in ("webvtt", "vtt"):
                add("error", "sub-webm",
                    f"Subtitle track {track_number} ({codec}) cannot be stored in WebM; only WebVTT is supported.",
                    "Burn the subtitle into the video, convert to WebVTT or select MKV.")
            elif suffix_container == "ts":
                add("error", "sub-ts",
                    f"Subtitle track {track_number} ({codec}) cannot be stored as a soft subtitle in MPEG-TS.",
                    "Select MKV or burn the subtitle into the video.")
            elif suffix_container == "mov" and codec != "mov_text":
                add("warning", "subtitle-mov-conversion",
                    f"Subtitle track {track_number} ({codec}) needs mov_text conversion for MOV.",
                    "Use MP4/MKV or burn the subtitle into the video.")
    if text_burn_count > 1:
        add("warning", "multiple-burn-subtitles",
            "Multiple text subtitle tracks are selected for burn-in; verify the result.",
            "Select only one burn-in subtitle track for predictable output.")
    if burn_any and mode in ("Remux (copy all)", "Audio only"):
        add("warning", "burn-ignored-mode",
            "Subtitle burn-in is ignored in the selected output mode.",
            "Choose an encoding mode to burn subtitles.")

    # --- encoder availability --------------------------------------------
    if mode not in ("Copy video", "Remux (copy all)", "Audio only"):
        enc_set = set(encoders) if encoders is not None else None
        if enc_set == set() and encoders is not None and \
                getattr(options, "available_encoders", _UNSET) is encoders:
            # The main window shares its available_encoders set with the
            # options object; an empty shared set means hardware/software
            # detection is still in progress rather than a known-empty FFmpeg.
            enc_set = None
        if enc_set is not None:
            if selected_encoder and selected_encoder != "copy" and \
                    selected_encoder not in enc_set:
                add("error", "missing-video-encoder",
                    f"Video encoder {selected_encoder} is not available in FFmpeg.")
            if raw_encoder and raw_encoder != "copy" and \
                    raw_encoder != selected_encoder and raw_encoder not in enc_set:
                add("error", "missing-video-encoder",
                    f"Video encoder {raw_encoder} is not available in FFmpeg.")
            if base_family == "x266" and not any(
                    name in enc_set for name in ("libvvenc", "libx266")):
                add("error", "missing-x266",
                    "The x266/VVC profile needs libvvenc or libx266 in FFmpeg.")
            if not selected_encoder and not raw_encoder and \
                    effective_family not in ("copy", "x266"):
                default_encoders = {
                    "x264": "libx264", "x265": "libx265",
                    "vp9": "libvpx-vp9", "av1": "libsvtav1",
                    "mpeg4": "mpeg4", "xvid": "libxvid",
                    "mpeg2": "mpeg2video", "wmv": "wmv2",
                    "prores": "prores_ks", "dnxhd": "dnxhd",
                    "ffv1": "ffv1",
                }
                default_encoder = default_encoders.get(effective_family)
                if default_encoder and default_encoder not in enc_set:
                    add("error", "missing-video-encoder",
                        f"Video encoder {default_encoder} is not available in FFmpeg.")

        # 2-pass / hardware warnings.
        if mode == "2-pass bitrate" and hw:
            add("warning", "hardware-two-pass",
                "Hardware encoding will be reduced to one pass.")
        av1_requested = (effective_family == "av1" or base_family == "av1" or
                         selected_encoder == "libsvtav1" or
                         raw_encoder == "libsvtav1")
        if mode == "2-pass bitrate" and av1_requested:
            av1_encoder = (raw_encoder if "av1" in raw_encoder else
                           (selected_encoder if "av1" in selected_encoder else
                            (preset.get("encoder") if preset.get("encoder") and
                             "av1" in str(preset.get("encoder")) else
                             ("libsvtav1" if effective_family == "av1" or
                              base_family == "av1" else ""))))
            if av1_encoder == "libsvtav1":
                add("warning", "av1-svt-two-pass",
                    "SVT-AV1 does not support 2-pass encoding; a single pass will be used.",
                    "Use Quality (CRF), 1-pass bitrate, or libaom-av1 for 2-pass.")

    # --- HDR checks -------------------------------------------------------
    if hdr_hard and mode not in ("Copy video", "Remux (copy all)", "Audio only"):
        if base_family not in SUPPORTED_HDR_FAMILIES:
            add("warning", "hdr-forced-encoder",
                f"HDR requires a 10-bit HEVC/AV1/VP9 encoder; the {base_family} profile will be forced to x265.",
                "Select an H.265/AV1/VP9 profile to keep the chosen encoder.")
    if hdr_mode == "HDR10+ (dynamic metadata)":
        meta = str(getattr(options, "hdr_meta", "") or "").strip()
        if not meta:
            add("warning", "missing-hdr10plus-metadata",
                "HDR10+ metadata file is not specified; static HDR10 will be encoded.",
                "Choose an HDR10+ JSON metadata file or select HDR10.")
        elif not os.path.isfile(meta) or os.path.getsize(meta) == 0:
            add("warning", "missing-hdr10plus-metadata",
                f"HDR10+ metadata file is missing or empty: {meta}",
                "Choose an existing non-empty HDR10+ JSON file or select HDR10.")
        if x265_hdr10plus_supported is False:
            add("warning", "hdr10plus-unsupported",
                "This x265 build does not support HDR10+ (dhdr10-info); static HDR10 will be encoded.",
                "Use a full x265 build with HDR10+ support or select HDR10.")

    # Dolby Vision.
    if hdr_mode == "Dolby Vision (source RPU)":
        source_dv = bool(getattr(probe, "source_dv", False))
        if source_dv and mode not in ("Remux (copy all)", "Audio only"):
            dovi_path = getattr(options, "dovi_tool", None) or \
                _cap_binary(cap_binaries, "dovi", "dovi_tool")
            if not _tool_available(dovi_path):
                add("warning", "dovi-tool-missing",
                    "dovi_tool is not installed: Dolby Vision RPU cannot be processed; static HDR10 fallback will be used.",
                    "Install dovi_tool from the FFmpeg tab or select HDR10.")
            else:
                if dovi_encoder_supported is False:
                    add("error", "unsupported-dovi-x265",
                        "The selected FFmpeg/libx265 build cannot inject a Dolby Vision RPU.",
                        "Install a Dolby Vision-enabled x265 build or use static HDR10.")
                if _dv_geometry_changed(options, probe):
                    add("error", "dovi-geometry-filters",
                        "Dolby Vision RPU cannot be used with resizing, cropping or deinterlacing: the RPU would no longer match the video.",
                        "Disable resize/crop/deinterlace for Dolby Vision, or use HDR10/HDR10+ and inject the RPU after resizing.")
        if base_family != "x265" and mode not in ("Remux (copy all)", "Audio only"):
            add("warning", "dovi-forced-x265",
                f"Dolby Vision requires x265; the {base_family} profile will be forced to x265.",
                "Select an H.265 profile.")

    # --- hardware acceleration checks ------------------------------------
    if hw and mode not in ("Copy video", "Remux (copy all)", "Audio only"):
        target_family = effective_family
        hw_encoder = (HW_ENCODERS.get((target_family, hw)) or
                      HW_ENCODERS.get((base_family, hw)))
        if not hw_encoder:
            add("warning", "hardware-family-unsupported",
                f"Hardware acceleration {hw} is not available for {base_family}; software encoding will be used.",
                "Select HW accel None or a supported codec/hardware combination.")
        else:
            available_hw = getattr(options, "available_encoders", None)
            missing_hw = False
            if available_hw:
                try:
                    missing_hw = hw_encoder not in set(available_hw)
                except TypeError:
                    missing_hw = False
            if encoders is not None and hw_encoder not in set(encoders):
                missing_hw = True
            if missing_hw:
                add("warning", "hardware-encoder-unavailable",
                    f"Hardware encoder {hw_encoder} is not available; software encoding will be used.",
                    "Select HW accel None or install a working hardware encoder.")
        if mode == "2-pass bitrate":
            add("warning", "hardware-two-pass",
                "Hardware encoding will be reduced to one pass.")
        if hdr_on:
            hdr_hw_capable = (
                hw in ("nvenc", "qsv", "vaapi") and
                effective_family in ("x265", "av1"))
            if not hdr_hw_capable:
                add("warning", "hardware-hdr",
                    "This HDR workflow will use software x265 instead of hardware.",
                    "Select a 10-bit capable hardware encoder or disable HW accel.")

    # --- video copy / remux / audio-only filters -------------------------
    ffmpeg_filters_used = _ffmpeg_video_filters_used(options)
    crop_effective = bool(resize and crop_active)
    filter_changes = bool(
        (crop_effective or scale_active or bool(getattr(options, "deinterlace", False))))
    if mode == "Copy video" or (base_family == "copy" and mode not in ("Remux (copy all)", "Audio only")):
        if filter_changes:
            add("error", "copy-video-filters",
                "Video filters (resize/crop/deinterlace) cannot be applied when copying the video stream (-c:v copy).",
                "Disable resize/crop/deinterlace or choose a re-encoding mode/profile.")
        if burn_any:
            add("error", "copy-video-burn",
                "Subtitle burn-in requires re-encoding and cannot be used with video copy.",
                "Disable burn-in or choose a re-encoding mode.")
        if hdr_hard or tone_map:
            add("error", "copy-video-hdr",
                "HDR conversion/tone-mapping requires re-encoding and cannot be used with video copy.",
                "Use Auto (match source) for stream copy or choose a re-encoding mode.")
        if avisynth_active_flag:
            add("error", "copy-video-avisynth",
                "AviSynth processing requires re-encoding and cannot be used with video copy.",
                "Choose an encoding mode or disable AviSynth.")
        if framerate and framerate.lower() != "automatic":
            add("warning", "copy-video-framerate",
                "Changing the frame rate is ignored when copying the video stream.",
                "Use a re-encoding mode to change the frame rate.")

    if mode == "Remux (copy all)":
        ignored = bool(getattr(options, "external_video_encoder", "") or
                       hw or getattr(options, "encoder_options", None) or
                       raw_tokens)
        if ignored:
            add("warning", "remux-ignored-settings",
                "Encoder and hardware settings are ignored in Remux (copy all) mode.",
                "Use an encoding mode if you want to re-encode.")
        if (filter_changes and not avisynth_active_flag) or burn_any or \
                gain or normalize or trim_start_s is not None or trim_end_s is not None:
            add("warning", "remux-filters-ignored",
                "Video filters, burn-in, audio filters and trimming are ignored in Remux (copy all) mode.",
                "Use an encoding mode to apply these options.")

    if mode == "Audio only":
        if filter_changes or burn_any or avisynth_active_flag:
            add("warning", "audio-only-filters-ignored",
                "Video filters, subtitle burn-in and AviSynth are ignored in Audio only mode.",
                "Use an encoding mode to process video.")
        if getattr(options, "gain", 0) and getattr(options, "normalize", False):
            pass  # already reported above

    # --- required FFmpeg filters / muxer / demuxer capabilities ----------
    if filters_cap is not _UNSET and filters_cap is not None:
        filters_available = set(filters_cap)

        def require_filter(name, reason):
            if name not in filters_available:
                add("error", "missing-filter",
                    f"FFmpeg filter '{name}' is required for {reason} but is not available.",
                    "Install a full FFmpeg build with libass/zimg/tonemap filters.")

        if mode not in ("Copy video", "Remux (copy all)", "Audio only"):
            if tone_map:
                require_filter("zscale", "SDR tone mapping")
                require_filter("tonemap", "SDR tone mapping")
            if text_burn_count:
                require_filter("subtitles", "subtitle burn-in")
            if hw in ("qsv", "vaapi"):
                require_filter("hwupload", "hardware frame upload")
            if ffmpeg_filters_used:
                if crop_effective:
                    require_filter("crop", "cropping")
                if scale_active:
                    require_filter("scale", "resizing")
                if getattr(options, "deinterlace", False):
                    if "yadif" not in filters_available and \
                            "bwdif" not in filters_available:
                        add("error", "missing-filter",
                            "FFmpeg filter 'yadif' (or 'bwdif') is required for deinterlacing but is not available.",
                            "Install a full FFmpeg build with yadif/bwdif.")
    if formats_cap is not _UNSET and formats_cap is not None and \
            outputfile and not nomux and container in _CONTAINER_MUXERS:
        muxer = _CONTAINER_MUXERS[container]
        if muxer not in set(formats_cap):
            add("error", "missing-muxer",
                f"FFmpeg muxer '{muxer}' required for .{container} output is not available.",
                "Install a full FFmpeg build or choose another container.")

    # --- external video encoder ------------------------------------------
    external_video = str(getattr(options, "external_video_encoder", "") or "")
    if external_video and mode != "Remux (copy all)":
        external_binary = (getattr(options, "external_video_binary", "") or
                           external_video)
        if not _tool_available(external_binary) and \
                not _tool_available(_cap_binary(cap_binaries, external_video)):
            add("error", "missing-external-video-encoder",
                f"External video encoder {external_video} is not installed.",
                "Install it or select FFmpeg (internal).")

    # --- informational ----------------------------------------------------
    if not any(getattr(row, "enabled", False)
               for row in (getattr(options, "audio", []) or [])) and \
            mode not in ("Audio only", "Remux (copy all)"):
        add("info", "no-audio", "The output will contain no audio.")

    return _finalize_issues(issues)


def _dv_geometry_changed(options, probe) -> bool:
    if bool(getattr(options, "deinterlace", False)):
        return True
    if not bool(getattr(options, "resize", True)):
        return False
    if any(_as_int(getattr(options, name, 0), 0)
           for name in ("crop_l", "crop_r", "crop_t", "crop_b")):
        return True
    width = _as_int(getattr(options, "width", 0), 0)
    height = _as_int(getattr(options, "height", 0), 0)
    probe_w = _as_int(getattr(probe, "vwidth", 0), 0)
    probe_h = _as_int(getattr(probe, "vheight", 0), 0)
    if width > 0 and (not probe_w or width != probe_w):
        return True
    if height > 0 and (not probe_h or height != probe_h):
        return True
    return False
