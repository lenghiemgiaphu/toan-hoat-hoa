"""Điều phối render một video mẫu: TTS -> render từng cảnh -> ghép tiếng -> nối cảnh -> báo cáo.
Thuần Python: hàm render được tiêm vào (render_fn) nên test được mà không cần Manim."""
from __future__ import annotations

import functools
import json
from pathlib import Path
from typing import Callable, Optional, Sequence

from pipeline import config as cfg
from pipeline import media
from pipeline.examples.scripts import ExampleSpec
from pipeline.tts import TTSProvider, estimate_duration_s, normalize_for_tts


def prepare_audio(spec: ExampleSpec, audio_dir: Path, *, provider: Optional[TTSProvider],
                  voice: Optional[str], reuse: bool = False, log: Callable[[str], None] = print) -> list[dict]:
    """Tạo audio từng cảnh. provider=None nghĩa là --no-tts: dùng im lặng với độ dài ƯỚC LƯỢNG."""
    audio_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for i, sc in enumerate(spec.scenes, 1):
        text = normalize_for_tts(sc.narration)
        suffix = ".mp3" if provider else ".wav"
        path = audio_dir / f"scene{i}{suffix}"
        if reuse and path.exists():
            dur = media.probe_duration(path)
        elif provider:
            dur = provider.synthesize(text, path, voice or spec.voice)
        else:
            dur = estimate_duration_s(text, voice or spec.voice)
            media.make_silence(dur, path)
            dur = media.probe_duration(path)
        log(f"  audio cảnh {i}: {dur:.2f}s ({'TTS' if provider else 'im lặng, ước lượng'})")
        out.append({"path": path, "audio_s": dur, "text": text})
    return out


def run_example(spec: ExampleSpec, scene_classes: Sequence[type], *, qualities: Sequence[str],
                out_dir: Path, provider: Optional[TTSProvider], render_fn: Callable,
                voice: Optional[str] = None, reuse_audio: bool = False,
                log: Callable[[str], None] = print) -> dict:
    out_dir = Path(out_dir) / spec.name
    log(f"== {spec.name}: {len(spec.scenes)} cảnh ==")
    audios = prepare_audio(spec, out_dir / "audio", provider=provider, voice=voice,
                           reuse=reuse_audio, log=log)
    report: dict = {"example": spec.name, "tts": "edge-tts" if provider else "silence-estimate",
                    "qualities": {}, "ok": True}
    for q in qualities:
        qdir = out_dir / q
        scenes_rep, av_paths = [], []
        for i, (cls, au) in enumerate(zip(scene_classes, audios), 1):
            factory = functools.partial(cls, duration=au["audio_s"])
            res = render_fn(factory, q, qdir / "_manim", f"scene{i}")
            sc = getattr(res, "scene", None)
            video_s = media.probe_duration(res.path)
            av = media.mux_scene(res.path, au["path"], qdir / f"scene{i}_av.mp4")
            av_paths.append(av)
            diff = abs(video_s - au["audio_s"])
            ok = diff <= cfg.SYNC_TOLERANCE_S
            report["ok"] &= ok
            scenes_rep.append({"scene": i, "audio_s": round(au["audio_s"], 3), "video_s": round(video_s, 3),
                               "sync_diff_s": round(diff, 3), "sync_ok": ok,
                               "render_s": round(res.render_s, 2),
                               "drift": [[lbl, round(d, 2)] for lbl, d in getattr(sc, "drift", [])],
                               "bounds_violations": len(getattr(sc, "bounds_violations", []))})
            log(f"  [{q}] cảnh {i}: render {res.render_s:.1f}s | video {video_s:.2f}s | "
                f"audio {au['audio_s']:.2f}s | lệch {diff:.2f}s {'OK' if ok else 'QUÁ DUNG SAI'}")
        final = media.concat_scenes(av_paths, qdir / "final.mp4")
        total = media.probe_duration(final)
        in_range = cfg.VIDEO_MIN_S <= total <= cfg.VIDEO_MAX_S  # ADR-007/027: 45-60 s
        report["ok"] &= in_range
        frame = media.extract_frame(final, min(1.5, total / 2), qdir / "frame_title.png")
        report["qualities"][q] = {
            "final": str(final), "frame": str(frame), "total_s": round(total, 3),
            "total_in_range": in_range, "range_s": [cfg.VIDEO_MIN_S, cfg.VIDEO_MAX_S], "total_render_s": round(sum(s["render_s"] for s in scenes_rep), 2),
            "scenes": scenes_rep,
        }
        log(f"  [{q}] tổng {total:.1f}s ({'trong' if in_range else 'NGOÀI'} {cfg.VIDEO_MIN_S:g}-{cfg.VIDEO_MAX_S:g}s) -> {final}")
    (out_dir / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    return report
