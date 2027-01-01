# rjaq 中基于 AnTT 的 jq 语义验证与有序并行实验

[English](paper.md) | 简体中文

**摘要** jq 过滤器可能没有输出，也可能产生多个值，还可能在给出一段有用的结果后失败。
当解释器通过回调逐个交付结果时，它还必须在回调要求停止的位置停下。
本文以 Rattle 编写的 jq 解释器 rjaq 为例，用关系刻画这一交互过程。
我们用 AnTT 将有限结果流与生产代码中的回调联系起来，并说明为何只核对输出值无法发现错误未被传递的问题。
对于有限输入源，我们给出从第一条未提交记录接续串行执行并保留首错前全部输出所需的条件。
随后，我们研究了 JSON Lines 文件上的有序并行执行。对照实验中，启用工作线程缩短了字段提取的耗时，
却延长了稀疏筛选的耗时。两种负载读取完全相同的字节，首条结果都更晚到达，峰值内存也都上升。

**关键词** jq、AnTT、流语义、有序并行

## 引言

假设消费方每收到一个结果就立即写出。即使后面的记录有错，之前的写入也已经生效。
即使没有任何输出，行为也可能不同。下面两条命令的标准输出都为空。
第一条命令中，`empty` 没有为右侧过滤器提供输入，因此命令成功。第二条命令中，错误穿过
`empty` 继续传播，命令在标准错误流中报告 `"left"`，以状态码 `5` 退出。

```sh
printf '0\n' | rjaq -c 'empty | error("unreachable")'
printf '0\n' | rjaq -c '(7, error("left"), 8) | empty'
```

由此引出两个问题。**Q1**　在什么前提下，回调执行能保留结果顺序、停止信号和停止时的状态？
**Q2**　在合法输入上得到相同的有序输出时，用户请求工作线程会怎样影响完成时间、首条结果延迟和内存用量？

本文研究 Färber 修订的规范 [[1]](https://arxiv.org/pdf/2403.20132v2) 所定义的 jq 子集。
小型参考解释器 ujq 与 jaq 共用解析器，因而与它们得到相同结果只能提供有限的独立证据。
我们的起点是已经完成名称解析的过滤器。本文的证据只涉及 rjaq。
证明在特定求值函数边界及多条记录之间回答 Q1，实验使用归档的开发构建回答 Q2。调度器的等价性仍需单独证明。

### 相关工作

早期的指称语义 [[2]](https://arxiv.org/pdf/2302.10576v1) 在表 3 中单列了 `empty`，修订版将它作为派生过滤器。
本文把它作为一项独立义务，因为 rjaq 为它设置了专门的求值分支，且无输出很容易与输出一个空值混淆。
比较定理清单与语言规范时，必须考虑这种粒度上的差异。

## 从结果流到回调

固定词法环境和输入后，过滤器的语义是一列有限的事件。
事件携带普通值（`emit`）、抛出的值（`fault`）或标签跳转（`jump`）。
[模型](../proofs/Semantics.antt)用栈表示绑定。JSON 对象的字段有序，键互不重复。
数字和字符串采用抽象表示。模型省略了路径来源。式（1）用 `++` 表示拼接，用 `::` 表示在流的开头添加一个事件。
其中 $s$ 和 $t$ 表示流，函数 $g$ 把值映射到流。

```math
\begin{aligned}
\operatorname{identity}(v)&=[\operatorname{emit}(v)], \qquad \operatorname{empty}(v)=[] \\
\operatorname{comma}(s,t)&=s\mathbin{+\!+}t,\qquad \operatorname{pipe}([],g)=[] \\
\operatorname{pipe}(\operatorname{emit}(v)::s,g)&=g(v)\mathbin{+\!+}\operatorname{pipe}(s,g) \\
\operatorname{pipe}(\operatorname{fault}(e)::s,g)&=\operatorname{fault}(e)::\operatorname{pipe}(s,g) \\
\operatorname{pipe}(\operatorname{jump}(\ell)::s,g)&=\operatorname{jump}(\ell)::\operatorname{pipe}(s,g)
\end{aligned}
\tag{1}
```

消费方在每个事件后决定是否继续。关系 $P(h,x,r,k)$ 描述初始状态 $h$、事件 $x$、返回信号 $r$ 和最终状态 $k$ 之间的联系。
式（2）定义了 `Run`，其中存在量词分别约束中间状态 $m$ 和停止原因 $e$。

```math
\begin{aligned}
\operatorname{Run}(P,[],h,r,k)&\iff r=\operatorname{Ok}\land h=k \\
\operatorname{Run}(P,x::s,h,r,k)&\iff (\exists m.\ P(h,x,\operatorname{Ok},m)\land\operatorname{Run}(P,s,m,r,k))\\
&\quad\lor (\exists e.\ P(h,x,\operatorname{Err}(e),k)\land r=\operatorname{Err}(e))
\end{aligned}
\tag{2}
```

### 有前提的精化证明

假设递归访问实现了各操作数的结果流。对逗号表达式，按左侧访问的决定分情况讨论。
若停止，返回结果和状态都已经确定。若成功，右侧访问沿用原始输入，从左侧留下的状态开始。
将两次运行拼起来，就得到了拼接结果流上的一次运行。

对管道，假设左侧按序分发，右侧对每个值实现 $g(v)$，信号原样转发。
对左侧结果流做归纳。遇到普通值时，将展开流上的运行与归纳假设给出的后缀运行组合起来。
若在展开过程中停止，后缀就不再执行。两种信号各自只贡献一个事件。
[衔接证明](../proofs/Lib.antt)中的 `run-pipe` 证明了式（3）的单向蕴含关系。
其中 $D$ 将事件编码后分发给下一个回调。如果收到值，就将右侧过滤器和值一起传递。如果收到信号，就原样传递。

```math
\operatorname{Run}(D,s,h,r,k) \implies \operatorname{Run}(P,\operatorname{pipe}(s,g),h,r,k).
\tag{3}
```

若消费方遇到错误和跳转都停止，`run-observe` 允许把结果流截到第一个此类事件为止，包含该事件。
对记录事件的消费方，`record-prefix` 给出了精确的轨迹。一般的消费方可能收到普通值就停止，也可能遇到错误后继续。

## 求值器中的证明义务

[求值器](../src/eval.rt)让 `jq.identity` 和 `jq.empty` 共用一个叶节点函数。
证明将单元素流对应到原始输入上的一次状态迁移，包括返回信号和最终状态。空流对应成功返回且状态不变。
原生测试核对实际调用次数及输入的对象标识。普通求值和[笛卡尔积求值](../src/eval/product.rt)共用
`jq.comma` 和 `jq.pipe` 的组合函数。后者在管道中既分发值也分发信号，普通求值只分发值，直接返回未处理的信号。

对于有限数组上的 `jq.map`，[函数库的定义](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L45)
将 `map(f)` 展开为 `[.[] | f]`。式（4）给出所得的单项结果流。
`gather` 的第二个参数负责在结果前添加已收集的元素，初值为恒等函数。

```math
\operatorname{map}(f,xs)=\operatorname{gather}(\operatorname{pipe}(\operatorname{iterate}(xs),f),\operatorname{id})::[].
\tag{4}
```

[数组循环](../src/eval/calls.rt)在证明中给出按序调用操作数的轨迹。
假设轨迹中的每次调用实现对应的有限结果流，直至首个信号。
已验证的实例依次访问两个标签相同的整数，闭包状态不变，前者没有输出，后者输出两个值。
标签无法区分具体整数，原生测试与命令行回归核对它们的顺序。
每个值只占一个位置，嵌套数组也如此。遍历结束时只输出一个可能为空的数组，遇到错误或跳转则不输出。
两个实例在投影前核对信号种类，避免投影抹去两者的区别。对象遍历和数组上 `map(.)` 等快速路径在证明范围外。
输入 `[2,1,3]` 时，`map(if . == 1 then empty else ., [.] end)` 得到 `[2,[2],3,[3]]`。
被拒绝的错误实现多展开一层，得到长度相同的 `[2,2,3,3]`。

<!-- paper:proof -->
**具备完整证明绑定的规则占 12/13 (92.31%)。** 每项都需要 `core` 验证，部分绑定不计入分子。

**表 1** 生产规则的证明绑定、回放用例与负向对照。

| 规则 | 函数 | 后置条件 | 用例 | 对照 |
| --- | --- | --- | ---: | ---: |
| `jq.identity` | `eval_leaf` | `identity` | 7 | 2 |
| `jq.empty` | `eval_leaf` | `empty` | 7 | 1 |
| `jq.comma` | `eval_comma` | `comma` | 9 | 1 |
| `jq.pipe` | `pipe_step` | `dispatch` | 11 | 2 |
| `jq.map` | `map_array` | `collection` | 11 | 1 |
| `jq.reduce` | `reduce_turn` | `advance` | 18 | 1 |
| `jq.update` | `edit_slot` | `pathless` | 15 | 1 |
| `jq.recursion` | `restart` | `lexical` | 15 | 1 |
| `jq.catch` | `catch_step` | `dispatch` | 20 | 1 |
| `rjaq.stream` | `serial_records` | `stream` | 8 | 1 |
| `rjaq.planner` | `constant_default` | `independent` | 7 | 2 |
| `rjaq.parallel` | `take_oldest` | `order` | 5 | 1 |
<!-- /paper:proof -->

[主线 CI](https://github.com/Constantine3/rjaq/actions/runs/52970841733) 在
[`ec79a04`](https://github.com/Constantine3/rjaq/commit/ec79a04c5da094a73f9bac88837a9df3d0b0a1a0)
上验证了首批四条规则。[CLI 回放](../tests/semantic_replay.py)检查字节与退出状态。
输入为 `2` 时，`(.+1, .+2) | (., . * 10)` 依次产生 `3, 30, 4, 40`。

原生测试还检查了更细的行为。在笛卡尔积遍历中，消费方可以连续观察到两个错误，再观察到一次跳转。
将标签 `out` 绑定到 `31` 后，下面的轨迹分别展示了持续接收事件的消费方和在 `fault(17)` 处停止的消费方。
后者在恰好三次回调后返回 `Stop(37)`。

```text
(1,error(17),break $out,2) | (.,error(19))
continue   emit(1) fault(19) fault(17) jump(31) emit(2) fault(19)
stop       emit(1) fault(19) fault(17)
```

表 1 中的[负向对照](../tests/semantic_mutations.py)引入了能通过编译的缺陷，例如颠倒分支顺序或吞掉信号。
每项都必须在预期的证明义务上失败。

### 单变量绑定

按 [[1]](https://arxiv.org/pdf/2403.20132v2) 的表 5，`f as $x | g` 在原输入上运行绑定体。
[查找循环](../src/eval.rt)记录读取的变量帧。假设帧按词法顺序提供，
即使更早的帧中有同名变量，[`nearest-index`](../proofs/Lib.antt) 仍能确定首次命中的栈下标。
假设各操作数的运行有限，`run-bind` 为每个成功值扩展环境，并按序转发错误和跳转。
帧适配器和具体载荷的正确性仍是前提，由源码检查与原生测试核对。

在 `[10,20]` 上，[CLI 用例](../tests/flags.py) `(0,1) as $x | [., $x]` 依次输出
`[[10,20],0]` 和 `[[10,20],1]`。改用绑定值作输入后，结果变为 `[0,0]` 和 `[1,1]`。
两次执行的退出码都是 `0`。该变异在 `scoped` 子句上失败。
这项补充核验不改变首批 13 项清单。

### 归约有限结果流

`jq.reduce` 依据 [[1]](https://arxiv.org/pdf/2403.20132v2) 第 4.4 节。
各初值在同一有限生成器上开始执行。[执行轨迹](../proofs/Lib.antt)将本行绑定到新变量，以当前累加值为输入。
对输入行和有序后继流做归纳，证明分支仅在输入耗尽时输出最终状态。
更新为空时丢弃该分支，消费者提前停止时跳过剩余兄弟分支。
[回放分派](../src/eval/fold.rt)假设操作数回调符合约定、只绑定单个变量，且游标和单结果判定正确。
待处理栈和深度受限时的回退不在证明范围内。
在[混合分支用例](../tests/semantic_replay.py)中，错误的累加值将 `3` 和 `-1` 改成 `2` 和 `-2`，
退出状态仍为 0。AnTT 在 `reduce_turn` 处拒绝该变异。

### 可终止的自身调用

对于 `jq.recursion`，将表 5 的不动点限定到已解析的零参数过滤器。
[查找](../src/eval/calls.rt)选择名称和参数个数匹配的最后一个定义，保留父环境和截至该定义的可见前缀。
假设词法环境固定且存在递减度量。剩余调用次数为 `0` 时，主体返回终止结果流。
剩余 `n + 1` 次时，先发出有限的成功前缀，再接上剩余 `n` 次的自身调用所产生的结果流。

每次这样调用时，[栈机](../src/eval/machine.rt)都会恢复原来的主体并清空局部变量。
给定前缀和终止结果流，归纳证明轨迹方程在两个方向都成立。
输入 `2` 时，[回放](../tests/semantic_replay.py)区分定义时的 `1`、旧局部变量 `2` 和调用方的 `3`。
保留旧局部变量的变异可以编译，输出 `2`，但无法通过 `lexical`。适配器和度量递减另有测试。
该定理不覆盖相互递归、回退求值或任意程序的终止性。

### 捕获主体错误

`jq.catch` 将表 5 的逐项语义与表 3 的新标签结合。[模型](../proofs/Semantics.antt)用私有标记表示处理器结束。
在此截断结果流会保留成功前缀并跳过主体的剩余部分。
例如，`try (1,error({"n":7}),2) catch (.n,.n+1)` 输出 `1,7,8`。空主体不会进入处理器。

假设主体和处理器的执行有限，[`catch_step`](../src/eval/product.rt) 将显式错误的原值或诊断消息传给处理器，
泛型适配函数在传入处理器时仍保留显式错误的完整载荷。处理器接续成功前缀。已验证的成功实例仅输出 `1`，不调用处理器。
[证明](../proofs/Lib.antt)将 `try_emit` 中的消费方信号视为不透明值，原样保留下游的失败或停止信号。
将正在向外传递的跳转改为成功可以编译，但会违反 `dispatch`。
执行 `label $out | ((try (1,break $out,2) catch 9),3)` 时，变体在 `1` 后多输出 `3`。

主体交付跳转时，`try_signal` 保留标签和消费方的状态转移。在该回调关系的前提下，
接受跳转 31 后还可以收到值 73。若以跳转 47 拒绝，则只记录 31，向外传递 47。两者都不调用处理器。
绕过回调可以编译，但无法通过对应的 `dispatch` 证明。
执行 `label $o | ((try break $o catch 9) + empty),42` 时会丢失 `42`，还可能写入空文件。
标签查找和可选过滤器仍在结论之外。

### 重复更新

对 `jq.update`，表 7 在当前值上依次应用以逗号连接的更新。
假设数组下标固定且每次访问时都有效，确定性的更新函数给出首个值或空流。
[`edit_slot`](../src/eval/update.rt) 合约将所选元素上的回调关联到替换或删除操作。
归纳证明表明[向量轨迹](../specs/Lib.antt)和[结构模型](../proofs/Semantics.antt)给出相同的最终数组。
右侧选择器会收到上一步的结果。证明将每次回调与各自语义选择的投影相匹配。
在 `edit-erasure` 中，`0` 和 `1` 的类型标签相同，却分别触发删除和替换。
我们另外检查分派及停止信号的传播。

对 `[10,20,30,40]`，`(.[0],.[1]) |= empty` 访问 `10` 和 `30`，返回 `[20,40]`。
[通过编译的变异](../tests/semantic_mutations.py)删掉前一项，返回 `[30,40]`。
两者都以 0 退出且输出长度相同。只有正确的编辑满足 `pathless`。
[回放](../tests/semantic_replay.py)还覆盖逆序、重复删除和重复替换。动态选择器和一般的递归更新仍有待证明。

### 串行执行与接续

`rjaq.stream` 是对规范 [[1]](https://arxiv.org/pdf/2403.20132v2) 第 4 节的精化。
它将流模型用于单个有限 JSON 源，限于 `records` 路径，不使用 `--slurp`、`--null-input` 或快捷路径。
在式（5）中，函数 $M(x)$ 将输入事件 $x$ 展开为相应记录的有限结果流。若遇读取错误 $e$ 则展开为 $[\operatorname{fault}(e)]$。
观察在首个错误处停止。

```math
\begin{aligned}
\operatorname{serial}([])&=[] \\
\operatorname{serial}(x::s)&=M(x)\mathbin{+\!+}\operatorname{serial}(s)
\end{aligned}
\tag{5}
```

[生产循环](../src/main.rt) `serial_records` 调用 `next_input` 和 `apply`。
[合约](../specs/Lib.antt)将每次成功读取与该值的求值配对，直到文件末尾或首次失败。
输入位置和输出边界逐次给定。假设 $M$ 逐条求值且写出成功，`serial-resume` 组合前后两段 `Run Record` 推导。
出错时保留已发出的值，无输出的后缀保留上一次状态。`hidden-eof` 的两个回调始终保持单位状态。
依次读入 `true`、`false` 并到达文件末尾时，`(., .) | .` 输出 `true true false false`，最终状态为 1。

对 `{"v":[6,1]}`、`{"v":4}`、`[1,]` 执行 `.v, .v[]`，命令行在求值出错前输出 `[6,1]`、`6`、`1` 和 `4`。
交换后两条输入后，命令行在第 2 行字节位置 3 报告输入错误，没有输出 `4`。两次退出状态均为 5。

变异实现读取第二条记录后再次对第一条求值，无法通过循环不变量保持义务 `serial_records-records-preserved`。
对 `1`、`2`、`3` 执行 `(., .) | .`，两种实现都输出六行且以状态码 0 退出。
标准输入和普通文件上的逐字节比较都能区分 `1 1 2 2 3 3` 和 `1 1 1 1 3 3`。
[规划判定](https://github.com/Constantine3/rjaq/issues/823)是独立的证明义务。

### 有序提交

[`rjaq.parallel`](https://github.com/Constantine3/rjaq/issues/824)要求每条已完成记录产生零个或一个结果，
输出、编码和状态与串行求值一致。假设记录划分正确、计数不溢出、邮箱按约定传递消息且写出成功。
[协调器](../src/parallel.rt)用 `take_oldest` 移除队首槽位。改为取下一槽位会违反 `order`。
协调器等到队首回复后，`drain` 在提交输出后按序释放记录，也释放无输出的记录。
若回复不完整，后续推测结果全部丢弃。

[每次释放](../src/json/ranges.rt)按相邻结束偏移之差推进保留窗口起点。
给定每条记录的局部划分，`parallel-handoff` 推导出串行接续位置。
工作线程退出后，如需回退，`finish` 将窗口移交一次。
已检查的 `short-handoff` 实例覆盖空后缀，以及串行求值先输出、再由错误 37 终止并屏蔽错误 53 的情况。
[命令行对照](../tests/semantic_replay.py)在背压下观察 `--threads 1` 和 `--threads 2`
分别启动 1 和 3 个活动任务，再比较字节、诊断和状态。

### 带默认值的字段投影

`rjaq.planner` 将式（5）用于单个有限的常规 JSON 对象流。设键为唯一的字符串，左操作数访问一个必需的固定根字段。
[规划器](../src/planner.rt)的 `choose` 证明选中 `Input::Path` 的默认表达式满足投影模式的条件，
右侧是已解析的 `empty` 或标量字面量。`.k // empty` 与 `.k // false` 都符合条件。
[读取器](../src/json.rt)对每个成员给出保留决定。假定扫描和解码正确，`retain_path_key` 恰好选出目标键。
[模型](../proofs/Semantics.antt)独立查找完整对象，`project-default` 证明删去其他成员后命中和默认结果不变。

[证明](../proofs/Lib.antt)中的 `path-refines` 将每次读取与求值对应到投影后的记录，再用式（5）还原整条记录的结果。
假定定位、读取错误相同，逐条求值且写出成功，则保持输出顺序、原始首错、已提交前缀和最后结果状态。
`path-failure` 中两条记录的逻辑标签相同，读错前依次输出 `true`、`false`，最后结果状态为 1。
该结论不含解析、固定路径提取和其他规划分支。

对输入 `{"k":false,"sibling":42}`，`.k // .` 必须读取完整记录。
允许右侧使用恒等过滤器的变异能编译，但无法通过 `independent`。
该变异只输出 `{"k":false}`，两种执行都以状态码 0 退出。丢弃已匹配键的变异无法通过 `selected`。
[命令行回放](../tests/semantic_replay.py)用 `--explain` 核实计划，再逐字节对照强制使用 `records` 的执行。

### 如何解读覆盖率

[清单](../scripts/semantic-rules.json)统计语言规则和精化义务。
恒等、逗号和管道遵循表 5。`empty` 由[函数库](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/ujq/defs.jq#L1)定义。
只有模型定义的规则不计入分子。函数合约另行统计。

[静态检查器](../src/validate.rt)单独验证[附录 B](https://github.com/01mf02/jq-lang-spec/blob/3fb46fd9803f924efae5fb1c37a1853edb2cc861/wf.md)中的条件。
对已完成名称解析的 [`Fragment`](../specs/Lib.antt)，`visit` 接受表达式当且仅当它相对于入口上下文闭合。
在 `$x as $x | $x` 中，来源仍需外层绑定。成功时恢复原栈，提前出错时可能保留扩展。
局部过滤器检查以注册表答复为前提。把变量当作标签或忽略参数个数都会违反 `same_symbol` 的 `symbol` 子句。
静态验证结果不增加规则计分。

[构造子证明](../src/eval.rt)不增加表 1 的规则数。新构造的字面量或空容器触发一次回调，模型不赋予输入路径。
对有限有序的回调轨迹，归纳证明表明 `array_collect` 精化了 `gather`。
错误的收集器让 `[(1,error("bad"),2)]` 成功返回 `[1]`。实际命令行没有输出，以 5 退出。
对 `{("a","b"):(1,2)}`，我们假设先枚举外层键，证明下一组键值，并[回放](../tests/flags.py)全部四个输出。
给定正确的查找结果，[位置更新](../src/json.rt)保留首次出现的位置和最后写入的值。
非字符串映射键扩展了 JSON 模型。六个通过编译的[对照](../tests/semantic_mutations.py)检验这些局部证明义务。

[选择器](../src/builtins.rt)合约区分已知名称未命中和未知名称。
合约覆盖 11 个名称，对 `finites` 和 `normals` 的保证仅涉及部分类型标签。
用空值探测漏掉 `arrays` 或从 `iterables` 中删去映射都会违反证明义务。
这些合约不计入 `select(f)` 规则。

[值为空的叶节点](../src/json.rt)有两个元素，结束事件只有一个。
丢弃显式空值、颠倒宽度或提前完成需要计算值长度的[投影](../src/json/event_plan.rt)都会违反证明义务。
我们在模型隐藏元素前核对它们的顺序，并用测试检查完整路径和载荷。

我们单独检查[分发逻辑](../docs/semantics.zh-CN.md)。整个求值器、栈机、规划器的其他快速路径、不终止的计算、解析、
消费方状态之外的副作用、邮箱同步、调度公平性和完整的更新规则仍有待证明。

在表 7 的 `break` 情形中，[`target_exit`](../src/eval/update.rt) 将目标中的标签名交给词法查找函数。
假设查找得到标识符 `k`，返回值就是 `Err(Break k)`。
改为返回非法路径错误仍可通过编译，但无法满足 AnTT 的 `transfer` 证明义务。
[原生测试](../src/tests.rt)覆盖外围分发逻辑，并检查是否跳过更新函数。这一情形不增加已证明的规则数。

另一项局部合约检查 [`key_result`](../src/eval/paths.rt)。
假设键求值器将读取失败标记为 `Origin::Input`，可证明函数会立即返回错误并保留诊断和可选的位置记录。
其他结果仍留待选取时使用。[变异实现](../tests/semantic_mutations.py)将读取错误存给回调，
而 `empty` 永远不会调用它。这段代码可以编译，但不满足 `dispatch` 证明义务。
对 `[1,]` 使用 `-nce`，变异实现执行 `empty[input],42` 会输出 `42` 并以状态码 0 退出。
修复后的[命令行程序](../tests/flags.py)无输出，退出码为 5。文件保护另有测试。这项合约不增加表 1 的规则数。

组合结果时，[`finish_stream`、`finish_pair` 和 `finish_label`](../src/eval/product.rt)
验证三处局部决策。给定消费方标记，读取错误不会成为可丢弃的结果项。
它可以携带等待配对的停机或跳转信号。匹配的标签恢复原始诊断。
丢弃读取错误能编译，但不满足 `input`。同时消去跳转和读取错误则不满足 `read`。
[`failed_read`](../src/eval.rt) 识别不能推迟到缓存值之后处理的失败。
[测试](../tests/flags.py)检查标记和文件编辑。这项证明不增加完整规则数。

## JSON Lines 上的有序并行

在 2026-12-31 的实验中，我们在同一个开发构建上对比默认串行执行和 `--threads 4`。
在一台共享 Linux 主机上，将被测进程绑定到分属不同物理核心的 4 个逻辑 CPU，把观察进程绑定到另一个核心。
单独的跟踪确认了工作线程的启动。本文纳入所有含 32,768 条记录的普通文件用例。
[完整实验](../docs/benchmarks/jsonl-threads/README.zh-CN.md)还保留了两个微型输入和管道对照。

<!-- paper:workers -->
![工作线程与串行执行的总耗时、首条结果延迟和内存比值](figures/workers.zh-CN.svg)

**图 1** 圆点表示工作线程单次测量值相对串行中位数的比值，菱形为中位数之比。虚线为等值线。

**表 2** 各用例的中位数，从串行到请求工作线程。

| 用例 | 总耗时 (ms) | 首条结果 (ms) | 峰值 RSS (KiB) |
| --- | ---: | ---: | ---: |
| 字段提取 | 52.01 → 35.34 | 2.73 → 3.22 | 2684 → 3204 |
| 稀疏筛选 | 22.57 → 32.40 | 2.75 → 2.96 | 2608 → 3224 |
| 首行偏大 | 50.62 → 38.23 | 2.94 → 3.47 | 2692 → 4056 |
| 中段超长 | 55.29 → 57.86 | 3.32 → 3.47 | 2752 → 3492 |
| 字符串 | 55.05 → 41.01 | 3.35 → 3.77 | 2832 → 3320 |
<!-- /paper:workers -->

图 1 和表 2 中的三项指标都是越低越好。
总耗时包括启动和退出。首条结果计时到第一行完整输出为止。RSS 取常驻内存峰值。

字段提取使用 `.n`。稀疏筛选用 `select(.ok) | .n` 每 32 条保留一条。
字符串用例执行 `"x" * .n`。首行偏大用例加长第一行，中段超长用例将文件中部的一行加长到超出输入窗口。
即使已经启动工作线程，也可能回退到串行执行。

在这组样本中，工作线程让字段提取更早完成，却使稀疏筛选用时更长。两者的首条结果都更晚到达，内存占用也都上升。
输出密度和计算量同时发生变化，因此这组对照无法分离两者各自的成本。

## 外部对照与局限

<!-- paper:stable -->
2026-12-31 的独立稳定版实验让 7 个工具从标准输入读取 40,000 条记录，执行 `.usage.total_tokens`。每个工具测量 100 次。rjaq 的首条结果和完成时间分别为 0.726/0.794 ms 和 57.177/61.525 ms（中位数/第 95 百分位数）。[完整横评](../docs/stable-comparison.zh-CN.md)列出每次运行的记录。这组测量无法估算开发构建的加速比。
<!-- /paper:stable -->

合法输入上的成功很难说明错误处理是否正确。
[同类工具对照](../docs/benchmarks/jsonl-threads/peers/comparison.zh-CN.md)分别检查合法输入的输出是否相同，
以及遇到格式错误的记录后是否保留输出前缀、退出状态和诊断信息。
如果客户端在得知退出状态之前就逐行采取行动，这些差异会直接影响它的行为。

工作线程实验使用一台共享主机和预热过的缓存。每种配置预热一次，再按随机顺序分轮测量 5 次。
全部测量都纳入统计。[原始记录](../docs/benchmarks/jsonl-threads/samples.jsonl)包含输出摘要和退出码。
中位数描述这组样本，无法保证在其他机器上也有同样的加速效果，也无法给出尾延迟上界。

常驻内存峰值无法说明 Linux 能否加载可执行文件。[当前构建](../BUILD.bazel)为泛型表预留 192 MiB。
[启动测试](../tests/agent_cli.py)分别将地址空间和数据段上限设为 256 MiB。
即使通过证明检查，程序仍可能在表空间耗尽时中止。

## 结论

即使标准输出中没有值，回调也可能收到信号。将消费方的状态和停止决定纳入模型后，
我们就能在选定的求值函数边界上验证这种行为。处理多条记录时，若读取器位置正确、求值仅依赖当前记录且写出成功，
就能保留有序前缀和首个错误。对本次测量的 JSON Lines 负载，
提前完成整个任务可能要付出首条结果更晚到达、峰值内存更高的代价。

对于逐条独立求值的有限文件，按序释放不变量将工作线程的偏移量与已提交的精确前缀联系起来。
这一关系解释了回复或输入窗口达到上限时，如何在接续执行中避免丢失或重复记录。
计时实验单独考察这一策略的成本。

## 复现方法

[证据索引](claims.json)列出了证明绑定、可执行文件和样本。
完成[构建准备](../docs/development.zh-CN.md#构建)后，从仓库根目录运行以下命令。
第一条离线核对证据，第二条运行证明和可执行文件检查。两者都不会重新计时。
要复测工作线程，请按[验证与复测步骤](../docs/benchmarks/jsonl-threads/README.zh-CN.md)使用记录的开发构建 `50b51b5`。

```sh
python3 scripts/paper.py --check
./scripts/ci.sh core
```

## 参考文献

<!-- paper:sources -->
1. Michael Färber (2024). *A formal specification of the jq language*. [arXiv:2403.20132v2](https://arxiv.org/pdf/2403.20132v2).
2. Michael Färber (2023). *Denotational Semantics and a Fast Interpreter for jq*. [arXiv:2302.10576v1](https://arxiv.org/pdf/2302.10576v1).
<!-- /paper:sources -->
