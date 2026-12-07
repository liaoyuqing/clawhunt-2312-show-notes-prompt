"""Output contract for ip.show_notes.v1 (JSON Schema 2020-12)."""

from __future__ import annotations

import copy
from typing import Any

import jsonschema

PROMPT_VERSION = 'ip.show_notes.v1'

TITLE_MAX = 28
TITLE_MIN_COUNT = 3
TITLE_MAX_COUNT = 3
INTRO_MIN = 120
INTRO_MAX = 300
GUEST_BIO_MAX = 80
HIGHLIGHT_MAX = 40
HIGHLIGHT_MIN_COUNT = 3
HIGHLIGHT_MAX_COUNT = 5


SCHEMA: dict[str, Any] = {
    '$schema': 'https://json-schema.org/draft/2020-12/schema',
    'title': 'show_notes.ip.show_notes.v1',
    'type': 'object',
    'additionalProperties': False,
    'required': [
        'prompt_version',
        'episode_id',
        'title_candidates',
        'intro',
        'guest_bio',
        'highlights',
        'timeline',
        'delivery',
        'meta',
    ],
    'properties': {
        'prompt_version': {'const': PROMPT_VERSION},
        'episode_id': {'type': 'string', 'minLength': 1, 'maxLength': 64},
        'title_candidates': {
            'type': 'array',
            'minItems': TITLE_MIN_COUNT,
            'maxItems': TITLE_MAX_COUNT,
            'items': {'type': 'string', 'minLength': 1, 'maxLength': TITLE_MAX},
        },
        'intro': {'type': 'string', 'minLength': INTRO_MIN, 'maxLength': INTRO_MAX},
        'guest_bio': {
            'type': 'string',
            'minLength': 1,
            'maxLength': GUEST_BIO_MAX,
            'description': 'Must contain the guest display name and every configured fact anchor; no entities or titles outside the project facts.',
        },
        'highlights': {
            'type': 'array',
            'minItems': HIGHLIGHT_MIN_COUNT,
            'maxItems': HIGHLIGHT_MAX_COUNT,
            'items': {'type': 'string', 'minLength': 1, 'maxLength': HIGHLIGHT_MAX},
        },
        'timeline': {
            'type': 'array',
            'minItems': 1,
            'items': {
                'type': 'object',
                'additionalProperties': False,
                'required': ['start', 'end', 'title'],
                'properties': {
                    'start': {'type': 'string', 'pattern': '^[0-9]{2}:[0-5][0-9]$'},
                    'end': {'type': 'string', 'pattern': '^[0-9]{2}:[0-5][0-9]$'},
                    'title': {'type': 'string', 'minLength': 1, 'maxLength': 120},
                },
            },
        },
        'delivery': {
            'type': 'object',
            'additionalProperties': False,
            'required': ['review_level', 'staff_confirmed', 'guest_confirmed', 'publish_blocked'],
            'properties': {
                'review_level': {'const': 'L1'},
                'staff_confirmed': {'const': False},
                'guest_confirmed': {'const': False},
                'publish_blocked': {'const': True},
            },
        },
        'meta': {
            'type': 'object',
            'additionalProperties': False,
            'required': ['generated_at', 'attempts', 'provider', 'sanitized', 'source'],
            'properties': {
                'generated_at': {'type': 'string', 'minLength': 1},
                'attempts': {'type': 'integer', 'minimum': 1, 'maximum': 2},
                'provider': {'type': 'string', 'minLength': 1},
                'sanitized': {'const': True},
                'source': {
                    'type': 'object',
                    'additionalProperties': False,
                    'required': ['transcript_chars', 'chapter_count'],
                    'properties': {
                        'transcript_chars': {'type': 'integer', 'minimum': 0},
                        'chapter_count': {'type': 'integer', 'minimum': 1},
                    },
                },
            },
        },
    },
}


def document_schema() -> dict[str, Any]:
    """Return a copy of the output schema."""
    return copy.deepcopy(SCHEMA)


def validate_document(document: Any) -> list[str]:
    """Validate one output document; returns human-readable errors (empty means valid)."""
    validator = jsonschema.Draft202012Validator(SCHEMA)
    errors = sorted(validator.iter_errors(document), key=lambda err: list(err.absolute_path))
    messages: list[str] = []
    for err in errors:
        path = "/".join(str(part) for part in err.absolute_path) or "$"
        messages.append(f"{path}: {err.message}")
    return messages
