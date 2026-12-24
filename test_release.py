import json
import hashlib
import io
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import tomllib
import unittest
import zipfile


PROJECT_ROOT = Path(__file__).resolve().parents[1]
VERSION = tomllib.loads((PROJECT_ROOT / "pyproject.toml").read_text("utf-8"))["project"]["version"]


class ReleaseTests(unittest.TestCase):
    @staticmethod
    def _fake_voice_runtime(root: Path) -> Path:
        runtime = root / "voice-runtime"
        for relative in (
            "silk/silk-decoder.exe", "whisper/whisper-cli.exe", "models/ggml-base.bin"
        ):
            path = runtime / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"test-runtime")
        return runtime

    def test_publish_kit_matches_release_embedded_source(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            project = root / "project"
            project.mkdir()
            for name in (".github", "docs", "licenses", "scripts", "skill", "src", "tests", "vendor"):
                shutil.copytree(PROJECT_ROOT / name, project / name)
            for name in (
                ".gitignore", "CONTRIBUTING.md", "LICENSE", "PRIVACY.md", "README.md",
                "README.zh-CN.md", "SECURITY.md", "THIRD_PARTY_NOTICES.md", "pyproject.toml",
            ):
                shutil.copy2(PROJECT_ROOT / name, project / name)
            other_version = ".".join(["0"] * 3)
            old_files = (
                f"docs/release-notes-v{other_version}.md",
                f"docs/RELEASE_NOTES_v{other_version}.md",
                f"docs/github-upload-v{VERSION}.md",
                f"docs/validation-v{other_version}.md",
                "history/legacy-root/cli.py",
                f"outputs/v{other_version}/old-release.zip",
            )
            for relative in old_files:
                old_file = project / relative
                old_file.parent.mkdir(parents=True, exist_ok=True)
                old_file.write_text("synthetic previous release", encoding="utf-8")

            output_parent = root / "publish"
            output_parent.mkdir()
            voice_runtime = self._fake_voice_runtime(root)
            built = subprocess.run(
                [sys.executable, str(project / "scripts" / "build_publish_kit.py"),
                 "--output-parent", str(output_parent),
                 "--voice-runtime-dir", str(voice_runtime)],
                cwd=project, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            kit = output_parent / f"v{VERSION}-upload"
            self.assertEqual({p.name for p in kit.iterdir()},
                             {"01-code", "02-release", "03-harness", "Release正文.md"})
            repository = kit / "01-code"
            bundle = kit / "02-release" / f"wechat-chat-export-codex-v{VERSION}-Windows.zip"
            harness = kit / "03-harness" / f"wechat-chat-export-dsh-v{VERSION}-Windows.zip"
            self.assertFalse(any(repository.rglob("*.zip")))
            self.assertTrue((repository / "docs/chat-export.png").is_file())
            self.assertEqual((kit / "Release正文.md").read_bytes(),
                             (repository / f"docs/release-notes-v{VERSION}.md").read_bytes())
            for asset in (bundle, harness):
                self.assertEqual(list(asset.parent.iterdir()), [asset])
                for document in (repository / "README.md", kit / "Release正文.md"):
                    self.assertIn(asset.name, document.read_text("utf-8"))
            with zipfile.ZipFile(harness) as dsh:
                self.assertEqual(dsh.read("wechat-chat-export-dsh/使用说明.md"),
                                 (repository / "skill/deepseek-harness/使用说明.md").read_bytes())
                self.assertIn("wechat-chat-export-dsh/start.cmd", dsh.namelist())
                self.assertIn("wechat-chat-export-dsh/runtime/voice-runtime/models/ggml-base.bin",
                              dsh.namelist())

            with zipfile.ZipFile(bundle) as outer:
                root = f"微信聊天导出工具-v{VERSION}/"
                self.assertEqual(outer.read(root + "开始使用.md"),
                                 (repository / "README.zh-CN.md").read_bytes())
                self.assertEqual(outer.read(root + f"发布说明-v{VERSION}.md"),
                                 (kit / "Release正文.md").read_bytes())
                self.assertFalse(any(n.endswith(".txt") for n in outer.namelist()))
                privacy = next(n for n in outer.namelist() if n.endswith("/PRIVACY.md"))
                self.assertEqual(outer.read(privacy), (repository / "PRIVACY.md").read_bytes())
                source_name = next(
                    name for name in outer.namelist()
                    if name.endswith("/wechat-ai-exporter-source.zip")
                )
                source_bytes = outer.read(source_name)
            with zipfile.ZipFile(io.BytesIO(source_bytes)) as source:
                archived = {
                    name.removeprefix("wechat-ai-exporter/"): hashlib.sha512(
                        source.read(name)
                    ).hexdigest()
                    for name in source.namelist()
                    if not name.endswith("/")
                }
            local = {
                path.relative_to(repository).as_posix(): hashlib.sha512(
                    path.read_bytes()
                ).hexdigest()
                for path in repository.rglob("*") if path.is_file()
            }
            self.assertEqual(archived, local)
            self.assertIn(f"docs/release-notes-v{VERSION}.md", archived)
            self.assertIn("docs/architecture.md", archived)
            for relative in old_files:
                self.assertNotIn(relative, archived)

    def test_homepage_navigation_and_installers(self) -> None:
        readme = (PROJECT_ROOT / "README.md").read_text("utf-8")
        anchors = set(re.findall(r'<a name="([^"]+)"', readme))
        anchors.update(title.lower().replace(" ", "-") for title in
                       re.findall(r"^#{1,6} (.+)$", readme, re.MULTILINE))
        links = re.findall(r"\]\(([^)]+)\)", readme)
        self.assertGreater(len(links), 0)
        for url in links:
            if url.startswith("#"):
                self.assertIn(url[1:], anchors)
            elif not url.startswith(("https://", "mailto:")):
                self.assertTrue((PROJECT_ROOT / url).is_file(), url)
        self.assertIn("双击安装.cmd", readme)
        self.assertIn("start.cmd", readme)
        self.assertIn(f"v{VERSION}", readme)
        self.assertIn("transcript.md", readme)
        self.assertIn("[如何更新](#update)", readme)

    def test_mixed_readme_version_stops_packaging(self) -> None:
        with tempfile.TemporaryDirectory() as temp:
            project = Path(temp) / "project"
            project.mkdir()
            for name in ("docs", "src", "skill", "scripts", ".github"):
                shutil.copytree(PROJECT_ROOT / name, project / name)
            for name in ("README.md", "README.zh-CN.md", "PRIVACY.md", "pyproject.toml"):
                shutil.copy2(PROJECT_ROOT / name, project / name)
            with (project / "README.zh-CN.md").open("a", encoding="utf-8") as doc:
                doc.write("\n# v" + ".".join(["0"] * 3) + "\n")
            result = subprocess.run(
                [sys.executable, "scripts/build_release.py", "--output", "release"],
                cwd=project, capture_output=True, timeout=30,
            )
            self.assertNotEqual(result.returncode, 0)
            self.assertIn(b"README.zh-CN.md: check release numbers", result.stderr)
            self.assertFalse(list((project / "release").glob("*.zip")))

    def test_self_contained_skill_release_starts_and_is_clean(self) -> None:
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            output = Path(temp) / "release"
            voice_runtime = self._fake_voice_runtime(Path(temp))
            built = subprocess.run(
                [sys.executable, str(project / "scripts" / "build_release.py"),
                 "--output", str(output),
                 "--voice-runtime-dir", str(voice_runtime)],
                cwd=project, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            skill_zip = output / "wechat-chat-export.zip"
            source_zip = output / "wechat-ai-exporter-source.zip"
            self.assertTrue(skill_zip.is_file())
            self.assertTrue(source_zip.is_file())
            self.assertTrue((output / "安装工具.ps1").is_file())
            self.assertTrue((output / "双击安装.cmd").is_file())
            self.assertTrue((output / "双击卸载.cmd").is_file())
            self.assertTrue((output / "双击恢复上一版本.cmd").is_file())
            self.assertTrue((output / "版本信息.json").is_file())
            self.assertTrue((output / f"发布说明-v{VERSION}.md").is_file())
            self.assertTrue((output / f"wechat-chat-export-codex-v{VERSION}-Windows.zip").is_file())
            self.assertFalse(list(output.glob("*.txt")))
            digest = hashlib.sha512(skill_zip.read_bytes()).hexdigest()
            self.assertIn(digest, (output / "安装工具.ps1").read_text("utf-8-sig"))
            with zipfile.ZipFile(skill_zip) as archive:
                names = archive.namelist()
                self.assertIn("wechat-chat-export/SKILL.md", names)
                self.assertIn(
                    "wechat-chat-export/runtime/src/wechat_ai_exporter/cli.py", names
                )
                self.assertIn(
                    "wechat-chat-export/runtime/voice-runtime/models/ggml-base.bin", names
                )
                self.assertFalse(any("VisualPrefetch" in name for name in names))
                self.assertFalse(any("__pycache__" in name or name.endswith(".pyc") for name in names))
                self.assertFalse(any("third_party_reference" in name for name in names))
                archive.extractall(Path(temp) / "unpacked")
            wrapper = Path(temp) / "unpacked" / "wechat-chat-export" / "scripts" / "wechat_export.py"
            run = subprocess.run(
                [sys.executable, str(wrapper), "doctor", "--json"],
                capture_output=True, text=True, timeout=20,
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            payload = json.loads(run.stdout)
            self.assertEqual(payload["status"], "runtime_ready")
            self.assertEqual(payload["version"], VERSION)
            self.assertTrue(payload["offline_voice_transcription"]["available"])
            info = json.loads((output / "版本信息.json").read_text(encoding="utf-8"))
            self.assertEqual(info["version"], VERSION)
            self.assertEqual(info["channel"], "stable")
            self.assertIn("4.1.13.12", info["live_validated_weixin_versions"])
            self.assertFalse(payload["network_required"])
            with zipfile.ZipFile(source_zip) as archive:
                license_name = "wechat-ai-exporter/licenses/Apache-2.0.txt"
                self.assertIn("wechat-ai-exporter/README.md", archive.namelist())
                self.assertIn("wechat-ai-exporter/PRIVACY.md", archive.namelist())
                self.assertIn(
                    "wechat-ai-exporter/.github/ISSUE_TEMPLATE/bug_report.yml",
                    archive.namelist(),
                )
                self.assertIn(license_name, archive.namelist())
                self.assertGreater(len(archive.read(license_name)), 10_000)

    @unittest.skipUnless(os.name == "nt", "PowerShell installer test requires Windows")
    def test_one_click_installer_update_restore_and_uninstall(self) -> None:
        project = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            output = root / "release"
            voice_runtime = self._fake_voice_runtime(root)
            built = subprocess.run(
                [sys.executable, str(project / "scripts" / "build_release.py"),
                 "--output", str(output),
                 "--voice-runtime-dir", str(voice_runtime)],
                cwd=project, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(built.returncode, 0, built.stderr)
            env = dict(os.environ)
            env["CODEX_HOME"] = str(root / "codex-home")
            install = output / "安装工具.ps1"
            for name in ("安装工具.ps1", "恢复上一版本.ps1", "卸载工具.ps1"):
                data = (output / name).read_bytes()
                self.assertTrue(data.startswith(b'\xef\xbb\xbf'), name)
                self.assertIn('param(', data.decode('utf-8-sig'))
            for name in ("install_skill.ps1", "restore_skill.ps1", "uninstall_skill.ps1"):
                self.assertTrue((project / 'scripts' / name).read_bytes().startswith(b'\xef\xbb\xbf'), name)
            for _ in range(2):
                run = subprocess.run(
                    ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                     "-File", str(install), "-Quiet"],
                    env=env, capture_output=True, text=True, timeout=30,
                )
                self.assertEqual(run.returncode, 0, run.stderr)
            skills = root / "codex-home" / "skills"
            current = skills / "wechat-chat-export"
            self.assertTrue((current / "SKILL.md").is_file())
            self.assertTrue(list(skills.glob("wechat-chat-export.backup-*")))

            restore = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(output / "恢复上一版本.ps1"), "-Quiet"],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(restore.returncode, 0, restore.stderr)
            self.assertTrue((current / "SKILL.md").is_file())

            tampered = root / "tampered" / "wechat-chat-export.zip"
            tampered.parent.mkdir()
            tampered.write_bytes((output / "wechat-chat-export.zip").read_bytes() + b"tampered")
            rejected = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(install), "-Package", str(tampered),
                 "-Quiet"],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertNotEqual(rejected.returncode, 0)
            self.assertTrue((current / "SKILL.md").is_file())

            uninstall = subprocess.run(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass",
                 "-File", str(output / "卸载工具.ps1"), "-Quiet"],
                env=env, capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(uninstall.returncode, 0, uninstall.stderr)
            self.assertFalse(current.exists())
            self.assertTrue(list(skills.glob("wechat-chat-export.removed-*")))


if __name__ == "__main__":
    unittest.main()
