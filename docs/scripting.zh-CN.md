# 升级使用 rjaq 的脚本

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](scripting.md) | 简体中文

[使用指南](guide.zh-CN.md) · [兼容性](compatibility.md#scripting-options) · [变更记录](../CHANGELOG.zh-CN.md)

## 命令成功也可能写入不同的字节

请在空的临时目录中执行以下命令，确保 PATH 中选中的是待检查的版本。
示例会覆盖同名测试文件。根据对应标签中的[安装配方](../Formula/rjaq.rb)
核对版本和 SHA-256。

```sh
rjaq --version
printf '[1,2]\n' | rjaq -c -o .csv '.'
od -An -tx1 .csv
printf '[1,2]\n' | rjaq -c --to csv -o .csv '.'
od -An -tx1 .csv
printf '[1,2]\n' | rjaq -c --to json -o .csv '.'
od -An -tx1 .csv
```

三次写入均以 0 退出，标准输出和标准错误均为空。第一次写文件时，
0.14.0 生成 `31 2c 32 0a`（CSV），0.15.0、0.15.1 和 0.16.0
生成 `5b 31 2c 32 5d 0a`（JSON）。
[扩展名判断逻辑调整](https://github.com/Constantine3/rjaq/pull/20)后，
仅凭 `.csv` 开头的点不会识别出扩展名。
四个版本均可用 `--to csv` 保留原有字节，或用 `--to json` 明确输出 JSON。
参见[命令行测试](../tests/agent_cli.py)中的 `test_output_paths`。

这些示例使用直接下载的 Linux x86-64 发布程序验证。
[构建脚本](../scripts/setup.sh)将 Rattle 固定在 `3237c14`，
0.16.0 源码构建使用 Bazel 9.3.1。上述信息描述已测试的构建，
不承诺未来的平台支持或维护期限。

## 脚本应检查哪些结果

在同一个临时目录中逐条运行以下命令并分别检查状态。有些命令会按预期失败。

```sh
rjaq -nc --args '$ARGS.positional' -- -x
printf '["a","b"]' | rjaq --raw-output0 '.[]' | od -An -tx1
printf '\0361\n\0362\n' | rjaq --seq -c . | od -An -tx1
printf 'true\nfalse\n' | rjaq -ce .
printf '1\n' | rjaq -ce empty
printf '1 2\n' > a.json
printf '3\n' > b.json
rjaq -cs . a.json b.json
printf '9\n' > keep.json
printf '1\n[1,]\n' | rjaq -c -o keep.json .
cat keep.json
printf '1\n[1,]\n' | rjaq --json-errors -c .
```

- **参数。** 遇到 `--` 后，程序把 `-x` 当作数据。
  第一个结果是 `["-x"]` 后接 LF。参见[命令行测试](../tests/agent_cli.py)中的 `test_arguments`。
- **分隔符。** 原始字符串以 NUL 结束（`61 00 62 00`）。
  紧凑序列中的每个值以 RS 开头，以 LF 结尾（`1e 31 0a 1e 32 0a`）。
  参见[序列测试](../tests/streaming.py)和[分隔符测试](../tests/flags.py)。
- **退出状态。** 使用 `-e` 时，最后一个结果为假或空值时返回 1，没有结果返回 4，
  其他结果返回 0。先前的结果仍保留在标准输出中。
  参见[选项测试](../tests/flags.py)中的 `test_exit_status_across_files`。
- **文件。** `-n` 和 `-s` 都按文件分别处理。对于 JSON，预期按参数顺序分两行输出
  `[1,2]` 和 `[3]`。对于 TOML，`-s` 会保留文档对象。用 `[.]` 可得到单元素数组。
  第二条记录格式错误时退出码为 5，`keep.json` 仍为 `9` 后接 LF。
  使用 `-i` 时，后续文件失败可能保留先前已完成的替换。
  请让 `-o` 目标与所有 `-i` 输入分开。同名时，0.14.0 可能清空输入文件，
  从 0.15.0 起会在替换任何文件前以 2 退出。
  参见[命令行测试](../tests/agent_cli.py)中的 `test_output_failure_diagnostics`
  和 `test_in_place_output_conflict`。
- **事件。** 最后一条命令输出 `1` 和 LF 后以 5 退出。逐行读取标准错误。
  `--json-errors` 诊断必含字符串 `kind`（值为 `diagnostic`）、`category`、`message`
  和整数 `status`。可选字段包括字符串 `file`、整数 `line`、`column`、`byte`、
  数组 `path` 和布尔值 `recoverable`。已恢复的序列记录状态为 0。
  忽略未知字段，避免依赖诊断文案。两个选项同用时，`--group-stats` 的
  `kind` 为 `group-stats`。字节计数和溢写量均为实测值。
  参见[命令行测试](../tests/agent_cli.py)中的 `test_diagnostics` 和 `test_files_and_statistics`。

[参考实现对比](compatibility.md#scripting-options)使用 jq 1.8.2 和 jaq 3.2.0。
两者均不接受 rjaq 的 `--json-errors`。jq 接受 `--jsonargs` 和 `--unbuffered`，
jaq 拒绝这两个选项，也拒绝 `--seq`。若脚本依赖坏记录后的恢复行为，
请先阅读[序列处理差异](compatibility.md#json-text-sequences)。

运行[结构化升级检查](../tests/upgrade.py)可对比事件顺序、字段类型、
位置和帧格式。[字段规则](../tests/upgrade_events.py)及[失败示例](../tests/upgrade_checks.py)
覆盖带标签和不带标签的统计、序列恢复和终止诊断。

## 带 BOM 或 NUL 的 JSON 输入

用捕获的输出替换文件前，先检查退出码。读取出错时，之前的记录可能已经写入标准输出。
下面的 Linux 示例单独保存标准错误，并用十六进制显示标准输出。

```sh
(
  set -e
  d=$(mktemp -d)
  trap 'rm -f "$d/a" "$d/b" "$d/raw" "$d/escaped" "$d/out" "$d/err" && rmdir "$d"' EXIT
  printf '1\n' > "$d/a"
  printf '\357\273\2772\n' > "$d/b"
  printf '1\000 2\n' > "$d/raw"
  printf '%s\n' '"\u0000"' > "$d/escaped"
  show_json_bytes() {
    status=0
    "$tool" -c . "$@" > "$d/out" 2> "$d/err" || status=$?
    printf '%s exit %s\n' "$tool" "$status"
    od -An -tx1 "$d/out"
  }
  for tool in rjaq jq; do
    show_json_bytes "$d/b"
    show_json_bytes "$d/a" "$d/b"
    show_json_bytes "$d/raw"
    show_json_bytes "$d/escaped"
  done
)
```

表中每格依次列出退出码和标准输出字节，包含末尾的 LF（`0a`）。
破折号表示标准输出为空。UTF-8 BOM 的字节是 `ef bb bf`。原始零字节（`00`）与 JSON 字符串中
合法的转义序列 `\u0000` 含义不同。

| 输入 | rjaq 0.17.0 | jq 1.8.2 |
| --- | --- | --- |
| 2 前有 BOM | 5, — | 0, `32 0a` |
| 先读 1，再读带 BOM 的文件中的 2 | 5, `31 0a` | 5, `31 0a` |
| 1 后有原始 NUL | 5, `31 0a` | 0, `31 0a 32 0a` |
| 字符串中有转义的 NUL | 0, `22 5c 75 30 30 30 30 22 0a` | 0, `22 5c 75 30 30 30 30 22 0a` |

## 0.17.0 起的预检和诊断

如果所用的 shell 遇到失败就退出，请单独运行最后一条命令。

```sh
query='group_by(.) | map(length)'
rjaq --check -cs --max-group-bytes 4096 "$query"
printf '1 2 1\n' | rjaq --json-errors -cs --max-group-bytes 4096 --group-stats "$query"
rjaq --json-errors --check -cs --max-group-bytes 4096 length
```

第一条命令返回 0，标准输出和标准错误均为空。第二条命令返回 0，输出 `[2,1]` 和 LF，
并向标准错误写入一条 `group-stats` 事件。此时 `plan` 为 `aggregate`，`input_rows` 为 3，
`group_count` 为 2，`output_rows` 为 1。最后一条命令返回 2，标准输出为空，
标准错误中只有一条 `diagnostic`，其中 `category` 为 `io`，`code` 为 `unsupported_group_plan`。

0.16.0 发布版不支持预检选项。可用临时输入通过普通执行路径测试脚本。
旧程序可能没有 `code` 和逻辑计数。错误码缺失或无法识别时，依据退出状态和类别判断。
忽略新增字段，区分计数缺失和数值为零。[命令行测试](../tests/agent_cli.py)还覆盖了输入管道持续打开的情况。

## 在运行脚本前查询选项

支持 `--capabilities` 的开发构建会返回带版本号的选项清单。只读取已知的 `schema` 和
`options` 字段，忽略新增字段。以下示例查询 `--ascii-output`，清单中有该选项时输出
`true`，缺少时输出 `false`。用 `-s` 检查返回结果中是否恰好有一份清单。
将 `schema` 的 JSON 表示与 `1` 比较，避免误接受舍入后与该整数相等的小数。
如果命令失败、清单格式未知或有条目不符合长选项的命名规则，就用模拟数据检查转义行为。

```sh
query='select(length == 1) | .[0]
  | select(type == "object" and (.schema | tojson == "1") and (.options | type == "array"))
  | .options
  | select(all(.[]; type == "string" and test("^--[a-z][a-z0-9]*(-[a-z0-9]+)*$")))
  | any(. == "--ascii-output")'
if info=$(rjaq --capabilities </dev/null 2>/dev/null) &&
   found=$(printf '%s\n' "$info" | rjaq -sc "$query" 2>/dev/null) &&
   [ -n "$found" ]; then
    printf '%s\n' "$found"
elif escaped=$(rjaq --ascii-output -nc '"雪"' </dev/null 2>/dev/null) &&
     [ "$escaped" = '"\u96ea"' ]; then
    printf '%s\n' true
else
    printf '%s\n' unknown
fi
```

0.16.0 和 0.17.0 发行版都不支持发现命令，但转义检查会输出 `true`。
在 0.15.1 上示例输出 `unknown`。命令失败可能有多种原因，不能据此断言选项不存在。
仍需用[升级测试](../tests/upgrade.py)检查实际行为。

在仓库根目录对比校验过的 0.17.0 发行版（`stable`）和版本号相同的开发构建（`dev`）。
每次使用新目录。第二条命令只重跑清单检查。

```sh
python3 tests/upgrade.py --before "$stable" --after "$dev" --agent-cli both --discovery after --output forward
python3 tests/upgrade.py --before "$stable" --after "$dev" --discovery after --case discovery --output replay
```

`--discovery` 与 `--agent-cli` 分别指定。两端均为旧版用 `neither`，只有新版提供清单用
`after`，两端都有清单用 `both`，检查升级后失去查询功能用 `before`。旧版必须返回已知的
“未知选项”响应。首次提供清单只记为一项 `addition`。两端都有清单时，新增选项记为新增，
移除或改名会导致失败。省略该参数可保留原有的 22 项检查。只分享记录数量和摘要的
`report.json`。失败详情或变动的选项名可在本地 `discovery.json` 中查看。
只有两端都必须与当前源码清单完全一致时，才使用 `--discovery both --current-inventory`。
上一发行版的选项可能更少。

## 区分读取失败和数据格式错误

开发版在读取记录失败时返回 2，覆盖 CSV、TSV、logfmt、CBOR 以及通过 `input` 或
`inputs` 读取的情况。使用 `--json-errors` 时，诊断类别为 `io`，包含读取失败的文件名，
不带 `invalid_input` 错误码。此时标准输出中可能已有先前的结果。JSON 格式错误或
CBOR 数据被截断仍返回 5，类别为 `input`，错误码为 `invalid_input`。

同样的读取失败在 0.17.0 发行版上可能返回 5，类别为 `input` 或 `evaluation`。
在 Linux 上，可用两个应当已修复的构建单独运行以下升级检查。它先读取一行 CSV，
再尝试读取目录。如果任一端使用 0.17.0 发行版，该端的检查应当失败。
默认的发布检查用例保持不变。

```sh
python3 tests/upgrade.py --before "$dev" --after "$candidate" --case record-io --output record-io
```

## 用 `//` 选择路径时保护文件

在 0.17.0 中，`path(.[input] // .x)` 在选择左侧分支时可能消耗掉一次读取错误。
重试时只看到输入结束。使用 `-n` 时，命令可能返回 0，并将已有的 `-i` 或 `-o`
文件替换成空文件。测试旧版时请使用临时副本。

在开发版中，`path`、`=` 和 `|=` 都会传递 `input` 和 `inputs` 未被捕获的错误。
数据格式错误返回 5，读取失败返回 2。受影响的输入或输出文件保留原有字节，
原本不存在的目标文件不会被创建。先前的结果可能已写入标准输出。
仍然可以用 `try … catch` 显式处理错误。值为假或空值时仍会选择右侧分支。

## 离线查看已发布的升级报告

将 [0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) 发布页中的
`rjaq-linux-x86_64` 和 `verification.zip` 放在当前目录。发布页的 `SHA256SUMS`
用于核对可执行文件。下面的 Python 3 示例先用发布说明中单独列出的 SHA-256 核对压缩包，
再在内存中读取 `upgrade.json`，确认本地可执行文件与报告中的候选程序一致。
整个过程无需运行新旧程序。

```sh
python3 - <<'PY'
import hashlib, io, json, zipfile
from collections import Counter
from pathlib import Path

archive = Path("verification.zip").read_bytes()
digest = "42658b0451cc32e03cbc07c8f08d03789ee04de4c40075e38bc734507f4d892e"
if hashlib.sha256(archive).hexdigest() != digest:
    raise SystemExit("archive digest mismatch")
with zipfile.ZipFile(io.BytesIO(archive)) as evidence:
    report = json.loads(evidence.read("upgrade.json"))
if report.get("schema") != 2:
    raise SystemExit("unexpected upgrade schema")
binary = Path("rjaq-linux-x86_64").read_bytes()
if hashlib.sha256(binary).hexdigest() != report["after"]["sha256"]:
    raise SystemExit("candidate digest mismatch")

rows = report["cases"]
print(report["before"]["version"], "->", report["after"]["version"])
for outcome, count in sorted(Counter(row["outcome"] for row in rows).items()):
    print(outcome, count)
for row in rows:
    if row["outcome"] != "pass":
        print(row["id"], row["outcome"])
PY
```

```text
0.16.0 -> 0.17.0
addition 1
pass 21
explain addition
```

唯一的新增项是 `explain`。这份 schema 2 报告没有 `discovery` 行。用源码工具对比时，
如果要求检查选项清单，即使版本号相同也可能生成 schema 3 报告。
若摘要不符或不认识报告格式，请停止判断，核对发布文件和对应的报告格式后再使用结果。

## 记录升级决策

- **有意变更。** 可沿用上面的点文件示例，记录最后正常版本、首个发生变化的版本、
  两端的字节与退出状态、回归测试链接，以及保留原结果所需的显式输出格式。
- **弃用。** 提议停用某个写法时，列出原写法、替代写法、首次告警版本和两种写法的验证方式。
  移除日期尚未确定时应注明待定。这里没有宣布弃用任何功能。
- **回归。** 在[问题报告](https://github.com/Constantine3/rjaq/issues/new/choose)中列出最后正常版本、
  失败版本、安装方式、平台和程序摘要。提供最小合成命令及输入、预期与实际输出流、
  状态和文件字节，说明显式指定格式能否解决问题。不要附带真实日志、本机路径或凭据。
