# 有序 JSONL 处理工具对照

[English](README.md) · [对照结果](comparison.zh-CN.md) · [程序清单](programs.json) · [命令与主机信息](evidence.json)

2026-12-31，我们为[工作线程调度](https://github.com/Constantine3/rjaq/issues/308)和[短记录交接](https://github.com/Constantine3/rjaq/issues/712)核对了正式发布的工具。这里提供命令行对照。实际工作线程数、交接次数和待提交字节数由候选程序的测试单独测量。这些数据来自一台共享 Linux 主机，不宜用作计时阈值。

## 离线重算

请在本目录使用 Python 3.11 或更高版本。校验程序会逐级向上查找 `scripts/jsonl_first_result.py`，据此确定仓库根目录。使用独立副本时可以传入 `--repo`。以下命令会重新生成输入、核对记录并复现两种语言的结果表，无需运行任何被测程序。

```sh
sha256sum --quiet -c SHA256SUMS
python3 -IBS verify.py
scratch=$(mktemp -d)
python3 -IBS present.py --subset 308 > "$scratch/table.md"
python3 -IBS present.py --subset 308 --zh > "$scratch/table.zh-CN.md"
cmp comparison.md "$scratch/table.md"
cmp comparison.zh-CN.md "$scratch/table.zh-CN.md"
python3 -IBS present.py --subset 712 --json > "$scratch/short.json"
python3 -IBS present.py --metric first_ns > "$scratch/first.md"
```

`308` 视图涵盖全部七个用例。`712` 视图从同一份打乱顺序的记录中选取前四个用例。两种视图都保留文件和管道的结果。可通过 `--metric` 查看 `peak_kib`、`mib_per_s`、`core_equivalents`、`block_in` 或 `block_out`。[summary.json](summary.json) 中的每项结果与 [evidence.json](evidence.json) 中对应命令的编号相同，均从零开始。

## 输入和纳入条件

- [cases.py](cases.py) 复现了内部工作线程测试中的 32,768 条短记录和输出突增用例的文件。短记录、稀疏筛选和变长字符串读取同一份文件，依次使用 `.n`、`select(.ok) | .n` 和 `"x" * .n`。每 32 行中有一行满足筛选条件。
- 首条偏重用例把首行的填充字段加长到 393,216 字节。超大行用例把下标为 16,384 的记录中该字段加长到 524,288 字节，使整条记录超出输入窗口。两个用例都使用 `.n`。
- 小文件依次提取一个字符串、一个整数和一个包含非 ASCII 字符的字符串。输出突增用例依次将字符串重复 2、1,048,576 和 1 次。变长字符串用例使用短记录，每次返回的数据都在单个回复的预算内。
- [三行先导试验](pilot.json)保留了全部 268 次尝试，包括 trdsql、SuperDB 和 jonq 后来调整的 12 组原始参数。随后，[controls.py](controls.py) 用七条非周期记录复核相同命令。首条不满足筛选条件，记录还含有重复值和同名嵌套字段。七个[小样本通过的组合](controls.json)在实际规模下失败。长行超过了 qq 的扫描上限，jonq 报告了分块超限。
- 为补充坏行检查，[初次采样](preflight.json)在完成 468 次筛查、345 次预热和 209 次测量后中止。这些耗时不计入结果。完整测试从[重新筛查](probes.jsonl)开始。[audit.py](audit.py) 重建三行试验、非周期复测和完整合法输入筛查的两个输出流，并核对长度和摘要。
- [invalid.py](invalid.py) 在两行合法输入之间放入一条坏记录。第二行的目标字段之后有一个带尾随逗号的数组。所有[坏行检查](invalid.json)都在新一轮预热前完成。正式版 CLI 只输出首条结果，退出码为 5，并报告第 2 行第 27 字节出错。即使前缀正确，诊断不同也不能说明错误处理完全一致。遇到坏行仍成功退出、丢失正确前缀或缺少诊断时，表中均不显示耗时。

## 如何解读测量值

[commands.py](commands.py) 区分相同参数、显式请求 `--threads 8`、传入文件名的原生命令和重定向普通文件的命令。管道测试从同一份文件读取数据，经真正的管道写入标准输入。最后一组文件测试把普通文件直接重定向到标准输入，不经过管道。父进程写入数据的同时读取两个输出流。全程不修改输出，也不拆分文件。对于合法输入，必须完整送入管道数据，退出码为零，标准错误流为空，标准输出逐字节一致，包括末尾的 LF。

[run.py](run.py) 将采样程序及子进程绑定到八个独立物理核。记录的 CPU 亲和性限定可调度的范围。环境变量限制支持这些设置的线程池，显式请求并不能保证实际调度了相应数量的工作线程。采样程序使用随机种子 308，在每轮之前打乱全部合格组合的顺序。[samples.jsonl](samples.jsonl) 的第零轮用于预热，随后测量五轮。任意一轮不符都会排除该组合。`columns` 数组列出字段名，`job` 指向 `jobs` 中的命令，两个输出流的编号指向 `streams`。所有编号都从零开始。

[meter.py](meter.py) 在每次调用前后核对 GNU time 的实际文件及其 SHA-256。采样程序直接执行同一条解析后的路径。对于运行较久的命令，`observed_timer` 记录通过 procfs 核对运行中文件是否一致的结果。墙钟时间包括启动、按需向管道写入数据、读完输出和等待进程退出。首条结果延迟以读到首个合法 JSON 值末尾的 LF 为准，包含缓冲时间。wait4 返回的 CPU 时间包括计时程序和子进程。CPU 时间除以总耗时可估算使用的核心数。输入吞吐量和 CPU 占用比都先逐次计算，再取中位数。

GNU time 通过 `%M %I %O` 报告峰值 RSS（KiB）和文件系统的输入输出计数。`remaining_bytes` 统计清理前隔离工作目录中普通文件的字节数，排除计时报告。块读写计数还包含其他 I/O，目录最终大小也无法反映运行中已删除的文件。监控程序每隔 50 ms 检查一次直接子进程。每次运行限时 120 秒，RSS 上限为 4 GiB，退出后再次核对峰值。

## 重新测量

运行原始采样程序请使用记录中的 CPython 3.13 环境。离线复核也支持 3.11 和 3.12。这两版解码器将错误定位在右方括号，实测版本则定位在尾随逗号。记录中的 CLI 诊断及其字节偏移仍须完全匹配。

按照[工具调研要求](https://github.com/Constantine3/rjaq/issues/296)，程序清单记录了发布链接、已核对的文档、实际版本、提交和可执行文件摘要。没有 ELF 构建 ID 时保留 null。rjaq 发布产物与上游公布的校验和及安装公式一致。[依赖锁文件](package-lock.json)固定了 npm 命令入口及其依赖。请在本地备齐记录中的二进制文件、加载器依赖库和 Python wheel 包。在软件包文件的私有副本中执行 `npm ci --ignore-scripts`，并在 [paths.example.json](paths.example.json) 的本地副本中填写绝对路径。采样程序会核对运行环境，并通过 libseccomp 禁止创建套接字及向外建立连接。

在本目录运行以下命令，传入本地配置、仓库路径、新建的数据和结果目录、来自不同物理核的八个逻辑 CPU，以及供独立复测使用的一个 CPU。请将新采集的结果与已发布的记录分别保存。

```sh
python3 -IBS run.py "$paths" "$repo" "$data" "$results" "$cpus"
python3 -IBS controls.py "$paths" "$repo" "$results" "$cpu" > "$results/controls.json"
```
