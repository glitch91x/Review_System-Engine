"""Hash-keyed JSON disk cache for search results, fetched pages, and LLM outputs."""

from __future__ import annotations

import hashlib
import json
import logging
import time
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)


def make_cache_key(payload: Any) -> str:
    """Compute a deterministic SHA-256 hex digest for an arbitrary JSON-serializable key."""
    encoded = json.dumps(payload, sort_keys=True, ensure_ascii=True, default=str).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class DiskCache:
    """Simple JSON disk cache partitioned by namespace and SHA-256 key hash."""

    def __init__(
        self,
        cache_dir: str | Path,
        *,
        ttl_seconds: float | None = None,
        enabled: bool = True,
    ) -> None:
        """Initialize the disk cache.

        Args:
            cache_dir: Root directory where cache files are stored.
            ttl_seconds: Optional expiration age in seconds; None disables expiry.
            enabled: When False, get() always misses and set() is a no-op.
        """
        self._cache_dir = Path(cache_dir)
        self._ttl_seconds = ttl_seconds
        self._enabled = enabled

    @property
    def enabled(self) -> bool:
        """Return whether caching is active."""
        return self._enabled

    @property
    def cache_dir(self) -> Path:
        """Return the root directory used by this cache."""
        return self._cache_dir

    def _entry_path(self, namespace: str, key: Any) -> Path:
        safe_ns = "".join(c if c.isalnum() or c in ("-", "_") else "_" for c in namespace)
        digest = make_cache_key(key)
        return self._cache_dir / safe_ns / f"{digest}.json"

    def get(self, namespace: str, key: Any) -> Any | None:
        """Retrieve a cached JSON-serializable value or None on miss/expiry/error."""
        if not self._enabled:
            return None

        path = self._entry_path(namespace, key)
        if not path.is_file():
            return None

        try:
            raw = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(raw, dict) or "value" not in raw:
                return None
            if self._ttl_seconds is not None:
                created_at = float(raw.get("created_at", 0.0))
                if time.time() - created_at > self._ttl_seconds:
                    logger.debug("Cache expired for %s/%s", namespace, path.name)
                    return None
            logger.debug("Cache hit for %s/%s", namespace, path.name)
            return raw["value"]
        except (OSError, ValueError, TypeError) as exc:
            logger.warning("Ignoring unreadable cache entry %s: %s", path, exc)
            return None

    def set(self, namespace: str, key: Any, value: Any) -> Path | None:
        """Persist a JSON-serializable value to disk under namespace/hash."""
        if not self._enabled:
            return None

        path = self._entry_path(namespace, key)
        envelope = {
            "created_at": time.time(),
            "value": value,
        }
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(envelope, ensure_ascii=False, indent=2), encoding="utf-8")
            logger.debug("Cached %s/%s", namespace, path.name)
            return path
        except (OSError, TypeError) as exc:
            logger.warning("Failed to write cache entry %s: %s", path, exc)
            return None

    def clear(self, namespace: str | None = None) -> int:
        """Remove cached JSON files from one namespace or the entire cache directory."""
        target = self._cache_dir / namespace if namespace else self._cache_dir
        if not target.exists():
            return 0
        removed = 0
        for item in target.rglob("*.json"):
            try:
                item.unlink()
                removed += 1
            except OSError:
                pass
        return removed
