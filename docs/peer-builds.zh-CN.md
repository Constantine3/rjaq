# 记录从源码构建的对照工具

[English](peer-builds.md) | 简体中文

每组新观测旁单独保存一份 `build.json`。[辅助脚本](../scripts/peer_build.py)
只读取本地文件，不会执行构建命令或记录中的程序。保留原始证据和现有回放驱动对可执行文件的校验。

## 试验三种核验结果

在仓库根目录运行以下示例。示例使用临时目录和模拟程序。第二次核验前只改动一个字节，
文件长度不变。第三次核验前改动锁文件。用 `python3 tests/peer_build_checks.py` 运行离线测试。

```sh
(
  set -eu
  d=$(mktemp -d)
  trap 'rm -rf -- "$d"' EXIT
  printf 'source' > "$d/main"
  printf 'locked' > "$d/deps.lock"
  printf 'data' > "$d/table"
  printf 'ABC' > "$d/peer"
  chmod 755 "$d/peer"
  printf 'archive' > "$d/unused"
  cat > "$d/inputs.json" <<'JSON'
{
  "revision": "aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa",
  "target": "x86_64-linux",
  "toolchain": "builder-1.2",
  "arguments": ["build", "--locked", "--target", "x86_64-linux"],
  "path_mapping": "source-to-dot",
  "sources": ["main"],
  "lockfile": "deps.lock",
  "executable": "peer",
  "runtime": ["table"]
}
JSON
  python3 scripts/peer_build.py record "$d/inputs.json" --unused-archive "$d/unused" > "$d/build.json"
  expect_peer_status() {
    code=0
    python3 scripts/peer_build.py verify "$d/inputs.json" "$d/build.json" || code=$?
    test "$code" -eq "$1"
  }
  expect_peer_status 0
  printf 'ABD' > "$d/peer"
  expect_peer_status 1
  printf 'changed' > "$d/deps.lock"
  expect_peer_status 2
)
```

## 准备输入

按实际构建情况填写并审阅 `inputs.json`。用完整的小写 Git 提交号填写 `revision`，
注明目标平台 `target`、带版本的工具链 `toolchain`、有序参数 `arguments` 和可公开的路径映射策略
`path_mapping`（例如 `source-to-dot` 把源码根目录映射为 `.`）。列出所有源码输入 `sources`、
锁文件 `lockfile`、程序 `executable` 以及每个必需的运行时文件 `runtime`。没有运行时文件就填 `[]`。
脚本核验已声明的文件，无法推断遗漏的输入，也无法从程序反推出源码修订。全零的提交号无效。

只填写可公开的标识和参数。如果构建工具支持，构建时将 `--target` 和它的值作为两个独立参数传入，
再按此顺序记录。脚本拒绝 `--target=...` 和含路径分隔符的参数。用可公开的名称描述本机路径映射策略。
不要写入私有路径、凭据或环境变量值。

清单中的文件名区分大小写，相对于 `inputs.json` 所在目录。每个路径分量和公开的构建参数只使用 ASCII 字母、
数字或 `_.+-`，用 `/` 分隔路径分量。每个普通文件只列一次。脚本拒绝符号链接、空路径分量、`.` 和 `..`。
源码和运行时文件分别按相对名称排序。以 SHA-256 比对文件原始字节，以八进制比对 POSIX 权限和特殊位。
程序必须非空且有执行位。忽略时间戳和所有者。可在命令行用 `--unused-archive` 指定未用归档的路径，
脚本只单独记录其摘要。归档必须是独立文件，不能指向构建输入或其硬链接，归档内容也不能替代可执行文件。
即使核验的是重建程序，原记录中的程序摘要也不能是空文件的摘要。

## 解读核验结果

使用 `verify` 将当前本地输入清单与原始运行时保存的可信记录进行比对。

| 退出码 | 结果 | 含义 |
| --- | --- | --- |
| 0 | `exact` | 已记录的回放前提全部匹配，无法据此认定测试已运行或通过。 |
| 1 | `rebuild` | 源码输入匹配，仅程序字节不同。新观测要另列。 |
| 2 | `invalid` | 证据缺失或矛盾，包括源码、锁文件、运行时、权限或构建元数据不符。 |
