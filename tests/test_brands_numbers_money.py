"""Brand allowlist, number provenance and money-language checks."""

from __future__ import annotations

import json


def _copy(document: dict) -> dict:
    return json.loads(json.dumps(document, ensure_ascii=False))


def test_unauthorized_brand_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "宏图云的产线方案"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "unauthorized_brand" for item in result.violations)


def test_brand_from_project_config_is_allowed(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "晨岭智造的产线改造"
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code == "unauthorized_brand"]


def test_number_not_in_source_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "覆盖42%的工厂"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "number_not_in_source" for item in result.violations)


def test_number_from_transcript_is_accepted(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "三条产线换线测试"
    result = postchecker(ep01, document)
    assert not [item for item in result.violations if item.code == "number_not_in_source"]


def test_number_from_chapter_title_is_accepted(make_episode, postchecker):
    episode = make_episode("ep02")
    result = postchecker(episode, episode["document"])
    assert "三条提醒" in " ".join(episode["document"]["highlights"])
    assert not [item for item in result.violations if item.code == "number_not_in_source"]


def test_monetary_amount_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "报价5000元"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "money_language" for item in result.violations)


def test_commercial_term_is_rejected(ep01, postchecker):
    document = _copy(ep01["document"])
    document["highlights"][0] = "本期价格说明"
    result = postchecker(ep01, document)
    assert result.ok is False
    assert any(item.code == "money_language" for item in result.violations)


def test_clean_sample_has_no_violations(make_episode, postchecker):
    for key in ("ep01", "ep02", "ep03", "ep04", "ep05"):
        episode = make_episode(key)
        result = postchecker(episode, episode["document"])
        assert result.ok is True, (key, [item.message() for item in result.violations])
