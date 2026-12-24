"""Interactive Windows front end for the existing exporter commands."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime
import io
import json
import os
from pathlib import Path
import re
import sys
import tempfile


ADAPTER = Path(__file__).resolve().parent
SOURCE = ADAPTER / "runtime" / "src"
if not SOURCE.is_dir():
    SOURCE = ADAPTER.parents[1] / "src"
sys.path.insert(0, str(SOURCE))

from wechat_ai_exporter.chat_data import ChatDataError, parse_time_bound
from wechat_ai_exporter.cli import main as exporter
from wechat_ai_exporter.models import MessageKind


KINDS = dict(zip(MessageKind, ("文字", "图片", "视频", "语音", "文件", "表情", "链接", "系统", "未知"), strict=True))
KIND_LABELS = {label: kind.value for kind, label in KINDS.items()}
REQUEST_FORMAT = "导出「群名」从 12.1 23:00 到现在的所有文件"


class Cancelled(Exception):
    pass


class LocalError(Exception):
    pass


def cli(*arguments: str) -> dict:
    stdout, stderr = io.StringIO(), io.StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        code = exporter(list(arguments))
    if code:
        raise LocalError(stderr.getvalue().strip() or "这次操作未完成。")
    return json.loads(stdout.getvalue())


def yes(question: str) -> bool:
    return input(f"{question} [y/N] ").strip().casefold() in {"y", "yes"}


def confirm(question: str) -> None:
    if not yes(question):
        raise Cancelled


def display(value: str) -> str:
    return "".join(char for char in value if char.isprintable())


def choose(items: list, label, prompt: str):
    if not items:
        raise LocalError("没有符合条件的项目。")
    for i, item in enumerate(items, 1):
        print(f"{i:>3}. {display(label(item))}")
    while True:
        answer = input(f"{prompt}（回车取消） ").strip()
        if not answer:
            raise Cancelled
        if answer.isdecimal() and len(answer) <= len(str(len(items))) and 1 <= int(answer) <= len(items):
            return items[int(answer) - 1]
        print("请输入列表中的编号。")


def output_dir(*excluded: Path) -> Path:
    default = Path(os.environ["LOCALAPPDATA"]) / "WeChat AI Exporter" / "Exports"
    path = Path(input(f"保存目录（回车使用 {default}） ").strip().strip('"') or default)
    path = path.expanduser().resolve()
    if any(path.is_relative_to(root.resolve()) for root in (SOURCE.parent, ADAPTER, *excluded)):
        raise LocalError("请使用微信数据、档案和项目目录以外的保存位置。")
    return path


def active_account(*roles: str) -> dict:
    def candidates(report: dict) -> list[dict]:
        return [
            account for account in report["accounts"]
            if account["layout"] == "weixin-4" and account["freshness"] == "active"
            and all(account["database_role_counts"][role] > 0 for role in roles)
        ]

    report = cli("discover", "--show-paths", "--json")
    if not any(item["running"] for item in report["installations"]):
        raise LocalError("请先在微信登录要导出的本人账号，再打开导出窗口。")
    accounts = candidates(report)
    if not accounts and yes("在常用位置没有找到账号，是否只读扫描本机固定磁盘？"):
        accounts = candidates(cli("discover", "--show-paths", "--scan-fixed-drives", "--json"))
    if not accounts:
        raise LocalError("未找到支持的活跃微信账号。请确认已登录并查看微信的存储位置。")
    account = choose(
        accounts, lambda item: f"{item['account_root']}  最近更新 {item['last_database_update_utc']}",
        "请选择本人账号",
    )
    for role in ("session", "contact"):
        if role in roles and account["database_role_counts"][role] != 1:
            raise LocalError(f"选中账号有多个 {role} 数据库，无法安全确定数据源。")
    return account


def database_args(account: dict) -> list[str]:
    plan = account["database_plan"]
    return [
        f"--session-database={plan['session'][0]}",
        f"--contact-database={plan['contact'][0]}",
        *[f"--message-database={path}" for path in plan["message"]],
    ]


def request_bound(value: str, now: datetime, *, end: bool = False) -> str:
    if end and value == "现在":
        return now.isoformat(timespec="seconds")
    value = value.replace("：", ":")
    if match := re.fullmatch(r"(\d{1,2})[./月](\d{1,2})日?(.*)", value):
        month, day, time = match.groups()
        value = f"{now.year}-{int(month):02}-{int(day):02}{time}"
    if end and re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        value += "T23:59:59"
    elif end and re.fullmatch(r"\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}", value):
        value += ":59"
    parse_time_bound(value)
    return value


def parse_request(request: str, now: datetime | None = None) -> tuple[str, str, str, set[str]]:
    match = re.fullmatch(
        r'(?:请(?:帮我)?)?导出\s*(?:群聊\s*)?(?:「(?P<quoted>[^」]+)」|(?P<name>.+?))'
        r'\s*(?:中|里)?\s*从\s*(?P<start>.+?)\s*到\s*(?P<end>.+?)\s*的\s*(?:所有|全部)?\s*(?P<types>.+)',
        request.strip(),
    )
    if not match:
        raise LocalError(f"请参照这个格式输入一条指令。{REQUEST_FORMAT}")
    group = match.group("quoted") or match.group("name")
    types = [label.strip() for label in re.split(r"[、,，]|和|及", match.group("types"))]
    if not all(label in KIND_LABELS for label in types):
        raise LocalError("请写明消息类型，例如文件、图片或文字。")
    now = now or datetime.now().astimezone()
    start = request_bound(match.group("start").strip(), now)
    end = request_bound(match.group("end").strip(), now, end=True)
    if parse_time_bound(start) > parse_time_bound(end):
        raise LocalError("开始时间晚于结束时间。跨年范围请写明年份。")
    return group.strip(), start, end, {KIND_LABELS[label] for label in types}


def selection(conversations: list[dict], default_kinds: str) -> tuple[list[str], set[str]]:
    keyword = input("输入会话名的一部分筛选，或回车查看会话。 ").strip().casefold()
    matches = [row for row in conversations if keyword in row["display_name"].casefold()]
    conversation = choose(
        matches,
        lambda row: f"{row['display_name']}  [{row['type']}, {row['id']}]",
        "选择要导出的会话",
    )
    start = input("开始时间，如 2026-08-01 09:00，回车表示不限。 ").strip()
    end = input("结束时间，如 2026-08-03 18:00，回车表示不限。 ").strip()
    if len(end) == 10:
        end += "T23:59:59"
    start_ts, end_ts = parse_time_bound(start), parse_time_bound(end)
    if start_ts is not None and end_ts is not None and end_ts < start_ts:
        raise LocalError("结束时间早于开始时间。")
    print("消息类型 " + "，".join(f"{kind}（{label}）" for kind, label in KINDS.items()))
    entered = input(f"用逗号分隔消息类型，回车使用 {default_kinds}。 ").strip()
    kinds = {kind.strip().casefold() for kind in (entered or default_kinds).replace("，", ",").split(",")}
    if not kinds <= KINDS.keys():
        raise LocalError("含有未知消息类型，请使用上面列出的名称。")
    return scope_arguments(conversation, start, end, kinds), kinds


def scope_arguments(conversation: dict, start: str, end: str, kinds: set[str]) -> list[str]:
    arguments = [f"--conversation-id={conversation['id']}", f"--include={','.join(sorted(kinds))}"]
    if start:
        arguments.append(f"--start={start}")
    if end:
        arguments.append(f"--end={end}")
    print(f"会话 {display(conversation['display_name'])}，时间 {start or '不限'} 至 {end or '不限'}。")
    return arguments


def request_selection(conversations: list[dict], request: tuple[str, str, str, set[str]]) -> tuple[list[str], set[str]]:
    name, start, end, kinds = request
    matches = [row for row in conversations if row["display_name"] == name]
    if not matches:
        raise LocalError("没找到完全同名的会话。可以重新运行 /wechat-export 并按关键词搜索。")
    conversation = matches[0] if len(matches) == 1 else choose(
        matches, lambda row: f"{row['display_name']}  [{row['type']}, {row['id']}]",
        "有同名会话，请选择要导出的会话",
    )
    return scope_arguments(conversation, start, end, kinds), kinds


def report_export(result: dict) -> None:
    if "message_count" in result:
        print(f"已导出 {result['message_count']} 条消息。")
    print(f"本地导出包 {result['archive']}")
    for category, value in result.get("asset_archives", {}).items():
        path = value["path"] if isinstance(value, dict) else value
        print(f"{category} 附件包 {path}")
    print("记录包中的 manifest.json 包含分类统计、附件映射和不可用状态。")
    voice = result.get("voice_diagnostics")
    if voice:
        print(f"语音库可查询 {voice['databases_searchable']} 个，已选择 {voice['databases_supplied']} 个。"
              f"已导出语音 {voice['counts_by_status'].get('packaged', 0)}/{voice['audio_messages']} 条。")
        print("如需反馈，仅提供记录包内的 voice-diagnostics.json 统计文件。")


def chat(doctor: dict, request: str = "") -> None:
    parsed = parse_request(request) if request else None
    account = active_account("message", "session", "contact")
    confirm("允许对以上账号所选数据库执行现有的只读解锁流程，并在此窗口查看会话名和数量？")
    access = ["--confirm-read-process-memory", "--confirm-private-metadata", "--json"]
    with tempfile.TemporaryDirectory(prefix="wechat-dsh-") as temp:
        source = [
            *database_args(account), f"--snapshot-dir={Path(temp) / 'snapshots'}",
            f"--work-dir={Path(temp) / 'work'}", *access,
        ]
        catalog = cli(
            "catalog-preview-auto-key", *source, "--confirm-count-query", "--limit-conversations=5000",
        )
        if catalog["conversation_limit_reached"]:
            print(f"会话列表显示前 {catalog['returned_count']} 项，共 {catalog['conversation_count']} 项。")
        if parsed:
            args, kinds = request_selection(catalog["conversations"], parsed)
        else:
            args, kinds = selection(catalog["conversations"], "text,image,video,audio,file,link")
        preview = cli("selection-preview-auto-key", *source, *args, "--confirm-count-query")
        counts = preview["counts_by_kind"]
        print("数量预览 " + "，".join(f"{KINDS[kind]} {counts.get(kind, 0)}" for kind in sorted(kinds)))
        if kinds.intersection({"file", "link"}) and preview.get("ambiguous_link_or_file_count"):
            print("部分文件和链接需要按正文分类，最终数量以导出结果为准。")
        print("预览可能包含跨库重复记录。最终数量以导出清单为准。")
        confirm("允许读取以上范围的消息正文并导出？")
        destination = output_dir(Path(account["data_root"]))
        extras = chat_asset_args(account, kinds, doctor)
        report_export(cli(
            "export-auto-key", *source, *args, f"--output-dir={destination}", *extras,
            "--confirm-selection", "--confirm-read-message-bodies",
        ))


def chat_asset_args(account: dict, kinds: set[str], doctor: dict) -> list[str]:
    if not kinds.intersection({"image", "video", "file", "emoticon", "audio"}):
        return []
    if not yes("复制选定消息的附件到导出包？"):
        return []
    args = ["--include-assets", "--confirm-copy-attachments", f"--account-root={account['account_root']}"]
    if "image" in kinds and yes("允许使用现有的只读流程解锁选中的新版图片？"):
        args.append("--confirm-image-key-discovery")
    if "video" in kinds:
        mode = choose(
            ["original", "thumbnail", "both"],
            {"original": "原视频", "thumbnail": "仅视频封面", "both": "原视频与封面"}.__getitem__,
            "选择视频附件类型",
        )
        args.append(f"--video-asset={mode}")
    if "audio" in kinds:
        voice = account["database_plan"]["voice_media"]
        if voice and yes(f"允许只读查找当前账号的语音库（共 {len(voice)} 个）？"):
            if len(voice) > 1 and not yes("查询全部语音库？选 N 可只查一个库，可能漏掉历史语音。"):
                voice = [choose(voice, str, "选择语音数据库")]
            args.extend(f"--voice-media-database={database}" for database in voice)
            args.append("--confirm-voice-media-database")
            if yes("对所选语音在本机离线转写？"):
                if not doctor["offline_voice_transcription"]["available"]:
                    print("缺少离线转写组件。此次仍可复制原语音。")
                else:
                    args.extend(("--transcribe-audio", "--confirm-transcribe-audio"))
                    if yes("语音含多种语言，需要自动检测？"):
                        args.append("--transcription-language=auto")
    if "emoticon" in kinds and yes("允许联网补全已选且本机缺失的表情？"):
        args.extend(("--allow-remote-media-download", "--confirm-remote-media-download"))
    if yes("把所选附件合并进记录包？默认分种类打包。"):
        args.append("--embed-assets")
    return args


def contacts() -> None:
    account = active_account("contact")
    scope = "all" if yes("导出包括非好友在内的全部本地缓存联系人？默认只导出本地好友标记记录。") else "friends"
    confirm("允许对所选账号的联系人库执行现有只读解锁流程并导出此范围？")
    destination = output_dir(Path(account["data_root"]))
    report_export(cli(
        "export-contacts-auto-key", f"--contact-database={account['database_plan']['contact'][0]}",
        f"--scope={scope}", f"--output-dir={destination}",
        "--confirm-read-process-memory", "--confirm-export-contacts",
    ))


def archive_path(root: Path, default: Path | None = None) -> Path:
    hint = default or root
    answer = input(f"已有或新建档案的完整目录（回车使用 {hint} 或从中选择） ").strip().strip('"')
    if answer:
        return Path(answer).expanduser().resolve()
    if default:
        return default
    folders = sorted(path for path in root.iterdir() if (path / "CURRENT").is_file()
                     and ".removed-" not in path.name) if root.is_dir() else []
    return choose(folders, lambda path: path.name, "选择档案")


def archives() -> None:
    root = Path.home() / "Documents" / "WeChat Offline Archives"
    action = choose(
        ["export", "list", "info", "history", "create", "update", "remove"],
        {
            "export": "从已有档案导出", "list": "列出档案内的会话", "info": "查看档案信息",
            "history": "查看历史版本", "create": "登录后建立加密档案",
            "update": "登录后更新加密档案", "remove": "从列表可恢复地移除档案",
        }.__getitem__,
        "选择档案操作",
    )
    if action in {"create", "update"}:
        account = active_account("message", "session", "contact")
        path = archive_path(root, root / account["id"])
        if path.resolve().is_relative_to(SOURCE.parent):
            raise LocalError("请在项目目录以外保存私人档案。")
        label = input("档案显示名称（可留空） ").strip() or account["id"]
        confirm("允许现有只读解锁流程，并在本机保存该账号的完整加密数据库档案？")
        options = ["--include-assets"] if yes("也保存本机已有附件和图片解码信息？") else []
        result = cli(
            f"archive-{action}", f"--archive={path}", f"--label={label}",
            f"--account-root={account['account_root']}", *database_args(account), *options,
            *[f"--voice-media-database={db}" for db in account["database_plan"]["voice_media"]],
            "--confirm-read-process-memory", "--confirm-save-private-archive", "--json",
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    path = archive_path(root)
    base = [f"--archive={path}", "--json"]
    if action in {"info", "list", "export"}:
        generation = input("历史版本编号（回车使用最新版本） ").strip()
        if generation:
            base.append(f"--generation={generation}")
    if action == "remove":
        confirm(f"从列表中移除 {path}？现有档案会改名保留，可恢复。")
        base.append("--confirm-remove")
    if action in {"list", "export"}:
        confirm(f"允许读取此本地档案 {path}？")
        base.append("--confirm-read-archive")
    if action != "export":
        print(json.dumps(cli(f"archive-{action}", *base), ensure_ascii=False, indent=2))
        return
    catalog = cli("archive-list", *base)
    args, kinds = selection(catalog["conversations"], ",".join(KINDS))
    confirm("允许读取此档案中以上范围的消息正文并导出？")
    if kinds.intersection({"image", "video", "file", "emoticon", "audio"}) and yes("复制选定消息已有的档案附件？"):
        args.append("--include-assets")
    report_export(cli("archive-export", *base, *args, f"--output-dir={output_dir(path)}"))


def run(operation: str, request: str = "") -> None:
    print("微信本地导出")
    print("请在此窗口完成选择和授权。可以按 Ctrl+C 取消。\n")
    doctor = cli("doctor", "--json")
    if not doctor["aes_backend_available"]:
        raise LocalError("当前 Python 缺少 cryptography。请在启动器中选择含此依赖的 Python。")
    if operation == "chat":
        chat(doctor, request)
    elif operation == "contacts":
        contacts()
    elif operation == "archives":
        archives()
    else:
        raise LocalError("未知操作。")


def main() -> None:
    operation = sys.argv[1:2]
    flags = sys.argv[2:]
    if os.name != "nt" or not operation or flags not in ([], ["--request-stdin"]):
        raise SystemExit(2)
    request = ""
    if flags:
        data = sys.stdin.buffer.read(2049)
        if not data or len(data) > 2048:
            raise SystemExit(2)
        request = data.decode("utf-8")
    # MCP starts this process with all inherited streams disconnected.
    original_stdin = sys.stdin
    with (
        open("CONIN$", "r", encoding="utf-8") as console_in,
        open("CONOUT$", "w", encoding="utf-8", buffering=1) as console_out,
        redirect_stdout(console_out),
        redirect_stderr(console_out),
    ):
        sys.stdin = console_in
        try:
            try:
                run(operation[0], request)
            except (Cancelled, KeyboardInterrupt, EOFError):
                print("\n已取消。")
            except (LocalError, ChatDataError, OSError) as exc:
                print(f"\n操作失败。{exc}")
            try:
                input("\n按回车关闭此窗口。")
            except (KeyboardInterrupt, EOFError):
                pass
        finally:
            sys.stdin = original_stdin


if __name__ == "__main__":
    main()
