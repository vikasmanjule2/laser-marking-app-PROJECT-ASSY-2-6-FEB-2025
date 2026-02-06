from typing import List, Optional, Callable

class FilteredTagManager:
    """
    A lightweight wrapper around a TagManager that exposes only a filtered subset of tags
    to a poller, while delegating set_value() back to the underlying TagManager so the
    rest of the application sees updated values normally.

    It expects the underlying TagManager to provide:
      - .tags: List[dict]
      - .set_value(address, value)
      - .set_value_typed(address, tag_type, device, value)  [optional, if type-aware]
      - .get_value(address, tag_type=None, device=None)
    """
    def __init__(self, base_tag_manager, include_types: Optional[List[str]] = None, include_predicate: Optional[Callable[[dict], bool]] = None):
        self.base = base_tag_manager
        self.include_types = set(include_types or [])
        self.include_predicate = include_predicate
        self._rebuild_view()

    def _rebuild_view(self):
        def _allow(tag: dict) -> bool:
            if self.include_types and tag.get('type') not in self.include_types:
                return False
            if self.include_predicate and not self.include_predicate(tag):
                return False
            return True
        self.tags = [t for t in (self.base.tags or []) if _allow(t)]

    def set_value(self, address, value):
        # Delegate to the base TagManager
        return self.base.set_value(address, value)

    # Optional helpers for compatibility if ever needed
    def get_value(self, address, tag_type=None, device=None):
        # Forward typed/untyped get
        if hasattr(self.base, 'get_value'):
            try:
                return self.base.get_value(address, tag_type, device)
            except TypeError:
                # Fallback to legacy signature
                return self.base.get_value(address)
        return None

    def set_value_typed(self, address, tag_type, device, value):
        # Prefer typed setter if available; fallback to flat set_value
        if hasattr(self.base, 'set_value_typed'):
            return self.base.set_value_typed(address, tag_type, device, value)
        return self.base.set_value(address, value)

    def list_tags(self):
        return list(self.tags)
