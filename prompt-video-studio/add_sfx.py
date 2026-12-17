#!/usr/bin/env python3
"""Add subtle, generated transition whooshes and impacts to the finished MP4."""

from __future__ import annotations

import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "output"
WORK = ROOT / "work"
WORK.mkdir(parents=True, exist_ok=True)


def run(args: list[str]) -> str:
    p = subprocess.run(args, capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError("FFmpeg failed: " + p.stderr[-1800:])
    return p.stdout.strip()


def duration(path: Path) -> float:
    raw = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path),
    ])
    return float(raw)


def make_effects() -> tuple[Path, Path]:
    whoosh = WORK / "transition_whoosh.wav"
    impact = WORK / "transition_impact.wav"

    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i",
        "anoisesrc=color=pink:sample_rate=44100:duration=0.55",
        "-af",
        "highpass=f=450,lowpass=f=8500,afade=t=in:d=0.07,"
        "afade=t=out:st=0.22:d=0.30,volume=0.38,"
        "aformat=sample_rates=44100:channel_layouts=stereo",
        "-ac", "2", str(whoosh),
    ])

    impact_expr = (
        "0.72*sin(2*PI*68*t)*exp(-t*10)+"
        "0.22*sin(2*PI*132*t)*exp(-t*18)"
    )
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"aevalsrc={impact_expr}:d=0.58:s=44100",
        "-af",
        "lowpass=f=260,afade=t=out:st=0.10:d=0.48,volume=0.62,"
        "aformat=sample_rates=44100:channel_layouts=stereo",
        "-ac", "2", str(impact),
    ])
    return whoosh, impact


def main() -> None:
    final = OUT / "final.mp4"
    if not final.exists():
        raise FileNotFoundError(f"Generated MP4 missing: {final}")

    total = duration(final)
    boundaries = [t for t in (15, 30, 45) if t < total - 0.8]
    if not boundaries:
        print("No scene boundaries; no transition effects needed.")
        return

    whoosh, impact = make_effects()
    bed = WORK / "transition_sfx_bed.wav"
    cmd = [
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"anullsrc=r=44100:cl=stereo:d={total:.3f}",
    ]
    filters = [f"[0:a]atrim=0:{total:.3f},asetpts=PTS-STARTPTS[base]"]
    labels = ["[base]"]
    input_index = 1

    for boundary in boundaries:
        whoosh_start = max(0.0, boundary - 0.22)
        delay = int(whoosh_start * 1000)
        cmd += ["-i", str(whoosh)]
        filters.append(
            f"[{input_index}:a]adelay={delay}|{delay},volume=0.45[fx{input_index}]"
        )
        labels.append(f"[fx{input_index}]")
        input_index += 1

        delay = int(boundary * 1000)
        cmd += ["-i", str(impact)]
        filters.append(
            f"[{input_index}:a]adelay={delay}|{delay},volume=0.42[fx{input_index}]"
        )
        labels.append(f"[fx{input_index}]")
        input_index += 1

    filters.append(
        "".join(labels)
        + f"amix=inputs={len(labels)}:duration=first:normalize=0,"
        "alimiter=limit=0.90[sfx]"
    )
    cmd += [
        "-filter_complex", ";".join(filters), "-map", "[sfx]",
        "-t", f"{total:.3f}", "-c:a", "pcm_s16le", str(bed),
    ]
    run(cmd)

    mixed = WORK / "final_with_sfx.mp4"
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-i", str(final), "-i", str(bed),
        "-filter_complex",
        "[0:a]volume=1.0[main];[1:a]volume=0.60[fx];"
        "[main][fx]amix=inputs=2:duration=first:normalize=0,"
        "alimiter=limit=0.95[a]",
        "-map", "0:v:0", "-map", "[a]",
        "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
        "-movflags", "+faststart", str(mixed),
    ])
    os.replace(mixed, final)
    print(f"Added subtle whoosh + impact transitions at: {boundaries}")
    print(f"Final MP4: {final} ({duration(final):.2f}s)")


if __name__ == "__main__":
    main()
