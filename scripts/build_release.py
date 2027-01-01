from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import tempfile
import tomllib
import zipfile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_DIRECTORIES = (
    ".github", "docs", "licenses", "scripts", "skill", "src", "tests", "vendor",
)
REPOSITORY_FILES = (
    ".gitignore", "CONTRIBUTING.md", "LICENSE", "PRIVACY.md", "README.md",
    "README.zh-CN.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "pyproject.toml",
)


def codex_filename(version: str) -> str:
    return f"wechat-chat-export-codex-v{version}-Windows.zip"


def harness_filename(version: str) -> str:
    return f"wechat-chat-export-dsh-v{version}-Windows.zip"


def check_release_version(version: str) -> None:
    """Catch mixed versions before writing a Windows distribution."""
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError(f"Expected a stable release version, got {version!r}")
    current_files = (
        "README.md", "README.zh-CN.md", "PRIVACY.md", "docs/FAQ.md",
        f"docs/release-notes-v{version}.md",
        "skill/deepseek-harness/使用说明.md",
        "skill/wechat-chat-export/references/offline-archives.md",
        ".github/ISSUE_TEMPLATE/bug_report.yml",
    )
    expected = {
        "src/wechat_ai_exporter/__init__.py": f'__version__ = "{version}"',
        "skill/deepseek-harness/bridge.py": f'"version": "{version}"',
    }
    for name in ("README.md", f"docs/release-notes-v{version}.md"):
        text = (PROJECT_ROOT / name).read_text("utf-8-sig")
        for filename in (codex_filename(version), harness_filename(version)):
            if filename not in text:
                raise ValueError(f"{name}: missing {filename}")
    if not (PROJECT_ROOT / "docs/chat-export.png").is_file():
        raise FileNotFoundError("Missing README icon: docs/chat-export.png")
    for name, token in expected.items():
        if token not in (PROJECT_ROOT / name).read_text("utf-8-sig"):
            raise ValueError(f"{name}: missing {token}")
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)", version)
    current_key = tuple(int(part) for part in match.groups()) if match else None
    for name in current_files:
        text = (PROJECT_ROOT / name).read_text("utf-8-sig")
        versions = set(re.findall(
            r"(?<![\d.])(?:v|例如 |(?=1\.0\.))(\d+\.\d+\.\d+(?:-?(?:rc|alpha|beta|preview)[.\d]*)?)(?!\d|\.\d)",
            text, re.IGNORECASE,
        ))
        allowed = {version}
        if current_key is not None and name == f"docs/release-notes-v{version}.md":
            for value in versions:
                value_match = re.match(r"(\d+)\.(\d+)\.(\d+)", value)
                if value_match and tuple(int(part) for part in value_match.groups()) < current_key:
                    allowed.add(value)
        if versions - allowed:
            raise ValueError(f"{name}: check release numbers {sorted(versions)} against {version}")


def copy_source_tree(destination: Path, version: str) -> None:
    public_docs = {
        "architecture.md", "COMPATIBILITY.md", "FAQ.md", "chat-export.png",
        f"release-notes-v{version}.md",
    }

    def ignored(directory: str, names: list[str]) -> set[str]:
        if Path(directory) == PROJECT_ROOT / "docs":
            return set(names) - public_docs
        return {name for name in names if name == "__pycache__" or name.endswith(".pyc")}

    destination.mkdir(parents=True)
    for name in REPOSITORY_DIRECTORIES:
        shutil.copytree(PROJECT_ROOT / name, destination / name, ignore=ignored)
    for name in REPOSITORY_FILES:
        shutil.copy2(PROJECT_ROOT / name, destination / name)


def _zip_tree(root: Path, destination: Path, prefix: str = "") -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(destination, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in sorted(root.rglob("*")):
            if not path.is_file() or "__pycache__" in path.parts or path.suffix == ".pyc":
                continue
            relative = path.relative_to(root)
            archive.write(path, Path(prefix) / relative)


def build(output: Path, voice_runtime: Path | None = None) -> list[Path]:
    output = output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    project_metadata = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text(encoding="utf-8"))
    version = project_metadata["project"]["version"]
    check_release_version(version)
    with tempfile.TemporaryDirectory(prefix="wechat-export-release-") as temp:
        staging = Path(temp)
        skill_stage = staging / "wechat-chat-export"
        shutil.copytree(PROJECT_ROOT / "skill" / "wechat-chat-export", skill_stage)
        runtime = skill_stage / "runtime"
        shutil.copytree(PROJECT_ROOT / "src", runtime / "src")
        shutil.copy2(PROJECT_ROOT / "pyproject.toml", runtime / "pyproject.toml")
        shutil.copy2(PROJECT_ROOT / "THIRD_PARTY_NOTICES.md", runtime / "THIRD_PARTY_NOTICES.md")
        shutil.copytree(PROJECT_ROOT / "licenses", runtime / "licenses")
        if voice_runtime is not None:
            voice_runtime = voice_runtime.resolve(strict=True)
            required = (
                voice_runtime / "silk" / "silk-decoder.exe",
                voice_runtime / "whisper" / "whisper-cli.exe",
                voice_runtime / "models" / "ggml-base.bin",
            )
            missing = [str(path) for path in required if not path.is_file()]
            if missing:
                raise FileNotFoundError("Incomplete voice runtime: " + ", ".join(missing))
            shutil.copytree(voice_runtime, runtime / "voice-runtime")
        skill_zip = output / "wechat-chat-export.zip"
        _zip_tree(skill_stage, skill_zip, "wechat-chat-export")

        source_stage = staging / "wechat-ai-exporter"
        copy_source_tree(source_stage, version)
        source_zip = output / "wechat-ai-exporter-source.zip"
        _zip_tree(source_stage, source_zip, "wechat-ai-exporter")

    readme = output / "开始使用.md"
    shutil.copy2(PROJECT_ROOT / "README.zh-CN.md", readme)
    release_notes = output / f"发布说明-v{version}.md"
    shutil.copy2(PROJECT_ROOT / "docs" / f"release-notes-v{version}.md", release_notes)
    script_names = {
        "install_skill.ps1": "安装工具.ps1",
        "install_skill.cmd": "双击安装.cmd",
        "uninstall_skill.ps1": "卸载工具.ps1",
        "uninstall_skill.cmd": "双击卸载.cmd",
        "restore_skill.ps1": "恢复上一版本.ps1",
        "restore_skill.cmd": "双击恢复上一版本.cmd",
    }
    copied_scripts = []
    for source_name, release_name in script_names.items():
        destination = output / release_name
        source = PROJECT_ROOT / "scripts" / source_name
        if source.suffix == ".ps1":
            # Windows PowerShell 5.1 otherwise interprets Chinese as ANSI.
            script = source.read_text(encoding="utf-8-sig")
            if source_name == "install_skill.ps1":
                if script.count("__SKILL_SHA512__") != 1:
                    raise ValueError("Missing or duplicate installer digest placeholder")
                with skill_zip.open("rb") as stream:
                    digest = hashlib.file_digest(stream, "sha512").hexdigest()
                script = script.replace("__SKILL_SHA512__", digest)
            destination.write_text(script, encoding="utf-8-sig", newline="\r\n")
        elif source.suffix == ".cmd":
            destination.write_text(source.read_text(encoding="utf-8-sig"),
                                   encoding="utf-8", newline="\r\n")
        else:
            shutil.copy2(source, destination)
        copied_scripts.append(destination)
    release_info = output / "版本信息.json"
    release_info.write_text(json.dumps({
        "product": "wechat-ai-exporter",
        "version": version,
        "channel": "stable",
        "platform": "Windows 10/11 x64",
        "skill_name": "wechat-chat-export",
        "network_required": False,
        "optional_network_media_download": True,
        "offline_voice_transcription_bundled": voice_runtime is not None,
        "voice_transcription_engine": "whisper.cpp" if voice_runtime else None,
        "voice_transcription_model": "ggml-base multilingual" if voice_runtime else None,
        "wechat_process_modified": False,
        "native_hook_bundled": False,
        "offline_archives_available": True,
        "offline_archive_protection": "AES-256-GCM / Windows current-user DPAPI",
        "live_validation_scope": "prior adapter validation only",
        "voice_fix_live_validated": False,
        "live_validated_weixin_versions": ["4.1.12.55", "4.1.13.12", "4.1.13.65", "4.1.15.13", "4.1.15.55", "4.1.15.56", "4.2.0.53", "4.2.1.57"],
        "additional_read_only_adapters": ["4.1.10"],
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    privacy = output / "PRIVACY.md"
    shutil.copy2(PROJECT_ROOT / "PRIVACY.md", privacy)
    primary = [skill_zip, source_zip, readme, privacy, release_notes, release_info, *copied_scripts]
    bundle = output / codex_filename(version)
    with zipfile.ZipFile(bundle, "w", compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for path in primary:
            archive.write(path, Path(f"微信聊天导出工具-v{version}") / path.name)
    return [bundle, *primary]


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--voice-runtime-dir", type=Path)
    args = parser.parse_args()
    for artifact in build(args.output, args.voice_runtime_dir):
        print(artifact)
