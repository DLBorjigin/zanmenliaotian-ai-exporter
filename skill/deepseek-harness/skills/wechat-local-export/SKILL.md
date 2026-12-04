---
name: wechat-local-export
description: Open the private Windows exporter for authorized WeChat chats, contacts, or offline archives.
---

用户明确请求微信导出时，调用 `mcp__wechat__open_export`，参数只传 `operation`。聊天记录用 `chat`，联系人用 `contacts`，离线档案用 `archives`。每次请求打开一个窗口即可。

提示用户切换到本地窗口完成选择、授权和查看输出。会话名、联系人、日期、密钥和导出文件都在本地窗口使用。若工具返回 `window_opened` 或 `window_already_open`，报告窗口已打开，导出状态以本地窗口为准。
