# 用 AnTT 核验 jq 语义

[English](semantics.md) | 简体中文

对输入 `null` 执行 `empty, .` 应产生什么结果？第一个过滤器不发出任何结果。
第二个过滤器原样发出一次输入。可以观察到单个空值和没有结果的差别。

```sh
printf 'null\n' | rjaq -c '[empty, .]'
# [null]
```

## 范围与依据

[专项 #812](https://github.com/Constantine3/rjaq/issues/812) 依据
[Michael Färber 的规范](https://arxiv.org/pdf/2403.20132v2)核验 rjaq。
论文给出 jq 子集的语义。第 3 和第 4 节介绍过滤器转换和求值，
第 5 节讨论更新，第 6 节区分可执行参考实现 ujq 和优化的 jaq 解释器。
派生规则可查阅[对应源码](https://github.com/01mf02/jq-lang-spec/tree/3fb46fd9803f924efae5fb1c37a1853edb2cc861)
和[早期形式化论文](https://arxiv.org/pdf/2302.10576v1)。
本项目中的 AnTT 证明针对 rjaq，不能据此认为整个 jq 或 jaq 实现已获验证。

从解析和名称解析完成处开始，参考模型观察输入、词法环境以及由成功值、错误或控制转移组成的有序结果流。
消费端可以提前停止。命令行会显示首个未处理错误之前的结果前缀，须区分这一边界和中间结果流。
扩展二进制值、模块加载、文本格式化、外部读写和操作系统调度均不属于这些语言规则的范围。

## 如何选用证据

| 来源 | 用途 |
| --- | --- |
| [形式化规范修订稿](https://arxiv.org/pdf/2403.20132v2)与[初稿](https://arxiv.org/pdf/2403.20132v1) | 清单以修订稿定义为准，追踪差异时对照旧版转换与更新规则。相同证明义务只计一次。 |
| [早期指称语义](https://arxiv.org/pdf/2302.10576v1) | 核对表 2 的避捕获替换、表 3 的过滤器等式、引理 3.2 的绑定消去与表 4 的早期更新模型。逐项按修订稿复核前提。 |
| [ujq](https://github.com/01mf02/jq-lang-spec/tree/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq) | 对受支持的子集追踪转换、求值与库定义。它与 jaq 共用解析器，一致的结果无法独立验证解析过程。 |
| [jaq 手册](https://gedenkt.at/jaq/manual/)、[实现与测试](https://github.com/01mf02/jaq/tree/6ff4cef8c8ed6ad4bcf6684771e5776786896cfc/jaq-core) | 核对优化解释器记录的行为差异、运算顺序、折叠和路径。[上游回放](../tests/upstream/README.zh-CN.md)始终使用固定源码。 |
| [jq 手册](https://jqlang.org/manual/v1.8/)与[测试集](https://github.com/jqlang/jq/blob/34f7186b86743a083a589741b6cea95293524108/tests/jq.test) | 对照 C 实现核验兼容性。可执行检查使用[固定的二进制程序](../scripts/test-stable.sh)，明确记录分歧。 |

例如，输入为 `[10,20]` 时，`7 as $x | .[(0,1)] | . + $x` 依次产生 `17,27`。
展开为 `7 as $x | (0,1) as $i | .[$i] | . + $x` 会保留两个结果。
若复用 `$x` 绑定索引，就会捕获原本指向外层的引用，结果变为 `10,21`。
三个解释器均表现出这一差异。证明一般规律还需使用全新变量名、满足引理 3.2 的上下文，并明确错误和路径的适用范围。

## 固定规则清单

[清单](../scripts/semantic-rules.json)包括 10 条语言规则与 3 项执行路径等价性验证。
后者在明确的适用范围内对照执行策略和规范求值。论文没有对 rjaq 调度器作出保证。

| 规则 | 可观察的要求 | 任务 |
| --- | --- | --- |
| `jq.identity` | 原样发出一次输入。 | [#815](https://github.com/Constantine3/rjaq/issues/815) |
| `jq.empty` | 不发出结果，输入为空值时也一样。 | [#816](https://github.com/Constantine3/rjaq/issues/816) |
| `jq.comma` | 左右两侧使用相同输入，先左后右拼接。 | [#817](https://github.com/Constantine3/rjaq/issues/817) |
| `jq.pipe` | 只向下一个过滤器传递成功值，按顺序展开结果。 | [#818](https://github.com/Constantine3/rjaq/issues/818) |
| `jq.select` | 谓词每产生一次真值就保留一次原始输入。 | [#819](https://github.com/Constantine3/rjaq/issues/819) |
| `jq.map` | 迭代并执行过滤器，收集结果流。 | [#820](https://github.com/Constantine3/rjaq/issues/820) |
| `jq.reduce` | 保持累加器分支、绑定顺序和空更新的语义。 | [#821](https://github.com/Constantine3/rjaq/issues/821) |
| `jq.update` | 区分基于路径和无路径的更新、删除和重叠行为。 | [#825](https://github.com/Constantine3/rjaq/issues/825) |
| `jq.recursion` | 明确终止或有限前缀条件，保持词法绑定。 | [#826](https://github.com/Constantine3/rjaq/issues/826) |
| `jq.catch` | 保留成功前缀，区分求值错误和控制转移。 | [#827](https://github.com/Constantine3/rjaq/issues/827) |
| `rjaq.stream` | 跨记录保留结果和首个失败。 | [#822](https://github.com/Constantine3/rjaq/issues/822) |
| `rjaq.planner` | 证明选中快速路径的适用条件与求值等价性。 | [#823](https://github.com/Constantine3/rjaq/issues/823) |
| `rjaq.parallel` | 按序提交，回退后只接续一次。 | [#824](https://github.com/Constantine3/rjaq/issues/824) |

[参考定义](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq)
给出 `empty`、`select` 和 `map` 的派生方式。rjaq 使用直接求值分支和优化调用。
更新操作的值访问顺序可能与收集路径后更新不同。普通求值证明不计入更新、规划优化或多核执行的覆盖率。

## 读取输入前的静态作用域

[第 3.4 节和附录 B](https://arxiv.org/pdf/2403.20132v2)给出
[自由符号](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/wf.md)的定义。
在不含模块且已完成名称解析的片段中，[`check`](../src/validate.rt) 以宿主提供的变量为初始作用域。
[命令行](../src/cli.rt)提供 `$ARGS`、`$ENV` 及 `--arg`、`--argjson`、
`--rawfile`、`--slurpfile` 指定的名称。过滤器的初始上下文包含
[`eval::accepts`](../src/eval/calls.rt) 接受的签名，包括[值、数学和外部格式过滤器](../src/builtins.rt)。
证明以注册表的实际答复为前提。

[`Closed`](../specs/Lib.antt) 分开检查变量和跳转标签。
对恒等、空结果、字面量、变量、跳转、标签、单变量绑定、逗号和管道组成的表达式，
`check` 和 `visit` 成功当且仅当没有自由符号。在 `f as $x | g` 中，
`f` 使用原来的上下文，`g` 使用扩展后的上下文。每次 `visit` 成功返回时都恢复完整的入口栈，
包括原有顺序和重复项。提前出错时不要求恢复。

局部过滤器有单独的[证明](../proofs/Lib.antt)。每条定义的主体能看到自身签名和形参，后续表达式只能看到签名。
`check_call` 同时匹配名称与参数个数，未匹配时才查询注册表。局部匹配成功且实参属于上述片段时，
`visit` 在调用方上下文中检查实参。这些证明不覆盖模块加载、解构语义、运行时查找和递归。

输入 `null` 时，`1 as $x | label $x | $x, break $x, 3` 输出 `1`，
`def f(g): g; def f: 42; f(f)` 输出 `42`。[命令行测试](../tests/flags.py)保持标准输入打开且不写入字节。
`1 as $x | break $x` 和 `def f: .; f(1)` 均以状态码 3 退出，标准输出为空。
把变量当作标签或忽略参数个数都能通过编译，但会违反 `same_symbol` 的 `symbol` 证明义务。
[#836](https://github.com/Constantine3/rjaq/issues/836) 在 10 个函数上增加 17 条子句，其中有 5 个新增辅助函数。规则计分不变。

## 首批生产证明

语义覆盖率为 8/13（61.54%）。[AnTT 模型](../proofs/Semantics.antt)定义有限 JSON 树、绑定栈及有序结果。
数值和字符串采用抽象表示，对象按顺序存储字段并假定键唯一。
两条叶节点规则适用于任意载荷，包括借用的嵌套值。不能据此推断解析、数值精度或 rjaq 二进制扩展的语义已获证明。

[求值器](../src/eval.rt)的首个分支将已解析的 `Expr::Id` 和 `Expr::Empty` 交给 `eval_leaf`。
[证明](../proofs/Lib.antt)用 `Delivers` 解释参考结果流。
对于 `.`，单个成功值对应消费者以完整原始输入进行一次状态转换，涵盖返回信号和最终状态。
对于 `empty`，空流对应成功返回且消费者状态不变。两条规则均忽略词法环境。
证明边界是叶节点函数。原生测试统计实际调用次数、核对输入是否为同一对象并经过外层分派。
消费者合约无法观察的外部副作用仍在证明范围之外。

部分相关操作在不同解释器上有差别。例如，以空值为输入，
`(1,2) + (10,20)` 在 rjaq 与 jaq 上依次产生 `11,21,12,22`，在 jq 上产生 `11,12,21,22`。
对 `[1,2] | .[] |= (.,.)`，rjaq 与 jaq 输出 `[1,1,2,2]`，jq 输出 `[1,2]`。
这些观察结果不能证明对应规则。

## 组合有限结果流

固定输入和词法环境，假设每个操作数产生由值、错误和跳转组成的有限流。
按表 5，`f, g` 先产生 `f` 的结果，再接上 `g` 的结果。两侧共用原始输入，任意一侧都可以为空。
输入为 `2` 时，`. + 1, . + 2` 依次输出 `3` 和 `4`。
执行 `(., error("left")), 99` 时，命令行输出 `2` 后报错，不会到达 `99`。

`Run` 将结果流与消费者的初始状态、返回信号和最终状态关联起来。
中间消费者可以在收到错误后继续，也可以在收到值时停止。
如果消费者遇到错误和跳转就停止，`run-observe` 证明处理完整流与处理截至首个此类信号的前缀等价。
对记录每个结果的消费者，`record-prefix` 给出确切的顺序和最终信号。

`eval` 和 [`product::each`](../src/eval/product.rt) 都调用 `eval_comma`。
证明生成的义务时，假设两次递归访问各自在同一环境下实现对应操作数的语义。
第一次访问结束后的状态是第二次访问的起点。若第一次访问要求停止，则保留信号和状态，跳过第二次访问。
将每个操作数特化为单次访问，就能还原精确的回调合约。

对 `f | g`，把 `f` 的每个成功值替换为 `g` 作用于该值产生的完整结果流，错误和跳转原位传递。
输入为 `2` 时，`(.+1, .+2) | (., . * 10)` 依次输出 `3, 30, 4, 40`。
如果在第一次展开时停止，后续结果也会跳过。

普通管道分支通过 `pipe_step` 将实际值连同右侧过滤器交给回调，或直接传递信号。
证明先将一次分派和任意剩余结果流对应到模型，再还原精确的请求。
`run-pipe` 通过归纳组合这些步骤，前提是左侧流依序满足分派关系、右侧过滤器实现每次展开、消费者按约定处理信号。
`product::each` 会把值和信号都交给回调。`eval` 只把值交给回调，左侧调用直接返回未处理的信号。
`run-pipe-prefix` 证明若消费者遇到错误和跳转就停止，把左侧流截到首个此类信号仍保留同样的可观察结果。

这些证明覆盖组合步骤，前提是递归调用符合各自的流语义。
外围匹配分支由源码检查和原生回归覆盖。[`machine::run`](../src/eval/machine.rt)
中单独处理拼接和管道的分支、`codepoints` 快速路径、规划优化、不终止的过滤器及
消费者状态以外的副作用均不在证明范围内。

## 单变量的查找与绑定

[#837](https://github.com/Constantine3/rjaq/issues/837) 对应的
[表 5 规则](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L61-L72)
采用词法绑定。[模型](../proofs/Semantics.antt)从最新的变量帧开始编号。
输入为 `null` 时，`1 as $x | $x as $y | ((2 as $x | [$x,$y]),$x)` 依次输出 `[2,1]` 和 `1`。
内层同名变量遮蔽外层变量，兄弟分支仍使用原有环境。

[`Env::variable`](../src/eval.rt) 沿父链向 `local_lookup` 提供变量帧。
`nearest` 子句记录每次读取，直到首次匹配或读完。
[`nearest-index`](../proofs/Lib.antt) 证明，无论未读后缀中有哪些帧，即使有另一个同名绑定，
命中的值也与 `lookup` 在已解析栈下标处的结果一致。
`eval` 的 `Expr::Var` 分支与 [`product::each`](../src/eval/product.rt) 的 `atom` 快捷路径都使用这项查找。

对于 `f as $x | g`，两个 `Expr::Bind` 分支都在外层作用域中运行来源。
`bind_step` 的 `scoped` 子句区分原输入和绑定值，原样传递来源发出的信号。
成功时，`bind_in` 为绑定体压入一个 `Pattern::Var` 帧。
`run-bind` 在有限流上把这些步骤组合成 `bindAs`。
在 `eval` 路径上，`run-bind-eval` 允许来源直接返回第一个未处理的信号。
当消费者在错误和跳转处停止时，只需处理截至该信号的前缀。
输入为 `10` 时，`((1,error("E"),2) as $x | . + $x) + 0` 进入笛卡尔积路径。
持续接收的原生消费者依次观察到 `11`、错误和 `12`。CLI 输出 `11` 后以状态码 `5` 退出。
消费者要求停止时，剩余事件不会再执行。

证明假设名称的作用域合法、帧读取忠实反映父链、递归调用实现了各操作数的结果流。
[源码检查](../tests/semantic_coverage_checks.py)核对适配器的接线。
[CLI 回归](../tests/flags.py)与原生测试检查可能共用模型标签的具体载荷。
丢弃命中结果或用绑定值替代原输入的变异都必须能编译，并在各自的子句上失败。
本项新增两份生产函数合约，不改变首批 13 条规则的计分。
导入、宿主变量、单变量以外的模式、过滤器实参、递归执行、折叠与更新另行核验。

## 构造值

[局部证明任务 #846](https://github.com/Constantine3/rjaq/issues/846)对应第 2.2 节、表 5 和附录 A。
[求值器](../src/eval.rt)中的 `constructor` 向消费方传递一个不透明值，并返回消费方的信号。
[模型](../proofs/Semantics.antt)中的 `fresh` 不携带输入位置。
对 `13` 使用 `-ce` 时，`empty` 没有输出，退出码为 4，`null` 输出一个空值，退出码为 1，
而 `[]`、`[empty]` 和 `{}` 分别输出一个容器，退出码为 0。[路径求值器](../src/eval/paths.rt)
接受 `path(.)` 并返回空路径。即便值等于输入，`path([.][0])` 仍会失败。
原生和[命令行测试](../tests/flags.py)检查路径分发和模型中被擦除的实际载荷。

求值 `[f]` 时，`array_collect` 从空缓冲区开始。每次 `array_push` 都追加一个完整的值。
假设回调轨迹有限、有序且满足 `Contributes`，归纳证明将其精确结果关联到 `gather`，包括首个错误或跳转。
枚举顺序由生产方保证。对 `[(1,error("bad"),2)]` 求值时，命令行以 5 退出，不发布数组。
派生的 `map(f)` 有单独的证明。

对 `{("a","b"):(1,2)}`，`fieldProduct` 让四个结果按外层键、内层值的顺序输出。
假设 [`product::each`](../src/eval/product.rt) 依次回调外层键和内层值，`field_pair` 给出下一组键值，
配对后键的错误优先。测试覆盖枚举、提前停止和单字段快捷路径。对 `{("x",7):1}`，
jq 输出第一个对象后以 5 退出。JSON 规则 `obj1` 拒绝非字符串键。rjaq 和 jaq 接受这两个键。
[存储逻辑](../src/json.rt)通过 `object_key` 将非文本键交给映射扩展处理。
给定正确的匹配位置或未命中结果，`write_slot` 原位替换值或追加新条目。
因此 `{z:1,a:2,z:3}` 保留 `z` 首次出现的位置和最后一次写入的值。
查找、映射键相等性和序列化仍在证明范围之外。

另有六个[对照](../tests/semantic_mutations.py)，分别漏发结果、只保留最后一个值、发布半成品数组、
颠倒键值、将大整数键强制转成文本或保留旧值。每个对照都须通过编译，在各自的证明义务处失败。
这些局部证明不改变 13 项规则清单。

## 收集有限数组的结果

给定输入 `[2,1,3]` 和过滤器 `f` 为 `if . == 1 then empty else ., [.] end`，
按 [map 的定义](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L45)，
`map(f) = [.[] | f]`。两者均返回 `[2,[2],3,[3]]`。若将输出的数组再展开一层，
结果会变成 `[2,2,3,3]`，长度和退出状态均不变。

词法查找后，调用进入[内置函数](../src/eval/calls.rt)。对未命中快速路径的数组，
`map_array` 按序遍历切片。证明按序记录每次调用的参数、调用前后的缓冲区和返回状态。
轨迹只用于证明，运行时无需记录。每次成功访问后，循环不变量在轨迹末尾补上这次调用。
首个错误或跳转使轨迹结束，此时不调用输出回调。只有遍历结束才调用一次输出回调并返回其信号，
即使结果为 `[]` 也如此。

假设轨迹中的每次递归调用 `eval` 在同一环境下实现对应的有限结果流，直至首个信号。
[`Contributes`](../specs/Lib.antt) 只约束该次调用。每个成功值触发一次 `map_result`，
其 `Pushed` 条款要求在原缓冲区末尾追加一个完整元素。泛型函数 `map_push` 原样移入该元素。
[`map-denotes`](../proofs/Lib.antt) 为任意 JSON 树组合 `iterate`、`pipe` 与 `gather`。
重放轨迹会保留这一单项结果流。为还原精确的语义结果，证明借助模型的数值和字符串参数，
给不透明的值和错误加上不同标记，语义结果流保留跳转的标签 `k`。
生产路径将这个标签解释为 `Break(k)`。

[逻辑模型](../src/ops.rt) 将所有机器整数映射到 `(3, [])`。
`MapRealizes` 将每次调用的语义输入和缓冲区关联到各自的投影，允许相邻调用的标签相同、闭包状态不变。
已验证的实例用不变的单位状态依次访问 0 和 1，前者没有输出，后者输出两个值。
语义结果为 `[4,5]`。发布轨迹记录了一次数组输出，内含两个整数标签。
仅凭标签无法区分具体整数的顺序，原生和命令行测试会检查这个顺序。
另两个实例先追加 6 再停止，均未发布半成品。在这两个例子中，携带相同数字的错误和跳转投影后状态相同。
在投影前，`map-first-error` 要求结果流只含 `fault (string 17)`，`map-first-jump` 则要求只含 `jump 23`。
在任一例子中只交换构造子、保留数字，证明就会失败。

原生测试和命令行回归核对同名遮蔽、对象遍历和数组上的 `map(.)`。
证明假设回调接线、克隆和最终的 JSON 包装保留模型省略的载荷。名称解析、对象和混合键遍历、
`map_simple`、投影（含数组上的 `map(.)`）、成员查询、选择优化、规划器路径和模型状态以外的副作用
均在证明范围之外。通用数组构造和路径来源由其他规则处理。

## 归约有限结果流

[第 4.4 节和表 5](https://arxiv.org/pdf/2403.20132v2#page=15)以输入本身为初值。
[模型](../proofs/Semantics.antt)中的 `reduceFilter` 也允许显式初始化。
初值表达式和生成器读取相同的原始输入和环境。每一步用当前累加值作为 `.`，把本行绑定到最近的变量槽。
生成器为空时输出初值。更新为空时只丢弃当前分支。一步产生多个后继时，各分支按深度优先顺序处理同一段剩余输入。

[生产路径](../src/eval/fold.rt)从 `Expr::Fold(false, …)` 经 `run` 到 `direct` 的分支回放逻辑。
输入耗尽时 `reduce_turn` 返回最终状态。生成器出错时跳过回调。单个后继值成为新的累加值。
其他情况下，回调完成子树、返回空结果或传递停止信号。
[AnTT](../proofs/Lib.antt)把回调请求和每种返回值对应到有序执行。
`FoldTrace` 独立描述递归调用，不预设 `reduce` 的结果。
`run-fold` 和 `run-reduce` 证明这一对应关系对有限行和有限初值成立。
消费者遇到错误或跳转就停止时，`reduce-prefix` 保留到第一个此类信号为止的前缀。

即使更新没有输出，访问器也会推进游标，消费者的状态则保持不变。
`fold-empty-turn` 用尚未读取的错误检查这一情形。`fold-tail-turn` 中的游标也从 0 前进到 1，
但后缀会在消费者先前的 11 之后追加 12。行值 2、先前的累加值 7 和后继值 9 擦除后表示相同，
证明以各次出现分别对应的值为前提。命令行测试核对实际载荷。

证明假设回放游标准确、模式只绑定一个变量、更新表达式选择和单结果判定正确，且操作数回调符合各自的有限流语义。
不覆盖副作用、`foreach` 和其他调度方式。深度达到 32 或更新不分支时回退到的 `queued`，以及
`advance` 的待处理栈，目前只做回归测试。

输入 `null` 时，[命令行回归](../tests/semantic_replay.py)
`reduce (1,2) as $x (0; if $x==1 then .+$x else ((.+$x,.-$x)|.) end)`
输出 `3` 和 `-1`。保留旧累加值会输出 `2` 和 `-2`。两者都以状态码 0 退出。
[原生测试](../src/eval/fold/tests.rt)检查游标选择和每种分派结果。变异须在 `advance` 处失败。

## 处理第一个错误

普通的 `try f catch g` 按[表 3](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/syntax.md#L151)
引入新标签，在处理器结束后跳过剩余主体。[逐项规则](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/semantics.md#L127-L134)
保留成功值和跳转。[`try-lowering`](../proofs/Semantics.antt) 在处理器之后放置与用户标签无关的私有标记。
去掉标记及其后的部分即得到 `tryCatch`。主体成功但没有输出时不调用处理器。
主体的第一个错误保留已有输出，后续结果由处理器给出。处理器可以没有输出，也可以失败。

[生产分支](../src/eval/product.rt)用 `eval` 求值主体。`try_emit` 记录消费方是否拒绝了成功值，
并原样返回消费方的信号。信号类型是参数，即使两个错误在模型中具有相同的整数标签，也必须保留各自的值。
`catch_step` 将显式错误的原值或诊断消息传给处理器适配函数，泛型函数 `catch_value` 原样移动显式错误的值，
仅对诊断调用 `catch_message`，将完整的消息字节保留在字符串中。
主体的 `Break(k)` 原样返回标签编号，不调用处理器。消费方失败、停止、写出失败和退出信号也原样传递。
处理器经 `each` 求值，可依次交付多个结果或信号。

[`run-catch`](../proofs/Lib.antt) 假定主体和被选中的处理器在同一个环境中实现各自的有限结果流。
它把成功前缀接到这一次处理器调用，并保留消费方的最终状态和信号。
在 `catch-success` 中，消费方接受 1，主体余下的结果流为空，此时 `flag ≡ false`。
处理器一旦执行就会追加输出并失败，证明要求成功结束且最终状态只含 1。将空流方程中的标志取反会使这一实例的证明失败。
泛型证明覆盖显式错误完整载荷传入处理器的最后一步。
具体值模型将部分载荷简化为类型标签。源码检查固定两处适配逻辑，原生和命令行测试还会区分标签相同而内容不同的对象和数组。
观测范围外的副作用、不终止的计算、[词法查找和可选过滤器改写](https://github.com/Constantine3/rjaq/issues/854)不在证明范围内。

执行 `label $out | ((try (1,break $out,2) catch 9),3)` 时，rjaq 和固定的 jaq 只输出 `1`。
固定的 jq 输出 `1,9,3`。若吞掉跳转，则会输出 `1,3`，退出码仍为 0。

## 串行执行与接续

`rjaq.stream` 限于一个有限 JSON 输入源，执行路径为常规的 `records`。
不使用 `--slurp`、`--null-input` 或规划器快捷路径。
每次读取产生一条记录或一个输入诊断。[参考模型](../proofs/Semantics.antt)将每条记录展开为有限的有序结果流，
将读取错误展开为单个错误事件。观察在首错处停止。此前的所有值都要输出，包括出错记录已产生的值。
没有结果的记录不改变上次状态。使用 `-e` 时，初值为 4，最后一个值为 false 或 null 时状态为 1，其余为 0。

[`Program::execute_stream`](../src/main.rt) 将 `Runtime::next_input` 和调用 `Program::apply` 的回调交给
`serial_records`。[循环不变量](../proofs/Invariants.antt)逐次记录成功读取以及对同一个值的求值。
[合约](../specs/Lib.antt)还记录到达文件末尾或出错时的最后一次读取，若求值出错，也记录最后一次求值。
[证明](../proofs/Lib.antt)按调用次序关联输入位置和输出边界。即使共享的 `RefCell` 让闭包的逻辑状态
始终相同，连续调用也可以产生不同观察。给定正确定位的读取器、逐条求值的过滤器及符合其语义的成功写出，
`serial-resume` 组合 `Run Record` 观察，`record-prefix` 还原输出前缀和原始错误。额外读取输入的过滤器不在范围内。

受检查的 `hidden-eof` 实例将两个回调的逻辑状态都固定为单位值。依次读入 `true`、`false` 并到达文件末尾时，
`(., .) | .` 输出 `true true false false`，状态依次为 4、0 和 1。
`hidden-failure` 保留第二次求值出错前发出的值。命令行测试对标准输入与文件核对字节、状态和诊断位置。
`fresh-suffix` 说明如何处理单独启动后缀时的初始状态 4，
以及 `file_exit_status` 合并前后两段状态的规则。

对 `{"v":[6,1]}`、`{"v":4}` 和 `[1,]` 执行 `.v, .v[]`，命令行在求值出错前输出 `[6,1]`、`6`、`1` 和 `4`。
交换后两条输入后只输出前三个值，并在第 2 行字节位置 3 报告输入无效。两次均以状态码 5 退出。
文件和标准输入的回归都逐字节核对输出、诊断上下文和退出状态。

定理针对返回结果的循环，以回调符合约定为前提，不覆盖解析、格式化、外部副作用、未处理的跳转、显式停止和不终止的计算。
[规划器的适用性判断](https://github.com/Constantine3/rjaq/issues/823)以及
[工作线程的提交顺序和交接位置](https://github.com/Constantine3/rjaq/issues/824)仍需单独验证。
读取器已定位到第一条未提交记录是本证明的前提。

## 验证边界

只有通过 AnTT 核验的证明将真实生产路径与整条参考规则对应，且有原生测试、命令行回归以及被目标证明义务拒绝的错误实现，才计入一条。
评审时逐项核对前提和反例。单独建模、合约条款数量、示例通过及部分证明均不计分。
[函数合约清单](https://github.com/Constantine3/rjaq/issues/547)单独统计，分母独立。

```sh
python3 scripts/semantic_coverage.py --check
python3 tests/semantic_coverage_checks.py
python3 tests/semantic_replay.py ./bazel-bin/rjaq
```

`checks` 报告候选值。实际试合结果需与基线和队列中每个成员单独试合的结果比较，主线推送则与第一父提交比较。
变更清单时须审阅双语说明，保留既有编号、规范出处、保证、绑定、反例和覆盖率下限。
新规则需明确范围、参考依据和跟踪任务，再计入分母。

`core` 核对两份 Rattle 裁决、原生测试结果和[真实命令行示例](../tests/semantic_replay.py)。
[反例检查](../tests/semantic_mutations.py)在临时副本中为计入覆盖率的规则编译十种错误实现。
漏发输入和吞掉消费者错误都必须令恒等规则的证明失败，多发结果必须令空流规则的证明失败。
交换分支必须令拼接证明失败。漏传成功值或信号必须分别令管道分派证明失败。
将数组多展开一层必须令 map 回调的追加条款失败。
吞掉跳转必须令错误处理的分派证明失败，命令行还会核对多出的输出。
对输入 `1`、`2`、`3` 执行 `(., .) | .`，重放变异读取第二条记录后对第一条再次求值。
两次执行都输出六行且以状态码 0 退出，逐字节比较能区分 `1 1 2 2 3 3` 和 `1 1 1 1 3 3`。
变异必须在 `serial_records-records-preserved` 上失败。
另设局部对照 `local.prepared/deferred-key-read`，让 [`key_result`](../src/eval/paths.rt)
保存读取错误并延迟报告。这项变异必须在 `dispatch` 上失败，局部证明不增加语义规则计数。
CI 用未通过验证的临时程序运行保留旧累加值、吞掉跳转和重放记录这三种变异，供命令行对照。
编译错误或无关的证明失败会使 CI 失败。反例检查全部通过后才报告最终语义覆盖率。发布验证会重跑这些检查。
[准备环境](development.zh-CN.md#构建)后，可用下列命令在本地执行相同阶段。

```sh
./scripts/ci.sh check
./scripts/ci.sh core
```

## 维护论文初稿

[论文初稿](../paper/paper.zh-CN.md)区分模型结论、已核验的生产规则和实验观察。
新增规则时，在自动生成的区块之外写出规则 ID、前提和尚未覆盖的部分。
新增实验时，固定输入和可执行文件，保留所有相关结果，链接原始数据，并重新审视摘要和结论。
[证据索引](../paper/claims.json)将正文与证明源码、回放用例、负向对照、实验归档和当前有效的稳定版测量关联起来。
这些输入变化后需要重新生成。仅靠离线检查无法证明定理或解读测量结果。

从仓库根目录运行 `python3 scripts/paper.py --write`，逐项对照两份正文、表格、图和[参考文献](../paper/references.bib)。
复核后运行 `python3 scripts/check-readmes.py --refresh paper/paper.md paper/paper.zh-CN.md`。
运行 `./scripts/ci.sh check` 离线核验。只有 `core` 中的两份 Rattle 验证结果、原生测试、CLI 回放和负向对照
都通过后，论文中的规则才算通过验证。

在 Linux x86-64 上运行 `python3 scripts/paper_pdf.py` 生成预览。
[构建脚本](../scripts/paper_pdf.py)将固定的 [Pandoc](https://github.com/jgm/pandoc/releases)、
[Typst](https://github.com/typst/typst/releases) 和 [Noto Serif SC](https://github.com/notofonts/noto-cjk)
文件下载到 `out/paper-tools`。每次使用都会核对 SHA-256 摘要。备好缓存后，可传入 `--offline` 禁止下载。
[排版模板](../scripts/paper.typ)采用 arXiv 风格的单栏预印本版式。
两种语言带编号的 `math` 公式块及行内公式须完全一致。
行内公式前要留空格，便于 GitHub 识别起始符号。逐条核对正文引文与 BibTeX 记录的版本，
检查表题是否在表格上方、图注是否在图形下方。
若分页有变，请逐页复核两版布局，再更新模板中的页数。

检查 `out/paper` 中的两份 PDF。构建脚本以 PDF/A-2u 为目标格式，使用最近一次测量的 UTC 日期
生成可复现的文件元数据。托管的 `core` 会对每份文件构建两次并逐字节比对。
带标签的正式文件见[发布手册](releasing.zh-CN.md)。发布流程不会向 arXiv 投稿。
