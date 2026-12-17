"""Regression: the audio cron must not spend Groq's daily whisper quota.

Groq counts the free 100 requests a day per organisation, so a real transcription every
15 minutes from this cron left voice-ai with 1-3 requests a day. Groq models are now
marked from the free /models listing only; NVIDIA is still probed for real.
"""
from __future__ import annotations

import importlib.util
import io
import json
import sqlite3
import sys
import unittest
from pathlib import Path
from unittest import mock

BOT_DIR = Path(__file__).resolve().parent.parent / "bot"
if str(BOT_DIR) not in sys.path:
    sys.path.insert(0, str(BOT_DIR))

spec = importlib.util.spec_from_file_location("model_audio_check", BOT_DIR / "model-audio-check.py")
assert spec and spec.loader
mac = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mac)

SCHEMA = """
CREATE TABLE model_health (
    provider TEXT, model_id TEXT, latency_ms INTEGER, available INTEGER,
    supports_tools INTEGER, category TEXT, last_check INTEGER, capabilities TEXT DEFAULT '',
    PRIMARY KEY (provider, model_id)
);
CREATE TABLE model_health_log (
    ts INTEGER, provider TEXT, model_id TEXT, latency_ms INTEGER, available INTEGER, error TEXT
);
"""

LISTING = {"data": [{"id": "whisper-large-v3-turbo"}, {"id": "canopylabs/orpheus-v1-english"},
                    {"id": "llama-3.3-70b-versatile"}]}


class FakeResponse(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class RecordingOpener:
    """Stands in for the network: answers /models, records every URL asked for."""

    def __init__(self, urls: list[str]):
        self.urls = urls

    def open(self, req, timeout=None):
        self.urls.append(req.full_url)
        if req.full_url.endswith("/models"):
            return FakeResponse(json.dumps(LISTING).encode())
        return FakeResponse(json.dumps({"text": ""}).encode())


def run_check(provider: str) -> tuple[list[str], sqlite3.Connection]:
    urls: list[str] = []
    conn = sqlite3.connect(":memory:")
    conn.executescript(SCHEMA)
    with mock.patch.object(mac, "make_opener", lambda use_proxy: RecordingOpener(urls)), \
            mock.patch.object(mac, "load_key", lambda name: "test-key"):
        mac.check_provider(conn, provider)
    return urls, conn


class AudioCheckSpendsNoGroq(unittest.TestCase):
    def test_groq_audio_check_sends_no_transcription_or_speech_request(self):
        urls, _ = run_check("groq")
        self.assertEqual([u for u in urls if "/audio/" in u], [])

    def test_groq_audio_models_still_marked_available_from_listing(self):
        _, conn = run_check("groq")
        rows = conn.execute(
            "SELECT model_id, available, capabilities FROM model_health ORDER BY model_id").fetchall()
        self.assertEqual(rows, [("canopylabs/orpheus-v1-english", 1, "audio:tts"),
                                ("whisper-large-v3-turbo", 1, "audio:stt")])

    def test_nvidia_audio_models_are_still_probed_for_real(self):
        urls, _ = run_check("nvidia")
        self.assertTrue(any(u.endswith("/audio/transcriptions") for u in urls))


if __name__ == "__main__":
    unittest.main()
