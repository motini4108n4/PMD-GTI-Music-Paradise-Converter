"""The allowlisted GTI soundtrack. Unknown, DLC and effect IDs never enter output."""
import json
import os
from pathlib import Path
import sys

LANGUAGES = ("ja", "en", "fr", "de", "it", "es")
UNUSED_ID = "BGM_EVE_THEME_DESPAIR"


def data_dir():
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "data"


def records():
    return json.loads((data_dir() / "catalog.json").read_text(encoding="utf-8"))


def canonical_id(filename):
    name = Path(filename).name
    for suffix in (".bcstm", ".cstm"):
        if name.lower().endswith(suffix):
            name = name[:-len(suffix)]
            break
    if name.lower().endswith(".dspadpcm"):
        name = name[:-9]
    return name.upper()


def title_for(record, language="ja"):
    if language not in LANGUAGES:
        raise ValueError("Unsupported title language")
    return record["titles"][language]


def rules_for(language="ja", include_unused=False):
    import naming
    rules = naming.RenameRules()
    for record in records():
        if record["unused"] and not include_unused:
            continue
        rules[record["id"].lower()] = (record["number"], title_for(record, language))
    return rules


def allowed_file(path, include_unused=False, allowed_ids=None):
    ids = allowed_ids if allowed_ids is not None else rules_for("ja", include_unused)
    if canonical_id(path).lower() not in ids:
        return False
    try:
        with open(path, "rb") as stream:
            return stream.read(4) == b"CSTM"
    except OSError:
        return False


def scan(root, include_unused=False):
    root = Path(root).resolve()
    ids = rules_for("ja", include_unused)
    if root.is_file():
        return [str(root)] if allowed_file(root, include_unused, ids) else []
    if not root.is_dir():
        return []
    found = []
    for directory, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = sorted(d for d in dirs if not (Path(directory) / d).is_symlink())
        for name in sorted(files, key=str.casefold):
            path = Path(directory) / name
            if path.suffix.lower() not in (".bcstm", ".cstm") or path.is_symlink():
                continue
            if allowed_file(path, include_unused, ids):
                found.append(str(path))
    return sorted(found, key=lambda p: ids[canonical_id(p).lower()][0])
