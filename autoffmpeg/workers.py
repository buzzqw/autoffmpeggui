# -*- coding: utf-8 -*-
# AutoFFmpegGui v2 - PyQt6
# SPDX-License-Identifier: EUPL-1.2
# Licensed under the EUPL v1.2 (see LICENSE file in the project root).
"""Worker threads (no blocking on the GUI thread)."""

import os
import queue
import re
import shutil
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
from pathlib import Path

from PyQt6.QtCore import QThread, pyqtSignal

from .config import (BINARY_DIR, IS_WINDOWS, detect_hw_encoders,
                     detect_software_encoders, expected_sha256_for_url,
                     make_executable, verify_download)
from .core import compute_loudnorm, parse_cropdetect

_PROGRESS_KEYS = re.compile(
    r"^(out_time_us|out_time_ms|out_time|frame|fps|bitrate|total_size|"
    r"dup_frames|drop_frames|speed|progress)\s*=\s*(.*)$")

_LOUDNORM_PARAM_FOR_KIND = {
    "I": "measured_I",
    "TP": "measured_TP",
    "LRA": "measured_LRA",
    "TH": "measured_thresh",
    "OFF": "offset",
}


def _parse_seconds(value):
    """Parse an out_time_us/out_time_ms value into fractional seconds."""
    try:
        return float(value) / 1_000_000.0
    except (TypeError, ValueError):
        return None


def _format_cmd(cmd):
    return " ".join(str(part) for part in (cmd or []))


def _session_kwargs():
    """Return Popen kwargs that put a child in its own process group."""
    if os.name == "posix":
        return {"start_new_session": True}
    return {}


def _signal_process(proc, force=False):
    """Send SIGTERM/SIGKILL to *proc*'s process group (or terminate/kill)."""
    if proc is None or proc.poll() is not None:
        return
    if os.name == "posix":
        import signal
        sig = signal.SIGKILL if force else signal.SIGTERM
        try:
            os.killpg(os.getpgid(proc.pid), sig)
            return
        except (OSError, ProcessLookupError):
            pass
        try:
            proc.kill() if force else proc.terminate()
        except OSError:
            pass
        return
    try:
        if force:
            proc.kill()
        else:
            proc.terminate()
    except OSError:
        pass


def _close_pipes(proc):
    for stream in (getattr(proc, "stdin", None),
                   getattr(proc, "stdout", None),
                   getattr(proc, "stderr", None)):
        if stream is not None:
            try:
                stream.close()
            except (OSError, ValueError):
                pass


def _terminate_process(proc, timeout=2.0):
    """Terminate a process group gracefully, then force kill it."""
    if proc is None:
        return
    try:
        if proc.poll() is None:
            _signal_process(proc, force=False)
            try:
                proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                _signal_process(proc, force=True)
                try:
                    proc.wait(timeout=timeout)
                except subprocess.TimeoutExpired:
                    pass
    except OSError:
        pass
    finally:
        _close_pipes(proc)


def _pump_lines(stream, emit, prefix="", batch=False, out_queue=None):
    """Read a binary stream as UTF-8 lines without blocking the caller.

    When *out_queue* is provided, lines are put there one by one and ``None``
    is inserted on EOF.  When *batch* is true, lines are batched (up to 50
    lines or ~0.1s) before calling *emit* to avoid flooding the GUI.
    """
    buf = []
    last = time.monotonic()
    try:
        while True:
            raw = stream.readline()
            if not raw:
                break
            line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
            if not line:
                continue
            if prefix:
                line = prefix + line
            if out_queue is not None:
                out_queue.put(line)
            elif batch:
                buf.append(line)
                now = time.monotonic()
                if len(buf) >= 50 or now - last >= 0.1:
                    try:
                        emit("\n".join(buf))
                    except Exception:
                        pass
                    buf = []
                    last = now
            else:
                try:
                    emit(line)
                except Exception:
                    pass
    except (OSError, ValueError):
        pass
    finally:
        if buf:
            try:
                emit("\n".join(buf))
            except Exception:
                pass
        if out_queue is not None:
            try:
                out_queue.put(None)
            except Exception:
                pass
        try:
            stream.close()
        except (OSError, ValueError):
            pass


class EncodeThread(QThread):
    log_line = pyqtSignal(str)
    progress = pyqtSignal(int, str)
    stats = pyqtSignal(str)
    job_started = pyqtSignal(int, str)
    job_done = pyqtSignal(int, int)
    all_done = pyqtSignal()

    def __init__(self, jobs, parent=None):
        super().__init__(parent)
        self.jobs = jobs
        self._proc = None
        self._measure_proc = None
        self._pipeline_procs = []
        self._lock = threading.RLock()
        self._cancel_event = threading.Event()
        self._cancel = False

    # ------------------------------------------------------------------ #
    # Cancellation
    # ------------------------------------------------------------------ #
    def _is_cancelled(self):
        return self._cancel or self._cancel_event.is_set()

    def cancel(self):
        self._cancel = True
        self._cancel_event.set()
        with self._lock:
            procs = []
            for proc in [self._proc, self._measure_proc] + list(
                    self._pipeline_procs):
                if proc is not None and proc not in procs:
                    procs.append(proc)
        for proc in procs:
            try:
                if proc.poll() is None:
                    _signal_process(proc, force=False)
            except OSError:
                pass

    # ------------------------------------------------------------------ #
    # Loudness measurement
    # ------------------------------------------------------------------ #
    def _run_measure(self, measure):
        proc = None
        started = time.monotonic()
        deadline = started + 600.0
        out = err = b""
        try:
            proc = subprocess.Popen(
                measure.cmd, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                bufsize=0, **_session_kwargs())
            with self._lock:
                self._measure_proc = proc
            while True:
                if self._is_cancelled():
                    return {}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.log_line.emit(
                        "[warning] loudnorm measurement timed out after 600s")
                    return {}
                try:
                    out, err = proc.communicate(
                        timeout=min(0.1, max(0.01, remaining)))
                    break
                except subprocess.TimeoutExpired:
                    continue
            raw = (out or b"").decode("utf-8", errors="replace") + \
                "\n" + (err or b"").decode("utf-8", errors="replace")
            return compute_loudnorm(raw)
        except OSError as exc:
            self.log_line.emit(
                f"[warning] loudnorm measurement could not start: {exc}")
            return {}
        except Exception as exc:  # pragma: no cover - defensive
            self.log_line.emit(f"[warning] loudnorm measurement failed: {exc}")
            return {}
        finally:
            if proc is not None:
                if proc.poll() is None:
                    _terminate_process(proc, timeout=1.0)
                _close_pipes(proc)
                with self._lock:
                    if self._measure_proc is proc:
                        self._measure_proc = None

    @staticmethod
    def _substitute(cmd, substitutions):
        if not substitutions:
            return cmd
        out = []
        for part in cmd:
            for token, value in substitutions.items():
                part = part.replace(token, value)
            out.append(part)
        return out

    @staticmethod
    def _apply_substitutions(cmd, tokens, values):
        """Substitute measured loudnorm tokens, or drop missing parameters.

        When the loudnorm measurement failed (``values`` is empty or lacks a
        key) the corresponding ``measured_*``/``offset`` filter parameter is
        removed so FFmpeg degrades to single-pass loudnorm instead of encoding
        with a bogus zero measurement.
        """
        if not tokens:
            return list(cmd)
        values = values or {}
        out = []
        for part in cmd:
            original = str(part)
            modified = original
            for token, kind in tokens.items():
                token = str(token)
                if token not in modified:
                    continue
                value = values.get(kind) if isinstance(values, dict) else None
                if value is not None and str(value) != "":
                    modified = modified.replace(token, str(value))
                    continue
                param = _LOUDNORM_PARAM_FOR_KIND.get(kind, kind)
                pattern = (r":?" + re.escape(str(param)) + r"=" +
                           re.escape(token) + r"(?=:|$)")
                new = re.sub(pattern, "", modified)
                if new == modified:
                    # Token appears in a different shape: drop it safely.
                    new = modified.replace(token, "")
                modified = re.sub(r":{2,}", ":", new)
            out.append(modified)
        return out

    # ------------------------------------------------------------------ #
    # Output / cleanup helpers
    # ------------------------------------------------------------------ #
    @staticmethod
    def _cleanup(paths):
        """Remove only owned outputs and never user files in a directory."""
        for raw_path in paths or []:
            if not raw_path:
                continue
            p = str(raw_path)
            try:
                if os.path.islink(p) or os.path.isfile(p):
                    os.remove(p)
                elif os.path.isdir(p):
                    marker = os.path.join(p, ".autoffmpeg-owned")
                    if os.path.isfile(marker):
                        shutil.rmtree(p, ignore_errors=True)
                    else:
                        # Only removes the directory if it is empty; user
                        # files inside are never deleted.
                        try:
                            os.rmdir(p)
                        except OSError:
                            pass
                elif os.path.lexists(p):
                    os.remove(p)
            except OSError:
                pass

    @staticmethod
    def _job_output_path(job):
        for attr in ("temp_output", "temporary_output", "cmd_output",
                     "output_path"):
            value = getattr(job, attr, None)
            if value:
                return str(value)
        cmds = []
        pipeline = getattr(job, "pipeline", None) or []
        if pipeline:
            cmds = list(pipeline)
        else:
            cmds = [getattr(job, "cmd", []) or []]
        for cmd in cmds:
            for opt in ("--output", "-o"):
                if opt in cmd:
                    idx = cmd.index(opt)
                    if idx + 1 < len(cmd):
                        value = str(cmd[idx + 1])
                        if value not in ("-", os.devnull, "/dev/null", "NUL"):
                            return value
        cmd = getattr(job, "cmd", None) or (pipeline[-1] if pipeline else [])
        if cmd:
            last = str(cmd[-1])
            if last not in ("-", os.devnull, "/dev/null", "NUL") and \
                    not last.startswith("-"):
                return last
        return None

    def _finalize_job(self, job, code):
        final_output = getattr(job, "final_output", None)
        written = self._job_output_path(job) if final_output else None
        if code == 0:
            if final_output and written:
                final_abs = os.path.abspath(str(final_output))
                written_abs = os.path.abspath(written)
                if final_abs != written_abs and os.path.exists(written):
                    try:
                        parent = os.path.dirname(final_abs)
                        if parent:
                            os.makedirs(parent, exist_ok=True)
                        os.replace(written, str(final_output))
                    except OSError as exc:
                        self.log_line.emit(
                            f"[error] could not install output "
                            f"{final_output}: {exc}")
                        return False
            self._cleanup(getattr(job, "cleanup", None) or [])
            return True
        # Failed/cancelled job: remove only the temporary output, never the
        # final destination and never run cleanup (keeps intermediates for
        # debugging).
        if final_output and written:
            final_abs = os.path.abspath(str(final_output))
            written_abs = os.path.abspath(written)
            if final_abs != written_abs and os.path.exists(written):
                try:
                    os.remove(written)
                except OSError:
                    pass
        return False

    # ------------------------------------------------------------------ #
    # Pipelines
    # ------------------------------------------------------------------ #
    def _run_pipeline(self, pipeline):
        """Run an argv-only binary pipeline (used by external audio tools)."""
        if not pipeline:
            return 0
        if self._is_cancelled():
            return -1
        processes = []
        threads = []
        previous_stdout = None
        try:
            for index, command in enumerate(pipeline):
                if self._is_cancelled():
                    return -1
                last = index == len(pipeline) - 1
                kwargs = dict(
                    stdin=(previous_stdout if previous_stdout is not None
                           else subprocess.DEVNULL),
                    stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    bufsize=0, **_session_kwargs())
                try:
                    proc = subprocess.Popen(command, **kwargs)
                except OSError as exc:
                    self.log_line.emit(
                        f"[error] cannot start pipeline stage {index + 1}: "
                        f"{exc}: {_format_cmd(command)}")
                    return -1
                if previous_stdout is not None:
                    try:
                        previous_stdout.close()
                    except (OSError, ValueError):
                        pass
                    previous_stdout = None
                processes.append(proc)
                with self._lock:
                    self._pipeline_procs = list(processes)
                previous_stdout = proc.stdout
                err_thread = threading.Thread(
                    target=_pump_lines,
                    args=(proc.stderr, self.log_line.emit,
                          f"[pipeline {index + 1}] ", True, None),
                    daemon=True)
                err_thread.start()
                threads.append(err_thread)
                if last:
                    out_thread = threading.Thread(
                        target=_pump_lines,
                        args=(proc.stdout, self.log_line.emit, "", False, None),
                        daemon=True)
                    out_thread.start()
                    threads.append(out_thread)

            while True:
                if self._is_cancelled():
                    for proc in processes:
                        _terminate_process(proc, timeout=1.0)
                    self.log_line.emit("[info] pipeline cancelled")
                    return -1
                if (all(not t.is_alive() for t in threads) and
                        all(p.poll() is not None for p in processes)):
                    break
                time.sleep(0.05)

            for proc in processes:
                while proc.poll() is None:
                    if self._is_cancelled():
                        for other in processes:
                            _terminate_process(other, timeout=1.0)
                        self.log_line.emit("[info] pipeline cancelled")
                        return -1
                    time.sleep(0.02)

            for thread in threads:
                thread.join(timeout=1.0)

            for index, proc in enumerate(processes):
                if proc.returncode not in (0, None):
                    self.log_line.emit(
                        f"[error] pipeline stage {index + 1} failed "
                        f"(exit code {proc.returncode}): "
                        f"{_format_cmd(pipeline[index])}")
                    return proc.returncode
            return 0
        except Exception as exc:  # pragma: no cover - defensive
            self.log_line.emit(f"[error] pipeline error: {exc}")
            return -1
        finally:
            if previous_stdout is not None:
                try:
                    previous_stdout.close()
                except (OSError, ValueError):
                    pass
            for proc in processes:
                if proc.poll() is None:
                    _terminate_process(proc, timeout=1.0)
                else:
                    _close_pipes(proc)
            for thread in threads:
                thread.join(timeout=0.5)
            with self._lock:
                self._pipeline_procs = []

    # ------------------------------------------------------------------ #
    # Main job loop
    # ------------------------------------------------------------------ #
    def _run_direct_command(self, job, cmd, index, total):
        """Run a normal command, returning (code, cancelled)."""
        proc = None
        stdout_thread = None
        stderr_thread = None
        cancelled = False
        try:
            try:
                proc = subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                    stderr=subprocess.PIPE, bufsize=0,
                    **_session_kwargs())
            except OSError as exc:
                self.log_line.emit(
                    f"[error] cannot start command: {exc}: "
                    f"{_format_cmd(cmd)}")
                return -1, False
            with self._lock:
                self._proc = proc
            if self._is_cancelled():
                _terminate_process(proc, timeout=1.0)
                return -1, True

            lines = queue.Queue()
            stdout_thread = threading.Thread(
                target=_pump_lines,
                args=(proc.stdout, None, "", False, lines), daemon=True)
            stderr_thread = threading.Thread(
                target=_pump_lines,
                args=(proc.stderr, self.log_line.emit, "", True, None),
                daemon=True)
            stdout_thread.start()
            stderr_thread.start()

            start = time.time()
            last_emit = 0.0
            frac = 0.0
            best_frac = 0.0
            fps = speed = "-"
            duration = getattr(job, "duration", 0.0) or 0.0
            label = job.label

            while True:
                if self._is_cancelled():
                    cancelled = True
                    break
                try:
                    line = lines.get(timeout=0.1)
                except queue.Empty:
                    if (proc.poll() is not None and
                            not stdout_thread.is_alive()):
                        break
                    continue
                if line is None:
                    break
                m = _PROGRESS_KEYS.match(line.strip())
                if m:
                    key, value = m.group(1), m.group(2).strip()
                    if key in ("out_time_us", "out_time_ms", "out_time"):
                        secs = None
                        if key == "out_time":
                            mt = re.search(
                                r"(\d+):(\d+):(\d+)(?:\.(\d+))?", value)
                            if mt:
                                h, mi, s = (int(mt.group(1)),
                                            int(mt.group(2)),
                                            int(mt.group(3)))
                                fs = mt.group(4) or ""
                                frac_s = float("0." + fs) if fs else 0.0
                                secs = h * 3600 + mi * 60 + s + frac_s
                        else:
                            secs = _parse_seconds(value)
                        if secs is not None and duration > 0 and total > 0:
                            frac = min(1.0, max(0.0, secs / duration))
                            if frac > best_frac:
                                best_frac = frac
                            pct = int(((index + best_frac) / total) * 100)
                            self.progress.emit(min(100, pct), label)
                    elif key == "fps":
                        fps = value or "-"
                    elif key == "speed":
                        raw_speed = value.strip()
                        if (not raw_speed or
                                raw_speed.upper().startswith("N/A") or
                                raw_speed.lower() in ("nan", "none")):
                            speed = "N/A"
                        elif raw_speed.lower().endswith("x"):
                            speed = raw_speed
                        else:
                            speed = raw_speed + "x"
                    elif key == "progress" and value.lower() == "end":
                        best_frac = 1.0
                        if total > 0:
                            pct = int(((index + 1) / total) * 100)
                            self.progress.emit(min(100, pct), label)
                    now = time.time()
                    if now - last_emit >= 0.4:
                        last_emit = now
                        elapsed = now - start
                        bf = best_frac if best_frac > 0.01 else frac
                        if bf > 0.01:
                            eta = elapsed * (1.0 - bf) / bf
                        else:
                            eta = elapsed
                        self.stats.emit(
                            f"fps {fps or '-'}  ·  {speed or '-'}  ·  "
                            f"ETA {int(eta // 60):02d}:{int(eta % 60):02d}")
                    continue
                if line:
                    self.log_line.emit(line)

            if cancelled or self._is_cancelled():
                cancelled = True
                _terminate_process(proc, timeout=2.0)
            else:
                while proc.poll() is None:
                    if self._is_cancelled():
                        cancelled = True
                        _terminate_process(proc, timeout=2.0)
                        break
                    time.sleep(0.05)
            if stdout_thread is not None:
                stdout_thread.join(timeout=1.0)
            if stderr_thread is not None:
                stderr_thread.join(timeout=1.0)
            if proc.poll() is None:
                _terminate_process(proc, timeout=1.0)
            code = -1 if cancelled else proc.returncode
            if cancelled:
                self.log_line.emit(f"[info] cancelled: {label}")
            elif code != 0:
                self.log_line.emit(
                    f"[error] command failed (exit code {code}): "
                    f"{_format_cmd(cmd)}")
            return code, cancelled
        except Exception as exc:  # pragma: no cover - defensive
            self.log_line.emit(f"[error] job '{job.label}' failed: {exc}")
            if proc is not None and proc.poll() is None:
                _terminate_process(proc, timeout=1.0)
            return -1, self._is_cancelled()
        finally:
            if proc is not None:
                if proc.poll() is None:
                    _terminate_process(proc, timeout=1.0)
                else:
                    _close_pipes(proc)
                with self._lock:
                    if self._proc is proc:
                        self._proc = None

    def run(self):
        total = len(self.jobs)
        abort_remaining = False
        try:
            for i, job in enumerate(self.jobs):
                if self._is_cancelled():
                    break
                label = str(getattr(job, "label", i))
                if abort_remaining:
                    self.log_line.emit(
                        f"[skip] {label}: previous job failed")
                    self.job_done.emit(i, -1)
                    continue
                self.job_started.emit(i, label)

                cancelled = False
                code = -1
                try:
                    cmd = list(getattr(job, "cmd", []) or [])
                    measures = getattr(job, "measures", None) or []
                    for measure in measures:
                        if self._is_cancelled():
                            cancelled = True
                            break
                        values = self._run_measure(measure)
                        if self._is_cancelled():
                            cancelled = True
                            break
                        if not values:
                            self.log_line.emit(
                                f"[warning] loudnorm measurement failed for "
                                f"'{label}'; falling back to single-pass "
                                "loudnorm")
                        cmd = self._apply_substitutions(
                            cmd, measure.tokens, values)
                    if cancelled:
                        self.job_done.emit(i, -1)
                        break
                    if self._is_cancelled():
                        self.job_done.emit(i, -1)
                        break

                    pipeline = getattr(job, "pipeline", None) or []
                    if pipeline:
                        code = self._run_pipeline(pipeline)
                        if self._is_cancelled() and code != 0:
                            cancelled = True
                        elif code != 0:
                            self.log_line.emit(
                                f"[error] job '{label}' pipeline failed "
                                f"(exit code {code})")
                    else:
                        code, cancelled = self._run_direct_command(
                            job, cmd, i, total)
                    installed = self._finalize_job(job, code)
                    if code == 0 and not installed:
                        code = -1
                except Exception as exc:  # pragma: no cover - defensive
                    self.log_line.emit(
                        f"[error] job '{label}' crashed: {exc}")
                    code = -1

                self.job_done.emit(i, code)
                if code != 0 and getattr(job, "stop_on_failure", True):
                    abort_remaining = True
                if cancelled or self._is_cancelled():
                    break
        finally:
            self.all_done.emit()


class CropThread(QThread):
    finished_ok = pyqtSignal(object)  # (w, h, x, y) or None

    def __init__(self, cmd, parent=None, timeout=60):
        super().__init__(parent)
        self.cmd = cmd
        self.timeout = timeout
        self._proc = None
        self._lock = threading.Lock()
        self._cancel_event = threading.Event()
        self._cancel = False

    def cancel(self):
        self._cancel = True
        self._cancel_event.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            _signal_process(proc, force=False)

    def run(self):
        proc = None
        reader = None
        data = bytearray()
        result = None
        try:
            try:
                proc = subprocess.Popen(
                    self.cmd, stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                    bufsize=0, **_session_kwargs())
            except OSError:
                self.finished_ok.emit(None)
                return
            with self._lock:
                self._proc = proc

            def drain():
                try:
                    while True:
                        chunk = proc.stderr.read(4096)
                        if not chunk:
                            break
                        data.extend(chunk)
                except (OSError, ValueError):
                    pass
                finally:
                    try:
                        proc.stderr.close()
                    except (OSError, ValueError):
                        pass

            reader = threading.Thread(target=drain, daemon=True)
            reader.start()
            deadline = time.monotonic() + max(0.01, float(self.timeout))
            timed_out = False
            while proc.poll() is None:
                if self._cancel or self._cancel_event.is_set():
                    _terminate_process(proc, timeout=1.0)
                    break
                if time.monotonic() >= deadline:
                    timed_out = True
                    _terminate_process(proc, timeout=1.0)
                    break
                time.sleep(0.05)
            if proc.poll() is None:
                _terminate_process(proc, timeout=1.0)
            reader.join(timeout=1.0)
            if (not timed_out and
                    not (self._cancel or self._cancel_event.is_set())):
                result = parse_cropdetect(
                    data.decode("utf-8", errors="replace"))
        except Exception:
            result = None
        finally:
            if proc is not None:
                if proc.poll() is None:
                    _terminate_process(proc, timeout=1.0)
                _close_pipes(proc)
            with self._lock:
                self._proc = None
        self.finished_ok.emit(result)


class HwDetectThread(QThread):
    result = pyqtSignal(set)

    def __init__(self, ffmpeg, parent=None):
        super().__init__(parent)
        self.ffmpeg = ffmpeg

    def run(self):
        try:
            encoders = (detect_hw_encoders(self.ffmpeg) |
                        detect_software_encoders(self.ffmpeg))
        except Exception:
            encoders = set()
        self.result.emit(encoders)


class DownloadThread(QThread):
    """Download + extract a static archive with required/optional binaries."""

    progress = pyqtSignal(int)
    status = pyqtSignal(str)
    succeeded = pyqtSignal(str)
    failed = pyqtSignal(str)

    def __init__(self, url, label, required, optional=(), fallbacks=(),
                 parent=None, expected_sha256=None):
        super().__init__(parent)
        self.url = url
        self.label = label
        self.required = tuple(required)
        self.optional = tuple(optional)
        self.fallbacks = list(fallbacks)
        self.expected_sha256 = expected_sha256
        self._cancel = False
        self._cancel_event = threading.Event()

    def cancel(self):
        self._cancel = True
        self._cancel_event.set()

    @staticmethod
    def binary_path(name):
        return os.path.join(BINARY_DIR, name + (".exe" if IS_WINDOWS else ""))

    @classmethod
    def has_binary(cls, name):
        return os.path.exists(cls.binary_path(name))

    def _check_cancel(self):
        if self._cancel or self._cancel_event.is_set():
            raise RuntimeError("download cancelled")

    def _download(self, url, dest):
        request = urllib.request.Request(
            url, headers={"User-Agent": "AutoFFmpegGui/2"})
        self._check_cancel()
        try:
            with urllib.request.urlopen(request, timeout=30) as response, \
                    open(dest, "wb") as out:
                total = int(response.headers.get("Content-Length", 0) or 0)
                done = 0
                while True:
                    self._check_cancel()
                    chunk = response.read(256 * 1024)
                    if not chunk:
                        break
                    out.write(chunk)
                    done += len(chunk)
                    if total:
                        self.progress.emit(min(95, int(done * 95 / total)))
                    self._check_cancel()
        except Exception:
            try:
                if os.path.exists(dest):
                    os.remove(dest)
            except OSError:
                pass
            raise

    def _atomic_install_from_stream(self, src, target):
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        tmp = target + ".tmp"
        try:
            with open(tmp, "wb") as dst:
                shutil.copyfileobj(src, dst)
            make_executable(tmp)
            os.replace(tmp, target)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise

    def _atomic_install_file(self, src, target):
        os.makedirs(os.path.dirname(target) or ".", exist_ok=True)
        tmp = target + ".tmp"
        try:
            shutil.copy2(src, tmp)
            make_executable(tmp)
            os.replace(tmp, target)
        except Exception:
            try:
                if os.path.exists(tmp):
                    os.remove(tmp)
            except OSError:
                pass
            raise

    def _extract(self, archive, names):
        installed = []
        if archive.endswith(".zip"):
            with zipfile.ZipFile(archive) as package:
                members = package.namelist()
                for name in names:
                    accepted = {name.lower(), (name + ".exe").lower()}
                    member = next(
                        (m for m in members
                         if Path(m).name.lower() in accepted), None)
                    if not member:
                        continue
                    target = self.binary_path(name)
                    with package.open(member) as src:
                        self._atomic_install_from_stream(src, target)
                    installed.append(name)
        else:
            mode = "r:xz" if archive.endswith(".xz") else "r:gz"
            with tarfile.open(archive, mode=mode) as package:
                members = package.getmembers()
                for name in names:
                    member = next(
                        (m for m in members
                         if Path(m.name).name == name), None)
                    if not member:
                        continue
                    source = package.extractfile(member)
                    if source is None:
                        continue
                    target = self.binary_path(name)
                    with source:
                        self._atomic_install_from_stream(source, target)
                    installed.append(name)
        return installed

    def _verify(self, url, path, expected=None):
        checksum = expected
        if not checksum:
            try:
                checksum = expected_sha256_for_url(url)
            except Exception:
                checksum = None
        if checksum:
            if not verify_download(url, path, checksum):
                raise RuntimeError(
                    f"checksum verification failed for {self.label}")

    def run(self):
        suffix = (".zip" if self.url.lower().endswith(".zip")
                  else ".tar.xz" if self.url.lower().endswith(".xz")
                  else ".tar.gz")
        temp_dir = tempfile.mkdtemp(prefix="autoffmpeg-static-download-")
        archive = os.path.join(temp_dir, "archive" + suffix)
        try:
            self.status.emit(f"Downloading {self.label}...")
            self._download(self.url, archive)
            self._verify(self.url, archive, self.expected_sha256)
            self.status.emit("Extracting binaries...")
            os.makedirs(BINARY_DIR, exist_ok=True)
            installed = self._extract(archive, self.required + self.optional)

            missing = [n for n in self.required if not self.has_binary(n)]
            if missing:
                raise RuntimeError(
                    f"required binary not found in archive: "
                    f"{', '.join(missing)}")

            for name in self.optional:
                if self.has_binary(name):
                    continue
                self._check_cancel()
                system = shutil.which(name)
                if system:
                    self.status.emit(f"Using system {name}: {system}")
                    self._atomic_install_file(system, self.binary_path(name))
                    installed.append(f"{name} (system fallback)")
                    continue
                for item in self.fallbacks:
                    fallback_url = item[0]
                    fallback_label = item[1]
                    fallback_sha = item[2] if len(item) > 2 else None
                    fsuffix = (".zip" if fallback_url.lower().endswith(".zip")
                               else ".tar.xz"
                               if fallback_url.lower().endswith(".xz")
                               else ".tar.gz")
                    farchive = os.path.join(
                        temp_dir, f"fallback-{name}{fsuffix}")
                    try:
                        self.status.emit(
                            f"Downloading {name} fallback: "
                            f"{fallback_label}...")
                        self._download(fallback_url, farchive)
                        self._verify(fallback_url, farchive, fallback_sha)
                        self._extract(farchive, (name,))
                        if self.has_binary(name):
                            installed.append(f"{name} (fallback archive)")
                            break
                    except Exception as exc:
                        self.status.emit(f"{name} fallback failed: {exc}")
                    finally:
                        try:
                            os.remove(farchive)
                        except OSError:
                            pass
                if not self.has_binary(name):
                    raise RuntimeError(f"could not find {name} anywhere")

            self.status.emit(
                f"Extraction complete: {', '.join(installed)}")
            self.progress.emit(100)
            self.succeeded.emit(BINARY_DIR)
        except Exception as exc:
            self.failed.emit(str(exc))
        finally:
            shutil.rmtree(temp_dir, ignore_errors=True)
