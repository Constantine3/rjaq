# 文件和管道上的有序 JSONL 命令对照

[English](comparison.md) | 简体中文 · [测量方法](README.zh-CN.md) · [原始样本](samples.jsonl)

2026-12-31。共 518 个组合，468 个有可执行的命令，345 个通过了全部合法输入检查。

其中 14 个的错误输出完全一致，199 个保留正确前缀并报错，72 个报错时的前缀或诊断行为不同，60 个遇到坏行仍返回成功。

每格按**文件 · 管道**排列。数值为合法输入上预热一次后五次测得的墙钟时间（毫秒）中位数。只对 M 和 P 显示数值。[完整指标](summary.json)保留所有合法输入匹配命令的观测值。

- M 表示坏行前的输出、退出码和诊断均与正式版 CLI 一致。P 表示前缀正确、退出码非零且有错误信息，但退出码或内容不同。
- D 表示运行失败，但前缀不同或标准错误流缺少诊断。S 表示遇到坏行仍正常退出。两者均不纳入错误处理对照。
- 斜杠前的代码表示合法输入检查失败。B 为输出字节不同，E 为额外诊断，X 后跟退出码，U 为结果不稳定，L 为资源超限。短横线表示未找到直接重复字符串或按同级字段筛选的写法。

工具链接指向上游文档。[程序清单](programs.json)记录精确版本和来源。

## 相同参数

| 工具 | 短记录 | 稀疏 | 首条偏重 | 超大行 | 小文件 | 输出突增 | 变长字符串 | 范围与取舍 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [rjaq](https://raw.githubusercontent.com/Constantine3/rjaq/6b93175074145b2d890e7037ca9c07d5dcbbdc05/README.md) | 44.410 M · 44.937 M | 20.562 M · 21.344 M | 45.153 M · 45.729 M | 45.164 M · 47.038 M | 2.635 M · 2.863 M | 5.394 M · 5.134 M | 48.625 M · 48.913 M | 以正式版 CLI 为串行基准。 |
| [jq](https://raw.githubusercontent.com/jqlang/jq/34f7186b86743a083a589741b6cea95293524108/README.md) | 58.780 P · 60.682 P | 58.786 P · 60.069 P | 62.069 P · 63.597 P | 62.533 P · 67.019 P | 3.791 P · 3.773 P | 21.613 P · 20.836 P | 74.794 P · 77.978 P | 对照标量顺序和报错前的输出。 |
| [jaq](https://raw.githubusercontent.com/01mf02/jaq/aba8cad2067e7e854a6fc4f1879bb728150e1a0a/README.md) | 54.584 P · 70.923 P | 65.242 P · 79.751 P | 55.741 P · 74.442 P | 55.560 P · 84.559 P | 3.881 P · 4.050 P | 7.068 P · 6.954 P | 63.178 P · 80.832 P | 用固定的加载器逐项核验。 |
| [gojq](https://raw.githubusercontent.com/itchyny/gojq/d12562d5df5ce08fad7b6389861dd3fd9d50d5db/README.md) | 142.018 P · 141.995 P | 112.473 P · 122.208 P | 146.197 P · 152.062 P | 166.512 P · 145.137 P | 4.220 P · 5.469 P | 7.488 P · 7.146 P | 171.891 P · 173.247 P | 用独立求值器核对文件和管道。 |
| [qj](https://raw.githubusercontent.com/6/qj/67569d66af8cb337b6c33e65060cd0a55385eac2/README.md) | 8.638 P · 16.570 P | 8.856 P · 14.909 P | 8.892 P · 21.722 P | 23.323 P · 19.580 P | 4.630 P · 4.555 P | 6.417 P · 7.674 P | 17.225 P · 29.801 P | 区分自动调度与显式请求。 |
| [sjq](https://raw.githubusercontent.com/simdjson/sjq/107f89c40a0b0439dc61b02fdbe211bd62bdc204/README.md) | S · S | S · S | S · S | S · S | S · S | 11.385 P · 12.442 P | 19.114 P · 24.132 P | 简单路径也要核对错误处理。 |
| [zq](https://raw.githubusercontent.com/Enriquefft/zq/979276c6618148ecebce071527d2daf63f1af2f3/README.md) | 8.714 P · D | 7.181 P · D | 7.570 P · D | 7.271 P · D | 2.742 P · D | 12.058 P · D | 8.162 P · D | 单独核对管道报错前的输出。 |

## 显式请求工作线程

| 工具 | 短记录 | 稀疏 | 首条偏重 | 超大行 | 小文件 | 输出突增 | 变长字符串 | 范围与取舍 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [qj (8)](https://raw.githubusercontent.com/6/qj/67569d66af8cb337b6c33e65060cd0a55385eac2/README.md) | 9.177 P · 17.882 P | 23.545 P · 22.631 P | 9.115 P · 35.735 P | 11.441 P · 21.750 P | 7.964 P · 4.574 P | 23.975 P · 6.387 P | 12.539 P · 32.708 P | 请求八个工作线程，再核对顺序。 |
| [sjq (8)](https://raw.githubusercontent.com/simdjson/sjq/107f89c40a0b0439dc61b02fdbe211bd62bdc204/README.md) | S · S | S · S | S · S | S · S | S · S | 11.100 P · 11.756 P | 23.214 P · 20.275 P | 逐项比较显式请求与默认调用。 |

## 文件名作为参数的原生命令

| 工具 | 短记录 | 稀疏 | 首条偏重 | 超大行 | 小文件 | 输出突增 | 变长字符串 | 范围与取舍 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [qq](https://raw.githubusercontent.com/JFryy/qq/76cb81f8ab5f38f5dd956082369a5abe416d53d5/README.md) | D · D | D · D | X1/D · X1/D | X1/D · X1/D | D · D | D · D | D · D | 扫描器拒绝长行，保留两组失败记录。 |
| [tq](https://raw.githubusercontent.com/commandzero/tq/214b39945989edcfc3b693b21c27bf6c5fd1f366/README.md) | 3719.864 P · 3775.903 P | 2996.889 P · 2878.749 P | 3553.234 P · 3529.563 P | 3977.850 P · 3637.541 P | 4.807 P · 5.156 P | X5/D · X5/D | X5/D · X5/D | 保留数值投影，字符串乘法报错。 |
| [fq](https://raw.githubusercontent.com/wader/fq/6f01e5ba28957801ba6154458c0e89d1eb7e8941/README.md) | S · S | S · S | S · S | S · S | S · S | D · D | D · D | 解码 JSONL 数组，另查错误处理。 |
| [yq](https://raw.githubusercontent.com/mikefarah/yq/c445872bc57a912fb752f753abb620fd249f8f09/README.md) | 531.525 P · 525.609 P | 201.913 P · 197.013 P | 582.186 P · 574.566 P | 552.537 P · 626.187 P | 6.311 P · 6.256 P | 11.573 P · 11.307 P | 721.920 P · 631.258 P | 每行须输出一个紧凑 JSON 标量。 |
| [fx](https://raw.githubusercontent.com/antonmedv/fx/0cd57fae925d65f2f488b227d9c141316859e893/README.md) | 558.827 P · 596.078 P | 349.787 P · 270.558 P | 607.201 P · 543.273 P | 530.170 P · 583.453 P | 6.315 P · 6.567 P | 37.507 P · 37.416 P | 598.886 P · 600.614 P | 逐值序列化以保留引号。 |
| [jello](https://raw.githubusercontent.com/kellyjonbrazil/jello/8af3970366723eb40408ad823edbf2b893e9617e/README.md) | 465.964 P · 416.062 P | 152.459 P · 157.112 P | 422.169 P · 434.532 P | 432.032 P · 435.231 P | 53.549 P · 53.054 P | 55.748 P · 58.347 P | 343.731 P · 346.100 P | 用流式迭代器核对跳过的记录。 |
| [mlr](https://raw.githubusercontent.com/johnkerl/miller/be73dcd88b96976f06c21e2a2cd9c0f74b653bd5/README.md) | 165.410 P · 166.726 P | 176.821 P · 174.812 P | 166.351 P · 165.149 P | 170.934 P · 177.205 P | 19.765 P · 20.717 P | 25.423 P · 26.698 P | 169.311 P · 197.808 P | 核对原生记录表达式保留的 JSON 引号。 |
| [polars](https://raw.githubusercontent.com/pola-rs/polars/08b2814ce6386c0efe0fea512912353f42a8b7b6/README.md) | D · D | D · D | D · D | D · D | B/D · B/D | D · D | D · D | 混合类型列把整数转成了字符串。 |
| [duckdb](https://raw.githubusercontent.com/duckdb/duckdb/8d78114e90a53823803660bf821f6073ac87da8c/README.md) | S · S | S · S | S · S | S · S | S · S | S · S | S · S | 保留 SQL 投影，核查坏行的处理。 |
| [qsv](https://raw.githubusercontent.com/dathere/qsv/00998d00c5793f3cc394c6d06f2ee77624e457a1/README.md) | B/D · X1/D | B/D · X1/D | B/D · X1/D | B/D · X1/D | B/D · X1/D | B/D · X1/D | B/D · X1/D | 排除带 CSV 表头的输出和管道读取错误。 |
| [dsq](https://raw.githubusercontent.com/multiprocessio/dsq/0ff1a1218f57fbd81d9dae48e82cbe3f24572b88/README.md) | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | 输出是对象数组，排除。 |
| [trdsql](https://raw.githubusercontent.com/noborus/trdsql/d02cd91adc553408935605f09217b5ade48f766d/README.md) | D · D | D · D | D · D | D · D | B/D · B/D | D · D | D · D | 保留整数结果，原始文本会丢失引号。 |
| [logq](https://raw.githubusercontent.com/MnO2/logq/c11d15aca9a2c0be70d1106453fc8ded44cc72b1/README.md) | 8.074 P · 6.446 P | 7.716 P · 6.680 P | 8.845 P · 7.028 P | 7.911 P · 7.330 P | B/D · B/D | B/D · B/D | B/D · B/D | 保留有序整数，CSV 会省略字符串引号。 |
| [jsift](https://raw.githubusercontent.com/aikoschurmann/jsift/e931e21c138b8f6a3597f0dea8c41530d797be09/README.md) | S · S | S · S | S · S | S · S | B/S · B/S | – · – | – · – | 核对并发选列，TSV 会省略引号。 |
| [super](https://raw.githubusercontent.com/superdb/super/b57661b49662d9ccc352f0d2940d082e905451ed/README.md) | D · D | D · D | D · D | D · D | D · D | X1/D · X1/D | X1/D · X1/D | 显式传入管道参数。重复字符串的调用报错。 |
| [jg](https://raw.githubusercontent.com/micahkepe/jsongrep/28d55ce89546178b281951aac2cb249762cafc92/README.md) | 23.994 P · 29.786 P | – · – | 24.903 P · 29.228 P | 28.026 P · 29.704 P | 2.372 P · 2.467 P | – · – | – · – | 核对不带标签和颜色的 JSONL 路径输出。 |
| [jdx](https://raw.githubusercontent.com/eladbash/jdx/ebe4c3c880c578069e15245acac5920288fbd5dc/README.md) | B/D · B/D | X1/D · X1/D | B/D · B/D | B/D · B/D | B/D · B/D | – · – | – · – | 路径返回原始对象，条件筛选报错。 |
| [jql](https://raw.githubusercontent.com/yamafaktory/jql/3caa45eda5284864d4639317ccea3273874f03c2/README.md) | D · 34.034 P | X1/D · X1/D | D · 39.795 P | D · 37.223 P | D · 3.719 P | – · – | – · – | 逐行选取字段，条件筛选要求数组。 |
| [jp](https://raw.githubusercontent.com/jmespath/jp/1331b6f3cbdbea8820b89eea5b8d1a92148f6b32/README.md) | B/S · B/S | B/S · B/S | B/S · B/S | B/S · B/S | B/S · B/S | – · – | – · – | 只输出一个 null，无法保留所有记录。 |
| [jj](https://raw.githubusercontent.com/tidwall/jj/edc12d8082f6012a0b3577f3421f18eb42b51a12/README.md) | B/S · B/S | B/S · B/S | B/S · B/S | B/S · B/S | B/S · B/S | – · – | – · – | 外层数组改变了输出格式。 |
| [nu](https://raw.githubusercontent.com/nushell/nushell/9d9b5bd62f818f160df11c0e6cea6482fb7459d0/README.md) | 372.573 P · 382.551 P | 80.270 P · 77.365 P | 373.817 P · 391.494 P | 411.388 P · 403.101 P | 11.413 P · 11.385 P | 608.026 P · 634.633 P | 970.214 P · 947.092 P | 打印每个编码后的值并保留行尾换行。 |
| [jonq](https://github.com/duriantaco/jonq/blob/78f3ff06c48b456d573f589558d34771fd9137f0/README.md#L134-L156) | X1/D · X1/D | D · X1/D | X1/D · X1/D | X1/D · X1/D | B/D · X1/D | – · – | – · – | 分别核对文件分块上限和标准输入解析。 |
| [flatjsonl](https://github.com/vearutop/flatjsonl/blob/af23716c5a658284a90333fb240582717eaacb01/README.md#L333-L336) | E/S · X1/D | – · – | E/S · X1/D | E/S · X1/D | B/S · X1/D | – · – | – · – | 保留进度消息和管道错误。 |
| [jora](https://github.com/discoveryjs/jora-cli/blob/2fa7b502c9bad4b6f08d63299cadd1f7ad6673ee/README.md) | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | B/D · B/D | – · – | – · – | 映射去除了重复值，并省略末尾换行。 |

## 从普通文件重定向输入的原生命令

| 工具 | 短记录 | 稀疏 | 首条偏重 | 超大行 | 小文件 | 输出突增 | 变长字符串 | 范围与取舍 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| [sq](https://raw.githubusercontent.com/neilotoole/sq/33b617f03b86a56ca62fa4171702ea2ac2a13cc0/README.md) | D · D | D · D | D · D | D · D | B/D · B/D | D · D | D · D | 核对文本列对混合类型的转换。 |
| [dasel](https://raw.githubusercontent.com/TomWright/dasel/10a84d04b959afe5121bdbc172b3e50369370ac7/README.md) | B/D · B/D | X1/D · X1/D | B/D · B/D | B/D · B/D | B/D · B/D | – · – | – · – | 额外空行和筛选错误导致校验失败。 |
| [ndjson-cli](https://github.com/mbostock/ndjson-cli/blob/dcff1be298070fc4df88776442ca200768a4b970/README.md) | 178.090 P · 180.380 P | 139.041 P · 132.735 P | 191.087 P · 201.863 P | 183.594 P · 186.795 P | 55.056 P · 58.908 P | 70.978 P · 60.355 P | 219.609 P · 198.091 P | 用 map 提取标量，用 split 输出稀疏结果。 |
| [jsonfilter](https://github.com/jsonlines/jsonfilter/blob/7180dfb6695cb4df7677a807c2fd79724154ce70/readme.md) | S · S | – · – | S · S | S · S | S · S | – · – | – · – | 核对流式按键取值。 |

## 其他已核对的工具

- [jqp](https://github.com/noahgorstein/jqp/blob/79214e6ec436ded2eef3eb6cccc36cc0ad54ae0e/README.md#L48-L66) · [发布页](https://github.com/noahgorstein/jqp/releases/tag/v0.9.0) · 交互式 jq 编辑器。
- [jless](https://github.com/PaulJuliusMartinez/jless/blob/21dd6100edb47145bb9570931bec29697bcd0d9b/README.md#L3-L22) · [发布页](https://github.com/PaulJuliusMartinez/jless/releases/tag/v0.9.0) · 交互式文档浏览器。
- [gron](https://github.com/tomnomnom/gron/blob/badf401da553eb41b7ffde4be6a64809ed0ed846/main.go#L53-L67) · [发布页](https://github.com/tomnomnom/gron/releases/tag/v0.7.1) · 输出路径赋值，还需额外选择和重建。
- [jsonl-cli](https://github.com/Raknaos/jsonl-cli) · [发布页](https://github.com/Raknaos/jsonl-cli/releases) · GitHub 没有正式发布包，源码构建未纳入对照。
- [jlif](https://github.com/jakobwesthoff/jlif/blob/35374d3f864bae23f5c724b6ad94fa5e5601e0ac/README.md) · [发布页](https://github.com/jakobwesthoff/jlif/releases/tag/v1.1.1) · 格式化或筛选整条记录，示例另用 jq 提取字段。
- [jsrmx](https://github.com/VimCommando/jsrmx/blob/e0ef84b201ccba4158a928dbc2dddcce9a1625bc/readme.md) · [发布页](https://github.com/VimCommando/jsrmx/releases/tag/v0.2.0) · 拆分或合并对象及 NDJSON，筛选对象时保留父键。
