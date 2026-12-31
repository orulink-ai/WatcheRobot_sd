# 各端发版入口与验证对齐

2027-01-01 00:10 CST (UTC+8) | orulink-wugui / Codex | 无 Issue | feat/release-alignment-20270101 | 本地验证完成，未提交

为 SD 打包管线补充离线分发前检查，覆盖实际上传的扁平文件与国内目录。本仓无独立模板，沿用 Workspace 规范。对照最新上游仓库与现有发布记录，保留各渠道授权边界。先做失败回归，再核对命令、跨平台行为和文档。禁止真实发布、打标、上传、提审或统一写回飞书。关联 Workspace、App、Desktop、ESP32、STM32、SD、SDK、OTA 签名仓同名本地分支。

## 2027-01-01 00:29 +08:00 · Codex · 双区 SD 资源只读验包

- 基于 main 68acc6a42。[资源管线](../../../../scripts/resource_pipeline.py)通过已有平台入口提供 verify-package，双区打包自动复核，另可用 [README](../../../../README.md) 中 resources:verify 只读复查。保持旧单区包路径。
- [回归](../../../../tests/test_resource_pipeline.py)先因命令缺失失败。后续红测复现漏检扁平签名副本和打包后没有执行完整核对。检查区域 URL、清单、整包、GIF、设备散文件和扁平上传集合，拒绝额外、缺失或篡改附件。签名副本仅做同一性检查，验签由独立流程完成。
- 隔离安装 requirements 后执行 python -m unittest discover -s tests，14 项通过。使用临时生成的资源，不联网拉素材、不签名、不上传。配套 Workspace 与签名仓同名分支。

## 关联档案

- [国内资源分发](../../2026-11-28/2026-11-28_182902_wugui_无Issue_国内资源分发/index.md)

## 2027-01-01 00:38 +0800 · orulink-wugui / Codex · 提交前复核

复核补充国内目录白名单、链接检查及签名副本一致性测试，防止递归上传夹带无关文件。隔离环境执行 python -m unittest discover -s tests，14 项通过，包含篡改、额外文件、链接与签名副本回归。 基线 origin/main（68acc6a）。已核对变更范围与凭证扫描，未发现新增认证材料。与上层资源构建和独立签名流程配套。摘要比对不能代替正式验签，未上传资源。 本次提交进入功能分支评审。
