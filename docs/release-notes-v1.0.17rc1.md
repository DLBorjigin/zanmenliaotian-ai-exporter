# v1.0.17rc1 语音导出修复试用版

此包供 Windows 用户验证语音导出问题。随附的《开始使用》保留 v1.0.16 的通用说明。安装后可用 doctor 或 --version 核对试用版号。

## 复测步骤

1. 完整解压外层 ZIP，双击「双击安装.cmd」。安装时会备份现有版本。完成后重新打开 Codex，新建对话。
2. 登录原来的电脑微信账号。先选择一小段有缺失的日期，使用当前账号导出，避开之前生成的离线档案。
3. 可以直接说「请用微信导出工具核对版本，用当前电脑微信导出我与某联系人指定日期内的语音和原始附件。列出该账号发现的语音库数量，在我确认后查询全部语音库，先不转写。导出后告诉我发现、选用、可查询的库数以及成功和缺失的条数。」
4. 语音库应按当前账号的 database_plan.voice_media 逐一确认。调用 export-auto-key 时，每个获准的库分别使用一次 --voice-media-database，保留附件和语音库确认选项。只有获得授权的库会被打开。没有选全时，请先核对范围再复测。
5. 默认记录 ZIP 和音频 ZIP 分开保存。若样本正确，可扩大日期范围。请保留原始数据，勿清缓存或反复迁移。

## 如何反馈

在包含语音和附件的记录 ZIP 根目录找到 voice-diagnostics.json。文件只包含版本、数据库数量、各库结构状态、行数和命中统计，以及语音数量和分类统计。只需提供这一个文件。无需发送记录 ZIP、manifest.json、聊天内容、路径、数据库或密钥。若导出直接报错且没有生成记录包，请只反馈出错步骤和脱敏后的错误文字。

- databases_discovered、databases_supplied、databases_searchable 依次表示发现、选用、结构可查的语音库数量。离线档案或单独数据库导出无法推断当前电脑的库总数时，发现数为 null。
- matched_messages 按库计数，同一语音可能命中多个库。成功总数看 counts_by_status 中的 packaged。
- voice_search_incomplete 或 voice_database_not_selected 表示查询范围不全。voice_schema_incomplete 表示有库缺少所需表或字段。
- voice_id_missing 表示消息缺少可靠的匹配编号。ambiguous_voice_match 表示同时匹配到不同内容。为避免误发，均跳过附件。
- voice_data_missing 表示匹配记录里没有有效的二进制内容。not_found 表示当前查询未找到匹配项，无法单凭此结果判断是否联网播放或迁移丢失。

本版未在反馈者的真实微信环境中验证，不保证补回电脑端缺少或工具暂不能识别的音频。没有新增联网语音下载功能。
