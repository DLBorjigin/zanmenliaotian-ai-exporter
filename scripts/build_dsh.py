"""Build the separate DeepSeek Harness adapter ZIP from the current source."""

from __future__ import annotations

import argparse
from pathlib import Path
import shutil
import tempfile
import tomllib

from build_release import PROJECT_ROOT, _zip_tree, check_release_version


def build(output: Path, voice_runtime: Path | None = None) -> Path:
    output = output.resolve()
    version = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    check_release_version(version)
    archive = output / f"wechat-chat-export-dsh-v{version}-Windows.zip"
    if archive.exists():
        raise FileExistsError(f"Output already exists: {archive}")
    if voice_runtime is not None:
        voice_runtime = voice_runtime.resolve(strict=True)
        required = ("silk/silk-decoder.exe", "whisper/whisper-cli.exe", "models/ggml-base.bin")
        if missing := [name for name in required if not (voice_runtime / name).is_file()]:
            raise FileNotFoundError(f"Incomplete voice runtime: {', '.join(missing)}")

    with tempfile.TemporaryDirectory(prefix="wechat-dsh-build-") as temp:
        staging = Path(temp) / "wechat-chat-export-dsh"
        shutil.copytree(
            PROJECT_ROOT / "skill" / "deepseek-harness", staging,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"),
        )
        runtime = staging / "runtime"
        shutil.copytree(PROJECT_ROOT / "src", runtime / "src",
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        for name in ("pyproject.toml", "THIRD_PARTY_NOTICES.md", "LICENSE"):
            shutil.copy2(PROJECT_ROOT / name, runtime / name)
        shutil.copytree(PROJECT_ROOT / "licenses", runtime / "licenses")
        if voice_runtime is not None:
            shutil.copytree(voice_runtime, runtime / "voice-runtime")
        staged_zip = Path(temp) / archive.name
        _zip_tree(staging, staged_zip, staging.name)
        output.mkdir(parents=True, exist_ok=True)
        with archive.open("xb") as target, staged_zip.open("rb") as source:
            shutil.copyfileobj(source, target)
    return archive


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--voice-runtime-dir", type=Path)
    args = parser.parse_args()
    print(build(args.output, args.voice_runtime_dir))
