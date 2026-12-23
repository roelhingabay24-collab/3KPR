"""Render video faster without losing quality: find what works here, split the work, prove the result.

    python fastrender.py probe
        CPU threads, GPUs, and which video encoders really work (each one encodes a test clip)
    python fastrender.py tune --frames N [--sample 120] [--max-workers K] -- <command>
        time 1, 2, 4 ... parallel workers on a sample and name the fastest
    python fastrender.py run --frames N --workers K --out film.mp4 [--audio master.m4a] -- <command>
        render chunks in parallel, resume after a crash, join without re-encoding, check every frame
    python fastrender.py finish raw.h264 --fps 30 --out film.mp4 [--audio master.m4a] [--encoder h264_nvenc]
        turn a browser (WebCodecs) stream into a standard file: fixed frame rate, BT.709 limited range
    python fastrender.py gate reference.mp4 candidate.mp4 [--mean 95] [--low 90]
        same frame count, size, rate and audio, and VMAF at or above the limits: exit 0 PASS, 1 FAIL

<command> renders ONE chunk. Placeholders: {start} first frame, {end} frame after the last, {last} last
frame, {count}, {out} the chunk's file. Remotion example:
    -- npx remotion render src/index.ts Main {out} --frames={start}-{last} --muted
Every chunk needs identical encoder settings and no audio; pass the audio once with --audio.
--align G starts each chunk on a multiple of G (for a scene that refreshes something every G frames).
Needs ffmpeg and ffprobe (gate: built with libvmaf). Standard library only.
"""

import argparse
import hashlib
import json
import math
import os
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ENCODERS = ["h264_nvenc", "hevc_nvenc", "av1_nvenc", "h264_qsv", "hevc_qsv", "h264_amf", "h264_videotoolbox",
            "libx264", "libx265", "libsvtav1"]


QUALITY = {  # visually lossless settings per encoder; prove them on your own film with gate
    "h264_nvenc": "-preset p5 -tune hq -rc vbr -cq 19 -b:v 0 -spatial-aq 1 -bf 3",
    "h264_qsv": "-preset slower -global_quality 19",
    "libx264": "-preset fast -crf 17",
}


class RenderError(Exception):
    pass


def call(cmd, **kw):
    return subprocess.run([str(c) for c in cmd], capture_output=True, text=True, encoding="utf-8", errors="replace",
                          stdin=subprocess.DEVNULL, **kw)


def ff(*args):
    p = call(["ffmpeg", "-hide_banner", "-y", "-v", "error", *args])
    if p.returncode:
        raise RenderError("ffmpeg: " + p.stderr.strip()[:600])  # the first lines name the cause
    return p


def info(path):
    p = call(["ffprobe", "-v", "error", "-count_packets", "-show_entries",
              "stream=codec_type,codec_name,width,height,pix_fmt,r_frame_rate,nb_read_packets,duration", "-of", "json", path])
    if p.returncode:
        raise RenderError(f"cannot read {path}: {p.stderr.strip()[-300:]}")
    streams = json.loads(p.stdout).get("streams", [])
    v = next((s for s in streams if s["codec_type"] == "video"), None)
    if not v:
        raise RenderError(f"no video in {path}")
    return {"frames": int(v.get("nb_read_packets") or 0), "size": (v["width"], v["height"]), "rate": v["r_frame_rate"],
            "codec": v["codec_name"], "pix_fmt": v.get("pix_fmt"), "audio": any(s["codec_type"] == "audio" for s in streams)}


def uneven_steps(path):
    """Frame times that do not advance by one frame: a dropped, doubled or shifted frame at a join."""
    p = call(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "packet=pts_time", "-of", "csv=p=0", path])
    t = sorted(float(x.split(",")[0]) for x in p.stdout.split() if x.split(",")[0] not in ("", "N/A"))
    steps = [b - a for a, b in zip(t, t[1:])]
    usual = sorted(steps)[len(steps) // 2] if steps else 0
    return sum(abs(s - usual) > usual * 0.5 for s in steps)


# ------------------------------------------------------------------- commands
def cmd_probe(a):
    print(f"CPU threads: {os.cpu_count()}")
    if shutil.which("nvidia-smi"):
        print("GPU: " + call(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader"]).stdout.strip())
    listed = ff("-encoders").stdout
    with tempfile.TemporaryDirectory() as tmp:
        clip = Path(tmp) / "clip.mp4"  # drawing the test picture is slow, so do it once, outside the timing
        ff("-f", "lavfi", "-i", "testsrc2=s=1920x1080:r=30:d=4", "-pix_fmt", "yuv420p", "-c:v", "libx264",
           "-preset", "ultrafast", "-crf", "12", clip)
        for e in ENCODERS:
            if f" {e} " not in listed:
                continue
            t = time.time()
            p = call(["ffmpeg", "-y", "-v", "error", "-i", clip, "-c:v", e, Path(tmp) / "t.mp4"])
            print(f"  {e:18} " + (f"works, {120 / (time.time() - t):.0f} fps at 1080p" if p.returncode == 0
                                  else "listed, but fails here: " + p.stderr.strip().split("\n")[0].split("] ")[-1][:120]))
    print("libvmaf: " + ("yes" if " libvmaf " in ff("-filters").stdout else "no (gate cannot run)"))
    return 0


def chunks(first, frames, size, align):
    size = max(align, math.ceil(size / align) * align)
    return [(s, min(first + frames, s + size)) for s in range(first, first + frames, size)]


def render_chunk(command, start, end, out):
    """One chunk: written under a temporary name and accepted only with the exact frame count."""
    part = out.with_name("part-" + out.name)
    values = {"{start}": start, "{end}": end, "{last}": end - 1, "{count}": end - start, "{out}": part.as_posix()}
    cmd = list(command)
    for key, v in values.items():
        cmd = [c.replace(key, str(v)) for c in cmd]
    cmd[0] = shutil.which(cmd[0]) or cmd[0]  # npx is npx.cmd on Windows
    why = ""
    for _ in range(2):  # one retry: a browser or GPU context lost under load
        try:
            p = call(cmd)
        except OSError as e:
            raise RenderError(f"cannot start {cmd[0]}: {e}")
        if p.returncode == 0 and part.exists():
            got = info(part)["frames"]
            if got == end - start:
                os.replace(part, out)
                return
            why = f"{got} frames instead of {end - start}"
        else:
            why = f"exit code {p.returncode}: {(p.stderr or p.stdout).strip()[-500:]}"
    raise RenderError(f"frames {start}-{end - 1}: {why}")


def render_all(command, parts, workers, work):
    todo = [(s, e, work / f"{s:08}-{e:08}.mp4") for s, e in parts]
    fresh = [x for x in todo if not x[2].exists()]
    with ThreadPoolExecutor(max_workers=workers) as ex:
        list(ex.map(lambda x: render_chunk(command, *x), fresh))
    return [x[2] for x in todo], len(todo) - len(fresh)


def need_placeholders(command):
    text = " ".join(command)
    if "{out}" not in text or "{start}" not in text or not any(k in text for k in ("{end}", "{last}", "{count}")):
        raise RenderError("the command needs {out}, {start}, and one of {end}, {last}, {count}")


def cmd_tune(a):
    need_placeholders(a.command)
    sample = min(a.sample, a.frames)
    first = (a.frames - sample) // 2 // a.align * a.align  # the middle: openings are often simpler
    best, w = None, 1
    while w <= a.max_workers:
        with tempfile.TemporaryDirectory(prefix="fastrender-") as tmp:
            t = time.time()
            render_all(a.command, chunks(first, sample, math.ceil(sample / w), a.align), w, Path(tmp))
            sec = time.time() - t
        print(f"  {w:2} workers: {sec:6.1f} s for {sample} frames", flush=True)
        if best and sec > best[1] * 0.95:
            break  # no longer paying for itself
        best = (w, sec)
        w *= 2
    print(f"fastest: --workers {best[0]}  (about {best[1] * a.frames / sample / 60:.1f} min for {a.frames} frames)")
    return 0


def cmd_run(a):
    need_placeholders(a.command)
    a.out.parent.mkdir(parents=True, exist_ok=True)
    size = a.chunk or math.ceil(a.frames / (a.workers * 2))  # two per worker: slow scenes even out
    key = hashlib.sha256(json.dumps([a.command, a.frames, size, a.align, a.tag]).encode()).hexdigest()[:12]
    work = a.out.parent / f".{a.out.stem}.fastrender-{key}"
    work.mkdir(exist_ok=True)
    t = time.time()
    files, reused = render_all(a.command, chunks(0, a.frames, size, a.align), a.workers, work)
    kinds = {json.dumps({k: v for k, v in info(f).items() if k != "frames"}) for f in files}
    if len(kinds) > 1:
        raise RenderError("chunks differ in codec, size or rate and cannot be joined: " + " | ".join(sorted(kinds)))
    listing = work / "list.txt"
    listing.write_text("".join(f"file '{f.name}'\n" for f in files), encoding="utf-8")
    joined = work / ("joined" + a.out.suffix)
    ff("-f", "concat", "-safe", "0", "-i", listing, *(["-i", a.audio, "-map", "0:v", "-map", "1:a"] if a.audio else []),
       "-c", "copy", "-movflags", "+faststart", joined)
    got, bad = info(joined)["frames"], uneven_steps(joined)
    if got != a.frames or bad:
        raise RenderError(f"joined file has {got} of {a.frames} frames and {bad} uneven steps; chunks kept in {work}")
    os.replace(joined, a.out)
    print(f"{a.out}: {got} frames in {time.time() - t:.1f} s, {len(files)} chunks ({reused} reused), {a.workers} workers")
    if not a.keep:
        shutil.rmtree(work)
    return 0


def cmd_finish(a):
    # Browsers encode canvas frames as full-range sRGB and write no usable frame rate; players and
    # upload sites then shift the colours or misread the speed.
    frames = info(a.raw)["frames"]
    a.out.parent.mkdir(parents=True, exist_ok=True)
    part = a.out.with_name("part-" + a.out.name)
    bt709 = "color_primaries=bt709:color_trc=bt709:colorspace=bt709"
    ff("-r", a.fps, "-i", a.raw, *(["-i", a.audio, "-map", "0:v", "-map", "1:a", "-c:a", "copy"] if a.audio else []),
       "-vf", f"setparams={bt709}:range=pc,scale=in_range=pc:out_range=tv,format=yuv420p,setparams={bt709}:range=tv",
       "-c:v", a.encoder, *QUALITY[a.encoder].split(), "-movflags", "+faststart", part)
    got, bad = info(part)["frames"], uneven_steps(part)
    if got != frames or bad:
        raise RenderError(f"finished file has {got} of {frames} frames and {bad} uneven steps")
    os.replace(part, a.out)
    print(f"{a.out}: {frames} frames at {a.fps} fps, BT.709 limited range, {a.encoder}")
    return 0


def cmd_gate(a):
    r, c = info(a.reference), info(a.candidate)
    faults = [f"{k}: {r[k]} -> {c[k]}" for k in ("frames", "size", "rate", "audio") if r[k] != c[k]]
    if faults:
        print("FAIL " + "; ".join(faults))
        return 1
    with tempfile.TemporaryDirectory() as tmp:
        p = call(["ffmpeg", "-hide_banner", "-v", "error", "-i", a.candidate.resolve(), "-i", a.reference.resolve(), "-lavfi",
                  f"[0:v]setpts=N/30/TB[c];[1:v]setpts=N/30/TB[r];[c][r]libvmaf=log_fmt=json:log_path=v.json:n_threads={os.cpu_count()}",
                  "-f", "null", "-"], cwd=tmp)
        if p.returncode:
            raise RenderError("VMAF did not run: " + p.stderr.strip()[-400:])
        scores = [f["metrics"]["vmaf"] for f in json.loads((Path(tmp) / "v.json").read_text())["frames"]]
    order = sorted(range(len(scores)), key=scores.__getitem__)
    mean, low = sum(scores) / len(scores), scores[order[len(scores) // 100]]
    ok = mean >= a.mean and low >= a.low
    print(f"{'PASS' if ok else 'FAIL'} VMAF mean {mean:.1f} (limit {a.mean}), worst 1% {low:.1f} (limit {a.low}), "
          f"{r['frames']} frames; lowest frames: {', '.join(f'{i} ({scores[i]:.0f})' for i in order[:5])}")
    return 0 if ok else 1


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("probe")
    for name in ("tune", "run"):
        s = sub.add_parser(name)
        s.add_argument("--frames", type=int, required=True)
        s.add_argument("--align", type=int, default=1)
        if name == "tune":
            s.add_argument("--sample", type=int, default=120)
            s.add_argument("--max-workers", type=int, default=os.cpu_count() or 4)
        else:
            s.add_argument("--workers", type=int, required=True)
            s.add_argument("--chunk", type=int, help="frames per chunk (default: two chunks per worker)")
            s.add_argument("--out", type=Path, required=True)
            s.add_argument("--audio", type=Path)
            s.add_argument("--tag", default="", help="change it when the scene changed, so old chunks are not reused")
            s.add_argument("--keep", action="store_true", help="keep the chunks after success")
    s = sub.add_parser("finish")
    s.add_argument("raw", type=Path)
    s.add_argument("--fps", required=True)
    s.add_argument("--out", type=Path, required=True)
    s.add_argument("--audio", type=Path)
    s.add_argument("--encoder", choices=list(QUALITY), default="libx264")
    s = sub.add_parser("gate")
    s.add_argument("reference", type=Path)
    s.add_argument("candidate", type=Path)
    s.add_argument("--mean", type=float, default=95)
    s.add_argument("--low", type=float, default=90)
    argv = list(sys.argv[1:] if argv is None else argv)
    command = argv[argv.index("--") + 1:] if "--" in argv else []
    a = ap.parse_args(argv[:argv.index("--")] if "--" in argv else argv)
    a.command = command
    if a.cmd in ("tune", "run") and (a.frames < 1 or a.align < 1 or getattr(a, "workers", 1) < 1):
        ap.error("--frames, --align and --workers must be at least 1")
    for tool in ("ffmpeg", "ffprobe"):
        if not shutil.which(tool):
            print(f"error: {tool} not found on PATH", file=sys.stderr)
            return 2
    try:
        return {"probe": cmd_probe, "tune": cmd_tune, "run": cmd_run, "finish": cmd_finish, "gate": cmd_gate}[a.cmd](a)
    except RenderError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
