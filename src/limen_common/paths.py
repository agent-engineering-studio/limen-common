"""Where a library keeps its data, and writing a file so a crash never leaves half of it.

dpc-radar and glofas-ewds read ``DATA_ROOT``, egms-client ``ENV_DATA_DIR`` and
``ENV_DATA_ROOT``, firms-client, ingv-shakemap and copernicus-ems ``DATA_ROOT``
with different precedence. :func:`data_dir` is one rule for all:

1. the ``directory`` the caller passes;
2. ``<LIB>_DATA_DIR`` (``DPC_RADAR_DATA_DIR`` for ``dpc-radar``): one library
   somewhere else;
3. ``$DATA_ROOT/<lib>``: the root Limen shares between its libraries;
4. ``./data/<lib>``.

Nothing is created: the caller decides when a folder should exist.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from pathlib import Path

__all__ = ["atomic_write", "data_dir", "env_name"]


def env_name(lib: str) -> str:
    """The variable that moves one library's folder: ``dpc-radar`` → ``DPC_RADAR_DATA_DIR``."""
    if not lib or not all(c.isalnum() or c in "-_" for c in lib):
        raise ValueError(f"a library name is letters, digits, '-' and '_', got {lib!r}")
    return lib.upper().replace("-", "_") + "_DATA_DIR"


def data_dir(
    lib: str,
    directory: str | os.PathLike[str] | None = None,
    *,
    environ: Mapping[str, str] | None = None,
) -> Path:
    """The folder where ``lib`` keeps its data (see the module for the order)."""
    env = os.environ if environ is None else environ
    if directory is not None:
        return Path(directory)
    own = env.get(env_name(lib))
    if own:
        return Path(own)
    root = env.get("DATA_ROOT")
    if root:
        return Path(root) / lib
    return Path("data") / lib


def atomic_write(path: str | os.PathLike[str], data: bytes) -> Path:
    """Write ``data`` to ``path`` through ``<path>.part`` and a rename.

    A reader sees the old file or the whole new one, never a half-written
    one: the rename is atomic on the same filesystem. The folder is created
    if missing. Returns the path written.
    """
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    try:
        with part.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        part.replace(target)
    except BaseException:
        part.unlink(missing_ok=True)
        raise
    return target
