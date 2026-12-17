#!/usr/bin/env python3
"""Prompt Video Studio: prompt -> 3D animated clips -> voice -> captions -> MP4.
Separate from the existing MovieAutoPublisher Motivator/Stickman pipeline.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import edge_tts
import fal_client
import requests
from google import genai

ROOT = Path(__file__).resolve().parent
OUT_DIR = ROOT / "output"
WORK_DIR = ROOT / "work"
OUT_DIR.mkdir(parents=True, exist_ok=True)
WORK_DIR.mkdir(parents=True, exist_ok=True)

PROMPT = os.environ.get("VIDEO_PROMPT", "").strip()
TOTAL_SECONDS = int(os.environ.get("VIDEO_DURATION", "50"))
VOICE_LANGUAGE = os.environ.get("VOICE_LANGUAGE", "hi").lower()
GEMINI_MODEL = os.environ.get("GEMINI_MODEL", "gemini-3.8-flash")
VIDEO_MODEL = "fal-ai/kling-video/v3/standard/text-to-video"
WIDTH, HEIGHT, FPS = 720, 1280, 30

VOICE_MAP = {
    "hi": "hi-IN-MadhurNeural",
    "en": "en-US-AndrewMultilingualNeural",
}

GLOBAL_STYLE = (
    "Vertical 9:16 short-form video, polished high-end stylized 3D CGI animation, "
    "anime-inspired game cinematic look, expressive slightly exaggerated cartoon faces, "
    "large readable eyes, detailed 3D hair and clothing, cinematic lighting, rich but controlled colors, "
    "deep contrast, volumetric light, clean detailed environments, smooth natural character motion, "
    "dynamic camera moves, fast visual storytelling, dramatic close-ups and wide action shots, "
    "professional animated YouTube Shorts production. "
    "No text, no subtitles, no logos, no watermarks, no UI text generated inside the footage."
)

NEGATIVE_PROMPT = (
    "photorealistic live action, flat 2D drawing, low-poly, blurry, flicker, jitter, "
    "deformed face, extra fingers, broken anatomy, duplicate character, random costume changes, "
    "unreadable text, subtitles, logo, watermark, frame border"
)


def run(cmd: list[str]) -> str:
    result = subprocess.run(cmd, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(
            "Command failed: " + " ".join(cmd[:5]) + "\n" + result.stderr[-2500:]
        )
    return result.stdout.strip()


def media_duration(path: Path) -> float:
    value = run([
        "ffprobe", "-v", "error", "-show_entries", "format=duration",
        "-of", "default=noprint_wrappers=1:nokey=1", str(path)
    ])
    return float(value)


def split_duration(total: int) -> list[int]:
    if total not in (30, 45, 50, 60):
        raise ValueError("Duration sirf 30, 45, 50 ya 60 seconds ho sakti hai.")
    chunks: list[int] = []
    remaining = total
    while remaining > 15:
        chunks.append(15)
        remaining -= 15
    if remaining:
        chunks.append(remaining)
    return chunks


def shot_durations(clip_duration: int) -> list[int]:
    if clip_duration >= 12:
        count = 3
    elif clip_duration >= 8:
        count = 2
    else:
        count = 1
    base, extra = divmod(clip_duration, count)
    return [base + (1 if i < extra else 0) for i in range(count)]


def make_plan(prompt: str, clip_lengths: list[int]) -> dict[str, Any]:
    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError("GitHub Secret GEMINI_API_KEY missing hai.")

    layout = [
        {"clip": index, "duration_seconds": length, "shot_durations": shot_durations(length)}
        for index, length in enumerate(clip_lengths, start=1)
    ]
    language_name = (
        "natural spoken Hindi (Devanagari script)"
        if VOICE_LANGUAGE == "hi"
        else "natural conversational English"
    )
    instruction = f"""
You are an expert short-form 3D animation director and voice-over scriptwriter.
Create a complete, original, engaging vertical animated short from the user's idea.

USER IDEA:
{prompt}

OUTPUT VOICE LANGUAGE: {language_name}
TOTAL VIDEO LENGTH: {sum(clip_lengths)} seconds.
CLIP/SHOT LAYOUT (match this exactly):
{json.dumps(layout, ensure_ascii=False)}

VISUAL DIRECTION:
- Use the same original main character in every shot. Define a precise character_bible: age range, face, hair, clothes, body type, signature accessory and colors. Repeat the identity in every shot prompt.
- Look: premium stylized 3D CGI cartoon/anime-inspired game cinematic, expressive face and eyes, detailed environments, cinematic lighting, dynamic camera movement, close-ups, wide shots and physical action.
- Match the uploaded sample's general editing language: rapid visual beats, dramatic close-ups, original glowing-eye / energy effects only where relevant, game-style HUD labels at the top and a clear lower caption area.
- Do not copy the sample's exact characters, franchise symbols, named powers, dialogue or scenes. Create original characters and original visual motifs.
- Every shot must describe a moving animated scene, not a still image. Explain subject action, environment, camera movement and lighting.
- No generated words, captions, labels, logos or watermarks inside the video. These will be overlaid afterwards.
- Do not use existing copyrighted anime characters or exact character designs.

VOICE-OVER:
- Write a compelling voice-over in {language_name}; no scene directions in narration.
- Strong hook in the first 2 seconds, curiosity build-up, short punchy sentences, satisfying ending.
- Aim for a natural speaking pace of about 2.0 to 2.3 words per second for the full duration.
- The narration must describe the same story shown in the visuals and fit the total duration.

Return ONLY valid JSON with exactly these top-level keys:
{{
  "title": "short title",
  "character_bible": "stable main-character appearance description",
  "narration": "complete spoken narration, no stage directions",
  "clips": [
    {{
      "hud_text": "short 2-5 word top label",
      "shots": [
        {{"visual_prompt": "detailed visual prompt for this moving shot"}}
      ]
    }}
  ]
}}
There must be exactly {len(clip_lengths)} clip objects. Each clip must have exactly the number of shots specified in the layout. Do not add or remove clips or shots.
"""

    client = genai.Client(api_key=api_key)
    response = client.models.generate_content(
        model=GEMINI_MODEL,
        contents=instruction,
        config={
            "temperature": 0.75,
            "response_mime_type": "application/json",
            "max_output_tokens": 10000,
        },
    )
    raw = (response.text or "").strip()
    try:
        plan = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Gemini ka JSON parse nahi hua: {exc}") from exc

    if not isinstance(plan, dict):
        raise RuntimeError("Gemini ne galat plan format diya.")
    plan.setdefault("title", prompt[:60])
    plan.setdefault(
        "character_bible",
        "Original young adult 3D animated hero with dark swept hair and a charcoal jacket with a small red accent."
    )
    plan.setdefault("narration", prompt)
    clips = plan.get("clips")
    if not isinstance(clips, list) or len(clips) != len(clip_lengths):
        raise RuntimeError("AI ne required number of video clips nahi banaye. Workflow dobara run karo.")

    for index, (clip, clip_length) in enumerate(zip(clips, clip_lengths)):
        expected_shots = len(shot_durations(clip_length))
        if not isinstance(clip, dict):
            raise RuntimeError(f"Clip {index + 1} ka format galat hai.")
        shots = clip.get("shots")
        if not isinstance(shots, list) or len(shots) != expected_shots:
            raise RuntimeError(f"Clip {index + 1} me {expected_shots} shots required hain.")
        clip["hud_text"] = str(clip.get("hud_text", "ACTION MODE"))[:45]
        for shot in shots:
            if not isinstance(shot, dict) or not str(shot.get("visual_prompt", "")).strip():
                raise RuntimeError("Ek ya zyada visual prompts missing hain.")

    return plan


def make_fal_prompt(character_bible: str, visual_prompt: str, shot_number: int) -> str:
    return (
        f"{GLOBAL_STYLE} MAIN CHARACTER — maintain this exact same original character identity, "
        f"face, hairstyle, outfit, body proportions and signature details: {character_bible}. "
        f"SHOT {shot_number}: {visual_prompt}. "
        "Continuous natural body motion, expressive eyes and believable physics. "
        "Keep the top 15 percent and lower 25 percent visually uncluttered for graphic overlays. "
        "Never render text, letters, subtitles, logos or watermarks."
    )


def generate_clip(
    clip_index: int,
    clip: dict[str, Any],
    clip_length: int,
    character_bible: str,
) -> Path:
    fal_key = os.environ.get("FAL_KEY", "").strip()
    if not fal_key:
        raise RuntimeError("GitHub Secret FAL_KEY missing hai. fal.ai API key add karo.")
    os.environ["FAL_KEY"] = fal_key

    shot_lengths = shot_durations(clip_length)
    multi_prompt = [
        {
            "prompt": make_fal_prompt(character_bible, str(shot["visual_prompt"]), shot_index),
            "duration": str(seconds),
        }
        for shot_index, (shot, seconds) in enumerate(
            zip(clip["shots"], shot_lengths), start=1
        )
    ]
    print(f"\n[video] Clip {clip_index + 1}: {clip_length}s, {len(multi_prompt)} shots")

    def queue_log(update: Any) -> None:
        for item in getattr(update, "logs", None) or []:
            message = item.get("message") if isinstance(item, dict) else str(item)
            if message:
                print("[fal]", message)

    result = fal_client.subscribe(
        VIDEO_MODEL,
        arguments={
            "multi_prompt": multi_prompt,
            "shot_type": "customize",
            "aspect_ratio": "9:16",
            "generate_audio": False,
            "negative_prompt": NEGATIVE_PROMPT,
            "enable_safety_checker": True,
        },
        with_logs=True,
        on_queue_update=queue_log,
    )

    video_url = ((result or {}).get("video") or {}).get("url")
    if not video_url:
        raise RuntimeError(f"Clip {clip_index + 1}: fal.ai ne video URL return nahi kiya.")

    raw_path = WORK_DIR / f"clip_{clip_index + 1:02d}_raw.mp4"
    response = requests.get(video_url, timeout=(30, 1200), stream=True)
    response.raise_for_status()
    with raw_path.open("wb") as output:
        for chunk in response.iter_content(chunk_size=1024 * 1024):
            if chunk:
                output.write(chunk)

    normalized = WORK_DIR / f"clip_{clip_index + 1:02d}.mp4"
    run([
        "ffmpeg", "-y", "-i", str(raw_path), "-an",
        "-vf", f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase,crop={WIDTH}:{HEIGHT},fps={FPS},setsar=1",
        "-t", str(clip_length), "-c:v", "libx264", "-preset", "veryfast",
        "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS),
        "-movflags", "+faststart", str(normalized),
    ])

    actual = media_duration(normalized)
    if actual < clip_length - 0.15:
        padded = WORK_DIR / f"clip_{clip_index + 1:02d}_padded.mp4"
        missing = max(0.0, clip_length - actual)
        run([
            "ffmpeg", "-y", "-i", str(normalized),
            "-vf", f"tpad=stop_mode=clone:stop_duration={missing:.3f}",
            "-t", str(clip_length), "-an", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-pix_fmt", "yuv420p", "-r", str(FPS), str(padded),
        ])
        normalized = padded
    return normalized


async def make_voice(narration: str, output_path: Path) -> list[dict[str, Any]]:
    voice = VOICE_MAP.get(VOICE_LANGUAGE, VOICE_MAP["hi"])
    narration = re.sub(r"\s+", " ", narration).strip()
    if not narration:
        raise RuntimeError("Voice-over narration blank hai.")

    communicator = edge_tts.Communicate(
        narration,
        voice=voice,
        rate="+0%",
        pitch="-5Hz" if VOICE_LANGUAGE == "hi" else "-2Hz",
        volume="+0%",
    )
    boundaries: list[dict[str, Any]] = []
    with output_path.open("wb") as audio_file:
        async for message in communicator.stream():
            if message.get("type") == "audio":
                audio_file.write(message["data"])
            elif message.get("type") == "WordBoundary":
                start = float(message.get("offset", 0)) / 10_000_000
                length = float(message.get("duration", 0)) / 10_000_000
                word = str(message.get("text", "")).strip()
                if word:
                    boundaries.append({
                        "start": start,
                        "end": start + max(length, 0.04),
                        "text": word,
                    })

    if not output_path.exists() or output_path.stat().st_size < 1000:
        raise RuntimeError("AI voice file generate nahi hui.")
    if not boundaries:
        boundaries = estimate_word_boundaries(narration, media_duration(output_path))
    return boundaries


def estimate_word_boundaries(text: str, total: float) -> list[dict[str, Any]]:
    words = text.split()
    if not words:
        return []
    weights = [max(1, len(word)) for word in words]
    weight_sum = sum(weights)
    cursor = 0.0
    output = []
    for word, weight in zip(words, weights):
        word_duration = total * weight / weight_sum
        output.append({
            "start": cursor,
            "end": cursor + word_duration,
            "text": word,
        })
        cursor += word_duration
    return output


def ass_time(seconds: float) -> str:
    seconds = max(0.0, seconds)
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    whole = int(seconds % 60)
    centiseconds = int((seconds - int(seconds)) * 100)
    return f"{hours}:{minutes:02d}:{whole:02d}.{centiseconds:02d}"


def ass_escape(text: str) -> str:
    return text.replace("\\", "\\\\").replace("{", "\\{").replace("}", "\\}")


def group_words(
    words: list[dict[str, Any]],
    max_words: int = 4,
    max_chars: int = 26,
) -> list[list[dict[str, Any]]]:
    groups: list[list[dict[str, Any]]] = []
    current: list[dict[str, Any]] = []
    current_chars = 0
    for word in words:
        token = str(word["text"])
        if current and (
            len(current) >= max_words or current_chars + len(token) + 1 > max_chars
        ):
            groups.append(current)
            current = []
            current_chars = 0
        current.append(word)
        current_chars += len(token) + 1
    if current:
        groups.append(current)
    return groups


def build_ass(
    boundaries: list[dict[str, Any]],
    clips: list[dict[str, Any]],
    clip_lengths: list[int],
    output_path: Path,
) -> None:
    header = """[Script Info]
ScriptType: v4.00+
WrapStyle: 2
ScaledBorderAndShadow: yes
PlayResX: 720
PlayResY: 1280

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Caption,Noto Sans Devanagari,58,&H0000D7FF,&H00FFFFFF,&H00000000,&H64000000,-1,0,0,0,100,100,0,0,1,4,2,2,42,42,245,1
Style: HUD,Noto Sans Devanagari,27,&H00FFFFFF,&H00FFFFFF,&H00000000,&HCC2020D8,-1,0,0,0,100,100,0,0,3,1,0,8,28,28,110,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    lines = [header]

    for group in group_words(boundaries):
        start = float(group[0]["start"])
        end = float(group[-1]["end"]) + 0.10
        pieces = []
        for item in group:
            length = max(0.05, float(item["end"]) - float(item["start"]))
            centiseconds = max(1, int(round(length * 100)))
            pieces.append(f"{{\\kf{centiseconds}}}{ass_escape(str(item['text']))}")
        text = " ".join(pieces)
        lines.append(
            f"Dialogue: 0,{ass_time(start)},{ass_time(end)},Caption,,0,0,0,,{{\\an2}}{text}\n"
        )

    cursor = 0.0
    for clip, length in zip(clips, clip_lengths):
        hud = ass_escape(str(clip.get("hud_text", "ACTION MODE"))[:45])
        lines.append(
            f"Dialogue: 1,{ass_time(cursor)},{ass_time(cursor + min(2.3, length))},HUD,,0,0,0,,{{\\an8}}{hud}\n"
        )
        cursor += length

    output_path.write_text("".join(lines), encoding="utf-8")


def create_music(path: Path, duration: float) -> None:
    seconds = max(1.0, duration + 1.0)
    left = (
        "(0.12*sin(2*PI*55*t)+0.07*sin(2*PI*82.41*t)+"
        "0.04*sin(2*PI*110*t)+0.025*sin(2*PI*164.81*t))*"
        "(0.72+0.28*sin(2*PI*0.045*t))"
    )
    right = (
        "(0.12*sin(2*PI*55.2*t)+0.07*sin(2*PI*82.7*t)+"
        "0.04*sin(2*PI*110.4*t)+0.025*sin(2*PI*165.2*t))*"
        "(0.72+0.28*sin(2*PI*0.043*t+0.8))"
    )
    run([
        "ffmpeg", "-y", "-hide_banner", "-loglevel", "error",
        "-f", "lavfi", "-i", f"aevalsrc='{left}|{right}':d={seconds:.2f}:s=44100",
        "-af", "lowpass=f=1400,aecho=0.8:0.65:380|720:0.12|0.08,volume=0.38",
        "-c:a", "pcm_s16le", str(path),
    ])


def mix_and_render(
    video_path: Path,
    voice_path: Path,
    music_path: Path,
    ass_path: Path,
    final_path: Path,
    duration: int,
) -> None:
    escaped_ass = (
        str(ass_path.resolve())
        .replace("\\", "/")
        .replace(":", "\\:")
        .replace("'", "\\'")
    )
    subtitle_filter = (
        f"subtitles='{escaped_ass}':fontsdir=/usr/share/fonts/truetype/noto"
    )
    music_volume = os.environ.get("MUSIC_VOLUME", "0.16")
    filter_complex = (
        "[1:a]highpass=f=75,equalizer=f=180:t=h:w=120:g=1.2,"
        "equalizer=f=3200:t=q:w=1.2:g=1.5,"
        "acompressor=threshold=0.10:ratio=2.5:attack=12:release=160,volume=1.15[voice];"
        f"[2:a]volume={music_volume},afade=t=in:d=1.0,"
        f"afade=t=out:st={max(0, duration - 2):.2f}:d=2.0[music];"
        f"[voice]apad=pad_dur={duration:.2f}[voice_padded];"
        "[music][voice_padded]sidechaincompress=threshold=0.025:ratio=10:attack=15:release=350[ducked];"
        "[voice_padded][ducked]amix=inputs=2:duration=first:normalize=0,"
        "alimiter=limit=0.95,loudnorm=I=-15:TP=-1.5:LRA=8[audio]"
    )
    run([
        "ffmpeg", "-y", "-i", str(video_path), "-i", str(voice_path), "-i", str(music_path),
        "-vf", subtitle_filter, "-filter_complex", filter_complex,
        "-map", "0:v:0", "-map", "[audio]", "-t", str(duration),
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "192k", "-ar", "44100", "-movflags", "+faststart",
        str(final_path),
    ])


def main() -> None:
    if not PROMPT:
        raise RuntimeError("VIDEO_PROMPT empty hai. GitHub Actions me apna prompt likho.")
    if VOICE_LANGUAGE not in VOICE_MAP:
        raise RuntimeError("VOICE_LANGUAGE sirf 'hi' ya 'en' ho sakta hai.")
    if not os.environ.get("FAL_KEY"):
        raise RuntimeError("GitHub Secret FAL_KEY set nahi hai.")
    if not os.environ.get("GEMINI_API_KEY"):
        raise RuntimeError("GitHub Secret GEMINI_API_KEY set nahi hai.")

    clip_lengths = split_duration(TOTAL_SECONDS)
    print("Prompt:", PROMPT)
    print("Duration:", TOTAL_SECONDS, "seconds | Clip plan:", clip_lengths)
    print("Voice:", VOICE_MAP[VOICE_LANGUAGE])

    plan = make_plan(PROMPT, clip_lengths)
    (OUT_DIR / "plan.json").write_text(
        json.dumps(plan, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    normalized_clips: list[Path] = []
    for index, (clip, length) in enumerate(zip(plan["clips"], clip_lengths)):
        normalized_clips.append(
            generate_clip(index, clip, length, plan["character_bible"])
        )

    concat_list = WORK_DIR / "concat.txt"
    concat_list.write_text(
        "".join(f"file '{path.resolve()}'\n" for path in normalized_clips),
        encoding="utf-8",
    )
    silent_video = WORK_DIR / "all_scenes_silent.mp4"
    run([
        "ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", str(concat_list),
        "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", "20",
        "-pix_fmt", "yuv420p", "-r", str(FPS), "-movflags", "+faststart",
        str(silent_video),
    ])

    voice_path = OUT_DIR / "voiceover.mp3"
    boundaries = asyncio.run(make_voice(plan["narration"], voice_path))
    voice_duration = media_duration(voice_path)
    if voice_duration > TOTAL_SECONDS + 0.5:
        tempo = min(1.18, voice_duration / TOTAL_SECONDS)
        sped_path = OUT_DIR / "voiceover_sped.mp3"
        run([
            "ffmpeg", "-y", "-i", str(voice_path),
            "-filter:a", f"atempo={tempo:.4f}",
            "-codec:a", "libmp3lame", "-b:a", "192k", str(sped_path),
        ])
        voice_path = sped_path
        boundaries = [
            {
                "start": item["start"] / tempo,
                "end": item["end"] / tempo,
                "text": item["text"],
            }
            for item in boundaries
        ]

    boundaries = [
        {
            **item,
            "start": max(0.0, min(TOTAL_SECONDS, item["start"])),
            "end": max(0.0, min(TOTAL_SECONDS, item["end"])),
        }
        for item in boundaries
        if item["start"] < TOTAL_SECONDS
    ]

    ass_path = OUT_DIR / "captions.ass"
    build_ass(boundaries, plan["clips"], clip_lengths, ass_path)

    music_path = WORK_DIR / "background_music.wav"
    create_music(music_path, TOTAL_SECONDS)

    final_path = OUT_DIR / "final.mp4"
    mix_and_render(
        silent_video, voice_path, music_path, ass_path, final_path, TOTAL_SECONDS
    )

    print("\nDONE:", final_path)
    print("Title:", plan.get("title", "Prompt Video"))
    print("Final duration:", round(media_duration(final_path), 2), "seconds")
    print("Resolution: 720x1280 | 30 FPS | Hindi/English male narration | karaoke captions")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        print("\nVIDEO GENERATION FAILED:", error, file=sys.stderr)
        raise
