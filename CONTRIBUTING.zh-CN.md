# 参与 rjaq 开发

[English](CONTRIBUTING.md) | 简体中文

你可以精简出错的查询、测试发行版、翻译示例或改进解释器。请遵守[行为准则](CODE_OF_CONDUCT.md)，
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

先查阅[变更记录](CHANGELOG.zh-CN.md)和[已有问题](https://github.com/Constantine3/rjaq/issues)。
[提交问题](https://github.com/Constantine3/rjaq/issues/new/choose)时，请注明版本、运行平台、
命令、最小输入、预期和实际输出、标准错误及退出码。报告兼容性问题时，请注明 jq 或 jaq
的确切版本，并查阅[已知差异](docs/compatibility.md)。

公开报告和测试请使用模拟数据，删除凭据、私密提示词、标识符和本地路径。
如怀疑存在安全问题，请按 [SECURITY.md](SECURITY.md) 中的说明私下报告。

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
- 优化时请遵循 [AGENTS.md](AGENTS.md)，对比改动前后的构建，记录各自的提交和 SHA-256
  摘要，把原始样本保存在 `docs/benchmarks/` 中，同时报告性能提升和退化。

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

向 `main` 提交范围明确的拉取请求。关联相关问题，说明对用户的影响，列出运行过的命令、
结果和未测试的情况。请特别说明输出、错误或资源使用量的变化。评审期间如有修改，
请重新运行受影响的检查并分享结果。
