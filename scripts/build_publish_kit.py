from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import tempfile
import tomllib
import zipfile

from build_dsh import build as build_harness
from build_release import build as build_release
from build_release import check_release_version, copy_source_tree


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _ignored(path: Path) -> bool:
    return "__pycache__" in path.parts or path.suffix == ".pyc"


def _zip_tree(root: Path, destination: Path) -> None:
    with zipfile.ZipFile(destination, "x", zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(root.rglob("*")):
            if path.is_file() and not _ignored(path):
                archive.write(path, (Path(root.name) / path.relative_to(root)).as_posix())


def build(output_parent: Path, voice_runtime: Path | None = None) -> tuple[Path, Path]:
    metadata = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = metadata["project"]["version"]
    check_release_version(version)
    kit = output_parent.resolve() / f"v{version}-upload"
    archive = kit.with_name(kit.name + ".zip")
    for path in (kit, archive):
        if path.exists():
            raise FileExistsError(f"Output already exists: {path}")
    kit.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=kit.parent, prefix="publish-") as work:
        staging = Path(work) / kit.name
        copy_source_tree(staging / "01-code", version)
        assets = staging / "02-release"
        assets.mkdir()
        bundle, *_ = build_release(Path(work) / "release", voice_runtime)
        shutil.copy2(bundle, assets / bundle.name)
        build_harness(staging / "03-harness", voice_runtime)
        shutil.copy2(
            PROJECT_ROOT / "docs" / f"release-notes-v{version}.md",
            staging / "Release正文.md",
        )
        staging.rename(kit)
    _zip_tree(kit, archive)
    return kit, archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-parent", required=True, type=Path)
    parser.add_argument("--voice-runtime-dir", type=Path)
    args = parser.parse_args()
    for artifact in build(args.output_parent, args.voice_runtime_dir):
        print(artifact)
