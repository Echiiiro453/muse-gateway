import json

import pytest

from muse.realtime import parse_event, validate_pcm


# --- validate_pcm -----------------------------------------------------------


@pytest.mark.parametrize("size", [2, 4, 100, 31_998, 32_000])
def test_validate_pcm_accepts_even_sizes_up_to_limit(size):
    assert validate_pcm(b"\x00" * size) is None


def test_validate_pcm_rejects_empty():
    with pytest.raises(ValueError):
        validate_pcm(b"")


@pytest.mark.parametrize("size", [1, 3, 101, 31_999])
def test_validate_pcm_rejects_odd_sizes(size):
    with pytest.raises(ValueError):
        validate_pcm(b"\x00" * size)


@pytest.mark.parametrize("size", [32_001, 32_002, 64_000])
def test_validate_pcm_rejects_sizes_above_limit(size):
    with pytest.raises(ValueError):
        validate_pcm(b"\x00" * size)


# --- parse_event: transcript ------------------------------------------------


def test_parse_event_partial_when_final_omitted():
    raw = json.dumps({"transcript": {"transcript": "ola"}})
    assert parse_event(raw) == ("partial", "ola")


def test_parse_event_partial_when_final_false():
    raw = json.dumps({"transcript": {"transcript": "ola mun", "final": False}})
    assert parse_event(raw) == ("partial", "ola mun")


def test_parse_event_final_when_final_true():
    raw = json.dumps({"transcript": {"transcript": "ola mundo", "final": True}})
    assert parse_event(raw) == ("final", "ola mundo")


@pytest.mark.parametrize("final,expected", [(False, "partial"), (True, "final")])
def test_parse_event_preserves_text(final, expected):
    text = "  Olá, mundo! 123  "
    raw = json.dumps({"transcript": {"transcript": text, "final": final}})
    assert parse_event(raw) == (expected, text)


@pytest.mark.parametrize("final,expected", [(False, "partial"), (True, "final")])
def test_parse_event_accepts_empty_transcript_text(final, expected):
    raw = json.dumps({"transcript": {"transcript": "", "final": final}})
    assert parse_event(raw) == (expected, "")


# --- parse_event: audioProgress ---------------------------------------------


@pytest.mark.parametrize("progress", [{}, {"current": 1, "total": 2}])
def test_parse_event_audio_progress_object(progress):
    raw = json.dumps({"audioProgress": progress})
    assert parse_event(raw) == ("progress", "")


@pytest.mark.parametrize("progress", ["x", [], None, 123, True])
def test_parse_event_rejects_non_object_audio_progress(progress):
    raw = json.dumps({"audioProgress": progress})
    with pytest.raises(ValueError):
        parse_event(raw)


# --- parse_event: error ------------------------------------------------------


@pytest.mark.parametrize(
    "error",
    ["boom", {"message": "boom"}, {"code": 500, "message": "boom"}],
)
def test_parse_event_rejects_error_event(error):
    raw = json.dumps({"error": error})
    with pytest.raises(ValueError):
        parse_event(raw)


# --- parse_event: invalid JSON / payload ------------------------------------


@pytest.mark.parametrize("raw", ["", "not json", "{", '{"transcript":}'])
def test_parse_event_rejects_invalid_json(raw):
    with pytest.raises(ValueError):
        parse_event(raw)


@pytest.mark.parametrize("raw", ["[]", '"text"', "123", "null", "true"])
def test_parse_event_rejects_non_object_json(raw):
    with pytest.raises(ValueError):
        parse_event(raw)


@pytest.mark.parametrize("payload", [{}, {"something": {}}, {"unknown": "event"}])
def test_parse_event_rejects_unknown_event(payload):
    with pytest.raises(ValueError):
        parse_event(json.dumps(payload))


# --- parse_event: invalid transcript ----------------------------------------


@pytest.mark.parametrize("transcript", ["ola", [], None, 123, True])
def test_parse_event_rejects_non_object_transcript(transcript):
    raw = json.dumps({"transcript": transcript})
    with pytest.raises(ValueError):
        parse_event(raw)


@pytest.mark.parametrize(
    "transcript",
    [
        {},
        {"final": True},
        {"transcript": None},
        {"transcript": 123},
        {"transcript": True},
        {"transcript": []},
        {"transcript": {}},
    ],
)
def test_parse_event_rejects_missing_or_non_string_transcript_text(transcript):
    raw = json.dumps({"transcript": transcript})
    with pytest.raises(ValueError):
        parse_event(raw)


@pytest.mark.parametrize("final", ["true", "false", 1, 0, None, [], {}])
def test_parse_event_rejects_non_bool_final(final):
    raw = json.dumps({"transcript": {"transcript": "ola", "final": final}})
    with pytest.raises(ValueError):
        parse_event(raw)
