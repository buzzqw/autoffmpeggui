# -*- coding: utf-8 -*-
"""Regression tests for the core.py improvements (pure command building)."""

import os
import tempfile
import unittest
from pathlib import Path

from autoffmpeg.config import Binaries
from autoffmpeg.core import (
    AudioSelection,
    AvisynthOptions,
    CONTAINER_SUFFIXES,
    DENOISE_FILTERS,
    EncodeJob,
    EncodeOptions,
    InputPlan,
    ProbeInfo,
    QUALITY_METRIC_FILTERS,
    SUPPORTED_CONTAINERS,
    SubtitleSelection,
    VALID_HWACCEL_MODES,
    adaptive_crf_bounds,
    build_adaptive_crf_probe_command,
    build_audio_plan,
    build_burn_filter,
    build_elementary_jobs,
    build_external_audio_jobs,
    build_external_video_jobs,
    build_extra_filters,
    build_ffmpeg_mux_command,
    build_filter_args,
    build_jobs,
    build_measure_quality_command,
    build_mkvmerge_command,
    build_quality_measure_command,
    build_stream_args,
    build_video_args,
    choose_adaptive_crf,
    cleanup_paths,
    compute_loudnorm,
    cropdetect_command,
    default_output,
    default_pix_fmt_for,
    default_quality_for_family,
    effective_duration,
    effective_family,
    effective_hw,
    elementary_track_details,
    escape_filter_arg,
    escape_x265_path,
    extract_frames_command,
    generated_files_dir,
    hdr_parts,
    hw_supports_hdr,
    hwaccel_input_args,
    job_from_dict,
    job_to_dict,
    merge_video_option_args,
    next_adaptive_crf,
    parse_cropdetect,
    parse_quality_metrics,
    plan_dovi,
    probe_duration,
    quality_metric_name,
    resolve_outputfile,
    safe_cleanup_paths,
    strip_unresolved_loudnorm,
    two_pass_supported,
)


class TestTwoPassImprovements(unittest.TestCase):
    def _mk_source(self, td, name="source.mkv"):
        path = os.path.join(td, name)
        Path(path).write_bytes(b"")
        return path

    def test_direct_two_pass_pass1_is_video_only_and_unique_passlog(self):
        with tempfile.TemporaryDirectory() as td:
            source = self._mk_source(td)
            output = os.path.join(td, "out.mp4")
            options = EncodeOptions(
                inputfile=source, outputfile=output,
                preset={"family": "x264", "xpreset": "medium"},
                mode="2-pass bitrate", bitrate=2000,
                audio=[AudioSelection(0, codec="AAC", bitrate=128)],
                normalize=True, keep_metadata=False, keep_chapters=False)
            probe = ProbeInfo(has_video=True, duration=10,
                              audio_tracks=[{"codec_name": "ac3"}])
            jobs = build_jobs(options, probe, Binaries(ffmpeg="ffmpeg",
                                                       mkvmerge="missing"))
            self.assertEqual(len(jobs), 2)
            p1, p2 = jobs
            self.assertIn("-pass", p1.cmd)
            self.assertIn("1", p1.cmd)
            self.assertIn("-pass", p2.cmd)
            self.assertIn("2", p2.cmd)
            self.assertIn("null", p1.cmd)
            self.assertIn(os.devnull, p1.cmd)
            self.assertNotIn(output, p1.cmd)
            self.assertNotIn("-filter_complex", p1.cmd)
            self.assertNotIn("__LN_I_0__", " ".join(p1.cmd))
            self.assertFalse(any("a:0" in a for a in p1.cmd))
            self.assertNotIn("+faststart", p1.cmd)
            self.assertNotIn("-map_metadata", p1.cmd)
            self.assertEqual(p1.measures, [])
            passlogs = [p2.cmd[i + 1] for i, a in enumerate(p2.cmd)
                        if a == "-passlogfile"]
            self.assertEqual(len(passlogs), 1)
            self.assertIn("autoffmpeg2pass_", passlogs[0])
            self.assertTrue(any(passlogs[0] in path for path in p2.cleanup))
            self.assertEqual(p1.cleanup, [])
            self.assertEqual(p2.final_output, output)
            self.assertTrue(any(passlogs[0] in a for a in p1.cmd))

    def test_elementary_two_pass_pass1_null_pass2_final(self):
        with tempfile.TemporaryDirectory() as td:
            source = self._mk_source(td)
            options = EncodeOptions(
                inputfile=source, mode="2-pass bitrate", bitrate=1000,
                preset={"family": "x265", "xpreset": "medium"})
            probe = ProbeInfo(has_video=True, duration=5)
            jobs = build_elementary_jobs(options, probe)
            video_jobs = [j for j in jobs if j.is_video]
            self.assertEqual(len(video_jobs), 2)
            p1, p2 = video_jobs
            self.assertIn("null", p1.cmd)
            self.assertIn(os.devnull, p1.cmd)
            self.assertIn("-f", p1.cmd)
            self.assertIn("null", p1.cmd[p1.cmd.index("-f") + 1])
            self.assertNotIn("hevc", p1.cmd)
            self.assertTrue(p2.cmd[-1].endswith("_video.hevc"))
            self.assertTrue(any("autoffmpeg2pass_" in x for x in p2.cleanup))
            self.assertNotIn("autoffmpeg2pass", " ".join(p1.cleanup))
            self.assertEqual(p1.cleanup, [])

    def test_av1_svt_two_pass_degrades_to_single_pass(self):
        with tempfile.TemporaryDirectory() as td:
            source = self._mk_source(td)
            options = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "out.mp4"),
                mode="2-pass bitrate", bitrate=2500,
                preset={"family": "av1", "encoder": "libsvtav1"},
                audio=[])
            probe = ProbeInfo(has_video=True, duration=5)
            logs = []
            jobs = build_jobs(options, probe, Binaries(
                ffmpeg="ffmpeg", mkvmerge="missing"), log=logs.append)
            self.assertEqual(len(jobs), 1)
            self.assertNotIn("-pass", jobs[0].cmd)
            self.assertIn("-preset", jobs[0].cmd)

    def test_libaom_rawargs_gets_pass_with_bitrate(self):
        options = EncodeOptions(
            preset={"family": "av1",
                    "rawargs": "-c:v libaom-av1 -b:v 1500k".split()},
            mode="2-pass bitrate", bitrate=1500)
        self.assertTrue(two_pass_supported(options, "av1"))
        args = build_video_args(options, ProbeInfo(has_video=True), passno=2)
        self.assertIn("-pass", args)
        self.assertEqual(args[args.index("-pass") + 1], "2")
        svt = EncodeOptions(
            preset={"family": "av1",
                    "rawargs": "-c:v libsvtav1 -b:v 1500k".split()},
            mode="2-pass bitrate", bitrate=1500)
        self.assertFalse(two_pass_supported(svt, "av1"))
        self.assertNotIn("-pass", build_video_args(
            svt, ProbeInfo(has_video=True), passno=2))

    def test_default_presets_av1_svt_and_x266(self):
        av1 = EncodeOptions(preset={"family": "av1",
                                    "rawargs": "-c:v libsvtav1".split()},
                            mode="Quality (CRF)", quality=30)
        args = build_video_args(av1, ProbeInfo(has_video=True))
        self.assertIn("-preset", args)
        self.assertEqual(args[args.index("-preset") + 1], "8")
        x266 = EncodeOptions(preset={"family": "x266"},
                             mode="Quality (CRF)", quality=30)
        args = build_video_args(x266, ProbeInfo(has_video=True))
        self.assertIn("-preset", args)
        self.assertIn("-qp", args)
        self.assertIsInstance(default_quality_for_family("x265"), int)


class TestLoudnorm(unittest.TestCase):
    def test_compute_returns_initial_values_and_offset_separately(self):
        raw = ('{ "input_i" : "-18.00", "input_tp" : "-3.00", '
               '"input_lra" : "9.00", "input_thresh" : "-30.00", '
               '"target_offset" : "2.00" }')
        values = compute_loudnorm(raw)
        self.assertEqual(values["I"], "-18.00")
        self.assertEqual(values["TP"], "-3.00")
        self.assertEqual(values["LRA"], "9.00")
        self.assertEqual(values["TH"], "-30.00")
        self.assertEqual(values["OFF"], "2.00")

    def test_compute_rejects_inf_nan_and_uses_last_json(self):
        self.assertEqual(compute_loudnorm(
            '{"input_i":"-inf","input_tp":"-3","input_lra":"9",'
            '"input_thresh":"-30","target_offset":"0"}'), {})
        self.assertEqual(compute_loudnorm(
            '{"input_i":"nan","input_tp":"-3","input_lra":"9",'
            '"input_thresh":"-30","target_offset":"0"}'), {})
        raw = ('noise { "input_i" : "-20.00", "input_tp" : "-2.00", '
               '"input_lra" : "5.00", "input_thresh" : "-30.00", '
               '"target_offset" : "1.00" } tail '
               '{ "input_i" : "-16.00", "input_tp" : "-1.00", '
               '"input_lra" : "7.00", "input_thresh" : "-25.00", '
               '"target_offset" : "0.50" }')
        values = compute_loudnorm(raw)
        self.assertEqual(values["I"], "-16.00")
        self.assertEqual(values["OFF"], "0.50")

    def test_audio_plan_uses_custom_target_trim_and_aresample(self):
        options = EncodeOptions(
            inputfile="/tmp/in.mkv", normalize=True,
            loudnorm_i=-20.0, loudnorm_tp=-2.0, loudnorm_lra=8.0,
            trim_start="1", trim_end="5",
            audio=[AudioSelection(0, codec="AAC", bitrate=128)])
        _, filters, measures, _ = build_audio_plan(options, ProbeInfo())
        self.assertIn("I=-20:TP=-2:LRA=8", filters[0])
        self.assertIn("__LN_I_0__", filters[0])
        measure = measures[0].cmd
        self.assertIn("I=-20:TP=-2:LRA=8", " ".join(measure))
        self.assertIn("-ss", measure)
        self.assertLess(measure.index("-ss"), measure.index("-i"))
        self.assertIn("-to", measure)
        self.assertLess(measure.index("-to"), measure.index("-i"))
        self.assertTrue(any("aresample=48000" in x for x in measure))

    def test_strip_unresolved_loudnorm_removes_measured_params(self):
        cmd = ["ffmpeg", "-vf",
               "aresample=48000,loudnorm=I=-16:TP=-1.5:LRA=11:"
               "measured_I=__LN_I_0__:measured_TP=__LN_TP_0__:"
               "measured_LRA=__LN_LRA_0__:measured_thresh=__LN_TH_0__:"
               "offset=__LN_OFF_0__:linear=true"]
        out = strip_unresolved_loudnorm(cmd)
        self.assertNotIn("__LN_", " ".join(out))
        self.assertNotIn("measured_I", out[2])
        self.assertIn("linear=true", out[2])
        self.assertIn("loudnorm=I=-16", out[2])


class TestAudioImprovements(unittest.TestCase):
    def test_new_codecs(self):
        for codec, encoder in (("Opus", "libopus"),
                               ("E-AC-3", "eac3"),
                               ("DTS", "dca")):
            options = EncodeOptions(
                inputfile="/tmp/in.mkv",
                audio=[AudioSelection(0, codec=codec, bitrate=192)])
            codec_args, _, _, _ = build_audio_plan(options, ProbeInfo())
            self.assertIn(encoder, codec_args)

    def test_unknown_codec_logs_and_skips(self):
        logs = []
        options = EncodeOptions(
            inputfile="/tmp/in.mkv",
            audio=[AudioSelection(0, codec="MadeUp", bitrate=128)])
        codec_args, filters, measures, maps = build_audio_plan(
            options, ProbeInfo(), log=logs.append)
        self.assertEqual(codec_args, [])
        self.assertTrue(logs and "MadeUp" in logs[0])

    def test_downmix_5_1_to_stereo_uses_pan(self):
        options = EncodeOptions(
            inputfile="/tmp/in.mkv",
            audio=[AudioSelection(0, codec="AAC", bitrate=128,
                                  channels="2")])
        probe = ProbeInfo(audio_tracks=[{"channels": 6}])
        _, filters, _, maps = build_audio_plan(options, probe)
        self.assertIn("pan=stereo", filters[0])
        self.assertIn("c0=", filters[0])
        self.assertEqual(maps, ["-map", "[a0]"])
        copy_options = EncodeOptions(
            inputfile="/tmp/in.mkv", trim_start="2", trim_end="4",
            audio=[AudioSelection(0, codec="Copy", channels="2")])
        _, copy_filters, _, _ = build_audio_plan(copy_options, probe)
        self.assertEqual(copy_filters, [])

    def test_external_audio_extract_trim_is_input_side(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mp4")
            Path(source).write_bytes(b"")
            options = EncodeOptions(
                inputfile=source,
                outputfile=os.path.join(td, "out.mp4"),
                trim_start="1", trim_end="2",
                preset={"family": "x264", "xpreset": "ultrafast"},
                audio=[AudioSelection(0, codec="MP3", encoder="lame",
                                      bitrate=96)],
                audio_tools={"lame": "/usr/bin/lame"})
            jobs, files = build_external_audio_jobs(
                options, ProbeInfo(duration=10), InputPlan(inputs=[source]),
                output_dir=td)
            extract = jobs[0].pipeline[0]
            self.assertLess(extract.index("-ss"), extract.index("-i"))
            self.assertLess(extract.index("-to"), extract.index("-i"))


class TestMetadataAndMux(unittest.TestCase):
    def test_direct_metadata_and_chapter_flags(self):
        with tempfile.NamedTemporaryFile(suffix=".mkv", delete=False) as fh:
            source = fh.name
        try:
            base = dict(inputfile=source, outputfile="/tmp/out.mp4",
                        preset={"family": "x264", "xpreset": "medium"})
            cmd = build_jobs(EncodeOptions(**base),
                             ProbeInfo(has_video=True))[0].cmd
            self.assertIn("-map_metadata", cmd)
            self.assertEqual(cmd[cmd.index("-map_metadata") + 1], "-1")
            self.assertEqual(cmd[cmd.index("-map_chapters") + 1], "-1")
            cmd = build_jobs(EncodeOptions(keep_metadata=True,
                                           keep_chapters=True, **base),
                             ProbeInfo(has_video=True))[0].cmd
            self.assertEqual(cmd[cmd.index("-map_metadata") + 1], "0")
            self.assertEqual(cmd[cmd.index("-map_chapters") + 1], "0")
        finally:
            os.unlink(source)

    def test_mkvmerge_chapters_attachments_track_names(self):
        tracks = [
            {"path": "/x/v.hevc", "kind": "video", "language": "ita",
             "default": True, "forced": True, "delay_ms": 120,
             "title": "Main"},
        ]
        cmd = build_mkvmerge_command(
            tracks, "/x/out.mkv", chapters="/x/source.mkv",
            attachments=[{"path": "/x/font.ttf"}, "/x/cover.jpg"])
        self.assertIn("--chapters", cmd)
        self.assertIn("/x/source.mkv", cmd)
        self.assertEqual(cmd.count("--attach-file"), 2)
        self.assertIn("--track-name", cmd)
        self.assertIn("0:Main", cmd)
        self.assertIn("--default-track", cmd)
        self.assertIn("--forced-track", cmd)

    def test_ffmpeg_mux_metadata_options(self):
        tracks = [{"path": "/x/a.mkv", "kind": "video", "language": "ita",
                   "title": "Main"}]
        options = EncodeOptions(keep_metadata=True, keep_chapters=True)
        cmd = build_ffmpeg_mux_command(tracks, "/x/out.mp4",
                                       options=options)
        self.assertIn("-nostdin", cmd)
        self.assertIn("-map_metadata", cmd)
        self.assertEqual(cmd[cmd.index("-map_metadata") + 1], "0")
        self.assertEqual(cmd[cmd.index("-map_chapters") + 1], "0")
        self.assertIn("+faststart", cmd)
        self.assertIn("title=Main", cmd)
        self.assertEqual(cmd.count("-y"), 1)

    def test_elementary_track_details_disposition_and_title(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            options = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "out.mkv"),
                preset={"family": "x264", "xpreset": "medium"},
                audio=[AudioSelection(0, codec="AAC", bitrate=96)])
            probe = ProbeInfo(
                has_video=True,
                audio_tracks=[{
                    "codec_name": "ac3", "channels": 6,
                    "disposition": {"default": 1, "forced": 1},
                    "tags": {"language": "ita", "title": "Italian"},
                    "delay_ms": 250}])
            tracks = elementary_track_details(options, probe)
            audio = next(t for t in tracks if t["kind"] == "audio")
            self.assertTrue(audio["default"])
            self.assertTrue(audio["forced"])
            self.assertEqual(audio["delay_ms"], 250)
            self.assertEqual(audio["title"], "Italian")
            self.assertEqual(audio["language"], "ita")


class TestMappingBatchAndBurn(unittest.TestCase):
    def test_batch_video_map_includes_stream_even_without_probe_video(self):
        options = EncodeOptions(batch=True)
        videos, subs, args = build_stream_args(
            options, ProbeInfo(has_video=False), False)
        self.assertIn("0:V:0", videos)
        self.assertIn("0:s?", subs)
        normal, _, _ = build_stream_args(
            EncodeOptions(), ProbeInfo(has_video=True), False)
        self.assertIn("0:V:0", normal)

    def test_filter_rounding_rotation_deinterlace(self):
        options = EncodeOptions(
            width=1280, height=721, mod=16, deinterlace=True,
            crop_l=10, crop_t=20)
        probe = ProbeInfo(vwidth=1920, vheight=1080, rotation=90)
        vf = build_filter_args(options, probe)
        joined = ",".join(vf)
        self.assertIn("transpose=1", joined)
        self.assertIn("bwdif=mode=send_frame:parity=auto:deint=interlaced",
                      joined)
        self.assertIn("flags=lanczos", joined)
        scale = next(f for f in vf if f.startswith("scale="))
        sizes = scale.split("=")[1].split(":")[:2]
        self.assertEqual([int(x) % 16 for x in sizes], [0, 0])
        crop = next(f for f in vf if f.startswith("crop="))
        dims = crop.split("=")[1].split(":")[:2]
        self.assertEqual([int(x) % 16 for x in dims], [0, 0])

    def test_burn_filter_multiple_text_subs_and_escaping(self):
        options = EncodeOptions(
            inputfile="/tmp/a:b,c.mkv",
            subs=[SubtitleSelection(0, burn=True),
                  SubtitleSelection(1, burn=True)])
        probe = ProbeInfo(subtitle_tracks=[
            {"codec_name": "subrip"}, {"codec_name": "ass"}])
        burn = build_burn_filter(options, probe)
        self.assertEqual(burn.count("subtitles="), 2)
        self.assertIn(":si=0", burn)
        self.assertIn(":si=1", burn)
        self.assertIn("a\\:b\\,c.mkv", burn)
        escaped = escape_filter_arg("/tmp/a:b,c;d'e[f]")
        for ch in (":", ",", ";", "'", "[", "]"):
            self.assertIn("\\" + ch, escaped)
        # Blu-ray / AviSynth source path must come from the input plan.
        bluray_plan = InputPlan(inputs=["bluray:/tmp/disc"], subtitle_index=0)
        burn_bluray = build_burn_filter(
            EncodeOptions(inputfile="/tmp/other.mkv",
                          subs=[SubtitleSelection(0, burn=True)]),
            ProbeInfo(subtitle_tracks=[{"codec_name": "subrip"}]),
            input_plan=bluray_plan)
        self.assertIn("bluray\\:/tmp/disc", burn_bluray)


class TestHdrAndDovi(unittest.TestCase):
    def test_hdr_parts_uses_probe_metadata_and_hdr10_params(self):
        options = EncodeOptions(hdr_mode="HDR10 (BT.2020 / PQ)")
        probe = ProbeInfo(
            pix_fmt="yuv422p10le", color_range="limited",
            chroma_location="topleft", master_display="PROBE-MD",
            max_cll="900", max_fall="350")
        hdr = hdr_parts(options, probe, "x265", 5000)
        self.assertEqual(hdr["pix"], "yuv422p10le")
        self.assertIn("-color_range", hdr["opts"])
        self.assertIn("-chroma_sample_location", hdr["opts"])
        params = hdr["opts"][hdr["opts"].index("-x265-params") + 1]
        self.assertIn("master-display=PROBE-MD", params)
        self.assertIn("max-cll=900,350", params)
        for token in ("hdr10=1", "repeat-headers=1", "hdr10-opt=1"):
            self.assertIn(token, params)

    def test_hdr_parts_av1_and_vp9_have_no_x265_params(self):
        options = EncodeOptions(hdr_mode="HDR10 (BT.2020 / PQ)")
        probe = ProbeInfo(pix_fmt="yuv420p10le")
        for family in ("av1", "vp9"):
            hdr = hdr_parts(options, probe, family, 4000)
            self.assertNotIn("-x265-params", hdr["opts"])
            self.assertIn("-color_primaries", hdr["opts"])
            self.assertEqual(hdr["pix"], "yuv420p10le")
            self.assertIsNone(hdr.get("force"))

    def test_effective_family_keeps_hdr_capable_and_forces_others(self):
        probe = ProbeInfo(source_hdr_info=("bt2020", "smpte2084", "bt2020nc"))
        av1 = EncodeOptions(preset={"family": "av1"}, hdr_mode="Auto (match source)")
        self.assertEqual(effective_family(av1, probe), "av1")
        mpeg = EncodeOptions(preset={"family": "mpeg4"},
                             hdr_mode="HDR10 (BT.2020 / PQ)")
        self.assertEqual(effective_family(mpeg, ProbeInfo()), "x265")

    def test_merge_x265_params_and_maxrate_dedup(self):
        hdr = {"pix": None, "vf": [], "note": None, "force": None,
               "opts": ["-maxrate", "1000k", "-bufsize", "2000k",
                        "-x265-params",
                        "colorprim=bt2020:transfer=smpte2084:aq-mode=2"]}
        video_args = build_video_args(
            EncodeOptions(
                preset={"family": "x265", "xpreset": "medium"},
                mode="1-pass bitrate", bitrate=3000,
                hdr_mode="HDR10 (BT.2020 / PQ)",
                encoder_options={"x265-params": "aq-mode=3",
                                 "preset": "slow"}),
            ProbeInfo(has_video=True))
        merged = merge_video_option_args(video_args, hdr["opts"])
        self.assertEqual(merged.count("-x265-params"), 1)
        self.assertEqual(merged.count("-maxrate"), 1)
        self.assertEqual(merged.count("-bufsize"), 1)
        params = merged[merged.index("-x265-params") + 1]
        self.assertIn("colorprim=bt2020", params)
        self.assertIn("aq-mode=3", params)
        self.assertNotIn("aq-mode=2", params)
        self.assertEqual(merged[merged.index("-maxrate") + 1], "3750k")

    def test_dovi_profile5_mode5_profile8_4_and_trim(self):
        with tempfile.NamedTemporaryFile(suffix=".bin", delete=False) as fh:
            dovi = fh.name
        try:
            options = EncodeOptions(
                inputfile="/tmp/in.mkv",
                hdr_mode="Dolby Vision (source RPU)", dovi_tool=dovi,
                trim_start="1", trim_end="10")
            plan = plan_dovi(options, ProbeInfo(source_dv=True, dv_profile=5))
            extract = plan["pre_jobs"][1].cmd
            self.assertEqual(extract[1:3], ["--mode", "5"])
            self.assertIn("dolby-vision-profile=8.1", plan["x265_params"])
            ff = plan["pre_jobs"][0].cmd
            self.assertLess(ff.index("-ss"), ff.index("-i"))
            self.assertLess(ff.index("-to"), ff.index("-i"))
            self.assertIn("-nostdin", ff)
            plan = plan_dovi(options, ProbeInfo(source_dv=True,
                                                dv_profile="8.4"))
            self.assertIn("dolby-vision-profile=8.4", plan["x265_params"])
            plan = plan_dovi(options, ProbeInfo(source_dv=True, dv_profile=9))
            self.assertIn("dolby-vision-profile=9", plan["x265_params"])
            logs = []
            plan = plan_dovi(
                EncodeOptions(
                    inputfile="/tmp/in.mkv",
                    hdr_mode="Dolby Vision (source RPU)", dovi_tool=dovi,
                    width=1920, height=1080),
                ProbeInfo(source_dv=True, dv_profile=8, vwidth=3840,
                          vheight=2160), log=logs.append)
            self.assertTrue(any("current" not in x and "resize" in x.lower()
                                or "Resized" in x or "resize" in x.lower()
                                for x in logs))
            self.assertTrue(plan.get("note"))
        finally:
            os.unlink(dovi)

    def test_escape_x265_path(self):
        self.assertEqual(escape_x265_path("C:/tmp/a:b.bin"),
                         "C\\:/tmp/a\\:b.bin")

    def test_sdr_tone_map_chain_hlg(self):
        options = EncodeOptions(hdr_mode="SDR (tone map to BT.709)")
        probe = ProbeInfo(
            source_hdr_info=("bt2020", "arib-std-b67", "bt2020nc"),
            color_range="tv")
        hdr = hdr_parts(options, probe, "x265", 5000)
        chain = ",".join(hdr["vf"])
        self.assertIn("transferin=arib-std-b67", chain)
        self.assertIn("matrixin=bt2020nc", chain)
        self.assertIn("tonemap=mobius", chain)
        self.assertIn("zscale=matrix=bt709:transfer=bt709:primaries=bt709:"
                      "range=limited", chain)
        for opt in ("-color_primaries", "-color_trc", "-colorspace",
                    "-color_range"):
            self.assertIn(opt, hdr["opts"])

    def test_default_pix_fmt_10bit_and_explicit_8bit_profile(self):
        probe = ProbeInfo(pix_fmt="yuv420p")
        self.assertEqual(
            default_pix_fmt_for(EncodeOptions(), probe, "x265", None,
                                ["-c:v", "libx265"], {}),
            "yuv420p10le")
        self.assertEqual(
            default_pix_fmt_for(EncodeOptions(), probe, "av1", None,
                                ["-c:v", "libsvtav1"], {}),
            "yuv420p10le")
        self.assertEqual(
            default_pix_fmt_for(
                EncodeOptions(), probe, "x265", None,
                ["-c:v", "libx265", "-profile:v", "main"], {}),
            "yuv420p")
        self.assertEqual(
            default_pix_fmt_for(EncodeOptions(), probe, "x264", None,
                                ["-c:v", "libx264"], {}),
            "yuv420p")
        probe10 = ProbeInfo(pix_fmt="yuv422p10le")
        self.assertEqual(
            default_pix_fmt_for(EncodeOptions(), probe10, "x265", None,
                                ["-c:v", "libx265"], {}),
            "yuv422p10le")


class TestHardwareImprovements(unittest.TestCase):
    def test_hw_encoder_quality_args(self):
        probe = ProbeInfo(has_video=True)
        cases = [
            ("x265", "nvenc", "hevc_nvenc", ["-preset", "p5", "-rc", "vbr",
                                              "-cq", "22", "-b:v", "0"]),
            ("x265", "qsv", "hevc_qsv", ["-preset", "slower",
                                         "-global_quality", "22",
                                         "-look_ahead", "1"]),
            ("x265", "vaapi", "hevc_vaapi", ["-rc_mode", "ICQ",
                                             "-global_quality", "22"]),
            ("x265", "amf", "hevc_amf", ["-rc", "vbr", "-cq", "22"]),
            ("x265", "videotoolbox", "hevc_videotoolbox", ["-q:v", "22"]),
        ]
        for family, hw, encoder, expected in cases:
            options = EncodeOptions(
                preset={"family": family}, mode="Quality (CRF)",
                quality=22, hw=hw, available_encoders={encoder})
            args = build_video_args(options, probe)
            self.assertEqual(args[0:2], ["-c:v", encoder], hw)
            for item in expected:
                self.assertIn(item, args, hw)

    def test_hw_hdr_support_and_upload_format(self):
        self.assertTrue(hw_supports_hdr("x265", "nvenc"))
        self.assertTrue(hw_supports_hdr("av1", "vaapi"))
        self.assertFalse(hw_supports_hdr("vp9", "vaapi"))
        self.assertFalse(hw_supports_hdr("x265", "amf"))
        options = EncodeOptions(
            preset={"family": "x265", "xpreset": "medium"},
            hdr_mode="HDR10 (BT.2020 / PQ)", hw="vaapi",
            available_encoders={"hevc_vaapi"})
        self.assertEqual(effective_hw(options, ProbeInfo()), "vaapi")
        with tempfile.NamedTemporaryFile(suffix=".mkv", delete=False) as fh:
            source = fh.name
        try:
            options.inputfile = source
            options.outputfile = "/tmp/out.mp4"
            cmd = build_jobs(options, ProbeInfo(has_video=True))[0].cmd
            vf = cmd[cmd.index("-vf") + 1]
            self.assertIn("format=p010le,hwupload", vf)
            self.assertNotIn("-x265-params", cmd)
            options.available_encoders = set()
            self.assertIsNone(effective_hw(options, ProbeInfo()))
        finally:
            os.unlink(source)

    def test_hardware_two_pass_keeps_multipass(self):
        with tempfile.NamedTemporaryFile(suffix=".mkv", delete=False) as fh:
            source = fh.name
        try:
            options = EncodeOptions(
                inputfile=source, outputfile="/tmp/out.mp4",
                preset={"family": "x265", "xpreset": "medium"},
                mode="2-pass bitrate", bitrate=3000, hw="nvenc",
                available_encoders={"hevc_nvenc"})
            logs = []
            jobs = build_jobs(options, ProbeInfo(has_video=True, duration=5),
                              log=logs.append)
            self.assertEqual(len(jobs), 1)
            self.assertIn("-multipass", jobs[0].cmd)
            self.assertIn("2pass-full", jobs[0].cmd)
            self.assertTrue(logs)
        finally:
            os.unlink(source)


class TestTrimDurationPreviewSerialization(unittest.TestCase):
    def test_effective_duration_and_input_side_trim(self):
        options = EncodeOptions(trim_start="10", trim_end="00:00:25")
        self.assertEqual(effective_duration(ProbeInfo(duration=100), options),
                         15.0)
        self.assertEqual(effective_duration(ProbeInfo(duration=10),
                                            EncodeOptions(trim_end="4")), 4.0)
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            options = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "out.mp4"),
                preset={"family": "x264", "xpreset": "medium"},
                trim_start="1", trim_end="3")
            job = build_jobs(options, ProbeInfo(has_video=True, duration=10),
                             Binaries(ffmpeg="ffmpeg", mkvmerge="missing"))[0]
            self.assertLess(job.cmd.index("-ss"), job.cmd.index("-i"))
            self.assertLess(job.cmd.index("-to"), job.cmd.index("-i"))
            self.assertEqual(job.duration, 2.0)

    def test_probe_duration_fallbacks(self):
        data = {
            "format": {"duration": "N/A",
                       "tags": {"DURATION": "00:00:12.500"}},
            "streams": [{"codec_type": "video", "duration_ts": "90000",
                         "time_base": "1/90000"}]}
        self.assertEqual(probe_duration(data), 12.5)
        rate = probe_duration({
            "format": {}, "streams": [
                {"codec_type": "video", "nb_frames": "48",
                 "avg_frame_rate": "24/1"}]})
        self.assertEqual(rate, 2.0)

    def test_preview_helpers_and_quality_command(self):
        crop = cropdetect_command("ffmpeg", "/tmp/in.mkv", 100)
        self.assertIn("-nostdin", crop)
        self.assertEqual(parse_cropdetect(
            "[cropdetect] crop=1920:800:0:140\n[cropdetect] crop=0:0:0:0"),
            (1920, 800, 0, 140))
        frames = extract_frames_command("ffmpeg", "/tmp/in.mkv", "/tmp",
                                        count=5, duration=10)
        self.assertIn("-nostdin", frames)
        self.assertEqual(frames[frames.index("-frames:v") + 1], "5")
        self.assertTrue(any("fps=0.5" in x for x in frames))
        quality = build_measure_quality_command(
            "ffmpeg", "/tmp/ref.mkv", "/tmp/dist.mkv", ("ssim", "psnr"))
        self.assertIn("-nostdin", quality)
        self.assertIn("ssim", " ".join(quality))
        self.assertIn("psnr", " ".join(quality))

    def test_queue_schema_three_and_robust_parsing(self):
        job = EncodeJob("Encode", ["ffmpeg", "-i", "x"], 12.5,
                        cleanup=["/tmp/a"],
                        final_output="/tmp/out.mp4",
                        temp_output="/tmp/out.part",
                        stop_on_failure=False)
        data = job_to_dict(job)
        self.assertEqual(data["schema"], 3)
        back = job_from_dict(data)
        self.assertEqual(back.final_output, "/tmp/out.mp4")
        self.assertEqual(back.temp_output, "/tmp/out.part")
        self.assertFalse(back.stop_on_failure)
        malformed = job_from_dict({
            "label": None, "cmd": "not-a-list", "duration": "bad",
            "measures": "nope", "cleanup": 42, "pipeline": ["bad", 3],
            "stop_on_failure": "yes"})
        self.assertIsInstance(malformed, EncodeJob)
        self.assertEqual(malformed.cmd, [])
        self.assertEqual(malformed.cleanup, [])
        self.assertEqual(malformed.pipeline, [])
        self.assertEqual(malformed.duration, 0.0)

    def test_cleanup_paths_never_deletes_stray_files(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            options = EncodeOptions(inputfile=source)
            directory = generated_files_dir(options, create=True)
            self.assertTrue(os.path.isfile(
                os.path.join(directory, ".autoffmpeg-owned")))
            generated = os.path.join(directory, "generated.mkv")
            Path(generated).write_bytes(b"x")
            stray = os.path.join(directory, "user.txt")
            Path(stray).write_text("keep")
            cleanup_paths([], root=directory, owned_files=["generated.mkv"])
            self.assertFalse(os.path.exists(generated))
            self.assertTrue(os.path.exists(stray))
            self.assertTrue(os.path.isdir(directory))
            os.remove(stray)
            safe_cleanup_paths([directory])
            self.assertFalse(os.path.exists(directory))


class TestEvolutionaryOptions(unittest.TestCase):
    def test_encode_options_defaults_are_backward_compatible(self):
        options = EncodeOptions()
        self.assertEqual(options.hwaccel, "")
        self.assertEqual(options.denoise, "off")
        self.assertFalse(options.deband)
        self.assertEqual(options.lut_path, "")
        self.assertEqual(options.quality_metric, "")
        self.assertEqual(options.adaptive_crf_target, 95.0)
        for mode in ("", "auto", "cuda", "qsv", "vaapi", "d3d11va",
                     "dxva2", "videotoolbox", "vulkan"):
            self.assertIn(mode, VALID_HWACCEL_MODES)
        self.assertIn("webm", SUPPORTED_CONTAINERS)
        self.assertIn("ts", SUPPORTED_CONTAINERS)
        self.assertIn("webm", CONTAINER_SUFFIXES)
        self.assertEqual(QUALITY_METRIC_FILTERS["vmaf"], "libvmaf")

    def test_hwaccel_input_args(self):
        self.assertEqual(hwaccel_input_args(EncodeOptions()), [])
        self.assertEqual(
            hwaccel_input_args(EncodeOptions(hwaccel="cuda")),
            ["-hwaccel", "cuda"])
        self.assertEqual(
            hwaccel_input_args(EncodeOptions(hwaccel="auto")),
            ["-hwaccel", "auto"])
        vaapi = hwaccel_input_args(EncodeOptions(hwaccel="vaapi"))
        self.assertEqual(vaapi[:3], ["-hwaccel", "vaapi", "-hwaccel_device"])
        self.assertEqual(
            hwaccel_input_args(EncodeOptions(
                hwaccel="cuda", mode="Remux (copy all)")), [])
        self.assertEqual(
            hwaccel_input_args(EncodeOptions(
                hwaccel="cuda", mode="Audio only")), [])
        self.assertEqual(
            hwaccel_input_args(EncodeOptions(hwaccel="bogus")), [])

    def test_hwaccel_applied_before_input_in_direct_elementary_external(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            base = dict(
                inputfile=source, outputfile=os.path.join(td, "out.mp4"),
                preset={"family": "x264", "xpreset": "ultrafast"},
                hwaccel="cuda")
            probe = ProbeInfo(has_video=True, duration=5)
            direct = build_jobs(EncodeOptions(**base), probe)[0].cmd
            self.assertIn("-hwaccel", direct)
            self.assertLess(direct.index("-hwaccel"), direct.index("-i"))
            self.assertEqual(direct[direct.index("-hwaccel") + 1], "cuda")

            elementary = build_elementary_jobs(
                EncodeOptions(inputfile=source, hwaccel="cuda",
                              preset={"family": "x264"}), probe)
            video = next(j for j in elementary if j.is_video)
            self.assertLess(video.cmd.index("-hwaccel"),
                            video.cmd.index("-i"))

            ext_options = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "ext.mp4"),
                preset={"family": "x264", "xpreset": "ultrafast"},
                external_video_encoder="x264",
                external_video_binary="/bin/true", hwaccel="cuda")
            ext_jobs = build_jobs(ext_options, probe)
            decoder = ext_jobs[0].pipeline[0]
            self.assertIn("-hwaccel", decoder)
            self.assertLess(decoder.index("-hwaccel"), decoder.index("-i"))
            self.assertEqual(decoder[decoder.index("-hwaccel") + 1], "cuda")

    def test_audio_only_does_not_add_hwaccel(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            options = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "out.mka"),
                mode="Audio only", hwaccel="cuda",
                audio=[AudioSelection(0, codec="AAC", bitrate=96)])
            job = build_jobs(options, ProbeInfo(duration=5))[0]
            self.assertNotIn("-hwaccel", job.cmd)


class TestVideoFiltersAndContainers(unittest.TestCase):
    def test_denoise_deband_lut_order_and_escaping(self):
        self.assertEqual(DENOISE_FILTERS["light"], "hqdn3d=1.5:1.5:6:6")
        options = EncodeOptions(
            denoise="medium", deband=True,
            lut_path="/tmp/lut:night,film.cube",
            resize=False, deinterlace=False)
        filters = build_filter_args(options, ProbeInfo())
        self.assertEqual(len(filters), 3)
        self.assertEqual(filters[0], "hqdn3d=3:3:9:9")
        self.assertEqual(
            filters[1], "deband=1thr=0.02:2thr=0.02:3thr=0.02:range=16")
        self.assertTrue(filters[2].startswith("lut3d='"))
        self.assertIn("\\:", filters[2])
        self.assertIn("\\,", filters[2])
        self.assertEqual(build_extra_filters(EncodeOptions()), [])

    def test_filters_full_order_with_crop_deinterlace_and_lut(self):
        options = EncodeOptions(
            width=1280, height=720, mod=16, deinterlace=True,
            denoise="strong", deband=True, lut_path="/tmp/a.cube")
        vf = build_filter_args(options, ProbeInfo(vwidth=1920, vheight=1080))
        joined = ",".join(vf)
        self.assertLess(joined.index("scale="),
                        joined.index("bwdif="))
        self.assertLess(joined.index("bwdif="),
                        joined.index("hqdn3d="))
        self.assertLess(joined.index("hqdn3d="),
                        joined.index("deband="))
        self.assertLess(joined.index("deband="),
                        joined.index("lut3d="))

    def test_avisynth_script_mode_still_skips_ffmpeg_filters(self):
        options = EncodeOptions(
            denoise="strong", deband=True, lut_path="/tmp/a.cube",
            avisynth=AvisynthOptions(enabled=True, filter_mode="script"))
        self.assertEqual(build_filter_args(options, ProbeInfo()), [])

    def test_webm_and_ts_outputs_have_no_mp4_flags(self):
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "source.mkv")
            Path(source).write_bytes(b"")
            for suffix in ("webm", "ts"):
                output = os.path.join(td, "out." + suffix)
                options = EncodeOptions(
                    inputfile=source, outputfile=output, container=suffix,
                    preset={"family": "x265", "xpreset": "ultrafast"})
                jobs = build_jobs(options, ProbeInfo(has_video=True,
                                                     duration=5))
                self.assertEqual(len(jobs), 1)
                cmd = jobs[0].cmd
                self.assertNotIn("+faststart", cmd)
                self.assertNotIn("-movflags", cmd)
                self.assertNotIn("-tag:v", cmd)
                self.assertTrue(cmd[-1].endswith(".part." + suffix))
                self.assertTrue(default_output(
                    EncodeOptions(inputfile=source, container=suffix),
                    ProbeInfo()).endswith("." + suffix))
                self.assertEqual(
                    resolve_outputfile(
                        EncodeOptions(inputfile=source,
                                      output_base=os.path.join(td, "out"),
                                      container=suffix),
                        ProbeInfo()), output)
            mov = EncodeOptions(
                inputfile=source, outputfile=os.path.join(td, "out.mov"),
                preset={"family": "x265", "xpreset": "ultrafast"})
            mov_cmd = build_jobs(mov, ProbeInfo(has_video=True))[0].cmd
            self.assertIn("-tag:v", mov_cmd)
            self.assertIn("+faststart", mov_cmd)


class TestQualityMetricsAndAdaptiveCrf(unittest.TestCase):
    def test_parse_quality_metrics_ssim_psnr_vmaf(self):
        ssim_raw = ("[Parsed_ssim_0 @ 0x1] SSIM Y:0.990000 (20.0) "
                    "U:0.980000 (17.0) V:0.985000 (18.0) "
                    "All:0.987654 (19.1)")
        self.assertEqual(parse_quality_metrics(ssim_raw), {"ssim": 0.987654})
        psnr_raw = ("[Parsed_psnr_0 @ 0x1] PSNR y:45.00 u:42.00 v:43.00 "
                    "average:42.12 min:30.00 max:50.00")
        self.assertEqual(parse_quality_metrics(psnr_raw), {"psnr": 42.12})
        vmaf_json = (
            '{"frames": [], "pooled_metrics": {"vmaf": {"min": 80.0, '
            '"max": 99.0, "mean": 95.321}}}\n'
            '{"frames": [], "pooled_metrics": {"vmaf": {"mean": 96.5}}}')
        self.assertEqual(parse_quality_metrics(vmaf_json), {"vmaf": 96.5})
        vmaf_line = "[libvmaf] VMAF score: 93.25"
        self.assertEqual(parse_quality_metrics(vmaf_line), {"vmaf": 93.25})
        self.assertEqual(parse_quality_metrics("nothing"), {})

    def test_quality_metric_name_and_command_extra_args(self):
        self.assertEqual(quality_metric_name(" SSIM "), "ssim")
        self.assertEqual(quality_metric_name("libvmaf"), "vmaf")
        self.assertEqual(quality_metric_name(""), "")
        self.assertEqual(quality_metric_name("unknown"), "")
        cmd = build_quality_measure_command(
            "ffmpeg", "/tmp/ref.mkv", "/tmp/dist.mkv",
            metrics=("vmaf",), log_path="/tmp/vmaf.json",
            extra_reference_args=["-ss", "1"],
            extra_distorted_args=["-ss", "1"])
        self.assertIn("libvmaf=log_fmt=json", " ".join(cmd))
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertEqual(cmd.count("-ss"), 2)
        self.assertIn("/tmp/vmaf.json", " ".join(cmd))

    def test_adaptive_crf_helpers(self):
        self.assertEqual(adaptive_crf_bounds("x264"), (0, 51))
        self.assertEqual(adaptive_crf_bounds("x265"), (0, 51))
        self.assertEqual(adaptive_crf_bounds("vp9"), (0, 63))
        self.assertEqual(adaptive_crf_bounds("av1"), (0, 63))
        self.assertEqual(adaptive_crf_bounds("x266"), (0, 63))
        self.assertEqual(adaptive_crf_bounds("mpeg4"), (0, 51))
        self.assertEqual(next_adaptive_crf(0, 51), 25)
        self.assertEqual(next_adaptive_crf(10, 11), 10)
        self.assertEqual(next_adaptive_crf(20, 20), 20)
        self.assertEqual(next_adaptive_crf(30, 20), 30)
        samples = {18: 97.0, 20: 96.0, 22: 94.5, 24: 91.0}
        self.assertEqual(choose_adaptive_crf(samples, 95.0), 20)
        self.assertEqual(choose_adaptive_crf({18: 90.0, 20: 92.0}, 95.0), 20)
        self.assertEqual(choose_adaptive_crf({18: 92.0, 20: 92.0}, 95.0), 18)
        self.assertEqual(choose_adaptive_crf({}, 95.0, "x264"), 25)
        self.assertEqual(choose_adaptive_crf({}, 95.0, "av1"), 31)

    def test_adaptive_crf_probe_command(self):
        cmd = build_adaptive_crf_probe_command(
            "ffmpeg", "/tmp/in.mkv", 23, family="x264", preset="fast",
            sample_duration=4.0, trim_start="2",
            extra_input_args=["-threads", "4"],
            output_path="/tmp/probe.mkv", hwaccel="cuda")
        self.assertIn("-hwaccel", cmd)
        self.assertLess(cmd.index("-hwaccel"), cmd.index("-i"))
        self.assertLess(cmd.index("-ss"), cmd.index("-i"))
        self.assertEqual(cmd[cmd.index("-ss") + 1], "2")
        self.assertEqual(cmd[cmd.index("-t") + 1], "4.0")
        self.assertEqual(cmd[cmd.index("-preset") + 1], "fast")
        self.assertEqual(cmd[cmd.index("-crf") + 1], "23")
        self.assertIn("libx264", cmd)
        self.assertIn("-an", cmd)
        self.assertIn("-sn", cmd)
        self.assertEqual(cmd[-1], "/tmp/probe.mkv")
        vp9 = build_adaptive_crf_probe_command(
            "ffmpeg", "/tmp/in.mkv", 31, family="vp9")
        self.assertIn("libvpx-vp9", vp9)
        self.assertIn("-b:v", vp9)
        self.assertEqual(vp9[vp9.index("-b:v") + 1], "0")
        self.assertNotIn("-preset", vp9)
        self.assertEqual(vp9[-2:], ["null", "-"])
        av1 = build_adaptive_crf_probe_command(
            "ffmpeg", "/tmp/in.mkv", 30, family="av1")
        self.assertIn("libsvtav1", av1)
        self.assertIn("null", av1[-2:])


    def test_quality_command_auto_scales_resized_output(self):
        cmd = build_quality_measure_command(
            "ffmpeg", "src.mkv", "out.mp4", metrics=["vmaf"],
            auto_scale=True)
        joined = " ".join(cmd)
        self.assertIn("scale2ref[d][r]", joined)
        self.assertIn("[r][d]libvmaf", joined)
        plain = build_quality_measure_command(
            "ffmpeg", "src.mkv", "out.mp4", metrics=["ssim"])
        self.assertNotIn("scale2ref", " ".join(plain))

    def test_external_video_y4m_bit_depth_and_strict(self):
        import tempfile
        from autoffmpeg.core import build_external_video_jobs
        with tempfile.TemporaryDirectory() as td:
            source = os.path.join(td, "in.mkv")
            open(source, "wb").close()
            probe = ProbeInfo(has_video=True, duration=1, pix_fmt="yuv420p10le")
            for encoder, expect_pix, expect_strict in (
                    ("x264", "yuv420p", False), ("x265", "yuv420p10le", True)):
                opts = EncodeOptions(
                    inputfile=source, outputfile=os.path.join(td, "o.mkv"),
                    preset={"family": encoder, "xpreset": "fast"},
                    external_video_encoder=encoder,
                    external_video_binary="/bin/true")
                jobs = build_external_video_jobs(opts, probe)
                self.assertTrue(jobs)
                decoder = jobs[0].pipeline[0]
                self.assertEqual(decoder[decoder.index("-pix_fmt") + 1],
                                 expect_pix)
                self.assertEqual("-strict" in decoder, expect_strict)
                if expect_strict:
                    self.assertEqual(decoder[decoder.index("-strict") + 1],
                                     "-1")

if __name__ == "__main__":
    unittest.main()
