# Prompt Video Studio

Prompt Video Studio is an additional workflow for `MovieAutoPublisher`. It is kept separate from the existing Motivator/Stickman generator and does not replace or edit its files.

## What it creates

- One original, vertical 9:16, stylized 3D CGI / anime-inspired animated short.
- Gemini-generated story, narration and shot-by-shot prompts.
- Multiple moving video shots stitched into a 30, 45, 50 or 60 second video.
- Hindi male narration (`hi-IN-MadhurNeural`) or English male narration (`en-US-AndrewMultilingualNeural`).
- Word-timed white-to-yellow karaoke captions.
- Top HUD labels, soft generated background music, transition whooshes/impacts and final MP4 export.
- Output: `prompt-video-studio/output/final.mp4`.

The system uses original characters and visual motifs. It aims for the uploaded reference's general cinematic 3D editing language; it does not reproduce copyrighted anime characters, logos, named powers or exact scenes. Character continuity is guided with a reusable character description, but generative video can still introduce small visual differences between clips.

## Required API keys

Create these as **Repository secrets** in GitHub:

1. `GEMINI_API_KEY` — a Google Gemini API key. This is used for story, narration and shot planning.
2. `FAL_KEY` — a fal.ai API key. This pays for Kling video generation.

Do not paste either key into source files, workflow inputs or public comments. The workflow reads them from GitHub Secrets.

## Run from an Android phone

1. Open the repository's **Actions** tab.
2. Select **Prompt Video Studio**.
3. Tap **Run workflow**.
4. Type your idea in the `prompt` field. Choose a duration and voice language.
5. Start the workflow. When it succeeds, open that run and download the **prompt-video-output** artifact.
6. Extract the ZIP. The final video is `output/final.mp4`; the folder also contains the voice track, captions and AI shot plan.

Workflow page:
`https://github.com/kishorhiremath111-blip/MovieAutoPublisher/actions/workflows/prompt-video-studio.yml`

## Approximate video model cost

The workflow uses Kling v3 Standard with native audio disabled because the system adds a separate Hindi/English voice-over. fal currently lists the Standard endpoint at **US$0.084 per generated second** with audio off. Approximate video-generation charges are therefore:

- 30 seconds: US$2.52
- 45 seconds: US$3.78
- 50 seconds: US$4.20
- 60 seconds: US$5.04

These are estimates before any applicable taxes or price changes. Gemini usage may add a small separate charge depending on your account/model plan. Check fal's live pricing before each run. Edge TTS is used for speech synthesis; its service/voice availability can change.

## Technical notes

- Video model: `fal-ai/kling-video/v3/standard/text-to-video`.
- Text planning: `gemini-3.8-flash` by default (`GEMINI_MODEL` can override it).
- Output: MP4, 720 x 1280, 30 FPS, H.264 video and AAC audio.
- Native Kling audio is disabled; voice-over, music and generated transition SFX are mixed in post-production.
- GitHub Actions artifact retention is 7 days. Download the MP4 before it expires.
- This workflow makes the video artifact only. It does not automatically upload to YouTube.

## Troubleshooting

- `GEMINI_API_KEY missing`: add that exact secret in repository Settings → Secrets and variables → Actions.
- `FAL_KEY missing`: add that exact secret in the same place.
- `Gemini JSON / shot layout error`: run the workflow once more; a model response can occasionally miss the required layout.
- `fal` billing / authorization error: check the fal account, API key and available credits.
- `final.mp4` missing: open the failed Actions run and read the `Generate animated video, voice and captions` step logs. No successful render means no final MP4 artifact exists.
