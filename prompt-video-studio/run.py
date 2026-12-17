#!/usr/bin/env python3
"""Run the generator with explicit word-level Edge TTS boundaries.

edge-tts 7.4.1+ defaults to sentence boundaries, but Prompt Video Studio
needs word boundaries for accurately timed karaoke captions.
"""
from pathlib import Path
import runpy
import edge_tts

_original_communicate = edge_tts.Communicate

def _communicate_with_word_boundaries(*args, **kwargs):
    kwargs.setdefault("boundary", "WordBoundary")
    return _original_communicate(*args, **kwargs)

edge_tts.Communicate = _communicate_with_word_boundaries

runpy.run_path(
    str(Path(__file__).with_name("generate.py")),
    run_name="__main__",
)
