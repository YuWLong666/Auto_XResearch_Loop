# 安装和使用 Auto XResearch Loop 5.5

私有仓库仅对获授权账户开放。获取独立分发包后可以离线安装。技能调用名为 `$auto-research-loop`。主命令行工具使用 Python 3.10 及以上版本的标准库，通过 `fcntl` 管理文件锁。请在支持该模块的环境中使用，例如 Linux 或 macOS。已有 Python 环境可直接检查。

```sh
python3 -c 'import sys, fcntl, zoneinfo; print(sys.version)'
```

## 首次安装

将 `SKILLS_DIR` 设为宿主实际扫描的技能目录。下例假设宿主扫描 `$HOME/.agents/skills`。只想运行本地工具时，可直接在源码目录使用 `scripts/` 下的脚本。

```sh
SKILLS_DIR="$HOME/.agents/skills"
SKILL="$SKILLS_DIR/auto-research-loop"
mkdir -p "$SKILLS_DIR"
```

下面三种方式任选一种。若目标目录已存在，先核对已安装版本和在途活动，按[维护与迁移](maintenance.md)处理，避免把两个版本混装。

### 从 Git 克隆

显式指定目标目录名，让技能入口位于 `auto-research-loop/SKILL.md`。

```sh
git clone https://github.com/YuWLong666/Auto_XResearch_Loop.git "$SKILL"
```

### 从 GitHub 下载源码 ZIP

从[仓库](https://github.com/YuWLong666/Auto_XResearch_Loop)的 **Code → Download ZIP** 下载后先解压到临时位置。找到直接包含 `SKILL.md`、`scripts/` 和 `references/` 的目录，名称通常带有分支后缀，例如 `Auto_XResearch_Loop-main`。将整个目录改名为 `auto-research-loop`，移入 `$SKILLS_DIR`。保留其中的资源、示例和脚本。

### 从技能分发包安装

若压缩包内已有顶层 `auto-research-loop/`，将该目录直接解压到 `$SKILLS_DIR`。不要再套一层同名目录。若宿主有独立导入界面，按宿主要求导入同一份技能。不同机器或云端宿主需分别配置。

## 验证安装

在上面的同一终端执行以下命令。

```sh
test -f "$SKILL/SKILL.md" && cat "$SKILL/VERSION"
ENTRY="$SKILL/scripts/project_system.py"
python3 "$ENTRY" --help
```

应看到版本 `5.5` 和子命令列表。若宿主未显示技能，先检查实际扫描目录与目录层级，再按宿主的方式刷新。可在目标项目的对话中直接指定 [SKILL.md](../SKILL.md) 的安装位置。首次使用建议先读[快速开始](../QUICK_START.md)，或用[虚构数据复算配对结果](xai_compare.md)。这些检查只涉及本地文件，不启动实验。

## 接入真实项目

在目标项目中调用 `$auto-research-loop`，让 Agent 读取现有代码、协议、配置和账本，按[接入流程](onboarding.md)补齐必要信息。已有活动请先核对原运行身份和预算，按[断点续接](model_recovery.md)处理。

若要手工检查新项目，先切换到目标项目根目录并沿用上面的 `ENTRY`。将 `my_project` 换成项目 ID。第一条 `init` 预览改动，带 `--apply` 的命令补齐缺失文件，保留已有主站、源码、账本和采用版本。`--example` 仅用于单独的演示目录。

```sh
PROJECT="$PWD"
python3 "$ENTRY" init --project-root "$PROJECT" --project-id my_project
python3 "$ENTRY" init --project-root "$PROJECT" --project-id my_project --apply
```

可在对话中收集信息，也可运行 `onboard-wizard --project-root "$PROJECT" --apply` 使用终端向导，或运行 `onboarding-page --project-root "$PROJECT" --apply` 后打开项目内的 `htmls/research_system/onboarding.html`。网页导出的答案需交给 Agent 或用 `onboard` 导入。若 `init` 创建的修订号为 1，首次更改应提交修订号 2。

若已有答案文件 `intake.json`，可按以下顺序预览、收件并核对。使用终端向导完成收件的项目可直接从 `onboarding-check` 开始。

```sh
python3 "$ENTRY" onboard --project-root "$PROJECT" --answers intake.json
python3 "$ENTRY" onboard --project-root "$PROJECT" --answers intake.json --apply
python3 "$ENTRY" onboarding-check --project-root "$PROJECT"
python3 "$ENTRY" render --project-root "$PROJECT"
python3 "$ENTRY" doctor --project-root "$PROJECT"
```

`onboarding-check` 在信息缺失时退出码为 1，信息齐全时仍保留 `ready=false`。宿主需要实际验证连接、最小任务与结果回收。在当前会话内由 Agent 推进实验。若需跨会话运行，请按[运行接口](runtime.md)接入并验收持续控制器和模型服务。复用现有执行器和唯一账本，凭真实启动回执确认运行身份。

## 常用工具

| 命令 | 用途 |
|---|---|
| `adapter-check` | 检查静态能力声明。`declared_validated` 表示所声明的验证项，实际运行能力由 `probe` 回执确认。 |
| `render`、`doctor` | 生成摘要、分类目录和交互报告，再核对身份、引用、存储和报告修订。 |
| `receive --draft FILE.json`、`respond --response FILE.json` | 分别接收规划草稿和实际审阅回执，见[规划接口](planning_interface.md)。 |
| `storage-check`、`transfer-plan --artifact-id art001` | 检查产物元数据和下载计划，预检不会下载文件。 |
| `archive-summary --snapshot-id rev001` | 预览小型摘要归档，加 `--apply` 写入。默认每文件 2 MiB、单次合计 8 MiB。归档前生成完整报告，归档后用 `render` 刷新历史目录。 |
