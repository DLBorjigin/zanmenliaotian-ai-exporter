<div align="center">

<img src="docs/chat-export.png" width="88" alt="">

# 微信聊天记录 AI 导出工具

按聊天对象和日期导出微信记录，文字、图片、语音和文件可以分开保存。

**v1.0.18**　·　Windows 10 / 11 x64　·　默认本地处理

**[下载安装包](https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/latest)**　·　[安装步骤](#install)　·　[第一次导出](#first-export)　·　[如何更新](#update)　·　[常见问题](#faq)　·　[反馈](#feedback)

</div>

## 我该下载什么？

显然，用Codex就下载Codex版，用DeepSeek Harness就下载Harness版。

用电脑打开 **[下载页](https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/latest)**，往下翻到 **Assets（附件）**，按下表找对应的 ZIP。

| 用的软件 | v1.0.18 对应的安装包 | 解压后双击 |
| :--- | :--- | :--- |
| [Codex](#codex) | `wechat-chat-export-codex-v1.0.18-Windows.zip` | **双击安装.cmd** |
| [DeepSeek Harness](#deepseek-harness) | `wechat-chat-export-dsh-v1.0.18-Windows.zip` | **start.cmd** |

如果下载页显示的版本和这里不同，也可以参考下载页的说明。

<a name="install"></a>

## 安装步骤

右键下载好的ZIP，全部解压缩，打开解压出来的文件夹。请保留文件夹里的其他文件，在解压后的目录里操作。

### Codex

1. 确认电脑上已经能打开 Codex。双击 **`双击安装.cmd`**。
2. 等窗口显示 **微信聊天导出工具安装成功**，按任意键关闭窗口。
3. 完全退出 Codex，再重新打开，**新建一个对话**。直接在对话框里发需求即可。

### DeepSeek Harness

1. 先打开一次 DeepSeek Harness 桌面端。电脑需要 Python 3.11 或更新版本，并已安装 `cryptography`。
2. 把解压后的文件夹放到准备长期保留的位置，双击 **`start.cmd`**。安装后请保留这个文件夹。
3. 在任务栏右下角的托盘退出 Harness，重新打开。新建对话，选择 **微信本地导出**，输入 `/wechat-export`。看到本地选择窗口就可以开始了。

找不到 Python 或 Harness？[查看自定义安装路径和使用说明](skill/deepseek-harness/使用说明.md)。

<a name="first-export"></a>

## 第一次导出

先在电脑上登录自己的微信。第一次可以只导出某个聊天里一天的文字看看效果。

**用 Codex**，复制下面这句话，把群名和日期换成自己的。如果不想在对话中填写真实名称，可以先请它按会话编号让你选择。

```text
请用微信聊天导出工具，导出「项目组」2026 年 12 月 1 日的文字消息。
先告诉我有多少条，等我确认后再导出。完成后告诉我文件保存在哪里。
```

**用 Harness**，输入 `/wechat-export` 后，在弹出的本地窗口里选择账号、聊天、起止日期和文字类型。也可以双击解压目录里的 `open-export.cmd` 打开窗口。

核对账号、时间、数量和授权范围，确认无误再继续。导出完成后，按提示打开保存目录。

| 想看什么 | 打开哪个文件 |
| :--- | :--- |
| 聊天正文 | 解压记录 ZIP，用记事本打开 `transcript.md` |
| 图片、语音或文件 | 将 `*-records.zip` 和需要的附件 ZIP 解压到**同一个文件夹** |
| 给程序处理的数据 | 记录包里的 `messages.json` |

还可以[导出好友列表、将语音转成文字、使用离线档案](README.zh-CN.md)。完整发行包带有离线语音组件，语音转写在本机运行。

<a name="update"></a>

## 如何更新

**已经安装过旧版的朋友，直接安装新版即可，无需提前卸载，也无需删除已有的聊天记录和离线档案。**

前往 [下载页](https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/latest)，下载对应的最新版本并解压。

### 更新 Codex 版

1. 双击新版文件夹中的 `双击安装.cmd`。
2. 等待安装成功，安装程序会自动备份旧版。
3. 完全退出 Codex，重新打开并新建对话即可。

如果新版使用起来有问题，也可以双击 `双击恢复上一版本.cmd` 恢复旧版。

### 更新 DeepSeek Harness 版

1. 将新版解压到一个准备长期保留的文件夹中。
2. 双击新版文件夹中的 `start.cmd`，程序会自动更新原有配置。
3. 从任务栏右下角的托盘退出 Harness，重新打开即可。

请保留新版解压后的文件夹，确认新版可以正常使用后再自行清理旧版文件夹。

<a name="faq"></a>

## 常见问题

<details>
<summary><b>只有一堆文件夹，找不到安装文件？</b></summary>

如果看到 `src`、`tests` 和 `pyproject.toml`，你可能下载了源码。回到[下载页](https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/latest)，在 Assets 中找带 `codex` 或 `dsh` 的 ZIP。Windows 隐藏扩展名时，文件可能只显示为「双击安装」或「start」。

</details>

<details>
<summary><b>安装后没有反应，怎么判断是否装好了？</b></summary>

Codex 用户请新建对话，发送「请检查微信聊天导出工具是否已安装，只告诉我工具版本，不读取聊天记录」。如果安装窗口报错，保留最后几行错误提示。

Harness 用户请确认已选择「微信本地导出」。如果移动过解压目录，到新位置重新双击 `start.cmd`，再从托盘退出并重开 Harness。

</details>

<details>
<summary><b>导出成功了，去哪里找文件？</b></summary>

用 Codex 的话，直接在原对话里问「刚才的 ZIP 保存在哪里？」Harness 用户请看本地窗口最后显示的路径。若使用默认目录，把下面这行粘贴到文件资源管理器的地址栏，按回车。

```text
%LOCALAPPDATA%\WeChat AI Exporter\Exports
```

</details>

<details>
<summary><b>为什么有些语音或附件没导出来？</b></summary>

电脑上还没下载、已过期或无法匹配的附件可能缺失。先确认电脑微信能打开对应附件，再看[语音缺失排查](docs/FAQ.md)。请保留原始数据，避免清缓存。

</details>

[更多常见问题](docs/FAQ.md) · [详细使用说明](README.zh-CN.md) · [本版更新](docs/release-notes-v1.0.18.md)

<a name="feedback"></a>

## 隐私与反馈

只导出你有权处理的内容。工具默认在本机只读处理，导出的 ZIP 可直接阅读。**发给 AI、网盘或他人之前，请先检查内容。** [隐私说明](PRIVACY.md) · [安全问题](SECURITY.md)

依旧，有问题欢迎在这里[提交反馈](https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/issues/new/choose)，也可以发邮件到 [DulaanBorjigin@outlooks.com](mailto:DulaanBorjigin@outlooks.com)，或来小红书 **NLD721** 肘我。

为了获得准确的诊断，请告诉我你用的是Codex还是Harness、工具和微信的版本号、卡在哪一步，以及脱敏后的报错。请不要发聊天原文、数据库、密钥或完整私人路径。