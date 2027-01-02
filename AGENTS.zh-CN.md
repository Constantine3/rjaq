# 参与 rjaq 开发与维护

[English](AGENTS.md) | 简体中文

## 功能和语法 100% 兼容 jq

这条原则统领所有工作，涵盖设计、证明、实现、优化、评审、文档和发布。
jq 脚本必须能原样运行，且可观察行为一致。保留语法的接受与拒绝边界、优先级、
内建函数、选项、输入消耗、结果顺序和数量、错误、副作用及退出码。
扩展必须显式启用，与 jq 调用隔离。

当 jaq、ujq、论文、证明或 rjaq 旧行为与[官方 jq](docs/compatibility.zh-CN.md#jq-兼容原则)冲突时，
以官方 jq 为准。用固定的 jq 复现并添加回归测试。修复 rjaq 自身的缺陷，
不得为了加速、增加证明数或发布新版本而引入或扩大差异。
模型覆盖率和 jq 实测结果分别报告。100% 是要求，当前检查已发现差距。

两份 README 都要写明这条要求和当前局限。证明规则前，先用 jq 核对拟定的正反例。
若断言会把 jq 判错，保留反例，修改定律前先排查[上游缺陷](docs/compatibility.zh-CN.md#上游缺陷)。
待核实的用例继续跟踪。严禁把已确认的缺陷写成要求。单独测试预期行为，保留实测差异。
每项生产代码证明都须注明适用范围、
回归测试和一项能编译却违反该保证的改动。修复[已记录的差异](tests/jq/gaps.jsonl)时，
只移除已解决的差异项，同次改动中更新与之冲突的测试期望。

## 100% 原生 Rattle

统计语言方言占比时，计入 `src/` 下的全部解释器源码和原生测试。
不计入 `tests/` 下的外部测试及其适配器、构建脚本和外部依赖。

- 解释器代码和原生测试写在 `src/` 下的 `.rt` 文件中。
- 不要引入 `.rs` 文件。
- 保留 `src/main.rt` 中的 `#![dialect(Rattle)]`，子模块会继承这一声明。
  禁止回退到 Rust 方言，包括在文件或内联模块中使用 `#![dialect(Rust)]`。

## GitHub 讨论

Issue 和拉取请求的标题、正文、评论、评审、回复及后续跟进一律使用英文，认领留言和进度更新也一样。
仓库文档仍须维护英文和简体中文两个版本。

## 面向新用户编写两份 README

`README.md` 和 `README.zh-CN.md` 要简短，重点说明 rjaq 能帮智能体做什么。
开篇给出可直接运行的示例。让用户能轻松找到安装方法、支持的平台和几种实用的工作流程。
链接到指南供读者查阅细节，链接到变更记录供读者回顾发布历史。

两份 README 都可以选取当前稳定构建已经验证的优势加以介绍。说明工作负载和测试条件，
直接链接到[完整对比](docs/stable-comparison.zh-CN.md)，其中要包括较慢的场景、
性能退化、排除项和原始数据。如需使用图表，请选用对应语言的版本。
单项改动或一次发布如果没有影响简介、示例或证据，就无需修改 README。

两种语言要在同一次改动中更新。逐节核对含义，并核对命令、示例、链接、平台、限制、
版本和数据。对每对有改动的文档，按[翻译评审步骤](CONTRIBUTING.zh-CN.md#翻译评审)
逐节核对并刷新记录，提交前从仓库根目录运行 `python3 scripts/check-readmes.py`。

## 记录变更和测量结果

在 `CHANGELOG.md` 和 `CHANGELOG.zh-CN.md` 两份[变更记录](CHANGELOG.zh-CN.md)中，
简述每项用户可感知的改进、修复和取舍。待发布条目分别归入 `Unreleased` 和 `尚未发布`，
发布时再移到标有日期的版本标题下。

每次开展基准测试或设计评审时，都要针对当前工作负载[重新调研对比工具](docs/ai-benchmarks.zh-CN.md#选择对照工具)。
查阅各项目最新的文档和发布记录，补充相关替代工具。对每个工具都要注明观察日期，
提供可复现的结果并说明取舍。在每个用例上运行所有适用的工具。保留失败和排除项及其证据。
将完全相同的命令与使用各工具原生语法的等价命令分开记录。只有验证过结果一致时才能比较速度。
保留现有固定版本的正确性检查和升级检查。必跑的 CI 任务必须能在无需下载调研工具的情况下运行。

默认使用最新正式发布的稳定版产物。对照发布记录和 Homebrew 配方核验 rjaq。
在机器可读的证据中固定确切的标签、修订版本、构建 ID 和摘要。
新增的 README 亮点、基准报告正文、表格和图表使用工具名称和观察日期，不写版本号。
分别标明开发构建、候选构建与历史测试结果。保持[历史对比](docs/ai-benchmarks.zh-CN.md#历史稳定版)、
图表和原始记录不变。禁止将归档的测量结果改标为当前结果。

每项优化都要在改动前后的构建上运行受影响的基准测试，即便版本号不变也要运行。
将原始样本保存在 `docs/benchmarks/` 中，用各自的修订版本和 SHA-256 标明两个可执行文件的身份，
同时报告改进和退化。在[报告](docs/ai-benchmarks.zh-CN.md)中写明完整结果和复现步骤。
两种语言的变更记录都要从对应条目链接到该节。

英文归档的 `Measurement log` 中须保留唯一的 `<!-- release-benchmark: historical -->` 标记、
下一行带版本号的链接和发布产物的摘要。中文报告引用同一份原始日志。
从英文报告生成中文表格中的数值，保留两种语言的图表说明。
新增结果时，核对 `docs/benchmarks/stable.json`
中的测试条件、`docs/benchmarks/stable-tools.json` 中的工具身份
和 `docs/benchmarks/stable.jsonl` 中的原始样本。在主线上审查对照程序、加载器和查询，
再将摘要固定在 `scripts/stable-peers.sha256` 中。审查发布版或候选版的身份及采样器输出的原始行后，
将 `docs/benchmarks/stable.json` 的小写 SHA-256 摘要和一个 LF 换行符写入
`docs/benchmarks/stable-run.sha256`。将这份审查记录与清单、原始样本一同保存。
没有横评时不要保留这三个文件。运行 `python3 scripts/benchmark_charts.py`
更新双语报告、图表和 README 的性能对比部分。先逐对审阅改动后的中英文，再刷新记录。
若横评有改动，运行
`python3 scripts/check-readmes.py --refresh docs/stable-comparison.md docs/stable-comparison.zh-CN.md`。
若首页也有改动，另行运行
`python3 scripts/check-readmes.py --refresh README.md README.zh-CN.md`。
无论首页是否改动，都要运行 `python3 scripts/check-readmes.py`。
核实公开发布的程序及其实测结果后，才能在首页介绍性能。

将审定的历史数据文件按原路径、字节数和 SHA-256 摘要追加到
`scripts/benchmark-history.tsv`。在 `scripts/benchmark-sections.json`
中登记新增章节和中英文页面指向它们的链接。保留原有文件和链接。
在总览保留原有标题。
将 `docs/benchmark-history/` 内各节的英文和中文锚点记入 `topics`，
并从两种语言的页面链接到同一批原始数据。
当前横评文件和审阅摘要单独校验。复核清单差异后离线运行
`python3 scripts/check-readmes.py`。

## 维护论文初稿

证明或实验发生变化时，在同一个 PR 中同步更新中英文[论文](paper/paper.zh-CN.md)。
说明结论、前提、反例或数据，保留退化结果。区分模型结论、通过验证的生产规则和测量结果。
运行 `python3 scripts/paper.py --write`，复核[证据索引](paper/claims.json)和两份正文，
再运行 `python3 scripts/check-readmes.py --refresh paper/paper.md paper/paper.zh-CN.md`
和 `python3 scripts/paper.py --check`。按照[构建说明](docs/semantics.zh-CN.md#维护论文初稿)
预览 PDF。不要把 PDF 提交到 Git。

## 版本变更

对照上一个稳定标签之后的变化，按[版本规则](docs/releasing.zh-CN.md#选择版本号)选版。
在候选 PR 中记录选版理由、兼容性影响和必做范围的验收证据。

每次提升版本号都必须交付一项具体且可验证的改进。在发布说明中描述用户可感知的变化，
并提供回归测试、可复现的测量结果或安装检查等证据。
不得仅因计划中的里程碑或只修改版本号而提升版本。对照发行版核验两份 README 中的示例和限制。
更新当前的基准测试结论，或在报告中将先前结果标为历史数据并注明实测版本和摘要。

## 每次发布前必须完成的工作

提交发布所需的改动，从干净的工作树开始。将 `tag` 设为 `vX.Y.Z` 格式的候选版本号。
在仓库根目录执行完整的本地验证。

```sh
python3 scripts/release.py verify "$tag"
```

只有验证通过才能发布。遵循[发布流程](docs/releasing.zh-CN.md)，
将准备好的 `verification.zip`、`rjaq-paper.pdf` 和 `rjaq-paper.zh-CN.pdf` 附到 GitHub 发布页。从 `release.json` 的
`verification_sha256` 字段复制归档文件的 SHA-256，写入发布说明。

## 每次提交前必须完成的工作

在仓库根目录运行方言检查，提交前修复所有失败项。

```sh
python3 scripts/check-dialect.py
```
