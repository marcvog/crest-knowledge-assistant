import hashlib
import json
from collections.abc import Iterable
from pathlib import Path


def get_file_paths(folder: Path) -> list[Path]:
    file_paths: list[Path] = []

    for dirpath, dirnames, filenames in folder.walk():
        dirnames[:] = [d for d in dirnames if d != ".git"]

        file_paths.extend(dirpath / filename for filename in filenames)

    return file_paths


def compute_artifact_checksum(
    file_paths: Iterable[Path],
    *,
    base_dir: Path,
) -> str:
    manifest: dict[str, str] = {}

    for path in file_paths:
        relative_path = path.relative_to(base_dir).as_posix()

        with path.open("rb") as file:
            checksum = hashlib.file_digest(file, "sha256").hexdigest()

        manifest[relative_path] = checksum

    serialized_manifest = json.dumps(
        manifest,
        sort_keys=True,
        separators=(",", ":"),
    )

    return hashlib.sha256(serialized_manifest.encode("utf-8")).hexdigest()


def clear_generated_files(
    directory: Path,
    *,
    pattern: str,
) -> None:
    for path in directory.rglob(pattern):
        if path.is_file():
            path.unlink()
