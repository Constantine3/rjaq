# 参与 rjaq 开发

[<img src="docs/rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](README.zh-CN.md)

[English](CONTRIBUTING.md) | 简体中文

你可以精简出错的查询、测试发行版、翻译示例或改进解释器。请遵守[行为准则](CODE_OF_CONDUCT.zh-CN.md)，
并确保你有权按 [MIT 许可证](LICENSE)分享所提交的内容。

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
检查用例数就能发现这种情况。完整测试见[使用指南](docs/guide.zh-CN.md)的“测试”一节。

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

- 每次提交前运行 `python3 scripts/check-dialect.py` 并修复所有失败项。
  `./scripts/ci.sh check` 也会运行这项检查。
- 同步更新英文和简体中文文档。运行 `python3 scripts/check-readmes.py` 并人工核对译文。
- 两种语言共用同一张 [rjaq 标志](docs/rjaq-logo.png)。
  [图表生成脚本](scripts/benchmark_charts.py)用陶土橙突出 rjaq，浅色模式用
  `#B8745D`，深色模式用 `#D9957E`。
  修改图表样式或[稳定版对比表](docs/ai-benchmarks.md#stable-releases)后，运行
  `python3 scripts/benchmark_charts.py`，再检查中英文文档。
- 优化时请遵循[项目维护说明](AGENTS.zh-CN.md)，对比改动前后的构建，记录各自的提交和 SHA-256
  摘要，把原始样本保存在 `docs/benchmarks/` 中，同时报告性能提升和退化。

## 选择对比工具

每次做基准测试或设计评审时，都要按本次任务[重新调研对比工具](docs/ai-benchmarks.md#choosing-comparison-tools)。
查阅上游最新文档和发布记录，补充新发现的相关项目。记录日期、项目网址、确切版本或提交、
命令、实测行为和局限，说明 rjaq 应借鉴或避免哪些做法。

对外发布对比结果时，默认使用最新正式发布的稳定版产物。对照发布记录和配方核验 rjaq。
将标签、提交、构建标识和摘要保存在机器可读的证据中。新增的 README 亮点、基准报告正文、
表格和图表只写工具名和观察日期，省去版本号。两种语言的 README 都可以精选经验证的优势，
注明工作负载和条件，直接链接到包含较慢结果、排除项和原始数据的完整对比。
源码构建和历史测量要分别标注。[#310](https://github.com/Constantine3/rjaq/issues/310)
迁移要求版本号的校验前，请保留原有历史链接。

在相同条件下运行每个适用的工具。每个工具在每项用例上都要给出经核验的结果或排除依据。
各工具的原生等价写法与完全相同的命令分组列出，只对核验一致的结果排名。
记录输入与输出校验、硬件、并发度、文件或管道、预热次数、原始样本、耗时、
峰值常驻内存和相关的临时文件读写量。报告性能退化，同步更新中英文文档。
保留正确性和升级检查，必需的 CI 任务无需下载对比工具。普通缺陷报告无需调研对比工具。

## 测试解释器改动

解释器和原生测试都写在 `src/` 下的 `.rt` 文件中。保留 `src/main.rt` 的
`#![dialect(Rattle)]` 声明，让子模块继承方言。不要新增 `.rs` 文件或切换方言。
修复问题时请添加回归测试。外部命令行测试放在 [tests/](tests/) 中。

请先阅读[构建要求](docs/guide.zh-CN.md)。以下命令使用与 CI 相同的预构建版 Rattle 编译器，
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
运行更完整的测试。与 jq 和 jaq 的对照方法见[指南](docs/guide.zh-CN.md)。

## 请求评审

推送新提交后，同一拉取请求中旧版本的检查会被取消。请查看最新提交的 `checks` 和 `core`。
其他拉取请求、推送到 `main` 以及手动触发的运行各自独立。

向 `main` 提交范围明确的拉取请求。[拉取请求模板](.github/PULL_REQUEST_TEMPLATE.zh-CN.md)
用中文或英文填写一次即可。关联相关问题，说明对用户的影响，列出运行过的命令、结果和未测试的情况。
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
