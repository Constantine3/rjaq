# 升级使用 rjaq 的脚本

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](scripting.md) | 简体中文

[使用指南](guide.zh-CN.md) · [兼容性](compatibility.zh-CN.md#脚本调用选项) · [变更记录](../CHANGELOG.zh-CN.md)

迁移 jq 脚本时[以官方 jq 为准](compatibility.zh-CN.md#jq-兼容原则)。
测试空输入、多条记录以及出错后还有下一条记录的情况。
除退出码外，还要比较失败前已经写出的字节。单独测试 rjaq 专有选项。
假设行为完全一致前，先检查脚本是否依赖[上游缺陷](compatibility.zh-CN.md#上游缺陷)。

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

## 按索引删除原数组中的元素

rjaq 按传入顺序执行 `delpaths`。每次删除后，右侧的元素都向左移动一位。
以下两条命令的退出码均为 0。

```sh
printf '%s\n' '[[0,1,2,3,4,5,6,7,8,9]]' | rjaq -c 'delpaths([[0,4],[0,6]])'
printf '%s\n' '[[0,1,2,3,4,5,6,7,8,9]]' | rjaq -c 'delpaths([[0,6],[0,4]])'
```

第一条命令删掉原数组中的 `4` 和 `7`，因为第一次删除后，索引 `6` 对应的值变成了 `7`。
第二条删掉原来的 `6` 和 `4`，与 jq 执行这两条命令的结果一致。
要按同一数组中互不重复的非负索引删除原来的元素，请按索引降序删除。
这条建议不适用于重复索引、负索引、不同父数组或相互重叠的路径。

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

[参考实现对比](compatibility.zh-CN.md#脚本调用选项)使用 jq 1.8.2 和 jaq 3.2.0。
两者均不接受 rjaq 的 `--json-errors`。jq 接受 `--jsonargs` 和 `--unbuffered`，
jaq 拒绝这两个选项，也拒绝 `--seq`。若脚本依赖坏记录后的恢复行为，
请先阅读[序列处理差异](compatibility.zh-CN.md#json-文本序列)。

运行[结构化升级检查](../tests/upgrade.py)可对比事件顺序、字段类型、
位置和帧格式。[字段规则](../tests/upgrade_events.py)及[失败示例](../tests/upgrade_checks.py)
覆盖带标签和不带标签的统计、序列恢复和终止诊断。

## 原地编辑后的退出码

使用 `-i` 时，rjaq 会替换每个处理成功的文件。如果同时使用 `-e`，即使退出码为 1 或 4，
也可能已经替换了文件。下面的示例只写入临时目录。

使用 `-e` 时，退出码取决于**所有输入中最后输出的值**。最后一个值为 `false`
或 `null` 时返回 1，其他值返回 0，完全没有输出时返回 4。最后一个文件的内容
全部被过滤时，之前的输出仍决定退出码。下面两次运行都会清空 `b.json`，
但只有第一次有输出（向 `a.json` 写入 `2`）。

```sh
(
  set -e
  d=$(mktemp -d)
  trap 'rm -f "$d/a.json" "$d/b.json" && rmdir "$d"' EXIT
  printf '2\n' > "$d/a.json"
  printf '1\n' > "$d/b.json"
  status=0
  rjaq -cei 'select(.>1)' "$d/a.json" "$d/b.json" || status=$?
  printf 'exit %s, b.json bytes %s\n' "$status" "$(wc -c < "$d/b.json")"
  printf '1\n' > "$d/b.json"
  status=0
  rjaq -cei 'select(.>1)' "$d/b.json" || status=$?
  printf 'exit %s, b.json bytes %s\n' "$status" "$(wc -c < "$d/b.json")"
)
# exit 0, b.json bytes 0
# exit 4, b.json bytes 0
```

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

## NUL 分隔输出

不加 `-a` 时，`--raw-output0` 输出不带引号的字符串并以 `0x00` 分隔字节结尾，
遇到解码后含有 NUL 的字符串会报错。由于 shell 变量无法保存 NUL 字节，请将二进制输出
写入文件，并在读取字节前先检查 `rjaq` 的退出码。下面的子 shell 使用临时目录，并保留
失败调用的退出码输出。

```sh
(
  d=$(mktemp -d) || exit 1
  trap 'rm -f "$d/input.json" "$d/raw.bin" "$d/out.bin" "$d/quoted.bin"; rmdir "$d"' EXIT
  printf '%s\n' '["ok","a\u0000b","tail"]' > "$d/input.json" || exit 1
  rc=0
  rjaq --raw-output0 '.[]' "$d/input.json" > "$d/raw.bin" || rc=$?
  echo "$rc"
  # 2
  od -An -tx1 "$d/raw.bin"
  # 6f 6b 00
  printf 'keep\n' > "$d/out.bin" || exit 1
  rc=0
  rjaq --raw-output0 -o "$d/out.bin" '.[]' "$d/input.json" || rc=$?
  echo "$rc"
  # 2
  od -An -tx1 "$d/out.bin"
  # 6b 65 65 70 0a
  rjaq -a --raw-output0 '.[]' "$d/input.json" > "$d/quoted.bin"
  echo "$?"
  # 0
  od -An -tx1 "$d/quoted.bin"
  # 22 6f 6b 22 00 22 61 5c 75 30 30 30 30 62 22 00
  # 22 74 61 69 6c 22 00
)
```

在 `input.json` 中，`\u0000` 是合法的 JSON 转义序列，解码后成为第二个字符串中的
NUL 字符。不加 `-a` 并重定向标准输出时，先前产生的结果（`6f 6b 00`）已经刷出，
随后程序向标准错误写入诊断、跳过 `tail` 并以状态码 2 退出。改用
[`-o`](guide.zh-CN.md#输出文件与退出码) 暂存输出时同样以状态码 2 退出，原有的 `out.bin` 保持不变
（`6b 65 65 70 0a`）。加上 `-a` 后命令以状态码 0 退出，输出三个带引号的字符串，
其中嵌入的 NUL 编码为 ASCII 转义 `\u0000`（`5c 75 30 30 30 30`），只有每项末尾的
`00` 字节表示记录边界。

从 0.19.0 起，同时使用 `--max-group-bytes` 和 `--raw-output0` 时，如果暂存的字符串
含有 NUL，分组加法、字段查找或 `--max-groups` 错误会优先报告。程序丢弃这批暂存结果，
以状态码 5 退出。分组成功时，未转义的 NUL 仍导致退出码 2。

## 重复绑定参数名

对于有效输入，如果用 `--arg`、`--rawfile`、`--slurpfile` 或 `--argjson`
多次绑定同一个名称，rjaq 0.17.0 会按这个固定顺序应用它们，与它们在命令行中
出现的顺序无关，该固定应用顺序中的最后一个绑定胜出。因此 `--argjson` 优先于
其他三个，`--slurpfile` 优先于 `--rawfile` 和 `--arg`。重复使用同一个选项时
保留最后一个值。`$x` 和 `$ARGS.named.x` 看到的都是胜出的值：

```sh
rjaq -nc --arg x alpha --arg x beta '[$x,$ARGS.named.x]'
# ["beta","beta"]
rjaq -nc --argjson x 1 --arg x beta '[$x,$ARGS.named.x]'
# [1,1]
```

jq 1.8.2 的行为不同：对于有效输入，它取命令行中的第一个绑定，因此在第一个
命令中保留 `alpha`，当 `--arg` 出现在 `--argjson` 之前时也保留 `--arg` 的值。
脚本需要在两者下运行时不要依赖重复的名称。改为给每个值起自己的名称，并在
过滤器中明确选择，例如
`rjaq -nc --arg x_text alpha --argjson x_json 2 '$x_json'`，它选择 JSON 值，
在 rjaq、jq 和 jaq 上都打印 `2`。在 rjaq 中，较早的绑定仍会被读取和检查，
因此即使后面的绑定胜出，无效的值或缺失的文件也可能使命令失败：文件不存在时，
`-nc --argjson x 2 --rawfile x missing '[$x,$ARGS.named.x]'` 在 rjaq 上以状态
2 退出，stdout 为空且 stderr 有错误，而 jq 打印 `[2,2]` 并以状态 0 退出。
无效的较早 `--argjson x '{' --argjson x 2` 在 rjaq 上以状态 5 失败。

## 读取环境变量

从 0.19.0 起，在 Linux 上，如果环境变量的名称或值不是有效的 UTF-8，`$ENV` 和 `env`
都会跳过该变量。例如，`RQCHECK` 的值无法解码时，
`rjaq -nc '$ENV | [has("RQCHECK"), .RQCHECK]'` 会输出 `[false,null]`。
rjaq 会保留有效名称中的 U+FFFD 字符，不会用它替换无效字节，也不会修改进程环境。

## 输出缓冲与诊断

```sh
printf '%s\n' '{"ids":[3,5]}' | rjaq --unbuffered -c '.ids[]'
# 3
# 5
printf '%s\n' '{"a":[1,]}' | rjaq --json-errors --stream -c .
# [["a",0],1]
# {"kind":"diagnostic","line":1,"column":9,"path":["a",1],"file":"<stdin>","category":"input","message":"Expected another array element at line 1, column 9","status":5,"code":"invalid_input"}
```

启用 `--unbuffered` 后，即使同一条输入产生多个结果，也会逐个刷新。默认模式可以
等到当前记录结束后批量刷新。收集全部输入时仍要等到输入结束。暂存的分组结果会在
所有分组成功后才输出，文件也只在成功后替换。

最后一个示例中，第一行写入标准输出，第二行写入标准错误。把 `--json-errors` 放在
最前面，就能捕获后续选项的解析错误。每个未捕获的命令行错误占一行 JSON。
`kind` 为 `diagnostic`，`category` 取值为 `usage`、`compile`、`io`、`input`
或 `evaluation`，另有错误消息 `message` 和数值退出码 `status`。
能确定文件时，`file` 标明出错的输入文件或过滤器文件。从 0.18.0 起，若 `--rawfile`
或 `--slurpfile` 绑定失败，`io` 诊断的 `file` 会原样保留指定路径。
这也适用于后者读取的 JSON 无效的情况。如果创建、刷新或重命名
`-o` 的临时文件失败，rjaq 0.15.0 会在 `file` 中原样保留命令行指定的
输出目标。`-i` 和 `-o` 冲突时只输出一条 `usage` 诊断，也会标明该目标。

在 Linux 上，0.19.0 及更高版本会报告命令行参数（包括文件名）中的无效 UTF-8。程序按顺序检查参数，
先报告前面选项中的错误。遇到无法解码的参数时，rjaq 以状态码 2 退出，标准输出为空，
`-o` 和 `-i` 都不会创建或替换文件。如果此前已解析 `--json-errors`，rjaq 会向标准错误
写入一条 `usage` 诊断，否则写入纯文本错误。

部分诊断还带有稳定的字符串字段 `code`。如果字段缺失或值未知，请使用
`category` 和 `status` 判断，避免解析 `message` 文本。

| `code` | 含义 |
|---|---|
| `unsupported_group_plan` | 当前查询或输入模式无法执行指定的分组限制。 |
| `group_limit_exceeded` | 加入新键会超过 `--max-groups`。 |
| `group_budget_exceeded` | 单行或其他必需状态无法放入 `--max-group-bytes` 指定的预算。 |
| `spill_disabled` | 下一步需要溢写，但 `--no-spill` 禁止溢写。 |
| `spill_io_error` | 溢写文件操作失败，请检查目录和磁盘。 |
| `invalid_filter` | 过滤器或导入模块编译失败。 |
| `invalid_input` | 输入记录解析失败，包括 `--seq` 模式下已恢复的记录。 |

错误码标明失败的操作。累加器与仍在使用的缓冲区共享空间，可能耗尽剩余预算。
这种情况下允许溢写可能腾出足够的空间，但如果单行已超过全部预算，允许溢写也
无法容纳该行。仅凭 `group_budget_exceeded` 无法判断开启溢写后重试能否成功。

使用 `--no-spill` 时，缓冲区分配方式会影响哪个操作先失败。升级时，如果退出码为 `5`，
请同时处理 `spill_disabled` 和 `group_budget_exceeded`。
扩展[三键示例](https://github.com/Constantine3/rjaq/issues/686)的预算范围后，可以观察到这两种变化。

已恢复的记录仍将 `recoverable` 设为 `true`，将 `status` 设为 `0`。
用户通过 `error(...)` 产生的错误和统计记录都不会带有这些错误码。

定位过滤器语法错误时，请使用 `file` 和从零开始的 UTF-8 字节偏移 `byte`。
偏移从完整源码的开头算起，包括注释和声明。入口过滤器中的 `module`、`include` 和
`import` 声明有语法错误时也会报告偏移。诊断会原样保留传给 `-f` 的路径，
对于内联过滤器则省略 `file`。

从 0.15.0 起，通过 `import` 或 `include` 引入的模块正文有语法错误时，
会报告解析后的模块路径。从 0.18.0 起，还可定位
模块头中的错误，包括元数据和导入别名。多层嵌套时，位置指向实际存在语法错误的文件。
`message` 中的偏移量可能从所解析的正文或元数据开头算起。

如果无法以文本形式读取 `.jq` 依赖，`file` 会给出该文件解析后的路径。
即使有多层嵌套，也会指向实际失败的文件。读取或解析 `import "data" as $cfg` 引入的 JSON 文件失败时同理。
这两类诊断均不含 `byte`，类别仍为 `compile`，错误码仍为 `invalid_filter`，退出状态仍为 3。
如果读取入口脚本本身失败，`file` 保留传给 `-f` 的原始路径，类别为 `io`，退出状态为 2。

对于 JSON 记录，`line` 是记录的起始行号，
从 1 开始，字节偏移从该行开头起算。流式解析错误包含读取器报告的行号、列号
`column` 和路径 `path`。换行处的列号可能为 0。

在此模式下，`--group-stats` 的统计记录会增加值为 `group-stats` 的类型字段。
`--stream-errors` 仍把可恢复的错误作为数据写入标准输出。`-e` 的正常返回码、
过滤器主动写入标准错误的内容、交互模式和测试文件运行器都保持原有行为。
详见[兼容性说明](compatibility.zh-CN.md#脚本调用选项)。

## 标准输入与单独的短横线

单独的 `-` 出现在文件名之间或 `--args` 之后时，rjaq 会跳过它，没有任何提示。
没有输入文件时，rjaq 照常读取标准输入。如果同时给出文件名，则不读取管道传入的记录。
退出码仍遵循文件、过滤器和 `-e` 的常规规则。

给出过滤器之后，`--` 后面的 `-` 表示名为 `-` 的文件，或传给 `--args` 的字符串。
例如，`rjaq -c . -- -` 读取名为 `-` 的文件。而在 `rjaq -c -- -` 中，横线处在过滤器的
位置，因此编译失败，退出码为 3。请在空目录中运行以下示例。

```sh
echo 23 > a.json
echo 42 > ./-
echo 7 | rjaq -c . - a.json
# 23
echo 7 | rjaq -c . /dev/stdin a.json
# 7
# 23
rjaq -c . ./-
# 42
rjaq -nc --args '$ARGS.positional' -- -
# ["-"]
```

jq 1.8.2 对 `-` 的处理不同，移植脚本时请逐一检查。
标准输入为 `7`，文件同上时，每条命令的退出码均为 0，输出如下：

| 参数 | rjaq | jq |
| --- | --- | --- |
| `-c . -` | `7` | `7` |
| `-c . - a.json` | `23` | `7`, `23` |
| `-c . -- -` | `42` | `7` |
| `-c . ./-` | `42` | `42` |
| `-nc --args '$ARGS.positional' -` | `[]` | `["-"]` |
| `-nc --args '$ARGS.positional' -- -` | `["-"]` | `["-"]` |

如需同时读取标准输入和文件，请把 `-` 换成 `/dev/stdin`。文件名为 `-` 时写成 `./-`。
要传入字符串 `-`，请在过滤器之后加上 `--`。这些写法在 jq 中结果相同。
[选项测试](../tests/flags.py)固定了 rjaq 处理单独 `-` 的结果。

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

## 为失败选择明确的退出码

在 Linux 上，rjaq 0.17.0 只保留传给 `halt_error` 的 32 位有符号整数的低 8 位。
请分别运行以下命令，最后一条的退出码为 7。

```sh
rjaq -nc '"bad" | halt_error(256)'
rjaq -nce '"bad" | halt_error(-256)'
rjaq --json-errors -nc '0, ("bad" | halt_error(7))'
```

三条命令都只向标准错误写入 `bad`，没有换行符，使用 `--json-errors` 时也一样。
前两条均以 0 退出，标准输出为空。最后一条先输出 `0` 和 LF，再停止运行。
使用 `-i` 或 `-o` 时，即使退出码为 0，停止执行也会丢弃当前文件的暂存输出。

只有在明确希望返回成功时才用 `halt_error(0)`。如果脚本依赖退出码判断失败，
请使用经过验证的固定非零值（如 `7`），并把计数写入消息。直接把计数用作退出码时，
256 的倍数会变成 0。无论是否使用 `-e`，退出码为 0 都不能证明文件已替换。
参见[选项测试](../tests/flags.py)中的 `test_halt_error_exit_codes`。

## 在运行脚本前查询选项

从 0.18.0 起，`--capabilities` 会返回带版本号的选项清单。只读取已知的 `schema` 和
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

从 0.17.0 升至 0.18.0 时用 `--discovery after`。从 0.18.0（`previous`）升至
0.19.0（`current`）时，两端都能列出选项。新增的 `--max-row-bytes` 记为一项
`addition`。在仓库根目录用已经校验过的两个程序运行以下命令，每次使用新目录。
第二条命令只重跑清单检查。

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --agent-cli both --discovery both --output forward
python3 tests/upgrade.py --before "$previous" --after "$current" --discovery both --case discovery --output replay
```

要检查[工作线程选项](guide.zh-CN.md#为单个-json-文件请求工作线程)，将 `stable` 设为已校验的
0.19.0 发行版路径，`candidate` 设为尚未发布的候选程序路径。两者的 `--version` 输出相同。
可以直接检查选项总数和清单中是否包含该选项。

```sh
for exe in "$stable" "$candidate"; do
  "$exe" --capabilities | "$exe" -c '.options | [length, any(. == "--threads")]'
done
# [44,false]
# [45,true]
python3 tests/upgrade.py --before "$stable" --after "$candidate" \
  --agent-cli both --discovery both --output worker-upgrade
```

预期有 22 项通过，另有一项 `addition`，即新增 `--threads`，没有移除选项。
使用旧版程序时请省略此选项。清单只表明程序支持该选项，实际是否启用工作线程还取决于输入、过滤器和进程限制。

`--discovery` 与 `--agent-cli` 分别指定。两端均为旧版用 `neither`，只有新版提供清单用
`after`，两端都有清单用 `both`，检查升级后失去查询功能用 `before`。旧版必须返回已知的
“未知选项”响应。首次提供清单只记为一项 `addition`。两端都有清单时，新增选项记为新增，
移除或改名会导致失败。省略该参数可保留原有的 22 项检查。只分享记录数量和摘要的
`report.json`。失败详情或变动的选项名可在本地 `discovery.json` 中查看。
其中可能包含意外生成的文件名、`files_hex` 中的文件内容和 `stdin_unread` 标志。
每端最多记录 16 个条目，只保留完整的普通文件内容，每个文件不超过 4 KiB，合计不超过 16 KiB。
值为 `null` 表示跳过了内容，`more_files` 表示还有更多条目。
只有两端都必须与当前源码清单完全一致时，才使用 `--discovery both --current-inventory`。
上一发行版的选项可能更少。

## 限制 CSV 或 TSV 单条记录的大小

从 0.19.0 起，可用 `--max-row-bytes N` 指定正整数上限。默认不限制记录大小，每条逻辑记录重新计数。
按解码前的字节数计算引号、分隔符、转义、多字节文本、单独的 CR 和 CSV 引号内的换行。
只有末尾的 LF 或 CRLF 不计入。遇到末尾的 CR，可能要读取下一个字节或等到 EOF 才能判定。

```sh
printf '7,abc\r\n' | rjaq --max-row-bytes 5 --from csv -c '.[0]'
printf '0,ok\n7,abcz' | rjaq --max-row-bytes 5 --from csv -c --json-errors '.[0]'
```

第一条命令输出 `7`。第二条只输出 `0`，下一条记录一超限就以状态 5 退出。
跳过的列、整行、`-s` 以及 `input` 或 `inputs` 实际读取的记录都遵循同一规则。
捕获错误后，过滤器可以继续执行，但不能再读取该输入的后续记录。原地编辑失败时保留出错的文件。
上限只针对单条记录，一次读入的数组或进程总内存仍可能大得多。

使用 `--json-errors` 时，类别为 `input`，错误码为 `invalid_input`。`file` 标识输入文件，
`line` 为记录起始物理行号，从 1 开始。`byte` 为逻辑记录内的字节偏移，从 0 开始。
示例中 `line` 为 2，`byte` 为 5，即该记录的第六个字节。
传输错误仍属于 `io`，退出状态为 2。

上限无效或输入格式不属于 CSV、TSV 时，即使后面的文件名才选中不兼容格式，
也会在读取输入前返回状态 2。`--check` 和 `--explain` 无需读取数据即可验证选项。
设置上限时，执行计划包含 `max_row_bytes`。

## 区分读取失败和数据格式错误

从 0.18.0 起，读取记录失败时返回 2，覆盖 CSV、TSV、logfmt、CBOR 以及通过 `input` 或
`inputs` 读取的情况。使用 `--json-errors` 时，诊断类别为 `io`，包含读取失败的文件名，
不带 `invalid_input` 错误码。此时标准输出中可能已有先前的结果。JSON 格式错误或
CBOR 数据被截断仍返回 5，类别为 `input`，错误码为 `invalid_input`。

同样的读取失败在 0.17.0 发行版上可能返回 5，类别为 `input` 或 `evaluation`。
在 Linux 上，用 0.18.0（`previous`）和 0.19.0（`current`）单独运行以下检查。它先读取一行 CSV，
再尝试读取目录。如果任一端使用 0.17.0 发行版，该端的检查应当失败。
默认的发布检查用例保持不变。

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --case record-io --output record-io
```

## 原地编辑时保留 CBOR 输出格式

请在临时副本上操作。用 `--to cbor` 指定输出格式，再读回文件，核对值和数据项数量。
以下示例写入一个整数，读回时只输出 `1` 和 LF。

```sh
printf '\001' > n.cbor &&
rjaq -ic --to cbor . n.cbor &&
rjaq -c . n.cbor
```

`--from cbor` 只指定读取格式。每次调用只用一种输出格式，若各文件需要不同的输出格式，
请分别执行命令。`--check` 无法验证输入字节、实际写入或写入后的数据项。
这个例子保留了原始字节 `01`，不能据此推断任意 CBOR 数据都能逐字节保留。

**兼容性检查。** 在 0.17.0 中，单用 `-i` 默认写出 JSON。
如果省略显式输出格式，即使用了 `--from cbor`，上述示例也会写入 `31 0a`。
按 CBOR 读回仍会成功，却会得到两个整数 `-18` 和 `10`。
使用 `-o` 时，目标文件的扩展名决定输出格式，显式指定的 `--to` 优先。
用以下命令对比两个本地构建，报告目录应为新目录。

```sh
python3 tests/upgrade.py --before "$previous" --after "$current" --agent-cli both --case cbor-edit --output cbor-edit
```

## 用 `//` 选择路径时保护文件

在 0.17.0 中，`path(.[input] // .x)` 在选择左侧分支时可能消耗掉一次读取错误。
重试时只看到输入结束。使用 `-n` 时，命令可能返回 0，并将已有的 `-i` 或 `-o`
文件替换成空文件。测试旧版时请使用临时副本。

从 0.18.0 起，`path`、`=` 和 `|=` 都会传递 `input` 和 `inputs` 未被捕获的错误。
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
