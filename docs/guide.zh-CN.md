# rjaq 使用与开发指南

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](guide.md) | 简体中文

[项目首页](../README.zh-CN.md) · [脚本升级](scripting.zh-CN.md) · [路线图](roadmap.zh-CN.md) · [AI 基准](ai-benchmarks.md)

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

[rjaq 0.17.0](https://github.com/Constantine3/rjaq/releases/tag/v0.17.0) 提供静态链接的
Linux x86-64 二进制文件和 SHA-256 校验文件。请在空目录执行以下命令。
运行时无需编译 Rattle。源码构建步骤见下文。

```sh
url=https://github.com/Constantine3/rjaq/releases/download/v0.17.0
curl -fLO "$url/rjaq-linux-x86_64" &&
  curl -fLO "$url/SHA256SUMS" &&
  sha256sum -c SHA256SUMS &&
  install -Dm755 rjaq-linux-x86_64 "$HOME/.local/bin/rjaq" &&
  export PATH="$HOME/.local/bin:$PATH" &&
  rjaq --version
# rjaq 0.17.0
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

检出 `v0.17.0` 后，在仓库根目录运行以下命令。
请使用支持 AVX2 的 x86-64 Linux 系统。安装 Git、GCC、
[rustup](https://rustup.rs/) 和 [Bazelisk](https://github.com/bazelbuild/bazelisk)，
并确保可以通过 `bazel` 命令调用 Bazelisk。
[上游编译器的自举过程](https://github.com/anthropics/rattle/blob/main/rattle/README.md)
需要联网和 32 GiB 内存。在新机器上首次构建时，请预留几个小时和约 25 GiB
可用磁盘空间，用于存放编译器、中间产物和 Bazel 缓存。Rattle 目前处于研究预览阶段，
不适合部署到生产环境。

```sh
./scripts/setup.sh
export PATH="$PWD/bazel-bin:$PATH"
rjaq --version
# rjaq 0.17.0
rjaq --help
```

安装脚本会在 Git 忽略的 `.rattle` 目录中检出
[指定的上游提交](https://github.com/anthropics/rattle/commit/3237c1496bb7566637d2bacf51c67d8c984d4e56)，
并从源码构建编译器。如果本地已有相同版本的源码，可在首次运行脚本前将
`RATTLE_HOME` 设为包含 `antt/`、`rattle/` 和 `x86-model/` 的顶层目录，以便复用。
之后修改代码时，运行 `bazel build //:rjaq` 即可。该目标使用 Rattle 默认的证明检查。

如需使用与 CI 相同的环境，请在支持 AVX2 的 Linux x86-64 上准备一份新检出的仓库，
安装 Git、GCC、Python 3 和可通过 `bazel` 调用的 Bazelisk。此方式使用 `curl`、
GNU `tar`、`zstd` 和 `sha256sum` 获取并校验编译器，可省去本地自举。构建请预留 16 GiB 内存。

```sh
RJAQ_PREBUILT=1 ./scripts/ci.sh core
```

[安装脚本](../scripts/setup.sh)先校验[社区构建压缩包](https://github.com/CS21B043/rattle-bench/releases/tag/rattle-3237c1496)
的 SHA-256，再提取编译器。使用前，脚本会将可执行文件的摘要与本项目本地自举的结果比对，
复用已有编译器时也会检查。校验不符时脚本会停止。需要从源码自举时请另用一份仓库。

## 用法

涉及 `-a`（`--ascii-output`）、`builtins`、`IN`、`INDEX`、`JOIN` 和 `format` 的示例
需要 rjaq 0.16.0 或更高版本。

运行 `rjaq [options] [FILTER] [FILE ...]`。默认过滤器是 `.`。
未指定文件时，rjaq 从标准输入读取数据。默认输出带缩进的 JSON。
用 `-c` 紧凑输出每条记录，用 `-r` 直接输出字符串内容，用 `-n` 对每个文件以 null
为输入运行一次（从标准输入读取时只运行一次）。使用 `--help` 查看全部选项。

求值器支持流、递归定义、过滤器参数、词法作用域变量、解构、标签、条件表达式、
路径表达式、更新、折叠和字符串插值。用 `-L`、`include` 和 `import` 指定模块搜索路径并加载模块。
用 `-f` 执行过滤器文件。运行 `rjaq -n repl` 进入交互式求值环境，
按 Ctrl-D 退出。如果用户缓存目录可用，交互会话会将命令追加到其中的 `jaq-history` 文件。
缓存目录由 `XDG_CACHE_HOME` 指定，默认为 `$HOME/.cache`。终端行模式下，按上方向键再按回车键
可调出上一条命令。此模式使用终端的行编辑功能，不提供 rustyline 的实时编辑界面。

读写器支持扩展 JSON、原始记录、以 NUL 分隔的记录，以及 CBOR、CSV、TSV、logfmt、
XML、TOML 和 YAML。十进制字面量经过恒等过滤器后会保留原始写法。
整数加、减、乘和取余运算可自动提升到任意精度。浮点运算使用 binary64。

```sh
printf 'a=1 b=two\n' | rjaq --from logfmt -c 'keys'
# ["a","b"]

rjaq -nc --arg prefix id '[range(3) | "\($prefix)-\(.)"]'
# ["id-0","id-1","id-2"]
```

### 构造 XML 文档类型声明

在开发版中，`doctype.external` 会保留每个标识符两边的引号，例如
`SYSTEM "example.dtd"`。可以使用单引号或双引号。读取器不会打开 DTD 文件，
也不会展开实体引用。

如果脚本构造的是 `PUBLIC One two three.dtd`，请从原始 XML 或生成程序中找回两个标识符。
旧字符串可能表示 `PUBLIC "One two" "three.dtd"`，也可能表示
`PUBLIC "One" "two three.dtd"`。写入器会拒绝未加引号的标识符。
若原意是第一种，请传入以下 JSON。

```sh
printf '%s\n' '{"doctype":{"name":"x","external":"PUBLIC \"One two\" \"three.dtd\""}}' '{"t":"x"}' |
  rjaq --to xml .
# <!DOCTYPE x PUBLIC "One two" "three.dtd">
# <x/>
```

### 查询可执行文件支持的选项

在支持此功能的开发构建上单独运行以下命令。0.17.0 发行版尚不支持该选项。
版本号相同的构建可能支持不同的选项，旧版处理方式见[脚本升级指南](scripting.zh-CN.md)。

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

0.17.0 发布版的二进制文件支持 `--check`。直接下载或通过 Homebrew 安装后，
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
  `direct`、`summary`、`events`、`projected-events` 和 `aggregate`。
- 读取器可增量处理输入时，`streaming` 为真。普通整批读取、空输入模式和需要
  读取完整文本的 YAML、XML、TOML 均为假。增量折叠也可能等到输入结束才输出。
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
XJON 和字节字符串沿用静态形式的规则。例如，`base64d` 可保留非 UTF-8 字节。
即使输入是 Unicode JSON，rjaq 的 `html`、`sh` 和 `csv` 也会保留嵌入的 NUL 字符。
jq 1.8.2 会把每个 NUL 替换为反斜杠和数字 0（`\0`）。

### 逐个处理文件或合并求值

使用 `-n` 时，每个文件都会重新开始求值。在 rjaq 0.17.0 中，下面第一条求和命令会分别
输出每个文件的总和。对于这些以换行符结尾的记录，jq 1.8.2 只输出一个 `33`。
要用 rjaq 计算总和，可以先将每个 JSON 值单独输出为一行，再对整个输入流求和。
这样即使文件末尾没有换行符，相邻记录也能正确分开。

请在临时目录中运行。

```sh
printf '11\n' > first.json
printf '22\n' > second.json
rjaq -nc 'reduce inputs as $n (0; . + $n)' first.json second.json
# 11
# 22
rjaq -c . first.json second.json | rjaq -nc 'reduce inputs as $n (0; . + $n)'
# 33
```

`-s` 按文件收集输入值。单个 YAML 文档会被放入数组。无论通过 `.toml` 文件名推断格式，
还是用 `--from toml` 指定格式，TOML 文档都保留为对象。用 `[.]` 可将它放入单元素数组。

```sh
printf 'a: 1\n' | rjaq -cs --from yaml .
# [{"a":1}]
printf 'a = 1\n' | rjaq -cs --from toml .
# {"a":1}
printf 'a = 1\n' | rjaq -cs --from toml '[.]'
# [{"a":1}]
```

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
[`-o`](#输出文件与退出码) 暂存输出时同样以状态码 2 退出，原有的 `out.bin` 保持不变
（`6b 65 65 70 0a`）。加上 `-a` 后命令以状态码 0 退出，输出三个带引号的字符串，
其中嵌入的 NUL 编码为 ASCII 转义 `\u0000`（`5c 75 30 30 30 30`），只有每项末尾的
`00` 字节表示记录边界。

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
能确定文件时，`file` 标明出错的输入文件或过滤器文件。开发版中，若 `--rawfile`
或 `--slurpfile` 绑定失败，`io` 诊断的 `file` 会原样保留指定路径。
这也适用于后者读取的 JSON 无效的情况。如果创建、刷新或重命名
`-o` 的临时文件失败，rjaq 0.15.0 会在 `file` 中原样保留命令行指定的
输出目标。`-i` 和 `-o` 冲突时只输出一条 `usage` 诊断，也会标明该目标。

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

已恢复的记录仍将 `recoverable` 设为 `true`，将 `status` 设为 `0`。
用户通过 `error(...)` 产生的错误和统计记录都不会带有这些错误码。

定位过滤器语法错误时，请使用 `file` 和从零开始的 UTF-8 字节偏移 `byte`。
偏移从完整源码的开头算起，包括注释和声明。从 0.15.0 起，通过 `import` 或
`include` 引入的模块正文有语法错误时，会报告解析后的模块路径。开发版还可定位
模块头中的错误，包括元数据和导入别名。多层嵌套时，位置指向实际存在语法错误的文件。
`message` 中的偏移量可能从所解析的正文或元数据开头算起。

对于 JSON 记录，`line` 是记录的起始行号，
从 1 开始，字节偏移从该行开头起算。流式解析错误包含读取器报告的行号、列号
`column` 和路径 `path`。换行处的列号可能为 0。

在此模式下，`--group-stats` 的统计记录会增加值为 `group-stats` 的类型字段。
`--stream-errors` 仍把可恢复的错误作为数据写入标准输出。`-e` 的正常返回码、
过滤器主动写入标准错误的内容、交互模式和测试文件运行器都保持原有行为。
详见[兼容性说明](compatibility.md#scripting-options)。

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

## 智能体执行轨迹与模型上下文日志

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
该示例用 `-s` 将整个文件载入内存。处理实时流时，可用
`rjaq -c 'select(.event == "tool" and .status == "error") | {run_id, call_id, attempt}'`
逐条查看刚发生的失败。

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
rjaq 0.15.0 可以跳过无关数据。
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
完整路径或最后一个路径分量是否匹配。跳过的正文仍会校验，字符数按解码后的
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

```sh
printf '\0361\n\036bad\n\0362\n' | rjaq --seq -c . | od -An -tx1
# 1e 31 0a 1e 32 0a

printf '\036[\n{"id":1},\n{"id":2}\n]\n' |
  rjaq --seq -nc --stream 'fromstream(1 | truncate_stream(inputs)) | .id'
```

解析出错时，`--seq` 跳过下一个 RS 之前的全部内容。`--stream` 会保留已经输出的事件。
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

对每条消息的 token 数求和，以下三种写法等价。

```sh
data='{"messages":[{"tokens":120},{"tokens":8}]}'
printf '%s\n' "$data" | rjaq '.messages | map(.tokens) | add'
printf '%s\n' "$data" | rjaq 'sum(.messages[].tokens)'
printf '%s\n' "$data" | rjaq 'reduce .messages[] as $m (0; . + $m.tokens)'
# 128
```

`sum` 和 `sum(filter)` 是 rjaq 扩展。它们忽略 `null`，没有数值时返回 `0`，
遇到其他非数值会报错。要与 jq、jaq 共用过滤器，可使用 `add`，空数组会返回 `null`。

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

0.15.0 可以[一次扫描完成求和](ai-benchmarks.md#summing-optional-counters)，
只需保留当前记录和累加器。该优化适用于只绑定一个行变量、以数字字面量为初值的
`reduce`，更新表达式形如 `. + ($row.key // 0)`。路径必须只含一个非可选字符串键。
默认值可以是任意数字字面量，字段缺失或值为 `null`、`false` 时使用。
零会原样参与求和。输入为空时返回初值。多个初值或能产生多个结果的默认表达式
可能需要保留之前的记录，供其他分支再次使用。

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

在仓库根目录运行以下合成 JSONL 示例。示例使用带有稳定标识符和数字序号的记录。
处理供应商导出数据时，请先按示例整理字段。

```sh
rjaq -cs --max-groups 10000 -f examples/ai/trace-latest.jq examples/ai/trace.jsonl
rjaq -cs -f examples/ai/usage.jq examples/ai/usage.jsonl
rjaq -cs -f examples/ai/otel.jq examples/ai/otel.jsonl
rjaq -cs -f examples/ai/mcp.jq examples/ai/mcp.jsonl
```

- [最新轨迹](../examples/ai/trace-latest.jq)按运行、事件、区段、调用和尝试分组。
  取 `seq` 最大的快照，最大值相同时保留最后出现的一条。失败后重试成功会增加
  `failed_attempts`，`failed_calls` 保持不变。没有最终结果的调用计为待完成。
  同一组的快照须使用稳定的标识符。
- [Token 用量](../examples/ai/usage.jq)读取简化的 Claude、OpenAI 和 Codex 记录。
  每轮对话保留一条累计用量快照，按来源、模型、会话和智能体汇总已有的输入和输出
  计数。缺少计数的轮次会计入 `incomplete`。若原始记录是增量，请先转换为累计快照。
- [OpenTelemetry](../examples/ai/otel.jq)读取展平的追踪区段，输出父子关系，
  统计缺失的父区段和状态码为 2 的错误区段。
- [MCP](../examples/ai/mcp.jq)读取已关联请求和响应、带有尝试编号的 `tools/call` 记录。
  缺少 `elapsed_ms` 的尝试计为待完成。错误率按已完成的尝试计算，包含 RPC 错误和工具失败。

解释器能识别 `group_by` 后接 `map(max_by(.seq) | .status)` 的查询，
也支持类似的 `min_by` 和固定对象投影。每个键保留一个候选结果。使用 `-s` 时，
后续过滤器可继续处理结果数组。分组键有序时无需查找索引，首次乱序时才构建索引。
[分组索引](../src/aggregate/group_index.rt)记录不同键的位置。整数 ID 采用紧凑存储。
文本、数组、对象和混合数字类型沿用求值器的相等判断规则。

在支持的 `-s` 分组查询中，若 `map(...)` 后接 `add`、`sum` 或 `length` 并结束，
rjaq 会按组键顺序直接汇总映射结果，省去中间数组。序号相同的情况下，
`max_by` 保留最后到达的记录，`min_by` 保留最先到达的记录。
例如，对累计快照运行以下命令，可以将每次调用最新的 token 数相加。

```sh
rjaq -cs 'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
```

`--max-groups N` 是 rjaq 的可选参数，用于 `-s` 读取 JSONL 时限制每个文件首个
流式分组表或去重计数表的键数。达到上限后仍可更新已有键。遇到新键时以状态码 5 退出，
不输出该文件的部分摘要。不支持的查询以状态码 2 退出。上限只约束键数，
大字段、嵌套表和后续过滤器仍可能占用更多内存。默认不限制。

### 按字节限制分组缓冲区

对支持的 `-s` JSON 分组或去重计数查询，`--max-group-bytes N` 为每个文件设置
以字节为单位的正整数预算。默认使用内存索引。以下示例中各缓冲区共用 4 MiB，
临时文件写入当前目录。第二条命令还会报告内存和磁盘用量。

```sh
rjaq -cs --max-group-bytes 4194304 --spill-dir . \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | add' calls.jsonl
rjaq -cs --max-group-bytes 4194304 --spill-dir . --group-stats \
  'group_by(.call_id) | map(max_by(.seq) | .tokens) | group_by(.) | map(length)' calls.jsonl
```

- 排序、嵌套分组、保留的键和累加器值、归并缓冲区、后续分组和暂存的 JSON 输出
  共享同一预算。预留容量计入用量，共享子值按引用次数计费。空间不足时，可以先将
  占用较大的同级排序缓冲区或待输出内容写入磁盘。
- 每次归并最多比较 8 路键，只从选中的一路读取负载。较宽的键可以从磁盘重读。
  排名相同时的取舍和浮点加法保持输入顺序。`--max-groups` 只约束首张表。
- 支持的后续分组、去重计数、归约和简单 `map` 投影直接消费已完成的组。
  末尾的 `reverse` 可以从磁盘逆向读取。直接输出数组或以 `.[]` 结尾时，
  所有组成功后才写出结果。单组最终只输出一项字符串或数组 `add` 结果时，
  可在内存紧张时分段暂存已经拼接好的部分。
- 启用此选项后，rjaq 0.11.0 可以流式处理[用量](../examples/ai/usage.jq)和
  [MCP](../examples/ai/mcp.jq) 汇总，逐轮选取服务商的 token 数，
  并根据已完成的调用统计各工具的错误率和耗时。后续的 `group_by(.) | map(length)`
  可先对重复键计数再排序。索引计入共享预算，切换到磁盘排序时保留已有计数。
  如果 `if` 分支或 `//` 右侧需要单独归约，rjaq 可以回到通用求值器，跳过未选中的计算。
  参见[不同输入规模的实测结果](ai-benchmarks.md#streaming-summaries-and-repeated-grouping)。
- 在 0.12.0 中，[重试](../examples/ai/trace-latest.jq)和
  [追踪区段](../examples/ai/otel.jq)查询会将选出的快照按运行或轨迹排序，
  逐组执行最后的映射。通用求值器仍需保留当前组、组内局部数组和结果对象。
  单条轨迹很大时，RSS 仍会增长。如果当前组发生溢写，rjaq 会在求值前将该组
  读回为数组。有副作用或包含不支持表达式的分组映射仍走普通求值路径。
  参见[两种规模测试](ai-benchmarks.md#trace-count-and-trace-size)。
- 用 `--spill-dir DIR` 指定留有归并空间的本地磁盘目录。默认使用 `TMPDIR` 或 `/tmp`。
  临时文件以 `0600` 权限独占创建，使用前移除目录项，关闭时回收，数据未加密。
  用 `--no-spill` 替换 `--spill-dir DIR` 后，需要溢写时以状态码 5 退出。
  无法拆分且放不下的单条投影记录或累加器也会以状态码 5 退出。
  不支持的首层分组查询及磁盘错误以状态码 2 退出。

启用 `--group-stats` 后，每个成功处理的文件按输入顺序向标准错误写入一行 JSON。
该选项需要 `--max-group-bytes`，标准输出和 `-e` 行为保持不变。

- `file` 是传入的文件名，使用标准输入时为 `<stdin>`。`plan` 表示所选策略，
  设置字节预算的分组查询使用 `aggregate`。失败的文件不产生统计，之前成功文件的报告仍然保留。
- `input_rows` 统计过滤前的输入值数量。`group_count` 统计首阶段的不同分组键数量，
  后续重新分组不会改变它。溢写和归并都不会重复计数。`output_rows` 统计顶层输出值，
  不受换行或 `-j` 影响。例如，`group_by(.) | map(length)` 处理 `1 2 1` 时读入 3 个值，
  得到 2 个分组，输出 1 个数组。空输入产生 0 个分组，输出 1 个空数组。
  末尾接上 `.[]` 时，前一种情况输出 2 个值，后一种情况输出 0 个值。
  这些计数描述实际处理的数据量。字节预算约束分组缓冲区，进程 RSS 仍可能超过预算。
- `limit_bytes` 和 `peak_bytes` 分别表示预算和同时占用的最高字节数。
  `peak_merge_bytes` 包括归并文件的读写缓冲及缓存的键。
  `peak_accumulator_bytes` 统计保留的分组键和大小可变的归约状态。
  `peak_pipeline_bytes` 统计后续排序、归约和回读缓冲区。
  `peak_output_bytes` 包括暂存输出和输出文件缓冲区。各项峰值可能出现在不同时间。
  直接输出标量时暂存开销可以为零，`output_bytes` 仍统计实际写出的字节，包括行尾符。
- `spill_bytes` 统计临时文件的累计写入字节，包括归并重写、回读数据和暂存输出。
  `merge_passes` 是文件内最长归并路径的轮数，包含最后一次多路归并。
  仅读取单路文件不增加轮数。`materialized` 表示是否为通用求值器重建过完整的
  中间数组，包括溢写后读回的单组数据或交给 `sort` 的全部输入。
- 0.12.0 还会报告 `merge_write_bytes`（计入 `spill_bytes` 的中间归并写入量）、
  `encoded_rows`（以 XJON 编码的记录负载数）、`payload_buffers`（各轮读取
  XJON 记录负载时创建的临时缓冲区总数）和 `peak_group_rows`（交给含变量绑定的
  局部映射的最大分组行数）。组内数据能放入预算时，行数可以大于零且
  `materialized=false`。局部映射在求值期间建立的临时数组不计入分组预算。

**进程峰值常驻内存可能超过预算。** 固定控制结构、当前输入、比较操作数、单项解析和
格式化临时空间、诊断文本以及通用求值器都需要额外内存。依赖完整数组的过滤器、
部分嵌套结果、重复输出字段和其他输出格式仍可能物化数组。
参见[实测开销](ai-benchmarks.md#disk-spill)。

虚拟地址空间限制（`RLIMIT_AS`）也会计算没有常驻物理内存的映射。在本次 Linux
测试机上，0.10.0 和 0.11.0 等待输入时各映射约 268 MiB。把地址空间上限设为
32 MiB 后，两版即使只运行 `--version` 也会因 `SIGSEGV` 退出。
[回复拼接测试](../tests/group_response.py)在 320 MiB 地址空间上限下，用 1 MiB
分组预算核对 384 MiB 的输出。

对 `select(.status == "error") | .call_id`，rjaq 只编译一次筛选条件和固定投影，
正常记录跳过通用求值器，发生类型错误时重放当前记录以保留准确的诊断。
跳过的字段仍会接受语法检查。[0.15.0](ai-benchmarks.md#nested-fields-in-select)
执行 `select(.ok) | .usage.total` 时，可以跳过 `usage` 中与目标字段同级的大字段。
直接请求 `.usage` 仍会保留整个对象。

在 [OpenTelemetry 示例](../examples/ai/otel.jq)中，相邻快照可以复用上一个复合键。
第二次分组时，rjaq 为每条轨迹的字符串
ID 建立一次排序索引，供多个父节点查询复用。混合类型、数组子序列匹配及被重新定义的
内置函数仍走通用求值器。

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

## 原生 Rattle 要求

[crate 根文件](../src/main.rt)通过 `#![dialect(Rattle)]` 选择原生
[Rattle](https://github.com/anthropics/rattle) 方言，子模块继承该设置。
所有解释器代码和原生测试都必须写在 `.rt` 文件中。禁止添加 `.rs` 文件，
禁止通过 `#![dialect(Rust)]` 等方式回退到 Rust 方言，内联模块也不例外。

每次提交前都必须在仓库根目录运行以下检查。若有失败项，修复后再提交。

```sh
python3 scripts/check-dialect.py
```

[检查脚本](../scripts/check-dialect.py)会核对根模块的方言声明，扫描 `src/` 中的
Rust 文件和切换到 Rust 方言的声明，并报告模块数、代码行数和合约数量。

## Rattle 形式化验证

[默认构建](../BUILD.bazel)要求解释器和原生测试通过证明检查。有任何证明义务
未能完成，构建就会失败。即使某段代码没有手写合约，Rattle 也会检查其安全性。

- **内存和所有权。** 类型检查器和借用检查器跟踪值如何被消耗，以及哪些引用可以
  读取或修改它们。对于仅靠这些检查无法确认的安全性质，Rattle 会生成证明义务。
- **算术和索引。** [原生运算符](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/GUIDE.md#operators-need-proofs)
  要求证明整数运算不会溢出、除数非零、移位量合法、窄化转换不会丢失数值、
  数组下标有效，字符串切片落在 UTF-8 字符边界上。例如，`cursor::advance`
  先检查剩余空间再做加法。合约保证空间足够时返回精确位置，否则返回缓冲区末尾。
- **浮点运算。** 原生浮点算术运算符要求证明结果不会是 NaN。当过滤器允许产生
  NaN 时，[rjaq 的算术实现](../src/ops.rt)使用 `MaybeNan<f64>` 显式表示这种可能性。
- **函数行为。** 调用方必须证明 `requires` 前置条件成立，函数返回时必须满足
  `ensures` 后置条件。`ghost` 字段可以记录不变量，不占用运行时存储空间。
  在 Rattle 的调度假设下，`#[total]` 保证函数终止且不会触发 panic。
  `#[unconfined]` 允许执行外部 I/O 和退出进程。
- **可执行文件。** `theorem` 阶段在 Rattle 的中间表示（MIR）上检查程序合约和证明，
  使用 [AnTT 默认证明策略](../proofs/Lib.antt)。`verdict` 阶段汇总程序和依赖的定理、
  检查类型并生成可执行文件。本项目的构建没有链接外部语言代码，
  [经验证的编译器后端](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/compiler/backend/refinement/README.md)
  将 MIR 层的保证延伸到机器码。

完成[构建环境配置](#构建)后，运行以下命令检查证明并执行原生测试。
两条 `cmp` 命令分别核对程序和测试运行器是否与各自的验证产物逐字节一致。

```sh
bazel build //:rjaq
bazel test //:rjaq_test --test_output=all
cmp bazel-bin/rjaq.verdict bazel-bin/rjaq
cmp bazel-bin/rjaq_test_harness.verdict bazel-bin/rjaq_test_harness
```

发布 0.12.0 时，我们还用 `--no-fallback` 禁用优化器重试，分别对程序和测试运行器重新执行
`verdict` 校验。产物均与实际测试的二进制文件一致。在提交
[9684458](https://github.com/Constantine3/rjaq/commit/9684458d1b9a8b1daf2d03374a6f8ff5ad839dd6) 中，
[方言检查](../scripts/check-dialect.py)统计出 `src/` 下有 62 个 `#[total]` 标注和 218 条 `ensures` 子句。
具体操作还会产生额外的证明义务。

### 已验证的合约示例

| 模块 | 合约覆盖范围 |
| --- | --- |
| [索引](../src/index.rt) | 正负偏移量、切片边界的饱和处理、组合枚举中的混合进制进位 |
| [大整数数位](../src/bigint/limb.rt) | 十进制数字、按基数分解、算术运算范围、进位与借位 |
| [大整数分块](../src/bigint/block.rt) | 用幽灵字段（ghost）约束双数位块的取值范围，验证加法、减法、十进制扩展和乘加运算的精确性 |
| [游标](../src/cursor.rt) | 游标推进、边界饱和处理、解析深度 |
| [输入模式](../src/planner/mode.rt) | 尝试各优化读取器的充要条件，以及聚合未匹配时应报告哪种分组限制 |
| [分组上限](../src/aggregate/group_index.rt) | 新增一组后仍在上限以内，或当前组数已达到上限 |
| [分组字节预算](../src/aggregate/spill.rt) | 检查投影记录是否放得下，并防止字节相加溢出 |
| [分组空间预留](../src/aggregate/budget.rt) | 验证剩余额度以及缩减、替换或增加预留空间后的总用量。增加预留时保留其他用量，超过 `usize::MAX` 时饱和到上限。原预留量大于总用量时返回新预留量 |
| [流配额](../src/quota.rt) | 限制和跳过输出、配额耗尽与处理进度 |
| [Unicode](../src/unicode.rt) | 十六进制解码、UTF-16 代理项验证与标量值重建 |
| [CBOR](../src/cli_formats/cbor/width.rt) | 数据头宽度的往返转换、保留标记和[大整数转换](../src/cli_formats/cbor/digits.rt) |
| [文本格式](../src/cli_formats/text/scalar_rules.rt) | YAML 缩进和 TOML Unicode 转义的边界 |
| [编码](../src/builtins/encoding.rt) | Base64 数据块和字符表的往返转换、URI 十六进制数字对 |
| [正则表达式](../src/builtins/progress.rt) | 空匹配后继续推进，以及[单词边界](../src/builtins/regex.rt)判定条件的互斥性 |
| [日历](../src/builtins/calendar.rt) | 全部月份的天数及公历闰年规则、日期范围和微秒分解 |

[性质测试](../src/laws.rt)在 `#[total]` 下检查断言对任意参数是否成立，
并用边界输入运行编译后的代码。

格式校验通过后，[规划器](../src/planner.rt)根据已证明的模式条件决定可以尝试哪些读取器。
例如，JSON 事件投影要求启用 `--stream` 或 `--stream-errors`，且不能启用 `-n`、`-s`
或任一分组限制。两种流式选项都可以配合 `--seq` 使用。

在尝试回退前，规划器将[管道识别器](../src/aggregate.rt)给出的首阶段传给
`Mode::group_decision`。合约证明，支持分组限制的充要条件是原始管道的首阶段
使用分组表，输入为 JSON，启用 `-s`，且未启用 `-n`、`--seq` 或 `--stream`。
不指定限制时检查总会通过。否则，任一限制都会阻止不符合条件的计划回退。
若同时设置 `--max-group-bytes` 和 `--max-groups`，则优先报告字节限制错误。

证明以识别器正确判断首阶段为前提。例如，`length` 没有分组表，
`group_by(.k) | . | length` 则要到后续改写时才会变成聚合计划。两者都不接受分组限制。
[原生测试](../src/planner/tests.rt)覆盖表达式识别，并用独立的真值表核对全部 128 种开关组合。
[命令行测试](../tests/agent_cli.py)验证被拒绝的查询不会读取标准输入。
静态检查无法预测峰值 RSS、可用磁盘空间或任意数据上的求值结果。
[流式测试](../tests/streaming.py)检查输出、诊断和错误恢复。

### 证明的适用范围

这些保证依赖于 [Rattle 的假设和已知限制](https://github.com/anthropics/rattle/blob/3237c1496bb7566637d2bacf51c67d8c984d4e56/rattle/docs/THREAT_MODEL.md)，
包括编译器前端和机器模型。栈或堆耗尽仍可能导致程序停止。
证明范围不涵盖任意过滤器的终止性、与 jaq 的等价性、所有编解码器的正确性或性能上限。
我们通过[测试](#测试)检查兼容性，并[单独测量耗时和内存](ai-benchmarks.md)。

## 测试

完成环境配置后，用 Python 3 运行本地测试套件。要与正式版对比，给
`--stable` 传入 [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) 和
[jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0) 官方发布的可执行文件。
脚本会打印版本号并用这两个程序进行对照。`--reference` 选项运行本地验证使用的 jaq 开发版测试套件。

```sh
./scripts/test.sh
./scripts/test.sh --stable /path/to/jq /path/to/jaq
./scripts/test.sh --reference /path/to/jaq-dev
```

正式版测试对照 jq 检查流式过滤器、JSON 文本序列和脚本调用选项，
还用 2,190 个输入检查 jaq 的 260 个过滤器签名。
正式版与开发版的差异见[兼容性说明](compatibility.md#jaq-conversions)。

在 GitHub Actions 中，`core` 任务还会在独立检查完成后运行 `./scripts/test-stable.sh`。
在 Linux x86-64 上复现时，先运行 `./scripts/ci.sh core`，再在同一工作区运行
`./scripts/test-stable.sh`。脚本再次将命令行程序与验证产物比对，打印程序的 SHA-256，
并把两个发行版下载到临时目录。两者都符合[固定摘要](../scripts/stable.sha256)后才会执行。
这一步需要联网，复用已有构建。

要快速运行原生测试，可使用 `bazel test //:rjaq_test --test_output=all`。
本地测试覆盖所有 Unicode 标量值、格式错误的编码、有符号索引的极限值、大整数、
流式输出顺序、惰性求值的取消、格式转换、文件替换、正则表达式和时区。

[上游测试驱动程序](../tests/upstream/README.md)运行原始 Rust 工作区作为对照，
并通过适配后的集成测试、REPL 和手册示例检验 Rattle 可执行文件。它还会检查
235 个过滤器名称对应的全部 262 个签名，验证名称和参数个数的解析。
[运行时对比测试](../tests/filters.py)使用 2,183 个输入，针对其中的 261 个签名与指定版本的参考程序进行对比。
剩余的交互式过滤器 `repl/0` 由上游 Expect 脚本测试。完整测试需要 Make、Expect、Rust 和 jotdown。
上游用例报告写入 `out/upstream/results.jsonl`。

```sh
cargo +nightly-2026-08-15 install jotdown@0.10.0 --features=cli --locked
./scripts/test-upstream.sh ./bazel-bin/rjaq --docs --manual --shell --units --cargo-tests
./bazel-bin/rjaq --run-tests out/upstream/manual.tests
```

完整测试包含 716 项集成和 REPL 检查、579 个手册示例、100 条 shell 命令和
133 项补充命令行检查。只有原始 Rust 测试套件会直接调用 Rust 内部 API。

文档构建和逐条重放 shell 示例时，驱动程序在临时 PATH 中用 Bash 作为 `sh`，
以保留 logfmt 输入中的反斜杠。
GitHub Actions 为必需的 `core` 任务设置 `RJAQ_CI_UPSTREAM=1`。自升级检查完成后，
任务用同一份已通过证明检查的程序运行 `python3 scripts/ci-upstream.py`。
脚本使用新报告和独立的示例目录，按照固定清单及命令行程序的 SHA-256 核验
1,528 项用例和 1,078 个不同的测试，再用 `--run-tests` 重放生成的手册示例。
Cargo 对照结果单独统计。任何阶段失败都会让任务失败。

如需在本地单独复现这一步，请先安装上面列出的工具，运行 `./scripts/ci.sh core`，
再从仓库根目录运行 `python3 scripts/ci-upstream.py`。单独运行前一条命令不会下载上游测试依赖。

### 对比两个本地构建

将 `BEFORE` 和 `AFTER` 设为可信的本地可执行文件，在仓库根目录运行
[离线对比工具](../tests/upgrade.py)。每次运行都要指定新目录。
复现失败时，将用例标识传给 `--case`。

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/upgrade
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --output out/one --case dotfile
python3 tests/upgrade_checks.py
```

工具在 `report.json` 中记录两端的版本和 SHA-256。每个程序的每条用例都使用独立的
空工作目录，超时时间为 5 秒。退出码 0 表示所选用例全部通过或符合允许的变更，
退出码 1 表示有差异或结果错误，退出码 2 表示准备或调用出错。
工具逐字节检查标准输出、默认标准错误和文件，同时核对状态，能识别两个程序返回
相同错误结果的情况。

本地失败文件（如 `dotfile.json`）包含参数、十六进制编码的标准输入和初始文件，
以及实际和预期输出流与文件。状态为空表示超时。请在本地检查复现文件。
分享时只使用 `report.json`，其中不含路径、输入数据或程序输出。

默认情况下，从 0.14.0 到 0.15.0 的对比会标出两项[已有记录的变更](compatibility.md#scripting-options)。
指定 `--allow-known` 后，只有该方向且结果完全符合预期时才会标为 `transition`。
`dotfile` 从 CSV 变为 JSON。`in-place-conflict` 从清空文件并成功退出，
变为拒绝操作并保留原文件。显式指定 `--to csv` 和 `--to json` 时，两端结果仍须一致。

#### 结构化事件

左侧为不支持查询预检的发布版、右侧为包含智能体命令行改动的构建时，
加上 `--agent-cli after`。两端都包含这些改动时，使用 `--agent-cli both`。
默认会对每个程序单独执行 `--check -n true`，静默成功时要求该程序提供新字段。
不同构建可能输出相同版本号。检查已知版本组合或预检功能本身时，请明确指定检查范围。
指定范围后仍会探测两端。如果选中的程序返回非零状态或向任一输出流写入内容，
或未选中的程序静默成功，工具会指出哪一端与预期不符，并在生成报告前停止。

```sh
python3 tests/upgrade.py --before "$BEFORE" --after "$AFTER" --agent-cli after --output out/events
```

[事件检查](../tests/upgrade_events.py)逐条核对记录顺序。两端都必须保留帧格式、
必需字段的 JSON 类型和位置信息。允许增加字段，诊断文案和资源测量值也可不同。
峰值必须在预算内。选中智能体接口的构建还必须给出约定的错误码、逻辑计数和一致的
`aggregate` 计划。只有第二个构建使用新接口时，`--explain` 从用法错误
变为成功才记为 `addition`。

报告格式版本 2 记录两端的预检要求。例如，`recovery after stderr[1].status`
表示第二个构建的第一条标准错误记录。JSON 假值不能代替数值 0。
具体脚本行为见[升级指南](scripting.zh-CN.md)。加上 `--discovery` 使用报告格式版本 3，
单独指定哪些构建必须列出选项，与预检要求相互独立。

### 拉取请求检查

[GitHub Actions 工作流](../.github/workflows/ci.yml)在每个拉取请求、推送到 `main` 的提交
和手动触发时运行两项任务。合并前请确认最新提交的两项任务都通过。
新推送只会取消同一拉取请求上被取代的旧任务。
`checks` 检查方言、双语文档、图表和发布元数据，还会确认有意构造的错误样例能触发失败，
重放一个失败的差分用例，并离线测试升级、基准和流式测试工具，
确认封存和重新打包时均会拒绝被篡改的选项清单证据。
在仓库根目录运行以下命令即可，无需编译器。

```sh
./scripts/ci.sh check
python3 tests/ci_checks.py
python3 tests/release_checks.py
```

`core` 任务使用[预构建编译器](#构建)构建命令行程序和测试运行器，
核对两份 Rattle 验证产物并运行原生测试。随后复用同一个程序，运行独立命令行套件
（包括流式处理和溢写）、差分和计划器对比，并将程序与自身比较，检查 22 项行为和选项清单。
`--discovery both --current-inventory` 分别按源码预期清单逐项核对两端，双方缺少同一项时也会失败。
这项离线对比无需下载基线、jq 或 jaq。

GitHub Actions 通过 `RJAQ_CI_FORWARD=1` 额外检查从固定 Linux x86-64 发行版升级的行为。
要在本地重放，请在仓库根目录运行 `./scripts/ci.sh core` 后执行 `python3 scripts/ci_forward.py`。
脚本用 curl 下载 0.17.0，在执行前核验其 SHA-256，然后使用 `--agent-cli both --discovery after`
将该发行版与刚通过证明检查的同一份命令行程序进行对比。即使两端版本号相同，也仅应由候选版
列出当前选项。每次运行都检查新生成的报告，要求 22 项通过，另有一项新增的选项发现能力。

用本地编译器时运行 `./scripts/ci.sh core`。计划器不一致时，`out/core/planner/failure.json`
会保存用例，输入保存在 `out/core/planner/input.jsonl`。通常需要重放 `ordinary` 和
`optimized` 两条命令。分组限制检查只重放 `direct`，因为整批读取的对照命令无法执行该限制。
将保存的参数传给 `program` 并送入保存的输入。把报告中的退出状态及同目录下的标准输出、
标准错误文件与预期结果对比。
升级检查失败时会输出用例、报告目录和重放命令。请填入用例名并指定新目录。
发布验证会对比上一发布版和候选版的两个可执行文件，生成新的 `upgrade.json`，
并检查上游测试套件和性能。

### 离线通用查询基准

在装有 GNU time 的 Linux 上，从仓库根目录运行这组可选测试。它独立于 AI 基准和发布检查。
只测一个构建时，从下面两条命令中都去掉 `--before "$BEFORE"`。要用同一个程序自检，
可设置 `BEFORE=./bazel-bin/rjaq`。请为 `taskset` 选择一个可用的逻辑 CPU。

```sh
bazel build //:rjaq
python3 tests/bench_queries.py
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > general.jsonl
python3 scripts/bench-queries.py --suite general --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report general.jsonl
```

`copy`、`dynamic`、`update`、`sort` 和 `input` 共用一份含 200,000 条记录、
共 7,469,780 字节的[乱序追踪数据](../tests/group_scale.py)。`int` 的标准输入为空。
每次运行（包括预热）结束后，Python 都会检查退出码，确认标准错误为空，并将标准输出
与独立计算的答案逐字节比较。计时包括 GNU time 的开销、进程启动、读取输入、写入普通文件
和进程退出。生成输入和检查输出都在计时区间外完成。

每行 JSONL 标明用例和程序角色（`rjaq` 或 `before`）。`positions` 依次记录该用例在随机
打乱的预热轮和各测量轮中的执行位置，从零开始计数。`samples` 保存各轮的耗时（毫秒）
和峰值 RSS（MiB）。`ms` 和 `peak_MiB` 分别为两项的中位数，四舍五入到小数点后三位。
使用相同的可执行文件路径和选项时，`--check-report` 会检查用例是否齐全，核对命令、
执行顺序、摘要、样本和中位数，无需重新计时。

[双构建样本](benchmarks/general-0de13da.jsonl)使用提交 `0de13da` 构建的程序和本地
`v0.14.0` 发布版。两者均输出 `rjaq 0.14.0`，可通过 `binary_sha256` 区分。测试环境为
Linux x86-64 KVM 虚拟机（AMD EPYC 9K65，32 个逻辑 CPU，绑定 CPU 26，Python 3.15.3，
GNU time 1.9）。绑定 CPU 后，宿主机资源争用、时钟频率和缓存状态仍不可控。
这些样本仅用于本地核验。

### 比较过滤器的不同写法

`equivalent` 套件沿用上述计时和校验方法。每轮把所有构建的命令放在一起随机打乱，
每个构建有 14 条命令。只测一个构建时，去掉 `--before "$BEFORE"`。

```sh
BEFORE=./out/v0.14.0/rjaq-linux-x86_64
taskset -c 26 python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 > equivalent.jsonl
python3 scripts/bench-queries.py --suite equivalent --rjaq ./bazel-bin/rjaq \
  --before "$BEFORE" --repeat 5 --seed 617 --check-report equivalent.jsonl
```

每组（`family`）共用一份输入。Python 逐一核对每种写法（`variant`）的答案，包括末尾的换行符。
三组的基准过滤器分别为 `.usage.total`（4 种字段访问，结果为 314）、
`.rows | map(.n) | add`（4 种求和，结果为 16384）和
`group_by(.call_id) | length`（6 种分组查询，结果为 100000）。
计算 `time_ratio` 和 `rss_ratio` 时，用该写法的耗时和峰值内存中位数，分别除以同一构建、
同组基准写法（`canonical_id`）的对应中位数。计算前保留原始精度，比值保留 6 位小数。
读取完整输入的对照项 `group.ordinary` 的 `control` 为真，不列入优化目标。

[双构建基线报告](benchmarks/equivalent-dbb7fb1.jsonl)使用上述机器，测量了提交 `dbb7fb1`
构建的程序和本地 `v0.14.0` 发布版。排除对照项后，以下三种写法在两个构建中的峰值 RSS
比值均位居前三，表格按当前构建的比值降序排列。

| 查询 | `rjaq` | `before` |
| --- | ---: | ---: |
| `group_by(. \| .call_id) \| length` | 19.316× | 19.351× |
| `group_by(.call_id) \| . \| length` | 15.408× | 15.435× |
| `(group_by(.call_id) \| length) \| .` | 15.407× | 15.441× |

在这些输入上输出相同，不能证明不同写法会产生相同的错误或按相同顺序报错。
仅凭耗时也无法判断执行计划。

### 本地验证与基准测试

发布前，在支持 AVX2、负载较低的 Linux x86-64 机器上检出可信提交，保持工作区干净。
准备好[构建环境](#构建)、上述测试工具、GNU time 和 curl，在 `TMPDIR` 下为大文件和溢写
预留空间。如果开发分支仍输出上一发布版的版本号，请分别运行以下检查。
把 `BEFORE` 设为已经核验的 0.17.0 发行版，并使用全新的输出目录。两端都支持预检，
只有开发构建能列出选项。这些检查不会封存验证包。

```sh
./scripts/ci.sh verify
./scripts/ci.sh bench
python3 tests/upgrade.py --before "$BEFORE" --after ./bazel-bin/rjaq --agent-cli both --discovery after --output out/dev-upgrade
```

GitHub Actions 在必需的 `core` 任务中启用 `RJAQ_CI_SCALE=1`。如需单独重放规模检查，
请在仓库根目录运行 `./scripts/ci.sh core` 后执行 `python3 scripts/ci_scale.py`。
它复用通过验证的命令行程序和 `bench` 的全部负载，在使用前核验固定的 0.10.0 对照程序，
结束后删除临时报告。请在 `TMPDIR` 下为大文件和溢写预留空间。日志记录耗时，
每秒采样一次临时目录所在文件系统的整体可用空间，读数也会受其他进程影响。
CI 不生成发布验证凭据，也不发布性能测量结果。

在 Linux 上排查输入折叠的 RSS 时，请在同一台机器上用通过验证的构建和固定的对照程序，
分别重放 8192 行和 65536 行的用例。

```sh
python3 tests/replay_input_rss.py ./bazel-bin/rjaq --pairs 8 --pages > candidate.jsonl
python3 tests/replay_input_rss.py "$BEFORE" --pairs 8 --pages > control.jsonl
```

每行记录可执行文件的摘要、按启动顺序排列的两个峰值，以及以 KiB 为单位的增长量
（大输入减小输入）。每组交换启动顺序。任一组失败，重放程序都会在记录完所有组后
以状态码 1 退出。峰值必须低于 8192 KiB，增长量不得超过 2048 KiB。这两项检查只依据
GNU time 的读数。可选的 `--pages` 会附上观测到的 RSS 最高时子进程的 `smaps_rollup`
快照，无法采样时记为 `null`。可对比各次运行的 `AnonHugePages`。快照可能错过峰值，
也无法确定历史故障的原因。这项诊断独立于 CI。

仅在候选版本号和配方均已提交且工作区干净时执行发布验证。候选版本必须高于从该提交的
父提交回溯找到的上一版标签。例如，[0.16.0 发布提交](https://github.com/Constantine3/rjaq/commit/9a192ca4336db0fefc0c5d82cd9c221c36441012)
对应的上一版为 `v0.15.1`。之后仍输出 0.16.0 的提交，其历史中已包含 `v0.16.0`，
无法重复这次升级。脚本在启动任一 CI 任务前清除旧的成功标记和验证包，核对上一版标签及配方。
候选提交本身无需提前打标签。

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py verify "$tag"
```

[发布脚本](../scripts/release.py)依次执行以下步骤。排查失败原因时可以单独运行每一步。

- `./scripts/ci.sh verify` 核对程序和测试运行器的 Rattle 验证产物，运行原生测试、
  命令行测试和固定种子的[差分测试](../tests/differential.py)，并核对指定版本的 jaq 用例清单。
  用 `JAQ_SOURCE` 复用本地克隆，或用 `JAQ_REFERENCE` 复用匹配的参考程序。
- `./scripts/ci.sh bench` 校验 0.10.0 基线的 SHA-256，运行流式处理、长响应和分组规模测试，
  再对比两个程序在内存预算、摘要和轨迹场景中的性能。用 `RJAQ_BASELINE` 复用已下载的程序。
  测量期间暂停其他负载。
- `tests/upgrade.py` 比较候选版本和上一发布版。发布脚本核对 `upgrade.json` 中的
  两端程序信息和每条用例结果。

所有步骤都通过，且源码提交、编译器和可执行文件一致后，脚本会生成 `out/ci/verification.zip`。
可用 `--verification DIR` 或 `CI_REPORTS` 指定其他报告目录。压缩包包含构建信息、
原生测试结果、差分测试种子与用例数、逐例上游报告，以及 `performance/` 下的原始性能样本。
每对采样值依次为耗时（毫秒）和峰值 RSS（MiB）。报告还记录吞吐量、溢写字节数和归并轮数。
从 0.16.0 起，验证包的 `licenses/` 目录包含 [MIT 许可证](../LICENSE)和
[第三方声明](../THIRD_PARTY_NOTICES.md)。再分发二进制文件时，请随附此目录。

差分对比失败时，`differential/` 会在本地保留种子、参数、输入、标准输出、标准错误和退出码，
供重放使用。单独运行任一步骤都会使本地 `verified.sha256` 清单失效，发布前需重新运行完整命令。
解压报告后，在解压目录根部运行 `sha256sum -c verified.sha256` 即可校验文件。

## Linux 发布演练

请参阅[冻结分支和运行发布 CI](release-ci.zh-CN.md)，在验证期间继续推进主分支开发。

准备包含上一版标签的完整仓库、可用的指定版本编译器和已装好依赖的 Linux Homebrew
专用目录。在 `TMPDIR` 下为一次干净的 Bazel 构建和 Homebrew 目录副本预留空间。
先更新程序版本、双语指南和发布说明，写明用户能感知的改进，并附上回归测试、测量
或安装检查的链接。[发布脚本](../scripts/release.py)可根据通过证明检查的程序更新配方。

```sh
./scripts/setup.sh
tag=v$(./bazel-bin/rjaq --version | cut -d' ' -f2)
python3 scripts/release.py formula "$tag"
```

核对改动，完成方言与文档检查后提交。在该提交的干净工作区运行以下命令。
如果已有同一提交通过本地验证的报告压缩包，可跳过第一条命令，通过 `--verification DIR`
指定解压后的报告目录。

```sh
python3 scripts/release.py verify "$tag"
python3 scripts/release.py dry-run "$tag" --brew-template /path/to/linuxbrew
```

封存压缩包之前，`verify` 会运行与上一版标签的[升级比较](../tests/upgrade.py)。
执行上一版程序前会用对应标签的配方核对校验值。把 `BEFORE` 设为本地副本可跳过这次下载。
性能对比仍使用 0.10.0。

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

演练不会对外发布。脚本会拒绝不一致的元数据，运行[反例测试](../tests/release_checks.py)，
从同一提交分别导出两份源码，使用独立的 Bazel 输出目录构建，逐字节比较两次构建
和已验证的二进制文件。若 `build-1` 与 `build-2` 有差异，先调查原因再判断能否复现。

脚本验证直接安装、Homebrew 全新安装和升级。它分别复制指定的 Homebrew 目录，使用独立
的缓存和配置，并按配方中的原始 URL 将待发布文件放入缓存。可用 `--previous-binary FILE`
提供与上一版标签配方匹配的本地文件。两条 Homebrew 路径都会运行配方测试并核对安装的程序。
构建记录 `out/$tag/release.json` 包含受测源码树、Rattle 提交和校验值。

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

在本地为相同源码树打标签后，在该提交运行 `python3 scripts/release.py check "$tag"`。
从暂存目录发布 `rjaq-linux-x86_64`、它的校验文件 `SHA256SUMS` 和 `verification.zip`。
在发布说明中写明 `verification_sha256` 记录的压缩包校验值。按直接安装步骤验证线上程序，
并用发布说明中的校验值核对压缩包。

## 适用范围

[格式兼容性](compatibility.md)举例说明了 rjaq 如何处理指定版本的 jaq 会拆分、
改变或无法读回的 XJON、YAML、TOML 和 XML 数据。YAML 部分还介绍了末尾换行、
长键和多文档中锚点的作用域。

本项目面向 x86-64 Linux 上的 jaq 命令行工具。Rust 库 API 和浏览器交互环境是上游的独立产品。
JSON 读取器支持最多 512 层嵌套容器。过滤器解析深度达到 512 层时会被拒绝，
过长的运算符链也计入这一深度。模块和部分其他格式另有 128 层的限制。
编解码器、正则表达式引擎、数学函数和时区处理均为独立实现。针对指定版本的兼容性测试
只覆盖特定输入，在其他输入、诊断信息、数值舍入和资源限制方面仍可能存在差异。
