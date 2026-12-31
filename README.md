# WatcheRobot_sd

本仓库管理 WatcheRobot 官方 SD 资源的格式、校验和版本发布，不包含 ESP32 固件，也不再生成桌面端产物。官方资源从飞书「数据表加嘴」生成后按发行区域发布到 GitHub Releases 或火山引擎广州 orulink 桶；设备包与移动端三语目录共用同一版本号及 SHA-256 清单。

## 目录职责

```text
official/source/                  飞书原始 GIF、动作、音效和记录快照
official/device-input/sound/      转码后的 24 kHz 单声道 PCM
official/mobile/                  当前版本的移动端三语目录和原始动态 GIF
official/releases/index.json      已发布版本索引
schemas/                          对外 JSON Schema
config/resource-policy.json       硬件参数、大小上限（128 MiB）和固定状态
scripts/                          单一 EFC 打包校验管线（resource_pipeline.py / efc_codec.py / anim_efc_segmenter.py）
build/current/bundle/             当前设备包，构建产物，不入 Git
dist/vX.Y.Z/                      GLOBAL 版本资源和 GitHub 清单
dist/cn/WatcherRobot/sd/           CN 版本资源、latest.json 和 releases.json
```

## 飞书字段映射

每条飞书记录对应一个官方表情：

| 飞书字段 | 生成字段 | 用途 |
| --- | --- | --- |
| 文本，如 `watcher-聆听` | `source_label` / `display_names.zh-Hans` | 保留原始标签与中文显示名 |
| 对应英文 | `resource_id` / `display_names.en` | 协议调用键（如 `listening`）与英文显示名 |
| 对应日文 | `display_names.ja` | 日文显示名（缺失时回退英文） |
| GIF文件 | `animation` | 编码为 EFC `animpack-v3` 与移动端预览 GIF |
| 动作2.0 | `action` | 可选动作 JSON（归一化舵机限位） |
| 音效MP3 | `sound` | 可选 24 kHz 单声道 PCM 音效 |
| 飞书记录 ID | `source_record_id` | 保证源记录与产物一一对应 |

`resource_id` 必须符合 `^[a-z][a-z0-9_]{0,22}$`。

## SD 卡根目录布局（Layout Revision 3）

```text
/sdcard/
  anim/<id>.animpack
  actions/<id>.json
  sfx/<id>.pcm
  catalog.json
  fixed_states.json
  resource_manifest.json
```

发布包 `watche-sd-resources-vX.Y.Z.tar.gz` 内部结构即最终 SD 卡根目录结构。所有转码、压缩与 Schema 校验在发版阶段完成；烧录脚本和桌面端读卡器只负责校验清单哈希、清空 SD 卡（保留系统目录）并直接解压写入根目录。

## 硬件格式（单一当前标准）

- 动画：EFC 分段压缩 `animpack-v3`（206×206，RGB565 大端字节序，循环回绕自适应分段预算 `200/145/280 KiB`，单段 `<= 2 MiB`，禁止预测器模式）。`build` 默认启用 RGB565 `(1,2,1)` 无漂移时域死区去噪与连续重复帧折叠（总时长守恒），并在 `resource_manifest.json` 的 `compatibility.animation.conditioning` 记录参数供 `validate` 对齐回环校验；需严格逐像素无损时可传 `--deadband 0,0,0 --no-fold-duplicates`。
- 音效：无文件头 `pcm_s16le`，24000 Hz、单声道、16 bit。
- 动作：`firmware-action-json-v1`，构建时完成舵机安全范围归一化。
- 固定状态：`boot`、`standby`、`listening`、`thinking`、`speaking`、`processing`、`error`、`upgrade`。
- SPIFFS 仍是固件硬件救援资源；SD 缺失或资源损坏时回退 `/spiffs/` 单帧救援。

## 移动端产物

```text
mobile_catalog.json
mobile/gif/<resource_id>.gif
```

移动端目录记录三语 `display_names`、设备 `image_name`、可选 `action_file` / `sound_file`、文件大小和 SHA-256。

## 交付前只读复核

在本仓运行 `npm run resources:verify -- --version v0.1.2 --dist-root dist`，将版本替换为待验版本。平台分发器调用同名 Shell 或 PowerShell 入口的 `verify-package`。退出码 0 表示校验通过并输出整卡包 SHA-256，1 表示输入或内容异常，2 表示参数错误。只读模式不重建、不签名、不上传，不改变 latest。

核对 GLOBAL、CN 版本目录中同一版本的区域 URL、整卡包、移动目录和 GIF、增量文件及 GitHub 扁平附件集合。国内上传会递归读取版本目录，因此拒绝未列出的额外文件、符号链接和非普通文件，仅额外允许清单签名附件。要求具有 device_files 的双区包，不用于旧版整卡单包。该检查不代替签名验证或公网下载验收。双区打包完成时自动调用相同的复核逻辑。若已生成 GLOBAL 的设备清单签名，嵌套文件和 GitHub 扁平副本必须同时存在、非空且内容一致。仅比对副本，签名有效性由签名工作流单独校验。

## 本地校验

```powershell
python -m pip install -r requirements.txt
./scripts/resource-pipeline.ps1 build --version v0.1.1
./scripts/resource-pipeline.ps1 validate
./scripts/resource-pipeline.ps1 package --version v0.1.1
python -m unittest discover -s tests -v
```


macOS/Linux 使用同名 `scripts/resource-pipeline.sh` 和相同的参数。后续发布在 package 时传入 `--cn-index previous-releases.json` 合并已有的国内版本。package 只生成文件。正式发布由授权人员在独立签名仓分两阶段完成，先 stage，验收后 promote 相同版本。国内从 v0.1.0 开始发布。

CN 与 GLOBAL 清单均使用 `region`、`archive.url`、`catalog.url`、`mobile.catalog.url` 和 `mobile.assets.base_url`。国内域名为 `https://download.orulink.cn/WatcherRobot/sd/`。桌面列表读取 `releases.json` 中的 `releases[].version` 和 `published_at`，选定后读取对应版本目录内的 `ota-manifest.json`。预览按 mobile_catalog.json 的 ID、显示名、大小与 SHA-256 读取 GIF。

GLOBAL 同时提供传统字段 `github_url` 和 `github_base_url`，与各自的新字段指向同一 GitHub URL。旧版 App 即使选择海外发行，也会校验旧 TOS 域名，并在 GitHub 下载失败后回退到旧桶；需要更新 App 才能读取新分区清单。旧桌面预览器依赖专用的 `desktop.archive`，请升级至支持 mobile_catalog.json 的版本。

自 `v0.1.1` 起，`ota-manifest.json`（仍为 `schema_version: 4` 向后兼容）新增可选 `device_files` 字段供设备端 Wi-Fi 增量 OTA 按需拉取散文件：CN 使用 `nested` 布局（`dist/cn/WatcherRobot/sd/<ver>/files/...`），GLOBAL 使用 `flat-double-dash` 双向可逆扁平布局（`dist/<ver>/github-assets/`，`/` 映射为 `--`）。正式发布配套的 `ota-manifest.json.sig`、`latest.json.sig` 与 `resource_manifest.json.sig` 为原始 ASN.1 DER 格式 ECDSA P-256 签名，复用 ESP32 系统更新统一公钥。

上传中断时，保留原 dist 与该次构建的输入快照。使用同一入口执行 `stage-cn --dist-root dist --version v0.1.1 --cn-index current-releases.json`，先验证版本、整卡包、目录与每个 GIF 的摘要和大小，再从原始打包文件重建国内版本目录及两个指针。失败后修复原始输入再重试。重新导入飞书会生成新的快照时间，恢复既有版本应使用原 dist。
