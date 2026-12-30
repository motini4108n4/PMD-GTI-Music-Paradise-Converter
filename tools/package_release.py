"""Package the prepared Windows and app trees without modifying existing ZIPs."""
import argparse
import hashlib
from pathlib import Path
import zipfile


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("candidate_root", type=Path)
    root = parser.parse_args().candidate_root.resolve()
    jobs = [
        ("PMD_GTI_Windows_x64.zip", root / "release/PMD_GTI-Music_Paradise_Converter",
         "PMD_GTI-Music_Paradise_Converter"),
        ("PMD_GTI_Application_Source.zip", root / "app_source", "app_source"),
    ]
    if any((root / name).exists() for name, _, _ in jobs) or (root / "SHA256SUMS.txt").exists():
        raise FileExistsError("Use a new candidate directory")
    for name, directory, prefix in jobs:
        with zipfile.ZipFile(root / name, "x", zipfile.ZIP_DEFLATED, compresslevel=3) as z:
            for path in sorted(directory.rglob("*")):
                if path.is_file():
                    z.write(path, prefix + "/" + path.relative_to(directory).as_posix())
        with zipfile.ZipFile(root / name) as z:
            if z.testzip() is not None:
                raise ValueError("ZIP CRC error")
    files = sorted(p for p in root.iterdir() if p.is_file() and p.name != "SHA256SUMS.txt")
    (root / "SHA256SUMS.txt").write_text(
        "".join(digest(p) + "  " + p.name + "\n" for p in files), encoding="utf-8")


if __name__ == "__main__":
    main()
