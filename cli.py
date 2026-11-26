"""CLI: python -m pipeline.cli {smoke | list | render-example [tên|all] | render-template [tên]}"""
from __future__ import annotations

import argparse
import sys
import functools
from pathlib import Path

from pipeline import config as cfg


def _qualities(arg: str) -> list[str]:
    return ["480p", "720p"] if arg == "both" else [arg]


def cmd_list(_args) -> int:
    from pipeline import examples

    print("Ví dụ:", ", ".join(examples.names()))
    print("Mẫu cảnh: AreaUnderCurve, PythagorasProof, VectorAdd, GraphFunction")
    return 0


def cmd_smoke(args) -> int:
    from pipeline import media
    from pipeline.render import render_scene
    from pipeline.smoke import SmokeScene

    out = Path(args.out) / "smoke"
    for q in _qualities(args.quality):
        res = render_scene(functools.partial(SmokeScene, duration=4.0), q, out / q / "_manim", "smoke")
        frame = media.extract_frame(res.path, 3.8, out / q / "smoke_frame.png")
        print(f"[{q}] {res.path} ({media.probe_duration(res.path):.2f}s, render {res.render_s:.1f}s) | khung hình: {frame}")
    return 0


def cmd_render_template(args) -> int:
    from pipeline.render import render_scene
    from pipeline.scene_lib.templates import TEMPLATES_BY_NAME

    names = sorted(TEMPLATES_BY_NAME) if args.name == "all" else [args.name]
    for name in names:
        if name not in TEMPLATES_BY_NAME:
            print(f"Không có mẫu {name!r}. Có: {', '.join(sorted(TEMPLATES_BY_NAME))}", file=sys.stderr)
            return 2
        for q in _qualities(args.quality):
            res = render_scene(TEMPLATES_BY_NAME[name], q, Path(args.out) / "templates" / name / q, name)
            print(f"[{q}] {name}: {res.path} (render {res.render_s:.1f}s)")
    return 0


def cmd_render_example(args) -> int:
    from pipeline import examples
    from pipeline.render import render_scene
    from pipeline.runner import run_example

    provider = None
    if not args.no_tts:
        from pipeline.tts import EdgeTTSProvider

        provider = EdgeTTSProvider()
    names = examples.names() if args.name == "all" else [args.name]
    all_ok = True
    for name in names:
        spec = examples.get_spec(name)
        report = run_example(spec, examples.load_scene_classes(name), qualities=_qualities(args.quality),
                             out_dir=Path(args.out), provider=provider, render_fn=render_scene,
                             voice=args.voice, reuse_audio=args.reuse_audio)
        all_ok &= report["ok"]
    print("KẾT QUẢ:", "ĐẠT" if all_ok else "CHƯA ĐẠT (xem report.json)")
    return 0 if all_ok else 2


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="python -m pipeline.cli")
    sub = p.add_subparsers(dest="cmd", required=True)

    def common(sp):
        sp.add_argument("--quality", choices=["480p", "720p", "both"], default="480p")
        sp.add_argument("--out", default=str(cfg.OUTPUT_DIR))

    sub.add_parser("list").set_defaults(func=cmd_list)
    common(sub.add_parser("smoke", help="Render cảnh kiểm tra môi trường"))
    sub.choices["smoke"].set_defaults(func=cmd_smoke)
    t = sub.add_parser("render-template", help="Render mẫu cảnh với tham số mặc định")
    t.add_argument("name", nargs="?", default="all")
    common(t)
    t.set_defaults(func=cmd_render_template)
    e = sub.add_parser("render-example", help="Render video mẫu viết tay")
    e.add_argument("name", nargs="?", default="all")
    e.add_argument("--no-tts", action="store_true", help="Không gọi edge-tts: dùng im lặng, độ dài ước lượng")
    e.add_argument("--voice", default=None, help="hoaimy | namminh | tên giọng đầy đủ")
    e.add_argument("--reuse-audio", action="store_true", help="Dùng lại audio đã có trong out/")
    common(e)
    e.set_defaults(func=cmd_render_example)
    return p


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
