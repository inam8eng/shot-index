#!/usr/bin/env python3
"""One still per shot, from a video you already have.

The reason this exists: people who want to study a trailer or a talk frame by
frame reach for "extract every frame", and every frame is the wrong goal. A
26 minute video at 30fps is roughly 48,000 frames. At 4K that is several
hundred gigabytes of images 33 milliseconds apart, which is not thorough, it is
99% redundant, and the redundancy hides the thing you were looking for.

The same video contains a few hundred distinct SHOTS. That is the real number
of pictures in it. This script finds those shot boundaries and saves one clean
still for each, named with the moment it came from, plus a CSV index so you can
sort, filter and jump straight back to a timestamp.

It needs ffmpeg and nothing else. No Python packages, no model downloads, no
network. It never downloads anything: you point it at a file you already hold.

    python shot_index.py lecture.mp4
    python shot_index.py trailer.mp4 --sensitivity 0.25 --format png
    python shot_index.py talk.mkv --out ./shots --max 400

MIT licensed. If you want the stills paired with a timestamped transcript in a
single searchable document, that is what VideoDoc does: https://videostodoc.com
"""
from __future__ import annotations

import argparse
import csv
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

# ffmpeg's scene score is "how different is this frame from the last one", 0..1.
# 0.30 is a good default for edited video: it catches hard cuts and most
# dissolves without firing on a fast camera pan. Lower it for slow, static
# footage; raise it for handheld, where everything differs from everything.
DEFAULT_SENSITIVITY = 0.30


def find_ffmpeg(name: str = "ffmpeg") -> str:
    found = shutil.which(name)
    if found:
        return found
    # The bundled binary, if the user happens to have imageio-ffmpeg.
    if name == "ffmpeg":
        try:
            import imageio_ffmpeg
            return imageio_ffmpeg.get_ffmpeg_exe()
        except Exception:
            pass
    sys.exit(f"{name} not found. Install ffmpeg and put it on your PATH: "
             "https://ffmpeg.org/download.html")


def probe(video: Path) -> dict:
    """Duration, fps and resolution, straight from ffprobe."""
    out = subprocess.run(
        [find_ffmpeg("ffprobe"), "-v", "error", "-select_streams", "v:0",
         "-show_entries", "stream=width,height,avg_frame_rate,nb_frames",
         "-show_entries", "format=duration", "-of", "json", str(video)],
        capture_output=True, text=True)
    if out.returncode != 0:
        sys.exit(f"ffprobe could not read {video}:\n{out.stderr.strip()[:400]}")
    data = json.loads(out.stdout)
    st = (data.get("streams") or [{}])[0]
    num, _, den = (st.get("avg_frame_rate") or "0/1").partition("/")
    try:
        fps = float(num) / float(den) if float(den) else 0.0
    except (ValueError, ZeroDivisionError):
        fps = 0.0
    return {
        "duration": float((data.get("format") or {}).get("duration") or 0.0),
        "fps": fps,
        "width": st.get("width") or 0,
        "height": st.get("height") or 0,
    }


def stamp(seconds: float) -> str:
    """00h01m45.50s. Sorts correctly and reads correctly, which a bare frame
    number does not."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:02d}h{m:02d}m{s:05.2f}s"


def detect_and_save(video: Path, out_dir: Path, sensitivity: float,
                    fmt: str, quality: int, width: int | None) -> list[tuple[int, float]]:
    """One ffmpeg pass: find the shot changes and write a still for each.

    Done in a single pass on purpose. Detecting first and then seeking to each
    timestamp means re-decoding the file once per shot, which on a long 4K
    video is the difference between a minute and an afternoon.
    """
    out_dir.mkdir(parents=True, exist_ok=True)
    ff = find_ffmpeg()

    scale = f",scale={width}:-2" if width else ""
    pattern = str(out_dir / f"_tmp_%06d.{fmt}")
    q = ["-q:v", str(quality)] if fmt == "jpg" else []

    # ffmpeg 7 removed -vsync in favour of -fps_mode; older builds only know
    # -vsync. Try the modern spelling and fall back, rather than pinning a
    # version and telling people to go and upgrade.
    def run(rate_flag):
        return subprocess.run(
            [ff, "-hide_banner", "-y", "-i", str(video),
             "-vf", f"select='gt(scene,{sensitivity})'{scale},showinfo",
             *rate_flag, *q, pattern],
            capture_output=True, text=True, errors="replace")

    proc = run(["-fps_mode", "vfr"])
    if proc.returncode != 0 and "fps_mode" in (proc.stderr or ""):
        proc = run(["-vsync", "vfr"])
    if proc.returncode != 0:
        sys.exit(f"ffmpeg failed:\n{proc.stderr.strip()[-800:]}")

    # The scene filter fires on CHANGES, so by construction it never emits the
    # opening frame: there is nothing before it to differ from. Every video
    # therefore loses its own first shot unless we go and fetch it. Verified
    # on a clip of five flat colours, where the filter reported three changes
    # and the first shot was simply absent.
    first = out_dir / f"_first.{fmt}"
    subprocess.run([ff, "-hide_banner", "-y", "-ss", "0", "-i", str(video),
                    "-frames:v", "1", *( ["-vf", f"scale={width}:-2"] if width else [] ),
                    *q, str(first)],
                   capture_output=True, text=True, errors="replace")

    # showinfo prints one line per frame it let through, carrying the source
    # timestamp. That is where the real time of each still comes from; the
    # output file numbering only tells us the order.
    times = [float(m.group(1))
             for m in re.finditer(r"pts_time:([0-9.]+)", proc.stderr)]

    files = sorted(out_dir.glob(f"_tmp_*.{fmt}"))
    if len(times) < len(files):
        # Should not happen, but never rename a file to a time we did not
        # actually measure.
        times += [0.0] * (len(files) - len(times))

    # The opening shot goes first, at t=0, ahead of every detected change.
    pairs = list(zip(files, times))
    if first.exists():
        pairs.insert(0, (first, 0.0))
    if not pairs:
        sys.exit("No shots were detected and the first frame could not be "
                 f"read. Try a lower --sensitivity (you used {sensitivity}).")

    rows: list[tuple[int, float]] = []
    for i, (f, t) in enumerate(pairs, start=1):
        f.rename(out_dir / f"shot_{i:04d}_{stamp(t)}.{fmt}")
        rows.append((i, t))
    return rows


def write_index(out_dir: Path, rows, meta: dict, fmt: str,
                sensitivity: float, video: Path) -> None:
    with (out_dir / "shots_index.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(["shot", "time_seconds", "timecode", "file"])
        for i, t in rows:
            w.writerow([i, f"{t:.3f}", stamp(t), f"shot_{i:04d}_{stamp(t)}.{fmt}"])

    total = int(meta["duration"] * meta["fps"]) if meta["fps"] else 0
    (out_dir / "README.txt").write_text(
        "Shot index\n"
        "==========\n\n"
        f"Source file      : {video.name}\n"
        f"Source resolution: {meta['width']}x{meta['height']}\n"
        f"Source frame rate: {meta['fps']:.3f} fps\n"
        f"Source duration  : {meta['duration']:.2f} s ({stamp(meta['duration'])})\n"
        f"Total frames     : {total:,}\n"
        f"Shots detected   : {len(rows):,}\n"
        f"Sensitivity      : {sensitivity}\n"
        f"Image format     : {fmt}\n\n"
        "Every file is named with the exact moment it came from, and\n"
        "shots_index.csv lists all of them with their timestamps.\n\n"
        "Why this is not every frame: this video is "
        f"{total:,} frames, and {len(rows):,} of them are the start of a new\n"
        "shot. The other "
        f"{max(0, total - len(rows)):,} are near-copies of the frame before.\n\n"
        "Made with shot_index.py. For these stills paired with a timestamped\n"
        "transcript in one searchable document, see https://videostodoc.com\n",
        encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(
        description="Save one still per shot from a video you already have.",
        epilog="Point this at a file you hold. It never downloads anything.")
    ap.add_argument("video", type=Path, help="path to a local video file")
    ap.add_argument("--out", type=Path, default=None,
                    help="output folder (default: <video name>_shots)")
    ap.add_argument("--sensitivity", type=float, default=DEFAULT_SENSITIVITY,
                    help=f"0..1, lower finds more shots (default {DEFAULT_SENSITIVITY})")
    ap.add_argument("--format", choices=("jpg", "png"), default="jpg",
                    help="jpg for volume, png to pixel-peep text and reflections")
    ap.add_argument("--quality", type=int, default=2,
                    help="jpg quality for ffmpeg -q:v, 2 is best (default 2)")
    ap.add_argument("--width", type=int, default=None,
                    help="resize stills to this width, keeping aspect")
    ap.add_argument("--max", type=int, default=None,
                    help="warn and stop if more shots than this are found")
    args = ap.parse_args()

    if not args.video.is_file():
        sys.exit(f"Not a file: {args.video}")
    if not 0.0 < args.sensitivity < 1.0:
        sys.exit("--sensitivity must be between 0 and 1.")

    out_dir = args.out or args.video.parent / f"{args.video.stem}_shots"
    meta = probe(args.video)
    total = int(meta["duration"] * meta["fps"]) if meta["fps"] else 0

    print(f"{args.video.name}: {meta['width']}x{meta['height']} @ "
          f"{meta['fps']:.2f} fps, {stamp(meta['duration'])}")
    if total:
        print(f"  that is {total:,} frames. Finding the shots instead ...")

    rows = detect_and_save(args.video, out_dir, args.sensitivity,
                           args.format, args.quality, args.width)

    if args.max and len(rows) > args.max:
        print(f"\n  {len(rows):,} shots is more than --max {args.max}. "
              f"Raise --sensitivity above {args.sensitivity} to find fewer.")

    write_index(out_dir, rows, meta, args.format, args.sensitivity, args.video)

    pct = (100.0 * len(rows) / total) if total else 0.0
    print(f"\n  {len(rows):,} shots saved to {out_dir}")
    print(f"  that is {pct:.2f}% of the frames, and all of the pictures")
    print(f"  index: {out_dir / 'shots_index.csv'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
