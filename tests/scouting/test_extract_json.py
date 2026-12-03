from confetti.scouting.claude_runner import extract_json


def test_extract_json_ignores_trailing_sources_list():
    raw = '{"conferences": [{"name": "Conf"}]}\n\nSources:\n- [Conf](https://example.com)'
    result = extract_json(raw)
    assert result == '{"conferences": [{"name": "Conf"}]}'


def test_extract_json_ignores_leading_prose_and_trailing_sources():
    raw = 'Here you go:\n{"conferences": []}\n\nSources:\n- [A {weird} title](https://example.com)'
    result = extract_json(raw)
    assert result == '{"conferences": []}'


def test_extract_json_reads_fenced_block():
    raw = 'Result:\n```json\n{"conferences": []}\n```\nSources: x'
    result = extract_json(raw)
    assert result == '{"conferences": []}'


def test_extract_json_returns_none_without_json():
    result = extract_json("no json here")
    assert result is None
