"""Private file storage helpers (NFR-02).

Files live under DATA_DIR/private/<user_id>/ and are only ever served by
owner-checked endpoints — never mounted at a public URL.
"""

from __future__ import annotations

import re
import uuid
from pathlib import Path

from app.config import Settings

_SAFE_NAME = re.compile(r"[^A-Za-z0-9._-]+")


def private_path_for(settings: Settings, user_id: int, filename: str) -> Path:
    safe = _SAFE_NAME.sub("_", Path(filename).name) or "file"
    directory = settings.private_dir / str(user_id)
    directory.mkdir(parents=True, exist_ok=True)
    path = (directory / f"{uuid.uuid4().hex}_{safe}").resolve()
    # Defence in depth: the resolved path must stay inside the user's dir.
    if directory.resolve() not in path.parents:
        raise ValueError("Refusing path outside private storage")
    return path
