# v1.0.16 上传步骤

仓库：https://github.com/DLBorjigin/zanmenliaotian-ai-exporter

1. 解压整套材料，打开 `01-仓库源码`。
2. 在 GitHub 仓库 Code 页面选择 Add file → Upload files。先上传根目录所有单独文件，
   再从仓库根目录依次上传 `.github`、`docs`、`licenses`、`scripts`、`skill`、`src`、`tests`、`vendor` 文件夹。
   每批提交一次，提交说明填 `Release v1.0.16 source`。不要上传外层 `01-仓库源码` 文件夹本身。
3. 检查 main 根目录 pyproject.toml 显示 `version = "1.0.16"`。
4. 打开 https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/new ，创建新 tag `v1.0.16`，Target 选更新后的 main。
5. 标题填 `微信聊天导出工具 v1.0.16`，正文复制本材料中的 `发布说明-v1.0.16.md`。
6. 只上传 `02-Release附件/微信聊天导出工具-v1.0.16-Windows.zip`，等上传完成再发布为 Latest。
7. 不上传 SHA256 文件、不上传整套材料 ZIP、不上传任何私人离线档案或聊天导出。

发布后检查 Assets 有 Windows ZIP，tag 对应源码版本正确。朋友下载 Windows ZIP，完整解压后双击安装。
GitHub 自动提供的 Source code ZIP 不包含完整离线语音组件。

朋友下载页：https://github.com/DLBorjigin/zanmenliaotian-ai-exporter/releases/latest
