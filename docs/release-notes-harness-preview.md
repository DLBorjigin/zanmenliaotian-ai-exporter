# DeepSeek Harness 桌面端 v1.0.17

基于微信聊天导出工具 v1.0.17，提供 Windows 上的 DeepSeek Harness 桌面端入口。两端共用导出程序。此包供桌面端用户使用。

## 本次更新

- 在 DeepSeek Harness 桌面端提供「微信本地导出」预设。支持按会话、时间和类型导出聊天记录，也可以导出联系人或使用已有加密档案。
- 一条 `/wechat-export` 指令可以填好聊天对象、时间和类型，在本机预览数量并确认。这个入口无需模型响应。
- 修复微信给同名缓存文件加编号后漏导的问题。导出前核对文件大小和消息记录中的校验值，复制后再校验一次。

## 安装和使用

1. 先打开一次官方 DeepSeek Harness 桌面应用。准备带 `cryptography` 的 Python 3.11 或更新版本。
2. 下载 `wechat-chat-export-dsh-v1.0.17-Windows.zip`，完整解压到长期保留的文件夹，双击 `start.cmd`。
3. 从托盘退出并重新打开 Harness，新建聊天时选择「微信本地导出」。
4. 输入下面的指令并在本地窗口核对范围。也可以双击包内的 `open-export.cmd`，逐项选择聊天对象和类型。

```text
/wechat-export 导出「项目组」从 12.1 23:00 到现在的所有文件
```

默认导出目录是 `%LOCALAPPDATA%\WeChat AI Exporter\Exports`。记录 ZIP 保留时间线和附件对应关系，附件 ZIP 按类型保存。详细步骤见包内的 `使用说明.md`。

此前已在 Windows、DeepSeek Harness Desktop 0.2.2-rc.5 和微信 4.2.0.53 上验证本地文件导出，自动测试覆盖编号文件匹配和校验失败。使用普通对话驱动模型的方式仍依赖所选模型的连接。

## 下载校验

`wechat-chat-export-dsh-v1.0.17-Windows.zip` 的 SHA-256 为

```text
53661f567b42e61b673e235e1f189091da82665c299c2bc0bf93caa93d645d1b
```
