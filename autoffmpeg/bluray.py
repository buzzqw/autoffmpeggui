# -*- coding: utf-8 -*-
"""Blu-ray source discovery and libbluray command helpers."""

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path


@dataclass
class BlurayOptions:
    enabled: bool = False
    path: str = ""
    playlist: int = -1
    angle: int = 0
    chapter: int = 1


_PROTOCOL_RE = re.compile(r"^(?:bluray|bd|dvd):", re.I)


def is_bluray_path(path: str) -> bool:
    if not path:
        return False
    p = Path(path)
    return p.suffix.lower() == ".iso" or (p.is_dir() and
                                          (p / "BDMV").is_dir()) or \
        (p.is_dir() and p.name.upper() == "BDMV")


def bluray_root(path: str) -> str:
    raw = str(path or "").strip()
    if not raw:
        return ""
    # Examine with forward slashes so Windows-style paths are handled on all
    # platforms; preserve the drive/UNC prefix for the caller.
    probe = raw.replace("\\", "/")
    normalized = os.path.normpath(probe)
    if normalized == ".":
        normalized = ""
    trimmed = normalized.rstrip("/") or ("/" if normalized.startswith("/") else "")
    base = trimmed.rsplit("/", 1)[-1] if "/" in trimmed else trimmed
    if base.upper() == "BDMV":
        parent = trimmed.rsplit("/", 1)[0] if "/" in trimmed else ""
        if re.fullmatch(r"[A-Za-z]:", parent):
            parent = parent + "/"
        return parent or trimmed
    return normalized


def _normalize_bluray_path(path: str) -> str:
    raw = str(path or "").strip()
    if not raw:
        return ""
    # Preserve an already complete FFmpeg/libbluray URL (bluray:/bd:/dvd:).
    if _PROTOCOL_RE.match(raw):
        return raw
    root = bluray_root(raw)
    if not root:
        return ""
    root = root.replace("\\", "/")
    if re.match(r"^[A-Za-z]:/", root):
        # Windows drive path: C:\Movies -> C:/Movies (no leading slash).
        normalized = re.sub(r"/+", "/", root)
    elif root.startswith("//"):
        # UNC path: //server/share
        normalized = "//" + re.sub(r"/+", "/", root[2:])
    elif root.startswith("/"):
        normalized = re.sub(r"/+", "/", os.path.normpath(root))
    else:
        normalized = os.path.abspath(root).replace("\\", "/")
        normalized = re.sub(r"/+", "/", normalized)
    return normalized


def bluray_url(options: BlurayOptions) -> str:
    raw = str(options.path or "").strip()
    if _PROTOCOL_RE.match(raw):
        return raw
    normalized = _normalize_bluray_path(raw)
    if not normalized:
        return "bluray:"
    return "bluray:" + normalized


def bluray_input_options(options: BlurayOptions):
    args = []
    if options.playlist >= 0:
        args += ["-playlist", str(options.playlist)]
    if options.angle > 0:
        args += ["-angle", str(options.angle)]
    if options.chapter > 1:
        args += ["-chapter", str(options.chapter)]
    return args


def _bd_info_command(tool, path):
    cmd = [tool]
    # bd_info has no option parser; libbluray tools read the playlist path as
    # the sole positional argument. Some builds accept -nostdin for ffmpeg-
    # style front-ends, so only add it when using an ffmpeg-like tool.
    base = os.path.basename(str(tool or "")).lower()
    if base.startswith(("ffmpeg", "ffprobe")):
        cmd.append("-nostdin")
    cmd.append(bluray_root(path))
    return cmd


def scan_bluray(path: str, tool="bd_info"):
    """Return raw libbluray metadata for diagnostics and future title parsing."""
    if not path:
        return {"ok": False, "error": "Blu-ray path is empty", "raw": "",
                "titles": []}
    try:
        proc = subprocess.run(
            _bd_info_command(tool, path), capture_output=True, text=True,
            errors="replace", timeout=60, stdin=subprocess.DEVNULL)
    except subprocess.TimeoutExpired as exc:
        return {"ok": False,
                "error": f"{tool} timed out after {exc.timeout} seconds",
                "raw": "", "titles": []}
    except OSError as exc:
        return {"ok": False, "error": str(exc), "raw": "", "titles": []}
    raw = proc.stdout or proc.stderr or ""
    stderr = (proc.stderr or "").strip()
    error = stderr if proc.returncode != 0 else ""
    if proc.returncode != 0 and not error:
        error = f"{tool} exited with status {proc.returncode}"
    return {"ok": proc.returncode == 0, "error": error,
            "raw": raw, "titles": parse_bluray_info(raw)}


def parse_bluray_info(raw: str):
    """Parse common bd_info playlist lines without depending on one version."""
    titles = []
    current = None
    for line in (raw or "").splitlines():
        text = line.strip()
        if not text:
            continue
        playlist = re.search(
            r"(?:playlist|mpls)\s*(?:number|id)?\s*[:=#]?\s*(\d{3,5})",
            text, re.I)
        if not playlist:
            playlist = re.search(r"\b(\d{5})\.mpls\b", text, re.I)
        if playlist:
            if current:
                titles.append(current)
            current = {"playlist": int(playlist.group(1))}
            continue
        if current is None:
            continue
        duration = re.search(
            r"duration\s*[:=]?\s*([0-9]+(?::[0-9]{1,2}){0,2}"
            r"(?:[.,][0-9]+)?)", text, re.I)
        if duration and "duration" not in current:
            current["duration"] = duration.group(1).replace(",", ".")
        chapters = re.search(
            r"chapters?(?:\s+(?:count|number))?\s*[:=]?\s*(\d+)",
            text, re.I)
        if chapters:
            current["chapters"] = int(chapters.group(1))
        angles = re.search(
            r"angles?(?:\s+(?:count|number))?\s*[:=]?\s*(\d+)",
            text, re.I)
        if angles:
            current["angles"] = int(angles.group(1))
    if current:
        titles.append(current)
    return titles
