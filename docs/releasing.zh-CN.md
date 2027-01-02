# Linux 发布演练

[English](releasing.md) | 简体中文

在 Linux x86-64 上执行[本地验证的准备工作](development.zh-CN.md#本地验证与基准测试)，
然后从仓库根目录运行下列命令。
[发布 CI](release-ci.zh-CN.md) 会验证冻结分支，主分支可以继续开发。
发布 CI 无权发布。维护者必须先完成本地验证，再手动发布。

## 选择版本号

将候选版本与上一个公开发布的稳定标签对照。多类变化同时出现时，按影响最大的一类选版本。
路线图中的目标版本可以调整。不能仅凭议题数量、经过的时间或构建通过就发布。

先应用 [jq 兼容原则](compatibility.zh-CN.md#jq-兼容原则)。
运行固定版本对照，逐条检查受影响的差异。引入或扩大差异时禁止发布，
升级版本号或附上迁移说明都不能豁免。每次升级 jq 时复核[上游缺陷](compatibility.zh-CN.md#上游缺陷)。
剩余限制和模型覆盖率分别报告。

| 用户可以验证的变化 | 版本决策 |
| --- | --- |
| 只有文档、测试、CI、基准刷新或内部重构 | 保持版本号。 |
| 恢复文档承诺的行为、修复安装，或在现有约定内优化特定查询 | 修订号加一。提供复现用例或成对测量。 |
| 增加选项、查询能力、格式或受支持的平台，宣布弃用接口，或兑现新的工作负载或资源保证 | 次版本号加一，修订号归零。用边界用例验证新增能力。 |
| 需要修改原本受支持的脚本 | 在 `0.x` 阶段升到下一个次版本，明确标记不兼容变化。自 `1.0.0` 起，主版本号加一，次版本号和修订号归零。 |

错误结果、数据丢失或无法安装的独立修复可先于计划中的新功能发布补丁，补丁只包含相关修复。
单项提速要有可复现的测量。新的资源保证还要给出具体上限，并加入该边界的回归检查。
同时披露耗时增加、内存或磁盘用量上升的场景。

逐项检查已有调用的默认值、输入解析、输出字节和顺序、文件替换、退出状态、结构化诊断和资源限制。
不兼容变化须指出受影响的脚本，给出新旧命令并验证迁移，优先提供可选的过渡方式。
宣布弃用时，要写明替代方案和最早可能移除旧行为的版本。已经发布的版本不得替换原文件。

`0.x` 阶段按 rjaq 的上述约定执行。只有当维护者批准有文档和回归测试的公开接口，
并明确支持平台、升级路径、弃用规则和维护承诺后，才发布 `1.0.0`。
此后对这些接口采用[语义化版本](https://semver.org/spec/v2.0.0.html)。

## 判断何时发布

在候选 PR 中写明上一版标签、拟用版本、用户收益和选版理由，链接验收测试、必做项和推迟的工作。
独立补丁可以引用对应的回归报告。按里程碑发布时，先在 `main` 完成必做范围，
对组合结果运行 `checks` 和 `core` 并确认通过。可选任务和后续里程碑可以独立推进。
已知结果错误、数据丢失、安装或升级失败、计划外的兼容性破坏以及必跑检查失败都会阻止发布。
范围改变时重新判断版本号并记录决定。

在 `release/*` 上冻结已评审的候选，针对同一提交完成下文流程和[发布 CI](release-ci.zh-CN.md)。
验证从上一稳定版升级、完整基准、可重复构建以及 Homebrew 全新安装和升级。
复核中英文文档、示例、变更记录和图表。候选提交变化后重新验证。
经维护者批准后再公开发布，随后复验公开下载和安装。

## 准备候选版本

准备包含上一版标签的完整仓库、可用的指定版本编译器和已装好依赖的 Linux Homebrew
专用目录。在 `TMPDIR` 下为一次干净的 Bazel 构建和 Homebrew 目录副本预留空间。
更新程序版本和发布说明。核对中英文[用户指南](guide.zh-CN.md#直接下载)和
[开发指南](development.zh-CN.md#构建)中的下载与构建示例。
写明用户能感知的改进，并附上回归测试、测量
或安装检查的链接。[发布脚本](../scripts/release.py)可根据通过证明检查的程序更新配方。

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py formula "$tag"
```

请先更新配方，再编辑 README、横评专页和论文。切换版本时会撤下上一版的实测图和论文中的稳定版延迟结论，
保留历史数据链接。若生成的文件有本地改动，脚本会停止。
核对这三组中英文页面后，运行
`python3 scripts/check-readmes.py --refresh README.md README.zh-CN.md`、
`python3 scripts/check-readmes.py --refresh docs/stable-comparison.md docs/stable-comparison.zh-CN.md` 和
`python3 scripts/check-readmes.py --refresh paper/paper.md paper/paper.zh-CN.md`。
上一轮测量保留在 Git 历史中，下一次横评通过核验时归档。

## 验证干净的候选提交

确认 `tag` 的格式为 `vX.Y.Z`。核对改动，完成方言与文档检查后提交。
在该提交的干净工作区运行以下命令。如果已有同一提交通过本地验证的报告压缩包，
可跳过第一条命令，在 `dry-run` 后加上 `--verification DIR` 指定解压后的报告目录。
直接传入 ZIP 文件会失败。本地和解压后的报告目录都要保留 `verified.sha256`。
解压后的目录还要保留原有的 `licenses/` 目录。

```sh
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```

## 核对升级证据

请使用完整克隆。本地验证沿各条父提交链回溯，分别找到最近一次使用其他版本号的配方。
其中的最高版本必须与可达的最新稳定版标签一致，下载地址和校验值也必须与标签中的配方一致。
如果缺少标签，运行 `git fetch --tags origin` 并核对历史后再试。
验证新候选版时，发布 CI 还会核对 GitHub 上最新发布的正式版。

封存压缩包之前，`verify` 会运行与上一版标签的[升级比较](../tests/upgrade.py)。
执行上一版程序前会用对应标签的配方核对校验值。把 `BEFORE` 设为本地副本可跳过这次下载。
性能对比仍使用 0.10.0。

使用上一版本地副本时，用下面第一条命令替代上面的 `verify`。
后两条命令检查默认输出目录中的报告。最后一次验证通过后再运行 `dry-run`。

```sh
python3 scripts/release.py verify "$tag" --previous-binary "$BEFORE"
python3 -m json.tool out/ci/upgrade.json
unzip -p out/ci/verification.zip upgrade.json | cmp - out/ci/upgrade.json
```

查看 `upgrade.json` 中的提交、源码树、两端版本、可执行文件摘要和有序结果。
截至 0.17.0 的报告沿用格式版本 2 和 22 个用例，在相应升级中单独标明已记录的
0.14.0 到 0.15.0 文件行为变化及首次支持 `--explain` 时的功能新增。
后续候选版要求使用格式版本 3，最后一项为 `discovery`。脚本按标签分别确定两端的预期，
从 0.17.0 升级或新增选项时应为 `addition`，清单不变时应为 `pass`。
扩展源码清单时保留已发布的选项集。例如，从 43 个名称增加到 44 个时，旧版仍只要求
43 个。移除选项会导致失败。
对每个支持查询的程序，核对选项数量和排序后用 LF 连接、末尾不加 LF 的名称列表的 SHA-256。
不允许出现错误或超时。校验清单包含该报告。重新打包时会再次核对相同的构建信息和用例结果。
旧压缩包中缺少此报告时，需要重新验证。重新运行 `verify` 会清除该标签原有的
`release.json` 演练记录。

## 复现构建并测试安装

演练不会对外发布。脚本会拒绝不一致的元数据，运行[反例测试](../tests/release_checks.py)，
用已验证的二进制文件核对配方，再从同一提交分别导出两份源码，使用独立的 Bazel 输出目录
构建，逐字节比较两次构建结果并核对已验证程序的摘要。若 `build-1` 与 `build-2` 有差异，先调查原因再判断能否复现。

脚本验证直接安装、Homebrew 全新安装和升级。它分别复制指定的 Homebrew 目录，使用独立
的缓存和配置，并按配方中的原始 URL 将待发布文件放入缓存。可用 `--previous-binary FILE`
提供与上一版标签配方匹配的本地文件。为避免再次下载，请在 `dry-run` 和 `verify` 中
都传入 `--previous-binary "$BEFORE"`。两条 Homebrew 路径都会运行配方测试并核对安装的程序。
构建记录 `out/$tag/release.json` 包含受测源码树、Rattle 提交和校验值。

`verify` 会把中英文[论文](../paper/paper.zh-CN.md)各构建两次，把发布标签、源码树及各文件名对应的摘要封存到
`verification.zip` 内的 `papers.json`。`dry-run` 会重建 PDF 并与这些摘要比对。
文内仓库链接指向发布标签，页脚显示受测源码树摘要前缀。
检查 `out/$tag` 中的 `rjaq-paper.pdf` 和 `rjaq-paper.zh-CN.pdf`。
`papers` 字段记录两份文件的 SHA-256 摘要。保留 `out/paper-tools` 中的[工具缓存](semantics.zh-CN.md#维护论文初稿)，供离线重建。

## 重跑安装检查

若只想重跑安装检查，使用同一份干净的源码、暂存的二进制文件和 `SHA256SUMS`。
把 `BEFORE` 设为上一版发布文件。请使用较短的 `TMPDIR` 路径，以免超出 Homebrew
使用的 Unix 套接字路径长度限制。如果 Homebrew 对独立副本报错
`Inherited sandbox permits writes to`，请把 `TMPDIR` 设为 `/tmp` 之外路径较短、
可写的临时目录，保持 Homebrew 沙箱开启并重试。

```sh
python3 scripts/release.py installed "$tag" --brew-template /path/to/linuxbrew --previous-binary "$BEFORE"
```

此命令无需编译器。它会输出 `direct`、`fresh`、`upgrade-before` 和 `upgrade-after`
各阶段的标签、摘要和用例。每个阶段都核对独立目录中的程序、含 NUL 的原始字节、
结构化编译错误、序列恢复和失败时目标文件是否保留。自 0.17.0 起还要求 `--check` 静默成功。
每个阶段都在该安装目录内的程序上运行 `--capabilities`。截至 0.17.0 的发行版必须返回已知的
“未知选项”错误。后续发行版在每条安装路径上都必须列出与预期完全一致的长选项。
升级时分别按上一版和候选版标签检查，候选版新增的选项仅在升级后才要求提供。

失败时会指出阶段、用例和不一致的结果。只有成功的 `dry-run` 才会将 `installed` 摘要
写入 `release.json`。每个阶段都记录清单中的选项数量和摘要，已核实的旧版响应记为 `null`。
单独重跑安装检查成功时保留演练记录，失败时清除。安装检查不会修改 `verification.zip`。

## 发布并核验下载文件

本地验证与演练均通过后才能继续。
在本地为相同源码树打标签后，在该提交运行 `python3 scripts/release.py check "$tag"`。
该检查保持离线且只读。除核对标签、源码树、暂存程序、`SHA256SUMS`、配方和
`verification.zip` 摘要外，还会对照上一版标签及其配方、预期用例以及各版本的
选项数量和摘要，核验 `out/$tag/release.json` 中的 `upgraded_from` 和按序记录的
`installed` 阶段（`direct`、`fresh`、`upgrade-before` 与 `upgrade-after`）。
同时重建两份 PDF，逐字节对照暂存文件并核验 `papers` 中的摘要。
检查通过后，从暂存目录发布 `rjaq-linux-x86_64`、校验文件 `SHA256SUMS`、
`verification.zip`、`rjaq-paper.pdf` 和 `rjaq-paper.zh-CN.pdf`。
将 `out/$tag/release.json` 中 `verification_sha256` 字段记录的压缩包 SHA-256
校验值写入发布说明。按[直接下载步骤](guide.zh-CN.md#直接下载)验证线上程序，
并用该校验值核对已发布的压缩包。将下载的两份 PDF 与暂存文件比对。

## 发布后刷新横评

[发布后工作流](../.github/workflows/published-benchmarks.yml)
核对最新稳定版标签、配方和五个公开下载文件，保存只读核验记录。还会对照下载的压缩包内的 `papers.json` 核验 PDF。
引入论文前的标签沿用三个下载文件。
受信任的 Linux x86-64 主机还会定期查询 GitHub，补上错过的事件。
保持主机在线，使用 8 个 AMD EPYC 物理核心，沿用上次选定的 CPU，
准备好已登录的 `gh` 和从 `origin/main` 完整检出的干净工作区。
不要在这台主机上运行 PR 中的代码。

将 `state` 设为工作区外的私有目录。在 `paths.json` 中保存核验过的工具和运行库路径，
公开输入放在 `public/traces.jsonl` 和 `public/bfcl.jsonl`。
保留缓存及提交记录，供下次运行使用。
[执行脚本](../scripts/refresh_benchmarks.py)的各步骤都要传入 `--state "$state"`。

1. 运行 `python3 scripts/refresh_benchmarks.py scan --state "$state"`。
   已有当期横评时无需重复测量。通过验证的 `release/*` 冻结候选版可在本地预跑。
   只有重新下载公开发布的程序并实测后，才能更新页面。
   扫描时可加 `--rehearse` 预览当前版本，演练结果不能发布。
2. 核对 `out/benchmark-refresh/plan.json` 中的上游发布和 README 引用、摘要、
   加载器以及查询是否保持不变。用输出的摘要运行 `measure --reviewed PLAN_SHA`。
   脚本测量五项任务，另行记录 700 次首条结果计时，预热和暂停输入单独统计。
3. 核对原始样本和 `assessment.json`。测试条件变化、新增失败或输出不符都会阻止发布。
   若 rjaq 耗时或峰值常驻内存增加至少 20%，且分别达到 0.10 ms 或 0.50 MiB 的增量，
   也会暂停发布。保留全部结果，查明原因后再重试。
4. 运行 `render --reviewed SAMPLE_SHA`。核对双语 README、横评专页和论文、
   延迟图与任务对比图，以及归档数据。
   用同一摘要运行 `submit --reviewed SAMPLE_SHA` 创建一个 PR。
5. 推送中断或主线有更新时，在新检出的工作区运行 `resume --tag "$tag"`。
   补丁有变化时需复核。完整的 `checks` 和 `core` 通过后，
   `land --tag "$tag"` 会再次核对公开产物和试合通过的文件树。
   合入后确认主线 CI 通过。
