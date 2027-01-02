# 第三方声明

[English](THIRD_PARTY_NOTICES.md) | 简体中文

rjaq 的原创代码和文档采用 [MIT 许可证](LICENSE)。
第三方材料仍适用各自的许可条款。复制相关材料时，请一并保留这些声明。

## Linux 可执行文件

rjaq 链接了 [Rattle 修订版 3237c1496](https://github.com/anthropics/rattle/tree/3237c1496bb7566637d2bacf51c67d8c984d4e56) 的标准库。

> Rattle
>
> Copyright 2026 Anthropic PBC
>
> This product includes software developed at Anthropic PBC.

请参阅 [Apache 许可证 2.0](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/LICENSE)、
[项目声明](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/NOTICE)
和 [Rattle 声明](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/NOTICE)。
其中，Rattle 声明列出了库中单独授权的部分，包括 Unicode 数据和改编自其他项目的代码。
从 0.16.0 起，发布脚本会将这些文本放入 `verification.zip` 的 `licenses/` 目录。
再分发二进制文件时，请随附这些声明。

## 测试材料

上游测试套件使用 [jaq 修订版 6ff4cef](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)。
验证报告中的用例包含该项目的测试数据和过滤器表达式。
请参阅 [jaq 的 MIT 许可证](docs/licenses/jaq-MIT.txt)。
用于对比的 jq 和 jaq 可执行文件是独立的测试工具。

[jq 测试材料](tests/jq/cases.jsonl)改编自 [Stephen Dolan 和 jq 贡献者](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108/tests)
提供的程序、输入和模块。我们将用例提取为 JSON 并记录命令行观测结果。请保留
[jq 的 MIT 声明](docs/licenses/jq-MIT.txt)和[手册示例](https://jqlang.org/manual/v1.8/)的署名。
示例按 [CC BY 3.0](https://creativecommons.org/licenses/by/3.0/) 授权。

## 开发工具

可选的预编译编译器来自[社区构建](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496)。
该版本另行提供了编译器声明压缩包。rjaq 不随附编译器。
如需再分发编译器本身，请参阅[上游说明](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/bootstrap/notices.sh)。
