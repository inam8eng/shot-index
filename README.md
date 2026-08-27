# shot-index

**One still per shot, from a video you already have.** No dependencies beyond
ffmpeg. Nothing is downloaded, nothing is uploaded, nothing phones home.

```
python shot_index.py lecture.mp4
```

```
lecture.mp4: 3840x2160 @ 30.00 fps, 00h26m51.00s
  that is 48,330 frames. Finding the shots instead ...

  287 shots saved to lecture_shots
  that is 0.59% of the frames, and all of the pictures
  index: lecture_shots/shots_index.csv
```

---

## Why this exists

People who want to study a video closely reach for "extract every frame", and
every frame is the wrong goal.

A 26 minute video at 30fps is about **48,000 frames**. At 4K that is 400 to
500 GB of PNGs. Worse than the disk cost: consecutive frames are **33
milliseconds** apart, so 99% of what you extracted is the previous picture with
the camera nudged. A full dump is not thorough. The redundancy actively buries
the thing you were looking for.

The same video contains a few hundred **shots**. That is the real number of
pictures in it. This gives you those, each named with the moment it came from,
plus a CSV so you can sort, filter and jump back to a timestamp.

---

## Usage

```
python shot_index.py VIDEO [--out DIR] [--sensitivity 0..1]
                          [--format jpg|png] [--quality N]
                          [--width PX] [--max N]
```

| Flag | Does |
|---|---|
| `--sensitivity` | 0 to 1, default `0.30`. **Lower finds more shots.** Drop to `0.15` for slow, static footage; raise to `0.45` for handheld, where everything differs from everything. |
| `--format` | `jpg` (default) for volume, `png` when you are going to pixel-peep text and reflections. |
| `--quality` | ffmpeg `-q:v` for jpg. `2` is best, `31` is worst. Default `2`. |
| `--width` | Resize stills to this width, keeping aspect. Useful for contact sheets. |
| `--max` | Warn if more shots than this are found, so a bad sensitivity does not quietly fill a disk. |

You get:

```
lecture_shots/
  shot_0001_00h00m00.00s.jpg
  shot_0002_00h00m18.42s.jpg
  ...
  shots_index.csv     shot, time_seconds, timecode, file
  README.txt          source resolution, fps, duration, settings used
```

That `README.txt` matters more than it looks. Six months later, a folder of
300 JPEGs with no record of how it was made is close to useless as evidence of
anything.

---

## Honest limits

**Scene detection is a heuristic, and it will miss cuts.** I tested it on a
clip of five flat colours with four hard cuts, and ffmpeg reported three of
them, even with the threshold dropped to `0.01`. Soft cuts, dissolves and cuts
between visually similar shots are the ones it loses. If you are doing work
where a missed shot matters, step through the video yourself as well.

**It will also over-detect.** A fast pan, a camera flash, or a hard lighting
change can score higher than a real cut. Tune with `--sensitivity` and look at
the output before trusting the count.

**The opening shot needs special handling**, because the filter fires on
*changes* and there is nothing before the first frame to differ from. This
script fetches `t=0` separately and puts it first. Most naive "scene detect"
one-liners you will find do not, and silently lose the first shot of every
video.

**It does not identify anything.** There is no model in here. It finds where
the picture changed. The looking is still your job.

**It never downloads.** Point it at a file you already hold, and make sure you
have the right to hold it. Ripping a stream is your problem, not this script's
feature.

---

## If you want more than stills

`shot-index` gives you pictures. What it does not give you is the *words*, or
the two joined together.

For a single searchable document with the extracted frames, their timestamps
and a timestamped transcript alongside them, that is
[VideoDoc](https://videostodoc.com). It runs entirely on your own machine too,
does images-only if the words are not the point, and can black out faces in
the frames if they are going somewhere else. $19 once.

The free browser version is at [videostodoc.com/try](https://videostodoc.com/try/)
if you want to see the output before anything else.

---

## Requirements

`ffmpeg` and `ffprobe` on your PATH, and Python 3.9 or newer. That is all. No
`pip install` step, because there is nothing to install.

## Licence

MIT. Do what you like with it.
