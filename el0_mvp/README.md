# el0_mvp：单机 EL0 最小执行与采集通路

> **现状（2026-12-30）与接手时先读什么**
>
> - **已做完**：任务一、二（模板库，封板）；任务三（单机通路，第 2–9 节）；阶段 0 / 1（按支持集合分桶的多机对拍，第 10 节）、
>   阶段 2 / 3（参考模型 `qemu-aarch64`，第 11 节）——这一版是已封板的 **M1** 基线（`cross/`，指纹清单 `machines/cross_frozen.sha256`）；
>   任务四“步骤一”“步骤 1.5”；任务六（M2 阶段 2）的全部子任务 0–6——子任务 0–2 的改动散在第 4、6、7、9–12 节和
>   `s2_boundary/report.md` 第 1–3 节，任务 3–6 在第 13 节和报告第 5 节；**任务七（M2-a：多指令依赖链生成器、序列级检查、Stage 3A）在第 14 节，
>   数字在 `m2_chain/report_3a.md`；**M2-b1（元数据拆表、长跑编排器、三级分流与 48,000 条真机试跑）在第 15 节，
>   完整报告在 `m2_chain_3b/report_3b1.md`；**M2-b2（自动配额、覆盖位图、Tier 2 限流、低盘保护与 5,040,000 条长跑）在第 16 节，
>   完整报告在 `m2_chain_3b/report_3b2.md`。**
> - **最新一轮**是第 16 节 M2-b2：63 整轮、378 批、630,000 条链 × 8 组环境 = 5,040,000 条多指令用例，8 台真机 + QEMU 全部完整执行；
>   完整执行率 100.00%，Tier 1 / Tier 2 / Tier 3 独立链为 210 / 41 / 1（Tier 3 为 1 条新 QEMU 单侧确定性链，8 个用例各 5 遍 DETERMINISTIC，交由用户定性）；
>   无硬熔断、无低盘，A520 一次 DNS 瞬断经 `--repair-batch` + `--resume` 恢复。端到端 292.53 cases/s，墙钟 4 h 47 min。
> - **挂着的**在第 12 节的问题队列。鲲鹏 920 的 `FJCVTZS` 仍按“现行 Arm ARM 与 2017-12 版差异”处理，不写白名单、不称“厂商已确认的 bug”；
>   **M2-b2 新增 1 条 Tier 3**（`r0020_b_ea0a20ce`，`seq_id=62749`，QEMU 9.2.1 单侧少数派，7 台真机一致，不含 FJCVTZS），待用户定性。
> - **下一步**：M2-b2 已完成；P/Q、M3 都还没有任务书，等用户发话。路线规划在桌面的 `M1_12-23遗留问题和下一步计划.md`；任务书在上一级目录。
> - **接手时先读**：本块 → 第 9 节（注意事项与已知局限）→ 第 12 节 → 第 14 节 → 第 15 节 → 第 16 节 → `m2_chain_3b/report_3b2.md` →
>   `m2_chain_3b/report_3b1.md` → 需要单指令阶段 2 的细节再看第 13 节与 `s2_boundary/report.md`。
> - **维护约定**：每次执行完任务，先更新本 README 的现状块、目录树和本次章节，再收尾或提交。
> - 项目现在是 Git 仓库（远端 `origin/main`）；改代码前先看 `git status`，不要重写历史或强推。`cross_campaigns/m2_chain_3a/` 有 212 MB，要提交的话先想好要不要走 LFS；M2-b1 / M2-b2 的默认输出 `cross_campaigns/m2_chain_3b1/`、`cross_campaigns/m2_chain_3b2/` 已由 `.gitignore` 的 `m2_chain_3b*/` 忽略，原始试跑数据不入库，摘要和回放证据在 `m2_chain_3b/`。

对应任务三的第 1–3 步：**硬件能力探测 → 执行器自检 → 单指令全量生成、执行与采集**。

- 输入是封板的 `../template_builder/output/a64_templates_v1.jsonl`，只读；`template_builder/` 里的文件一律不改。
- 单指令用例（`insn_count = 1`）见第 10、11、13 节；多指令依赖链（任务七，`insn_count` 1–16）见第 14、15 节。差分对比有两层：多台真机之间对拍（第 10 节），
  以及与参考模型 `qemu-aarch64` 对拍（第 11 节）。还没有变异引擎（M3）；SVE / SME 的状态只留了扩展位。
- 首次跑通的机器：`zgc-9079`（树莓派 5，Cortex-A76 r4p1，Linux 6.6.51，16KB 页）。

## 1. 目录与各文件职责

```
el0_mvp/
├── README.md                     本文件
├── common/
│   ├── testcase.h                TestCase / TestResult / ResultHeader 的结构、内存记录的结构、地址空间布局常量（C 侧）
│   └── testcase.py               同一组定义的 Python 对照，外加打包 / 解包、SplitMix64、FNV-1a、读文件头与内存记录、回放
├── probe/
│   ├── probe_hw.c                硬件能力探针，只采集不判定：/proc/cpuinfo、getauxval、Feature ID 空间 64 个槽位的原始值、每个核的 MIDR_EL1
│   ├── gen_feat_rules.py         规则表生成器：Arm 机读规范 + Linux 内核文档 → feat_rules.json
│   ├── feat_rules.json           生成出来的声明式规则表（已带在目录里，平时不用重新生成）：isa_features、behavior_traits、hwcap_bits
│   ├── derive_features.py        离线推导：probe.json 的原始读数 + 规则表 → 这台机器的 isa_features 与 behavior_traits
├── data/
│   ├── instruction_semantics_v1.jsonl   指令行为语义 sidecar：每条候选模板一行（真实访存类别、访问字节数、对齐规则、暂存组…），第一行是文件头
│   └── instruction_semantics_v1.md      同一份内容的人读版本（各类取值的含义、计数、判不出字节的模板清单）
├── machines/
│   ├── hardware_profiles.json    各机器的特性档案：真机以 machine_id 为键，QEMU 以 machine_id@CPU 型号 为键（特性由 derive_features.py 推导）
│   ├── hardware_profiles.md      同一份内容的人读版本
│   ├── ssh_targets.txt    *      多机对拍用的连接表：机器代号、登录名@主机、端口、可选的 pin_cpu=<CPU 列表>（不含密钥）
│   └── cross_frozen.sha256 *     冻结基线 cross/ 里 116 个文件的 SHA-256 清单（2026-12-24 记的），用来核对它没被改写
├── runner/
│   ├── runner_el0.c              执行与采集主程序（沙箱、信号处理、自检、批量执行）
│   ├── trampoline.S              汇编跳板：灌入全部寄存器后起跳到代码页
│   └── Makefile
├── gen/
│   ├── gen_single.py             profile 子命令：探针的原始读数 → 离线推导 → 特性档案；gen 子命令：模板 → 单指令用例（暂存队列与访存对齐规则读 sidecar）
│   ├── build_semantics.py *      sidecar 的生成器：模板库 + Arm 机读规范的各指令页 → data/instruction_semantics_v1.jsonl / .md；--check 核对可复现
│   ├── insn_utils.py      *      纯函数（不做任何 I/O）：按位域填寄存器、取骨架、校验一条编码、打包 TestCase 之前的结构化中间表示；
│   │                              多指令序列的 check_seq / build_seq_ir / pack_seq_ir（第 14 节）；给步骤 3 复用
│   ├── decode_gates.py    *      纯函数（不做任何 I/O）：规范解码段里 if … then EndOfDecode(Decode_UNDEF) 条件的解析与求值——按 32 位编码、
│   │                              按特性集判断一条编码是不是未定义的（第 13.5 节）
│   ├── build_skeleton_pool.py *   离线 4 字节骨架池（第 13.2 节）：每条模板的非寄存器位域骨架，boundary / random 两类槽位
│   │                              → s2_boundary/skeleton_pool/；--check 核对可复现
│   ├── env_profiles.py    *      环境画像与配方（第 13.3 节）：按指令类别路由、地址引擎、数据极值、FPCR / NZCV 档位，把骨架实例化成 888 字节 TestCase
│   ├── replay_diffs.py    *      差异回放（第 13.4 节）：把未解释的分歧抽出来，在参与的各台机器上独立跑若干遍，出 replay_report.md / replay.json
│   ├── run_s2_stages.py   *      两阶段单指令边界压测的调度（第 13.6 节）：生成、分发、执行、对拍、回放、删盘；产物在 cross_campaigns/s2_boundary/
│   ├── gen_chain.py       *      多指令依赖链生成器（第 14 节）：零 llvm-mc，4 种模式 × 8 组环境，桶锚点轮询与覆盖率；热路径只读骨架池与 sidecar
│   ├── run_chain_3a.py    *      Stage 3A 的编排（第 14 节）：8 台真机 + QEMU 各跑 1 遍（--mem none）、不带白名单对拍、分歧两分类与回放、吞吐表 → m2_chain/
│   ├── meta_tables.py     *      M2-b1 双表元数据读取（第 15 节）：seqs_meta + 薄 cases_meta 按 seq_id 关联；旧单文件元数据原样返回
│   ├── run_chain_3b.py    *      M2-b1/M2-b2 长跑编排器（第 15、16 节）：7 阶段状态机、自动配额/子批、位图覆盖、Tier 2 限流、低盘保护、里程碑、单机重试与补跑
│   ├── inspect_results.py        用例 + 结果 → summary.md
│   ├── show_case.py       *      把某一条用例翻译成人能读的文本：指令、代码页、执行前、执行后（多指令序列逐步打印并标出锚点）
│   ├── gen_buckets.py     *      动态分桶出包：每条模板看它被哪些成员支持，支持集合相同的合成一个桶，桶名是成员集合的哈希
│   ├── run_buckets.py     *      把桶的用例用 tar over ssh 分发到成员真机执行（按连接表绑核），取回结果
│   ├── diff_results.py    *      多机对拍：任意多台机器的结果逐条比较、按签名分组、标出少数派，白名单解释已知的合法差异
│   └── fault_cases.py     *      23 条硬编码故障用例，用来验证故障采集通路
├── tests/
│   ├── test_whitelist.py  *      白名单与 QEMU 型号防呆的回归测试：不传参数 69 项，加 --qemu-a76-result 70 项；仓库里不放结果文件
│   ├── test_insn_utils.py *      gen/insn_utils.py 的回归测试（46 项）：全库编码回环、约束求值器交叉核对、已有样本的合规性、中间表示与打包、拆位规则、
│   │                              多指令序列（S 组 11 项：必填的 code_base_offset、8 条不变量的反例、由元数据重建、本机 QEMU 真跑）
│   ├── test_gen_chain.py  *      gen/gen_chain.py 的回归测试（12 项；含 2,000 条链的足量生成与本机 QEMU 真跑，GEN_CHAIN_FAST=1 跳过足量那几项）
│   ├── test_chain_3b.py   *      M2-b1/M2-b2 编排器的离线/故障注入测试（98 项）：原 58 项 + 自动配额/位图/瘦身/Tier 2 cap/低盘/里程碑 40 项
│   ├── test_insn_operands.py *    gen/insn_utils.py 的操作数与寻址解析（41 项）
│   ├── test_skeleton_pool.py *    gen/build_skeleton_pool.py 的回归测试（23 项；加 --pool-dir s2_boundary/skeleton_pool 再核对带在目录里的逐字节相同）
│   ├── test_env_profiles.py *     gen/env_profiles.py 的回归测试（34 项）
│   ├── test_replay_selfproof.py * 差异回放的 1-bit 篡改自证（13 项；加 --machines <逗号分隔的真机> 让真机也参与回放）
│   └── test_decode_gates.py *     gen/decode_gates.py 与它在骨架池、调度脚本里的用法（36 项；含 QEMU 浓缩子集按去掉编号的哈希对回 Stage 2A）
├── cross/                 *      多机对拍的第一版结果（2026-12-18 至 12-24），已冻结：新流程不往里写；第 10、11 节的历史表格指的就是它
│   ├── buckets.md                冻结时的桶索引
│   ├── whitelist.jsonl    *      差分白名单：已查明原因的合法差异，一行一条，“治理字段 + 筛选条件 + 两侧的预期结果”（现在五条）；新流程照样用它
│   ├── qemu/              *      参考模型这一侧（见第 11 节）
│   │   ├── runner_el0.static     与真机同一个执行器，在一台目标机上静态编译出来，本机用 qemu-aarch64-static 直接跑
│   │   ├── run_qemu.sh           把一个桶目录下的每个桶在 QEMU 里跑一遍（默认 cross/，--dir 指到别处），结果写进各桶的 results/
│   │   ├── probe_hw.static       同一个探针的静态编译版，run_probe.sh 用
│   │   ├── run_probe.sh          用 QEMU 跑探针，产出某个 -cpu 型号的 probe.<型号>.json 与 .log；加 --profile 并入特性档案
│   │   ├── probe.max.json 等     QEMU 在 -cpu max、-cpu cortex-a76 下的探针输出；同名 .log 记着 -cpu 型号、QEMU 版本、命令行
│   ├── faults/                   23 条故障用例，每台机器都跑
│   └── b01/  b02/ …              支持集合不同的模板各一个桶，b01 是全员公共桶，b05 是只有一台机器支持的模板
│       ├── bucket.json           成员机器、成员特性交集、模板清单、生成参数
│       ├── cases.bin             成员机器共用的同一份用例
│       ├── cases_meta.jsonl  gen_info.json
│       ├── results/<machine_id>.bin       各台成员机器的结果（带文件头）；.log 是目标机上执行器的输出
│       ├── results/<machine_id>_mem.bin   各台成员机器的内存记录（改动过的沙箱字节）
│       ├── results/qemu-aarch64.bin 等    参考模型的结果，同样是 .bin、_mem.bin、.log 三个文件
│       └── diff.md               对拍报告：一致与分歧统计、少数派、逐字段与逐字节的差异、白名单命中
├── cross_campaigns/<名字>/ *     一次对拍的目录（动态分桶，见第 10 节）；现在有 all7_smoke：七台真机加 QEMU（-cpu max）
│   ├── campaign.json             这次分桶的输入：成员（模拟器带 CPU 型号）、绑核配置、种子、模板库 / 特性档案 / sidecar 的哈希、暂存队列
│   ├── buckets.md                桶的索引：桶名、成员、模板数、特性交集、各成员与各桶多出来的特性、暂存队列
│   ├── faults/                   故障用例桶，每个成员都跑
│   └── b_<8 位十六进制>/          支持集合不同的模板各一个桶，桶名是成员集合的 SHA-1 前 8 位；目录里的文件与 cross/ 的桶相同
│       └── …                     bucket.json、cases.bin、cases_meta.jsonl、gen_info.json、results/、diff.md
│           └── results/<machine_id>.log   头两行记绑核情况：pin_cpu（连接表里的配置）、affinity（执行器进程实际允许运行的 CPU）
├── cross_campaigns/s2_boundary/ *  任务六的两阶段压测（第 13.6 节）：每批的大文件跑完就删，留着的都是小文件
│   ├── batch_log.jsonl           每批一行：条数、各机耗时与吞吐、对拍结论、回放结论、生成统计、触发统计、清理结果
│   ├── campaign.json             阶段说明：成员、桶（含可用骨架的模板数）、decode_gates（按解码段条件过滤掉的骨架明细）、骨架池 / sidecar 哈希
│   ├── buckets.md                桶索引：成员、模板数、按解码段条件过滤掉的骨架数
│   ├── state.json                Stage 2B 的断点与预算：已用时间、累计条数、Phase 1 进度、Phase 2 的游标、停下来的原因
│   ├── qemu_subset/              QEMU 异步浓缩子集的报告：qemu_subset_report.md、qemu_subset.json
│   ├── b_<8 位十六进制>/          各桶目录：diff_2a-*.md / .json、diff_2b-*.md / .json、s2a_sigs.json（Stage 2A 各机结果签名，给 QEMU 浓缩子集比）
│   ├── diffs/<批次>/             未解释分歧的回放现场：mini_cases.bin、results/、replay_report.md、replay.json（没有未解释分歧时没有这个目录）；
│   │                                    2b-p2-r03-b_d1f70ac4/ 下另有 replay_with_qemu/、fjcvtzs_probe/（FJCVTZS 分歧的 QEMU 结果、13 种输入的定向实验）
│   └── superseded_run1_2026-12-25T03/   第一轮（熔断的那一轮）留下的小文件：批次日志、对拍报告、熔断那批的回放报告、QEMU 浓缩子集报告
├── cross_campaigns/m2_chain_3a/ *  任务七的 Stage 3A 用例（第 14 节）：6 个桶、2,000 条链 × 8 组环境 = 16,000 条多指令用例，连同 8 台真机 + QEMU 的结果（212 MB）
│   └── b_<8 位十六进制>/          桶目录：bucket.json（成员、模式配额、独占 / 公共池大小）、cases.bin、cases_meta.jsonl（任务书 4.2 的字段 + 兼容键 + steps[]）、
│       ├── results/<machine_id>.bin / .log / .run.json   结果、执行器输出、运行情况（用时、吞吐、内核）
│       └── diff_3a.md / diff_3a.json                     不带白名单的对拍报告与逐条 JSON
├── cross_campaigns/m2_chain_3b1/    M2-b1 默认试跑输出（第 15 节；已由 `.gitignore` 的 `m2_chain_3b*/` 忽略）
│   ├── state.json                  当前状态：7 阶段批次、桶序号/锚点/STLF、QEMU 尝试、Tier 3 全局计数、重试与清理状态；原子写
│   ├── batch_log.jsonl             12 批各 1 行：阶段耗时、吞吐、元数据/结果字节、Tier 1/2/3、新模板与模板对、回放结论
│   ├── coverage_state.json         唯一模板、唯一相邻模板对、模式计数、STLF 重叠/基址模式
│   ├── events.jsonl                计划/生成/真机/QEMU/背压/熔断/清理事件（本次实跑无 BACKPRESSURE 事件）
│   ├── batches/<batch_id>/         临时批次工作区：生成与真机取回期间存在，进入 CLEANED 后删除；跑完后为空
│   ├── diffs/<batch_id>/           Tier 2 抽样 / Tier 3 全量的存档子集：mini_cases.bin、mini_seqs_meta.jsonl、mini_cases_meta.jsonl、diff.json、replay_report.md
│   └── round*.log / *.start / *.end / *.rc   三次实弹调用的运行日志与边界时间
├── cross_campaigns/m2_chain_3b2/    M2-b2 正式长跑输出（第 16 节；已由 `.gitignore` 的 `m2_chain_3b*/` 忽略）
│   ├── state.json                  63 轮 378 批最终瘦身状态；CLEANED 批次删锚点/标记 compacted；916,011 B（<1 MB）
│   ├── batch_log.jsonl             378 批：阶段耗时、吞吐、Tier 1/2/3、Tier 2 回放、新模板/模板对、模式计数
│   ├── coverage_uids.json          1,088 个活跃模板 UID 字典序清单（47,735 B，只写一次）
│   ├── coverage_pairs.bin          M×M 相邻模板对位图（147,968 B = ceil(1088²/8)）
│   ├── coverage_state.json         轻量覆盖状态（13,169 B）：unique 计数、template_hit_counts、applied_batches、模式/STLF
│   ├── progress_milestones.jsonl   每 5 轮 + 最终 Round 62 的 13 行里程碑
│   ├── tier2_ledger.jsonl          41 条 Tier 2 独立链台账，20 条 replayed=true
│   ├── events.jsonl                计划/生成/真机/QEMU/磁盘检查/重试/repair 历史/低盘/熔断/Tier 2 cap 事件
│   ├── batches/<batch_id>/         运行期临时批次工作区；进入 CLEANED 后删除，最终为空
│   └── diffs/<batch_id>/           21 个回放现场（20 条 Tier 2 + 1 条 Tier 3）的 mini 输入、结果、diff、replay_report.md/json
├── m2_chain/             *      任务七的报告与汇总（第 14 节）
│   ├── report_3a.md      *      任务七的报告：任务 0、生成器、吞吐、分歧台账、收尾、偏离与决定
│   ├── gen_stats.json           生成统计：分桶配额、覆盖率、锚点使用、依赖密度、各类计数器
│   ├── run_3a.json / .md        Stage 3A 的汇总：逐桶逐机的用时 / 吞吐 / 完整率 / 一致与分歧 / 分类 / 回放结论（gen/run_chain_3a.py 写的）
│   ├── run_3a_exec_pass.log     真机执行那一轮的屏幕输出
│   ├── empty_whitelist.jsonl    空文件：3A 对拍用的“白名单”（不带白名单 = 指向它）
│   └── replay_3a_kp920/<桶>/    (a) 类（鲲鹏 FJCVTZS 级联）分歧的回放现场：mini_cases.bin、results/、replay_report.md、replay.json；(b) 类为 0，没有 replay_3a/
├── m2_chain_3b/          *      M2-b1 / M2-b2 的报告与小体积证据（第 15、16 节）
│   ├── report_3b1.md            任务七 M2-b1 的完整报告：7 项交付、代码/测试、体积、48k 总表、吞吐、QEMU 基准、三级台账、收尾
│   ├── report_3b2.md            任务七 M2-b2 的完整报告：4 项加固、自动配额、5.04M 总表、覆盖曲线、Tier 1/2/3 台账与 Tier 3 详证、收尾
│   ├── qemu_tcg_benchmark_3b1.json   40,000 条 QEMU TCG 基准原始 JSON
│   ├── round1_dryrun_verify.json     离线连续两轮对 Round 1 六个 cases.bin 的哈希核对
│   ├── empty_whitelist.jsonl         0 字节：M2-b1 对拍不带旧白名单
│   ├── evidence/                  final_state / final_batch_log / coverage_state / 事件与运行日志 / Tier 2 回放子集（小体积留档）
│   └── evidence_3b2/              M2-b2 小体积证据：final state/batch_log/coverage_uids/pairs/state/milestones/ledger/events + 全部 diffs/（8.0 MB）
├── s2_boundary/
│   ├── report.md          *      阶段 2 的汇报（任务六第 8 节要求的各项数字：骨架池摘要、回放自证、Stage 2A / 2B 实验总表）
│   ├── whitelist_proposals.jsonl          白名单提案（调度脚本发现它存在且非空时，对拍把它当追加白名单用）；现在没有这个文件
│   ├── whitelist_proposals.jsonl.parked   停用的草案：鲲鹏 920 的 FJCVTZS Z 标志在现行规范下不符、2017-12 版规范下一致——用户 2026-12-25 定不进白名单，保留为待核实差异（12.2）
│   └── skeleton_pool/     *      离线骨架池（第 13.2 节）
│       ├── skeletons.jsonl        每条骨架一行：uid、word（32 位十六进制）、slot_type（boundary / random）、idx、asm、access_bytes、shape
│       └── manifest.json          规则、各桶模板数、三类分布、拒绝数、decode_gates（哪些骨架在哪些成员上未定义）、每条模板的明细
└── runs/<machine_id>/
    ├── cases.bin                 用例序列，每条 888 字节
    ├── cases_meta.jsonl          每条用例一行的说明：模板、编码、反汇编、用到的寄存器初值
    ├── results.bin               结果序列：128 字节的文件头 + 每条 832 字节的记录
    ├── results_mem.bin    *      内存记录：每条用例改动过的沙箱字节（执行器第 2 版起才有）
    ├── summary.md                汇总报告
    ├── probe.json         *      探针的原始输出（新版探针，schema_version 2）
    ├── probe.v1.json      *      旧版探针（2026-12-24 之前）的输出，留档；新版工具不认它
    ├── gen_info.json      *      生成阶段的参数与统计（随机种子、模板库哈希、重抽次数）
    ├── selftest.txt       *      执行器自检的输出
    ├── run.log            *      批量执行时执行器的标准输出
    ├── target_bin/        *      目标机上编译出的 probe_hw、runner_el0 原件，从目标机取回留档（aarch64 可执行文件，本机不能运行）
    ├── faults/            *      故障用例的 cases.bin / results.bin / results_mem.bin / summary.md
    ├── trial/             *      进桶之前的试跑结果与临时对拍报告（cortex-a720-9247 见 7.4，cortex-a520-9247 见 7.5）
    ├── mte_probe/         *      只有 cortex-a520-9247：MTE 标签指令的执行探查（板上两种核与 QEMU -cpu max 各跑一遍），见 12.2
    └── before_fix/        *      只有 cortex-a720-9247：生成器补对齐规则、挂起 PAuth 之前的那一版全量结果，留证用（见 7.4）
```

带 `*` 的是任务书列出的文件之外加的，目的都是把各阶段的原始输出留档，或者补上正式用例集覆盖不到的通路。
旧版探针用的 `probe/feat_rules.h`、`probe/read_ids.c` 已在 2026-12-25 退役删除（全仓库没有程序再引用它们）。

## 2. 地址空间布局与二进制结构

### 地址空间（固定地址）

| 地址 | 大小 | 权限 | 用途 |
|---|---|---|---|
| `0x10000000` 之前一页 | 1 个系统页 | 无（PROT_NONE） | 护栏页：越过沙箱起点即出错 |
| `0x10000000` | 64KB | 读写 | 沙箱：每条用例执行前由 `mem_seed` 重新填充 |
| `0x10010000` 之后一页 | 1 个系统页 | 无（PROT_NONE） | 护栏页：越过沙箱末尾即出错 |
| `0x20000000` | 4KB（映射大小按系统页向上取整） | 可执行，写入时临时切成可写 | 代码页 |

页大小不写死：执行器运行时用 `sysconf(_SC_PAGESIZE)` 取。树莓派 5 的内核是 16KB 页，按 4KB 写死会映射不到
要求的地址。两个地址都按 64KB 对齐，所以 4KB / 16KB / 64KB 页的内核都能用。

### 代码页内部

```
0x000  ldr x16, 页尾字面量    ┐ 2 条 PC 相对加载：把跳板借用过的 X16、X30 还原成用例给定的值
0x004  ldr x30, 页尾字面量    ┘
0x008  测试指令 code[0] … code[insn_count-1]（M1 生成的用例只有 1 条）
       brk #0                     紧跟在最后一条测试指令之后，执行完就撞上它，产生 SIGTRAP；pc_offset == insn_count * 4
0xFF0  字面量：X16 的初始值
0xFF8  字面量：X30 的初始值
```

### struct TestCase（888 字节，小端）

| 偏移 | 字段 | 说明 |
|---:|---|---|
| 0 | magic `"TCA6"`、version = 1、flags = 0 | flags 预留给 SVE / 内存补丁 |
| 12 | case_id、insn_count、sve_vl_bytes | M1 生成的用例 insn_count 都是 1；执行器支持 1–16 条（自检用例 5 是 3 条，7、8 是 4 条），sve_vl_bytes 为 0 |
| 24 | init_fpcr、init_fpsr、init_nzcv、pad0 | NZCV 只用 [31:28]；FPCR 统一取 `INIT_FPCR` |
| 40 | init_x[31] | X0–X30。31 号不占位置：读作零寄存器，写入被丢弃；SP 单独给 |
| 288 | init_sp | |
| 296 | init_v[32][2] | V0–V31，[0] 低 64 位、[1] 高 64 位 |
| 808 | mem_seed | SplitMix64 把它展开成 64KB 沙箱的初始镜像 |
| 816 | code[17]、pad1 | 测试指令；`code[insn_count]` 固定是 `brk #0`（`0xD4200000`） |

### struct TestResult（832 字节）

| 偏移 | 字段 | 说明 |
|---:|---|---|
| 0 | magic `"TRA6"`、version、case_id | |
| 12 | signo、si_code、pc_offset、fault_addr | 结束这条用例的信号。pc_offset 是出信号时 PC 相对测试指令起点的偏移；不在测试指令区内时为 `0xFFFFFFFF` |
| 32 | out_fpcr、out_fpsr、out_nzcv、pad0 | 全部从信号现场（`ucontext_t`）里读，不含执行器自己的痕迹 |
| 48 | out_x[31]、out_sp | |
| 304 | out_v[32][2] | |
| 816 | out_mem_hash、mem_changed_bytes、pad1 | 整块 64KB 沙箱的 FNV-1a 64；相对初始镜像改动了的字节数 |

- **初始内存**：`mem_seed` 经 SplitMix64 依次产生 8192 个 64 位字，按小端排成 64KB。
- **内存哈希**：整块沙箱逐字节的 FNV-1a 64。
- **`INIT_FPCR = 0x02000000`**：DN（Default NaN，第 25 位）= 1，FZ = 0，舍入到最近偶数，不启用任何浮点异常陷阱。
  位域位置取自规范 `Registers.json` 的 FPCR。
- C 与 Python 两侧各自断言了结构体大小，并且 `runner_el0 --selftest` 与 `python3 -I common/testcase.py`
  会打印同样三个参考值（SplitMix64 前两个字、64KB 镜像的 FNV-1a），两边必须相同。

### 结果文件头 struct ResultHeader（128 字节）与内存记录

结果文件（`runs/<machine_id>/results.bin`、`cross/<桶>/results/<machine_id>.bin`）= 1 个文件头 + N 条 `struct TestResult`。
魔数是 `"TRH6"`，与记录的 `"TRA6"` 不同，所以读取工具按前 4 个字节就能分辨。执行器第 2 版起才写文件头；
第 1 版写的结果文件（2026-12-18 及更早）没有文件头，读取工具两种都认。

| 偏移 | 字段 | 说明 |
|---:|---|---|
| 0 | magic `"TRH6"`、version、header_size、record_size | 1、128、832 |
| 16 | case_count、mem_mode、flags、pad0 | 用例条数；内存记录模式（0 = none，1 = sparse，2 = full）；flags 第 0 位 = 有内存记录被截断 |
| 32 | cases_fnv1a64、started_unix | 输入 `cases.bin` 全文的 FNV-1a 64；开始执行的时间（秒） |
| 48 | machine_id[32]、kernel[32]、runner_version[8] | `--machine` 给的机器代号；`uname()` 的内核版本；执行器版本 |
| 124 | page_size、reserved[4] | 系统页大小 |

对拍和汇总工具拿文件头核对三件事：机器代号与文件名（或命令行）一致、用例集哈希与本目录 `cases.bin` 一致、条数一致，
任何一件不对就直接退出，不会拿两份不相干的结果去比。

**内存记录**。执行后沙箱里改动过的字节不进 `struct TestResult`（记录仍是 832 字节），按用例顺序写到伴随文件里：
结果文件名去掉 `.bin` 加 `_mem.bin`（`results.bin` → `results_mem.bin`，`zgc-9079.bin` → `zgc-9079_mem.bin`）。
每条用例一条记录：16 字节的头（case_id、块数、数据字节数、flags），后跟若干块，每块是 8 字节（沙箱内偏移、长度）加数据。

- 两块改动之间隔着的未改动字节不超过 8 个时并成一块，省掉块头。
- 没改内存的用例只占 16 字节；单条指令最多写 64 字节。实测一份 2101 条的结果，`results.bin` 1.7 MB，`results_mem.bin` 40 KB。
- 一条用例最多 64 块、8192 字节，超了只存前一部分、置截断标志，执行器在输出里计数（现在的用例碰不到）。
- 初始镜像可以由 `mem_seed` 重建，所以回放 = 初始镜像 + 改动块，就是执行后的沙箱（`testcase.replay_image`）。

执行器的 `--mem` 有三档：`sparse`（默认，只写改动块）、`none`（不写内存记录，留给大规模长跑）、
`full`（在 sparse 之外再写 `<结果名>_full.bin`，每条用例执行后的完整 64KB 沙箱，调试用）。

## 3. 一条用例的执行过程

```
主循环                            跳板 trampoline.S                  代码页
sigsetjmp 保存返回点
沙箱重新填充；写代码页；刷 I-Cache
调用跳板 ────────────────────────► 保存执行器自己的 FPCR/FPSR/NZCV
                                   灌入 FPCR/FPSR/NZCV、V0–V31、SP、X0–X30 ──► 序言：从字面量还原 X16、X30
                                                                          测试指令
                                                                          brk #0 ──► SIGTRAP
◄──────────────────────────────── 信号处理函数在独立的信号栈上运行，从 ucontext_t 读走全部寄存器，
                                   siglongjmp 回到主循环
恢复执行器自己的 FP 状态；算沙箱哈希与改动字节数；写下一条结果
```

- **信号**：SIGTRAP / SIGILL / SIGSEGV / SIGBUS / SIGFPE 共用一个处理函数，都回到主循环，进程不会退出。
  `sigsetjmp(…, 1)` 保存了信号屏蔽字，跳回时恢复，否则 SIGILL 等会一直被屏蔽。
- **信号栈**：64KB 的 `sigaltstack`。测试指令执行时 SP 指向沙箱内部，没有独立信号栈的话内核会把信号现场压进沙箱。
- **现场**：X 寄存器、SP、PC、PSTATE 在 `uc_mcontext` 里；V0–V31、FPSR、FPCR 在其后的 FPSIMD 记录里
  （magic `0x46508001`，取自 Linux `arch/arm64/include/uapi/asm/sigcontext.h`）。
- **W^X**：代码页在“可写”与“可执行”之间切换；写完机器码后调 `__builtin___clear_cache`。

## 4. 编译与运行

在**目标机**（AArch64 Linux，只需要 gcc / binutils / make）：

```bash
cd el0_mvp
mkdir -p runs/<机器代号>
(cd probe && gcc -O2 -Wall -Wextra -o probe_hw probe_hw.c)
./probe/probe_hw --machine-id <机器代号> > runs/<机器代号>/probe.json     # --text 只打印人读的汇总
(cd runner && make)
./runner/runner_el0 --selftest                                          # 8 条硬编码用例，全过才返回 0
./runner/runner_el0 --in runs/<机器代号>/cases.bin --out runs/<机器代号>/results.bin --machine <机器代号>
                                                                        # 结果写进 results.bin（带文件头），改动过的内存字节写进 results_mem.bin
                                                                        # --machine 必填，写进文件头；--mem none|sparse|full 见第 2 节，默认 sparse
```

在**生成机**（Python 3，不依赖第三方包；`gen` 另外要用到 `llvm-mc`）：

```bash
cd el0_mvp
T=../template_builder/output/a64_templates_v1.jsonl
python3 -I common/testcase.py                                           # 打印三个参考值，应与自检输出相同
python3 -I gen/gen_single.py profile --machine <机器代号> --probe runs/<机器代号>/probe.json --templates $T
python3 -I probe/derive_features.py --probe runs/<机器代号>/probe.json --text   # 单看这台机器的推导结果：支持哪些、行为特性、依据
python3 -I gen/gen_single.py gen       --machine <机器代号> --templates $T
python3 -I gen/inspect_results.py --run runs/<机器代号>
python3 -I gen/show_case.py --run runs/<机器代号> --case 11                  # 看某一条用例；--list 列清单，--sample 3 随机抽 3 条
python3 -I gen/build_semantics.py --check                                 # 核对指令行为语义 sidecar 能从模板库与规范原样重新生成
python3 -I tests/test_whitelist.py                                        # 69 项；加 --qemu-a76-result <文件> 是 70 项（文件怎么来见脚本开头的说明）
python3 -I tests/test_insn_utils.py                                       # 35 项
```

`cases.bin` / `results.bin` 是给定长记录的执行器读的，直接打开只有字节。人看用例内容有三个入口：
`cases_meta.jsonl`（每条一行：指令、模板、位域、操作数初值）、`show_case.py`（把同一条用例的三份文件合起来，
按指令、代码页、执行前、执行后打印，还能按助记符、模板、结束方式筛选）、`summary.md`（整体统计加 5 条样例）。

Python 脚本都用 `-I`（隔离模式）运行：它们读的是下载来的数据文件，不该从当前目录导入任何东西。
`cases.bin` 生成在生成机上，要拷到目标机去执行；`results.bin` 再拷回来汇总。

## 5. 一键复现

生成机通过 ssh / rsync 驱动目标机，把上面几步串起来。目标机的 ssh 登录方式要先配好（密钥认证）。
首次运行前把 `TARGET`、`PORT`、`ID` 换成实际的值；整段放在子 shell 里，任何一步失败就停：

```bash
(
set -e
cd /home/asus/桌面/毕设——ARM模糊测试/el0_mvp
TARGET=cyl@cpufuzz.ddns.net; PORT=9079; ID=zgc-9079; T=../template_builder/output/a64_templates_v1.jsonl   # 换机器时只改这三个值
SSH="ssh -p $PORT -o BatchMode=yes"                    # ssh 与 rsync 共用；主机名在用到的地方单独写
PIN=                                                   # 大小核异构的机器在这里绑核，让探测、自检、执行都落在同一种核上（cortex-a720-9247 填 "taskset -c 0,5-11"，见 7.4）；普通机器留空
sync() { rsync -az --delete --exclude=probe_hw --exclude=runner_el0 --exclude=target_bin --exclude='*.o' -e "$SSH" ./ "$TARGET:el0_mvp/"; }
mkdir -p runs/$ID
sync                                                                                    # ① 源码同步到目标机（编译产物不同步）
$SSH $TARGET "cd el0_mvp && mkdir -p runs/$ID &&
  (cd probe && gcc -O2 -Wall -Wextra -o probe_hw probe_hw.c) &&
  $PIN ./probe/probe_hw --machine-id $ID > runs/$ID/probe.json &&
  (cd runner && make) && $PIN ./runner/runner_el0 --selftest > runs/$ID/selftest.txt"           # ② 探测、编译、自检
scp -P $PORT -o BatchMode=yes -q $TARGET:el0_mvp/runs/$ID/probe.json $TARGET:el0_mvp/runs/$ID/selftest.txt runs/$ID/   # ③ 探针、自检结果取回（不取回的话，第 ⑤ 步的 rsync --delete 会把目标机上的 selftest.txt 删掉）
python3 -I gen/gen_single.py profile --machine $ID --probe runs/$ID/probe.json --templates $T
python3 -I gen/gen_single.py gen       --machine $ID --templates $T                       # ④ 特性文档、生成用例
python3 -I gen/fault_cases.py          --machine $ID
sync                                                                                    # ⑤ 用例同步到目标机
$SSH $TARGET "cd el0_mvp &&
  $PIN ./runner/runner_el0 --in runs/$ID/cases.bin --out runs/$ID/results.bin --machine $ID > runs/$ID/run.log && cat runs/$ID/run.log &&
  $PIN ./runner/runner_el0 --in runs/$ID/faults/cases.bin --out runs/$ID/faults/results.bin --machine $ID > runs/$ID/faults/run.log"   # ⑥ 执行（默认 --mem sparse，同时写 results_mem.bin）
rsync -az -e "$SSH" $TARGET:el0_mvp/runs/$ID/ runs/$ID/                                  # ⑦ 结果取回
python3 -I gen/inspect_results.py --run runs/$ID
python3 -I gen/inspect_results.py --run runs/$ID/faults                                   # ⑧ 汇总
echo 完成：runs/$ID/summary.md
)
```

同一个随机种子（默认 20261211）与同一个版本的 llvm-mc 会生成逐字节相同的 `cases.bin`；
同一台目标机上两次执行的结果记录也逐字节相同（zgc-9079 上实测过；文件头里的开始时间每次不同，不算在内）。
2026-12-21 用第 2 版执行器在五台在线机器上重跑了这段流程：去掉文件头后的记录与 2026-12-18 的结果逐字节相同，
`runs/<machine_id>/` 里多了 `results_mem.bin`；`pi-4b-4` 当时离线，留着的仍是第 1 版的旧结果。

2026-12-24 自检从 6 条扩到 8 条（多了两条多指令用例），七台机器都重编并重跑了自检，输出逐行相同；`pi-4b-4` 补跑了这段流程，
去掉文件头后的记录与 12-18 的结果逐字节相同，`runs/pi-4b-4/` 里也多了 `results_mem.bin`。流程里多了一个 `PIN` 变量：普通机器留空，
除了这一行，命令与之前相同。目标机上没有 rsync 时（`cortex-a720-9247` 就是），`sync` 函数和第 ⑦ 步换成 tar 管道，写法见 7.4。

2026-12-24 晚探针改成全量导出（第 6 节），七台机器都重编、重跑了探针：`runs/<machine_id>/probe.json` 换成新版输出，旧版的留作 `probe.v1.json`；
这段流程本身没变（`profile` 子命令自己调离线推导，`--machine` 不给的话就用探针输出里的机器代号）。
多机分发用的连接表 `machines/ssh_targets.txt` 在端口后面可以写 `pin_cpu=<CPU 列表>`，`gen/run_buckets.py` 按它绑核（第 10 节）。

**自检的 8 条用例**：1 算术（`ADD`）、2 访存（`STR`）、3 非法指令（`UDF`）、4 出过 SIGILL 之后跑浮点指令（`FADD`）、
5 三条指令写三个字节（内存记录分成两块）、6 贴着沙箱尽头的写入、**7 四条指令的依赖链**（`ADD`→`SUB`→`ORR`→`STR`：
`SIGTRAP`、`pc_offset == 16 == insn_count * 4`、三个结果寄存器和写入沙箱的 8 个字节都与手算值相同、其余寄存器没被污染）、
**8 链中途出异常**（第 3 条读护栏页：`SIGSEGV`、`pc_offset == 8`、出错前那条指令已经写进沙箱的字节照常记下、
读内存出错的目标寄存器保持初值、第 4 条没有执行；紧接着把地址改回沙箱内再跑一次同一条链，能走到 `BRK`）。
第 5 条本来就是三条指令，所以执行器从一开始就支持多指令，这次只是把“中途出错”和“依赖链”两条路径补上。
`cross/qemu/runner_el0.static` 也重编了（第 11 节），重编后六个桶在 QEMU 里的结果与之前逐字节相同。

**打乱执行顺序的验证（2026-12-24）**。每条用例执行之前，沙箱都会恢复成这条用例的初始镜像，代码页重写，全部寄存器重新灌入，
所以同一批用例换一个执行顺序，逐条结果不应该变。做法：拿 `cross/b01/cases.bin` 的 1417 条，用固定种子 20261224 洗牌
（位置没变的 0 条，相邻两条保持先后顺序的比例 0.499），另做一份倒序的；两份只放到目标机的 `/tmp` 下用新版执行器跑，
结果取回后按 `case_id` 排回原序，去掉 128 字节文件头，与 `cross/b01/results/<机器>.bin` 和它的内存记录逐字节比较。
`zgc-9079`、`firefly-9078` 上倒序、洗牌各跑一遍，4 次的结果记录（1178944 字节）和内存记录（27620 字节）都是 0 差异。
用到的临时脚本和临时用例没有留在项目里，目标机上的临时目录已删。

## 6. 探针导出什么、特性怎么判：`probe/feat_rules.json` 与 `probe/derive_features.py`

2026-12-24 起探测分成两步：**探针只采集，判定在控制机上离线做**。加一台机器、或者规则变了，都不用重新编译、分发探针。

- **探针**（`probe/probe_hw.c`）导出四样原始读数，输出里 `schema_version = 2`：
  - `raw_id_regs`：Feature ID 空间的 64 个槽位，Op0=3、Op1=0、CRn=0，CRm 与 Op2 各 0–7。**字段名带 raw，但记的不是硅片的原始值，
    而是“Linux EL0 内核仿真过滤后的可见 ID 值”**（缘由见下面一条；这个语义 2026-12-25 明确写在这里。字段名本轮保持不变，也不重跑探针，
    待后续 schema 升级时再考虑加别名）。每个槽位记编码 `S3_0_C0_C<m>_<op2>`、
    规范里的助记名（没定义的留空）和值（`"0x…"`）；读不到的记 `"sigill"`，内核不许读（没有 `HWCAP_CPUID`）的记 `"no_cpuid"`，都不报错退出。
    每个槽位是一条写明寄存器名的内联汇编 `mrs`，外面包着 `sigsetjmp` 的 SIGILL 处理，没有手拼的指令编码。
    CRm=0 的 Op2=1、2、3、4、7 是规范没有定义的编码，一样照读、照记。CRm=1 的 8 个是 AArch32 的 ID 寄存器（任务书列的 56 个槽位之外加的），
    七台真机在 EL0 读都是 SIGILL，探针把它们记成 `sigill`，不参与任何判定。
  - **EL0 读到的是内核仿真的值，不是硬件寄存器的原值**（2026-12-25 核对，依据是 Linux v6.1.44 的 `arch/arm64/kernel/cpufeature.c` 与
    `Documentation/arm64/cpu-feature-registers.rst`）。EL0 下读系统寄存器的 `mrs`（编码 `0xd538xxxx`）会触发未定义指令异常，内核在异常处理里
    仿真它（`mrs_hook` → `emulate_mrs` → `emulate_sys_reg`），只仿真 Op0=3、Op1=0、CRn=0、CRm=0 与 2–7 这一块；CRm=0 里只认 MIDR、MPIDR、REVIDR 三个。
    返回的规则是：每个字段取**全系统统一的安全值**；内核没跟踪的编码、IMPLEMENTATION DEFINED 的字段（REVIDR 也算）一律给 0；内核配置没有启用的
    特性，它对应的字段不在可见范围里。由此有三件事要记住：
    1. 同一台机器上所有核读到的 ID 值必然相同。大小核的板子（7.4、7.5）上 A720 与 A520 的 ID 寄存器其实不一样（内核日志里有
       `SANITY CHECK: Unexpected variation in SYS_ID_AA64MMFR1_EL1`），但在 EL0 读出来只有 MIDR 不同（MIDR 是仿真里唯一读真值的）。
    2. 读到 0 不等于硬件没有这个特性。板上的 MTE 就是这样：硅片实现 `FEAT_MTE`，当前内核未编 `CONFIG_ARM64_MTE`，这个字段对 EL0 不可见，
    读出来就是 0，内核也就没有完整的标签检查语义（执行证据在 12.1、12.2）。**现在的档案把这类字段判成“没有”而不是“未知”，是已登记的局限**（12.2）。
    3. CRm=0 里没定义的 Op2（1、2、3、4、7）与 CRm=1 的 8 个不在仿真范围里，所以是 SIGILL；CRm=2–7 里规范没定义的 14 个编码被仿真成 0，
    探针照样记下值，但不参与任何判定。
    QEMU linux-user 不走这条路，读到的是 CPU 模型自己的寄存器值。
  - `hwcap`：`AT_HWCAP`、`AT_HWCAP2`（头文件里定义了 `AT_HWCAP3`、`AT_HWCAP4` 也记）的原始十六进制值。
  - `cpu_topology`：每个在线核的 `MIDR_EL1`、`REVIDR_EL1`（读 `/sys/devices/system/cpu/cpu*/regs/identification/`），按核型分组给出 CPU 编号，
    外加探测时进程的 CPU 亲和性；sysfs 读不到时退回 `/proc/cpuinfo`，再不行只记当前核，都不报错。
  - 内核版本、机型（`/proc/cpuinfo` 的 Model）、`/proc/cpuinfo` 的 Features 行，以及 `CTR_EL0`、缓存行大小。
- **规则表**（`probe/feat_rules.json`，声明式）由 `probe/gen_feat_rules.py` 从 Arm 机读规范（`Features.json`、`Registers.json`）和
  Linux 内核文档（`hwcap.h`、`elf_hwcaps.rst`）生成，分三部分：`isa_features`（118 条，模板库引用到的 FEAT_*，决定一条指令在不在，
  每条是规范里的 ID 寄存器定义式，比如 `FEAT_LSE <=> UInt(ID_AA64ISAR0_EL1.Atomic) >= 2`）、`behavior_traits`（不决定指令在不在、
  但改变已有指令行为的特性，每条写明“影响什么”和 Arm 依据；现在只有 `FEAT_LSE2`）、`hwcap_bits`（Linux 的 HWCAP 位与 ID 寄存器条件的对照）。
- **离线推导**（`probe/derive_features.py`）：原始读数 + 规则表 → `isa_features`（supported / unsupported / unknown，以及 both、id_only、
  hwcap_only、mismatch 四种依据类别）和 `behavior_traits`（取值与依据）。两个证据来源交叉验证，宁可漏、不可误报：没有确凿证据的特性不算支持，
  “只有一方证据”“两边矛盾”的都单列出来给人看。判定逻辑与原来 `probe_hw.c` 里的 C 代码逐条对应：2026-12-24 改探针之前，先拿七台机器的原始读数
  新旧各推一遍，七类结论逐台逐类相同；探针改完后重跑，又对了一遍。
- **进档案**：`gen_single.py profile` 调它，把结论写进 `machines/hardware_profiles.json`（各机的 `feats*`、`behavior_traits`、`topology`、`hwcap`、
  `id_registers`）。QEMU 那一份由 `cross/qemu/run_probe.sh` 产出，键是 `qemu-aarch64@<CPU 型号>`（第 11 节）。

**加一条行为特性**：在 `gen_feat_rules.py` 的 `TRAIT_REFS` 里加一项（影响什么、Arm 依据），用下面的命令重新生成规则表，各机的 `profile` 重跑一遍即可。
探针已经把全部 ID 寄存器导出了，不用改探针。

**规则表的重新生成**。平时不需要。只有当 `Features.json`、`Registers.json` 换了版本，模板库里引用到规则表没有收录的 `FEAT_*`
（`gen_single.py profile` 会把它列在 `feats_not_in_probe_rules` 里），或者要加行为特性时才做。输入是四份只读的数据文件；两份 Linux 文件按提交号从
kernel.org 取（取下来的东西放在单独的空目录里，只当数据读，不在那个目录里跑任何程序）：

```bash
D=$(mktemp -d /tmp/el0_linux_src_XXXX) && cd "$D" && C=17e6e84b2d0a9fe8d44fb3bf491cfea0729ebc19 && B=https://git.kernel.org/pub/scm/linux/kernel/git/torvalds/linux.git/plain
curl -fsSLo hwcap.h      "$B/arch/arm64/include/uapi/asm/hwcap.h?id=$C"
curl -fsSLo elf_hwcaps.rst "$B/Documentation/arch/arm64/elf_hwcaps.rst?id=$C"

cd /home/asus/桌面/毕设——ARM模糊测试/el0_mvp/probe
python3 -I gen_feat_rules.py \
    --features ../../template_builder/aarchmrs_2026_09/Features.json --registers ../../template_builder/aarchmrs_2026_09/Registers.json \
    --templates ../../template_builder/output/a64_templates_v1.jsonl \
    --hwcap-h "$D/hwcap.h" --hwcap-rst "$D/elf_hwcaps.rst" \
    --out feat_rules.json --linux-commit 17e6e84b2d0a9fe8d44fb3bf491cfea0729ebc19
rm -rf "$D"
```

现在带在目录里的表是由 `AARCHMRS 2026-09_rel build 868` 和 Linux 提交 `17e6e84b2d0a9` 生成的：118 条 isa_features、1 条 behavior_traits、
118 个 HWCAP 位。2026-12-24 用上面的命令重新生成过一遍，与带在目录里的逐字节相同。
旧版探针用的 C 规则表 `probe/feat_rules.h` 和读寄存器的小程序 `probe/read_ids.c` 早已退役，2026-12-25 确认全仓库没有程序引用后删除。

## 7. 本次运行结果（七台机器，外加同一块板上的小核）

各节的数字来自对应日期的那次运行。2026-12-21 用第 2 版执行器（带文件头、带内存记录）重跑了五台在线机器，
记录部分与之前逐字节相同，所以下面的数字不变；`summary.md` 的总览里多了“结果文件头”“内存记录文件”两行。
`pi-4b-4`（`7.3` 里的一台）当时离线，2026-12-24 补跑完，结果同样逐字节相同；同一天新增了 `cortex-a720-9247`（`7.4`），
2026-12-25 又加了同一块板上的小核 `cortex-a520-9247`（`7.5`）。

### 7.1 `zgc-9079`（树莓派 5，Cortex-A76，2026-12-11）

详见 [runs/zgc-9079/summary.md](runs/zgc-9079/summary.md)。

| 项目 | 结果 |
|---|---|
| 支持的 FEAT_* | 11 个：AES、AdvSIMD、CRC32、DotProd、FP、FP16、LRCPC、LSE、RDM、SHA1、SHA256 |
| 筛出的 MVP 指令池 | 1050 条模板（4429 条里排除 3379 条） |
| 生成的用例 | 2101 条 = 显式的 `UDF #0` 1 条 + 1050 条模板 × 2 个样本 |
| 执行 | 退出码 0，进程全程没有崩溃：正常结束 2098 条，SIGILL 3 条（全是 UDF） |
| 非 UDF 却触发 SIGILL | 0 条 |
| SIGSEGV / SIGBUS / SIGFPE | 0 条 |
| 采集完整性 | 2101 条全部读到了 FPSIMD 记录，FPCR 保持初始值，没有 PC 跑出测试区 |
| 可复现性 | 重新生成的 `cases.bin`、重跑得到的 `results.bin` 都与原文件逐字节相同 |

生成阶段的解码核对：63 个候选编码被 llvm-mc 判为解码不出（涉及 8 条模板），6099 个候选解出来不是本模板
自己的变体，都被重抽；最终 30 个样本因为 LLVM 总是打印别名（`LSLV` → `lsl`、`INS` → `mov` 等 15 条模板）
走了退路，编码合法、照常执行。

### 7.2 `kunpeng920`（鲲鹏 920，TaiShan v110，2026-12-17）

第 5 节的一键流程原样跑通，代码没有任何改动（鲲鹏是 4KB 页、gcc 12.3、内核 5.15，树莓派是 16KB 页、内核 6.6）。
详见 [runs/kunpeng920/summary.md](runs/kunpeng920/summary.md)。

| 项目 | 结果 |
|---|---|
| 支持的 FEAT_* | 13 个：AES、AdvSIMD、CRC32、DotProd、FCMA、FHM、FP、FP16、JSCVT、LSE、RDM、SHA1、SHA256（比树莓派多 FCMA、FHM、JSCVT，少 LRCPC） |
| 筛出的 MVP 指令池 | 1055 条模板 |
| 生成的用例 | 2111 条 = `UDF #0` 1 条 + 1055 条模板 × 2 |
| 执行 | 退出码 0：正常结束 2108 条，SIGILL 3 条（全是 UDF）；非 UDF 的 SIGILL 0 条，SIGSEGV / SIGBUS 0 条 |
| 故障用例 | 23 条：SIGSEGV 12、SIGBUS 7、不报错 4，与树莓派上一致 |
| 可复现性 | 重跑得到的 `results.bin` 与原文件逐字节相同；两台机器的 `selftest.txt` 也逐行相同 |
| 耗时 | 2111 条约 0.39 秒（每条 4 个系统调用加 1 次异常进入内核） |

跨机对照：把树莓派生成的 `runs/zgc-9079/cases.bin` 原样拿到鲲鹏上执行（结果存为
`runs/kunpeng920/cross_zgc9079_results.bin`），2101 条结果里 2093 条与树莓派的 `results.bin` 逐字节相同；
不同的 8 条全是 `LDAPR` / `LDAPRH` / `LDAPRB`，它们要求 FEAT_LRCPC，鲲鹏不支持，于是得到 SIGILL，
目的寄存器保持初值。23 条故障用例的结果在两台机器上逐字节相同。

### 7.3 其余四台（2026-12-18）

第 5 节的一键流程各跑一遍，代码没有任何改动。四台都是 4KB 页，内核从 5.4 到 7.0，自检输出与前两台逐行相同。

| 机器代号 | CPU | 内核 | 支持的 FEAT_* | 指令池 | 用例 | 结束方式 | 故障用例 |
|---|---|---|---|---|---|---|---|
| `pi-4b-4` | Cortex-A72 r0p3（树莓派 4B） | 6.12.47 | 3 个：AdvSIMD、CRC32、FP | 708 条模板 | 1417 条 | SIGTRAP 1414，SIGILL 3（全是 UDF） | SIGSEGV 12，SIGBUS 4，SIGTRAP 3，SIGILL 4 |
| `firefly-9057` | Neoverse-N1 r3p1 | 5.4.0 | 11 个，与 `zgc-9079` 相同 | 1050 条模板 | 2101 条 | SIGTRAP 2098，SIGILL 3（全是 UDF） | SIGSEGV 12，SIGBUS 7，SIGTRAP 4 |
| `firefly-9067` | FTC862（implementer 0x70） | 7.0.0 | 15 个：前 11 个加 SHA3、SHA512、SM3、SM4 | 1067 条模板 | 2135 条 | SIGTRAP 2132，SIGILL 3（全是 UDF） | SIGSEGV 12，SIGBUS 7，SIGTRAP 4 |
| `firefly-9078` | 鲲鹏 920（TaiShan v110） | 5.15.0 | 13 个，与 `kunpeng920` 相同 | 1055 条模板 | 2111 条 | SIGTRAP 2108，SIGILL 3（全是 UDF） | SIGSEGV 12，SIGBUS 7，SIGTRAP 4 |

四台的非 UDF 的 SIGILL 都是 0 条，SIGSEGV / SIGBUS 都是 0 条。`pi-4b-4` 的故障用例里有 4 条 SIGILL，
是 `LDADD`、`CAS`、`CASP`：Cortex-A72 没有 FEAT_LSE，这些指令在它上面是未定义指令。单机的 `summary.md`
把这种情况记成“非 UDF 的 SIGILL”，要多机对拍的报告（第 10 节）才会把它归为预期中的差异。

### 7.4 `cortex-a720-9247`（CIX P1 CD8180，Cortex-A720，2026-12-24）

Radxa Orion O6 开发板，SoC 是 CIX P1（CD8180）：**8 个 Cortex-A720 r0p1（cpu0、cpu5–cpu11）加 4 个 Cortex-A520 r0p1（cpu1–cpu4），
大小核异构**。内核 6.1.44-cix-build-generic，4KB 页，Debian 12（gcc 12.2、glibc 2.36），板上没有 rsync。
2026-12-24 白天它只做了入网摸底；晚上动态分桶的新流程做好之后进了桶（第 10 节的 `cross_campaigns/all7_smoke/`，它是五个桶加 `faults` 的成员），
`ssh_targets.txt` 里它那一行带着 `pin_cpu=0,5-11`。全量体检见 [runs/cortex-a720-9247/summary.md](runs/cortex-a720-9247/summary.md)。

**怎么跑的**。探测、自检、执行都用 `taskset -c 0,5-11` 绑在 A720 核上（第 5 节的 `PIN`）；不绑的话进程会在两种核之间迁移，
结果说不清是哪种核跑的。板上没有 rsync，第 5 节的 `sync` 函数和第 ⑦ 步换成下面两行（tar 管道，只增改、不删除）：

```bash
sync() { tar -C . --exclude=./probe/probe_hw --exclude=./runner/runner_el0 --exclude='runs/*/target_bin' --exclude='*.o' -czf - . | $SSH $TARGET "mkdir -p el0_mvp && tar -C el0_mvp -xzf -"; }
$SSH -n $TARGET "tar -C el0_mvp/runs/$ID -czf - ." | tar -C runs/$ID -xzf -
```

这台机器的入网摸底是分两步完成的：上午的第一版全量跑出了 24 条 PAuth 的 SIGILL 和 5 条 LDAPUR / STLUR 的 SIGBUS，
查出原因后改了生成器（PAuth 整族进暂存队列、补上访存对齐规则，见第 12 节），下午重跑达到验收。上面那个目录里现在是重跑后的结果，
第一版整体留在 `runs/cortex-a720-9247/before_fix/`（2273 条 = 1136 条模板 × 2 + 1；SIGTRAP 2241、SIGILL 27、SIGBUS 5）。

| 项目 | 结果 |
|---|---|
| CPU | Arm（implementer 0x41）；Cortex-A720 part 0xd81 r0p1 共 8 个，Cortex-A520 part 0xd80 r0p1 共 4 个 |
| 内核 / 页大小 | 6.1.44-cix-build-generic / 4KB |
| 支持的 FEAT_*（探针） | 36 个：AES、AdvSIMD、BF16、BTI、CRC32、DGH、DotProd、FCMA、FHM、FP、FP16、FRINTTS、FlagM、FlagM2、I8MM、JSCVT、LRCPC、LRCPC2、LSE、PAuth、RDM、SB、SHA1、SHA256、SHA3、SHA512、SM3、SM4、SVE、SVE2、SVE_AES、SVE_BitPerm、SVE_PMULL128、SVE_SHA3、SVE_SM4、WFxT |
| 探针判不了的 | `feats_not_in_probe_rules` 没有出现；`FEAT_CHK`、`FEAT_D128` 无法判定；`FEAT_PAuth` 只凭 HWCAP 判定（规则表里它没有 ID 规则） |
| 行为特性（离线推导） | `FEAT_LSE2`：**有**（`ID_AA64MMFR2_EL1.AT = 1`，规则表见第 6 节）；`ID_AA64PFR1_EL1.MTE = 0`：EL0 读到的 MTE 字段是 0——这只说明内核没有启用 MTE（配置里没有 `CONFIG_ARM64_MTE`），**不是硅片没有**：板上实测 MTE 标签指令照常执行，见 12.2（2026-12-25 更正，之前这里写的是“没有 MTE”）；`ID_AA64ISAR2_EL1.APA3 = 5`：PAuth 用 QARMA3 |
| SVE 对现场提取的影响 | 没有。执行器不执行 SVE 指令，内核放进信号栈的仍是 FPSIMD 记录：第一版的全量 2273 条加故障 23 条，找不到 FPSIMD 记录 0 次 |
| 自检 | 8 条全过（54 项），与另外六台的输出逐行相同 |
| 筛出的 MVP 指令池 | 1113 条模板；另有 48 条 PAuth 模板在暂存队列里（第 12.1 节），其中这台机器本来能跑 23 条 |
| 生成的用例 | 2227 条 = `UDF #0` 1 条 + 1113 条模板 × 2 |
| 执行 | 退出码 0：SIGTRAP 2224，SIGILL 3，SIGBUS 0 |
| 非 UDF 的 SIGILL | **0 条**（3 条 SIGILL 都是 UDF：显式的 `UDF #0` 加 UDF 模板的 2 个样本） |
| SIGBUS | **0 条**（LDAPUR / STLUR 一族的样本 26 条全部正常结束） |
| “非 UDF 的 SIGILL 为 0”这一项 | **达到**（第一版没有达到，原因见下面两段） |

**第一版的 24 条 SIGILL**（`si_code = 2`，不是未定义指令的 1）：LDRAA、LDRAB、AUTIA、AUTIB、AUTDA、AUTDB、AUTIZA、AUTIZB、AUTDZA、AUTDZB 各 2 条。
在板上用一个独立的小程序逐条试过（A720 核、A520 核结果相同）：所有“计算 PAC”的指令（PACIASP、PACIA、PACIB、PACDA、PACDB、
PACIZA、XPACI 等）正常执行，所有“校验 PAC”的指令一律 SIGILL（`si_code = 2`）；`paciasp` 加 `autiasp` 配成一对
（gcc 的 `-mbranch-protection=pac-ret`）能正常跑完。原因：规范 `shared_pseudocode.xml` 的 `Auth()` 里，实现了 FEAT_FPAC 的机器上
校验失败会调用 `AArch64_PACFailException()`；Linux 6.1.44 的 `arch/arm64/kernel/entry-common.c` 把这种异常交给
`do_el0_fpac()`，它发 SIGILL、`si_code = ILL_ILLOPN`（`arch/arm64/kernel/traps.c`）。用例里喂的是随机数据，校验必然失败。
另外，PAC 计算类指令的结果依赖密钥，内核给每个进程的密钥是随机的：同一台机器、同样绑在 A720 核上换一个进程重跑，
15 条 PAC 指令的结果全都变了，其余 2258 条逐字节相同。也就是说 PAuth 的模板（模板库里引用 `FEAT_PAuth` 的有 48 条）
**既不能跨机器比，也不能跨进程比**。现在的处理是整族挂起：生成器在筛选的第一步把这 48 条挑出来放进暂存队列，
不进任何机器的指令池（这台机器的指令池因此从 1136 条变成 1113 条），原因、依据和什么时候拿回来记在第 12.1 节。

**第一版的 5 条 SIGBUS**（`si_code = 1`，BUS_ADRALN）：LDAPUR、LDAPURSW、STLUR、STLURH，地址是“基址 + 15”“+ 31”“+ 127”这种，
访问跨过了一个 16 字节块的边界。规范 `AArch64.UnalignedAccessFaults()`：带 acquire/release 语义的访问在 `SCTLR_ELx.nAA == 0` 时
必须落在一个 16 字节对齐的块内，否则报对齐故障。旧的六台机器没有 LRCPC2，这些模板从没生成过用例，所以这个缺口以前没露出来：
**生成器没有给带 acquire/release 语义的访存指令对齐的地址**（普通的非对齐 load / store 不受影响）。这台机器报 SIGBUS 是对的，
已经改了生成器：独占、原子、acquire-release 访存的立即数偏移和变址寄存器取访问字节数的整数倍。当时这条规则写成
`gen_single.py` 里的 17 个指令组名单（`ALIGN_STRICT_GROUPS`，覆盖 502 条模板）；2026-12-25 起名单挪进了 sidecar
（`data/instruction_semantics_v1.jsonl` 每条模板的 `align_strict`，依据是规范各指令页的访问描述符构造函数，见第 9 节），代码里不再列名单。
改动后重新生成：五个桶的 `cases.bin`、`cases_meta.jsonl` 逐字节不变（六台旧机器的指令池都在这五个桶里），
`zgc-9079`、`pi-4b-4` 两台的全量用例也逐字节不变，因为这些指令池里受规则约束的模板没有一条带偏移或变址。只有 A720 的用例变了：
它的指令池里受这条规则约束、又确实带偏移或变址的模板是 13 条。

**A520 核上的对照**：第一版那 2273 条用例绑在 cpu1–cpu4 上跑一次，与 A720 核上的结果相比只有上面说的 15 条 PAC 指令不同。

**既有桶的试跑**（结果、日志和临时的对拍报告在 `runs/cortex-a720-9247/trial/<桶>/`；`cross/` 下的桶没有动，桶编号没有重算）：

| 桶 | 用例 | A720 与成员真机一致 | 说明 |
|---|---|---|---|
| `b01` | 1417 | 1417 | 对拍里唯一的分歧仍是 QEMU 的 UDF `si_code`，A720 与六台真机同组 |
| `b02` | 677 | 677 | 同上 |
| `b03` | 9 | 9 | 同上 |
| `b04` | 19 | 19 | 同上 |
| `b05` | 35 | 35 | FTC862 独占的 17 条 SM3 / SM4 / SHA3 / SHA512 模板从此有了第二台真机 |
| `faults` | 23 | 17 | 另 6 条（故障用例 14–19，非对齐的 LDADD、CAS、LDXR、STXR、LDAR、STLR）在 A720 上照常执行，与 QEMU `-cpu max` 逐字节相同，见第 8 节；对拍报告里它按“有 FEAT_LSE2”一侧由白名单解释（第 10、11 节） |

**进桶之后**（2026-12-24 晚，`cross_campaigns/all7_smoke/`）：A720 在六个桶里的结果，去掉文件头的记录部分与上面这份试跑结果逐字节相同。
分出来的桶：全员桶 8 个成员（七台真机加 QEMU），其余按成员集合各有自己的桶；原先 FTC862 单机独占的 `b05` 那组 17 条模板现在有两台真机
（`b_f1292126`：`firefly-9067` 加 `cortex-a720-9247`）；只有 A720 支持的 37 条模板（LRCPC2 13、FRINTTS 8、BF16 7、I8MM 6、FlagM 3；
PAuth 的 23 条在暂存队列里）成了它和 QEMU 两个人的桶（`b_2d9ef37c`）。旧六台有的特性它全有，没有模板掉出桶。明细见第 10 节。

### 7.5 `cortex-a520-9247`（同一块 CIX P1 板上的小核，Cortex-A520，2026-12-25）

和 7.4 是同一块板子、同一个 ssh 连接，只是把东西绑在 4 个 A520 小核（cpu1–cpu4）上跑：`ssh_targets.txt` 里另起一行
`cortex-a520-9247 … pin_cpu=1-4`。加它是为了验证“加一种核，筛选、执行、对拍的代码一行不用改”（任务六 0.1 第 6 条）——
确实没改：只加了一行连接表，跑了探针和离线推导，档案里多了一个条目，然后试跑。

| 项目 | 结果 |
|---|---|
| CPU | Arm（implementer 0x41）Cortex-A520 part 0xd80 r0p1；`MIDR_EL1 = 0x410fd801`（探针绑在 cpu1–cpu4 上跑，当前核 cpu4） |
| 特性档案 | 与 `cortex-a720-9247` **逐字段相同**：36 个 FEAT、`FEAT_LSE2` 有、`FEAT_PAuth` 只凭 HWCAP、指令池 1113 条。两者**在当前内核下的 EL0 可见能力集合一致，因此进入相同桶**：EL0 读到的 ID 寄存器是内核仿真的全系统统一值，同一台机器上两种核读出来一样，只有 MIDR 例外（第 6 节）。按特性档案分不出大小核 |
| 探针 / 自检 | 64 个槽位读到 51 个、SIGILL 13 个，与七台旧机器相同；自检 8 条全过 |
| 进哪个桶 | 它支持的全部模板 A720 都支持，所以它会加进 A520 在的每一个桶。按八台真机加 QEMU 试分一次（没出包）：`all7_smoke` 的六个桶变成 9、8、6、5、4、3 个成员，模板数、`cases.bin`、`cases_meta.jsonl` 一个字节都没变；faults 8 → 9 个成员。桶名（成员集合的哈希）对照：`b_8a9d31e3`→`b_c3deb2a3`、`b_90d19185`→`b_ea0a20ce`、`b_146a182e`→`b_e7d9a61e`、`b_fd028415`→`b_d1f70ac4`、`b_f1292126`→`b_01a18228`、`b_2d9ef37c`→`b_e7526744` |
| 试跑（绑 cpu1–cpu4） | `all7_smoke` 的六个桶加 `faults` 各跑一遍，与七台真机加 QEMU 对拍：有效对拍 2255 条，一致 2239 条，分歧 16 条全部由白名单解释，**未解释 0 条**。日志头两行记着 `pin_cpu: 1-4`、`affinity: 执行器进程允许运行的 CPU 是 1-4`。结果在 `runs/cortex-a520-9247/trial/<桶>/` |

试跑的逐桶数字：`b_8a9d31e3` 1417 条（分歧 3，都是 QEMU 的跨页访存与 UDF）、`b_90d19185` 677 条（分歧 1）、`b_146a182e` 9 条（1）、
`b_fd028415` 19 条（1）、`b_f1292126` 35 条（1）、`b_2d9ef37c` 75 条（1）、`faults` 23 条（8，与 7.4 试跑时相同）。
A520 与 A720 在这些用例上的结果逐字节相同。两者在当前内核下的 EL0 可见能力集合一致，因此进入相同桶；**2255 条试跑一致不代表隐藏硬件特性完全相同**
（这批用例只覆盖档案里看得到的指令；像 MTE 这种硅片有、内核没启用、档案里看不到的能力，就不在其中，见下一段和 12.2）。

这次试跑用的是现有 `all7_smoke` 各桶的 `cases.bin`（A520 支持的模板与 A720 相同，用例对它同样合法）；八台真机的新一轮对拍
（`cross_campaigns/s2_boundary/`）是任务六任务 6 的内容，这一轮没有做。板上留着 `~/el0_mvp/runs/cortex-a520-9247/trial/`。

顺带做的 **MTE 执行探查**（`runs/cortex-a520-9247/mte_probe/`，51 条 = `UDF #0` 加 25 条 MTE 模板各 2 个样本，在 A720 核、A520 核、
QEMU `-cpu max` 各跑一遍）：需要 `FEAT_MTE` 的 22 条模板（ADDG、IRG、GMI、SUBP、STG、ST2G、STZG、STGP、LDG 等）在两种核上都
正常执行，结果与 QEMU 逐字节相同；需要 `FEAT_MTE2` 的 3 条（LDGM、STGM、STZGM）在板上和 QEMU 上都是未定义指令，只有 `si_code` 不同
（板上 1、QEMU 2）。结论和局限记在 12.2：硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE`，这 25 条模板显式挂起；
QEMU 的 ID 说有 `FEAT_MTE2` 而指令未定义，是参考模型的缺陷项，只记在问题队列里，不写进白名单。

## 8. 故障路径实测

正式用例集里一条 SIGSEGV / SIGBUS 都没有（基址在沙箱正中、偏移取小值），所以这部分通路用
`gen/fault_cases.py` 的 23 条硬编码用例单独验证，结果在 [runs/zgc-9079/faults/summary.md](runs/zgc-9079/faults/summary.md)。
下表是 Cortex-A76 + Linux 6.6.51 上实测到的现象，`inspect_results.py` 的分类规则就是照这张表写的
（鲲鹏 920 + Linux 5.15 上这 23 条的结果与树莓派逐字节相同，见 [runs/kunpeng920/faults/summary.md](runs/kunpeng920/faults/summary.md)）：

加入另外四台之后，这 23 条故障用例的结果在 `zgc-9079`、`kunpeng920`、`firefly-9057`、`firefly-9067`、`firefly-9078`
五台上逐字节相同；`pi-4b-4` 只在 4 条 LSE 指令上不同（见 7.3 节）。
`cortex-a720-9247`（有 FEAT_LSE2）2026-12-24 试跑了一遍：17 条与 `zgc-9079` 逐字节相同，另外 6 条见下表后面的一段。

| 现象 | 信号 | si_code | 出错地址 `fault_addr` |
|---|---|---|---|
| 地址落在沙箱前后的护栏页（PROT_NONE） | SIGSEGV | 2（SEGV_ACCERR） | 出错的那个地址 |
| 向只读可执行的代码页写入 | SIGSEGV | 2 | 写入的地址 |
| 一次访问跨过沙箱末尾（`ldr q0` / `str q0` / `ld1` / `stp`） | SIGSEGV | 2 | 落进护栏页的**那一页的地址**，不是访问起点；写入没有留下前半段 |
| 地址没有映射：大的比例立即数偏移、大的变址、负数 W 变址按无符号数扩展 | SIGSEGV | 1（SEGV_MAPERR） | 出错的那个地址 |
| 非对齐的原子 / 独占 / acquire-release 指令（LDADD、CAS、CASP、SWP、LDXR、STXR、LDAR、STLR、LDAPR、LDUMAX、LDSET、STLXR） | SIGBUS | 1（BUS_ADRALN） | 那条没有对齐的访问地址 |
| 沙箱内非对齐的普通 load / store、LDNP | 不报错 | | |
| 预取指令 PRFM 访问未映射地址 | 不报错 | | |

常量出自目标机的 `/usr/include/asm-generic/siginfo.h`。

`cortex-a720-9247` 的对照（它有 FEAT_LSE2）：上表“非对齐的原子 / 独占 / acquire-release 指令”那一行里的 LDADD、CAS、LDXR、STXR、
LDAR、STLR（故障用例 14–19）在它上面**照常执行**，不再报对齐故障，结果与 QEMU `-cpu max` 逐字节相同。规范
`AArch64.UnalignedAccessFaults()`：有 LSE2 时，访问不跨出单个原子性粒度就不报故障；QEMU 那一侧的行为在有 LSE2 的真机上得到了印证。
CASP（用例 20，128 位的原子操作）仍然报 SIGBUS。跨页的 128 位访问（用例 8、10）它与其余六台一样一个字节都不动：
七台真机一致，只有 QEMU 做了前半截，第 11 节里标“待查”的那一条多了一个旁证。

## 9. 注意事项与已知局限

- **机器代号**：`zgc-9079` 是执行时取的名字（来自连接面板），`kunpeng920` 是目标机的主机名；其余四台用的是设备表里的
  名字（`pi-4b-4`、`firefly-9057`、`firefly-9067`、`firefly-9078`）。连接方式记在 `machines/ssh_targets.txt`。
  要改名，把 `runs/<旧名字>` 改成新名字、在 `machines/hardware_profiles.json` 里把键改掉、`ssh_targets.txt` 里同步，
  再用 `--machine 新名字` 跑一遍第 5 节即可。
- **读 ID 寄存器**：只有内核置了 `HWCAP_CPUID` 时探针才在 EL0 读 Feature ID 寄存器（这时 64 个槽位全读；读到的是内核仿真的值，见第 6 节）；读不到的槽位记 `sigill`，
  内核不许读时记 `no_cpuid`、只凭 HWCAP 判定（只有 HWCAP 能判定的特性列在 `feats_hwcap_only` 里）。读寄存器时有 SIGILL 兜底，不会崩。
  七台真机都是读到 51 个：37 个有名字的寄存器，加 14 个规范没有定义的编码（读出来是 0）；SIGILL 的 13 个是 CRm=0 的 5 个未定义编码加
  CRm=1 的 8 个 AArch32 寄存器（第 6 节）。**更正一处**：这一条原来写着“探针只读规则表里列出的寄存器，像 `ID_AA64MMFR2_EL1` 这种要另外读”，
  第 10 节也写着“探针读不到它”。那是错的——旧探针本来就读这个寄存器，值一直在 `probe.json` 里；是我当时用小写字母去搜寄存器名搜漏了，
  才另做了 `cross/traits.json` 和 `probe/read_ids.c` 那两个东西（都已退役）。行为特性现在是规则表里的一条规则，离线推导出来的（第 6 节）。
- **`gen` 依赖 llvm-mc**：封板的模板库只记了“本编码可能未定义”的标志（`has_decode_undef`），没有记具体条件。
  `gen` 把每个候选编码交给 llvm-mc 解码核对（与模板库 `llvm_status` 的口径一致），解码不出或解出来不是本模板
  变体的就重抽，次数记在 `gen_info.json` 里。llvm-mc 版本不同，重抽结果可能不同；找不到 llvm-mc 时会跳过核对并给出警告。
- **模板库的语义标记是按 XML 页面记的**：例如 LD1 与 ST1 在同一页，`is_load` 和 `is_store` 会同时为真。
  汇总里区分 load / store 用的是反汇编出来的助记符。按规范逐条判定的真实访存语义在指令行为语义 sidecar 里（下面第一条）。
- **指令行为语义 sidecar**（`data/instruction_semantics_v1.jsonl`，由 `gen/build_semantics.py` 从模板库和 Arm 机读规范的各指令页生成，
  2026-12-25 起）：每条候选模板一行，记 `mem_class`（none / load / store / atomic / exclusive / acq_rel / pair_load / pair_store /
  simd_ldst / literal_load / prefetch / mte_tag）、`real_is_load` / `real_is_store`、`access_bytes`、`align_bytes`、`align_rule`、`affected_by_lse2`、
  `align_strict`、`suspend_group`、访问描述符构造函数及其出处。覆盖 1570 条 = 筛选意义上的候选模板 1545 条（EL0、有 XML 页面、
  非分支 / 系统 / SVE / SME、`pass_all`）加不在候选里但整族挂起的 PAuth 48 条；`pass_partial` 的模板（如 CASP）不在里面。
  和模板库 V1 的标记相比有 81 条模板的 load / store 判定不同，以 sidecar 为准。**访问字节数判不出的有 73 条**（SIMD 多寄存器访存
  和 LDnR 这些随 `size` / `Q` 位变化的，以及成块的 LDGM / STGM / STZGM），记成 `null`，清单在 `.md` 里。
  生成器的两处名单已经改成读它：暂存队列（`suspend_group` 是 `pauth` / `mte` 的不进指令池）和访存对齐（`align_strict` 为真的偏移与变址取对齐）。
  改了生成器之后七台机器加 QEMU 的六个桶与 `faults` 重新生成，`cases.bin`、`cases_meta.jsonl` 与 `all7_smoke` 逐字节相同；
  十份档案重新生成，只有各机的 `mvp` 段变了（QEMU `-cpu max` 的指令池 1138 → 1113：25 条 MTE 模板从“本机特性不满足”挪进暂存队列）。
  重新生成与核对：`python3 -I gen/build_semantics.py`、`python3 -I gen/build_semantics.py --check`。
  与旧的 17 个指令组名单交叉核对：旧名单覆盖的 502 条里 455 条是候选模板，全部仍然要求对齐、访问字节数一致；旧名单漏了 `LDAP1`、`STL1`
  两条（`asisdlso` 组，`ASIMDAcqRel` 构造函数），它们要 `FEAT_LSE2` 之外的 `FEAT_LRCPC3`，十份档案里没有一台的指令池含它们，所以不影响已有用例。
- **`results.bin` 本身不含改动后的内存内容**（只有整块哈希与改动字节数），改动过的字节在伴随的 `results_mem.bin` 里。
  执行器第 1 版写的旧结果（2026-12-18 及更早）没有这个文件，对它们 Store 样例只能给出改动字节数。
- **多机一致只是弱判据**：几台机器可能一起错，也可能对规范里允许实现自选的情况各选各的。它的作用是确认执行器没有噪声、
  发现不同实现之间的分歧；要判断对错还得有参考模型，现在用的是 `qemu-aarch64`（第 11 节）。QEMU 本身也会有与真机不同的地方
  （信号编号、对齐检查、跨页访问），这些都记在白名单里，不能把 QEMU 当成处处正确的标准答案。
- **FTC862 的名字探针还不认识**：`hardware_profiles.md` 里显示为“未知型号（implementer 0x70, part 0x862）”，特性判定不受影响。
- **UDF 也在指令池里**（`reserved` 组那一条模板），所以 SIGILL 是 3 条：显式的 `UDF #0` 加 UDF 模板的 2 个样本。
- **覆盖范围**：每条模板只取 2 个样本，寄存器与立即数是随机的；基址寄存器固定在沙箱 + 0x8000，
  SP 固定在沙箱 + 0xC000，变址寄存器取 −256…+256，FPCR 固定为 `INIT_FPCR`。这些取值空间都还没有系统地覆盖。
- **没有做的**：多指令链的生成、变异、屏蔽架构上未定义的位、SVE / SME 状态保存。
- **大小核异构的机器要绑核**：`cortex-a720-9247` 上探测、自检、执行都绑在 A720 核上（第 5 节的 `PIN`，见 7.4）。单机流程用 `PIN` 变量；
  多机分发在 `machines/ssh_targets.txt` 里写 `pin_cpu=0,5-11`，`gen/run_buckets.py` 自动用 `taskset -c` 包起来，并把绑核配置和执行器进程实际允许运行的
  CPU 记进 `results/<machine_id>.log` 的头两行（第 10 节）。绑哪个核看探针导出的 `cpu_topology`（`hardware_profiles.md` 每台机器都列了核型与 CPU 编号）。
- **探针说“支持”不等于指令在 EL0 一定能跑完**：`cortex-a720-9247` 上 PAuth 的校验类指令因为 FEAT_FPAC，校验失败必 SIGILL（7.4）；
  PAC 计算的结果还依赖每个进程随机的密钥。全量体检里“非 UDF 的 SIGILL”这一项就是为此设的，新机器都要看。
  查出来属于整族做不了差分的，按第 12 节的办法处理：在生成器里整族挂起，文档里记进问题队列。
- **访存对齐**：独占、原子、acquire-release 访存（sidecar 里 `align_strict` 为真的）的立即数偏移和变址寄存器取访问字节数的
  整数倍，普通的非对齐 load / store 不受此限。规则是 2026-12-24 补的（起因见 7.4），2026-12-25 从代码里的名单挪进了 sidecar；
  规范字面上 acquire / release 一族（`acqsc` / `relsc`）的对齐检查只看 `SCTLR_ELx.nAA` 和 16 字节块、与 `FEAT_LSE2` 无关，
  但实测没有 LSE2 的机器上块内非对齐的 LDAR / STLR 也报 SIGBUS，所以这一族按对齐生成，`affected_by_lse2` 也记为真（第 8 节、白名单）；规范字面与实测的这处不一致记在 12.2。
  之前的桶是用旧生成器生成的，量过里面的访存样本
  （`b01`–`b03` 共 978 条）：对拍工具能认出操作数的 690 条里，同一 16 字节块内没按字节数对齐的只有 `b01` 的 15 条普通 load / store
  （LDUR、STUR、LDRSH 这类），规范允许；其余 288 条是多寄存器的 SIMD 访存、成对的 LDP / STP、带扩展变址的普通 load 和预取，
  工具认不出操作数，也都不在这几类里。
- **QEMU 的 CPU 型号**：QEMU 的特性和行为特性随 `-cpu` 型号变，所以特性档案里 QEMU 按型号各有一条（`qemu-aarch64@max`、`qemu-aarch64@cortex-a76`），
  各是用同一个型号跑 `cross/qemu/run_probe.sh` 探出来的。`run_qemu.sh --cpu` 换了型号之后，要用同一个型号再探一次并入档案；
  不这样的话对拍工具看到结果旁边的 `.log` 记着档案里没有的型号，会直接报错（第 10 节）。`run_qemu.sh` 也不覆盖用别的型号跑出来的旧结果。
- **EL0 读到的 ID 寄存器是内核仿真的值**（第 6 节）：内核配置没启用的特性，对应字段对 EL0 读成 0，档案就把它判成“没有”，而不是“未知”。
  现在受影响的实例只有 MTE（12.2）。探针不读 `/proc/config.gz`，也没有把“配置没启用”和“硬件没有”分开的办法；要分开得在内核或 EL1 以上看，
  或者靠执行探查。**用户 2026-12-25 定**：这一轮不让探针读内核配置；以后把能力档案升级成三层（硬件 / 当前模式可见 / 执行器可测）时再统一设计。
  `raw_id_regs` 的字段名先不改（它记的是“Linux EL0 内核仿真过滤后的可见 ID 值”，不是硅片原始值），待探针 schema 升级时再考虑加别名。
- **白名单的治理字段**（2026-12-25，第 10、11 节）：每条都要写 `rule_type`（`feature_rule` 是纯架构 / 能力差异，按特性分两侧，条目里不许出现
  机器或模拟器的代号；`machine_exception` 是模拟器 bug / 芯片勘误 / 未决的规范问题，按机器分两侧）、`status`（`expected` / `known_bug` /
  `pending_spec`）、`version_scope`（`all` 或 `qemu <= 9.2.1` 这种）。对拍工具把这些当必填项校验，写坏了直接报错。筛选条件里多了 `sem`：
  按 sidecar 的语义字段筛（如 `mem_class` 是 atomic / exclusive / acq_rel），用来代替长助记符清单；`pass_partial` 的模板在 sidecar 里没有记录，
  `sem` 对它们不命中。点名了模拟器的条目，如果这次跑的模拟器版本超出 `version_scope`，报告里给出注意，但仍然照常参与解释——
  新版本里问题在不在没有验证过，要不要作废由人决定。**用户 2026-12-25 定：维持现状**（报告提示、不自动作废），暂不改动。
- **`gen/insn_utils.py`**（纯函数，给步骤 3 复用）：`encode_with_regs` 按 `(start, width)` 填寄存器，`check_insn` 校验一条编码。
  `check_insn` 的 `policy="main"` 把主轨的约定写成了校验：同一条指令里同一种寄存器不撞号（31 号零寄存器不算）、访存的基址或变址不当零寄存器用。
  拿已有的 16422 条指令池样本反过来验证，只有 7 条被标出，全是同一类（`FMLS_asisdelem_RH_H`，目的寄存器与按元素的第三个寄存器同为 V14）：
  那条指令的第三个寄存器编号被拆成 `Rm`（低 4 位）和 `M`（第 5 位）两个位域，现有生成器按位域各分各的编号，所以会撞上。
  读在写之前，结果确定，八台加 QEMU 一致，已有结果不用动；以后改生成器时把这种拆开的编号合起来分配即可。
  **用户 2026-12-25 定：本轮不改**（任务 3–6 直接走 `gen/insn_utils.py`，不经过旧生成器的这条路径），记录保留在 12.2。
- **`gen_buckets.py --naming number` 现在不能用**：那条分支调用的 `existing_buckets()` 在文件里没有定义（历史遗留，2026-12-25 核对代码时发现），
  真用会报 `NameError`。它只用于“按旧的编号方式重写冻结基线”，本来就不该跑；动态分桶（默认）不受影响。没有改它。
  **用户 2026-12-25 定：本轮不改**，保留记录（12.2）。

## 10. 多机对拍（按支持集合分桶）

目的是校准执行器这把尺子：同一份用例在几台机器上跑，结果必须逐字节相同。以模板为中心组织：每条模板看它被哪些成员支持
（判断方法与单机筛指令池相同），支持集合相同的模板合成一个桶，共用一份 `cases.bin`，只在成员之间对拍。

**2026-12-24 起分桶是无状态的**。一次对拍一个目录（`cross_campaigns/<名字>/`），桶名是成员集合的哈希——把成员排序后用逗号连起来，
取 SHA-1 的前 8 位十六进制；模拟器算它档案里的键（如 `qemu-aarch64@max`）。同样的成员集合永远是同一个桶，加一台机器、给 QEMU 换一个
CPU 型号，都是另一个桶，不维护任何编号状态。所以**加一台机器 = 改一行 `ssh_targets.txt` + 跑一遍探针（第 5 节）**，不改任何代码。
目录里这次不再出现的旧桶原样保留（结果不删），在 `buckets.md` 里列出来；这次分桶的输入记在 `campaign.json`。
第一版的 `cross/b01`–`b05`、`cross/faults` 是冻结的旧基线：`gen_buckets.py` 默认拒绝对 `cross/` 写入（确实要按旧的编号方式重写它，才显式写
`--out-dir cross --naming number`，这条分支现在不能用，见第 9 节），本节里到 `all7_smoke` 之前的内容说的都是它。它的 116 个文件的 SHA-256 记在 `machines/cross_frozen.sha256`
（2026-12-24），核对有没有被改写：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256 | grep -vc ': OK$'`，输出 0 就是对的
（本轮结束时核对过：0）。

```bash
(
set -e
cd /home/asus/桌面/毕设——ARM模糊测试/el0_mvp
C=cross_campaigns/all7_smoke                                           # 一次对拍一个目录；换成员、换种子或换 QEMU 型号时换一个新目录
python3 -I gen/gen_buckets.py --out-dir $C --emulator qemu-aarch64@max                     # ① 按成员的特性档案动态分桶出包
python3 -I gen/run_buckets.py --buckets-dir $C --skip-unreachable                          # ② 分发到成员真机执行并取回结果（连不上的成员记为跳过）
bash cross/qemu/run_qemu.sh --dir $C                                                       # ③ 参考模型这一侧：本机 QEMU 把每个桶跑一遍
for b in $C/*/; do b=${b%/}; [ -f "$b/bucket.json" ] || continue; python3 -I gen/diff_results.py --cases $b; done   # ④ 逐桶对拍，有未解释的分歧就停
)
```

**照这段命令跑之前注意**：不带 `--machines` 时成员是 `ssh_targets.txt` 里全部没被注释掉的机器，2026-12-25 起是八行（多了 `cortex-a520-9247`），
所以 ① 会按八台真机分桶，桶名与 `all7_smoke` 里的不同（7.5 有对照表）。要重现 `all7_smoke` 那七个桶，① 里加上
`--machines zgc-9079,kunpeng920,pi-4b-4,firefly-9057,firefly-9067,firefly-9078,cortex-a720-9247`；新一轮对拍请换一个新目录
（任务六的任务 6 用 `cross_campaigns/s2_boundary/`），不要往 `all7_smoke/` 里写。

`--emulator` 让 QEMU 参与分桶：按它档案里的特性算支持集合、参与特性交集，所以成员里有它的桶里每条用例 QEMU 也支持；它的结果由第 ③ 步在本机跑，
`run_buckets.py` 见到模拟器成员会跳过。不加 `--emulator` 时只有真机分桶，第 ③ 步照样可以跑（QEMU 当纯粹的参考模型，对拍时“这台机器不支持该指令”
按预期中的差异处理）。

第 ② 步要求每台成员机器都已经跑过第 5 节的流程（目标机上有编译好的 `runner/runner_el0`）。传输一律走 ssh 上的 tar 管道，目标机上有 ssh 和 tar 就够，
不需要 rsync（`--transport rsync` 可以换回去）。绑核写在连接表里：`ssh_targets.txt` 的端口后面可以加 `pin_cpu=<CPU 列表>`（`cortex-a720-9247` 是
`pin_cpu=0,5-11`，`cortex-a520-9247` 是 `pin_cpu=1-4`），执行器用 `taskset -c` 包起来跑；没写的机器不绑。每台成员机器取回三个文件：`results/<machine_id>.bin`（带文件头）、
`results/<machine_id>_mem.bin`（内存记录）、`results/<machine_id>.log`（目标机上执行器的输出，头两行是 `pin_cpu:` 连接表里的配置和
`affinity:` 执行器那个进程实际允许运行的 CPU）。目标机上的目录按“`el0_mvp/` 加桶相对 `el0_mvp` 的路径”拼，不会出现 `el0_mvp/el0_mvp/` 这样的嵌套。
取回的文件先落在本地 `results/.part/` 里，核对文件头里的机器代号、条数、用例集哈希，内存记录能否完整解析，以及与目标机上文件的校验和是否一致，
都过了才挪到 `results/` 下。重复执行是安全的：① 同样的输入每次生成的内容逐字节相同（`all7_smoke` 的六个桶与冻结基线里对应的桶 `cases.bin` 逐字节相同），
② 本地已有带文件头的完整结果时默认跳过（要全部重跑加 `--force`），③ 已经有结果的 QEMU 桶跳过。成员机器连不上时默认算失败；`--skip-unreachable`
把它记为“跳过”并在汇总里计数，不算失败。`buckets.md` 里列着每个桶的成员、模板数、特性交集，以及各成员、各桶比全体交集多出来的特性。

`diff_results.py` 也可以单独用：`--cases` 指定用例目录，`--result 机器代号=results.bin` 给任意多台机器的结果；
不给 `--result` 时取 `<用例目录>/results/*.bin`（`*_mem.bin`、`*_full.bin` 是内存记录，不算），文件名就是机器代号。
带文件头的结果先核对机器代号、用例集哈希、条数，任何一件不对直接退出。它比较 `struct TestResult` 的全部字段，每条用例把机器
按结果是否相同分组：只有一组就是一致，两组以上就是分歧并标出少数派；分歧明细里逐字段列出差异，两边都有内存记录时还逐字节
列出执行后内存不同的地方；有未解释的分歧时退出码为 1。

**白名单**（`cross/whitelist.jsonl`，格式见 `diff_results.py` 开头的说明）：记已经查明原因的合法差异。2026-12-24 起每条写成
“筛选条件 + 两侧的预期结果”，不再写死“哪台机器允许哪些字段不同”；2026-12-25 起每条还必须带三个治理字段：

- **治理字段**：`rule_type`——`feature_rule` 是纯架构 / 能力差异，必须按特性分两侧，条目的任何文字里都不许出现机器或模拟器的代号
  （哪台机器在哪一侧只查特性档案）；`machine_exception` 是已知模拟器 bug / 芯片勘误 / 未决的规范问题，必须按机器分两侧，可以点名机器。
  `status`——`expected`（本来就允许的不同）、`known_bug`（已知缺陷）、`pending_spec`（规范没有明文，待查）。
  `version_scope`——`all`，或 `qemu <= 9.2.1` 这种“工具 版本范围”。
- **筛选条件**（都可省略）：`mnemonic` 助记符、`uid` 模板、`case` 用例编号、`what` 故障用例说明的子串，`where`——对访存操作数的
  结构化条件（`unaligned` 没按访问字节数对齐、`same_16_block` 整次访问在同一个 16 字节块内、`past_sandbox_end` 跨过沙箱末尾、
  `access_bytes` 访问字节数），以及 `sem`——按指令行为语义 sidecar 里的字段筛（`mem_class`、`affected_by_lse2`、`access_bytes` 等；
  值可以写成列表，命中其中任何一个即可）。
- **`sides`**：机器怎么分成两侧。按特性分（`by`，各机的取值查特性档案里各机的 `behavior_traits`），或者按机器分（`by_machine` 列出的机器是一侧）。
- **每一侧一份预期结果**：`signo`、`si_code`、`pc_offset`（整数，或 `"end"` 表示指令后面那条 BRK）必填；`state: "unchanged"` 或
  `changed: [...]` 约束执行后的寄存器，`mem_changed` 约束沙箱改动的字节数，这三项可以不写；`when` 限定这一侧只适用于有（或没有）
  某特性的机器。

一条分歧要算“被解释”，必须有一条条目：筛选条件命中这条用例；每一组的机器都在同一侧，不同的组在不同的侧；每台机器的结果都符合
所在那一侧的预期。缺任何一样都算未解释。被解释的分歧不影响退出码，报告里逐条列出用了哪条；条目命中了筛选条件却对不上的，
报告的“白名单条目适用、却没解释掉的分歧”一节写明卡在哪。白名单写坏了直接报错：治理字段缺失或取值不合法、`feature_rule` 却按机器分两侧
或文字里带着机器代号、`machine_exception` 却按特性分两侧，都算写坏了。点名了模拟器的条目，这次跑的模拟器版本超出 `version_scope` 时
报告里给出注意（条目照常参与解释）。

**行为特性**：不决定指令在不在、但改变已有指令行为的特性。现在只有 `FEAT_LSE2` 一项：`qemu-aarch64`（`-cpu max`）和 `cortex-a720-9247` 有，
其余六台和 `-cpu cortex-a76` 的 QEMU 没有。取值不手写：规则表里写着规范定义式
`FEAT_AA64EL1 ==> (FEAT_LSE2 <=> UInt(ID_AA64MMFR2_EL1.AT) >= 1)` 和 Arm 依据（`shared_pseudocode.xml` 的 `AArch64.UnalignedAccessFaults()`、
`AArch64.Mem[]`），`probe/derive_features.py` 从各机探针读到的 `ID_AA64MMFR2_EL1` 和 `HWCAP2_USCAT` 推导出来，记在 `machines/hardware_profiles.json`
各机条目的 `behavior_traits` 里（第 6 节）。新机器入网时跑一遍探针就自动有了，不用登记；取值无法判定的机器，按这个特性分两侧的条目对它不生效，
相关的分歧算未解释，报告开头会提示。

**QEMU 的防呆**：QEMU 的特性和行为特性随 `-cpu` 型号变。它的结果旁边必须有 `run_qemu.sh` 写的 `.log`（头三行是 `cpu: <型号>`、`qemu: <版本>`、
带 `-cpu <型号>` 的完整命令行），对拍时逐台核对：缺 `.log`、两处型号对不上、档案里没有这个型号（`qemu-aarch64@<型号>`，要用同一个 `-cpu` 型号
跑过 `run_probe.sh` 才有）、真机的结果旁边放着 QEMU 的 `.log`，任何一件都直接报错，不会按别的型号的特性去解释分歧。

现在的五条（括号里是性质 / 状态 / 版本范围）：`udf-si-code`（machine_exception / expected / qemu <= 9.2.1：UDF 的 `si_code`，按机器分）、
`unaligned-atomic-by-lse2`（feature_rule / expected / all：16 字节块内没对齐的独占、原子、acquire-release 访存，按 `FEAT_LSE2` 分；
用 `sem` 的 `mem_class` 筛这三类访存，条目里不出现任何机器代号）、`qemu-stxr-unaligned`（machine_exception / known_bug / qemu <= 9.2.1：
QEMU 对没对齐的 STXR 不报对齐故障，按机器分，“其余机器”一侧用 `when` 限定为没有 LSE2 的机器）、`qemu-strq-page-straddle-partial` 与
`qemu-ld1-page-straddle-partial`（machine_exception / pending_spec / qemu <= 9.2.1：跨过沙箱末尾的 128 位访存，QEMU 做了前半截）。
都是 QEMU 与真机的差异；真机之间对拍时一条也不会命中（2026-12-21 真机之间对拍，白名单文件还是空的）。

两类情况单独统计，不算分歧：

- **机器本来就不支持这条指令**：特性档案说这台机器没有该用例所需的特性时，结果必须是“未定义指令”（SIGILL、
  si_code = 1、PC 停在这条指令上、寄存器和沙箱都没动），这样的结果不参与分组。指令池的桶的成员按定义全都支持，不做这项判断；
  `faults` 桶里 Pi 4 上的 4 条 LSE 指令就是靠它归类的。
- **操作数寄存器重叠**：规范标为 CONSTRAINED UNPREDICTABLE、允许实现自选结果的组合（带回写的访存里目标寄存器等于基址寄存器、
  load pair 两个目标寄存器相同、独占存储的状态寄存器与数据或基址寄存器相同）。生成器让寄存器号互不相同，检查结果预期是 0 条。

下面是冻结基线 `cross/` 的历史记录。2026-12-18 六台机器的结果（成员、模板数见 `cross/buckets.md`）：

| 桶 | 成员 | 用例 | 结果 |
|---|---|---|---|
| `b01` | 全部 6 台 | 1417 | 一致 1417，分歧 0 |
| `b02` | 除 `pi-4b-4` 外的 5 台 | 677 | 一致 677，分歧 0 |
| `b03` | `zgc-9079`、`firefly-9057`、`firefly-9067` | 9 | 一致 9，分歧 0 |
| `b04` | `kunpeng920`、`firefly-9078` | 19 | 一致 19，分歧 0 |
| `faults` | 全部 6 台 | 23 | 一致 23，分歧 0；`pi-4b-4` 另有 4 次预期中的未定义指令 |

寄存器重叠的用例是 0 条。

2026-12-21 用第 2 版执行器重跑（`pi-4b-4` 离线，它在 `b01`、`faults` 里的结果还是 12-18 的旧格式，照样参与对拍）：

| 桶 | 带文件头的结果 | 旧格式结果 | 结果 |
|---|---|---|---|
| `b01` | 5 台 | `pi-4b-4` | 一致 1417，分歧 0 |
| `b02` | 5 台 | — | 一致 677，分歧 0 |
| `b03` | 3 台 | — | 一致 9，分歧 0 |
| `b04` | 2 台 | — | 一致 19，分歧 0 |
| `faults` | 5 台 | `pi-4b-4` | 一致 23，分歧 0；`pi-4b-4` 另有 4 次预期中的未定义指令 |

20 份新结果去掉文件头后与 12-18 的结果逐字节相同；文件头核对（机器代号、用例集哈希、条数）、内存记录与结果文件的一致性
全部通过；白名单没有命中（文件是空的）。寄存器重叠的用例仍是 0 条。

真机之间没有分歧，所以对拍工具的分歧路径没有真实数据可试，是用临时改过的结果文件副本验证的（2026-12-21，当时白名单还是旧格式）：单台机器的
一个寄存器不同（退出码 1、标出少数派或平票）、白名单正好覆盖（退出码 0、列出命中的条目与用例）、白名单字段不对口
（仍算未解释）、白名单写坏（直接报错）、文件头里的机器代号与文件名不符（直接报错）、内存记录与结果文件对不上（退出码 1、
列出用例）、两台机器写进内存的字节不同（逐字节列出偏移与两边的值）。

2026-12-24：`pi-4b-4` 用新版执行器补跑，`b01`、`faults` 里它的结果换成了新格式（去掉文件头后与旧结果逐字节相同）；
六个桶里真机和 QEMU 全部带文件头、带内存记录，逐字节比内存。六个桶重新对拍，退出码都是 0，结论与上面两张表相同
（当时 `b02`–`b05` 的报告与 12-21 的逐字相同）。`cortex-a720-9247` 还不是任何桶的成员，它试跑各个桶的结果和临时报告在
`runs/cortex-a720-9247/trial/`（7.4）；当晚动态分桶做好之后它进了桶，见下面的 `all7_smoke`。

同一天下午白名单改写成上面的格式，六个桶和 `cortex-a720-9247` 的六份试跑报告用新白名单重新对拍：退出码都是 0，一致与分歧的条数不变；
A720 在故障桶里按“有 FEAT_LSE2”一侧被 `unaligned-atomic-by-lse2` 解释，不再靠与 QEMU 的结果碰巧分到同一组。

新格式的判定先是用临时脚本核对了 36 项，晚上整理成了 **`tests/test_whitelist.py`**（入库）。它拿冻结的 `cross/faults`、`cross/b01` 和 A720 的试跑结果
做底，在临时目录里改结果文件、白名单、特性档案，逐个核对 `diff_results.py` 的判定：该解释的要解释掉，不该解释的必须算未解释，写坏了必须直接报错。
仓库里不放任何结果文件，临时目录跑完就删。不传参数时跳过依赖 QEMU `-cpu cortex-a76` 真实结果的那两项，其余照常跑：

```bash
python3 -I tests/test_whitelist.py                    # 69 项：通过 68，跳过 1
D=$(mktemp -d /tmp/el0_a76_XXXX) && cp -r cross/faults "$D"/ && rm -rf "$D"/faults/results
bash cross/qemu/run_qemu.sh --dir "$D" --cpu cortex-a76
python3 -I tests/test_whitelist.py --qemu-a76-result "$D"/faults/results/qemu-aarch64.bin     # 70 项全部通过
rm -rf "$D"
```

覆盖的检查（按带参数时的 70 项算）：正向 4 项（六机加 QEMU、再加上 A720、`b01` 八台）；QEMU 型号防呆 10 项（型号在档案里没有、没有 `.log`、
`.log` 两处型号对不上、档案里一个 QEMU 型号都没有、真机的结果旁边放着 QEMU 的 `.log`、QEMU 版本是否一致、`-cpu cortex-a76` 的真实结果对得上或对不上档案、
拿 `-cpu max` 的结果冒充别的型号时分歧不会被解释掉）；反例 13 项（有 LSE2 的 A720 却报 SIGBUS、同一侧的 QEMU 多变一个寄存器、UDF 多变一个寄存器、
新机器不在档案里、`where` 写反、档案把 QEMU 写成没有 LSE2、只有 STXR 一条上报了对齐故障、条目加了 `case` 或 `what` 之后只解释对口的用例）；
治理字段与 `sem` 10 项（每条都有治理字段、LSE2 条目按 sidecar 的 `mem_class` 筛、`sem` 收窄或换成别的字段后只解释对口的用例、
`sidecar` 缺失时直接报错、QEMU 版本在不在 `version_scope` 里）；档案里取值是未知的 1 项、档案写坏 3 项、白名单写坏 27 项（都直接报错，
其中治理字段 13 项）；没有白名单 2 项。

**`cross_campaigns/all7_smoke`**（2026-12-24 晚，七台真机加 QEMU `-cpu max`，QEMU 参与分桶）。索引在
[cross_campaigns/all7_smoke/buckets.md](cross_campaigns/all7_smoke/buckets.md)，输入记在同目录的 `campaign.json`。分出六个桶加 `faults`：

| 桶 | 成员（真机；每个桶都另有 QEMU） | 模板 / 用例 | 一致 | 分歧（全部由白名单解释） | 对应冻结基线里的桶 |
|---|---|---|---|---|---|
| `b_8a9d31e3` | 7 台全体 | 708 / 1417 | 1414 | 3（`udf-si-code`） | `b01` |
| `b_90d19185` | 除 `pi-4b-4` 外的 6 台 | 338 / 677 | 676 | 1（`udf-si-code`） | `b02` |
| `b_146a182e` | `zgc-9079`、`firefly-9057`、`firefly-9067`、`cortex-a720-9247` | 4 / 9 | 8 | 1（`udf-si-code`） | `b03` |
| `b_fd028415` | `kunpeng920`、`firefly-9078`、`cortex-a720-9247` | 9 / 19 | 18 | 1（`udf-si-code`） | `b04` |
| `b_f1292126` | `firefly-9067`、`cortex-a720-9247` | 17 / 35 | 34 | 1（`udf-si-code`） | `b05`：原先是 FTC862 单机独占，现在有两台真机 |
| `b_2d9ef37c` | `cortex-a720-9247` | 37 / 75 | 74 | 1（`udf-si-code`） | 新出现：只有 A720 支持的模板 |
| `faults` | 7 台全体 | 23 | 15 | 8（`unaligned-atomic-by-lse2` 6 条、跨页的 128 位访存 2 条）；另有预期中的未定义指令 4 次 | `faults` |

七个桶的退出码都是 0，**未解释的分歧 0 条**；合计有效对拍 2255 条，一致 2239，分歧 16。`faults` 里 A720 与 QEMU 同在“有 FEAT_LSE2”一侧，
故障用例 14–19 按白名单各自校验通过，两侧的取值都是从档案里自动读出来的。真机这一侧 30 次执行全部成功，A720 的六次都记着
`pin_cpu: 0,5-11` 和 `affinity: 执行器进程允许运行的 CPU 是 0,5-11`；它在五个指令池桶里 SIGBUS 是 0（LDAPUR / STLUR 的对齐没问题），
`faults` 里的统计（SIGTRAP 10、SIGBUS 1、SIGSEGV 12）与 QEMU 相同。可复现性：六台老机器和 QEMU 在这六个桶上的结果记录（去掉文件头）
与冻结基线逐字节相同，29 / 29 份；A720 的六份与下午的试跑结果逐字节相同。25 条 MTE 模板在档案里只有 QEMU `-cpu max` 列为支持
（CIX P1 板的硅片实现 `FEAT_MTE`，只是当前内核未编 `CONFIG_ARM64_MTE`，EL0 看不到，12.2），成员不足两个，没有出包
（2026-12-25 起这 25 条进了暂存队列，12.1）。生成器改成读 sidecar 之后（2026-12-25），用七台机器加 QEMU 在临时目录里重新生成了一遍这七个桶：
`cases.bin` 与 `cases_meta.jsonl` 逐字节相同，`all7_smoke/` 本身没有动（它里面的 `campaign.json` 记的仍是当时那份特性档案的哈希）。
`cortex-a520-9247` 入网后（7.5）用同样的七个 `cases.bin` 试跑过一遍，结果与成员一致；八台真机的新一轮对拍留给任务六的任务 6。

## 11. 参考模型对拍（qemu-aarch64）

多机一致只是弱判据：几台机器可能一起错。要判断一条指令算得对不对，还需要一个独立的参考模型。这里用 QEMU 的用户态模拟
`qemu-aarch64`（本机装的是 Debian/Ubuntu 的 `qemu-user-static`，9.2.1）。被测的仍是同一个执行器：`runner/` 的源码在一台目标机上
静态编译成 `cross/qemu/runner_el0.static`（本机是 x86，没有交叉编译器），本机就能直接跑同一份 `cases.bin`。结果文件的格式与真机
完全一样，不需要另写采集程序，交给 `diff_results.py` 和真机一起比即可。

QEMU 这一份探针（`cross/qemu/run_probe.sh`）用同一个静态编译的 `probe_hw` 在本机跑，产出某个 `-cpu` 型号的 `probe.json`；
加 `--profile` 就并入特性档案，键是 `qemu-aarch64@<型号>`。每个要用到的型号做一次就行（两个型号的输出和日志都带在 `cross/qemu/` 里）：

```bash
(
set -e
cd /home/asus/桌面/毕设——ARM模糊测试/el0_mvp
bash cross/qemu/run_probe.sh --cpu max --profile          # ① -cpu max：产出 cross/qemu/probe.max.json，并入档案（键 qemu-aarch64@max）
bash cross/qemu/run_probe.sh --cpu cortex-a76 --profile   # ② 换一个型号再探一次、并入档案（键 qemu-aarch64@cortex-a76）
)
```

之后让 QEMU 参与对拍的四个步骤（分桶、分发、本机跑 QEMU、对拍）就是第 10 节的命令块，不再重复。

QEMU 在结果里的机器代号是 `qemu-aarch64`，文件在桶的 `results/` 下（冻结基线里是 `cross/<桶>/results/`，新流程是 `cross_campaigns/<名字>/<桶>/results/`），
与真机的三个文件并列：`qemu-aarch64.bin`、`qemu-aarch64_mem.bin`、`qemu-aarch64.log`（日志的头三行记 CPU 型号、QEMU 版本和带 `-cpu` 的完整命令行）。
重复执行是安全的：`run_qemu.sh` 对已经有结果的桶默认跳过。下面几段的结果表说的是冻结基线 `cross/` 里的六个桶；新流程的结果见第 10 节的 `all7_smoke`。

**静态执行器怎么来的**（2026-12-21 在 `zgc-9079` 上做的；`runner/` 或 `common/` 的源码改了就要重做。2026-12-24 因为自检扩到 8 条重做了一次，
重编后六个桶在 QEMU 里的结果与之前逐字节相同）：

```bash
# 在目标机上（登录后在家目录下）
cd el0_mvp && rm -rf /tmp/el0_static_build && mkdir -p /tmp/el0_static_build/common /tmp/el0_static_build/runner &&
cp common/testcase.h /tmp/el0_static_build/common/ && cp runner/runner_el0.c runner/trampoline.S /tmp/el0_static_build/runner/ &&
(cd /tmp/el0_static_build && cc -O2 -g -Wall -Wextra -std=gnu11 -static -Icommon -o runner_el0.static runner/runner_el0.c runner/trampoline.S) &&
/tmp/el0_static_build/runner_el0.static --selftest

# 回到生成机（TARGET、PORT、SSH 的写法与第 5 节相同）
rsync -az -e "$SSH" $TARGET:/tmp/el0_static_build/runner_el0.static cross/qemu/ && chmod +x cross/qemu/runner_el0.static &&
$SSH -n $TARGET "rm -rf /tmp/el0_static_build"
qemu-aarch64-static cross/qemu/runner_el0.static --selftest
```

最后一条在 QEMU 里跑自检：54 项里有 1 项与真机不同，就是下面第一类的 `si_code`，其余都通过。

**静态探针怎么来的**（2026-12-24，同样在 `zgc-9079` 上，gcc 12.2.0；`probe/probe_hw.c` 改了就要重做，重做后把各个型号的探针重跑一遍。
源码没变时重编出来的文件哈希相同——2026-12-24 核对过，两次都是 `403bd169…`）：

```bash
# 在生成机上（TARGET、PORT、SSH 的写法与第 5 节相同；zgc-9079，gcc 12.2.0）
cd /home/asus/桌面/毕设——ARM模糊测试/el0_mvp
TARGET=cyl@cpufuzz.ddns.net; PORT=9079; SSH="ssh -p $PORT -o BatchMode=yes"
$SSH $TARGET "rm -rf /tmp/el0_probe_static && mkdir -p /tmp/el0_probe_static" &&
tar -C probe -czf - probe_hw.c | $SSH $TARGET "tar -C /tmp/el0_probe_static -xzf - && gcc -O2 -Wall -Wextra -static -o /tmp/el0_probe_static/probe_hw.static /tmp/el0_probe_static/probe_hw.c" &&
$SSH -n $TARGET "cat /tmp/el0_probe_static/probe_hw.static" > cross/qemu/probe_hw.static && chmod +x cross/qemu/probe_hw.static &&
$SSH -n $TARGET "rm -rf /tmp/el0_probe_static" && sha256sum cross/qemu/probe_hw.static
```

探针在 QEMU 里的结果（QEMU 9.2.1）：`-cpu max` 和 `-cpu cortex-a76` 都是读到 35 个槽位、SIGILL 29 个——7 个未定义编码，加 22 个 AArch32 的 ID 寄存器
（CRm=1 的 8 个，加 `ID_ISAR0`–`ID_ISAR6`、`ID_MMFR4`、`ID_MMFR5`、`ID_PFR2`、`ID_DFR1`、`MVFR0`–`MVFR2`；真机上后面这 14 个读出来是 0）。
QEMU 的 `/proc/cpuinfo` 是它自己仿出来的（MIDR 是 `0x000f0510` 一类的假值，条数跟宿主机 CPU 数），没有 sysfs 的 MIDR，所以 `cpu_topology` 的来源是 `cpuinfo`；
uname 也是透传宿主机的，档案里 QEMU 的“内核”一栏是宿主机的内核。推导出的特性：`-cpu max` 45 个（`FEAT_DGH`、`FEAT_WFxT` 只有 ID 寄存器说有，
`FEAT_PAuth` 只有 HWCAP 能判定），`-cpu cortex-a76` 11 个，与 `zgc-9079` 相同；`FEAT_LSE2` 一个有一个没有。

**QEMU 下探针退出码 1 的疑案**：2026-12-24 上午试过一次，静态编译的 `probe_hw` 在 `qemu-aarch64-static -cpu max` 下退出码 1、没有任何输出。
下午用同一份源码重编后复现不出来（退出码 0，输出完整），改成全量导出之后两个型号也都直接跑通。没有查到可确认的根因，也没有为此改任何代码。
2026-12-25 结案：不再追查，记为“未复现、新版已通过”（任务六 0.1 第 5 条）。

**CPU 型号**。默认 `-cpu max`，什么指令都支持，所以每个桶都能跑；要换型号用 `bash cross/qemu/run_qemu.sh --cpu <型号>`。
型号会影响结果：`-cpu cortex-a76` 没有 FEAT_FHM、FEAT_JSCVT，和树莓派 5 一样，跑 `b04` 会得到未定义指令；对齐相关的行为也随型号变
（见下面第二类差异）。换型号之后要先用同一个型号跑一遍 `cross/qemu/run_probe.sh --cpu <型号> --profile`（上面第一段），对拍工具才知道这个型号的特性；
不改的话，对拍工具看到 `.log` 里的型号在档案里没有，会直接报错（第 10 节“QEMU 的防呆”）。

**结果**（2026-12-21，QEMU 9.2.1，`-cpu max`）：

| 桶 | 用例 | QEMU 与真机一致 | QEMU 与真机不同 | 不同的原因（`cross/whitelist.jsonl` 里的条目） |
|---|---|---|---|---|
| `b01` | 1417 | 1414 | 3 | `udf-si-code` |
| `b02` | 677 | 676 | 1 | `udf-si-code` |
| `b03` | 9 | 8 | 1 | `udf-si-code` |
| `b04` | 19 | 18 | 1 | `udf-si-code` |
| `b05` | 35 | 34 | 1 | `udf-si-code` |
| `faults` | 23 | 15 | 8 | `unaligned-atomic-by-lse2` 5 条（故障用例 14、15、16、18、19）、`qemu-strq-page-straddle-partial` 1 条（用例 8）、`qemu-ld1-page-straddle-partial` 1 条（用例 10）；用例 17 由前一条解释 |

也就是说，指令池的 2157 条样本里有 2150 条 QEMU 与五台真机的寄存器、标志位、内存逐位一致，包括 `b05` 里 FTC862 独占的
SM3、SM4、SHA3、SHA512；剩下的 7 条是 UDF 用例，只差一个 `si_code`。`faults` 桶里另有 4 次预期中的未定义指令（`pi-4b-4` 没有 LSE），
与 QEMU 无关。每个桶的明细在各桶的 `diff.md` 里：“分歧明细”一节逐条列出 QEMU 与真机不同的字段，“白名单”一节列出每条分歧是哪个条目解释的。

**QEMU 与真机的差异，逐类对着规范查的结果**：

| 差异 | 出现在 | 结论 |
|---|---|---|
| 未定义指令的 SIGILL，`si_code` 不同：Linux 报 `ILL_ILLOPC`（1），QEMU 报 `ILL_ILLOPN`（2） | 每个 UDF 用例 | 与指令语义无关，只是两个“内核”的约定不同。依据：Linux v6.6 `arch/arm64/kernel/traps.c` 的 `do_undefinstr()`；QEMU v9.2.1 `linux-user/aarch64/cpu_loop.c` |
| 非对齐的 LDADD、CAS、LDXR、LDAR、STLR：真机 SIGBUS（对齐故障），QEMU 照常执行 | 故障用例 14、15、16、18、19 | **这六台真机是对的**。规范 `AArch64.UnalignedAccessFaults()`：没有 FEAT_LSE2 时独占访问只要不对齐就报对齐故障；QEMU 默认的 `-cpu max` 带 LSE2（`ID_AA64MMFR2_EL1.AT = 1`，2026-12-24 实读）。换成 `-cpu cortex-a76` 或 `neoverse-n1` 后这 5 条与真机一致。有 LSE2 的机器上照常执行也是对的：`cortex-a720-9247` 的结果与 QEMU 逐字节相同 |
| 非对齐的 STXR：真机 SIGBUS，QEMU 照常执行 | 故障用例 17 | **QEMU 的问题**：同样的型号下它对 LDXR 报对齐故障，对 STXR 不报。`-cpu max` 下这条已经归到上一类（QEMU 有 LSE2）；上一类管不到的型号才由单独的一条 `qemu-stxr-unaligned` 解释 |
| 跨页的 128 位 SIMD&FP 访问，后半截落在护栏页：两边都 SIGSEGV，但 QEMU 把前半截做了，真机一个字节都不动 | 故障用例 8、10 | **没判定**。规范 `AArch64.Mem[]` 把 8 字节对齐的 128 位访问拆成先后两次 64 位访问，字面顺序与 QEMU 一致；XML 里没有找到说真机“全不做”是否被允许的明文，留作待查。2026-12-24 有 LSE2 的 `cortex-a720-9247` 也是一个字节都不动，七台真机一致 |

这四类差异写成了 `cross/whitelist.jsonl` 的五条（第 10 节），每条带原因和依据。加上白名单后六个桶的对拍全部通过，退出码都是 0。

**这个参考模型能用来干什么**：

- 指令池样本（算术、浮点、SIMD、访存）：QEMU 的结果与真机逐位一致，可以当独立的裁判。真机之间出现分歧，或者某条指令只有一台机器支持
  （`b05` 就是），都拿 QEMU 的结果来比。
- 故障路径（信号、`si_code`、对齐检查、跨页访问）：QEMU 与真机有多处不同，还有一处判定不了，不能拿它当标准，这一块以规范和真机为准。
- 模板库里还有 3243 条模板没有任何一个成员（七台真机加 QEMU `-cpu max`）支持（见 `cross_campaigns/all7_smoke/buckets.md`）；
  档案里只有 QEMU `-cpu max` 列为支持的还有 25 条，全是 MTE 标签指令（12.1、12.2：CIX P1 板的硅片实现 `FEAT_MTE`，只是当前内核未编
  `CONFIG_ARM64_MTE`，EL0 看不到），没有别的机器可对拍，没有出包。QEMU 支持的指令里还有一大部分
  连它的桶都没出过，还没试过把它们也拿去和 QEMU 比。
- **QEMU 的 ID 寄存器不等于指令真的实现了**：`-cpu max` 的 `ID_AA64PFR1_EL1` 说有 FEAT_MTE2，但 LDGM、STGM、STZGM 在 9.2.1 里是未定义指令
  （板上真机同样未定义，7.5 的 MTE 执行探查）。这是参考模型的缺陷项，记在问题队列里（12.2），不写进白名单。
  拿档案里只有 QEMU 支持的模板去和 QEMU 比之前，要先确认它在那儿能跑。

## 12. 问题队列

查出来、但现在不解决的某一类问题，都记在这里，做法相同：**先用一个明确的机制把它隔离起来（不让它污染对拍结果，也不假装它不存在），
再写清楚现象、依据和要拿回来还差什么**。日后发现新的类型，照这个样子加一节；解决了的从队列里拿掉，在原来记它的地方写明结果。

> 单指令/多指令当前没有覆盖、但以后值得补测的特殊情况，另见 [待测特殊情况清单.md](待测特殊情况清单.md)；该清单不是 bug 列表，也不是任务排期，和本节的问题队列分开看。

### 12.1 有状态 / 配对指令暂存队列

**类别**：指令的结果依赖处理器里看不见的状态（密钥、监视器之类的），单条指令、单次执行的结果没有可比性，要配成对或者排成序列才有意义。

| 暂存的组（sidecar 里的 `suspend_group`） | 模板数 | 现在能跑的机器 | 挂起的理由 |
|---|---|---|---|
| `pauth`：引用 `FEAT_PAuth` 的整族 | 48 | 档案里只有 `cortex-a720-9247`、`cortex-a520-9247`（23 条能执行） | 结果依赖每个进程随机的密钥；有 FEAT_FPAC 的机器上校验类指令必然 SIGILL |
| `mte`：候选模板里引用 `FEAT_MTE` / `FEAT_MTE2` / `FEAT_MTE3` 的 | 25 | 档案里只有 QEMU `-cpu max`（CIX P1 板的硅片实现 `FEAT_MTE`，但当前内核未编 `CONFIG_ARM64_MTE`，EL0 不可见，档案记成“没有”，见 12.2） | **硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE` 致 EL0 不可见且缺少完整标签检查语义**。直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；证据位于 `runs/cortex-a520-9247/mte_probe/`。标签指令的行为依赖标签内存和内核的标签检查配置，要配成“写标签 → 读标签”的序列才有可比性（2026-12-25 按任务六 0.1 第 3 条显式挂起） |

**现象**（2026-12-24，`cortex-a720-9247` 入网摸底时查出，细节在 7.4）：

1. 引用 `FEAT_PAuth` 的 48 条模板里，23 条是单条就能执行的指令（PAC、AUT、XPAC 各寄存器形式加 LDRAA、LDRAB），23 条是分支和提示类
   （BLRAA、BRAA、RETAA、PACIASP、AUTIASP、PACIAZ、XPACLRI 等），2 条不是 EL0 指令（ERETAA、ERETAB）。
2. 能执行的那 23 条在 `cortex-a720-9247` 上分成两种表现：PAC 计算类正常执行，但结果依赖密钥——同一台机器、同一个核，换一个进程重跑
   15 条 PAC 指令的结果全变，所以跨进程、跨机器都比不了；校验类（AUT*、LDRAA、LDRAB）在这台机器上一律 SIGILL（`si_code = 2`），
   因为它实现了 FEAT_FPAC（`ID_AA64ISAR2_EL1.APA3 = 5`），规范 `Auth()` 里校验失败就调用 `AArch64_PACFailException()`，
   Linux 6.1.44 把它转成 SIGILL。用例里喂的是随机数据，校验必然失败。`paciasp` 加 `autiasp` 配成一对是能正常跑完的。

**MTE 这一组的现象**（2026-12-25，`runs/cortex-a520-9247/mte_probe/`，7.5）：硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE`，
致 EL0 不可见且缺少完整标签检查语义。直接试探显示 22 条 `FEAT_MTE` 模板在板子的 A720 核、A520 核上都能执行，结果与 QEMU `-cpu max` 一致；
3 条 `FEAT_MTE2`（LDGM、STGM、STZGM）板上与 QEMU 均未定义（只差 `si_code`）。证据位于 `runs/cortex-a520-9247/mte_probe/`。
它们此前没有进任何桶：内核没编 MTE，EL0 读到的 ID 字段是 0（第 6 节），档案里真机的 `FEAT_MTE` 因此是“没有”，成员只有 QEMU `-cpu max` 一个，
靠“成员不足两个”挡在外面。现在按任务六 0.1 第 3 条显式挂起，不再靠碰巧。

**现在的处理**：

- 挂起集合记在指令行为语义 sidecar 里（`data/instruction_semantics_v1.jsonl` 每条模板的 `suspend_group`；哪一族整族挂起、哪一族只挂候选模板，
  定义在 `gen/build_semantics.py` 的 `SUSPEND_GROUPS`）。筛选的第一步就把 `suspend_group` 不为空的模板挑出来，**不进任何机器的指令池，
  也不计入“本机特性不满足”**，各机的指令池大小与挂起前相比只少了这台机器本来能跑的条数
  （七台里只有 `cortex-a720-9247` 受 PAuth 影响：1136 → 1113；QEMU `-cpu max` 受 MTE 影响：1138 → 1113）。
  2026-12-25 之前这里是 `gen_single.py` 里的 `SUSPENDED_FAMILIES`（只有 `FEAT_PAuth`）。
- `gen/gen_buckets.py` 用同一个筛选函数，挂起的模板不参与分桶。
- 特性档案（`machines/hardware_profiles.md`）每台机器单列一行“暂存”，并写明这台机器本来能跑几条；`gen_info.json` 里记下
  `suspended`（组名、类别的名字、模板数、本机能跑的模板清单）。
- 挂起之后 `cortex-a720-9247` 重跑：2227 条，非 UDF 的 SIGILL 0 条；挂起前的那一版留在 `runs/cortex-a720-9247/before_fix/`。
- 要挂起新的一族：在 `SUSPEND_GROUPS` 里加一项，重新生成 sidecar，各机的 `profile` 与桶重跑，再在这里加一行。

**什么时候、怎样拿回来**（下面的做法是建议，做之前要用户定）：等同类问题攒够了，或者支持这类指令的机器多起来，一起专门做实验。大致要：

1. 执行器与生成器支持配对或序列（同一条用例里先 PAC 后 AUT，或者 `paciasp` / `autiasp` 一对），比较的是“校验通过 / 失败”这种与密钥无关的结果，
   而不是 PAC 的数值；
2. 把“校验失败是否触发异常”（FEAT_FPAC）当作机器的行为特性登记（规则表里加一条，第 6 节），结果按它分两侧比较；
3. 分支 / 提示类的 23 条需要多条指令的序列，排在多指令生成器之后。

### 12.2 其他待解决项

不是“有状态 / 配对”这一类，但同样先用一个机制隔离、记在这里：

| 事项 | 现在怎么隔离 | 依据 | 要拿回来还差什么 |
|---|---|---|---|
| 跨过沙箱末尾的 128 位 SIMD&FP 访存，后半截落在护栏页：QEMU 做了前半截，七台真机一个字节都不动，谁合规没有判定 | 白名单 `qemu-strq-page-straddle-partial`、`qemu-ld1-page-straddle-partial`（按机器分，两侧各写明预期；`status` 是 `pending_spec`） | 规范 `AArch64.Mem[]` 把这种访问拆成先后两次 64 位访问，字面顺序与 QEMU 一致；XML 里没有找到真机“全不做”是否被允许的明文（第 11 节） | 在规范里找到明文，或者拿到 Arm 的说明；在此之前故障路径不能拿 QEMU 当标准 |
| QEMU 对没对齐的 STXR 不报对齐故障（对 LDXR 会报） | 白名单 `qemu-stxr-unaligned`（“其余机器”一侧限定为没有 FEAT_LSE2 的机器；`status` 是 `known_bug`） | 2026-12-21、2026-12-24 实测，`-cpu cortex-a76` 下也是这样 | 换新版 QEMU 复测；仍然如此就向上游报告 |
| MTE 标签指令（25 条模板）：硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE` 致 EL0 不可见且缺少完整标签检查语义 | 暂存队列的 `mte` 组（12.1） | 直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；证据位于 `runs/cortex-a520-9247/mte_probe/`。Linux 里 `ID_AA64PFR1_EL1.MTE` 字段是 `FTR_VISIBLE_IF_IS_ENABLED(CONFIG_ARM64_MTE)`，板子的内核配置里没有这一项；内核仿真 ID 寄存器的规则见第 6 节 | 有一台能开 MTE 的真机（或内核）之后专门做实验：先确认 EL0 能不能分到带标签的内存、检查模式是什么；linux-user 的 QEMU 能不能当这一类的参考模型也还没验证 |
| 档案把“内核没有启用”的特性判成“没有”，而不是“未知”；`raw_id_regs` 字段名带 raw、记的却是内核仿真过滤后的可见值 | 推导规则不变（宁可漏、不可误报），在第 6 节、7.4 写明；现在只影响 MTE。文档里已写明 `raw_id_regs` 的实际语义；字段名不改、探针不重跑 | 同上一行；探针不读内核配置，也没有别的办法在 EL0 分开这两种情况 | **用户 2026-12-25 定：本轮不做**；以后把能力档案升级成三层（硬件 / 当前模式可见 / 执行器可测）时统一设计。`raw_id_regs` 待探针 schema 升级时再考虑加别名 |
| 【参考模型缺陷】QEMU `-cpu max` 的 ID 寄存器说有 FEAT_MTE2，LDGM、STGM、STZGM 却是未定义指令 | 只记在这里，**不写进白名单**（这 3 条在暂存队列里，没有出过包，也就没有实测过的分歧）；不改 `FEAT_MTE` 的 EL0 可见值，也不动 sidecar 的 `mte` 挂起组 | 7.5 的执行探查：板上与 QEMU 都是 SIGILL，`si_code` 板上 1、QEMU 2 | 换新版 QEMU 复测；仍然如此就向上游报告 |
| 规范字面与实测不一致：带 acquire / release 语义的访存（LDAR、STLR、LDAPR 一族）在 16 字节块内没有对齐时，没有 LSE2 的机器也报对齐故障 | 生成器给这一族对齐的地址（sidecar 的 `align_strict`）；故障桶里的用例 18、19 按 `FEAT_LSE2` 分两侧解释，与两侧的实测都相符。sidecar 的 `affected_by_lse2` 对 `acq_rel` 一族记真（按任务书口径与现有规则对齐，与实测一致），字面差异记在这一行 | 规范 2026-06、2026-09 两版的 `AArch64.UnalignedAccessFaults()`：`acqsc` / `acqpc` / `relsc` 分支只看 `SCTLR_ELx.nAA` 和 16 字节块，字面上与 `FEAT_LSE2` 无关；实测六台没有 LSE2 的真机和 QEMU `-cpu cortex-a76` 都报 SIGBUS，有 LSE2 的 CIX P1 板（A720、A520 两种核，7.4、7.5）和 QEMU `-cpu max` 照常执行 | 查 ARM ARM 正文对 LDAR / STLR 对齐要求的说法（伪代码与正文可能不一致），或者向 Arm 澄清；弄清之前按实测处理 |
| 现有生成器给“编号拆成两个位域”的寄存器分开分配编号，会同号相撞（第三个寄存器的编号拆成 `Rm` 加最高位 `M` 的按元素 SIMD 模板） | 无害：读在写之前，结果确定，各机器一致；已有的结果不动。`gen/insn_utils.py` 的 `check_insn` 能查出来（第 9 节） | 16422 条已有样本里 7 条（都是 `FMLS_asisdelem_RH_H`，目的寄存器与第三个寄存器同为 V14）。**2026-12-25 更正范围**：这样的模板全库 15 条、当前池里 3 条；此前写的“16 条”把 `M` 是方括号里元素下标一位的那些（模板库标成 `imm`，全库 43 条、池里 13 条）也算进去了，那一类不是寄存器号，用 llvm-mc 把这一位逐条翻转核对过（第 13.2 节） | **用户 2026-12-25 定：本轮不改**（任务 3–6 直接走 `gen/insn_utils.py`，不经过旧生成器的这条路径），保留记录；以后改生成器时把两个位域合起来分配 |
| `gen_buckets.py --naming number` 调用的 `existing_buckets()` 在文件里没有定义 | 不用那条分支（它只用于按旧编号重写冻结基线，本来就不该跑） | 2026-12-25 读代码时发现 | **用户 2026-12-25 定：本轮不改**，保留记录；要改的话补上这个函数，或者删掉 `--naming number` 选项 |
| 52 条 `feature_ast` 模板（全部引用 `FEAT_SME2`）会不会被误判 | 不用隔离：`gen_single.py` 的 `expr_feasible` 会求值；2026-12-25 核对十份档案共 520 次判定，全部是“缺 `FEAT_SME2`”，没有任何成员的指令池含它们 | 模板库的 `feature_ast` 字段（40 条另引 `FEAT_SME_I16I64`、12 条另引 `FEAT_SME_F64F64`） | —（已核对，留作记录；以后有支持 SME2 的机器时再验一次） |
| 白名单条目点名了模拟器，而这次跑的模拟器版本超出 `version_scope` | 对拍时只在报告里给注意，条目照常参与解释，不自动作废 | 保守策略：新版本里问题在不在没有验证过，作废与否该由人定 | **用户 2026-12-25 定：维持现状**（报告提示、不自动作废），暂不改动 |
| `LDAP1`、`STL1`（`FEAT_LRCPC3`）：旧的对齐名单漏了它们 | 已处理：sidecar 按规范的访问描述符构造函数判定，这两条 `align_strict` 为真 | `ASIMDAcqRel` 构造函数；没有一台成员的指令池含它们，已有用例不受影响 | —（2026-12-25 修好，留作记录） |
| 封板的模板库只记整条模板的 `required_features` 和方框上的约束，没有记规范解码段里“按位域取值才要求某个特性”的条件（FCVTZS (scalar, fixed-point) 的半精度形式 `immh IN {'001x'}` 要 FEAT_FP16，模板只写了 FEAT_AdvSIMD） | 已处理：sidecar 新增 `decode_undef`（规范解码段里全部 `EndOfDecode(Decode_UNDEF)` 条件，第 13.5 节），骨架池与调度脚本按成员的特性集逐条编码过滤。2026-12-25 Stage 2B 第一轮因此把 `fcvtzs h, h, #16` 发给了没有 FEAT_FP16 的 pi-4b-4，熔断后查明、修补、重跑 | 规范 `fcvtzs_advsimd_fix.xml` 的解码伪代码；全库 1570 条模板里这样的只有 FCVTZS 一条（`feats_part` 不在 `required_features` 里的只有它） | —（2026-12-25 修好，留作记录）。模板库本身不改，以后扩库时可以考虑把这类条件收进模板库 |
| 规范解码段里还有 72 条模板的条件没解析全（全在 sidecar 的 `unparsed` 状态里，池里 30 条）：两个位域之外的写法——位域比整数（`n == 31`）、`case` 表达式里的 UNDEFINED（独占 / 原子成对指令的 `Constraint_UNDEF`、FMOV 一族）、变量声明之后的条件、PAuth 的 `wback` 条件 | 不用隔离：这些都是与特性无关的条件（保留编码），带特性项的条件 0 条没解析；这些模板的保留编码只靠 `field_constraints` 加 llvm-mc 挡，Stage 2A 三次、Stage 2B 重跑里，除故意留着的 UDF 对照之外没有出过全机一致的 SIGILL，这些模板也没有一条用例非正常结束 | sidecar 文件头的 `decode_undef_unparsed_with_feats` 为空；骨架池 manifest 的 `decode_gates.templates_unparsed` 列着池里这 30 条 | 给 `gen/decode_gates.py` 补整数比较、`case` 表达式的求值；补了之后重跑 `tests/test_decode_gates.py` 的 R 组 |
| 鲲鹏 920（kunpeng920、firefly-9078）的 `FJCVTZS` 在现行规范下与规范不符（2017-12 版规范下一致）：输入是正的非规格化双精度数且 FPCR.FZ = 1 时，结果寄存器（0）和 FPSR.IDC 都对，但 NZCV 的 Z 位置 1；现行规范要求 0（A720、A520、QEMU 都是 0） |**用户 2026-12-25 定：不写进白名单、保留为待核实差异（不称“厂商已确认的 bug”）**。草案留在 `s2_boundary/whitelist_proposals.jsonl.parked`：文件名不以 `.jsonl` 结尾，调度脚本不会加载它，之后的对拍里这类分歧继续算未解释、照常触发回放。当初没有直接收的另一个原因：按现有白名单格式这条写得偏宽（一侧的预期写不出 Z 的值，也指代不了目的寄存器，只能把 x0–x30 全列上）。冻结的 `cross/whitelist.jsonl` 没动 | 现行规范 `shared_pseudocode.xml` 的 `FPToFixedJS`：`elsif sign == '0' && value == 0.0 && !IsZero(op[51:0]) then z = '0'`（2026-06、2026-09 两版相同）；`fjcvtzs.xml` 操作段 `PSTATE.<N,Z,C,V> = '0'::z::'00'`。**2017-12 版 Arm ARM 的伪代码在这个输入下给出 Z = 1，与两台鲲鹏一致；现行规范后来才加入 Z = 0 条件。**2026-12-25 Stage 2B 重跑里出过 4 条（回放 5 遍都是 DETERMINISTIC），定向实验 13 种输入只有这一种偏离、与 DN 位无关（`cross_campaigns/s2_boundary/diffs/2b-p2-r03-b_d1f70ac4/fjcvtzs_probe/`，`s2_boundary/report.md` 第 5.7 节）；联网没有查到公开勘误 | 查清规范从哪版开始加入 Z = 0 条件、为什么改，以及鲲鹏 920 是有意沿用旧规范还是已知勘误；再看厂商文档、openEuler 等内核源码、别的鲲鹏 920 板子或固件版本。确认前保持“按现行规范非一致、按 2017-12 版一致”的表述，不写进白名单 |

### 12.3 规范级前置条件排查清单（2026-12-24，只读）

对模板库做了一遍只读排查：非 SVE/SME、EL0、非分支、`pass_all`、至少一个成员（七台真机加 QEMU 两个型号）支持的模板共 1200 条，
其中 `is_system` 的 39 条本来就被筛选排除，剩下 1161 条 = 已挂起的 PAuth 23 条 + 其余 1138 条。按“结果是否依赖隐藏状态、系统计时器、
内存标签，是否必须前后配对”分类如下。**这一节只列清单，没有改任何筛选逻辑。**

| 类别 | 模板数 | 现在的状态 | 建议的分类 / 处理 |
|---|---|---|---|
| 随机数 `RNDR`、`RNDRRS` | 0 | 库里没有 | 以后扩库收录时归入“结果不确定”，不能进差分池（最多比“是否异常”） |
| 计时器、计数器、性能监视器的 `MRS`（`CNTVCT_EL0`、`PMCCNTR_EL0` 等） | 0 | 库里没有 | 同上，归入“依赖系统计时器 / 隐藏状态” |
| 缓存、指令缓存、TLB 维护（`DC ZVA`、`DC CVAC`、`IC IVAU`、`TLBI`） | 0 | 库里没有 | 以后收录时归入“维护类”：多数没有可见结果，`DC ZVA` 要单独设计 |
| `MRS`、`MSR`、`SYS`、`SYSL` 的通用模板 | 5 | `min_el` 是 `EL_CONDITIONAL`，被“min_el 不是 EL0”筛掉 | 保持 |
| 等待与事件：`WFE`、`WFI`、`WFET`、`WFIT`、`YIELD`、`SEV`、`SEVL` | 7 | `is_system`，已排除 | 保持（在 EL0 是否陷住取决于内核 / 虚拟化的配置，这里没有核实） |
| 屏障 `DMB`、`DSB`、`ISB`、`SB`；`CLREX`、`CSDB`、`DGH`、`HINT`、`BTI`、`NOP`；异常类 `SVC`、`BRK`、`HLT`、`DCPS1`–`3` | 16 | `is_system`，已排除 | 保持 |
| PAuth 的分支 / 提示 / 寄存器形式（`AUTIASP`、`PACIASP`、`XPACLRI` 等） | 13 | `is_system`，已排除 | 与 12.1 的暂存队列是同一族，保持，随 12.1 一起处理 |
| `AXFLAG`、`XAFLAG`、`CFINV`（FEAT_FlagM） | 3 | 被标成 `is_system`（pstate 组），一并排除 | 观察项：它们是纯寄存器 / NZCV 操作，结果确定，与已经在池里的 `RMIF`、`SETF8`、`SETF16` 同族。任务六 0.1 第 4 条定：这一轮不动，记入 V2 队列 |
| MTE 标签指令：`ADDG`、`SUBG`、`IRG`、`GMI`、`SUBP`、`SUBPS`、`LDG`、`LDGM`、`STG`、`STZG`、`ST2G`、`STZ2G`、`STGP`、`STGM`、`STZGM` | 25 | **已显式挂起**（2026-12-25，暂存队列的 `mte` 组，12.1）。此前在档案里只有 QEMU `-cpu max` 列为支持，靠“成员不足两个”没出包；CIX P1 板的硅片实现 `FEAT_MTE`，只是当前内核未编 `CONFIG_ARM64_MTE`，EL0 不可见（12.2） | 依赖标签内存与系统配置：等有能开 MTE 的真机再专门做实验 |
| 独占访问：`LDXR`、`LDAXR`、`LDXP`、`LDAXP`、`STXR`、`STLXR`、`STXP`、`STLXP` | 24（`all7_smoke` 里 32 条用例） | 在指令池里，各成员一致 | **配对指令**，单指令下不用处理：`AArch64_ExceptionReturn()` 里有 `ClearExclusiveLocal()`，每条用例结束的 BRK → 信号返回都清本地监视器，所以独占存储只走得到“失败”路径（能看到的 13 条状态寄存器全是 1，另 3 条写零寄存器）。“成功”路径要 `LDXR` → `STXR` 序列，留给步骤 2 |
| 无特权访存 `LDTR`、`STTR` | 4 | 在指令池里，各成员一致 | 不用处理：EL0 下 `AArch64_IsUnprivAccessPriv()` 返回 FALSE，就是一次普通的 EL0 访存 |
| PC 相对预取 `PRFM`、`PRFUM` | 4 | 在指令池里 | 不用处理：没有架构上可见的结果 |
| 字面量加载 `LDR`、`LDRSW` 的 `<label>` 形式、`PRFM <label>` | 9 | 在指令池里（`all7_smoke` 里 14 条用例） | 不用处理：生成器让 label 落在可读的代码页里 |
| 以 SP 为基址的访存；结果可以写 SP 的 `ADD` / `SUB` 立即数 | 147；4 | 在指令池里。`all7_smoke` 的 2232 条指令池用例里，写 SP 的 0 条、以 SP 为基址的 0 条，1 条把 WSP 当源操作数读 | 单指令下不用处理：`CheckSPAlignment()` 检查的是指令执行**前** SP 的值，每条用例开始时 SP 都是 16 字节对齐的。**步骤 2 做序列时要注意**：上一条把 SP 写歪、下一条以 SP 为基址访存，就会按 `SCTLR_ELx.SA0` 报 SP 对齐故障 |
| `LDAPUR`、`STLUR`、`LDAPR`（LRCPC2、LRCPC） | 6 | 对齐规则已处理（sidecar 的 `align_strict`，2026-12-25 之前是 `ALIGN_STRICT_GROUPS`） | 已处理 |
| `FCCMP`、`FCCMPE`、`FCSEL`（依赖 NZCV） | 9 | 执行器每条用例都灌入这条用例的初始 NZCV | 已处理 |
| CONSTRAINED UNPREDICTABLE 的寄存器重叠 | — | 生成器让寄存器号互不相同，对拍工具逐条检查（`all7_smoke` 里 0 条） | 已处理 |

规范依据出自 `ISA_A64_xml_A_profile-2026-09` 的 `shared_pseudocode.xml`（`AArch64_ExceptionReturn()`、`AArch64_IsUnprivAccessPriv()`、
`CheckSPAlignment()`）和 `ldtr.xml`。排查用的脚本是临时的，没有入库。

## 13. 阶段 2（M2）任务 3–6：骨架池、环境画像、差异回放、两阶段边界压测（2026-12-25）

对应《ARM功能性模糊测试，任务六（2）.md》的任务 3–6。各项数字、表格和熔断那一次的分析在 `s2_boundary/report.md` 第 5 节；
这里写做法、规则和复现命令。

### 13.1 一条用例是怎么来的

封板的模板库（只读）→ **骨架池**（离线生成，每条模板的非寄存器位域骨架）→ **环境画像**（骨架 + 配方 + 第几组环境 + 种子 → 888 字节 `TestCase`）
→ 推到各成员机器执行（tar over ssh、按连接表绑核），本机 QEMU 也跑一遍 → `gen/diff_results.py --json-out` 对拍 →
有未解释的分歧就立刻 **回放** 5 遍 → 追加一行 `batch_log.jsonl` → 删掉本地和全部目标机上的这一批大文件。
从头到尾都是确定性函数：同一阶段、同一种子、同一骨架游标生成的 `TestCase` 逐字节相同，跑完删掉的文件事后都能原样再生。

### 13.2 骨架池（任务 3）：`gen/build_skeleton_pool.py` → `s2_boundary/skeleton_pool/`

- 骨架 = 把寄存器位域清零之后剩下的 32 位编码（操作码、立即数、移位量、配置位），不存 888 字节的 `TestCase`。
  范围是 `ssh_targets.txt` 的 8 台真机加 `qemu-aarch64@max` 的并集 1113 条模板；按支持集合分成 6 个桶：
  `b_c3deb2a3` 708、`b_ea0a20ce` 338、`b_e7526744` 37、`b_e7d9a61e` 4、`b_d1f70ac4` 9、`b_01a18228` 17。
- 每条模板按非寄存器位域的取值组合数分三类：纯寄存器 518 条（1 条 boundary）、小位宽 353 条（不超过 64 种，全枚举成 boundary）、
  大位宽 / 耦合 242 条（boundary 取各位域的边界值做单因素展开加两个角点、耦合的截到 16 条；random 目标 200 条）。
  共 **53,856 条骨架（boundary 9,776、random 44,080）**；`skeletons.jsonl` 的 SHA-256 是 `e57aeb4b…`。生成一遍 4 秒，
  `python3 -I -B gen/build_skeleton_pool.py --check` 核对带在目录里的与重新生成的逐字节相同。
- 合法的判法：先过 `check_insn(policy="main")`（寄存器位填安全号 1、2、3…），再让 llvm-mc 解码（有输出、不是 `.inst`）。
  llvm-mc 拒绝 334 个候选（31 条模板）。两条可行性规则：访存偏移立即数 × 倍数不超过 0x3F00 字节（地址引擎要把基址反推回 64KB 沙箱），
  字面量加载的 19 位位移限定在可读的代码页里。没凑满 200 条 random 的 48 条模板照实记在 `underfilled_templates`。
- **寄存器编号被拆成两个位域时怎么取骨架**（`gen/insn_utils.py` 的 `split_bit`，位域一律以 `(start, width)` 为键）：
  1 位、且与某个寄存器位域首尾相接、名字是 `R<位域名>` 的才算寄存器号的一部分。按元素的 SIMD 三寄存器指令里第三个操作数占 `Rm`（16–19 位）加第 20 位 `M`：
  模板库把它标成 `reg_simd` 的，它是寄存器号的最高位（全库 15 条、池里 3 条，两个位域一起写）；标成 `imm` 的，它是方括号里元素下标的一位（全库 43 条、池里 13 条），
  不归并，取骨架时原样保留。2026-12-25 用 llvm-mc 把这一位逐条翻转核对过，没有例外。
  早先一版把两类都并进了寄存器号，等于悄悄改了元素下标；改正后重新生成，池子从 53,768 条变成 53,856 条——
  变的正是那 13 条模板的 boundary（`FMLA/FMLS/FMUL/FMULX_asisdelem_RH_H` 各 4 → 8 条，其余 9 条各 8 → 16 条），别的模板一条没变。
- 规范解码段的条件也过一遍（13.5 节）：实际一条骨架都没丢（保留编码早被 llvm-mc 挡住了）；
  只在部分成员上未定义的骨架照收，`manifest.json` 的 `decode_gates` 里记下在哪些成员上未定义（分桶避不开的只有 FCVTZS，见 13.5）。
  模板库 `reserved/` 组里故意留着的未定义对照 `UDF` 不在此列。

### 13.3 环境画像与配方（任务 4）：`gen/env_profiles.py`

纯函数模块。输入一条模板、它在 sidecar 里的记录、骨架池里的一条骨架、配方、第几组环境、种子；输出打包前的中间表示。

- 五类路由（自上而下首次命中）：A 严格对齐访存（atomic / exclusive / acq_rel / unknown）、B 普通标量与 SIMD 访存、
  C 非访存浮点 / SIMD、D 读标志位的整数（CSEL / CCMP / ADC 一族，看 sidecar 的 `reads_nzcv`）、E 其余整数。
- 两套固定配方：配方 I 12 组 = 8 边界 + 4 random（访存贴 4KB / 16KB 页边界与 64 字节缓存行边界、数据极值、FPCR / NZCV 扫描）；
  配方 II 10 组 = 6 边界 + 4 random。主轨 FPCR 固定 `0x02000000`（DN=1、FZ=0、RN），全员支持 FEAT_FP16 的桶才写 FZ16。
- 地址引擎：有效访问区间必须落在沙箱安全区 `[0x0100, 0xFF00)`，反推出来的基址和写回值也要在安全区里；SP 作基址或被写回时执行前后都要 16 字节对齐且在
  `[0x1000, 0xF000]` 里；都不满足时按确定性顺序回退，不随机乱选。数据极值靠 SplitMix64 的可逆性反解出让沙箱里某个 64 位字等于指定值。
- `tests/test_env_profiles.py` 34 项：路由与配方、端到端实例化 67,386 条用例 0 个错误、极值、FPCR / NZCV、地址引擎、确定性。

### 13.4 对拍的 JSON 输出与差异回放（任务 5）

- `gen/diff_results.py` 多了 `--json-out <路径>`（逐条分歧：状态、少数派 / 多数派、不同的字段、命中的白名单、风险标签、环境；
  逐条非正常结束；各机结束方式计数；异常计数）和可重复的 `--more-whitelist <路径>`（追加的白名单文件，id 不得与已有的一样）。
  12 个已有目录的 `diff.md` 与改动前逐字节相同，退出码不变。
- `gen/replay_diffs.py`：`--cases <桶目录> --diff <对拍 JSON> --machines <逗号分隔> --reps 5 --mem sparse --out <目录>`。
  把未解释的分歧抽成 `mini_cases.bin`，在参与的每台机器上各跑 5 遍（每次一个新进程），出 `replay_report.md`（每条的精确差异：哪个寄存器差几位、沙箱哪个字节差几位）
  和 `replay.json`。结论四种：DETERMINISTIC（各机每遍都稳定，机器之间分成同样的几组）、FLAKY、NOT_REPRODUCED（回放时各机一致）、NOT_RUN。
  目标机上每台机器一个子目录（A720 与 A520 在同一块板上、同一个文件系统）；结果文件核对之后才删目标机上的批次文件。
- **1-bit 篡改自证** `tests/test_replay_selfproof.py`（13 项）：把冻结的 `cross/b01` 复制到临时目录，在副本里篡改 QEMU 的结果——
  寄存器 1 条（case 3 的 `x26`，`0xAF066C5` → `0xAF066C4`）、沙箱内存 1 字节（case 53，偏移 `0x8000`，`0x81` → `0x80`，并按“执行器真的写出了这个字节”
  重算结果里的哈希）。核对：篡改前未解释 0 条；篡改后 `diff_results.py --json-out` 恰好多出这 2 条（字段分别是 `x26` 与 `mem`，少数派只有 QEMU）；
  回放 5 遍每台机器逐字节相同、只有 QEMU 与被篡改的原始结果不同、报告里印出的差异恰好各 1 位；命令行方式结论相同；临时文件清干净。
  离线 13/13；加 `--machines` 让 8 台真机参与回放也是 13/13。`cross/b01` 原件不动。

### 13.5 规范解码段的条件：sidecar 的 `decode_undef`（任务 6 熔断之后补的，`gen/decode_gates.py`）

- **起因**：Stage 2B 第一轮在 9 台公共桶 `b_c3deb2a3` 的第二批熔断——24 条 `fcvtzs h, h, #16` / `#8` 只有 pi-4b-4 报 SIGILL。
  规范 `fcvtzs_advsimd_fix.xml` 的解码伪代码写的是 `if immh IN {'000x'} || (immh IN {'001x'} && !IsFeatureImplemented(FEAT_FP16)) then EndOfDecode(Decode_UNDEF)`：
  半精度形式（`immh` 是 `001x`）要有 FEAT_FP16，pi-4b-4 没有，报 SIGILL 是对的；其余机器正常执行也是对的。
  封板的模板库只记了整条模板的 `required_features`（`FEAT_AdvSIMD`）和方框上的约束（`immh != '0000'`），这一条两边都没有；
  llvm-mc 是按全特性解码的，骨架池的合法性判据看不到它。这是 **sidecar 的缺口**，按任务书的红线补上、重跑，不写白名单提案。
- **做法**：`gen/decode_gates.py`（纯函数）解析每个 `<encoding>` 所在 `<iclass>` 的解码段，把全部 `EndOfDecode(Decode_UNDEF)` 的条件收下来
  （嵌套的 `if` 展平成合取，`else` 分支取反；`Decode_NOP` 不算；位域切片、拼接、两个位域相比都认），不认的写法抛 `Unsupported`、照实记成 `unparsed`。
  `gen/build_semantics.py` 把它写进 sidecar 每条记录的 `decode_undef`（条件原文、可求值的 AST、位域位置、`feats_all` / `feats_part` / `feats_extra`、`has_reserved`）。
  1570 条模板：没有这类条件 186、都有解析 1312、有解析不了的 72（位域比整数、`case` 表达式里的 UNDEFINED 这一类，都与特性无关）；
  **带特性项却解析不了的 0 条**；规范页写死的位与模板库 `mask` / `fixed` 对不上的 0 条。
  在每条模板自己的取值空间里归纳，**按位域取值才要求某个特性、而 `required_features` 里没有这个特性的全库只有 `FCVTZS_asisdshf_C` 一条**
  （同族的 SCVTF / UCVTF / FCVTZU 标量定点是 `pass_partial`，不在池里）。
- **用处**：骨架池（13.2 节）按它丢保留编码；`gen/run_s2_stages.py` 给每个桶过滤骨架——在这个桶任何一个成员的特性集下是未定义编码的骨架不发给这个桶
  （全部成员只有 `b_c3deb2a3` 受影响：FCVTZS 的 16 条半精度骨架，boundary 2、random 14），生成每条用例时再按实际编码复核一次，不为 0 就不发。
  过滤的明细在 `campaign.json` 的 `decode_gates` 和 `buckets.md` 里；`tests/test_decode_gates.py` 的 R 组、S 组拿真的数据核对并锁住这件事。
- sidecar 的 SHA-256 现在是 `03198c6a…`；除新增的 `decode_undef`（和文件头里的计数）之外，其余记录逐条没变，`--check` 通过。

### 13.6 两阶段压测（任务 6）：`gen/run_s2_stages.py` → `cross_campaigns/s2_boundary/`

- 抽样：Stage 2A 每条模板 2 条 boundary（第 0 条和最后一条）+ 第 0 条 random × 配方 I 的 12 组，8 台真机加 QEMU；
  Stage 2B 只有真机，Phase 1 每条模板的全部 boundary × 配方 I 的 12 组，Phase 2 按轮推进（每轮每条模板从 random 按游标取 5 条 × 配方 II 的 10 组），
  墙钟 45 分钟或累计 400 万条先到即停，预算在每批开始前查；游标和轮次记在 `s2_boundary/state.json`，`--resume` 接着跑。
- **QEMU 浓缩子集**：每条模板 min(2, boundary) 条 boundary × 配方 I 的 12 组，只有本机 QEMU 跑（实际 20,496 条——纯寄存器的 518 条模板只有 1 条 boundary，
  到不了 26,712 的上限），在后台线程里独立跑、不占真机的时间，与 Stage 2A 里同一批用例的真机结果逐条比。
  浓缩子集是 Stage 2A 的一部分（少了 random 那部分），同一条用例在两个批次里编号（`case_id`）不同、其余逐字节相同：
  Stage 2A 每批之后把各机结果签名和每条用例**去掉编号后的哈希**（`<桶>/s2a_sigs.json` 的 `tc_key`）存下来，子集按这个键对号；有一条对不上就整体判失败。
  2026-12-25 第一版按整条 `TestCase` 的哈希对号，编号一错位就对不上，20,496 条里漏比了 15,948 条、表里却显示“不同 0 条”；
  核对报告数字时发现，改成现在这样并把整条路径写进了测试（`--stage qemu-subset` 可以单独重跑）。
- 每批不超过 50,000 条：生成 → 推送执行 → 核对结果文件头 → 对拍 → 回放 → 记日志 → 删盘（熔断或 `--no-cleanup` 时保留现场）。
  熔断：一批的未解释分歧超过 20 条就停，保留这一批和 `replay_report.md`。
- 磁盘：批次跑完，本地和 8 台机器上的 `cases.bin`、`cases_meta.jsonl`、`bucket.json`、结果文件都删掉；目标机上每台机器一个子目录，取回结果时就删。
- 结果（全部表格在 `s2_boundary/report.md` 第 5 节）：Stage 2A 23,400 条，跑了三次、9 台机器的结果文件逐字节相同，分歧 36 条全部由白名单
  `udf-si-code` 解释，未解释 0。Stage 2B 重跑 597,888 条（Phase 1 117,288 加 8 轮半的 Phase 2，57 批，2,776 秒，预算到点停下），真机之间只有 4 条分歧，
  全是鲲鹏 920 上 `FJCVTZS` 的 Z 标志与现行规范不符、与 2017-12 版规范一致（12.2：**用户 2026-12-25 定：不写进白名单、保留为待核实差异**）；非 UDF 的 SIGILL、意外 SIGBUS / SIGSEGV 都是 0。
  每轮 55,650 条要 3–5 分钟，时间主要花在分发用例和取回结果上（执行器本身很快），45 分钟到不了 400 万条。
  第一轮熔断的记录留在 `cross_campaigns/s2_boundary/superseded_run1_2026-12-25T03/`。
- `--out-dir` 要在 `el0_mvp/` 里面（目标机上按同样的相对路径存放）；`--qemu-only` 只跑本机 QEMU，用来预跑。

### 13.7 测试

| 文件 | 项数 | 内容 |
|---|---|---|
| `tests/test_decode_gates.py` | 36 | 解码段条件的解析、求值、模板一级归纳；拿真的规范页、模板库、sidecar、骨架池核对；调度脚本按桶过滤；QEMU 浓缩子集按去掉编号的哈希对回 Stage 2A（含真跑本机 QEMU） |
| `tests/test_skeleton_pool.py` | 24 | 骨架池：范围与分类、每条骨架重新送 llvm-mc、可行性、可复现（加 `--pool-dir s2_boundary/skeleton_pool` 再核对带在目录里的逐字节相同） |
| `tests/test_env_profiles.py` | 34 | 环境画像与配方 |
| `tests/test_insn_utils.py` | 46 | `gen/insn_utils.py`（含拆位规则的 llvm-mc 翻转核对；任务七加的多指令序列 S 组 11 项，第 14 节） |
| `tests/test_gen_chain.py` | 12 | 多指令依赖链生成器（第 14.7 节） |
| `tests/test_insn_operands.py` | 41 | 操作数与寻址解析 |
| `tests/test_replay_selfproof.py` | 13 | 回放的 1-bit 篡改自证（加 `--machines` 让真机参与） |
| `tests/test_whitelist.py` | 69（+1 组） | 白名单治理字段；`--qemu-a76-result` 那一组不传就跳过 |

### 13.8 复现命令（都在 `el0_mvp/` 下执行）

```bash
python3 -I -B gen/build_semantics.py && python3 -I -B gen/build_semantics.py --check
python3 -I -B gen/build_skeleton_pool.py && python3 -I -B gen/build_skeleton_pool.py --check
python3 -I -B tests/test_decode_gates.py
python3 -I -B tests/test_skeleton_pool.py --pool-dir s2_boundary/skeleton_pool
python3 -I -B tests/test_env_profiles.py
python3 -I -B tests/test_replay_selfproof.py                 # 只用本机 QEMU；要让真机参与见下一行（需要 ssh-agent 提供密钥）
python3 -I -B tests/test_replay_selfproof.py --machines zgc-9079,kunpeng920,pi-4b-4,firefly-9057,firefly-9067,firefly-9078,cortex-a720-9247,cortex-a520-9247
python3 -I -B gen/run_s2_stages.py --stage 2a --qemu-only --out-dir /tmp/<目录>   # 预跑：只跑本机 QEMU
python3 -I -B gen/run_s2_stages.py --stage 2a                # 8 台真机 + QEMU（需要 ssh-agent 提供密钥）
python3 -I -B gen/run_s2_stages.py --stage 2b                # 45 分钟预算；QEMU 浓缩子集在后台
python3 -I -B gen/run_s2_stages.py --stage qemu-subset       # 只重跑 QEMU 浓缩子集，与最近一次 Stage 2A 的结果逐条比
```

## 14. 任务七（M2-a）：多指令依赖链生成器、序列级检查、Stage 3A（2026-12-29）

对应《ARM功能性模糊测试，任务七.md》。全部数字、表格、分歧台账和收尾核对在 `m2_chain/report_3a.md`；这里写做法、规则和复现命令。
冻结区（`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`、`cross/whitelist.jsonl`、`cross_campaigns/all7_smoke/`、`s2_boundary/`）
一个字节没动，骨架池只读复用。

### 14.1 一条链是怎么来的

骨架池（只读）→ 按桶分出的**独占池**（支持集合恰好等于桶成员的有效模板，锚点只能从这里取）与**公共池**（成员都支持的）→ 多指令主轨去掉 UDF 1 条与
独占访问族 24 条（有效活跃池 1088 条）→ `gen/gen_chain.py` 两阶段：**规划 + 材料化**（寄存器角色分配、每步选骨架、`check_insn(policy="main")`、
按成员的特性过解码段条件，与环境无关）→ 与 **8 组环境**逐一绑定（寄存器初值、FPCR、标志位、种子、访存锚点）→ `build_seq_ir` → `check_seq` →
`pack_seq_ir` → 888 字节 `TestCase`（`code[L]` 是 BRK #0）。每个 seq_ir 独立过 `check_seq`，某个环境过不了就按确定性的顺序把锚点挪到附近的合法点重验，
仍不过就整条链换随机数重新规划（最多 40 次）。同一种子生成的 `cases.bin` / `cases_meta.jsonl` 逐字节相同。

### 14.2 序列级检查：`gen/insn_utils.py` 的 `check_seq` / `build_seq_ir` / `pack_seq_ir`

`check_seq(seq_ir, templates_by_uid, semantics_by_uid, *, code_page_size=4096, code_base_offset)` → `(ok, errors)`，`code_base_offset` 是**必填**的关键字参数
（runner 的序言 8 字节，任务 0 核实；不给默认值 0，免得有人拿 0 当真值）。8 条不变量：长度 1–16；每步过 `check_insn(policy="main")`；没有 UDF /
独占访问族 / 暂存队列里的模板；各步的写 ∩ 基址 ∪ 变址 ∪ {SP} = ∅（回写寄存器自己的那次回写除外）；回写寄存器每条回写指令一个、用它之前没被写过、
不当基址 / 变址；访存落点与对齐——有效区间在 `[0x0100, 0xFF00)` 里，跨度取 sidecar 的 `access_bytes`、否则按指令类别推算、否则按 64 字节包络且 16 字节对齐；
PC 相对加载的落点 `code_base_offset + 4k + pc_imm` 在代码页里；初始 SP 16 字节对齐且在 `[0x1000, 0xF000]` 里。
`build_seq_ir` 与 `pack_seq_ir` 都调用 `check_seq`，有问题就拒绝打包。单指令 API 与测试完全兼容（`test_insn_utils.py` 35 → 46 项，`test_insn_operands.py` 41 项不变）。

寄存器角色（`reg_roles`）：SP 只读（初值 `sandbox + 0xC000`）；`base_regs` 2 个、`idx_reg` 1 个、`wb_regs` ≤ 2、`hot_x` / `hot_v` 各 4 个，偶数号的 X 在 X0–X28 里取，
基址 / 变址 / 回写三者互不相交。寻址模型：不回写的访存基址只能是 `base_regs[0]` / `[1]`，同一基址上要求对齐的访存偏移满足 `(off − ref) % align == 0`、
各步偏移与参考偏移之差不超过 0x1D00；绑定时 `base = 锚点 − ref`，所以每一步 `ea = 锚点 + (off − ref)`，锚点在环境里取。

### 14.3 四种模式（`gen/gen_chain.py --mode` 由桶配额决定）

| 模式 | 长度 | 做法 |
|---|---|---|
| `general_dep` | 6–16，2 个锚点 | 前半段至少 1 条慢指令（独占 / 原子 / acq_rel / 多寄存器访存），骨架 70% boundary / 30% random，读 45% 近距 RAW / 30% 远距 / 15% 热 / 10% 冷，写 75% 热 / 25% 冷且 25% WAW，每链 ≤ 2 条回写 |
| `stlf_chain` | 4–8，1 个锚点 | 写 → 读的别名对：exact / sub / partial 三类重叠按链序号分层（4 : 3 : 3），70% 双基址（`base_1 = (ea_store + delta) − imm_l`）/ 30% 同基址直连（`imm_l − imm_s == delta`，联合枚举能配上的 (写, 读, delta)） |
| `flag_chain` | 4–10，1 个锚点 | flag_set → flag_use 单元 ≥ 2 个，单元内 70% 近距 RAW，链首 ≥ 1 个锚点 |
| `cross_domain_chain` | 4–10，1 个锚点 | x_a → V 寄存器 → x_b → 消费 → 整数 的往返 ≥ 2 次（L = 4 时省掉末尾那条整数指令） |

配额（任务书 4.1）：b_c3deb2a3 800、b_ea0a20ce 500、b_e7d9a61e 100、b_d1f70ac4 120、b_01a18228 180、b_e7526744 300 = 2,000 条链；
逐桶模式配额相加为 `general_dep` 1,000 / `stlf_chain` 500 / `flag_chain` 252 / `cross_domain_chain` 248，实际生成按逐桶表执行；任务书 4.1 的合计行
写 251 / 249，与逐桶表不一致，以实际值为准。
`case_id = seq_id × 8 + env_idx`，`seed = sha256_u64(20261225, bucket_id, seq_id, env_idx)`。8 组环境：Env 0 整数极值、Env 1 浮点四通道极值、
Env 2 同 Env 1 的数据 + 舍入模式扫频、Env 3 FZ / FZ16（全员有 FP16 的桶才交替 FZ16）、Env 4 缓存行 / 页边界 + NZCV 扫频、Env 5–7 随机。
`KP920_WATCH_UIDS = {FJCVTZS_32D_float2int}` 固定：含它的链标 `contains_kp920_watch`，不进白名单也不排除。llvm-mc 只在全部生成之后调用一次做反汇编核对
（生成 2,000 条链 17.8 秒，llvm-mc 0.06 秒 / 2 次）。

### 14.4 Stage 3A：`gen/run_chain_3a.py` → `cross_campaigns/m2_chain_3a/` + `m2_chain/`

- 执行走 `gen/replay_diffs.py` 的 `run_remote` / `run_local_qemu`（`--mem none`，每台 1 遍；单指令的 `gen/run_buckets.py` 与 `cross/qemu/run_qemu.sh` 未改，
  它们默认 `--mem sparse`）。目标机上只推 `cases.bin` + `bucket.json`，路径 `~/el0_mvp/cross_campaigns/m2_chain_3a/<桶>/<机器>/`，取回结果后就删、空目录一路收掉；
  结果核对文件头（机器代号、条数、用例集哈希）与每条记录的 magic / case_id；已在 `results/` 里且核对无误的结果默认复用。
- 对拍：`gen/diff_results.py --whitelist m2_chain/empty_whitelist.jsonl`（空文件 = 不带白名单）。未解释的分歧分两类：(a) `contains_kp920_watch` 且少数派恰好是
  两台鲲鹏 920 → 每桶按 `seq_id` 均匀抽样回放；(b) 其余全部回放 5 遍（`--mem sparse`）。回放只用本轮参与的机器（`--qemu-only` 就只有 QEMU）。
  各机非正常结束的用例逐条列出信号与停在第几步；出现 SIGSEGV / SIGBUS / SIGILL 即闭环红线，脚本醒目提示并回放。
- 结果：16,000 条全部完整执行（35 个桶 × 机器组合、四种模式都是 100%），不带白名单对拍一致 15,999、分歧 1（b_d1f70ac4 case 19：鲲鹏 920 的 `FJCVTZS` Z 标志差异
  在链末级联，`out_nzcv` 唯一不同的字段，5 台 × 5 遍 DETERMINISTIC），(b) 类 0，提案 0（按用户 2026-12-25 的决定不写进白名单）。
  吞吐：A720 6,800–8,900 条/s，A520 2,250–2,350，QEMU（TCG）4,570–4,890 与 A76 / N1 同一量级，整轮约 28 秒。

### 14.5 兼容改动（单指令流程不受影响）

`gen/inspect_results.py`（`insn_count_of`；正常结束的判据 `pc_offset == 4 × insn_count`；能说出“第几步之后撞上 BRK”）、`gen/show_case.py`（多指令的来源标签、
代码页逐步打印并标锚点、序列不做“读进来的值核对”）、`gen/diff_results.py`（环境元数据带序列字段；寄存器重叠检查一节把序列单独计数 `chains`）、
`gen/replay_diffs.py`（报告的环境元数据加序列字段）。

### 14.6 偏离与决定

cross_domain_chain 的 L = 4 省掉末尾那条整数指令；flag_chain 在独占模板没有 flag_set / flag_use 的三个桶（b_01a18228、b_e7d9a61e、b_d1f70ac4）长度下限是 5；
idx_value 按链取一次；PC 相对加载只读“序言 + 本条序列”与页尾字面量池；STLF 中间的访存锚点只用 base_0；
STLF 的类别 / 基址模式按链序号分层；场景实际 212 MB（`cases.bin` 14.2 MB、元数据约 108 MiB、35 份结果文件约 89 MiB），任务书原估约 15 MB；
按实际保留、暂不压缩，之后再讨论是否压缩或改变入库方式。
`insn_utils.addressing()` 对 12 条 `], <imm>` 写法的 SIMD 多结构 nop 模板仍归为 base 形式（单指令兼容，没在原地改），`seq_ops` / `seq_mem` 按基址位的访问属性判定回写。

### 14.7 测试

`tests/test_gen_chain.py` 12 项：配额、`overlap_deltas`、小规模生成不起子进程、320 条用例的结构核对（编号、编码、锚点、双池、两类排除、角色、8 组环境的
FPCR / NZCV 规则）与“由元数据重建 seq_ir → check_seq → 重新打包逐字节相同”、确定性与换种子、`--no-llvm` 推算的 asm 与 llvm-mc 一致（99.7%，其余是别名写法）、
多指令序列的回放通路（本机 QEMU、`--mem sparse`）、足量 2,000 条链的配额 / 覆盖率 100% / 每链锚点数 / 依赖密度分层比例、本机 QEMU 真跑 16,000 条完整率 100%。

### 14.8 复现命令（都在 `el0_mvp/` 下执行）

```bash
python3 -I -B tests/test_insn_utils.py                      # 46 项
python3 -I -B tests/test_gen_chain.py                       # 12 项，约 40 秒；GEN_CHAIN_FAST=1 跳过足量那几项
python3 -I -B gen/gen_chain.py --emit cross_campaigns/m2_chain_3a        # 同种子逐字节相同；统计写到 m2_chain/gen_stats.json
python3 -I -B gen/gen_chain.py --emit /tmp/x --buckets b_d1f70ac4 --scale 0.1 --no-llvm --stats -   # 小规模试跑；不带 --stats - 会覆盖 gen_stats.json
python3 -I -B gen/run_chain_3a.py --qemu-only               # 只跑本机 QEMU；汇总写到 m2_chain/qemu_only/
python3 -I -B gen/run_chain_3a.py                           # 8 台真机 + QEMU → 对拍 → 分类 → 回放（需要 ssh-agent 提供密钥）
python3 -I -B gen/run_chain_3a.py --diff-only               # 结果都在 results/ 里了：只重新对拍、分类、回放
python3 -I -B gen/show_case.py --run cross_campaigns/m2_chain_3a/b_d1f70ac4 --case 19   # 看那一条分歧用例本身；执行后的差异看 diff_3a.md 与回放报告
```

## 15. 任务七（M2-b1）：元数据拆表、长跑编排器与 48,000 条真机试跑（2026-12-30）

对应《ARM功能性模糊测试，任务七（M2-b1）.md》。完整数据、表格、测试逐项结果和收尾核对在 `m2_chain_3b/report_3b1.md`；
本节写实现口径、关键数字和复现命令。冻结区（`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`、`cross/whitelist.jsonl`、
`cross_campaigns/all7_smoke/`、`s2_boundary/`）仍是一个字节没动。

### 15.1 元数据拆表和生成侧入口

`gen/gen_chain.py` 新增 `generate_batch()`，显式接收 `seq_id_start`、4 个整数 `mode_quotas`、累计 `start_anchor_uses` 和累计 `start_stlf_ordinal`，
只生成桶的一段连续流；一代文件写出 `cases.bin`、`seqs_meta.jsonl`、薄 `cases_meta.jsonl`。旧整桶 `--emit` CLI 和 M2-a 的单文件元数据路径保留。
`plan_stlf_chain` 的 STLF 分层序号改为读取累计 `stlf_ordinal`，不再用 `seq_id - quota[0]` 推算，批次边界不会重置分层。

- `seqs_meta.jsonl` 每条链一行，字段为任务书规定的链级字段；**不写 `asm`**，生成热路径不调用 `llvm-mc`。
- `cases_meta.jsonl` 每条用例一行：`case_id, seq_id, env_idx, env_profile, fpcr, seed, ea_anchor, tc_key`；实测最大单行 **176 字节**。
- `tc_key` 是 `(bucket_id, words, init_x, init_v, sp, nzcv, fpcr, mem_seed)` 的 canonical JSON 的 SHA-256 前 16 hex，不含 `case_id/seq_id`；
  每条用例都能从 `cases.bin` 重算通过。`ea_anchor` 取该用例第一条非 literal 访存的有效地址（literal 记代码页落点，无访存为 `null`）。
- `seqs_meta` 新增 `has_nzcv_reader_after_kp920`：链内含 `FJCVTZS` 且其后的步骤带 `flag_use` 标签时为真。
- `gen/meta_tables.py` 自动识别双表；`diff_results.py` 与 `replay_diffs.py` 通过它按 `seq_id` 合并。回放报告需要反汇编时才按 `words` 现场调用
  `llvm-mc`。旧单文件元数据原样读取，单指令和 M2-a 流程不受影响。

实测 48,000 条（6,000 条链）的元数据为：`seqs_meta` 6,169,266 B（5.88 MiB）+ 薄 `cases_meta` 8,396,874 B（8.01 MiB）= **13.89 MiB**；
3A 的 16,000 条厚元数据为 107.855 MiB。按每个用例的元数据字节数比，3B1 约为 3A 的 **1/23.3**；48,000 条按 3A 方式等比例外推约 323.6 MiB。
最大批 `r0001_b_c3deb2a3` 的本地原始峰值约 **89.41 MiB**（含 8 台真机 + QEMU 的 9 份结果），单机远端峰值 **17.72 MiB**。

### 15.2 `gen/run_chain_3b.py`：状态机、远端协议和测试钩子

默认输出 `cross_campaigns/m2_chain_3b1/`（已被 `.gitignore` 的 `el0_mvp/cross_campaigns/m2_chain_3b*/` 忽略），文件为 `state.json`（tmp → fsync →
`os.replace`）、`batch_log.jsonl`（每批只追加 1 行）、`batches/<batch_id>/`、`diffs/<batch_id>/`。默认 profile `provisional_3b1`、seed `20261229`、
2 轮 × 6 桶；每桶显式配额为：

| 桶 | 每轮链数 | 每轮模式配额（general / stlf / flag / cross） |
|---|---:|---|
| b_c3deb2a3 | 1,350 | 675 / 338 / 169 / 168 |
| b_ea0a20ce | 900 | 450 / 225 / 113 / 112 |
| b_e7526744 | 300 | 150 / 75 / 38 / 37 |
| b_01a18228 | 210 | 105 / 53 / 26 / 26 |
| b_d1f70ac4 | 120 | 60 / 30 / 15 / 15 |
| b_e7d9a61e | 120 | 60 / 30 / 15 / 15 |

批次号 `r{round:04d}_{bucket_id}`，7 个阶段为 `PLANNED → GENERATED → REAL_RUNNING → REAL_DONE → QEMU_QUEUED → QEMU_RUNNING →
QEMU_DONE / QEMU_FAILED → DIFFED → CLEANED`。`PLANNED` 保存 seq_id、配额、锚点/STLF 起点；`GENERATED` 保存 `cases_sha256`、`tc_keys_sha256`、
`cases_fnv1a64`、结束状态，并在同一个 state 写盘推进 `next_seq_id / anchor_uses / stlf_ordinal`。`--resume` 校验源码、模板库、语义 sidecar、特性档案、
骨架池 manifest 六个哈希；不一致时拒绝，除非显式 `--allow-hash-mismatch`。

- 远端严格使用 `<remote_base>/m2_chain_3b_work/<machine_id>/<batch_id>/`，A720/A520 同板各自隔离；取回并验头成功后立即清理远端，
  只删本机本批，空父目录才 `rmdir`。清理失败进入 `pending_remote_cleanups`，下一次循环或 `--cleanup-pending` 补清。
- 单机自动重试 2 次（共 3 次，间隔 3 秒）；最终失败置 `FAILED`、保留本批现场，`--resume` 不整批重跑，使用 `--repair-batch <id>` 只补故障/未完成机器。
- 本地批次清理是在对拍、分流和证据落盘之后删除 `batches/<batch_id>/`；`batch_log` 的 `elapsed_clean_s` 在原行内补写，不增加第二行。
- QEMU 由一个异步工作线程处理，`in_flight_qemu` 包含 REAL_DONE、QEMU_QUEUED/RUNNING/DONE/FAILED、DIFFED；上限 W=2。主线程在派发下一批真机前
  若 `len(in_flight) >= 2` 记录 `BACKPRESSURE_PAUSE`，等至少 1 批进入 CLEANED 后记录 `BACKPRESSURE_RESUME`。QEMU 失败重试共 3 次；用尽置
  `QEMU_FAILED`、不进行对拍/清理，`--resume` 可重试。
- `--stop-after <batch>:<checkpoint>` 支持 `after_gen`、`partial_real:<k>`、`before_diff`、`before_cleanup`；`--qemu-delay-sec`、`--mock-transport` 供测试。
  实际 48k 试跑另用了 `--stop-after-round 0` 在 Round 0 边界停机，新增 `--qemu-bench` 做独立 40k TCG 基准；`mock_small`、`mock_fuse`、`mock_total`
  是仅测试用 profile，不能用于生产配额。

### 15.3 三级分流、熔断与 `FJCVTZS` 口径

对拍用 9 方（全部真机 + QEMU）且不带旧白名单（`m2_chain_3b/empty_whitelist.jsonl` 为 0 字节）。差异先按 `(bucket_id, seq_id)` 聚合成独立链，
同一链的 8 个环境不重复计数：

- Tier 1：`contains_kp920_watch` 且少数派严格为该桶实际参测的鲲鹏 920 子集且差异字段严格只有 `{"out_nzcv"}`；只计数，不触发全量回放、不熔断。
- Tier 2：Tier 1 之外，链条含 FJCVTZS、少数派仍只有鲲鹏 920、差异扩散到 X/V/mem/FPSR、且 `has_nzcv_reader_after_kp920` 为真；每批最多抽 2 条独立链回放；
  不占主熔断，但单批超过 50 条独立链会停机。
- Tier 3：其余全部；全量抽取并回放，按唯一链同时维护单批和全局计数；默认 `--fuse-batch-limit 20`、`--fuse-total-limit 50`，严格大于才熔断。
  熔断后保留当前批本地目录和证据，状态记 `BATCH_LIMIT` / `TOTAL_LIMIT`，停止派发并返回非 0。

本次 48k 实跑：Tier 1 = **3 链 / 3 用例**（`r0000_b_d1f70ac4` 1 链、`r0001_b_d1f70ac4` 2 链）；Tier 2 = **1 链 / 1 用例**
（`r0001_b_d1f70ac4` case 771、`seq_id=216`，`FJCVTZS → CSEL → FCCMP → CSEL` flag 链）；Tier 3 = **0**。Tier 2 在 5 台机器上各回放 5 遍，
结果稳定且与原始结果一致，结论 **DETERMINISTIC**。没有触发熔断，`total_tier3_chains=0`；所有分歧仍按“现行 Arm ARM 与 2017-12 版差异”口径记录，
不称已确认厂商 bug，不恢复旧白名单，也没有新增指令族或 M3 反馈。

### 15.4 测试与 `W=2` 自证

新增 `tests/test_chain_3b.py` 共 **58 项**，全部通过；旧 8 套件合计 **274 项（273 通过、1 跳过）** 也全部通过。具体：

- R1 `partial_real:2`：中断时前 2 台 `REMOTE_CLEANED`、其余 `PENDING`，批次未完成；`--resume` 后前 2 台 `attempts` 仍为 1，其余补齐并 `CLEANED`。
- R2 `before_diff`：中断时 QEMU 和真机均已完成、无对拍日志；`--resume` 不重跑，`batch_log` 1 行，最终清理完成。
- R3 `before_cleanup`：中断时 `DIFFED`、日志 1 行、批次目录保留；`--resume` 后 `qemu_attempts` 与 `diffed_at` 不变，仍只有 1 行日志，仅补本地清理。
- R4 轮次边界：Round 0 停后 `--resume` Round 1，对照无中断连续两轮，Round 1 全部 6 桶 `cases.bin` SHA-256、最终 `anchor_uses` 与 `stlf_ordinal` 一致。
- R5 切片：同一桶同一 `seq_id` 区间，连续流切片与独立批次生成逐字节一致；`stlf_ordinal` 不重置；薄 `cases_meta` 最大行 176 B。
- W=2：4 个连续小批次 + `--qemu-delay-sec 0.6` + mock 真机 0.05 s，真实出现 `BACKPRESSURE_PAUSE/RESUME`，max in-flight = 2，4 批全部 CLEANED，
  `tc_key` 校验全通过。单机重试、按机补跑、同板路径隔离、清理失败 pending/补清、QEMU 第 1/2/3 次失败和 `--resume` 重试也逐项通过。
- 三级分流测试：25 Tier1 + 5 Tier2 + 20 Tier3 计数正确；单链 8 环境只算 1 链；单批 21 Tier3 进入 `BATCH_LIMIT`（保留现场、非 0），
  3 批各 10 条 Tier3 用 `--fuse-total-limit 25` 在第 3 批进入 `TOTAL_LIMIT`。

### 15.5 48,000 条真实试跑

正式运行使用 8 台真机 + 本地 QEMU，`--mem none`；主运行和 QEMU 全量都不使用回放/内存记录，Tier 2 回放使用 `--mem sparse`，5 遍。结果：

- 12 批、6,000 条链、48,000 条用例，全部 `CLEANED`，`finished=true`，无机器 `FAILED`、无 `QEMU_FAILED`、无硬熔断；每个用例在参测机器上产生
  358,560 份结果记录，完整执行率 **100.00%**，各批 `full_exec_rate=1.0`。
- 两次实弹 `--resume`：Round 0 用 `--stop-after-round 0` 跑完 6 批并检查 8 台远端清空；第一次 `--resume --stop-after
  r0001_b_e7d9a61e:partial_real:2` 启动 Round 1，最后一批前 2 台（`zgc-9079`、`firefly-9057`）为 `REMOTE_CLEANED`、其余 3 台 `PENDING`；
  去掉 stop-after 再 `--resume` 跑完剩余机器、QEMU、对拍和清理。离线连续生成两轮的 12 个 `cases.bin` 哈希和最终 `anchor_uses/stlf_ordinal` 全部一致。
- 阶段耗时合计：生成 77.678 s、推送 66.463 s、真机墙钟 52.026 s（机秒执行 101.601 s）、取回 33.239 s、QEMU 11.029 s、对拍+分流 21.661 s、
  清理 0.677 s；三次实弹调用墙钟合计 **138 s**（Round 0 66 s + 首次 resume 67 s + 收尾 5 s），端到端 347.83 条/秒。
- 正式运行 **没有触发 W=2 背压**：QEMU 全量总耗时 11.03 s，快于真机阶段 52.03 s，12 次 `BATCH_QUEUED` 的在途数都是 1，`max_in_flight=1`；
  W=2 路径由 15.4 的测试用人工延迟验证。
- A720/A520 在最大桶 `b_c3deb2a3` 上：Round 0 A720 5,756.9、A520 2,059.1 cases/s；Round 1 A720 5,535.6、A520 2,133.5；
  相对任务书给的 3A 基线 8,433 / 2,322，A720 下降约 32–34%，A520 约 8–11%。远端目录已证明隔离；建议 M2-b2 放大前保留同板错峰传输能力，
  先做同负载的同开/错开受控 A/B，再决定是否把错峰设为默认。

### 15.6 覆盖、配额与目标规模外推

- 最终唯一模板 **1,088 / 1,088（100%）**；唯一相邻模板对 **42,722**；模式累计 general 3,000 / stlf 1,502 / flag 752 / cross 746；
  STLF 重叠 exact 601 / sub 452 / partial 449，双基址 1,051 / 同基址 451。
- 模板覆盖在 Round 0 的 `b_d1f70ac4` 结束时已经到顶；Round 0 新增 22,092 对，Round 1 新增 20,630 对（-6.6%）。逐桶 Round 1 仍每链约 6.8–6.9 个新对，
  `b_c3` / `b_ea` 的对/秒最高，`b_d1` / `b_e7` 较低但小桶承担 FJCVTZS 采样和稀疏模式覆盖；当前数据不支持大幅改写 45/30/10/7/4/4 临时配额。
- 以 48k / 138 s 线性外推：200 万条约 1.60 h，500 万条约 3.99 h；累计磁盘周转量（GB）分别为 2.38 / 12.43 / 22.26（控制机生成 / 控制机结果 / 8 台真机远端）
  与 5.96 / 31.08 / 55.64。当前控制机根分区约 607 GB 可用，`/tmp` tmpfs 约 6.1 GB；500 万级试跑应把结果放本地磁盘，不要全部压在 `/tmp`。

### 15.7 40,000 条 QEMU TCG 基准

在 `/tmp/el0_qemu_tcg_bench/` 生成 5,000 条 `b_c3deb2a3` 链 × 8 环境 = 40,000 条，单进程 `qemu-aarch64-static -cpu max`、`--mem none`、
`/usr/bin/time -v`，测完临时目录删除：

| 单批大小 | 用时 s | cases/s | 相对 10k | 峰值 RSS |
|---:|---:|---:|---:|---:|
| 10,000 | 2.151 | 4,649.0 | — | 28,724 KB |
| 20,000 | 4.252 | 4,703.7 | +1.18% | 48,228 KB |
| 40,000 | 8.332 | 4,800.8 | +3.27% | 79,012 KB |

吞吐没有随批大小退化，40k 峰值 RSS 约 77.2 MiB。建议 M2-b2 单批上限可先按 40,000 条设计；结论只覆盖 `b_c3` 的 TCG，不外推到其他桶或真机阶段。

### 15.8 收尾与复现命令

`machines/cross_frozen.sha256` 复核 **116 / 116**；8 台目标机 `m2_chain_3b_work/` 与回放临时目录均无残留，`/tmp` 无 `el0*`，本地
`/tmp/el0_qemu_tcg_bench/` 已删。最终状态、日志和回放证据在 `m2_chain_3b/evidence/`；原始 `cases.bin`、批次元数据和各机结果 `.bin` 均已从试跑输出删除。
本次没有启动 M2-b2、P/Q 或 M3。

在 `el0_mvp/` 下：

```bash
python3 -I -B tests/test_chain_3b.py                       # 当前 98 项（M2-b1 58 + M2-b2 新增 40），无 SSH
python3 -I -B tests/test_whitelist.py                      # 69 项（68 通过 / 1 跳过）
python3 -I -B tests/test_insn_utils.py                     # 46 项
python3 -I -B tests/test_gen_chain.py                      # 12 项，含 16,000 条本机 QEMU
python3 -I -B tests/test_replay_selfproof.py               # 13 项

# 真实 48k（需要 ssh-agent / 连接表；默认输出 cross_campaigns/m2_chain_3b1/）
python3 -I -B gen/run_chain_3b.py --profile provisional_3b1 --seed 20261229 --stop-after-round 0
python3 -I -B gen/run_chain_3b.py --resume --stop-after r0001_b_e7d9a61e:partial_real:2
python3 -I -B gen/run_chain_3b.py --resume

# 独立 40,000 条 QEMU TCG 基准（临时目录测完删除）
python3 -I -B gen/run_chain_3b.py --qemu-bench

# 无 SSH 的小规模状态机试跑：profile mock_small 只用于测试
python3 -I -B gen/run_chain_3b.py --out-dir /tmp/m2b1_smoke --profile mock_small \
  --buckets b_d1f70ac4 --rounds 1 --mock-transport --retry-delay 0
```

完整结果和每批明细见 `m2_chain_3b/report_3b1.md`、`m2_chain_3b/evidence/final_batch_log_3b1.jsonl`、`final_state_3b1.json` 与
`m2_chain_3b/evidence/replay_3b1_r0001_b_d1f70ac4/replay_report.md`。

## 16. 任务七（M2-b2）：自动配额、位图覆盖、Tier 2 限流与 5,040,000 条长跑（2026-12-30）

对应《ARM功能性模糊测试，任务七（M2-b2）.md》。完整数据、逐项证据与 Tier 3 详证在 `m2_chain_3b/report_3b2.md`；
小体积证据在 `m2_chain_3b/evidence_3b2/`（8.0 MB，只含 state/batch_log/coverage/milestones/ledger/events + 全部 `diffs/`）。
冻结区、旧白名单、M2-c / P/Q / M3 均未动。正式输出 `cross_campaigns/m2_chain_3b2/` 已由 `.gitignore` 的 `m2_chain_3b*/` 忽略。

### 16.1 相对 M2-b1 的 4 项加固与测试

- **自动配额**：`--quota-profile auto_sqrt_v1` 从运行时独占池 `n_i` 算 `sqrt` 权重，Water-filling 保底与 Hamilton 最大余数法取整；
  模式配额 50/25/12.5/12.5 同法取整；单批超过 `max_batch_cases/8` 链时切 `_p00/_p01`，seq_id/anchor_uses/stlf_ordinal 跨子批续接。
- **位图覆盖**：`coverage_uids.json`（M=1,088）、`coverage_pairs.bin`（147,968 B = `ceil(1088²/8)`）、轻量 `coverage_state.json`
  （`template_hit_counts[M]` + `applied_batches` + 模式/STLF）；`applied_batches` 幂等；旧 B1 coverage 可迁移。锚点快照删除，
  `compacted=true`，`state.json` 紧凑写入；`real_machines` / attempts / cases_sha256 保留。
- **Tier 2 限流与低盘**：`--tier2-batch-replay-cap`（默认 2，正式 1）、`--tier2-global-replay-cap`（默认 20），41 条 Tier 2 全部入
  `tier2_ledger.jsonl`，20 条回放；达到全局 20 时 `TIER2_REPLAY_CAP_REACHED` 只写一次。启动/`--resume`/每满 interval 轮做本地+7 个
  唯一 SSH 主机磁盘检查（A720/A520 同主机只查一次）；低盘 `LOW_DISK_GUARD` 退出码 2，等待在途 CLEANED；硬熔断退出码 3。
- **里程碑**：`--milestone-every`（默认 5），每 5 整轮 + 最终 Round 62 追加并打印 `MILESTONE`；本次 13 行。
- **测试**：`tests/test_chain_3b.py` **98 / 98 通过**（原 58 + 新增 5 组 40 项：auto/位图/瘦身/Tier 2 cap/低盘）；
  旧 8 套件 **273 通过 / 1 跳过**；共 **371 通过 / 1 跳过**。原 58 项运行 helper 加了 `--min-local-free-gib 0` 以避免 `/tmp` tmpfs
  6 GiB 误触低盘，生产默认仍 10.0；断言未放宽。冻结区 **116 / 116 OK**。

### 16.2 自动配额实际结果

| 桶 | `len(exclusive_pool)` | 占比 | 每轮链/用例 | 模式配额（general/stlf/flag/cross） |
|---|---:|---:|---:|---|
| `b_c3deb2a3` | 683 | 43.76% | 4,376 / 35,008 | 2,188 / 1,094 / 547 / 547 |
| `b_ea0a20ce` | 338 | 30.78% | 3,078 / 24,624 | 1,539 / 769 / 385 / 385 |
| `b_e7526744` | 37 | 10.18% | 1,019 / 8,152 | 510 / 255 / 127 / 127 |
| `b_01a18228` | 17 | 6.90% | 690 / 5,520 | 345 / 173 / 86 / 86 |
| `b_d1f70ac4` | 9 | 5.02% | 502 / 4,016 | 251 / 125 / 63 / 63 |
| `b_e7d9a61e` | 4 | 3.35% | 335 / 2,680 | 167 / 84 / 42 / 42 |
| **合计** | 1,088 | 100.00% | **10,000 / 80,000** | 5,000 / 2,500 / 1,250 / 1,250 |

最大桶 4,376 链 ≤ 5,000 链/批，因此 **63 轮全部单批，无子批切分**：378 批 / 630,000 链 / 5,040,000 用例。

### 16.3 5,040,000 条正式长跑

- **结果**：63 整轮、378 批、630,000 链、5,040,000 用例全部完成；`finished=true`、`stop_reason=null`、`fuse_reason=null`；
  378 批 `full_exec_rate` 全 1.0，完整执行率 **100.00%**；真机 + QEMU 共 **37,469,880** 份结果记录
  （真机 32,429,880 + QEMU 5,040,000）。未触发硬熔断、低盘、旧白名单。
- **墙钟与吞吐**：2026-12-30 17:00:57–21:48:07，连续 **17,229.1 s（4 h 47 min 09 s）**，端到端 **292.53 cases/s**。
  真机整体 **3,602.29 cases/s**（B1 3,056.66，+17.85%），QEMU **4,652.45 cases/s**（B1 4,352.16，+6.90%）；
  端到端低于 B1 的 347.83，原因是生成占 54.2%、Round 10 主机 I/O/内存尖峰（单批生成 664 s vs 常态 56–64 s）及 A520 故障空档。
  剔除主机尖峰（约 10 min）和故障空档（约 5 min）约 4 h 32 min。阶段合计：生成 9,332.7 s、真机墙钟 7,044.8 s
  （机秒执行 9,002.6 s）、QEMU 1,083.3 s、对拍+回放 1,518.5 s、清理 71.9 s。
- **W=2**：本次 `max_in_flight=1`，378 次 `BATCH_QUEUED` 的在途数全为 1，`BACKPRESSURE_PAUSE/RESUME` **0 次**；W2 路径仍由离线测试强制验证。
- **故障恢复**：20:08:28 A520 在 `r0043_b_e7526744` 遇到取回 gzip 失败和 DNS 瞬断，2 次 `REAL_RETRY` 后 20:08:35 `REAL_FAILED`（退出码 1）；
  排查目标机可登录、磁盘 20 GiB、A720 已 `REMOTE_CLEANED` 后，20:13:15 用 `--repair-batch r0043_b_e7526744` 仅补 A520，
  10 秒完成；20:13:32 `--resume` 从 Round 43 跑到 62。未删除任何已完成轮次，无 `pending_remote_cleanups`、无 QEMU 重试/失败。
  `--resume` 重走了已完成轮次的历史磁盘检查（只读、全部 ok）；这是后续可优化的点。
- **体积**：最终 `state.json` **916,011 B（<1 MB）**、`coverage_state.json` **13,169 B（<50 KB）**、`coverage_pairs.bin` **147,968 B**；
  `batch_log` 396,738 B、`events` 276,625 B、`tier2_ledger` 10,028 B、`progress_milestones` 5,988 B；`batches/` 为空；
  `diffs/` 21 个 (20 Tier 2 + 1 Tier 3) 约 6.2 MB。

### 16.4 覆盖曲线

- 模板在 Round 0 已到 **1,088 / 1,088（100%）**；之后没有新模板。唯一相邻模板对 **1,056,585**（B1 42,722）。
- 每 5 轮累计对：r4 273,813 → r9 455,616 → r14 589,500 → r19 692,614 → r24 773,750 → r29 838,502 →
  r34 891,031 → r39 934,163 → r44 969,806 → r49 999,365 → r54 1,024,443 → r59 1,045,455 → r62 1,056,585。
  近 5 轮新对/链从 5.4763 单调降到 0.3813（r62 的 19,063 对/50,000 链）。
- 模式累计：general 315,000 / stlf 157,500 / flag 78,750 / cross 78,750；STLF 重叠 exact 62,999 / sub 47,253 / partial 47,248；
  双基址 110,248 / 同基址 47,252。

### 16.5 全量分歧与新的 Tier 3

- **Tier 1**：210 链 / 210 用例，全部 `b_d1f70ac4`（62/63 批，每批 1–11 条；r0031 为 0），仅 `out_nzcv`；不回放、不熔断。
- **Tier 2**：41 链 / 41 用例，全部 `b_d1f70ac4`（34 批，7 批各 2 条）；全量入 ledger；实际回放 **20 链**，
  20/20 **DETERMINISTIC**；`r0038_b_d1f70ac4` 19:46:19 触达全局 cap 20（`TIER2_REPLAY_CAP_REACHED` 一次），其余 21 链仅入账未回放。
- **Tier 3**：**1 链 / 8 用例**，`r0020_b_ea0a20ce`、`seq_id=62749`、`mode=general_dep`、`contains_kp920_watch=false`，
  **不含 FJCVTZS**。7 台真机为多数派、QEMU 9.2.1 单独为少数派；差异字段 `mem / x20 / v3 / v29`；8 个用例各 5 遍全部
  **DETERMINISTIC**。回放报告：`cross_campaigns/m2_chain_3b2/diffs/r0020_b_ea0a20ce/replay_report.md`
  （证据同名路径）。定位线索显示 QEMU 的 `v29` 全 1，而 7 台真机与按初始 `v1` 手算的 `BIT` 结果一致；该差异已原样留档，
  **未写白名单、未称已确认 bug，交用户定性**。无 Tier 3 硬熔断（单批/累计均 1）。

### 16.6 收尾与复现

- `cross/` 冻结清单 **116 / 116 OK**；8 台目标机 `~/el0_mvp/m2_chain_3b_work/` 与 `/tmp/el0*` 均无残留；`df -h /home` 全部正常，
  pi-4b-4 为 **5.3 GiB 可用 / 81%**（全程最低 5.253 GiB，未触低盘）；本地 `batches/` 为空；临时 ssh-agent 已关闭，未碰系统 agent。
- 证据：`m2_chain_3b/evidence_3b2/`（8.0 MB，8 个文件 + 全部 21 个 `diffs/`）；原始输出 `cross_campaigns/m2_chain_3b2/` 不入库。
- 正式命令（在项目根执行；本次实际使用任务书 3.1 的写死参数，`--min-bucket-share`/`--milestone-every` 走默认 0.02/5）：

```bash
python3 el0_mvp/gen/run_chain_3b.py --out-dir el0_mvp/cross_campaigns/m2_chain_3b2 \
  --quota-profile auto_sqrt_v1 --round-chains 10000 --max-batch-cases 40000 --target-rounds 63 --seed 20261230 \
  --fuse-batch-limit 20 --fuse-total-limit 50 --tier2-batch-replay-cap 1 --tier2-global-replay-cap 20 \
  --min-remote-free-gib 1.0 --min-local-free-gib 10.0 --disk-check-interval-rounds 5
```

- 故障补跑/续跑（本次实际用过）：

```bash
python3 el0_mvp/gen/run_chain_3b.py --out-dir el0_mvp/cross_campaigns/m2_chain_3b2 \
  --quota-profile auto_sqrt_v1 --round-chains 10000 --max-batch-cases 40000 --target-rounds 63 --seed 20261230 \
  --fuse-batch-limit 20 --fuse-total-limit 50 --tier2-batch-replay-cap 1 --tier2-global-replay-cap 20 \
  --min-remote-free-gib 1.0 --min-local-free-gib 10.0 --disk-check-interval-rounds 5 \
  --repair-batch r0043_b_e7526744
python3 el0_mvp/gen/run_chain_3b.py --out-dir el0_mvp/cross_campaigns/m2_chain_3b2 \
  --quota-profile auto_sqrt_v1 --round-chains 10000 --max-batch-cases 40000 --target-rounds 63 --seed 20261230 \
  --fuse-batch-limit 20 --fuse-total-limit 50 --tier2-batch-replay-cap 1 --tier2-global-replay-cap 20 \
  --min-remote-free-gib 1.0 --min-local-free-gib 10.0 --disk-check-interval-rounds 5 --resume
```

完整结果、七节汇报与 Tier 3 的逐用例明细见 `m2_chain_3b/report_3b2.md`。
