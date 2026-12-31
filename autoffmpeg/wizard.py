# -*- coding: utf-8 -*-
"""Guided job setup using the same controls as the main window."""

import os
from pathlib import Path

from PyQt6.QtWidgets import (
    QCheckBox, QFileDialog, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
    QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWizard, QWizardPage,
    QComboBox, QWidget,
)

from . import config as app_config
from .config import AUDIO_BITRATES, AUDIO_CODECS, AUDIO_ENCODERS
from .validation import has_blocking_issues, preflight

CHANNEL_CHOICES = [
    ("original", "original"), ("mono (1)", "1"),
    ("stereo (2)", "2"), ("5.1 (6)", "6"), ("7.1 (8)", "8"),
]

KNOWN_CONTAINER_SUFFIXES = {"mp4", "mkv", "mov", "avi", "webm", "ts"}


def container_choices():
    """Return ``(label, value)`` output container choices."""
    raw = getattr(app_config, "CONTAINERS", None)
    choices = []
    if isinstance(raw, (list, tuple)):
        for item in raw:
            if isinstance(item, (list, tuple)) and len(item) >= 2:
                label = str(item[0])
                value = str(item[1]).lower().lstrip(".")
            elif isinstance(item, str):
                label = item
                value = item.lower().lstrip(".")
            else:
                continue
            if value in ("mpegts", "m2ts"):
                value = "ts"
            choices.append((label, value))
    if choices:
        return choices
    return [
        ("MP4", "mp4"), ("MKV", "mkv"), ("MOV", "mov"), ("AVI", "avi"),
        ("WebM", "webm"), ("MPEG-TS", "ts"),
    ]


def device_profile_choices():
    """Return ``(name, values)`` pairs from ``config.DEVICE_PROFILES``."""
    raw = getattr(app_config, "DEVICE_PROFILES", None)
    choices = []
    if isinstance(raw, dict):
        for name, values in raw.items():
            if isinstance(values, dict):
                choices.append((str(name), dict(values)))
    return choices


def quality_range_for_family(family: str):
    """Return ``(min, max, label, tooltip)`` for a profile family."""
    family = (family or "").lower()
    if family in ("x264", "x265", "x266"):
        return (0, 51, "Quality:",
                "CRF quality; lower values mean higher quality.")
    if family in ("vp9", "av1"):
        return (0, 63, "Quality:",
                "CRF quality; lower values mean higher quality.")
    return (2, 31, "Quality:",
            "Qscale quality; lower values mean higher quality.")


def _detect_family(text: str) -> str:
    try:
        from .core import detect_family
        return detect_family(text or "")
    except Exception:
        lowered = (text or "").lower()
        for needle, family in (
                ("x266", "x266"), ("vvc", "x266"), ("libvvenc", "x266"),
                ("av1", "av1"), ("vp9", "vp9"), ("x265", "x265"),
                ("h.265", "x265"), ("hevc", "x265"), ("x264", "x264"),
                ("h.264", "x264"), ("prores", "prores"), ("dnx", "dnxhd"),
                ("ffv1", "ffv1"), ("mpeg-2", "mpeg2"), ("mpeg2", "mpeg2"),
                ("wmv", "wmv"), ("xvid", "xvid"), ("mpeg-4", "mpeg4"),
                ("mpeg4", "mpeg4"), ("copy video", "copy")):
            if needle in lowered:
                return family
        return "x264"


def profile_family(window, name: str) -> str:
    sources = getattr(window, "preset_sources", None)
    if isinstance(sources, dict):
        entry = sources.get(name)
        if isinstance(entry, dict) and entry.get("family"):
            return str(entry["family"])
    current_fn = getattr(window, "current_preset", None)
    cmb = getattr(window, "cmb_preset", None)
    current_name = _combo_text(cmb) if cmb is not None else ""
    if callable(current_fn) and (not name or name == current_name):
        try:
            preset = current_fn()
            if isinstance(preset, dict) and preset.get("family"):
                return str(preset["family"])
        except Exception:
            pass
    return _detect_family(name)


def format_source_summary(probe, path: str = "", audio_count=None,
                          subtitle_count=None) -> str:
    """Build a compact source summary for the wizard."""
    duration = float(getattr(probe, "duration", 0) or 0)
    if duration >= 3600:
        duration_text = f"{duration / 3600:.2f} h"
    elif duration >= 60:
        duration_text = f"{duration / 60:.1f} min"
    else:
        duration_text = f"{duration:.1f} s"
    if getattr(probe, "has_video", False):
        width = int(getattr(probe, "vwidth", 0) or 0)
        height = int(getattr(probe, "vheight", 0) or 0)
        fps = float(getattr(probe, "framerate", 0) or 0)
        codec = ""
        for attr in ("vcodec", "video_codec", "codec_name",
                     "video_codec_name"):
            value = getattr(probe, attr, None)
            if value:
                codec = str(value)
                break
        if getattr(probe, "source_dv", False):
            profile = getattr(probe, "dv_profile", None)
            hdr = "Dolby Vision" + (f" profile {profile}" if profile else "")
        elif getattr(probe, "source_hdr_info", None):
            info = probe.source_hdr_info
            trc = info[1] if isinstance(info, (tuple, list)) and len(info) > 1 else info
            hdr = f"HDR ({trc})"
        else:
            hdr = "SDR"
        video = f"{width}x{height} @ {fps:.2f} fps"
        if codec:
            video += f", {codec}"
        video += f", {hdr}"
    else:
        video = "No video stream"
    audio = (audio_count if audio_count is not None else
             len(getattr(probe, "audio_tracks", []) or []))
    subs = (subtitle_count if subtitle_count is not None else
            len(getattr(probe, "subtitle_tracks", []) or []))
    name = os.path.basename(path) if path else ""
    first_line = f"Source: {name}" if name else "Source"
    return (f"{first_line}\n"
            f"Duration: {duration_text}\n"
            f"Video: {video}\n"
            f"Audio: {audio}    Subtitles: {subs}")


def _combo_text(widget) -> str:
    if widget is None:
        return ""
    if hasattr(widget, "currentText"):
        try:
            return str(widget.currentText())
        except Exception:
            return ""
    if hasattr(widget, "text"):
        try:
            return str(widget.text())
        except Exception:
            return ""
    return ""


def _combo_data(widget):
    if widget is None:
        return None
    if hasattr(widget, "currentData"):
        try:
            return widget.currentData()
        except Exception:
            pass
    return None


def _set_combo_text(widget, value, add_if_missing=False):
    if widget is None:
        return
    value = "" if value is None else str(value)
    try:
        if add_if_missing and hasattr(widget, "findText") and \
                hasattr(widget, "addItem") and widget.findText(value) < 0:
            widget.addItem(value)
    except Exception:
        pass
    try:
        if hasattr(widget, "setCurrentText"):
            widget.setCurrentText(value)
            if hasattr(widget, "currentText") and \
                    widget.currentText() != value and hasattr(widget, "setEditText"):
                widget.setEditText(value)
            return
    except Exception:
        pass
    try:
        if hasattr(widget, "setEditText"):
            widget.setEditText(value)
        elif hasattr(widget, "setText"):
            widget.setText(value)
    except Exception:
        pass


def _set_combo_data(widget, value):
    if widget is None:
        return
    try:
        if hasattr(widget, "findData") and hasattr(widget, "setCurrentIndex"):
            index = widget.findData(value)
            if index >= 0:
                widget.setCurrentIndex(index)
                return
    except Exception:
        pass
    _set_combo_text(widget, value, add_if_missing=True)


def _widget_text(widget) -> str:
    return _combo_text(widget)


def _set_widget_text(widget, value):
    if widget is None:
        return
    text = "" if value is None else str(value)
    if hasattr(widget, "setCurrentText"):
        try:
            widget.setCurrentText(text)
            if _widget_text(widget) == text:
                return
        except Exception:
            pass
        if hasattr(widget, "findText") and hasattr(widget, "addItem") and \
                widget.findText(text) < 0:
            try:
                widget.addItem(text)
                widget.setCurrentText(text)
                return
            except Exception:
                pass
    if hasattr(widget, "setEditText"):
        try:
            widget.setEditText(text)
            return
        except Exception:
            pass
    if hasattr(widget, "setText"):
        try:
            widget.setText(text)
        except Exception:
            pass


def _widget_checked(widget, default=False) -> bool:
    if widget is None:
        return default
    try:
        if hasattr(widget, "isChecked"):
            return bool(widget.isChecked())
    except Exception:
        pass
    return default


def _set_widget_checked(widget, value):
    if widget is not None and hasattr(widget, "setChecked"):
        try:
            widget.setChecked(bool(value))
        except Exception:
            pass


def _row_get(row, key, default=None):
    if isinstance(row, dict):
        return row.get(key, default)
    if hasattr(row, key):
        return getattr(row, key)
    return default


def _window_int(window, widget_name, default=0):
    widget = getattr(window, widget_name, None)
    if widget is not None and hasattr(window, "get_int"):
        try:
            return int(window.get_int(widget, default))
        except Exception:
            pass
    if widget is not None:
        try:
            return int(float(_widget_text(widget) or default))
        except (TypeError, ValueError):
            return default
    return default


def _window_input_path(window) -> str:
    value = str(getattr(window, "inputfile", "") or "")
    if not value and hasattr(window, "get_text"):
        inp = getattr(window, "inp_input", None)
        if inp is not None:
            try:
                value = str(window.get_text(inp) or "")
            except Exception:
                value = ""
    return value


def _same_destination(first: str, second: str) -> bool:
    if not first or not second:
        return False
    try:
        if os.path.normcase(os.path.abspath(first)) == \
                os.path.normcase(os.path.abspath(second)):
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
        return os.path.normcase(os.path.realpath(first)) == \
            os.path.normcase(os.path.realpath(second))
    except (OSError, ValueError):
        return False


def validate_output_destination(window, output_text: str,
                                container: str = "") -> str:
    """Return an error message for an invalid wizard output, or ``""``."""
    path = str(output_text or "").strip()
    if not path:
        return "Choose an output file name."
    path = os.path.expanduser(path)
    if os.path.isdir(path):
        return f"The output path is a directory:\n{path}"
    parent = os.path.dirname(os.path.abspath(path)) or os.getcwd()
    if not os.path.exists(parent):
        return f"The output folder does not exist:\n{parent}"
    if not os.path.isdir(parent):
        return f"The output parent is not a folder:\n{parent}"
    if not os.access(parent, os.W_OK | os.X_OK):
        return f"The output folder is not writable:\n{parent}"
    input_path = _window_input_path(window)
    candidates = [path]
    suffix = Path(path).suffix.lower().lstrip(".")
    if suffix in KNOWN_CONTAINER_SUFFIXES:
        base = str(Path(path).with_suffix(""))
    else:
        base = path
    container = (container or "").lower().lstrip(".")
    final = base + "." + (container or suffix or "mkv")
    candidates.append(final)
    for candidate in candidates:
        if _same_destination(candidate, input_path):
            return "The output file must be different from the input file."
    return ""


class SourcePage(QWizardPage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setTitle(self.tr("Source"))
        self.setSubTitle(self.tr("Choose a media file or an AviSynth script."))
        layout = QFormLayout(self)
        row = QHBoxLayout()
        self.path = QLineEdit(str(getattr(window, "inputfile", "") or ""))
        self.path.setToolTip(self.tr("Input media file or AviSynth script"))
        browse = QPushButton(self.tr("Browse..."))
        browse.setToolTip(self.tr("Choose an input file"))
        browse.clicked.connect(self.choose)
        row.addWidget(self.path, 1)
        row.addWidget(browse)
        layout.addRow(self.tr("Input:"), row)
        self.info = QLabel(self.tr(
            "The source will be analyzed before the next step."))
        self.info.setWordWrap(True)
        self.info.setToolTip(self.tr(
            "Duration, resolution, codec and HDR information are shown here."))
        layout.addRow(self.info)

    def choose(self):
        start = str(getattr(self.window, "lastdir", "") or "")
        current = self.path.text().strip()
        if current and os.path.exists(current):
            start = os.path.dirname(os.path.abspath(current))
        path, _ = QFileDialog.getOpenFileName(
            self, self.tr("Choose input"), start,
            self.tr("Media (*.mkv *.mp4 *.avi *.mov *.ts *.m2ts *.vob *.avs);;"
                    "All files (*.*)"))
        if path:
            self.path.setText(path)

    def validatePage(self):
        path = os.path.expanduser(str(self.path.text() or "").strip())
        if not path:
            self.info.setText(self.tr(
                "Choose an input file before continuing."))
            return False
        if not os.path.exists(path):
            self.info.setText(
                self.tr("The input file does not exist:") + f"\n{path}")
            return False
        if os.path.isdir(path):
            self.info.setText(self.tr(
                "The selected path is a folder, not a media file:") +
                f"\n{path}")
            return False
        try:
            self.window.lastdir = os.path.dirname(os.path.abspath(path))
        except Exception:
            pass
        loader = getattr(self.window, "load_file", None)
        if callable(loader):
            try:
                result = loader(path)
            except Exception as exc:
                self.info.setText(
                    self.tr("Could not load the source:") + f"\n{exc}")
                return False
            if result is False:
                self.info.setText(
                    self.tr("Could not load the source:") + f"\n{path}")
                return False
        probe = getattr(self.window, "probe", None)
        audio_tracks = getattr(self.window, "audio_tracks", []) or []
        # The main window may analyze asynchronously; if the probe is not
        # ready yet, fall back to its synchronous analyze helper if present.
        if probe is not None and not getattr(probe, "has_video", False) and \
                not audio_tracks:
            analyze = getattr(self.window, "analyze", None)
            if callable(analyze):
                try:
                    result = analyze()
                except Exception:
                    result = False
                if result is not False:
                    probe = getattr(self.window, "probe", probe)
                    audio_tracks = getattr(self.window, "audio_tracks", []) or []
        if probe is None:
            self.info.setText(self.tr(
                "The source could not be analyzed (no probe information)."))
            return False
        if not getattr(probe, "has_video", False) and not audio_tracks:
            self.info.setText(self.tr(
                "The source could not be analyzed: no video or audio streams "
                "were detected.") + f"\n{path}")
            return False
        summary = format_source_summary(
            probe, path,
            audio_count=len(audio_tracks),
            subtitle_count=len(getattr(self.window, "subtitle_tracks", []) or []))
        self.info.setText(summary)
        self.info.setToolTip(summary)
        return True


class VideoPage(QWizardPage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setTitle(self.tr("Video"))
        self.setSubTitle(self.tr("Select the profile and quality mode."))
        layout = QFormLayout(self)
        self.profile = QComboBox()
        self.profile.setToolTip(self.tr("Video encoding profile / preset"))
        cmb_preset = getattr(window, "cmb_preset", None)
        if cmb_preset is not None and hasattr(cmb_preset, "count"):
            self.profile.addItems([cmb_preset.itemText(i)
                                   for i in range(cmb_preset.count())])
        self.mode = QComboBox()
        self.mode.setToolTip(self.tr(
            "Quality (CRF) targets quality; bitrate modes target size; "
            "copy/remux/audio-only avoid re-encoding"))
        cmb_mode = getattr(window, "cmb_mode", None)
        if cmb_mode is not None and hasattr(cmb_mode, "count"):
            self.mode.addItems([cmb_mode.itemText(i)
                                for i in range(cmb_mode.count())])
        else:
            self.mode.addItems(["Quality (CRF)", "1-pass bitrate",
                                "2-pass bitrate", "Copy video",
                                "Remux (copy all)", "Audio only"])
        self.quality_label = QLabel(self.tr("Quality:"))
        self.quality = QSpinBox()
        self.quality.setRange(0, 63)
        self.quality.setToolTip(self.tr(
            "CRF quality; lower values mean higher quality."))
        sld = getattr(window, "sld_quality", None)
        if sld is not None and hasattr(sld, "value"):
            try:
                self.quality.setValue(int(sld.value()))
            except Exception:
                pass
        self.bitrate_label = QLabel(self.tr("Video bitrate:"))
        self.bitrate = QSpinBox()
        self.bitrate.setRange(0, 1000000)
        self.bitrate.setSuffix(" kbit/s")
        self.bitrate.setToolTip(self.tr("Target video bitrate in kbit/s"))
        self.bitrate.setValue(_window_int(window, "inp_bitrate", 2000))
        self.target_label = QLabel(self.tr("Target size:"))
        self.target = QSpinBox()
        self.target.setRange(0, 1000000)
        self.target.setSuffix(" MB")
        self.target.setSpecialValueText(self.tr("Not set"))
        self.target.setToolTip(self.tr(
            "Desired total file size in MB (0 = not set)"))
        self.target.setValue(_window_int(window, "inp_cds", 0))
        self.device_profile = QComboBox()
        self.device_profile.setToolTip(self.tr(
            "Apply a ready-made target profile (codec, quality, container, audio)."))
        self.device_profile.addItem(self.tr("Current settings"), "")
        for name, _values in device_profile_choices():
            self.device_profile.addItem(name, name)
        layout.addRow(self.tr("Device profile:"), self.device_profile)
        layout.addRow(self.tr("Profile:"), self.profile)
        layout.addRow(self.tr("Mode:"), self.mode)
        layout.addRow(self.quality_label, self.quality)
        layout.addRow(self.bitrate_label, self.bitrate)
        layout.addRow(self.target_label, self.target)
        self.info = QLabel("")
        self.info.setWordWrap(True)
        layout.addRow(self.info)
        self.profile.currentTextChanged.connect(self._update_quality_for_profile)
        self.mode.currentTextChanged.connect(self.update_mode_controls)
        self.device_profile.currentIndexChanged.connect(
            self._on_device_profile_changed)
        self._update_quality_for_profile(self.profile.currentText())
        self.update_mode_controls(self.mode.currentText())

    def _update_quality_for_profile(self, profile_name):
        family = profile_family(self.window, profile_name)
        low, high, label, tooltip = quality_range_for_family(family)
        old_value = self.quality.value()
        self.quality.setRange(low, high)
        self.quality.setValue(max(low, min(high, old_value)))
        self.quality_label.setText(self.tr(label))
        self.quality_label.setToolTip(self.tr(tooltip))
        self.quality.setToolTip(self.tr(tooltip))

    def _selected_device_profile(self):
        name = str(_combo_data(self.device_profile) or "")
        if not name:
            return "", None
        profiles = dict(device_profile_choices())
        return name, profiles.get(name)

    def _profile_name_for_device(self, values):
        family = str(values.get("family", "") or "")
        xpreset = str(values.get("xpreset", "") or "")
        sources = getattr(self.window, "preset_sources", None)
        if isinstance(sources, dict):
            fallback = ""
            for name, entry in sources.items():
                if not isinstance(entry, dict):
                    continue
                if str(entry.get("family", "")) != family:
                    continue
                if xpreset and str(entry.get("xpreset", "")) == xpreset:
                    return str(name)
                if xpreset and xpreset.lower() in str(name).lower():
                    return str(name)
                if not fallback:
                    fallback = str(name)
            if fallback:
                return fallback
        fallback = ""
        for index in range(self.profile.count()):
            name = self.profile.itemText(index)
            if profile_family(self.window, name) != family:
                continue
            if xpreset and xpreset.lower() in name.lower():
                return name
            if not fallback:
                fallback = name
        return fallback

    def _apply_device_profile_to_widgets(self, values):
        if not isinstance(values, dict):
            return
        family = str(values.get("family", "") or "")
        target_profile = self._profile_name_for_device(values)
        if target_profile:
            _set_combo_text(self.profile, target_profile)
        if values.get("mode"):
            _set_combo_text(self.mode, str(values["mode"]))
        if family:
            low, high, label, tooltip = quality_range_for_family(family)
            self.quality.setRange(low, high)
            try:
                value = int(values.get("quality", self.quality.value()))
            except (TypeError, ValueError):
                value = self.quality.value()
            self.quality.setValue(max(low, min(high, value)))
            self.quality_label.setText(self.tr(label))
            self.quality_label.setToolTip(self.tr(tooltip))
            self.quality.setToolTip(self.tr(tooltip))
        self.update_mode_controls(self.mode.currentText())

    def _on_device_profile_changed(self, *args):
        name, values = self._selected_device_profile()
        if not values:
            return
        self._apply_device_profile_to_widgets(values)
        self.info.setText(self.tr("Device profile: ") + name)

    def _apply_device_profile_to_window(self, values):
        if not isinstance(values, dict):
            return
        window = self.window
        container = str(values.get("container", "") or "").lower()
        if container:
            cmb = getattr(window, "cmb_container", None)
            if cmb is not None and hasattr(cmb, "findData"):
                try:
                    index = cmb.findData(container)
                    if index >= 0:
                        cmb.setCurrentIndex(index)
                except Exception:
                    pass
            if hasattr(window, "container"):
                try:
                    window.container = container
                except Exception:
                    pass
        for key, widget_name in (("width", "inp_width"),
                                 ("height", "inp_height")):
            if key in values:
                widget = getattr(window, widget_name, None)
                if widget is not None and hasattr(widget, "setText"):
                    try:
                        widget.setText(str(int(values[key])))
                    except Exception:
                        pass
        if values.get("hdr_mode"):
            hdr = getattr(window, "cmb_hdr", None)
            if hdr is not None:
                _set_combo_text(hdr, str(values["hdr_mode"]), add_if_missing=True)
        for key, widget_name in (("hwaccel", "cmb_hwaccel"),
                                 ("denoise", "cmb_denoise")):
            if key in values:
                widget = getattr(window, widget_name, None)
                if widget is not None:
                    _set_combo_data(widget, str(values[key]))
        if "deband" in values:
            chk = getattr(window, "chk_deband", None)
            if chk is not None:
                _set_widget_checked(chk, bool(values["deband"]))
        audio_codec = values.get("audio_codec")
        audio_bitrate = values.get("audio_bitrate")
        if audio_codec or audio_bitrate is not None:
            for row in getattr(window, "audio_rows", []) or []:
                if audio_codec:
                    _set_combo_text(_row_get(row, "codec"),
                                    str(audio_codec), add_if_missing=True)
                if audio_bitrate is not None:
                    try:
                        bitrate_text = str(int(audio_bitrate))
                    except (TypeError, ValueError):
                        bitrate_text = str(audio_bitrate)
                    _set_widget_text(_row_get(row, "bitrate"), bitrate_text)

    def initializePage(self):
        self.device_profile.blockSignals(True)
        self.device_profile.setCurrentIndex(0)
        self.device_profile.blockSignals(False)
        cmb_preset = getattr(self.window, "cmb_preset", None)
        if cmb_preset is not None:
            _set_combo_text(self.profile, _combo_text(cmb_preset))
        cmb_mode = getattr(self.window, "cmb_mode", None)
        if cmb_mode is not None:
            _set_combo_text(self.mode, _combo_text(cmb_mode))
        self._update_quality_for_profile(self.profile.currentText())
        sld = getattr(self.window, "sld_quality", None)
        if sld is not None and hasattr(sld, "value"):
            try:
                self.quality.setValue(int(sld.value()))
            except Exception:
                pass
        self.bitrate.setValue(_window_int(self.window, "inp_bitrate", 2000))
        self.target.setValue(_window_int(self.window, "inp_cds", 0))
        self.update_mode_controls(self.mode.currentText())
        self.info.setText("")

    def update_mode_controls(self, mode):
        quality_mode = mode == "Quality (CRF)"
        bitrate_mode = "bitrate" in str(mode or "")
        for widget in (self.quality_label, self.quality):
            widget.setVisible(quality_mode)
        for widget in (self.bitrate_label, self.bitrate,
                       self.target_label, self.target):
            widget.setVisible(bitrate_mode)

    def validatePage(self):
        _device_name, device_values = self._selected_device_profile()
        if device_values:
            self._apply_device_profile_to_widgets(device_values)
            self._apply_device_profile_to_window(device_values)
        profile_name = self.profile.currentText()
        mode_name = self.mode.currentText()
        if not profile_name or not mode_name:
            self.info.setText(self.tr(
                "Select a video profile and encoding mode."))
            return False
        cmb_preset = getattr(self.window, "cmb_preset", None)
        if cmb_preset is not None:
            try:
                cmb_preset.setCurrentText(profile_name)
            except Exception:
                pass
        cmb_mode = getattr(self.window, "cmb_mode", None)
        if cmb_mode is not None:
            try:
                cmb_mode.setCurrentText(mode_name)
            except Exception:
                pass
        family = profile_family(self.window, profile_name)
        low, high, _label, _tip = quality_range_for_family(family)
        quality = max(low, min(high, self.quality.value()))
        sld = getattr(self.window, "sld_quality", None)
        if sld is not None and hasattr(sld, "setValue"):
            try:
                if hasattr(sld, "setRange"):
                    sld.setRange(low, high)
                sld.setValue(quality)
            except Exception:
                pass
        spin = getattr(self.window, "spin_quality", None)
        if spin is not None and hasattr(spin, "setValue"):
            try:
                if hasattr(spin, "setRange"):
                    spin.setRange(low, high)
                spin.setValue(quality)
            except Exception:
                pass
        inp_bitrate = getattr(self.window, "inp_bitrate", None)
        if inp_bitrate is not None and hasattr(inp_bitrate, "setText"):
            inp_bitrate.setText(str(self.bitrate.value()))
        inp_cds = getattr(self.window, "inp_cds", None)
        if inp_cds is not None and hasattr(inp_cds, "setText"):
            inp_cds.setText(str(self.target.value()))
        self.info.setText("")
        return True


class TracksPage(QWizardPage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setTitle(self.tr("Audio and subtitles"))
        self.setSubTitle(self.tr("Select the tracks to keep in the output."))
        self.layout = QVBoxLayout(self)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setToolTip(self.tr(
            "Scroll to review all audio and subtitle tracks."))
        self.layout.addWidget(self.scroll)
        self._content = QWidget()
        self.rows = QVBoxLayout(self._content)
        self.scroll.setWidget(self._content)
        self.audio_checks = []
        self.audio_rows = []
        self.subtitle_checks = []
        self.subtitle_rows = []

    def _reset_rows(self):
        self._content = QWidget()
        self.rows = QVBoxLayout(self._content)
        # QScrollArea owns and replaces its old widget automatically.
        self.scroll.setWidget(self._content)
        self.audio_checks = []
        self.audio_rows = []
        self.subtitle_checks = []
        self.subtitle_rows = []

    def _main_audio_rows_by_index(self):
        mapping = {}
        for row in getattr(self.window, "audio_rows", []) or []:
            index = _row_get(row, "input_index", None)
            if index is not None:
                mapping.setdefault(index, row)
        return mapping

    def _main_subtitle_rows_by_index(self):
        mapping = {}
        for row in getattr(self.window, "subtitle_rows", []) or []:
            index = _row_get(row, "input_index", None)
            if index is not None:
                mapping.setdefault(index, row)
        return mapping

    def _default_audio_values(self, existing_rows):
        # Prefer an existing main row so the wizard starts coherent with the
        # main window (codec/encoder/bitrate/channels/sampling).
        reference = None
        for row in getattr(self.window, "audio_rows", []) or []:
            if row:
                reference = row
                break
        if reference is None and existing_rows:
            reference = existing_rows[0]
        if reference is not None:
            return {
                "codec": _widget_text(_row_get(reference, "codec")) or AUDIO_CODECS[0],
                "encoder": _widget_text(_row_get(reference, "encoder")) or AUDIO_ENCODERS[0],
                "bitrate": _widget_text(_row_get(reference, "bitrate")) or str(AUDIO_BITRATES[0]),
                "channels": (_combo_data(_row_get(reference, "channels")) or
                             _widget_text(_row_get(reference, "channels")) or "original"),
                "sampling": _widget_text(_row_get(reference, "sampling")) or "auto",
            }
        return {
            "codec": AUDIO_CODECS[0] if AUDIO_CODECS else "AAC",
            "encoder": AUDIO_ENCODERS[0] if AUDIO_ENCODERS else "FFmpeg",
            "bitrate": str(AUDIO_BITRATES[0]) if AUDIO_BITRATES else "320",
            "channels": "original",
            "sampling": "auto",
        }

    def initializePage(self):
        self._reset_rows()
        audio_tracks = list(getattr(self.window, "audio_tracks", []) or [])
        main_audio = self._main_audio_rows_by_index()
        audio_indices = list(range(len(audio_tracks)))
        for index in main_audio:
            if index not in audio_indices and not audio_tracks:
                audio_indices.append(index)
        defaults = self._default_audio_values(list(main_audio.values()))

        self.rows.addWidget(QLabel(self.tr("Audio tracks")))
        for index in audio_indices:
            stream = audio_tracks[index] if index < len(audio_tracks) else {}
            existing = main_audio.get(index)
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 2, 0, 2)
            check = QCheckBox()
            check.setToolTip(self.tr("Include this audio track"))
            check.setChecked(_widget_checked(
                _row_get(existing, "check"), True))
            label = QLabel(
                f"{index}: {stream.get('codec_name', '?')} "
                f"{stream.get('channels', '')}ch")
            label.setToolTip(self.tr("Source audio track"))
            codec = QComboBox()
            codec.addItems(AUDIO_CODECS)
            _set_combo_text(codec, _widget_text(_row_get(existing, "codec")) or
                            defaults["codec"], add_if_missing=True)
            codec.setToolTip(self.tr("Output audio codec"))
            encoder = QComboBox()
            encoder.addItems(AUDIO_ENCODERS)
            _set_combo_text(encoder, _widget_text(_row_get(existing, "encoder")) or
                            defaults["encoder"], add_if_missing=True)
            encoder.setToolTip(self.tr("FFmpeg or external audio encoder"))
            encoder_options = QLineEdit()
            existing_opts = _row_get(existing, "encoder_options")
            if existing_opts is not None and hasattr(existing_opts, "text"):
                encoder_options.setText(str(existing_opts.text()))
            encoder_options.setPlaceholderText(self.tr("extra args"))
            encoder_options.setToolTip(self.tr(
                "Optional external encoder arguments, for example --quality 5"))
            encoder_options.setFixedWidth(110)
            bitrate = QComboBox()
            bitrate.setEditable(True)
            bitrate.addItems(AUDIO_BITRATES)
            _set_combo_text(bitrate, _widget_text(_row_get(existing, "bitrate")) or
                            defaults["bitrate"], add_if_missing=True)
            bitrate.setToolTip(self.tr("Bitrate for this audio track in kbit/s"))
            channels = QComboBox()
            for label_text, value in CHANNEL_CHOICES:
                channels.addItem(label_text, value)
            existing_channels = _row_get(existing, "channels")
            if existing_channels is not None:
                value = _combo_data(existing_channels)
                if value is None:
                    value = _widget_text(existing_channels) or "original"
                _set_combo_data(channels, value)
            else:
                _set_combo_data(channels, defaults["channels"])
            channels.setToolTip(self.tr("Output channels or downmix"))
            sampling = QComboBox()
            sampling.setEditable(True)
            sampling.addItems(["auto", "22050", "44100", "48000", "96000"])
            _set_combo_text(sampling, _widget_text(_row_get(existing, "sampling")) or
                            defaults["sampling"], add_if_missing=True)
            sampling.setToolTip(self.tr("Output sampling rate in Hz"))
            lang = QLineEdit()
            existing_lang = _row_get(existing, "lang")
            if existing_lang is not None:
                lang.setText(_widget_text(existing_lang))
            lang.setPlaceholderText(self.tr("lang"))
            lang.setToolTip(self.tr("Track language (ISO 639-2 code)"))
            lang.setFixedWidth(56)

            def on_encoder_changed(value, codec_combo=codec):
                forced = {"LAME": "MP3", "FAAC": "AAC",
                          "oggenc": "OGG (Vorbis)"}.get(str(value))
                if forced:
                    _set_combo_text(codec_combo, forced, add_if_missing=True)

            encoder.currentTextChanged.connect(on_encoder_changed)
            row.addWidget(check)
            row.addWidget(label, 1)
            row.addWidget(codec)
            row.addWidget(encoder)
            row.addWidget(encoder_options)
            row.addWidget(bitrate)
            row.addWidget(channels)
            row.addWidget(sampling)
            row.addWidget(lang)
            self.audio_checks.append(check)
            self.audio_rows.append({
                "input_index": index, "check": check, "codec": codec,
                "encoder": encoder, "encoder_options": encoder_options,
                "bitrate": bitrate, "channels": channels,
                "sampling": sampling, "lang": lang,
            })
            self.rows.addWidget(row_widget)

        subtitle_tracks = list(getattr(self.window, "subtitle_tracks", []) or [])
        main_subs = self._main_subtitle_rows_by_index()
        sub_indices = list(range(len(subtitle_tracks)))
        for index in main_subs:
            if index not in sub_indices and not subtitle_tracks:
                sub_indices.append(index)
        self.rows.addWidget(QLabel(self.tr("Subtitle tracks")))
        for index in sub_indices:
            stream = subtitle_tracks[index] if index < len(subtitle_tracks) else {}
            existing = main_subs.get(index)
            row_widget = QWidget()
            row = QHBoxLayout(row_widget)
            row.setContentsMargins(0, 1, 0, 1)
            check = QCheckBox(
                f"{index}: {stream.get('codec_name', '?')}")
            check.setToolTip(self.tr("Include this subtitle track"))
            check.setChecked(_widget_checked(
                _row_get(existing, "check"), True))
            burn = QCheckBox(self.tr("Burn"))
            burn.setToolTip(self.tr(
                "Burn this subtitle into the video (text subtitles only)"))
            burn.setChecked(_widget_checked(_row_get(existing, "burn"), False))
            lang = QLineEdit()
            existing_lang = _row_get(existing, "lang")
            if existing_lang is not None:
                lang.setText(_widget_text(existing_lang))
            lang.setPlaceholderText(self.tr("lang"))
            lang.setToolTip(self.tr("Track language (ISO 639-2 code)"))
            lang.setFixedWidth(56)
            row.addWidget(check)
            row.addWidget(burn)
            row.addWidget(lang)
            row.addStretch(1)
            self.subtitle_checks.append((index, check))
            self.subtitle_rows.append({
                "input_index": index, "check": check, "burn": burn,
                "lang": lang,
            })
            self.rows.addWidget(row_widget)
        self.rows.addStretch(1)

    def validatePage(self):
        audio_by_index = {row["input_index"]: row for row in self.audio_rows}
        for row in getattr(self.window, "audio_rows", []) or []:
            index = _row_get(row, "input_index", None)
            source = audio_by_index.get(index)
            if not source:
                continue
            _set_widget_checked(_row_get(row, "check"),
                                _widget_checked(source["check"]))
            _set_combo_text(_row_get(row, "codec"),
                            source["codec"].currentText(), add_if_missing=True)
            _set_combo_text(_row_get(row, "encoder"),
                            source["encoder"].currentText(), add_if_missing=True)
            _set_widget_text(_row_get(row, "bitrate"),
                             source["bitrate"].currentText())
            _set_combo_data(_row_get(row, "channels"),
                            _combo_data(source["channels"]) or
                            source["channels"].currentText())
            _set_widget_text(_row_get(row, "sampling"),
                             source["sampling"].currentText())
            main_opts = _row_get(row, "encoder_options")
            if main_opts is not None and hasattr(main_opts, "setText"):
                main_opts.setText(source["encoder_options"].text())
            main_lang = _row_get(row, "lang")
            if main_lang is not None:
                _set_widget_text(main_lang, source["lang"].text())
        subs_by_index = {row["input_index"]: row
                         for row in self.subtitle_rows}
        for row in getattr(self.window, "subtitle_rows", []) or []:
            index = _row_get(row, "input_index", None)
            source = subs_by_index.get(index)
            if not source:
                continue
            _set_widget_checked(_row_get(row, "check"),
                                _widget_checked(source["check"]))
            _set_widget_checked(_row_get(row, "burn"),
                                _widget_checked(source["burn"]))
            main_lang = _row_get(row, "lang")
            if main_lang is not None:
                _set_widget_text(main_lang, source["lang"].text())
        return True


def _collect_window_issues(window):
    """Best-effort preflight issues for the wizard (defensive API access)."""
    collected = []
    seen = set()

    def add_all(items):
        if not isinstance(items, (list, tuple)):
            return
        for issue in items:
            key = (getattr(issue, "severity", ""),
                   getattr(issue, "code", ""),
                   getattr(issue, "message", str(issue)))
            if key not in seen:
                seen.add(key)
                collected.append(issue)

    # Newer UI exposes current_preflight_issues(); older versions may expose
    # the list directly as preflight_issues.
    current_fn = getattr(window, "current_preflight_issues", None)
    if callable(current_fn):
        try:
            add_all(current_fn())
        except Exception:
            pass
    preflight_attr = getattr(window, "preflight_issues", None)
    if callable(preflight_attr):
        try:
            add_all(preflight_attr())
        except Exception:
            pass
    elif isinstance(preflight_attr, (list, tuple)):
        add_all(preflight_attr)

    collect = getattr(window, "collect_options", None)
    probe = getattr(window, "probe", None)
    if callable(collect) and probe is not None:
        try:
            options = collect()
            try:
                from .core import normalize_output
                normalize_output(options, probe)
            except Exception:
                pass
            capabilities = getattr(window, "capabilities", None)
            encoders = getattr(window, "available_encoders", None)
            add_all(preflight(options, probe, encoders, None,
                              capabilities=capabilities))
        except Exception:
            pass
    if collected:
        return collected
    # If no issue API exists at all, return None so callers know validation
    # was unavailable (as opposed to confirmed-success).
    if callable(collect):
        return []
    if preflight_attr is not None or callable(current_fn):
        return []
    return None


class OutputPage(QWizardPage):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.setTitle(self.tr("Output and filters"))
        self.setSubTitle(self.tr(
            "Choose the destination and optional AviSynth processing."))
        layout = QFormLayout(self)
        self.output = QLineEdit()
        self.output.setToolTip(self.tr(
            "Output base name or file name with extension"))
        layout.addRow(self.tr("Output:"), self.output)
        self.container = QComboBox()
        for label, value in container_choices():
            self.container.addItem(label, value)
        self.container.setToolTip(self.tr("Output container format"))
        layout.addRow(self.tr("Container:"), self.container)
        self.avisynth = QCheckBox(self.tr("Enable AviSynth+"))
        self.avisynth.setToolTip(self.tr(
            "Use the AviSynth+ script/filters from the main window"))
        chk = getattr(window, "chk_avisynth", None)
        if chk is not None:
            self.avisynth.setChecked(_widget_checked(chk, False))
        layout.addRow(self.tr("Video filters:"), self.avisynth)
        self.summary = QLabel()
        self.summary.setWordWrap(True)
        self.summary.setToolTip(self.tr(
            "Preflight result and generated command preview"))
        layout.addRow(self.summary)

    def initializePage(self):
        output = str(getattr(self.window, "output_base", "") or "")
        if not output:
            inputfile = _window_input_path(self.window)
            if inputfile:
                output = os.path.join(
                    os.path.dirname(inputfile),
                    "autoffmpeg_" + os.path.splitext(
                        os.path.basename(inputfile))[0])
        self.output.setText(output)
        container = getattr(self.window, "container", None)
        if container:
            index = self.container.findData(str(container).lower())
            if index >= 0:
                self.container.setCurrentIndex(index)
        self.summary.setText(self.tr(
            "Review the generated command after finishing. Preflight will stop "
            "unsupported codec/container combinations before encoding."))

    def validatePage(self):
        output_text = os.path.expanduser(str(self.output.text() or "").strip())
        container = _combo_data(self.container) or "mp4"
        error = validate_output_destination(self.window, output_text, container)
        if error:
            self.summary.setText(error)
            self.summary.setToolTip(error)
            return False
        self.output.setText(output_text)

        # Apply wizard selections to the main window defensively.
        cmb_container = getattr(self.window, "cmb_container", None)
        if cmb_container is not None and hasattr(cmb_container, "findData"):
            try:
                index = cmb_container.findData(container)
                if index >= 0:
                    cmb_container.setCurrentIndex(index)
            except Exception:
                pass
        set_output_base = getattr(self.window, "set_output_base", None)
        if callable(set_output_base):
            try:
                set_output_base(output_text)
            except Exception:
                pass
        else:
            try:
                self.window.output_base = output_text
                suffix = Path(output_text).suffix.lower().lstrip(".")
                base = (str(Path(output_text).with_suffix(""))
                        if suffix in KNOWN_CONTAINER_SUFFIXES else output_text)
                self.window.outputfile = base + "." + container
            except Exception:
                pass
        chk = getattr(self.window, "chk_avisynth", None)
        if chk is not None:
            _set_widget_checked(chk, self.avisynth.isChecked())
        if _window_int(self.window, "inp_cds", 0) > 0:
            calc = getattr(self.window, "calc_bitrate", None)
            if callable(calc):
                try:
                    calc()
                except Exception:
                    pass
        try:
            self.window.lastdir = os.path.dirname(
                os.path.abspath(output_text))
        except Exception:
            pass

        preview = getattr(self.window, "preview_command", None)
        preview_issues = None
        if callable(preview):
            try:
                preview_issues = preview(silent=True)
            except TypeError:
                try:
                    preview_issues = preview()
                except Exception:
                    preview_issues = None
            except Exception:
                preview_issues = None

        issues = _collect_window_issues(self.window)
        if isinstance(preview_issues, (list, tuple)):
            merged = list(issues or [])
            seen = {(getattr(i, "severity", ""), getattr(i, "code", ""),
                     getattr(i, "message", str(i))) for i in merged}
            for issue in preview_issues:
                key = (getattr(issue, "severity", ""),
                       getattr(issue, "code", ""),
                       getattr(issue, "message", str(issue)))
                if key not in seen:
                    seen.add(key)
                    merged.append(issue)
            issues = merged
        if issues:
            errors = [issue for issue in issues
                      if getattr(issue, "severity", "") == "error"]
            warnings = [issue for issue in issues
                        if getattr(issue, "severity", "") == "warning"]
            if has_blocking_issues(errors):
                details = []
                for issue in errors:
                    text = getattr(issue, "message", str(issue))
                    fix = getattr(issue, "fix", "")
                    if fix:
                        text += f"\nFix: {fix}"
                    details.append(text)
                message = self.tr("Preflight failed:") + "\n\n" + \
                    "\n\n".join(details)
                self.summary.setText(message)
                self.summary.setToolTip(message)
                log = getattr(self.window, "log", None)
                if callable(log):
                    try:
                        log("[wizard] preflight failed: " +
                            "; ".join(getattr(i, "message", str(i))
                                      for i in errors))
                    except Exception:
                        pass
                return False
        else:
            warnings = []

        command_text = ""
        cmd_widget = getattr(self.window, "txt_cmd", None)
        if cmd_widget is not None:
            try:
                if hasattr(cmd_widget, "toPlainText"):
                    command_text = str(cmd_widget.toPlainText())
                elif hasattr(cmd_widget, "text"):
                    command_text = str(cmd_widget.text())
            except Exception:
                command_text = ""
        if not command_text:
            command_text = str(getattr(self.window, "last_command", "") or "")
        lines = [self.tr("Ready to encode.")]
        if warnings:
            lines.append("")
            lines.extend(getattr(issue, "message", str(issue))
                         for issue in warnings)
        if command_text.strip():
            lines.append("")
            lines.append(self.tr("Command preview:"))
            lines.append(command_text.strip())
        summary = "\n".join(lines)
        self.summary.setText(summary)
        self.summary.setToolTip(summary)
        return True


class QuickEncodeWizard(QWizard):
    def __init__(self, window):
        super().__init__(window)
        self.window = window
        self.setWindowTitle(self.tr("AutoFFmpeg Quick Encode"))
        self.setModal(True)
        self.setMinimumSize(680, 520)
        self.source_page = SourcePage(window)
        self.video_page = VideoPage(window)
        self.tracks_page = TracksPage(window)
        self.output_page = OutputPage(window)
        for page in (self.source_page, self.video_page, self.tracks_page,
                     self.output_page):
            self.addPage(page)
        self.finished.connect(self._on_finished)

    def _on_finished(self, *args):
        refresh = getattr(self.window, "schedule_command_refresh", None)
        if callable(refresh):
            try:
                refresh()
            except Exception:
                pass
