"""The unified desensitization entry runs before any prompt is built."""

from __future__ import annotations

from datetime import datetime, timezone

from show_notes.desensitize import MASK_CARD, MASK_EMAIL, MASK_ID, MASK_PHONE, desensitize
from show_notes.generator import GenerationRequest, generate
from show_notes.providers import MockShowNotesProvider

FIXED_NOW = datetime(2026, 12, 7, 0, 0, 0, tzinfo=timezone.utc)


class CaptureProvider(MockShowNotesProvider):
    def __init__(self) -> None:
        super().__init__()
        self.prompts: list[str] = []

    def complete(self, prompt, request):
        self.prompts.append(prompt)
        return super().complete(prompt, request)


def test_phone_email_and_entity_are_masked(ep01):
    result = desensitize(ep01["transcript"], ep01["config"].redact_terms)
    assert "13800001234" not in result.text
    assert MASK_PHONE in result.text
    assert "studio@example-fx.cn" not in result.text
    assert MASK_EMAIL in result.text
    assert "杭州晨岭智造科技有限公司" not in result.text
    assert result.counts["phone"] == 1
    assert result.counts["email"] == 1
    assert result.counts["entity_terms"] == 1


def test_id_and_bank_card_are_masked():
    text = "证件 110101199003071234，卡号 6222021234567890123，电话 13900002345。"
    result = desensitize(text)
    assert MASK_ID in result.text
    assert MASK_CARD in result.text
    assert MASK_PHONE in result.text
    assert "110101199003071234" not in result.text
    assert "6222021234567890123" not in result.text


def test_prompt_never_contains_raw_pii(ep01):
    provider = CaptureProvider()
    request = GenerationRequest(
        episode_id="FX-PRJ-01",
        config=ep01["config"],
        transcript=ep01["transcript"],
        chapters=ep01["chapters"].chapters,
        chapter_status=ep01["chapters"].status,
    )
    generate(request, provider, now=FIXED_NOW)
    prompt = provider.prompts[0]
    assert "13800001234" not in prompt
    assert "studio@example-fx.cn" not in prompt
    assert "杭州晨岭智造科技有限公司" not in prompt
    assert MASK_PHONE in prompt
