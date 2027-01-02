# 与 jq 和 jaq 的兼容性

[<img src="rjaq-logo.png" width="92" align="right" alt="rjaq 首页">](../README.zh-CN.md)

[English](compatibility.md) | 简体中文

[使用指南](guide.zh-CN.md) · [升级脚本](scripting.zh-CN.md) · [AI 基准测试](ai-benchmarks.zh-CN.md)

正式版的差异见[脚本调用选项](#脚本调用选项)、[jaq 类型转换](#jaq-类型转换)、
[流式过滤器](#流式过滤器)和 [JSON 文本序列](#json-文本序列)。
下文的格式示例在 x86-64 Linux 上使用 [jaq 的 6ff4cef 修订版](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc)复现，
结果仅适用于该修订版。要对比结果，请将命令中的 `jaq` 换成 `rjaq` 再运行一次。
[原生测试](../src/tests.rt)覆盖转换过滤器，[命令行测试](../tests/flags.py)检查可执行文件读写的字节。

## jq 兼容原则

**所有功能和语法必须 100% 兼容 jq。** 这条原则适用于每一次改动。
[待修差异](../tests/jq/gaps.jsonl)列出了 rjaq 仍未做到的部分。jq 程序必须能原样运行。
保留语法的接受和拒绝边界、优先级、作用域、内建函数参数个数、命令行选项和默认行为。
核对输入消耗、输出值、顺序和重复次数、格式、出错前的输出、诊断、退出码和文件副作用。
扩展须显式启用，与 jq 调用隔离。

先查[官方手册](https://jqlang.org/manual/v1.8/)和
[jq 测试](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108/tests)。
遇到分歧时，用[固定的 jq 发行版](../scripts/test-stable.sh)在相同参数、输入和环境下复现。
记录歧义和上游版本差异。遵循 jq 文档定义的行为，用固定版本核对。
变更目标前先排查[上游缺陷](#上游缺陷)。jaq、ujq、论文和旧版 rjaq 分别作为对照。
不得为了通过证明、加速或更改版本而引入不兼容行为。

### 上游缺陷

发行版也可能有缺陷。实测记录和要保证的行为须分开。

1. 将用例缩减到最小命令和输入，记录版本、环境、输出、诊断、退出码和副作用。
   涉及崩溃或数据损失风险时，使用安全样例或上游证据，切勿重现破坏。
2. 核对手册、官方测试、其他受影响的版本及上游报告或修复。仅凭结果出乎意料或与 jaq
   不同，无法认定上游有错。证据不足时标记为**待核实**，保留观测，暂缓有争议的改动和证明。
3. 确认缺陷后，引用证据，说明预期语义、受影响的版本及对脚本的影响。保留正确行为并添加
   回归测试，另行对照固定版本的 jq。用双语记录差异，在升级时复核。

严格模式须保留每一项差异。疑似和已确认的缺陷都不能算作匹配，也不能据此扩大例外范围。
不得为通过对照而改写实测记录、添加豁免或削弱证明。

### 如何检查改动

对受影响的行为，补充最小正例和边界用例或反例。涉及 `input` 或消费者提前停止时，包含相应副作用。
先对照 jq，再选证明命题或做优化。模型有分歧时，保留反例，指出哪些假设不成立，
一并修正目标、实现和测试。保留仍有用的条件证明。

```sh
python3 tests/jq_compatibility.py ./bazel-bin/rjaq
python3 tests/jq_compatibility.py ./bazel-bin/rjaq --jq "$JQ" --source "$JQ_SOURCE"
python3 tests/jq_compatibility.py ./bazel-bin/rjaq --strict
```

第一条命令可离线执行。运行第二条前，将 `JQ` 设为[固定的 Linux x86-64 二进制文件](../scripts/stable.sha256)，
将 `JQ_SOURCE` 设为对应的[源码目录](https://github.com/jqlang/jq/tree/34f7186b86743a083a589741b6cea95293524108)。
它用 `jq --run-tests` 核对原测试位置，再运行两个命令行程序。
托管 CI 用固定二进制文件再次比对命令行行为。严格模式遇到任何剩余差异或未核对的运行结果都会失败。

单独复现[历史实验](../tests/jq/audit.json)时，将 `BASE` 设为记录的主线可执行文件，
`JAQ` 设为记录的 jaq。以下命令核对二者的摘要，jaq 的结果不作为验收标准。

```sh
python3 tests/jq_compatibility.py "$BASE" --jq "$JQ" --audit-jaq "$JAQ"
```

每条[用例](../tests/jq/cases.jsonl)记录标识、参数、程序、标准输入和 jq 的退出码、标准输出与标准错误。
[检查程序](../tests/jq_compatibility.py)按字节比较，对较大或非 UTF-8 输出记录长度和 SHA-256。
只有一条导入模块的诊断会在两端去掉临时目录前缀。
每条差异只记录一个用例的一个观测项及其原始结果。差异变化会导致检查失败。
修复时在同一个 PR 中删除已消除的条目。[历史检查](../scripts/contract_delta.py)保留用例，禁止新增或扩大差异。
不得把候选程序的输出填作 jq 的期望结果。

### 核查发现

核查[主线 `43548f8`](https://github.com/Constantine3/rjaq/commit/43548f8156a33e3f6aeb2f5c0246f36a741450a5)时，
固定的 jq 通过了 7 个文件中的全部 879 条原始测试。逐条用 `-L tests/modules -c -- FILTER` 运行时，
在 jq 可编译的 860 条中，rjaq 拒绝了 49 条。在 jq 编译失败的 19 条中，rjaq 接受了 7 条。
这些数字也包括内建函数和模块解析。可检查 `?//`、`$__loc__` 和 `{(0):1}`。
不能据此计算整门语言的兼容率。

日常检查沿用原始输入，只有 `jq.test:1641` 例外。输入 `"abc"` 时，
`try (. * 1000000000) catch .` 在 jq 上返回简短的错误值，rjaq 却输出了 3,000,000,003 字节。
为限制日常输出量，这一例用空标准输入只检查编译，运行时差异仍待修复。
[模型回放与针对性用例](semantics.zh-CN.md#核对证明目标)单独分组。
回归检查通过时仍可能报告现有差异。

## 一个负数被拆成两条记录

```sh
printf '%s\n' '-042' | jaq -cs .
printf '%s\n' '[-042]' | jaq -c .
jaq -nc '"-042" | [fromjson]'
```

第一条和第三条命令都输出 `[0,42]` 并成功退出，第二条命令失败，退出码为 5。
[XJON 语法](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/docs/formats.dj#L35-L40)明确允许 `-042`。作为对照，`042` 和 `+042` 都只产生一个输入值，
而 `jaq -n -- '-042'` 会把过滤器中的字面量求值为 `-42`。
[输入读取器](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-json/src/read.rs#L114-L128)使用 hifijson 0.5.1。它的[数字扫描器](https://github.com/01mf02/hifijson/blob/62eb097afa7f777f5da35f89cfd40296bc14048a/src/num.rs#L80-L104)读到负号后紧跟的零时，
就会结束对整数部分的扫描。

在这三条命令中，rjaq 都读出一个负数，输出 `[-42]`。
即使整数超出有符号 64 位范围，rjaq 也会去掉前导零。
例如，`-009223372036854775809` 与 `-9223372036854775809` 比较时相等。
恒等过滤器会保留小数和指数的原始写法。

## YAML 改变字符串类型并合并键

```sh
printf '%s\n' '{"a ":1,"a":2}' | jaq --to yaml | jaq -c --from yaml
jaq -nc '["+1", ".5", "amy "] | toyaml | fromyaml'
```

第一条管道执行成功，却只输出 `{"a":2}`。第一个键末尾的空格丢失，第二个值覆盖了第一个值。
第二条命令输出 `[1,0.5,"amy"]`。[YAML 写入器](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-fmts/src/write/yaml.rs#L148-L173)没有给这些标量加引号。
rjaq 会加上引号，保留两个不同的键、字符串类型和末尾的空格。

### 文件末尾的块文本

```sh
printf 'prompt: |\n  answer briefly' | jaq -c --from yaml '.prompt'
printf 'prompt: |\n  answer briefly\n' | jaq -c --from yaml '.prompt'
```

指定修订版的 jaq 对两种输入都返回 `"answer briefly\n"`。
rjaq 遵循 [YAML 1.2.2 对块标量末尾换行的处理规则](https://yaml.org/spec/1.2.2/#8112-block-chomping-indicator)，仅在原文以换行结尾时保留该换行。
用 rjaq 运行第一条命令得到 `"answer briefly"`，第二条得到 `"answer briefly\n"`。

### 较长的映射键

[YAML 对隐式键的长度限制](https://yaml.org/spec/1.2.2/#822-block-mappings)为 1,024 个 Unicode 字符，引号和转义字符也计入长度。
指定修订版的 jaq 可能写出更长的隐式键，导致它自己的块映射读取器无法读回。
rjaq 会用问号将这类键标记为显式键。

### 每个文档的锚点相互独立

```sh
printf '%s\n' '--- &v 1' '--- *v' | jaq -c --from yaml .
```

指定修订版的 jaq 会输出两次 `1`。rjaq 先输出第一个值，然后报告第二个文档中有未知别名，
以退出码 5 结束。请在别名所在的文档中定义锚点。命令行工具会先读取完整的 UTF-8 文本，
再按需逐个解析文档，因此只请求第一个文档的过滤器可以成功执行。

## TOML 无法读回空键

```sh
printf '%s\n' '{"":1}' | jaq --to toml
printf '%s\n' '{"":1}' | jaq --to toml | jaq -c --from toml
```

[TOML 写入器](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-fmts/src/write/toml.rs#L68-L78)输出 ` = 1`。尽管该输入属于[文档列出的可往返转换范围](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/docs/formats.dj#L239-L242)，
读回这一行仍会失败，退出码为 5。rjaq 输出 `"" = 1`，两种读取器都能读回。

## XML 属性的定界符与属性值中的引号冲突

```sh
printf '%s\n' "<p title='say \"hi\"'/>" | jaq --from xml --to xml .
```

[XML 写入器](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-fmts/src/write/xml.rs#L147-L160)输出 `<p title="say "hi""/>`，无法解析为 XML。
[手册](https://github.com/01mf02/jaq/blob/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/docs/formats.dj#L349-L352)说明实体会原样保留。对这个输入，使用单引号作为属性值的定界符，
就能完整保留原值，无需解码或重新编码任何实体。rjaq 采用这种做法，
只有在构造出的值同时包含两种引号时，才会将其中的双引号转义为 `&quot;`。

## 笛卡尔积中的解构

```sh
printf '10\n' | rjaq -ce '((. as [$a] | $a) + empty),42'
printf '10\n' | rjaq -ce '((. as [$a] | $a) + empty),error("END")'
printf '1\n2\n4\n' | rjaq -nce '10 | ((. as [$a] | $a) + (input|empty)),input'
```

数组模式无法解构 `10`。右侧没有结果与该错误配对，开发版因此继续求值。
与 jq 1.8.2 和 jaq 3.2.0 一样，三条命令分别输出 `42`（退出码 0）、
首先报告 `END`（退出码 5）、输出 `2`（退出码 0）。第三条命令的右侧
先读取 `1` 再放弃输出。rjaq 0.19.0 在这三种情况下都会因下标错误而停止。
将第一条命令中的 `empty` 换成 `1`，仍会报告一次该错误。

升级前请检查依靠捕获下标错误来编辑文件的脚本。对内容为 `10` 的单个 JSON 文件，
`try ((. as [$a] | $a) + empty) catch 9` 原来输出 `9`。现在右侧没有配对结果，
处理器收不到错误，过滤器成功执行但没有输出。因此即使 `-e` 返回 4，
`-i` 或 `-o` 也可能用空文件替换目标。在这个例子中，可将笛卡尔积移入绑定体，
让模式在笛卡尔积开始前失败。

```sh
printf '10\n' | rjaq -ce 'try (. as [$a] | ($a + empty)) catch 9'
```

这条命令输出 `9` 并返回 0。如果动态键的读取错误未被捕获，编辑仍会中止。
对 `{}\n{` 执行 `((. as {(input):$a} | $a) + empty),42` 时，
第二条记录损坏，命令行会报告第 2 行字节位置 1，返回 5，目标文件保持原状。
操作系统的读取错误保留退出码 2。

解构错误没有配对结果时，程序还可能继续读取输入。对 `10\n{` 执行
`(((.,input) as [$a] | $a) + empty),42` 时，程序在 `10` 的解构失败后继续执行 `input`。
第二条记录损坏，编辑在输出 `42` 前中止。外层 `try` 可以捕获读取错误，允许替换文件。

即使处理器捕获了解构错误，右侧也可能已经读取了一条记录。使用 `-nce`，
依次输入 `101` 和 `102` 时，`10 | (try ((. as [$a] | $a) + input) catch 9),input`
先输出 `9`，再输出 `102`。处理器运行时右侧已读过 `101`。在这个例子中，
`10 | (try (. as [$a] | ($a + input)) catch 9),input` 保留原先的输出顺序，
先输出 `9`，再输出 `101`。

解构时，跳转的位置会影响结果。

```sh
printf '10\n' | rjaq -ce 'label $out | 11, ((. as {(break $out):$a} | $a) + empty), 99'
printf '10\n' | rjaq -ce 'label $out | 11, ((. as $a | try break $out catch empty) + empty), 99'
```

第一条命令在准备动态键时直接跳到 `$out`，rjaq 仍只输出 `11`。
第二条命令绑定成功，[从 `try` 中跳出](#从-try-中跳出)时没有配对结果，
因此 rjaq 现在依次输出 `11`、`99`。两条命令中，jq 1.8.2 和 jaq 3.2.0
都依次输出 `11`、`99`。三个工具均正常退出。

## 按非标准数值键分组

标准 JSON 不包含 `NaN`。在 XJON 中，`NaN` 与自身不相等，即使它位于数组或对象中也是如此。
因此，每个这样的键都单独成组。从 0.4.0 起，如果两个键在相互比较时都小于对方，
`group_by` 会按出现顺序的逆序排列。这样，即使重复行的数量发生变化，
流式汇总与普通求值器的结果也能保持一致。jaq 3.2.0 和较早的 rjaq 正式版可能给出不同的组间顺序。
如果需要在不同实现间保持顺序一致，请在分组前将非标准键规范化。

## 从更新目标跳出

```sh
printf '0\n' | rjaq -c 'label $out | 1, ((break $out) |= 3), 2'
printf '0\n' | rjaq -c 'label $out | 1, (try ((break $out) |= 3) catch 9), 2'
```

在开发版和 jaq 3.2.0 中，两条命令都只输出 `1` 并正常退出。
按[更新规则](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L529-L545)，
控制流跳转到词法作用域中匹配的标签，右侧更新表达式和 `catch` 分支都不会执行。
jq 1.8.2 的第一条命令结果相同，第二条依次输出 `1`、`9`、`2`。
rjaq 0.19.0 执行第一条命令时在输出 `1` 后报告非法路径（退出码 5），
第二条依次输出 `1`、`9`、`2`。

在 `|=` 左侧跳出会跳过右侧更新表达式。`del` 和赋值表达式的目标也支持跳出。
`=`、`+=` 和 `//=` 等赋值操作会先求右侧的值。

处理单个 JSON 文件时，`label $out | ((break $out) |= 3)` 不产生输出。
**`-i` 会清空输入文件，`-o` 会清空目标文件**，即使 `-e` 返回 4 也会完成替换。
如需取消替换，用未捕获的 `error("stop")` 代替 `break $out`。
如需保留跳过的记录值，用 `if .skip then . else (.v |= . + 1) end`。

## 读取动态键

```sh
printf '[1,]' | rjaq --json-errors -nce 'empty[input],42'
printf '{}\n{' | rjaq --json-errors -ce '(.a[input] + empty),42'
```

旧版会输出 `42` 并以状态码 0 退出。开发版报告 `invalid_input` 并以状态码 5 退出，
错误位置分别为第 1 行字节位置 3 和第 2 行字节位置 1。
在 Linux 上读取目录时会失败，退出码为 2。这些情况下标准输出会保留先前的结果。
处理单个 JSON 文件时，`-i` 保留源文件，`-o` 不会改写已有目标文件，也不会创建新文件。

单值键可能在基表达式产生结果前就读取输入。对 `0 1` 使用 `-nc`，
`empty[input|.x],[inputs]` 仍然输出 `[1]`，因为只有实际选取时才会报告查找错误。
多值键的 `empty[inputs],[inputs]` 输出 `[0,1]`。
若要在读取失败时取消替换，请让错误向外传播。用 `try empty[input] catch empty` 捕获后，
仍可能用空输出替换文件。`empty[input]?` 只让查找变为可选，读取错误仍会向外传播。
另见[组合结果时的读取失败](#组合结果时的读取失败)。

## 组合结果时的读取失败

```sh
printf '{}\n{' | rjaq -ce '(input + empty),42'
printf '{}\n{' | rjaq -ce '7,(inputs + empty),42'
printf '{}\n{' | rjaq -ce 'try (input + empty) catch 99'
```

第一条命令没有输出，第二条只输出 `7`。两条命令都在过滤器内读到残缺的记录，
报告第 2 行字节位置 1，以状态 5 退出。`--json-errors` 给出的代码是 `invalid_input`。
如果读取时发生 I/O 错误，退出状态仍为 2。第三条命令捕获错误并输出 `99`。
在 rjaq 0.19.0 中，前两条命令还会输出 `42`，第三条没有输出。
当另一侧没有可配对的值时，组合结果可能丢失读取错误。

对象字段和字符串插值中的读取也遵循这一规则。求值错误仍需有配对的值才会显现。
在 `error("E") + input` 中，读取成功会报告 `"E"`，读取失败会直接报告输入错误，
正常读到末尾时没有输出。在 `(empty + input),42` 中，过滤器没有尝试读取，
外层输入循环可能在输出 `42` 后才报告坏记录。加上 `-n` 后，
`first(7,input)` 会保留第一条记录供后续读取。

等待配对的 `halt` 或 `break` 在另一侧没有结果时仍会消失，
例如 `(halt + empty),42` 输出 `42`。在 `try (halt + input) catch 99` 中，
无论读到值还是读取失败，先执行的 `halt` 都会取消编辑。
这也适用于 `.a[input]` 里的读取失败。在 `try (input + halt) catch 99` 中，
若读取先失败，处理分支可以写入 `99`。

```sh
printf '{' | rjaq -nce 'label $o | 11, (try ((break $o) + input) catch 8),42'
printf '10\n20\n30\n' | rjaq -nce '(label $o | (break $o) + input),input'
```

第一条命令中，跳转将读取错误带到对应的标签。标准输出只有 `11`。
命令报告第 1 行字节位置 1，以状态 5 退出。标签外的显式处理分支可以捕获该错误。
在 rjaq 0.19.0 中，跳转可能掩盖读取错误，导致程序仅把此前的输出写入文件。
第二条命令仍会消耗 `10` 并输出 `20`。如果第二条记录损坏，
最后一个 `input` 会失败并取消编辑。

配对顺序会影响结果。在 `error("cancel") + (break $o)` 中，左侧错误优先。
在 `error("cancel") + ((break $o) + input)` 中，读取失败时，跳转可以在外层完成配对前到达标签。
读取成功时仍报告 `"cancel"`。缓存更新结果、归约分支或路径输入时已经发生的读取错误，
也会在消费方用 `first` 提前停止时保留。

用 `-nce` 处理一条损坏的记录时，
`path(foreach ((1,input)|.) as $x (.;empty)),42` 在缓存输入时就已尝试读取，
因此以状态 5 退出且没有输出。即使改用 `(.;.)`，也不会输出缓存中的 `[]`。
从这个例子中去掉 `|.` 后，`(1,input)` 逐项执行。
空的更新步骤让它在尝试读取前停止，因此过滤器输出 `42`，该记录仍未读取。

**上述组合中的读取错误若未捕获，就会取消文件替换。** 对前两个过滤器，
`-i` 保留源文件，`-o` 既不替换也不创建文件。此前写到标准输出的内容仍可见。
如果处理分支返回 `false` 或没有输出，即使 `-e` 最终返回 1 或 4，
程序仍可能先写入 `false` 或清空文件。`(input + empty)?` 也会捕获错误且没有输出。
只有确实希望写入处理结果时才捕获错误。

## 从 try 中跳出

```sh
printf '10\n' | rjaq -ce 'label $o | ((try break $o catch 9) + empty),42'
printf '10\n' | rjaq -ce 'label $o | 11, ((try break $o catch 9) + 1),42'
printf '10\n20\n' | rjaq -nce '(label $o | (try break $o catch 9) + input),input'
```

第一条命令输出 `42`，退出码为 0。跳转没有配对结果，求值继续。
rjaq 0.19.0 此时没有输出，退出码为 4，`-i` 或 `-o` 可能写入空文件。
第二条命令仍只输出 `11`，配对后的跳转到达对应的标签。
两次跳转都不调用处理器。去掉 `try` 和 `catch 9` 也会得到相同结果。

第三条命令在配对时消耗 `10`，随后输出 `20`。此处的读取错误现在可能暴露出来。
[文件替换规则](#组合结果时的读取失败)保持不变。未捕获的读取错误会取消替换，
成功但没有输出的过滤器仍可写入空文件。

## 脚本调用选项

[命令行用例](../tests/agent_cli.py)将 [rjaq 0.15.0](guide.zh-CN.md#构建)
与官方发布的 [jq 1.8.2](https://github.com/jqlang/jq/releases/tag/jq-1.8.2) 和 [jaq 3.2.0](https://github.com/01mf02/jaq/releases/tag/v3.2.0) 进行对比。
[上游测试套件](../tests/upstream/README.zh-CN.md)使用较新的 jaq 开发版快照。

[脚本升级说明](scripting.zh-CN.md#带-bom-或-nul-的-json-输入)对比了 rjaq 0.17.0 与 jq 1.8.2
遇到 UTF-8 BOM、原始 NUL 字节和 JSON 转义序列时的退出码与部分输出。

[rjaq v0.14.0 正式版](https://github.com/Constantine3/rjaq/releases/tag/v0.14.0)不接受 `trimstr` 和 `totype`，使用 `-o .csv` 时写出 CSV。
在 0.15.0 中，[#20](https://github.com/Constantine3/rjaq/pull/20)新增了这两个过滤器，并将该文件名对应的默认输出格式改为 JSON。
[使用指南](guide.zh-CN.md#过滤器与隐藏文件)给出了 0.14.0 的替代写法，
也说明了如何在这两个版本中用 `--to json` 强制输出 JSON。

```sh
python3 tests/agent_cli.py ./bazel-bin/rjaq --jq jq --reference jaq
```

- jq 的 [`trimstr` 用例](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/jq.test#L1528-L1542)覆盖字符串两端和空模式。
  rjaq 的源码测试还检查了重叠模式、生成器产生的多个参数和多字节文本。
- jaq 的 [`-o` 示例](https://github.com/01mf02/jaq/blob/v3.2.0/docs/cli.dj#L198-L220)根据目标文件的扩展名选择 TOML 或 JSON。
  jaq 3.2.0 和 rjaq 0.15.0 都能写入文件名达到长度上限的文件，
  也能在所有输入都处理成功后替换其中一个输入文件。
  无论读写，文件名开头的单个点本身都不表示后面是扩展名。
- 以文件为输入时，`-i` 会逐个改写输入文件。若另用 `-o` 指定独立的目标文件，
  成功后该文件为空。如果目标指向某个输入文件，jaq 3.2.0 和 rjaq 0.14.0 正式版
  可能清空该输入并以退出码 0 结束。为避免数据丢失，rjaq 0.15.0 会在改写任何文件之前
  以退出码 2 结束。它比较文件名和解析后的父目录。即使通过符号链接访问父目录，
  检查仍然生效。路径最后一级的不同硬链接和符号链接仍视为不同的目录项。
- 三种工具都支持用 `--args` 传入字符串位置参数，用 `--argjson` 传入具名 JSON 参数。
  jq 和 rjaq 允许在同一条命令中用 `--jsonargs` 和 `--args` 切换模式。
  如果一个位置参数的值不完整或包含多个值，两者都以退出码 2 结束。
  rjaq 在此接受与具名 JSON 参数相同的 XJON 扩展，包括 `+3`。
  无效的 `--argjson` 参数仍对应退出码 5。
- 当 `--arg`、`--rawfile`、`--slurpfile` 和 `--argjson` 绑定同一个名称时，
  rjaq 0.17.0 和 jaq 3.2.0 按上述固定顺序应用绑定。因此即使 `--argjson` 最先出现，
  也会采用它的值。重复使用同一选项时保留最后一个值。本节核对了 16 种有序组合，
  其中 10 种在 jq 1.8.2 下结果不同。例如，`--arg x alpha --argjson x 2` 会保留先前的
  `--arg` 值。要让脚本跨工具运行，请使用不同的名称，在过滤器中选择所需的值。
  [使用指南](guide.zh-CN.md#脚本调用选项)提供了涉及 `$x` 和 `$ARGS.named.x` 的示例。
- jq 和 rjaq 都支持 `--unbuffered`，标准输入尚未关闭时就能输出结果。
  rjaq 默认也会在每条记录结束时刷新输出。带内存预算的分组计划仍沿用整批输出规则，
  要么输出全部结果，要么完全不输出。
- jaq 3.2.0 不接受 `--jsonargs` 和 `--unbuffered`。
  [JSON 错误格式](guide.zh-CN.md#脚本调用选项)是 rjaq 特有的功能。
  两个对照工具都不接受 `--json-errors`。不加该选项，rjaq 仍可输出默认的文本错误和不带标签的分组统计。
  可选的诊断字段 `code` 用于区分不支持的限制（`unsupported_group_plan`，
  涵盖 `usage` 和 `io` 两种路径）、不同键的数量超限（`group_limit_exceeded`）、
  内存预算容不下工作集（`group_budget_exceeded`）、禁止溢写（`spill_disabled`）
  和溢写文件操作失败（`spill_io_error`）。编译和输入解析错误分别使用
  `invalid_filter` 和 `invalid_input`。这也包括状态码为 0 的序列恢复诊断。
  若错误码缺失或无法识别，请改用 `category` 和 `status`。
  过滤器自定义的错误、统计信息和 `--stream-errors` 数据不会增加错误码。

## jaq 类型转换

[jaq 3.2.0](https://github.com/01mf02/jaq/blob/v3.2.0/jaq-json/src/defs.jq#L1-L4) 和 [rjaq 0.15.0](#脚本调用选项) 都提供 `totype(p; e)`。
它可以从一个字符串产生多个结果。例如，`"1 false 2" | totype(isnumber; null)`
依次产生 `1`、`null` 和 `2`。JSON 解析错误会传给调用方。

对于 `tonumber`，rjaq 保持与 jq 1.8.2 一致的只转换一个数字的行为。
输入为 `"1 2"` 时，两者执行 `[try tonumber catch null]` 都得到 `[null]`，
而 jaq 3.2.0 返回 `[1,2]`。内置过滤器测试分别核对这些结果，还覆盖尾部空白和格式错误的文本。

jaq 正式版和本地验证所用的开发版都显示 `jaq 3.2.0`。
请将 `--jaq-release` 与官方二进制文件及对应版本的源码一起使用。
[过滤器测试套件](../tests/filters.py)检查正式版中的 260 个签名，不包括交互式 `repl`。
开发版套件使用单独的清单，其中以 `fromlogfmt` 和 `tologfmt` 取代了 `totype`。

```sh
release=$(command -v jaq)
python3 tests/builtins.py ./bazel-bin/rjaq --jaq-release "$release"
python3 tests/filters.py ./bazel-bin/rjaq --jaq-release "$release" --source /path/to/jaq-3.2.0
```

## 流式过滤器

[流式处理用例](../tests/streaming.py)包含 [jq 1.8.2 手册中的示例](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/man.test#L956-L968)。
测试核对输出字节、退出码和诊断信息，包括各命令行工具的错误前缀。
jaq 3.2.0 报告这三个过滤器均未定义，退出码为 3。

```sh
python3 tests/streaming.py ./bazel-bin/rjaq --jq jq
python3 tests/stream_scale.py ./bazel-bin/rjaq
```

- `tostream` 按插入顺序遍历已解析的值。解析时已经处理了重复键。
  使用 `--stream` 时，重复键会依次传给 `fromstream(inputs)`。
  对于相同的路径，最后一个值生效。同一键多次出现时，不同的子项可以同时保留下来。
- `fromstream(f)` 遇到 `[[],value]` 或深度为一的闭合事件时输出根值。
  输入结束时，它会丢弃尚未完成的根值。重建期间，当前根值保存在内存中。
  如果要处理由非空对象组成的大数组，请参考[逐行处理示例](guide.zh-CN.md#从事件重建值)。
  Linux 规模测试在 8 MiB 的峰值 RSS 限制内完成了 16,384 行数据的往返转换。
- `n | truncate_stream(f)` 沿用调用方的变量绑定，以 `null` 为输入运行 `f`。
  当 `n` 为非负整数时，它丢弃深度小于或等于 `n` 的事件，再从其余每条路径的开头移除 `n` 个分量。
- 重建时支持由字符串键和数组下标组成的 JSON 路径。每条路径最多包含 512 个分量。
  填补数组空位时，每个事件最多可隐式补入 1,048,576 个空值。
  这一填充限制是 rjaq 特有的，稠密数组不消耗该额度。
  本节不涵盖路径中的切片对象，也不保证对任意异常事件给出与 jq 完全相同的诊断。

## JSON 文本序列

[序列测试用例](../tests/streaming.py)固定使用 [jq 1.8.2](https://github.com/jqlang/jq/tree/jq-1.8.2)，并包含它的 [Shell 示例](https://github.com/jqlang/jq/blob/jq-1.8.2/tests/shtest#L60-L97)。
运行上面的流式处理命令，可以逐字节对比标准输出和标准错误（包括 RS 和 LF），并检查退出码。
jaq 3.2.0 和指定的开发版都不接受 `--seq`，退出码为 2。

- 读取器跳过第一个 RS 之前的内容。如果整个输入都没有 RS，读取器会在文件末尾报告丢弃了一段文本。
  允许空帧。请在每个数字之后保留换行符。若数字后直接到达文件末尾或紧跟 RS，
  普通模式会丢弃可能被截断的数字，事件模式则会输出它。
  如果未闭合的容器后面是空白和 RS，普通模式会直接丢弃该容器，不发出警告。
- 纯文本警告保留 jq 的 `jq: ignoring parse error: ` 前缀。警告不改变 `-e` 判断所依据的最后一个结果。
  使用 `--json-errors` 时，可恢复诊断中的状态码 0 只描述对应的记录。
  求值失败仍会中止命令。`--stream-errors` 会将恢复事件发往标准输出。
- rjaq 总会丢弃从出错处到下一个 RS 之前的内容。例如，对于 `\036bad\n99\n\0362\n`，
  jq 1.8.2 可能同时输出 99 和 2。rjaq 只输出 2，并且只报告一次首个错误。
  `input` 和 `inputs` 也采用相同的恢复方式，此时 jq 可能抛出求值错误。
  对于任意格式错误的词法单元、非标准数字和不完整的字符串片段，具体诊断可能不同。
  已经输出的流式事件无法撤回。要避免过滤器收到不完整的数据，请按整条记录处理。
- [Linux 规模检查](../tests/stream_scale.py)选取特定事件路径，
  在 8 MiB 的峰值 RSS 限制内测量一个 1 GiB 字符串的长度，并跳过一段同样大小的损坏文本。
  构造完整的值或一次读入所有记录时，所需内存与保留的数据量成正比。
