# 参与 rjaq 开发

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](README.zh-CN.md)

[English](CONTRIBUTING.md) | 简体中文

你可以精简出错的查询、测试发行版、翻译示例或改进解释器。请遵守[行为准则](CODE_OF_CONDUCT.zh-CN.md)，
并确保你有权按 [MIT 许可证](LICENSE)分享所提交的内容。

Issue 和拉取请求的标题、正文、认领留言、评论、评审、回复及后续跟进一律使用英文。
仓库中的中英文文档仍须同步维护。

## 保持 jq 行为

所有改动都须遵循[功能和语法 100% 兼容 jq](docs/compatibility.zh-CN.md#jq-兼容原则)的原则。
对受影响的行为，在官方 jq 和 rjaq 上展示相同的命令与输入，包含边界或应拒绝的用例。
核对输出顺序、输入消耗、诊断和退出码。以 jq 为准，变更行为前先
[排查疑似上游缺陷](docs/compatibility.zh-CN.md#上游缺陷)。其他模型的证明不能豁免差异。
扩展须显式启用，保留已有 jq 调用行为。

## 挑选待办任务

可以从 [good first issue](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue%20is%3Aopen%20no%3Aassignee%20label%3A%22good%20first%20issue%22)
或 [help wanted](https://github.com/Constantine3/rjaq/issues?q=is%3Aissue%20is%3Aopen%20no%3Aassignee%20label%3A%22help%20wanted%22) 开始。
这两项搜索只显示尚未关闭且未分配的问题，不含 PR。即使没有指定负责人，也可能有人正在处理。
请先阅读前置条件和评论，检查关联的 PR，再看看[开放的 PR](https://github.com/Constantine3/rjaq/pulls)。

如果决定动手，可以留一条简短评论说明计划。提交解决该问题的 PR 时，可以在描述中用
`Closes #NNN` 关联问题，将 `NNN` 换成问题编号。

例如，翻译一个命令行示例并运行[离线检查](#准备改动)就无需编译 Rattle。
如果改动了解释器，请参阅[解释器测试](#测试解释器改动)。

## 无需编译 Rattle 即可复现问题

在 Linux x86-64 上[安装发行版二进制文件](docs/guide.zh-CN.md)，用两条模拟日志尝试下面的查询。

```sh
rjaq --version
printf '%s\n' '{"status":"ok"}' '{"status":"error"}' |
  rjaq -cs 'map(select(.status == "error")) | length'
# 1
```

做小规模回归测试时，依次写下过滤器、一个输入和各个预期输出，每项占一行，
用空行结束每个用例。这里 `.[]` 输出两个值，`empty` 没有输出。

```sh
(
  d=$(mktemp -d) || exit 1
  trap 'rm -f "$d/quick.tests" "$d/log" && rmdir "$d"' EXIT
  printf '%s\n' '.[]' '[1,2]' '1' '2' '' 'empty' 'null' '' > "$d/quick.tests" || exit 1
  rjaq --run-tests "$d/quick.tests" > "$d/log" || exit $?
  summary=$(tail -n 1 "$d/log") || exit 1
  printf '%s\n' "$summary"
  test "$summary" = '2 out of 2 tests passed'
)
```

先检查命令的退出码，再读取最后一行。把预期值 `2` 改为 `3` 后，
`--run-tests` 返回 1。空文件会返回 0 并报告 `0 out of 0 tests passed`，
检查用例数就能发现这种情况。完整测试见[开发指南](docs/development.zh-CN.md#测试)。

先查阅[变更记录](CHANGELOG.zh-CN.md)和[已有问题](https://github.com/Constantine3/rjaq/issues)。
[提交问题](https://github.com/Constantine3/rjaq/issues/new/choose)时，请注明版本、运行平台、
命令、最小输入、预期和实际输出、标准错误及退出码。报告兼容性问题时，请注明 jq 或 jaq
的确切版本，并查阅[已知差异](docs/compatibility.zh-CN.md)。

公开报告和测试请使用模拟数据，删除凭据、私密提示词、标识符和本地路径。
如怀疑存在安全问题，请按 [安全政策](SECURITY.zh-CN.md) 中的说明私下报告。

## 准备改动

先派生仓库，从 `main` 创建分支，在[路线图](docs/roadmap.zh-CN.md)中查看已计划的工作。
如果打算新增过滤器或更改已有行为，可以先提供一个小型输入和预期输出，方便评审者尽早参与设计讨论。

在 Linux 上的仓库根目录用 Bash、Python 3、Git、GNU `sha256sum` 和位于
`/usr/bin/time` 的 GNU time 运行以下检查。这些检查无需编译器。

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

这些命令可在本地复现必需的 `checks` 任务。第二条命令会运行升级检查用例，以及
`tests/bench_ai.py`、`tests/bench_queries.py` 和 `tests/streaming_paths.py`
中的离线测试，各运行一次。它们使用合成数据和本地替代程序。第三条命令检查封存和重新打包时
的升级结果顺序和清单摘要。性能测量请在发布主机上单独运行。
发布前请按 [Linux 发布手册](docs/releasing.zh-CN.md)执行完整的本地验证。

运行 `python3 scripts/doc_lengths.py` 检查篇幅，或用 `./scripts/ci.sh check`
执行全部静态检查。中英文分别统计，示例和表格都计入非空物理行数。
非空白字符数仅供参考。`scripts/doc-pages.json` 的 `line_limits` 从上限的
90% 开始预警，恰好达到上限仍通过，超出才失败。

每份 README 限 100 行，路线图限 90 行，用户指南限 850 行。
请将长示例移入指南、任务细节移入 issue、维护步骤移入开发指南或发布手册。
横评入口完成双语登记后，每种语言限 350 行。完整对比和历史记录请放到链接指向的详情页。
归档和自动生成的报告不设篇幅上限，仍须通过完整性校验。
调整上限时，在 PR 中说明原因，列出两个语言版本调整前后的行数。

- 每次提交前运行 `python3 scripts/check-dialect.py` 并修复所有失败项。
  `./scripts/ci.sh check` 也会运行这项检查。
- 同步更新英文和简体中文文档。运行 `python3 scripts/check-readmes.py` 并人工核对译文。
- 两种语言共用同一张 [rjaq 标志](docs/rjaq-logo.png)。
  [图表生成脚本](scripts/benchmark_charts.py)用陶土橙突出 rjaq，浅色模式用
  `#B8745D`，深色模式用 `#D9957E`。
  修改图表样式或[历史对比表](docs/ai-benchmarks.zh-CN.md#历史稳定版)后，运行
  `python3 scripts/benchmark_charts.py`，再检查中英文文档。
- 优化时请遵循[项目维护说明](AGENTS.zh-CN.md)，对比改动前后的构建，记录各自的提交和 SHA-256
  摘要，把原始样本保存在 `docs/benchmarks/` 中，同时报告性能提升和退化。

## 选择对比工具

每次做基准测试或设计评审时，都要按本次任务[重新调研对比工具](docs/ai-benchmarks.zh-CN.md#选择对照工具)。
查阅上游最新文档和发布记录，补充新发现的相关项目。记录日期、项目网址、确切版本或提交、
命令、实测行为和局限，说明 rjaq 应借鉴或避免哪些做法。

对外发布对比结果时，默认使用最新正式发布的稳定版产物。对照发布记录和配方核验 rjaq。
将标签、提交、构建标识和摘要保存在机器可读的证据中。新增的 README 亮点、基准报告正文、
表格和图表只写工具名和观察日期，省去版本号。两种语言的 README 都可以精选经验证的优势，
注明工作负载和条件，直接链接到包含较慢结果、排除项和原始数据的完整对比。
源码构建和历史测量要分别标注。将 [#310](https://github.com/Constantine3/rjaq/issues/310)
的当前横评与历史表格及其原始发行版信息分开保存。

在相同条件下运行每个适用的工具。每个工具在每项用例上都要给出经核验的结果或排除依据。
各工具的原生等价写法与完全相同的命令分组列出，只对核验一致的结果排名。
记录输入与输出校验、硬件、并发度、文件或管道、预热次数、原始样本、耗时、
峰值常驻内存和相关的临时文件读写量。报告性能退化，同步更新中英文文档。
保留正确性和升级检查，必需的 CI 任务无需下载对比工具。普通缺陷报告无需调研对比工具。

## 测试解释器改动

解释器和原生测试都写在 `src/` 下的 `.rt` 文件中。保留 `src/main.rt` 的
`#![dialect(Rattle)]` 声明，让子模块继承方言。不要新增 `.rs` 文件或切换方言。
修复问题时请添加回归测试。外部命令行测试放在 [tests/](tests/) 中。

请先阅读[构建要求](docs/development.zh-CN.md#构建)。以下命令使用与 CI 相同的预构建版 Rattle 编译器，
构建 rjaq 并运行原生和命令行测试。脚本会按预先指定的 SHA-256 摘要校验下载的编译器。
离线升级对比复用该构建，检查 22 项行为。即使版本号与上一发行版相同，也要求两端都能列出选项。

```sh
RJAQ_PREBUILT=1 ./scripts/ci.sh core
```

默认流程使用 `./scripts/ci.sh core`。该命令调用 `./scripts/setup.sh`，
必要时从源码构建指定版本的编译器。若已有匹配的 Rattle 源码，可在首次运行脚本前
设置 `RATTLE_HOME` 来复用。

修改代码后，请先运行 `bazel build //:rjaq` 重新构建，再运行命令行测试。
可单独运行 `python3 tests/agent_cli.py ./bazel-bin/rjaq`，也可用 `./scripts/test.sh`
运行更完整的测试。与 jq 和 jaq 的对照方法见[开发指南](docs/development.zh-CN.md#测试)。

在 PR 评审中引用额外的命令行测试结果时，请为本轮测试独占一份干净的检出目录和构建输出目录。
用 `git rev-parse HEAD 'HEAD^{tree}'` 记录提交和文件树。试合时还要记录基线和 PR 头提交。
等本轮 `core` 通过，再确认提交和文件树未变、工作区仍干净。缺少运行记录、运行中断或版本不符时，
都不能引用结果。两个旧文件也能通过 `cmp`。

运行 `cmp bazel-bin/rjaq bazel-bin/rjaq.verdict`。比较通过后，把命令行程序的实际字节
复制到本轮新建的目录，记录副本的 SHA-256。用该副本运行补充测试，在测试前后核对摘要。
若摘要有变，请丢弃结果。评审时列出提交、文件树、摘要、命令和结果。不同文件树也可能生成相同的程序字节。

### 复查长日志用例

托管的 `core` 复用通过证明检查的命令行程序。在 Linux 上单独离线运行这 61 个长日志用例时，
请使用同一构建、GNU time 和尚不存在的输出路径。脚本在本地生成输入并记录 109 个样本。
读取报告时会校验摘要和结果，无需运行命令行程序。

```sh
cmp bazel-bin/rjaq bazel-bin/rjaq.verdict
sha=$(sha256sum < bazel-bin/rjaq.verdict | cut -d' ' -f1)
python3 scripts/long_logs.py run bazel-bin/rjaq --sha256 "$sha" --output logs.json
python3 scripts/long_logs.py read logs.json --sha256 "$sha"
```

在两条 Python 命令后都加上 `--case csv-2097152-skip-before`，
可一起复查该用例和 64 KiB 对照。单项报告不能通过完整验收。请保留首次失败结果及其复查命令。

验收逐字节核对输出，并检查行数和退出状态。对于小输出，每次峰值都必须低于 8,192 KiB。
跳过的字段从 64 KiB 增至 2 MiB 时，CSV 和 TSV 各项列投影或字段计数的三次峰值中位数
最多可增加 1,024 KiB。返回大值或完整记录时，另按输入大小限制内存。
分组预算为 65,536 字节时，两个键必须能在内存中处理。遇到 30,000 个不同键时，
允许溢写则必须发生溢写，使用 `--no-spill` 则必须报告 `spill_disabled`、
以状态码 5 退出且没有输出。验收使用原始 KiB 和字节数，另记耗时。

## 翻译评审

英文或中文都可以先改。修改约束、默认值或示例时，同步更新对应章节及链接。
术语和字面标识符参见[共用术语表](docs/translation-glossary.zh-CN.md)。

- 英文先改：将 “checked by default” 改为 “not checked by default” 时，
  也要把“默认检查”改为“默认不检查”，并结合上下文核对中文句子。
- 中文先改：将“最多重试 3 次”改为“最多重试 2 次”时，英文限制也要从
  “at most 3 retries” 改为 “at most 2 retries”，并核对单位和上限。

请求评审前，对照两侧差异，核查否定、默认值、限制、单位、顺序、代码、
错误文本、限定条件和性能退化。可运行命令及其输出须逐字节一致。

`scripts/doc-pages.json` 中的每对文档都采用
[README 试点](https://github.com/Constantine3/rjaq/issues/346)的评审记录格式，自动生成的 Markdown 报告也在内。
请将英文路径登记在 `required` 下。评审记录与两份文档同目录，文件名将英文页的 `.md` 后缀替换为 `.i18n.json`。
移动文档时，同步更新路径和链接，并一同移动评审记录。
拆分页面后，逐对审阅拆分后的页面，删除已不存在页面的记录。

请人工对照两种语言，包括图片说明、折叠示例、输出和新增的横评亮点。
在仓库根目录只刷新已审阅的一对页面，英文路径在前。以下以首页为例。

```sh
python3 scripts/check-readmes.py --refresh README.md README.zh-CN.md
```

请结合两份页面审阅 `README.i18n.json` 的差异。第 `0` 节是前言，路径为 `[]`。
后续路径按英文标题层级排列。各级标题末尾的 `[n]` 表示同一父标题下同名标题
第几次出现，从 `1` 开始。中英文各自计算
`json.dumps([level, heading, body], ensure_ascii=False, separators=(",", ":"))`
的 UTF-8 字节所对应的 SHA-256。双语解析器以 UTF-8 读取文件，将 CRLF 和 CR
统一为 LF，并分离标题级别和文字。正文完整保留空行、注释、代码围栏和
`# true` 等预期输出。

校验和刷新记录前，脚本都会先检查结构、链接、示例、终端演示图和基准证据。
CI 只读记录。如有记录缺失、过期或没有对应的文档，检查就会失败。
逐对审阅并刷新后，不带参数运行 `python3 scripts/check-readmes.py`，一次核对所有记录。刷新只记录人工审阅结果，
无法判断译文是否同义，也不会执行示例。`core` 任务会用实际程序运行首个示例。

在 Linux 上运行 `python3 scripts/check-readmes.py`、`./scripts/ci.sh check`、
`python3 tests/ci_checks.py` 和 `python3 tests/release_checks.py`。

## 请求评审

推送新提交后，同一拉取请求中旧版本的检查会被取消。请查看最新提交的 `checks` 和 `core`。
其他拉取请求、推送到 `main` 以及手动触发的运行各自独立。

向 `main` 提交范围明确的拉取请求。用英文填写模板，[中文说明](.github/PULL_REQUEST_TEMPLATE.zh-CN.md)仅供参考。
关联相关问题，说明对用户的影响，列出运行过的命令、结果和未测试的情况。
请特别说明输出、错误或资源使用量的变化。评审期间如有修改，
请重新运行受影响的检查并分享结果。

## 维护者合并队列

仓库所有者每批可一起验证 1 至 8 个已评审的 PR。请在可信的 `main` 检出目录中操作，
使用支持 `merge-tree --write-tree` 的 Git、当前的 Python 3 和已登录 GitHub 的 `gh`。
配置本地 Git 作者身份。工作流变更单独提 PR。可运行
`python3 tests/merge_queue_checks.py` 离线演练。

先确定合并顺序。将 `BASE` 设为主分支当前提交，`N` 和 `M` 设为 PR 编号，
`A` 和 `B` 设为各自评审通过的最新提交，提交 ID 均写全。两条命令默认只预览。
核对各自的输出后再加 `--apply` 重新运行，执行写入。

```sh
python3 scripts/merge_queue.py stage --base "$BASE" "$N@$A" "$M@$B"
python3 scripts/merge_queue.py land --pr "$PR" --head "$HEAD" --base "$BASE" "$N@$A" "$M@$B"
```

如果 `stage` 已打印 `Created` 和队列提交，随后创建 PR 的请求中断，
请将 `QUEUE_HEAD` 设为当时打印的完整提交 ID，保留原来的 `BASE`、
各成员提交及其顺序。先预览恢复结果。

```sh
python3 scripts/merge_queue.py recover --base "$BASE" --head "$QUEUE_HEAD" "$N@$A" "$M@$B"
```

仅有一个精确匹配且仍处于打开状态的 PR 时，`recover` 会给出链接和 CI 状态，
包括检查尚未完成的情况。只有从未有过匹配的 PR 时，加上 `--apply`
并再次核验通过才会尝试创建一次。分支有变、PR 已关闭或合并、匹配不唯一
或结果不确定都会阻止写入。恢复操作不会改动分支、执行合并或自动重试写入。
如果再次丢失响应，请重新预览。

默认情况下，遇到冲突就会停止。如果多个成员都在两份待发布记录开头添加条目，
仓库所有者可单独预览。

```sh
python3 scripts/merge_queue.py stage --preview-paired --base "$BASE" "$N@$A" "$M@$B"
```

队列先把每个已批准的提交分别与 `BASE` 试合。若有 PR 与 `main` 冲突，
先更新该 PR 再重试。组合时必须只有一个合并基点，且冲突恰好涉及三个普通文件
`CHANGELOG.md`、`CHANGELOG.zh-CN.md` 和 `CHANGELOG.i18n.json`。
可信的合并工具核验已有评审记录，将新成员的双语条目加在最前面，保留 Git
干净合并的其他内容，拒绝外部替换文件，也不会执行成员代码。

逐步核对每次冲突处理后的双语差异是否语义一致，检查三个文件的对象 ID
和完整的文件树 ID。核实基点、PR 顺序、获批提交和每一步的文件树后，
再将输出的 SHA-256 设为 `DIGEST`。

```sh
python3 scripts/merge_queue.py stage --apply --confirm-paired "$DIGEST" --base "$BASE" "$N@$A" "$M@$B"
```

执行 `recover` 或 `land` 时，在前面的命令中加上 `--preview-paired`。
再次核对摘要后，将这一选项换为 `--apply --confirm-paired "$DIGEST"` 执行写入。
每条命令都会重建文件树，临时提交时间可以不同。恢复与合入仍须精确匹配
已推送的队列头及每一步的双亲提交。

当前批次运行期间即可评审下一批。如果成员分支落后于 `main`，但能干净合并且
检查通过，可保留已批准的提交。先处理冲突或依赖变动。单独合入的 PR 等排到
队首时再将分支同步到 `main`。

核实上一批的合并提交及文件树后，只要该次主线推送的两项检查都在运行或已通过，
就可以运行 `stage`。执行 `land` 前，复核本地结果和命令输出中链接的主线检查。
`land` 要求 `BASE` 的推送检查和组合 PR 的检查全部通过。主线检查失败时，
先停下排查再继续。

队列在每次写入前都会复核主线的推送检查和各 PR 的最新状态。如果复核期间重跑
工作流替换了某个作业，队列会停止。请先评审新提交，解决未完成的讨论，再重新预览。

1. 先运行 `stage`。每个 PR 的最新提交都须经仓库所有者批准，解决全部讨论，
   且 `checks` 和 `core` 通过。队列在每一步试合并后检查方言，
   从新的 `queue/*` 分支发起一个组合 PR，保留原始提交历史。
2. 查看合并后的差异、关联问题和完整 CI 日志。用组合 PR 的编号和最新提交设置
   `PR` 和 `HEAD`。受保护分支必须要求 GitHub Actions 在最新基线上通过。
   如果需要重跑，请重跑整个工作流。沿用原有参数和顺序运行 `land`。它核验测试合并结果并创建合并提交。
   压缩提交或变基会丢失 GitHub 据以标记原 PR 已合并的祖先关系。
3. 核对合入后的文件树、各个 PR、关联问题和主分支推送触发的检查。
   发现差异立即停下。分支变动或新增评审意见可能使原批次失效。
   关闭过期的组合 PR，保留证据并按最新状态重建。若组合测试失败，
   拆成更小的批次定位问题。禁止强推已有分支或绕过失败的检查。
   如果在分支创建后中断，对照命令输出核对分支的最新提交。若已有对应 PR，
   继续核验该 PR。否则请先核清遗留分支再重试，`stage` 不会复用已有分支。
   分支历史或归属不明确时，请保留分支以便排查。
