# Architecture

AutoFFmpegGui is a Python 3.10+ / PyQt6 desktop front end that turns a media
job description into an ordered list of external commands. The architecture
keeps command planning separate from Qt widgets and process execution so that
the core rules can be tested headlessly.

## Module boundaries

```text
ffmpegx.py / autoffmpeg/app.py   Entry points and QApplication bootstrap
autoffmpeg/config.py             Constants, presets, codec tables, binary
                                 discovery, QSettings access, themes
autoffmpeg/bluray.py             Blu-ray path detection and libbluray input args
autoffmpeg/core.py               Pure planning: dataclasses, filters, HDR/Voice,
                                 job builders, serialisation, command escaping
autoffmpeg/validation.py         Preflight compatibility checks shared by UI
                                 and wizard; returns structured issues
autoffmpeg/workers.py            QThread workers: encode, crop detection,
                                 hardware probing, binary download/extraction
autoffmpeg/wizard.py             Guided Quick Encode option collection
autoffmpeg/ui.py                 Main window, tabs, queue, profiles, logging
profile.txt                      User-editable video preset definitions
```

### Dependency direction

- `core.py` does not import Qt widgets or worker threads. It depends only on
  `config.py` data tables and `bluray.py`.
- `validation.py` depends on `core.py` and `bluray.py`; it never starts an
  encode. It may run read-only probes such as `ldd` for AviSynth plugins.
- `ui.py` builds an `EncodeOptions` object, calls `preflight()`, then
  `build_jobs()`. UI code never builds FFmpeg argument lists itself.
- `wizard.py` produces the same `EncodeOptions` consumed by the main window
  and the same preflight checks.
- `workers.py` executes already-built `EncodeJob` objects. It reports progress
  and completion through Qt signals; it does not decide codec/filter policy.
- `config.py` holds platform-dependent discovery and persisted preferences.
  Keeping callers away from hard-coded paths makes data-directory changes
  local to this module.

## Job model and data flow

1. The user selects a source. The UI calls `ffprobe` (through workers) and
   converts the result into `ProbeInfo`.
2. `collect_options()` creates `EncodeOptions` (video, audio/subtitle rows,
   filters, HDR, AviSynth, Blu-ray, output).
3. `preflight()` returns `PreflightIssue` entries (`error`, `warning`,
   `info`) with stable machine-readable codes and suggested fixes. Errors
   block execution; warnings are logged and shown to the user.
4. `build_jobs()` creates `EncodeJob` items. A job may contain:
   - `cmd`: an argv list for FFmpeg or `mkvmerge`;
   - `measures`: one or more two-pass measurement commands whose text output
     is substituted into placeholder tokens;
   - `pipeline`: an argv-only chain of processes (used by external audio
     encoders such as LAME, FAAC and `oggenc`);
   - `cleanup`: intermediate files and directories removed after the job.
5. `EncodeThread` runs jobs sequentially, emits progress/stats/log lines and
   invokes cleanup. Multiple passes (two-pass x264/x265, loudnorm measurement)
   are sequenced without blocking the GUI thread.
6. Queue persistence stores jobs as JSON (`job_to_dict`/`job_from_dict`,
   schema versioned) with commands and cleanup lists, not live widgets.

## Design principles

### Commands as argv, never shell strings

Every external invocation is a list of arguments passed to `subprocess`
without `shell=True`. This removes shell injection and quoting ambiguity for
paths containing spaces, quotes, `&` or non-ASCII characters. The only
string-level escaping performed is specific to FFmpeg filter syntax
(`escape_filter_arg`) and AviSynth string literals, where FFmpeg attaches the
escaped value to a filter argument.

### Safe cleanup

Intermediate files are created in an input-relative
`<input>.autoffmpeg/` work directory or a temporary directory. Cleanup lists
are explicit per job and handled defensively (`ignore_errors`) so a failed
encode never deletes user output. **Keep generated stream files** retains the
intermediates for inspection. Cleanup only touches paths registered by the
planner for that job.

### HDR and Dolby Vision planning

HDR decisions are made in `core.py`: HDR10/HLG/HDR10+/Dolby Vision require a
software 10-bit HEVC path (`yuv420p10le`) and bypass hardware encoders with a
warning. Dolby Vision extracts an RPU with `dovi_tool`, checks whether the
selected x265 build supports `dolby-vision-rpu`, and falls back to static
HDR10 only when explicitly planned. AviSynth input is isolated to the video
input while the original source supplies audio/subtitles.

### Deterministic tests

`core.py` and `validation.py` are importable without a display. Unit tests in
`tests/test_core.py` exercise planning and preflight rules. Real-media tests
are opt-in or self-skipping when FFmpeg, AviSynth+ or external tools are
missing. `tests/test_ui_smoke.py` runs with `QT_QPA_PLATFORM=offscreen` and
checks window construction and first-job generation.

## Configuration and user data

Mutable paths are resolved in `autoffmpeg/config.py` inside a per-user data
directory (`AUTOFFMPEG_DATA_DIR` overrides it):

- `CONFIG_FILE` — `QSettings` INI file (`config.ini`); settings include theme,
  geometry, preset/quality values, processing engine and encoder option
  overrides.
- `LOG_FILE` — `autoffmpeg.log`, rotated when it exceeds 2 MB.
- `BINARY_DIR` — `applications/`, holding downloaded or selected static
  binaries (`ffmpeg`, `ffprobe`, `ffplay`, `dovi_tool`).
- `QUEUE_FILE` — `autoffmpeg_queue.json`, saved/loaded by the queue tab and
  auto-saved on exit.

`config.example.ini` documents a typical INI layout. The original PureBasic
sources (`ffmpegx.pb`, `ffmpegx_include.pb`) are kept only as historical
reference and are not used at runtime.

The resolver supports `AUTOFFMPEG_DATA_DIR` and platform-standard per-user
directories (XDG on Linux, `%APPDATA%` on Windows, Application Support on
macOS), keeping `config.ini`, logs, queue and downloaded binaries together
while remaining overridable for portable or test runs. Legacy files from the
application directory are copied non-destructively on first start.

## Feature status and planned work

Implemented in this code base:

- Codec profiles for H.264, H.265/HEVC, AV1 (SVT-AV1, libaom, rav1e), VP9,
  x266/VVC via `libvvenc` when available, MPEG-4/Xvid/MPEG-2/WMV, ProRes,
  DNxHD/DNxHR and FFV1, with 10-bit HDR paths through x265.
- HDR10, HLG, HDR10+, SDR tone mapping and Dolby Vision RPU workflows.
- Audio modes AAC, MP3, FLAC, Ogg/Vorbis, AC-3 and stream copy (source
  E-AC-3, Opus and other codecs are preserved by stream copy when the
  container allows it), per-track language tags, channels, sampling rate and
  gain.
- Two-pass `loudnorm` at fixed broadcast-style targets (`I=-16`, `TP=-1.5`,
  `LRA=11`) with measured values substituted into the final filter.
- Hardware encoder probing with real short encodes for NVENC, QSV, AMF,
  VAAPI and VideoToolbox, offered only when working.
- Structured preflight validation (container/codec mismatches, bitmap
  subtitles in MP4 or burn-in, AviSynth plugin dependencies, missing tools,
  x266 availability, Dolby Vision x265 support).
- Persistent queue JSON, editable command preview, profiles editor and log
  rotation.
- Light/dark themes, tooltips on controls and `Ctrl+E` to start encoding.

Planned or under active development (not guaranteed in the current build):

- Encoding targets for Opus and E-AC-3 in addition to stream copy.
- User-configurable loudnorm targets (I/TP/LRA) in the UI and job planner.
- Atomic output finalisation (write to a temporary sibling file and rename on
  success, with safe cross-device fallback).
- System-theme following and expanded keyboard shortcuts / accessibility
  metadata.
- Interface internationalisation (i18n) beyond the current English UI.

Any change to these items should update `README.md`, `MANUAL.md`, this file
and `tests/` together.
