# fast-render (parked draft, not installed)

Parked 2026-12-23 at the user's request. One script, no `SKILL.md` yet. `probe`, `finish` and `gate` were run on a real film; `tune` and `run` have never been run.

Measured on one 60 s, 1080x1920, 1,800-frame WebGL film (Core 5 210H, RTX 4050 Laptop):

| Route | Time | Resolution drawn |
|---|---|---|
| Existing pipeline: software WebGL, JPEG per frame, x264 | 914 s (its own log, 2026-12-09; not repeated the same day) | 540x960, upscaled |
| GPU WebGL, encoded inside Chrome (WebCodecs), then `finish` with x264 and audio | 154 s (53 render + 102 finish) | 1080x1920 |

That is about 6 times faster. Quality of the new route against a lossless reference: VMAF 99.3, worst 1% 91.1, on a 90-frame section only.

Lessons:

- Per frame on the GPU, drawing took 23 ms and copying the picture out as JPEG/base64 28 ms. Encoding inside the browser removes the copy.
- Four browsers in parallel were slower than one on a 90-frame test (15.6 s against 11.8 s).
- Chrome writes full-range sRGB with no usable frame rate; `finish` corrects both.
- ffmpeg listed NVENC, but the NVIDIA driver (577) was too old for it (needs 610). With a newer driver, `finish` is the step to speed up.
