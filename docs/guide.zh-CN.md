# rjaq 使用与开发指南

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](guide.md) | 简体中文

[项目首页](../README.zh-CN.md) · [开发指南](development.md) · [脚本升级](scripting.md) · [路线图](roadmap.md) · [AI 基准](ai-benchmarks.md)

项目的[兼容性要求](compatibility.md#jq-compatibility-policy)是功能和语法 100% 兼容 jq，目前仍有差异。
在管道里替换 jq 前，请用有代表性的输入执行相同过滤器，对比输出、诊断和退出码。
若流程依赖具体字节，请参照[脚本升级指南](scripting.md)检查。
报告[疑似上游缺陷](compatibility.md#upstream-bugs)时请附最小安全样例。

排查故障时，先在日志平台按时间和服务筛选，再用 rjaq 离线查询导出到本地的
JSONL 文件，典型规模为几百 MB 到几 GB。使用部分输出前请检查标准错误和退出码。
即使是流式查询，也可能需要保留一条大记录或大量不同的键。在 Rattle 达到生产可用
之前，请仅在受限环境中运行，勿接入在线请求链路。

## 安装

### 在 Linux 上使用 Homebrew

本仓库同时用作 Homebrew tap。[配方](../Formula/rjaq.rb)会安装 Linux x86-64
发行版二进制文件，并校验 SHA-256。当前 Rattle 工具链只支持 Linux x86-64，
暂时没有原生 macOS 或 ARM 版本。

```sh
brew tap constantine3/rjaq https://github.com/Constantine3/rjaq.git
brew install constantine3/rjaq/rjaq
rjaq --version
```

如果 Homebrew 提示配方尚未受信任，请先查看[配方](../Formula/rjaq.rb)。
确认后运行 `brew trust --formula constantine3/rjaq/rjaq`，再重试安装。

升级时依次运行 `brew update` 和 `brew upgrade constantine3/rjaq/rjaq`。

### 直接下载

[rjaq 0.19.0](https://github.com/Constantine3/rjaq/releases/tag/v0.19.0) 提供静态链接的
Linux x86-64 二进制文件和 SHA-256 校验文件。请在空目录执行以下命令。
运行时无需编译 Rattle。如需从源码构建，请参阅[开发指南](development.md#build)。

```sh
url=https://github.com/Constantine3/rjaq/releases/download/v0.19.0
curl -fLO "$url/rjaq-linux-x86_64" &&
  curl -fLO "$url/SHA256SUMS" &&
  sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  rjaq --version
# rjaq 0.19.0
```

## 快速开始

```sh
printf '%s\n' '{"users":[{"name":"Ada","active":true},{"name":"Lin","active":false}]}' |
  rjaq -r '.users[] | select(.active) | .name'
# Ada

rjaq -nc 'def square: . * .; [range(5) | square]'
# [0,1,4,9,16]

echo '{"prices":[2,3,5]}' | rjaq -c '.prices[] *= 2'
# {"prices":[4,6,10]}
```

## 构建

[从源码构建 rjaq，或使用 CI 的预构建编译器](development.md#build)。

## 用法

涉及 `-a`（`--ascii-output`）、`builtins`、`IN`、`INDEX`、`JOIN` 和 `format` 的示例
需要 rjaq 0.16.0 或更高版本。

运行 `rjaq [options] [FILTER] [FILE ...]`。默认过滤器是 `.`，默认从标准输入读取，
输出带缩进的 JSON。用 `-c` 紧凑输出每条记录，用 `-r` 直接输出字符串内容。
使用 `-n` 时，整个 JSON 输入流共用一次以 null 为输入的求值。用 `--help` 查看全部选项。
用 `-f` 执行过滤器文件，用 `-L`、`include` 和 `import` 指定模块搜索路径并加载模块。

如果日志中的 `event` 可能是对象，也可能是只含一个对象的数组，可用
`. as {event:{$id}} ?// {event:[{$id}]} | $id`。匹配或执行后续表达式时
遇到可捕获的错误，才会尝试下一个模式。字段缺失时可以成功绑定为 `null`。
要为值设置默认值，请用 `//`。

字符串插值从右向左求值。依次输入 `1` 和 `2` 时，
`rjaq -n '"\(input):\(input)"'` 返回 `"2:1"`。若要按输入顺序拼接，
可用 `input as $a | input as $b | "\($a):\($b)"`。

函数嵌套调用、参数绑定、尚未完成的模式匹配和字符串插值、递归更新共用 256 个活动栈帧。
带参数的函数每次调用可能占用多个栈帧。每个递归过滤器最多保留 16,384 个待执行的逗号分支。
超过任一上限时会报错，可用 `try` 捕获，未捕获时退出码为 5。累加可用 `reduce`。
能复用栈帧的尾调用仍可能无限循环。

读写器支持扩展 JSON、原始记录、以 NUL 分隔的记录，以及 CSV、TSV、logfmt、
TOML 和 YAML。十进制字面量经过恒等过滤器后会保留原始写法。
整数加、减、乘和取余运算可自动提升到任意精度。浮点运算使用 binary64。

从 0.18.0 起，两个整数相除时，只要其中一个至少有 309 位十进制数字且除数非零，
就把精确的商一次舍入到最接近的 binary64 值，恰在中点时取偶数。
例如，5 和 4 同时乘以 `10^400` 后相除，仍得到 1.25。非正规数结果会保留，
真正的下溢可能得到带符号的零，溢出可能得到无穷大。两个整数均较小
或混有浮点数时，仍先将两个操作数分别转换为 binary64。
除数为零会触发求值错误。需要输出占位符时，用 `try (1 / .) catch null`。
输出 JSON 时，NaN 转为 `null`，无穷大转为同号且绝对值最大的有限 binary64 值。
要在日志中区分这些值，请在格式化之前用 `isnan` 或 `isinfinite` 判断。

```sh
printf 'a=1 b=two\n' | rjaq --from logfmt -c 'keys'
# ["a","b"]

rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

### 查看字段路径和类型

开发版的 `rjaq -c --shape [FILE ...]` 不需要过滤器，从文件或标准输入读取 JSON。
所有文件合并统计，读完后按路径首次出现的顺序输出，每条路径下再按类型首次出现的顺序输出。

```sh
printf '%s\n' '{"tools":[{"ms":5},{"ms":null}]}' '{"tools":[]}' | rjaq -c --shape
# {"path":[],"type":"object","count":2}
# {"path":["tools"],"type":"array","count":2}
# {"path":["tools",null],"type":"object","count":2}
# {"path":["tools",null,"ms"],"type":"number","count":1}
# {"path":["tools",null,"ms"],"type":"null","count":1}
```

`[]` 表示根，路径中的 null 代表任意数组元素。`"x.y"` 这样的键仍是一个字符串。
同一行里每次出现都计数，缺失的字段不计数。字段名本身也可能含敏感信息。
内存中只保留当前值和结构统计。路径超过 32,768 条（含根）或字段名累计超过
2 MiB（按父路径去重）时，以状态 5 退出，不输出部分统计。动态键太多时，
可缩小导出范围，或先选出需要的字段再通过管道交给 `rjaq --shape`。

### 限制输出并保留完整结果

开发版的 `rjaq -c --max-output-bytes 8192 '.message' log.jsonl` 将所有文件的结果
合计限制在 8192 字节以内。上限可以为零。转义、缩进、颜色、记录分隔符、换行和
NUL 结束符都计入。第一条将导致超限的结果不会写到标准输出。命令在标准错误报告上限，
退出码为 5。使用 `--json-errors` 时错误码为 `output_limit_exceeded`。
整个数组只算一条结果，可用 `.[]` 逐个输出完整元素。使用 `-o` 或 `-i` 时，
替换失败的目标文件保持原样。之前用 `-i` 成功替换的文件保留更新。
上限适用于查询结果（含 `--shape`），不限制输入和中间值的大小。帮助、计划和诊断单独输出。

rjaq 默认立即刷新第一条结果，后续结果用 8 KiB 缓冲区批量写出。
等待新输入前和退出前都会刷新。使用 `--unbuffered` 可逐条刷新。
暂存的分组结果和文件替换仍须等到成功完成后才提交。

### 并行读取独立文件

开发版可用 `rjaq --jobs 2 -c 'select(.status >= 500)' a.jsonl b.jsonl` 并行计算独立文件。
结果和错误按文件参数顺序输出。默认单任务，可设为 1–32。
使用[不再变动的导出文件](scripting.md#parallel-files)。共享输入、限制输出字节数或原地编辑时仍按单任务执行。

### 预览长字符串

开发版可用 `rjaq -c --truncate-strings 120 '{id,message}' log.jsonl`。
每个字符串值最多显示 120 个 Unicode 码点，截断时末尾的 `…` 也算一个。
键名、二进制值和查询求值保持不变。上限为正整数，先截断再转义，
最后检查 `--max-output-bytes`。完整导出时省略此选项。需要准确字段路径的
`--shape` 与它互斥。如果同时使用 `-i`，预览值会替换原文件中的值。

### 定位并取回记录

用 `rjaq -c 'select(.level=="error") | {file:input_filename,line:input_line_number,id}' log.jsonl`
定位 JSONL 中的错误。取回第 42 行可用
`rjaq -nc 'first(inputs | select(input_line_number==42))' log.jsonl`。
开发版对每个文件单独计算物理行号，计入空行以及末尾没有换行符的最后一行。
多行值使用结束行号。首次读取前行号为零。再次调用 `input` 前请先保存行号。
两条命令应使用同一份导出文件。

### 跳过损坏的 JSONL 行

开发版可用 `rjaq --skip-invalid --json-errors -c '.id' log.jsonl`。
每个非空 UTF-8 行应含一个 JSON 读取器接受的值。空行、损坏行和多值行会被跳过。
命令在标准错误中汇总已读范围内的跳过总数 `skipped`，并在 `locations` 中列出前八处
文件名和行号。警告本身不改变退出状态，查询错误和读写错误仍会导致失败。
需为完整一行预留内存，并额外校验一次。仅用于 JSONL，与 `-i`、`--seq` 和 `--stream` 互斥。

### 隐藏环境变量

开发版执行 `rjaq --no-env -nc '[$ENV,env]'` 输出 `[{},{}]`。
该选项跳过提供给过滤器的环境变量快照，也适用于模块和 `--run-tests`。
可用 `--arg` 传入指定值。文件、显式参数、模块搜索路径和 `TZ` 等进程设置
不受此选项限制。仍须在受限的离线环境中使用。

### 获取纠错建议

开发版使用 `--json-errors` 可读取可选的 `hint` 字段。
输入 `lenght` 时建议使用 `length`，对数组取 `.a` 时建议使用 `.[].a`。
交互终端会显示相同建议。重定向的纯文本标准错误、捕获的值和退出状态保持不变。

### 在分隔符数据中保留字符串标识符

没有引号的字段可能被读成数字或布尔值，空字段会被读成 `null`。
如果下面这样的标识符需要保留为字符串，可以使用带引号的 CSV。
每条命令先用 JSON 字符串显示编码后的一行，再显示解码后的值和类型。

```sh
row='["-042","042","true",""]'
printf '%s\n' "$row" | rjaq -c 'totsv | ., (fromtsv | [., map(type)])'
# "-042\t042\ttrue\t"
# [[-42,42,true,null],["number","number","boolean","null"]]
printf '%s\n' "$row" | rjaq -c 'tocsv | ., (fromcsv | [., map(type)])'
# "\"-042\",\"042\",\"true\",\"\""
# [["-042","042","true",""],["string","string","string","string"]]
```

对这行 TSV 数据，rjaq 将 `-042` 读成数字 `-42`，jaq 3.2.0
则保留字符串 `"-042"`。两者写出的 TSV 字节相同。

[`--max-row-bytes N`](scripting.md#limit-the-size-of-a-csv-or-tsv-record) 在读取时逐条限制 CSV 或 TSV 记录的大小，按原始字节计数，不含末尾的 LF 或 CRLF。默认不限。

### 查询可执行文件支持的选项

从 0.18.0 起，可单独运行以下命令查询长选项。0.17.0 发行版不支持该选项。
版本号相同的构建可能支持不同的选项，旧版处理方式见[脚本升级指南](scripting.md)。

```sh
rjaq --capabilities
```

成功时返回 0，标准错误为空，标准输出为一行 JSON 对象。`schema` 是整数 1。
`options` 按 ASCII 顺序列出不重复的规范长选项，保留 `--` 前缀，包含 `--capabilities` 自身，
省略短别名、参数个数和单独的 `--` 终止符。命令不读取标准输入、加载绑定、执行过滤器或写入文件。
查询过滤器签名请用 `builtins`，检查具体查询请用 `--check`。

在选项位置重复指定或与其他参数混用时返回 2，标准输出为空。先给出 `--json-errors` 时，
标准错误为 `usage` 诊断。例如，`--capabilities --run-tests` 会报错，
而 `--run-tests --capabilities` 将后者作为测试文件名。`--` 之后或选项值位置的同名文本仍是数据。

### 发送数据前检查查询

从 0.17.0 起，发行版支持 `--check`。直接下载或通过 Homebrew 安装后，
在仓库根目录运行以下命令。
即使上游程序一直保持标准输入打开，两条命令也都以状态码 0 退出，标准输出和标准错误均为空。

```sh
rjaq --json-errors --check -s --max-group-bytes 1048576 -f examples/ai/trace-latest.jq
rjaq --check 'error("must not run")'
```

`--check` 加载变量绑定和模块，编译一次过滤器，检查输出格式，再按参数顺序为每个输入文件名
选择执行计划。没有文件名时检查标准输入。例如，设置了字节预算的分组查询可能通过
`a.json` 的检查，却因 `b.csv` 的格式而失败，即使这两个文件都不存在。
用 `--from json` 可覆盖两个扩展名推断出的格式。首次失败时沿用正常执行的诊断和状态码。
需要结构化诊断时，将 `--json-errors` 放在最前面。

预检可能通过 `-f`、模块导入、`--rawfile` 和 `--slurpfile` 读取辅助文件。
它不会打开位置参数指定的数据文件、读取输入记录、执行过滤器或创建溢写文件。
`-e` 没有可判断的结果。`-i` 和 `-o` 不会改动文件，也不会创建临时文件。
路径冲突、磁盘访问、数据有效性和实际内存用量要到执行时才能确定。
在 `--run-tests` 前指定 `--check` 会报用法错误（状态码 2）。
`--run-tests` 后面的参数仍交给测试程序处理。`--` 之后停止解析选项。

### 查看输入计划

`--explain` 与 `--check` 执行相同的检查，读取相同的辅助文件。所有文件名都通过
规划后，才按参数顺序向标准输出写入计划，每个输入占一行紧凑 JSON。规划失败时
标准输出为空。该模式不会打开位置参数指定的文件，也不会读取输入记录。

```sh
rjaq --explain -s --max-group-bytes 4194304 'group_by(.id) | map(length)'
# {"file":"<stdin>","format":"json","plan":"aggregate","streaming":true,"group_limits":true,"max_groups":null,"max_group_bytes":4194304,"spill_allowed":true}
```

- `file` 是传入的文件名，未指定时为 `<stdin>`。
  `format` 是推断出的输入格式，或由 `--from` 指定的格式。
- `plan` 表示读取策略，取值包括 `records`、`path`、`fields`、
  `direct`、`summary`、`events`、`projected-events`、`shape` 和 `aggregate`。
- 读取器可增量处理输入时，`streaming` 为真。普通整批读取、空输入模式、
  `--from yaml` 和 TOML 均为假。增量折叠也可能等到输入结束才输出。
- 首层分组表支持限制时，`group_limits` 为真，即使当前没有设置限制。
  使用 `-s` 时，`length` 和 `group_by(.k) | length` 都使用 `aggregate`，
  只有后者支持限制。
- `max_groups` 和 `max_group_bytes` 是配置的整数上限，未设置时为 `null`。
  只有设置字节预算且未指定 `--no-spill` 时，`spill_allowed` 才为真。
  实际计数请在执行时用 `--group-stats` 查看。运行时是否回退、是否物化中间结果、
  RSS 峰值和溢写量取决于数据。

`--explain` 与 `--check`、`-i`、`-o` 或后续的 `--run-tests` 同用会报用法错误
（状态码 2）。其他输出选项仍会经过校验，但不影响计划的 JSON 格式。
计划包含文件名，不包含过滤器源码或变量绑定值。

### 在进程内存受限时启动

Linux x86-64 候选版为 Rattle 的泛型类型和方法表预留 192 MiB 虚拟地址空间。
采用默认的 256 MiB 预留量时，Linux 可能连 `rjaq --version` 都无法加载。

[启动测试](../tests/agent_cli.py)每次只把一项软限制设为 256 MiB，分别测试地址空间
（`RLIMIT_AS`）和数据段（`RLIMIT_DATA`）。剩余的 64 MiB 还要容纳计入该限制的其他内存。
测试检查 `--version`、标准输入与文件的字段查询，以及结构化输入错误。
这些检查无法确定其他任务的最低内存需求。常驻内存和容器配额有各自的衡量方式。

如果空间不足，Linux 仍可能无法加载程序，此时程序还来不及输出诊断。
缩小后的表空间耗尽或执行期间内存不足也可能导致进程终止。

### 查询可用的过滤器

选择过滤器前，可用 `builtins` 查询当前可执行文件的能力。它按 jq 兼容的
格式返回一个已排序、去重的 `name/arity` 字符串数组，每个重载各占一项。
清单包含公开常量、`@html/0` 等具名格式化器及 `builtins/0` 本身。
其中不含 `..` 等运算符、局部定义、模块别名或变量。局部定义可以覆盖
调用，但不会改变底层清单。

```sh
rjaq -nc 'builtins | any(. == "trimstr/1")'
# true
rjaq -nc 'builtins | map(select(startswith("sum/")))'
# ["sum/0","sum/1"]
```

加上 `-n` 后，查询不会读取标准输入。请检查所需的具体签名。
即使版本号相同，各个构建的清单也可能不同，rjaq、jq 和 jaq 之间也有差异。

### 过滤器与隐藏文件

如果通过 Homebrew 或直接下载的方式安装了 v0.14.0，请参阅
[v0.14.0 指南](https://github.com/Constantine3/rjaq/blob/v0.14.0/docs/guide.zh-CN.md)。
运行下列示例前请检查 `rjaq --version`，需要 `rjaq 0.15.0` 或更高版本。
在本地[构建](#构建)后，请使用 `./bazel-bin/rjaq`。

0.15.0 包含 [#20](https://github.com/Constantine3/rjaq/pull/20)，新增了
`trimstr` 和 `totype`，并把文件名恰好为 `.csv` 时的默认格式从 CSV 改为 JSON。
在 v0.14.0 发行版中调用其中任一过滤器都会提示过滤器未定义，并以状态码 3 退出。

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'trimstr("::")'
# agent

printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(totype(isnumber; null))'
# [7,8,null]
```

`trimstr(s)` 先移除一次匹配的前缀，再从剩余字符串中移除一次匹配的后缀。
参数为空字符串时，输入保持不变。

`totype(p; e)` 在输入满足 `p` 时保留原值。否则，它用 `fromjson` 解码输入，
逐个检查解码后的值，只对仍不满足条件的值执行 `e`。无效 JSON 会引发解析错误，
可用 `try` 处理。

对于上面两组输入，在 v0.14.0 中运行以下命令也能得到相同结果。
第二条命令遇到无法转换为数字的字符串时，会返回 `null`。

```sh
printf '%s\n' '"::agent::"' | rjaq -r 'ltrimstr("::") | rtrimstr("::")'
# agent

printf '%s\n' '[7,"8","false"]' | rjaq -c 'map(try tonumber catch null)'
# [7,8,null]
```

### 在运行时选择文本格式化器

jq 1.8.2 扩展 `format(name)` 会按顺序对原始输入运行每个选中的格式化器。
可用名称有 `text`、`json`、`csv`、`tsv`、`html`、`uri`、`urid`、
`sh`、`base64` 和 `base64d`。未知名称和非字符串参数会引发可捕获的错误。
名称流为空时不输出结果。

```sh
rjaq -nc '"a b&" | format("uri","html")'
# "a%20b%26"
# "a b&amp;"
printf '%s\n' '"雪"' | rjaq -c --arg fmt uri 'format($fmt)'
# "%E9%9B%AA"
```

即使局部过滤器覆盖了静态格式化器，这些名称仍直接选择内置实现。
XJON 和字节字符串沿用静态形式的规则。`@base64d` 和 `format("base64d")`
接受省略尾部填充的输入，返回文本，用 U+FFFD 替换无效 UTF-8 序列。
要严格校验填充并保留原始字节，请用 `decode_base64`。
`@urid` 和 `format("urid")` 要求每个 `%` 后有两位十六进制数字，
解码结果必须是有效的 UTF-8，`+` 保持原样。要保留原始字节或不完整的转义，
请用 `decode_uri`。
即使输入是 Unicode JSON，rjaq 的 `html`、`sh` 和 `csv` 也会保留嵌入的 NUL 字符。
jq 1.8.2 会把每个 NUL 替换为反斜杠和数字 0（`\0`）。

### 逐个处理文件或合并求值

读取 JSON 文件时，`-n` 只运行一次过滤器。`inputs` 按参数顺序读取文件，读到哪个
才打开哪个。`-s` 将同一输入流收集成一个数组。用 `-` 指定读取标准输入的位置。
当文件末尾没有换行符时，rjaq 采用[上游的 JSON 边界修复](https://github.com/jqlang/jq/blob/f1e5d562ac933c98bb94f761aa45926da9e42e95/src/util.c#L338-L347)。
jq 1.8.2 可能把相邻的数字合成一个数。`-Rs` 直接拼接原始字节，不插入分隔符。
要分别统计各文件，请逐个运行。

请在临时目录中运行。

```sh
printf '11\n' > first.json
printf '22\n' > second.json
rjaq -nc 'reduce inputs as $n (0; . + $n)' first.json second.json
# 33
rjaq -cs . first.json second.json
# [11,22]
for f in first.json second.json; do rjaq -cs add "$f"; done
# 11
# 22
```

`-i` 以及 JSON 和原始文本以外的输入格式仍逐个文件处理。
使用 `-s` 时，单个 YAML 文档会被放入数组。无论通过 `.toml` 文件名推断格式，
还是用 `--from toml` 指定格式，TOML 文档都保留为对象。用 `[.]` 可将它放入单元素数组。

```sh
printf 'a: 1\n' | rjaq -cs --from yaml .
# [{"a":1}]
printf 'a = 1\n' | rjaq -cs --from toml .
# {"a":1}
printf 'a = 1\n' | rjaq -cs --from toml '[.]'
# [{"a":1}]
```

### 在管道关闭前读取 YAML

从 0.19.0 起，运行 `rjaq --from yaml-stream --unbuffered -c .` 可逐份查看已读完的文档。
发送数据前，运行 `rjaq --check --from yaml-stream .` 可检查是否支持该模式。
`--capabilities` 清单只列选项名称，省略具体格式值。

让 `...` 单独成行并换行，或以 `---` 后接空格、制表符或换行开始下一份文档。
末份文档没有边界时需等到输入结束。用 `-nc 'first(inputs)'` 可以提前退出。
每份文档单独解析锚点。后续语法或 UTF-8 错误不会撤回已写到标准输出的值。
`-i` 失败时保留该文件原样。输出 YAML 请用 `--to yaml`。
键或值为完整字符串 `<<` 或 `=` 时，写入器会加上引号，让旧版读取器将其保留为文本。
内存用量取决于当前文档和保留的值。`-s` 会收集整个文件的输入。
使用 `.` 时，`--explain` 显示 `"plan":"records"` 和 `"streaming":true`。
不能与 `--stream`、`--seq` 合用。
此模式仅用于输入。`--from yaml`、`.yaml`、`.yml` 和 `fromyaml` 仍读取完整文本。

### 比较以 LF 或 CRLF 结尾的原始文本行

在 Linux 上，rjaq 和 jaq 3.2.0 的 `-R` 会去掉紧挨 LF 之前的一个 CR。
jq 1.8.2 会保留这个 CR，因此脚本的退出码可能不同。

```sh
for tool in rjaq jq; do
  status=0
  printf 'ready\r\n' | "$tool" -Rce '. == "ready"' || status=$?
  printf '%s exit %s\n' "$tool" "$status"
done
# true
# rjaq exit 0
# false
# jq exit 1
printf 'ready\r\n' | rjaq -Rce 'rtrimstr("\r") == "ready"'
# true
```

如果每条记录都以 LF 或 CRLF 结尾，且行尾的 CR 不可能是数据，
最后一个比较在三种工具上都输出 `true`，退出码为 0。
文件末尾单独出现的 CR 在三种工具中都是数据，使用 `rtrimstr("\r")` 会把它也删掉。
要保留所有换行符，可用 `-Rs` 一次读入完整输入。

### 输出文件与退出码

用 `-o FILE` 或 `--output FILE` 把结果写入文件。未使用 `-i` 时，目标也可以是输入文件之一。
rjaq 先在同一目录写入临时文件，成功后再替换目标文件。0.15.0 使用较短的临时文件名。

两个版本都把 `.data.csv` 识别为 CSV 文件。把下面的数组写入名为 `.csv` 的文件时，
v0.14.0 发行版默认写入 `1,2`，v0.15.0 默认写入 `[1,2]`。
要让两个版本都写入 JSON，可加上 `--to json`。

```sh
d=$(mktemp -d) &&
  rjaq -nco "$d/.csv" --to json '[1,2]' &&
  cat "$d/.csv"
# [1,2]
```

使用 `-i` 时，rjaq 会在成功处理每个输入文件后替换该文件。如果还用 `-o` 指定了
单独的输出文件，命令成功后该文件为空。在 rjaq 0.14.0 发行版和 jaq 3.2.0 中，
**把输入文件指定为输出目标可能会清空该文件**。0.15.0 会检测这种冲突，
在改动任何文件前以状态码 2 退出。检查覆盖 `data.json` 和 `./data.json` 等不同写法，
也能识别通过父目录符号链接访问同一文件的情况。名称不同的硬链接和路径末尾的符号链接
视为独立目录项。后续文件处理失败时，之前已完成的替换仍然保留。

读取 JSON 记录并写入标准输出时，求值错误只会中止当前记录。之前的输出会保留，
程序也会继续处理下一条记录。例如，`printf '2\n0\n3\n' | rjaq -c '6 / .'`
会输出 `3` 和 `2`，在标准错误中指出第 2 行出错，并返回 5。如需默认值，可写
`try (6 / .) catch null`。遇到无效 JSON 时仍会停止读取。使用 `-i` 或 `-o`
时，出错的文件不会被替换。

执行成功且使用 `-e` 时，退出码取决于**所有输入中最后输出的值**。最后一个值为 `false`
或 `null` 时返回 1，其他值返回 0，完全没有输出时返回 4。最后一个文件的内容
全部被过滤时，之前的输出仍决定退出码。
参见[原地编辑示例](scripting.md#exit-status-after-in-place-edits)。

**退出码为 1 或 4 时，文件也可能已成功替换。** 使用 `-o FILE` 时，
最后输出的 `false` 或 `null` 会写入目标文件，完全没有输出则会清空目标文件。
遇到 `halt` 或求值错误时，尚未完成的替换会被取消，即使 `halt` 返回 0 也是如此。
用法或文件错误返回 2，编译错误返回 3，输入或求值错误返回 5。

### ASCII 输出

使用 `-a` 或 `--ascii-output`，将 JSON 字符串和对象键转义为与 jq 兼容的
ASCII 文本。配合 `-r`、`-j` 或 `--raw-output0` 时，字符串也会加上引号。
`-j` 省略换行符。使用 `--seq` 时，原始字符串仍不加记录分隔符。

```sh
printf '%s\n' '{"é":"🚀"}' | rjaq -ac .
# {"\u00e9":"\ud83d\ude80"}
printf '%s\n' '"雪"' | rjaq --ascii-output -r .
# "\u96ea"
```

该选项适用于 JSON、`raw` 和 `raw0` 输出。其他输出格式（包括根据文件扩展名
推断的格式）会导致命令以状态码 2 退出。用 `--to json` 可以覆盖扩展名推断结果。
输入解码、`tojson` 和默认的 UTF-8 输出保持不变。

不加 `-a` 时，`--raw-output0` 输出不带引号的字符串并以 `0x00` 分隔字节结尾，
遇到解码后含有 NUL 的字符串会报错。由于 shell 变量无法保存 NUL 字节，请将二进制输出
写入文件，并在读取字节前先检查 `rjaq` 的退出码。
详见 [NUL 分隔输出](scripting.md#nul-delimited-output)。

### 脚本调用选项

从 0.13.0 起，`--args` 和 `--jsonargs` 决定如何把过滤器之后的后续参数放入
`$ARGS.positional`。前者保留字符串，后者用与 `--argjson` 相同的扩展 JSON
解析器，将每个参数解析为单个值。传 JSON 字符串时，需在 shell 参数中保留双引号。
位置参数中的 JSON 无效时退出码为 2。命名参数的行为不变。使用 `--` 结束选项解析，
当前参数模式仍然有效。

```sh
rjaq -nc --args '$ARGS.positional' worker --jsonargs 3 false '{"ok":true}'
# ["worker",3,false,{"ok":true}]
```

- 为方便移植，请在[绑定参数](scripting.md#repeated-argument-names)时使用不同的名称。
- 将 `--json-errors` 放在最前面，后续选项出错时就能获得
  [结构化诊断](scripting.md#output-buffering-and-diagnostics)。
- 要[同时读取标准输入和文件](scripting.md#standard-input-and-a-lone-dash)，
  请明确指定 `/dev/stdin`。

## 智能体执行轨迹与模型上下文日志

### Claude Code、Codex 和服务端日志

在仓库根目录用开发版查询这些简化的模拟导出文件。
[Claude Code](https://code.claude.com/docs/en/headless) 使用 `--output-format stream-json`，
[Codex](https://learn.chatgpt.com/docs/non-interactive-mode) 使用 `codex exec --json`。
按事件类型筛选。前两条命令分别定位失败结果和统计每个已完成轮次的输出 token 数。

```sh
rjaq -c 'select(.type=="result" and .is_error) | {line:input_line_number,subtype,duration_ms}' examples/ai/claude-code.jsonl
rjaq -c 'select(.type=="turn.completed") | {line:input_line_number,tokens:.usage.output_tokens}' examples/ai/codex.jsonl
rjaq -c --shape examples/ai/server.jsonl
rjaq --no-env --max-output-bytes 512 --truncate-strings 16 -c 'select(.status>=500) | {line:input_line_number,request_id,status,message}' examples/ai/server.jsonl
rjaq -nc 'first(inputs | select(input_line_number==2))' examples/ai/server.jsonl
```

最后三条命令依次查看服务端日志字段、预览 HTTP 错误、取回第 2 行的完整消息。
分享前先在本地检查内容。换成自己的导出文件时，文件和行号要一起替换。

### 匹配工具与模型调用

可以在仓库根目录试用两组模拟数据，分别是[智能体执行轨迹](../examples/ai/trace.jsonl)
和[模型请求与响应](../examples/ai/context.json)。

只把匹配的失败记录交给智能体，省略提示词和工具参数。

```sh
rjaq -c --arg run trip 'select(.run_id == $run and .status == "error") |
  {call_id, tool, attempt}' examples/ai/trace.jsonl
```

按运行汇总 token 用量、工具重试和失败。

```sh
rjaq -cs -f examples/ai/trace.jq examples/ai/trace.jsonl
```

检查工具是否返回结果，统计请求中的文本量。

```sh
rjaq -c -f examples/ai/context.jq examples/ai/context.json
```

[轨迹过滤器](../examples/ai/trace.jq)按运行汇总 token 用量、工具重试和失败情况。
在每次运行中，每个模型调用的追踪区段（span）和每次工具调用尝试都只取 `seq` 最大的快照，
避免因快照重复或延迟到达而多计。示例中的 `trip` 运行使用了 380 个输入 token 和
86 个输出 token。天气工具第二次调用成功，两次尝试共耗时 285 毫秒。
该示例用 `-s` 将整个文件载入内存。处理较大的导出文件时，可用
`rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`
逐条查看失败记录。

[上下文过滤器](../examples/ai/context.jq)每次处理一个 JSON 对象，也支持 JSONL 文件。
它在每个请求内按调用 ID 匹配工具结果，输出模型和工具名称、计数及完成状态。
摘要不包含消息正文、工具参数或图片 URL。`text_bytes` 统计消息字符串和文本块中的
UTF-8 字节数。`total_tokens` 取自响应中的用量信息，缺失时为 `null`。

### 超大单条 JSON

查询 `.usage.total_tokens` 或 `.messages[8191].role` 这类固定路径时，
rjaq 会自动跳过无关值，仍会校验整条记录。支持带引号的键名和非负整数下标，
重复键取最后一次出现的值。`.messages[0].content | length` 这类管道也可使用该优化。
动态下标和常规更新表达式沿用通用解析。直接输出的子树仍需放进内存。

给[固定字段设置默认值](ai-benchmarks.md#fixed-fields-with-defaults)时，
如果字段缺失或值为 `null` 或 `false`，`.usage.total_tokens // 0` 返回零。
用 `.usage.total_tokens // empty` 可以跳过这些结果。当 `//` 位于最外层、
路径只含非可选对象键，且右侧是标量字面量或内置的 `empty` 时，
rjaq 0.15.0 可以跳过无关数据。从 0.18.0 起，这类路径还可以包含[固定的非负数组下标](ai-benchmarks.md#indexed-paths-with-defaults)。
例如，`.messages[0].usage.total_tokens // 0` 会跳过消息正文，仍会检查它的语法。
负下标、可选查找、动态下标和切片不适用这条规则。
如果右侧是 `.tail.num` 这类能访问原记录的表达式，读取器会保留整条记录。

只取响应里的一个字段，跳过请求正文。

```sh
rjaq -c '.response.usage.total_tokens' examples/ai/context.json
# 314
```

匹配到第一个事件就返回，无需等待输入结束。

```sh
rjaq -nc --stream \
  'first(inputs | select(.[0] == ["request","model"])) | .[1]' examples/ai/context.json
# "demo-planner"
```

只输出坏记录的错误信息和 JSON 路径。

```sh
printf '%s\n' '{"tokens":bad}' '{"tokens":2}' |
  rjaq -c --stream-errors 'select(.[0] | type == "string")'
# ["Invalid numeric literal at line 1, column 14",["tokens"]]
```

[流式事件](https://jqlang.org/manual/v1.8/#streaming)保留输入顺序和重复键。
`--stream` 遇到标量或空容器时输出 `[path,value]`，非空容器结束时输出
`[lastChildPath]`。例如 `[1,{}]` 会依次产生 `[[0],1]`、`[[1],{}]` 和 `[[1]]`。
用 `length == 2` 排除重复最后一个子项路径的结束事件。
下面两条查询分别返回模型名称及其 Unicode 字符数。

```sh
rjaq --stream 'select(length == 2 and .[0] == ["request","model"]) | .[1]' examples/ai/context.json
rjaq --stream 'select(length == 2 and .[0][-1] == "model") | (.[1] | length)' examples/ai/context.json
```

在 `--stream` 和 `--stream-errors` 模式下，解析器可以在分配字符串前判断
完整路径或由整数字面量指定的路径分量是否匹配。例如，组合使用
`.[0][0] == "messages"` 和 `.[0][-2] == "usage"` 可以检查首个和倒数第二个
分量。缺失的分量按 `null` 比较。动态下标和切片仍使用普通事件处理。
跳过的正文仍会校验，字符数按解码后的
Unicode 标量分块计算，包括跨缓冲区的转义。只取路径的 `.[0]` 也会跳过正文。
当前路径及对象键仍需放入内存。返回原值或收集完整事件时可能需要容纳整条字符串。
任意读取输入的过滤器、`-s` 和 `-n` 沿用普通事件处理。

遇到 JSON 语法错误时，`--stream` 保留已输出的事件，以状态码 5 退出。
`--stream-errors` 自动开启流式解析，输出 `[message,path]`，从下一行继续读取，
适合处理 JSONL。两种模式都要求对象键为字符串。原始文本输入选项仍按原有方式工作。

### 从事件重建值

`tostream` 把已有的值转换为事件。`fromstream(f)` 读取 `f` 产生的事件，
每重建一个完整的值就输出一次。使用 `-n --stream` 时，过滤器可以通过
`inputs` 从第一个事件开始读取。

```sh
printf '%s\n' '{"k":[1,{}]}' | rjaq -c 'fromstream(tostream)'
# {"k":[1,{}]}

printf '%s\n' '[{"id":1},0,[],{},{"id":2}]' | \
  rjaq -nc --stream 'fromstream(1 | truncate_stream(inputs))'
# {"id":1}
# {"id":2}
```

第二条查询逐条重建记录，内存需要能容纳单条记录。`1 | truncate_stream(inputs)`
只保留深度大于一的路径，再去掉第一个分量。因此它会跳过数组里的标量和空容器，
也会跳过外层数组的结束事件。用 `first(...)` 包裹整个过滤器，可以在重建第一条
完整记录后停止。稀疏数组和不完整输入的处理方式见[流式过滤器的限制](compatibility.md#stream-filters)。

### JSON 文本序列

从 0.14.0 起，`--seq` 读取以 ASCII 记录分隔符（RS，`0x1e`）开头的 JSON 文本。
每个 JSON 结果前都有 RS，默认以换行符结束。第一条命令会在标准错误上报告坏记录，
标准输出保留两个数字。第二条命令从跨行数组中逐条提取对象的 ID。
第三条命令保留已完成行的 ID 3，丢弃 ID 为 77 的未完成行，再为下一行输出
`null`，退出码为 1。

```sh
printf '\0361\n\036bad\n\0362\n' | rjaq --seq -c . | od -An -tx1
# 1e 31 0a 1e 32 0a

printf '\036[\n{"id":1},\n{"id":2}\n]\n' |
  rjaq --seq -nc --stream 'fromstream(1 | truncate_stream(inputs)) | .id'

printf '\036[{"id":3},{"id":77,}]\n\036[{"ok":1}]\n' |
  rjaq --seq -nce --stream 'fromstream(1 | truncate_stream(inputs)) | .id'
```

解析出错时，`--seq` 跳过下一个 RS 之前的全部内容。`--stream` 会保留已经输出的事件。
恢复时，`fromstream(inputs)` 会丢弃尚未重建完成的值。配合
`1 | truncate_stream(inputs)` 使用时，只丢弃未完成的那一行。
在任一实时事件源后接一条或多条恒等管道（如 `inputs | . | .`）时，恢复边界保持不变。
按词法作用域解析到任一实时事件源的零参数本地别名也会保留这个边界。
递归别名、被用户定义遮蔽的内建函数，以及构造或过滤事件的别名不会传递恢复边界。
使用 `--stream-errors` 可把错误作为 `[message,path]` 发到标准输出。否则，
把 `--json-errors` 放在最前面，就能在标准错误上收到带 `"recoverable":true`
和 `"status":0` 的 JSON 诊断。`-e` 仍按最后一个结果决定退出码。
不加 `--seq` 时，`--stream-errors` 仍按 JSONL 的换行符恢复。

普通模式需要在内存中容纳当前值，`-s` 会收集整个文件。处理超长字符串时，
用 `--stream` 选择路径或计算长度。顶层数字后请保留换行符，避免数字被当作截断值丢弃。
原始字符串输出不加 RS。其他输入输出格式及分组内存限制不支持序列模式。
详见[兼容性说明](compatibility.md#json-text-sequences)。

### 流中查找相等值

大写的 `IN` 在 jaq 3.2.0 的过滤器基础上扩展了 jq 1.8.2 的用法。
`IN(s)` 将输入与 `s` 产生的值逐个比较。每当 `s` 产生一个候选值，
`IN(src; s)` 都会对原始输入重新运行 `src`。两种形式一旦匹配就停止并返回
`true`，查找结束仍未匹配则返回 `false`。匹配前遇到的错误会向上传递。

```sh
printf '%s\n' '{"kind":"timeout"}' '{"kind":"ok"}' |
  rjaq -c 'select(.kind | IN("error","timeout"))'
# {"kind":"timeout"}
printf '%s\n' '[2,3]' | rjaq -c 'IN(.[]; 1,2)'
# true
```

### 流式聚合

对 JSON 数组或 JSONL 文件，rjaq 能边读边计数或求和。直接使用普通过滤器即可。
`--stream` 会把过滤器接收的输入改为事件。

统计一次模型请求中的消息数。

```sh
rjaq '.request.messages | length' examples/ai/context.json
# 7
```

统计 JSONL 记录数，无需保留所有记录。

```sh
rjaq -s length examples/ai/trace.jsonl
# 10
```

以下三种写法都能合计示例中各条消息的 token 数。

```sh
data='{"messages":[{"tokens":120},{"tokens":8}]}'
printf '%s\n' "$data" | rjaq '.messages | map(.tokens) | add'
printf '%s\n' "$data" | rjaq 'sum(.messages[].tokens)'
printf '%s\n' "$data" | rjaq 'reduce .messages[] as $m (0; . + $m.tokens)'
# 128
```

`sum` 和 `sum(filter)` 是 rjaq 扩展。它们忽略 `null`，没有数值时返回 `0`，
遇到其他非数值会报错。要与 jq、jaq 共用过滤器，可使用 `add`，空数组会返回 `null`。

要让空 JSONL 文件也返回零，把最后一个 `// 0` 写在 `add` 后面。

```sh
printf '%s\n' '{"usage":{"total_tokens":5}}' '{}' '{"usage":{"total_tokens":false}}' |
  rjaq -cs 'map(.usage.total_tokens // 0) | add // 0'
# 5
```

使用 `-s` 时，只含非可选字符串键的固定路径可以流式处理。内层 `// 0` 将缺失、
为 `null` 或为 `false` 的计数替换为零。也可以像 `map(.n) | add // 0` 这样
省略内层默认值，直接把各字段值交给 `add`。只有当 `add` 成功返回 `null`
或 `false` 时才使用末尾的默认值。字符串、数组和对象仍按原规则相加，
结果增大时也会占用更多内存。

优化覆盖固定路径、简单字段映射，以及用字面量初始化的单累加器归约。
字符串的 `length` 分块统计 Unicode 字符，对象的 `length` 会保留去重后的键。
多结果更新、动态路径和读取额外输入的过滤器沿用通用求值器。
选中的大字段或持续增长的累加器仍会占用相应内存。
记录中任何位置存在语法错误时，都不会输出该条记录的聚合结果。

对可能缺少计数字段的 JSONL 日志，使用 `-n` 让内置的 `inputs`
从第一条记录开始读取整个输入。

```sh
printf '%s\n' '{"tokens":2}' '{}' '{"tokens":false}' '{"tokens":3}' |
  rjaq -nc 'reduce inputs as $row (0; . + ($row.tokens // 0))'
# 5
```

[单层字段求和](ai-benchmarks.md#summing-optional-counters)只需保留当前记录和累加器。
从 0.18.0 起，也可以用同样的方式处理[嵌套计数器](ai-benchmarks.md#summing-nested-counters)。

```sh
printf '%s\n' '{"usage":{"total_tokens":2}}' '{}' '{"usage":{"total_tokens":0}}' |
  rjaq -nc 'reduce inputs as $row (0; . + ($row.usage.total_tokens // 7))'
# 9
```

使用一个行变量，以数字字面量为初值，更新表达式形如 `. + ($row.path.to.key // 7)`。
路径的每一层都必须是固定的字符串键，不能带 `?`。默认值可以是任意数字字面量，
字段缺失或值为 `null`、`false` 时使用。零会原样参与求和。输入为空时返回初值。
多个初值或能产生多个结果的默认表达式可能需要保留之前的记录，供其他分支再次使用。

### 按键建立行索引

大写的 `INDEX` 在 jaq 3.2.0 的过滤器基础上增加了 jq 1.8.2 的索引功能。
`INDEX(key)` 遍历输入数组或对象中的值。`INDEX(stream; key)` 从
`stream` 取行。对每一行运行 `key`，将它产生的每个结果用 `tostring`
转为字段名。没有键的行会被跳过。遇到重名字段时保留最后一行的内容，
字段位置由首次出现的顺序决定。成功后只输出一个对象。内存用量随保留的
键和行的总大小增长。

```sh
printf '%s\n' '[{"id":"a"},{"id":"b"}]' | rjaq -c 'INDEX(.id)'
# {"a":{"id":"a"},"b":{"id":"b"}}
printf '%s\n' '{"id":7}' '{"id":"7","n":2}' | rjaq -nc 'INDEX(inputs; .id)'
# {"7":{"id":"7","n":2}}
```

### 一次扫描生成多项统计

```sh
rjaq -cs -f examples/ai/trace-summary.jq examples/ai/trace.jsonl
rjaq -cs 'group_by(.status) | map({status:.[0].status,n:length})' examples/ai/trace.jsonl
rjaq -c '{model:.request.model,n:(.request.messages|length),tokens:.response.usage.total_tokens}' examples/ai/context.json
```

[流式摘要](../examples/ai/trace-summary.jq)按 `run_id` 分组。每组用 `call_id` 去重调用，
用 `[.call_id,.attempt]` 去重尝试，`attempt` 大于 1 表示重试。`events` 和 `errors`
统计原始事件，因此重复上报的错误会重复计数。示例中 `trip` 有 9 条事件、2 次工具调用、
3 次尝试、1 次重试和 1 条错误事件。需要根据 `seq` 判断最终状态时，使用上面的完整轨迹过滤器。

- 条件聚合支持 `map(select(...))` 后接 `length`、`add` 或 `sum`，也支持简单的
  条件生成器与 `reduce`。条件可以组合字段比较、命令行变量和布尔运算。
- 输出对象可以合并固定路径、非负数组下标和同一数组上的多项统计。不同分支的重复键
  只会重置对应分支。输入损坏时解析错误优先，统计错误按输出字段顺序报告。
- `group_by` 后接 `map` 可按固定字段或复合键计数、求和、取指定行的字段。
  `unique_by` 后接 `length` 可统计不同键的数量。组按键排序，组内按输入顺序累加。
  内存随组数、去重键数量和各累加器大小增长。
- 返回完整组、读取额外输入、具有多个输出的谓词及动态路径仍可使用通用求值器。

生成宽表报告时，请使用 0.15.1 或更高版本。在 0.15.0 中，把
`.data | {total: (.a.r | map(.x) | add)}` 这样的过滤器扩展到上千个字段时，
程序可能耗尽栈空间。对于键名固定且能判定为单结果的字段，通用求值器现在会逐个构造，
无需递归。[命令行测试](../tests/agent_cli.py)覆盖了 1,024 和 2,048 个字段，
包括带引号的路径和固定数组下标。动态计算的键和可能产生多个结果的字段仍使用递归。

### 用对象关联各行

大写的 `JOIN` 在 jaq 3.2.0 的过滤器基础上增加了 jq 1.8.2 的对象查找功能。
`JOIN(index; key)` 把输入中各个值的关联结果收集到一个数组中。
`JOIN(index; rows; key)` 为每一行单独输出一个数组。数组以该行开头，
随后按每个键追加一个查找结果。缺失的字段返回 `null`。键必须是字符串，
数字 ID 需要用 `tostring` 转换。`JOIN(index; rows; key; project)` 对
每个这样的数组运行 `project`，逐个输出其结果。

```sh
printf '%s\n' '[{"id":"a"},{"id":"b"}]' | rjaq -c 'JOIN({"a":9}; .[]; .id; .[1])'
# 9
# null
```

### 乱序轨迹和分组上限

在仓库根目录运行以下命令，为每次尝试保留最新快照。请使用稳定的标识符和
数字序号 `seq`。最大序号相同时，保留最后出现的快照。

```sh
rjaq -cs --max-groups 10000 -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

`--max-groups` 限制整个输入流首个流式分组表的不同键数量。新键超出上限时，
程序以状态码 5 退出，不输出部分汇总。
[分组示例](grouping.md#out-of-order-traces-and-group-limits)涵盖重试、Token 用量、OpenTelemetry 和 MCP。

### 按字节限制分组缓冲区

用 `--max-group-bytes` 限制计入分组预算的缓冲区内存。进程实际占用可能更高。
以下示例允许使用 4 MiB，每次聚合成功后向标准错误写入一条 JSON 统计记录。
合并多个文件时，文件名为 `"<multiple>"`。

```sh
rjaq -cs --max-group-bytes 4194304 --group-stats -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
```

溢写文件未经加密。用 `--spill-dir DIR` 指定存放位置，或用 `--no-spill` 在需要溢写时
以状态码 5 退出。另见[预算的覆盖范围](grouping.md#budget-the-grouping-buffer)和
[统计字段说明](grouping.md#read-group-statistics)。

### 为什么这些查询更快

以 `.messages | map(.tokens) | add` 为例。[基准测试数据](../scripts/bench-ai.py)中有
8,192 条消息，每条正文 8 KiB。整条记录共 64.35 MiB，其中 64 MiB 都是正文，
而求和只需要每条消息的 token 数。

在默认 JSON 模式下，[jq 1.8.2](https://github.com/jqlang/jq/blob/jq-1.8.2/src/jv_parse.c#L158-L239)
和 [jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/read.rs#L128-L147)
会先构造完整的顶层值，再执行过滤器。rjaq 的[聚合规划器](../src/aggregate.rt)在读取输入前
就能识别这条查询。[JSON 读取器](../src/json.rt)每次最多检查 8 个字节，查找引号、
转义符和控制字符。它会校验整条记录，省去为消息正文分配内存和复制字符串的开销。
每读出一个 token 数就直接累加，无需构造和遍历保存这些计数的中间数组。

对 `select(.status == "error") | .call_id`，rjaq 只编译一次筛选条件和固定投影，
正常记录跳过通用求值器，发生类型错误时重放当前记录以保留准确的诊断。
跳过的字段仍会接受语法检查。[0.15.0](ai-benchmarks.md#nested-fields-in-select)
执行 `select(.ok) | .usage.total` 时，可以跳过 `usage` 中与目标字段同级的大字段。
直接请求 `.usage` 仍会保留整个对象。

## 原生 Rattle 要求

[提交前检查解释器和原生测试使用的方言](development.md#native-rattle-requirements)。

## Rattle 形式化验证

[运行证明检查，核对可执行文件与验证产物是否一致](development.md#formal-verification-with-rattle)。

### 已验证的合约示例

[按模块查看已验证的性质](development.md#examples-of-checked-contracts)。

### 证明的适用范围

[了解证明依赖的假设和未覆盖的情形](development.md#limits-of-the-proofs)。

## 测试

[运行原生和命令行测试，或与 jq 和 jaq 对照结果](development.md#tests)。

### 对比两个本地构建

[离线核对升级结果并重放失败用例](development.md#compare-two-local-builds)。

#### 结构化事件

[指定哪些构建必须支持预检和选项发现](development.md#structured-events)。

### 拉取请求检查

[在本地重现 CI 任务并排查失败原因](development.md#pull-request-checks)。

### 离线通用查询基准

[测量通用查询并核验已保存的报告](development.md#offline-general-queries)。

### 比较过滤器的不同写法

[用相同输入比较等价过滤器的不同写法](development.md#comparing-filter-spellings)。

### 本地验证与基准测试

[核对发布条件并排查内存增长](development.md#local-verification-and-benchmarks)。

## Linux 发布演练

请按 [Linux 发布手册](releasing.md)完成本地验证、安装检查和发布。
[发布 CI](release-ci.md) 会自动验证冻结分支。

## 适用范围

[格式兼容性](compatibility.md)举例说明了 rjaq 如何处理指定版本的 jaq 会拆分、
改变或无法读回的 XJON、YAML 和 TOML 数据。YAML 部分还介绍了末尾换行、
长键和多文档中锚点的作用域。

本项目以 x86-64 Linux 上的 jq 命令行工具为兼容目标。在 Rattle 成熟前，
仅在受限环境中用于离线排查。
JSON 读取器支持最多 512 层嵌套容器。过滤器解析深度达到 512 层时会被拒绝，
过长的运算符链也计入这一深度。模块和部分其他格式另有 128 层的限制。
编解码器、正则表达式引擎、数学函数和时区处理均为独立实现。针对指定版本的兼容性测试
只覆盖特定输入，在其他输入、诊断信息、数值舍入和资源限制方面仍可能存在差异。
