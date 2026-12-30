"""Read-only discovery of individual Nintendo streams."""
import os
from pathlib import Path

STREAM_EXTENSIONS = {".bcstm", ".cstm"}
OTHER_STREAMS = {".bfstm", ".brstm", ".bcwav", ".bfsar", ".bcsar"}


def category(path):
    name = Path(path).name.upper()
    if name.startswith("BGM_"):
        return "BGM"
    if name.startswith(("ME_", "SE_", "SFX_", "ENV_")):
        return "effect"
    return "unknown"


def scan(folder, include_effects=False, include_unknown=True, exclude_dir=None):
    root = Path(folder).resolve()
    excluded = Path(exclude_dir).resolve() if exclude_dir else None
    result = []
    for directory, dirs, files in os.walk(root, followlinks=False):
        here = Path(directory)
        dirs[:] = sorted(d for d in dirs if not (here / d).is_symlink()
                         and (not excluded or (here / d).resolve() != excluded))
        for name in sorted(files, key=str.casefold):
            path = here / name
            if path.is_symlink():
                continue
            kind = category(path)
            if kind == "effect" and not include_effects:
                continue
            if kind == "unknown" and not include_unknown:
                continue
            if path.suffix.lower() in STREAM_EXTENSIONS:
                result.append(str(path))
                continue
            # An extension alone does not establish the format.
            try:
                with path.open("rb") as stream:
                    if stream.read(4) == b"CSTM":
                        result.append(str(path))
            except OSError:
                continue
    return sorted(result, key=str.casefold)
