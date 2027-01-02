# 冻结和验证 Linux 发布候选

[English](release-ci.md) | 简体中文

按照[Linux 发布手册](releasing.zh-CN.md)准备干净的候选提交，包含用户能感知的改动、
双语说明、配方和验证证据。冻结分支后，`main` 可以继续开发。
发布 CI 对仓库只有读取权限，无法打标签、发布版本或更新分支。

冻结候选前，按 [jq 兼容原则](compatibility.zh-CN.md#jq-兼容原则)核对改动涉及的行为。
列出已修复和仍然存在的差异，在结果中保留[上游缺陷](compatibility.zh-CN.md#上游缺陷)。
仅凭回归测试通过，无法认定已完全兼容。

## 创建候选分支

维护者只需配置一次仓库规则。安装前审阅 `ruleset` 的输出，每次切分支前重新运行
`verify`。请使用可信的 `main` 检出、Python 3.11 和已登录的 GitHub CLI。

```sh
python3 scripts/release_branch.py ruleset
python3 scripts/release_branch.py verify
python3 scripts/release_branch.py cut "release/$VERSION" --sha "$CANDIDATE" --pr "$PR"
```

将 `VERSION` 设为不带前缀的 `X.Y.Z`，`PR` 设为已评审、目标为 `main` 的候选 PR 编号，
`CANDIDATE` 设为该 PR 最新提交的完整 SHA，或它在 `main` 顶端的合并提交 SHA。
未合入的候选必须包含最新的 `main`。请缩小候选改动范围。
比较结果达到 GitHub 的 300 个文件上限时，脚本会停止。

核对该提交的评审记录、版本、产物摘要以及 `checks` 和 `core` 的完整日志。
仅当维护者本人是 PR 作者时，记录独立评审结果，并在两次运行时都加上
`--maintainer-reviewed`。先预览，确认后加 `--apply` 重跑。
脚本只创建新分支。创建时的例外允许首次发布检查启动。
必须等该提交验证通过，才能接受候选。

## 隔离修复

将小范围修复 PR 提交到 `release/*`，在 `src/` 下补充原生回归测试。
不要把后续 `main` 的改动合入冻结分支。冻结工作流、脚本、外部测试、示例、
构建输入（包括 `proofs/` 和 `specs/`）和 Homebrew 的安装及测试逻辑。
如果需要调整校验流程，先在 `main` 评审，再准备新候选。
已接受的修复通过另一个 PR 带回 `main`。

每次更新都必须解决全部讨论，并在最新基线上通过 GitHub Actions 的
`checks`、`core` 和 `release`。禁止强制推送和删除。
请核对合并结果及随后推送触发的检查。PR 检查使用实际试合并提交，
推送和手动执行的分支检查使用分支提交。

## 重跑和核验

在 `main` 演练历史版本时，将 `TAG` 设为 `v0.17.0` 起已发布的稳定版标签。
冻结分支上不传标签。按场景选择其中一条命令运行。

```sh
gh workflow run release.yml --ref main -f tag="$TAG"
gh workflow run release.yml --ref "release/$VERSION"
```

Linux 任务运行对应修订的各项检查、稳定版对照和发布验证。
核对从上一版产物升级的结果，比较 2 次干净构建和配方摘要，直接测试二进制，
并使用隔离的 Homebrew 完成全新安装、升级及配方测试。控制脚本取自受保护的历史提交。

回放历史版本 `v0.17.0` 时，Ubuntu 运行器仅在 `verify` 阶段的独立挂载命名空间中
用 Bash 提供 `sh`，避免 `echo` 在 CLI 读取前改写 logfmt 示例。运行器先降权再启动验证。
原标签、全部 100 条示例和宿主机的默认 shell 保持不变。环境准备失败时停止演练。

## 横评范围

依据 2026-12-26 的[工具调研](ai-benchmarks.zh-CN.md#选择对照工具)
确定[固定命令和产物摘要](../scripts/release_bench.py)。
使用相同的 CLI 输入运行 jq、jaq、gojq、qj、sjq 和 zq。
单独记录 yq、fx、dasel、jql、jsongrep、jj、jp、qq、Miller、DuckDB、
Polars 和 qsv 的原生查询。所有工具必须通过 8 MiB 提示词的直接字段查询。
使用相同 CLI 输入的六款工具还必须通过 BFCL 轮次查询。
原生封装方式单列，不支持的操作和资源超限均记录原因，不参与排名。
更新固定依赖前重新核对稳定版本。

控制脚本要求两份构建都运行至少 17 套测试，包括 1 GiB 提示词、公开数据、
兼容 jq 的工具和使用相同输入的原生查询。索引路径测试要求覆盖 8 MiB 和 64 MiB 输入的全部 10 个用例。
`event-components` 在这两种规模下都要运行 6 条查询，覆盖首位、中间位置和负数
路径下标、末尾键、完整路径相等比较及强制普通求值。
`event-subtrees` 要求覆盖 6 个指定用例。在含无关数据的相同输入上，`fixed`、
`union`、`suffix` 和 `ordinary` 分别检查单条路径、两条路径、末尾键和普通求值。
`dense` 和 `split` 分别检查连续命中和跨多次读取的长字符串。
使用 `-s` 求和的测试要求在 8,192 行和 65,536 行输入上分别运行全部四条查询。
`nested-input` 套件在这两种规模下都必须运行嵌套字段求和、单键求和及显式
`if` 对照。每项预热 1 次，采集 5 个样本。
两份 rjaq 构建和所有参考工具每次运行的时限均为 120 秒，包含进程启动时间。
预热也执行相同时限。

任一构建或必要对照失败，任务立即停止。其他参考工具超时时，报告会记录失败轮次，
整项测量不参与排名。不支持的命令记录原因，不计时。
控制脚本会读回报告，核对负载清单、两类时限、采样记录和全部必要对照。
超时原因中的秒数必须与参考工具的时限一致。成功的记录不能含失败轮次或排除原因。
请从原始文件核查回退和排除项。

## 核验产物

请在 14 天内下载通过检查的产物。对照工作流记录和 `release.json`，
核验 `ci.json` 中的源提交、文件树、控制脚本修订及摘要。
检查 `SHA256SUMS`、Linux 二进制、`verification.zip` 和
`benchmarks/manifest.json`。发布说明中应保留验证归档的摘要。
发布 CI 会独立重建 `rjaq-paper.pdf` 和 `rjaq-paper.zh-CN.pdf`。
将两份文件的摘要与 `release.json` 中的 `papers` 和 `ci.json` 中的 `files` 对照。
历史演练还会比对 PDF 和已发布的摘要。引入论文之前的历史标签保留原有的产物清单。
在产物解压目录中先校验二进制，再恢复可执行权限。

```sh
sha256sum -c SHA256SUMS && chmod +x rjaq-linux-x86_64
```

历史演练仅验证已发布的修订。发布前，请回到干净的候选提交的仓库根目录。
将 `VERSION` 设为不带前缀的候选版本号，把 `/path/to/linuxbrew` 换成 Homebrew
安装前缀，按[本地发布手册](releasing.zh-CN.md#验证干净的候选提交)操作。
请在最后一次 `verify` 成功后运行 `dry-run`。启动 `verify` 会使该标签
上一次生成的 `release.json` 失效。

```sh
tag="v$VERSION"
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```
