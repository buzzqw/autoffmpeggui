# AutoFFmpegGui

AutoFFmpegGui is a PyQt6 desktop front end for FFmpeg. It provides a practical
workflow for converting, previewing and organizing media while keeping the
power of FFmpeg available through custom profiles and generated commands.

## License

AutoFFmpegGui is licensed under the **European Union Public Licence v1.2**
(EUPL-1.2). See the [LICENSE](LICENSE) file for the full licence text.

```
SPDX-License-Identifier: EUPL-1.2
```

## Features

- H.264, H.265/HEVC, AV1, VP9, MPEG-4, Xvid, MPEG-2, WMV and archive codecs.
- Per-track audio selection and encoding with channel downmix presets and
  editable ISO 639-2 language tags.
- Per-track subtitle selection, editable language tags, MP4 `mov_text`
  conversion and subtitle burn-in.
- Resize, crop, deinterlace and automatic black-border detection.
- HDR10, HLG, HDR10+, SDR tone mapping and Dolby Vision RPU workflows.
- **Dolby Vision via `dovi_tool`** (RPU extraction + x265 injection when a
  Dolby Vision-enabled x265 build is installed).
- Two-pass `loudnorm` loudness normalization.
- Software, quality-based, bitrate and two-pass encoding modes.
- Full stream-copy remux mode and audio-only extraction.
- Output selection uses a filename without extension plus an explicit container
  selector; MP4 is muxed directly by FFmpeg.
- MKV encoding writes raw video/audio/subtitle streams first, then uses
  `mkvmerge` when available or FFmpeg stream copy as a fallback.
- Generated elementary and intermediate files use an input-relative
  `<input-name>.autoffmpeg/` work directory. They are removed after muxing by
  default, or retained with **Keep generated stream files**.
- **No-mux mode**: export video/audio/subtitle streams as separate files to
  mux them yourself (mkvmerge/mp4box/ffmpeg).
- Clip trimming, chapter and metadata preservation.
- NVIDIA NVENC, Intel QSV, AMD AMF, VAAPI and VideoToolbox detection (offered
  only when the hardware is actually present and working).
- Optional hardware decode (`-hwaccel`) for supported GPUs/drivers, alongside
  software and hardware encoding.
- Device profiles for universal MP4, AV1/Opus streaming, WebM, Smart TV,
  mobile 1080p, MPEG-TS broadcast, archive and HDR10 cinema targets.
- Output containers include MP4, MKV, MOV, AVI, WebM and MPEG-TS.
- Video filters: denoise presets (`hqdn3d`), deband and 3D LUT (`.cube`/`.3dl`).
- Post-encode quality analysis with SSIM/PSNR/VMAF and adaptive CRF search
  against a target VMAF score.
- Interrupted encodes are kept in the queue and can be resumed from the
  persistent "Riprendi job interrotti" banner.
- Italian translation catalogue (`assets/i18n/autoffmpeg_it.ts/.qm`) and
  language selector in the View menu.
- Audio encoding modes include AAC, MP3, FLAC, Ogg/Vorbis, AC-3 and stream
  copy. Source codecs such as E-AC-3 and Opus are preserved by stream copy
  when the container supports them.
- Structured preflight validation shared by the main window and the wizard,
  reporting actionable errors before an encode starts.
- Batch processing: add a whole folder to the queue.
- **Tools - Muxing tab**: merge video/audio/subtitle files into one MKV
  (mkvmerge or ffmpeg stream copy) with per-track language, forced/default and
  delay.
- Source audio and subtitle language tags are detected by `ffprobe` and can be
  overridden in the **Tracks** tab; the selected value is preserved in direct
  FFmpeg output and MKV muxing.
- Encoding queue with live progress, ETA, persistence and post-encode actions.
- Editable command preview and one-off custom command execution.
- In-app `profile.txt` editor.
- `ffplay` playback, filtered preview and thumbnail extraction.
- AviSynth+ script processing with FFMS2 source support, plugin paths, template
  editor, editable filter list and AviSynth-aware FFmpeg command generation.
- Encoder option profiles for x264, x265, VVC/x266 (`libvvenc` when available)
  and AV1 backends, including custom FFmpeg options.
- Optional explicit x264/x265 CLI encoding: FFmpeg or AviSynth decodes to Y4M,
  then the selected external encoder receives the frames. Common FFmpeg
  profile options are translated automatically; incompatible profiles use
  FFmpeg instead.
- Optional external audio pipelines using LAME, FAAC and `oggenc`.
- Drag & drop files and folders onto the window.
- Guided Quick Encode wizard with preflight validation and progressive expert
  options.
- Blu-ray ISO/BDMV source selection through libbluray, with playlist, angle and
  chapter controls when the system provides libbluray.
- Static FFmpeg + `dovi_tool` download manager.
- Light/dark theme, persistent settings and log-to-file.
- Tooltips across controls and a `Ctrl+E` shortcut to start encoding.

## Requirements

- Python 3.10 or newer.
- PyQt6 (`pip install -e .` installs it, or use `requirements.txt`).
- FFmpeg, FFprobe and FFplay in `PATH`, or in `applications/`.
- Optional: `dovi_tool` for Dolby Vision RPU processing.
- Dolby Vision encoding also requires an x265/FFmpeg build supporting the
  `dolby-vision-rpu` x265 parameter; standard x265 builds are rejected rather
  than silently producing HDR10.
- Optional: AviSynth+ and source plugins such as FFMS2 for script processing.
- Optional: LAME, FAAC and `vorbis-tools` (`oggenc`) for external audio paths.
- Optional: `mkvtoolnix-cli` for preferred MKV muxing with `mkvmerge`.
- Optional: `libbluray` and `bd_info` for ISO/BDMV playlist sources.

## Installation

Clone the repository and install the package in editable mode. This installs
the runtime dependency (PyQt6) and registers the `autoffmpeg` and `ffmpegx`
console scripts:

```bash
git clone <repository-url>
cd autoffmpeggui
python3 -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\Activate.ps1
python3 -m pip install -e .
autoffmpeg
```

`ffmpegx` is an alias for the same entry point. Development and test tools
(pytest, ruff, mypy, pyright, build) can be installed with
`python3 -m pip install -e ".[dev]"`.

You can still run the application directly from the checkout without
installing it:

```bash
python3 -m pip install PyQt6   # or: python3 -m pip install -r requirements.txt
python3 ffmpegx.py
```

If FFmpeg is not installed, start the application and use the **FFmpeg** tab to
download a static build. The same tab can download `dovi_tool` for Dolby Vision.

### Configuration and data locations

Mutable runtime files live in a per-user data directory resolved by
`autoffmpeg/config.py` (XDG config on Linux, `%APPDATA%` on Windows,
Application Support on macOS). Set `AUTOFFMPEG_DATA_DIR` to override it, for
example for portable or isolated test runs. Legacy files next to the
application are copied there non-destructively on first start.

- `config.ini` — persistent settings (`QSettings` INI format);
- `autoffmpeg.log` — rotating application/FFmpeg log;
- `autoffmpeg_queue.json` — saved queue;
- `applications/` — downloaded FFmpeg/`dovi_tool` binaries;
- `profile.txt` — user-editable video profiles.

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the module boundaries and
security rules (argv-only commands, atomic output installation and safe
cleanup).

On Arch Linux, the relevant packages are:

```bash
sudo pacman -S --needed ffmpeg avisynthplus ffms2 devil vorbis-tools lame faac mkvtoolnix-cli
```

For Blu-ray source scanning also install:

```bash
sudo pacman -S --needed libbluray
```

`devil` supplies `libIL.so.1`, required by the optional image-sequence plugin
that ships with the Arch AviSynth+ package. The FFmpeg build must expose the
`avisynth` demuxer; x266/VVC requires an FFmpeg build with `libvvenc` or
`libx266`, which is not guaranteed by the standard Arch repositories.

## Main Workflow

The main window places the **Video processing** selector between **Source File**
and **Video Encoding**. Choose **FFmpeg** for the normal FFmpeg filter chain, or
choose **AviSynth+** to reveal the **AviSynth+** tab. That tab provides generated
or external `.avs` scripts, source filters, plugin paths, filter templates and
an editable **Insert filter** list. Type a filter name such as
`TemporalDegrain2` or a complete call such as `TemporalDegrain2()`, then click
**Insert** to add it to the script and the list.

The **Encoder options** tab is always available for codec-specific x264, x265,
x266/VVC, AV1, VP9, MPEG-4, Xvid, MPEG-2, WMV, ProRes, DNxHD and FFV1 settings.
The **Tracks** tab shows the detected language for every audio and subtitle
stream. Edit the field with an ISO 639-2 code such as `ita` or `eng` when the
source tag is missing or incorrect. The override is used for the generated
metadata during direct encoding and MKV muxing; an empty value keeps the source
tag. The **Tools - Muxing** tab follows Encoder options and merges separate
video, audio and subtitle files without re-encoding. Other specialist tools,
such as Blu-ray handling, profiles, binary downloads and logs, remain available
through **Advanced options**.

## Documentation

- Complete user manual: **[MANUAL.md](MANUAL.md)**
- Architecture, module boundaries and planned work:
  **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)**

## Architecture overview

`autoffmpeg/core.py` contains pure command planning (dataclasses, filter/HDR
builders, job builders, queue serialisation) with no Qt dependency.
`autoffmpeg/validation.py` implements the preflight checks shared by the main
window and the wizard, `autoffmpeg/workers.py` executes jobs in Qt threads and
handles progress/cancellation, `autoffmpeg/ui.py` is the main window, and
`autoffmpeg/config.py` holds constants, presets, binary discovery and settings.
Commands are always passed as argv lists, never through a shell; FFmpeg filter
paths are escaped explicitly. Intermediate streams live in a per-input
`.autoffmpeg/` work directory and are cleaned up from explicit job cleanup
lists unless **Keep generated stream files** is enabled.

## Tests

The command-building logic lives in `autoffmpeg/core.py` and has no Qt
dependency, so it can be unit tested without a display or an installed FFmpeg:

```bash
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests -v
```

The UI smoke test uses Qt's `offscreen` platform plug-in, so no X server is
required. Packaging/CI/documentation checks live in `tests/test_packaging.py`.
GitHub Actions runs the same `unittest discover` command on Python 3.10 and
3.12 with FFmpeg installed, plus a lint job (`ruff check`) and non-blocking
mypy/pyright checks (see `.github/workflows/ci.yml`).

The real-media matrix uses `test_multitrack.mkv` and writes a complete JSON and
Markdown report under `test_reports/`. It creates each output in a temporary
directory, runs the actual `EncodeThread`/FFmpeg pipeline, probes the result and
checks every expected video, audio and subtitle stream:

```bash
python3 tests/run_media_suite.py
```

Use `--limit 10` for a short development run. The opt-in unittest wrapper is:

```bash
AUTOFFMPEG_FULL_MATRIX=1 python3 -m unittest tests.test_multitrack_matrix -v
```

The matrix records unavailable capabilities such as x266 when the installed
FFmpeg lacks `libvvenc`/`libx266` instead of silently pretending to test them.
The current full matrix covers 288 real encode combinations, including the
worker's sequential two-pass path, raw-track MKV muxing and subtitle burn-in.

## Project Layout

```text
ffmpegx.py              Direct launcher script
pyproject.toml          Package metadata, console scripts, tool config
requirements.txt        Runtime dependency list (PyQt6)
autoffmpeg/             Application package
  config.py             Constants, binaries, download sources, themes
  core.py               Pure command-building logic (testable)
  bluray.py             Blu-ray source and libbluray helpers
  validation.py         Preflight compatibility rules
  wizard.py             Guided Quick Encode workflow
  workers.py            Worker threads (encode, download, crop, hw detect)
  ui.py                 Main window
  app.py                Entry point (`autoffmpeg` / `ffmpegx` scripts)
profile.txt             Custom video profiles
config.example.ini      Example settings file
MANUAL.md               User manual
docs/ARCHITECTURE.md    Architecture, security notes and planned work
tests/                  Unit, UI smoke, media and packaging tests
  run_media_suite.py    Real multitrack encode matrix and report generator
test_reports/           JSON/Markdown media regression reports
.github/workflows/ci.yml  Headless CI test and lint workflow
applications/           Optional local FFmpeg binaries
```

## Roadmap

The current release already includes modern encoders (x264, x265, AV1, VP9,
x266/VVC when `libvvenc` is available), 10-bit HDR workflows, hardware encoder
probing, structured preflight validation, persistent queues and light/dark
themes. The following items are planned or under development and are not yet
available in every build: Opus/E-AC-3 encoding targets (currently preserved by
stream copy), user-configurable loudnorm targets, atomic output finalisation,
system-theme following, expanded keyboard/accessibility support and interface
internationalisation. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for
details.

The original PureBasic sources are included for reference in `ffmpegx.pb` and
`ffmpegx_include.pb`.

## FFmpeg, dovi_tool and third-party licensing

AutoFFmpegGui is a front end and does not replace FFmpeg. FFmpeg binaries and
`dovi_tool` are external components with their own licenses and build
configuration. Review the license information of each binary provider and the
codecs/libraries used by the selected build before redistribution, and preserve
the applicable licenses and source/build notices.

## Support

Use the **Log** tab when reporting an issue. Include the operating system,
selected FFmpeg paths, media information, generated command and complete error
output.

If AutoFFmpegGui is useful to you, consider supporting the project via
[PayPal](https://www.paypal.com/cgi-bin/webscr?cmd=_donations&business=azanzani@gmail.com&item_name=Support+AutoFFmpegGui+Project).

[![Ko-fi](https://img.shields.io/badge/Ko--fi-Support%20me-FF5E5B?style=for-the-badge&logo=ko-fi&logoColor=white)](https://ko-fi.com/buzzqw)
