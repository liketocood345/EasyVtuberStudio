"""Whole-file writes that survive a crash, and OpenCV image IO on any path.

cv2.imread / cv2.imwrite use the ANSI code page on Windows, so they fail (without
an exception) on paths it cannot encode. Encoding in memory avoids that.
"""
from __future__ import annotations

import json
import os
import time
from typing import Any, Optional

import cv2
import numpy


BACKUP_MIN_AGE_SEC = 30.0


def _replace_with_retry(source: str, target: str) -> None:
    # Antivirus / indexers can hold a fresh file open for a moment on Windows.
    for attempt in range(5):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 4:
                raise
            time.sleep(0.01)


def atomic_write_bytes(path, data: bytes, *, backup: bool = False) -> None:
    """Write next to ``path`` then swap in; ``backup`` keeps an older copy as .bak.

    No fsync: it costs tens of ms on the wx thread. Instead .bak only takes a
    file old enough for Windows to have flushed it, so it survives power loss.
    """
    path = str(path)
    temp = path + ".tmp"
    with open(temp, "wb") as handle:
        handle.write(data)
    if backup and os.path.isfile(path) and (
            not os.path.isfile(path + ".bak")
            or time.time() - os.path.getmtime(path) >= BACKUP_MIN_AGE_SEC):
        _replace_with_retry(path, path + ".bak")
    _replace_with_retry(temp, path)


def atomic_write_json(path, value: Any, *, backup: bool = False) -> None:
    text = json.dumps(value, ensure_ascii=True, indent=2)
    atomic_write_bytes(path, text.encode("utf-8"), backup=backup)


def _read_json_dict(path: str) -> Optional[dict]:
    try:
        with open(path, "r", encoding="utf-8") as handle:
            value = json.load(handle)
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def load_json_dict_with_backup(path) -> dict:
    """Read ``path``, else its .bak. A damaged file is kept aside, not overwritten."""
    path = str(path)
    value = _read_json_dict(path)
    if value is not None:
        return value
    if os.path.isfile(path):
        try:
            os.replace(path, path + ".damaged")
        except OSError:
            pass
    return _read_json_dict(path + ".bak") or {}


def imread_any_path(path, flags: int = cv2.IMREAD_COLOR) -> Optional[numpy.ndarray]:
    """cv2.imread for any path; None when missing or not an image."""
    try:
        data = numpy.fromfile(str(path), dtype=numpy.uint8)
    except OSError:
        return None
    return cv2.imdecode(data, flags) if data.size else None


def imwrite_png_any_path(path, image: numpy.ndarray) -> None:
    ok, encoded = cv2.imencode(".png", image)
    if not ok:
        raise ValueError("PNG encoding failed: %s" % path)
    atomic_write_bytes(path, encoded.tobytes())
