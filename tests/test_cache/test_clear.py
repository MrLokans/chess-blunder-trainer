from __future__ import annotations

from blunder_tutor.cache.invalidation import (
    CACHE_TAGS,
    EVENT_TAG_MAPPING,
)


class TestCacheTagsRegistry:
    def test_event_tag_mapping_values_drawn_from_registry(self) -> None:
        # Single source of truth: every EventType→tag value is a member,
        # and together they cover the whole registry.
        assert set(EVENT_TAG_MAPPING.values()) == CACHE_TAGS
