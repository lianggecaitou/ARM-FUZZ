# 阶段 2（M2）汇报

对应《ARM功能性模糊测试，任务六.md》第 8 节：子任务 0、1、2 在第 1–3 节；任务 3–6（骨架池、回放自证、2A/2B 实验总表）在第 5 节，
流程、规则和复现命令以 `el0_mvp/README.md` 第 13 节为准（子任务 0–2 的改动见它的第 4、6、7.4、7.5、9、10、11、12 节）。

日期：2026-12-24 晚 — 2026-12-25（任务 3–6 在 12-25 凌晨 01:00–05:00）。

**任务 3–6 的结论（详见第 5 节）**：

- Stage 2A 23,400 条（跑了三次，9 台机器的结果文件逐字节相同）、Stage 2B 597,888 条（45 分钟预算，Phase 1 加 8 轮半的 Phase 2）。
  非 UDF 的 SIGILL、意外 SIGBUS / SIGSEGV 都是 **0**；白名单只命中 `udf-si-code`（Stage 2A 36 条）。
- Stage 2B 有 **4 条未解释分歧，全是同一种**：两台鲲鹏 920 上 `FJCVTZS` 对“被冲零的正非规格化数”给出 Z = 1，现行 Arm ARM 要求 Z = 0；
  A720、A520、QEMU 都符合现行规范。但 2017-12 版 Arm ARM 的伪代码在这个输入下正是 Z = 1，与鲲鹏一致；现行规范后来才加入 Z = 0 的条件。
  因此应表述为**新旧规范版本差异**：按现行规范是非一致实现，按 2017-12 版规范则一致。按任务书写了提案；**您 2026-12-25 定：不写进白名单、保留为待核实差异**（草案已改名停用，第 5.7、5.8 节）。
- 过程中查出并修了两处我自己的缺口：sidecar 看不到“按位域取值才要求的特性”（FCVTZS 半精度形式发给了没有 FEAT_FP16 的 pi-4b-4，
  第一轮 2B 因此熔断）；QEMU 浓缩子集按含编号的哈希对号，漏比了 78% 的用例。两处都修好并重跑了受影响的阶段（第 5.4–5.6 节）。

**2026-12-25 文档层收口**：您对三个“需要您定的”拍板之后，只改了文字和记录（没有改任何筛选、执行代码，没有重跑旧结果和探针），
改动清单见第 7 节。第 8 节之后从“GLM对用户输出：”起的内容是这一轮对话输出的转录，不是汇报正文；其中有一句旧说法已经被后面的更正取代，
我在那一行上做了标注（没有删）。

## 1. 任务 0 汇总

- **退役文件已删**：`probe/feat_rules.h`、`probe/read_ids.c` 全仓库没有程序引用，已删除；README 目录树与第 6 节保留“已退役删除”的说明。
- **冻结指纹**：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → 116 个通过、0 个不是 OK（收尾时复核）。
- **预检结论（只读）**：
  - `hardware_profiles.json` 已经分开“指令前提特性”（`feats`）与“行为特性”（`behavior_traits`，现在只有 `FEAT_LSE2`）；无法判定的特性记为 unknown，
    行为特性取值记为 null，不默认写 false。**有一处例外这一轮查出来了**：EL0 读到的 ID 寄存器是内核仿真的值，内核配置没有启用的特性对应字段读成 0，
    档案因此把它判成“没有”而不是“未知”（见下一行的 MTE）。
  - A720 的 `raw_id_regs["ID_AA64PFR1_EL1"]` = `0x0000000000000021`，MTE 字段（bits 11:8）是 0，`AT_HWCAP2` 的 MTE 位也是 0。
    **`raw_id_regs` 的字段名带 raw，记的却不是硅片的原始值，而是“Linux EL0 内核仿真过滤后的可见 ID 值”**（字段名本轮保持不变，不重跑探针，
    待后续 schema 升级时再考虑加别名，README 第 6 节）。所以这个 0 **不代表硅片没有**：硅片实现 `FEAT_MTE`，当前内核未编 `CONFIG_ARM64_MTE`，
    这个字段对 EL0 不可见，内核也就没有完整的标签检查语义——Linux 把这个字段登记成 `FTR_VISIBLE_IF_IS_ENABLED(CONFIG_ARM64_MTE)`，
    EL0 读 ID 寄存器走的又是内核仿真（`arch/arm64/kernel/cpufeature.c` 的 `mrs_hook`）。
    直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；
    证据位于 `runs/cortex-a520-9247/mte_probe/`。
  - 52 条 `feature_ast` 模板：全部引用 `FEAT_SME2`（其中 40 条另引 `FEAT_SME_I16I64`、12 条另引 `FEAT_SME_F64F64`），没有任何一台成员的指令池含它们，
    不存在误判；求值器本来也处理 `expr` 类型（`gen_single.py` 的 `expr_feasible`）。清单不需要单列。
- **A520 入档**（`cortex-a520-9247`，任务六 0.1 第 6 条）：只在 `ssh_targets.txt` 加了一行（`pin_cpu=1-4`），跑了探针和离线推导，
  **没有改任何筛选、执行、对拍代码**，档案里多了第 10 个条目：`MIDR_EL1 = 0x410fd801`，36 个 FEAT、`FEAT_LSE2` 有、指令池 1113 条，
  与 A720 的条目逐字段相同（EL0 读 ID 是内核仿真的全系统统一值，同机两种核读出来必然一样，只有 MIDR 不同）。两者**在当前内核下的 EL0 可见能力集合一致，
  因此进入相同桶**。
  它支持的全部模板 A720 都支持，所以会加进 A720 在的每一个桶（试分一次，没出包）：

  | `all7_smoke` 里的桶 | 成员 7 台 + QEMU → 8 台 + QEMU | 模板数 / `cases.bin` | 八台时的新桶名 |
  |---|---|---|---|
  | `b_8a9d31e3` | 8 → 9 | 708 / 不变 | `b_c3deb2a3` |
  | `b_90d19185` | 7 → 8 | 338 / 不变 | `b_ea0a20ce` |
  | `b_146a182e` | 5 → 6 | 4 / 不变 | `b_e7d9a61e` |
  | `b_fd028415` | 4 → 5 | 9 / 不变 | `b_d1f70ac4` |
  | `b_f1292126` | 3 → 4 | 17 / 不变 | `b_01a18228` |
  | `b_2d9ef37c` | 2 → 3 | 37 / 不变 | `b_e7526744` |
  | `faults` | 8 → 9 | 23 / 不变 | `faults` |

  试跑（绑 cpu1–cpu4，用 `all7_smoke` 现成的 `cases.bin`）：七个桶有效对拍 2255 条，一致 2239 条，分歧 16 条全部由白名单解释，**未解释 0 条**；
  结果与 A720 逐字节相同。**2255 条试跑一致不代表隐藏硬件特性完全相同**（这批用例只覆盖档案里看得到的指令；像 MTE 这种硅片有、内核没启用、
  档案里看不到的能力就不在其中）。产物在 `runs/cortex-a520-9247/`（`probe.json`、`selftest.txt`、`trial/`、`mte_probe/`）。

## 2. sidecar 与治理收口

**指令行为语义 sidecar**（`data/instruction_semantics_v1.jsonl` / `.md`，生成器 `gen/build_semantics.py`，`--check` 可复现，带规范出处）：

- 覆盖 1570 条 = 候选模板 1545 条（EL0、有 XML 页面、非分支 / 系统 / SVE / SME、`pass_all`）+ 整族挂起的 PAuth 48 条。`pass_partial` 的模板不在里面。
- 按 `mem_class` 的计数（括号里是“至少一个成员支持”的条数，并集 1113）：none 771 (604)、atomic 368 (160)、simd_ldst 210 (202)、acq_rel 57 (25)、
  load 52 (48)、exclusive 32 (24)、store 23 (21)、mte_tag 19 (0)、pair_load 15 (11)、pair_store 12 (8)、literal_load 6 (6)、prefetch 5 (4)、unknown 0。
- 暂存：`pauth` 48（sign 14、auth 26、strip 3、auth_load 4、generate 1）、`mte` 25。
- 对齐：`align_strict` 459 条（lse2 354、block16 57、always 48）；`affected_by_lse2` 411 条。
  （收尾自查时发现并改了一处：GCS 的两条访存 GCSSTR / GCSSTTR 按规范不对齐就报，原先 `align_strict` 没有标上，现在 `align_rule` 是 always 的一律严格；
  没有任何成员支持 `FEAT_GCS`，已有用例不受影响。改完 sidecar 重新生成，回归和两套测试都重跑过。）
- **判不出访问字节数的 73 条**（记成 `null`，清单在 `.md` 里）：70 条是随 `size` / `Q` 位变化的 SIMD 多寄存器访存与 LDnR 一族，3 条是成块的
  LDGM / STGM / STZGM（块大小随 `GMID_EL1.BS` / `DCZID_EL0.BS` 而定）。没有判不出类别的。
- 和模板库 V1 的标记相比，81 条模板的 load / store 判定不同（V1 按整页粗记，如 ST1/ST2/ST3/ST4、LDXR 一族同时为真），以 sidecar 为准。

**重构**：`gen/gen_single.py`、`gen/gen_buckets.py` 改成读 sidecar 决定挂起集合与访存对齐，`.py` 里的 `SUSPENDED_FAMILIES`、`ALIGN_STRICT_GROUPS` 都删了；
两个脚本多了一个 `--semantics` 参数（有默认值），`gen_info.json` 与 `campaign.json` 里记下 sidecar 的路径和哈希。

**回归**：
- 用改后的代码按七台机器加 QEMU 在临时目录里重新生成 `all7_smoke` 的七个桶：六个桶与 `faults` 的 `cases.bin`、`cases_meta.jsonl` **逐字节相同**（`all7_smoke/` 本身没动）。
- 十份档案重新生成：逐条目比对，**只有各机的 `mvp` 段变了**。QEMU `-cpu max` 的指令池 1138 → 1113（25 条 MTE 从“本机特性不满足”挪进暂存队列），其余九份指令池条数不变。
- `python3 -I gen/build_semantics.py --check`：重新生成与带在目录里的逐字节相同。

**白名单**（`cross/whitelist.jsonl`，5 条）：

| 条目 | rule_type | status | version_scope |
|---|---|---|---|
| `udf-si-code` | machine_exception | expected | qemu <= 9.2.1 |
| `unaligned-atomic-by-lse2` | feature_rule | expected | all |
| `qemu-stxr-unaligned` | machine_exception | known_bug | qemu <= 9.2.1 |
| `qemu-strq-page-straddle-partial` | machine_exception | pending_spec | qemu <= 9.2.1 |
| `qemu-ld1-page-straddle-partial` | machine_exception | pending_spec | qemu <= 9.2.1 |

`unaligned-atomic-by-lse2` 的助记符清单换成了 `sem: {mem_class: [atomic, exclusive, acq_rel]}`，依据里原来点名的机器都去掉了。
`diff_results.py` 把三个治理字段当必填项校验：`feature_rule` 必须按特性分两侧且条目文字里不能出现机器或模拟器的代号，`machine_exception` 必须按机器分两侧；
点名了模拟器的条目在模拟器版本超出 `version_scope` 时报告里给注意（**这是我定的保守口径：只提示、不作废**；
**用户 2026-12-25 拍板：维持现状**，不改成自动作废，记录在 README 12.2）。
`tests/test_whitelist.py`：不传参数 69 项（通过 68、跳过 1），加 `--qemu-a76-result` 70 项全过。

**`gen/` 硬编码核对**：用 AST 扫了 `gen/` 下 9 个脚本里所有带机器名 / 模拟器名的字符串和标识符。**没有任何按机器代号的分支**（没有 `machine == …`、`"a720"`、`"a520"`）。参与判断的只有两处，都属于例外：
`diff_results.py` 里 `"qemu:"`（`run_qemu.sh` 写的 `.log` 的行首键，是日志格式）和 `GENERIC_MACHINE_WORDS = ("qemu",)`（专门用来拒绝 feature_rule 里出现模拟器名字的校验名单）。
其余都是文档、argparse 帮助、报错和报告文字（列举里出现的 `qemu-aarch64@max`、`zgc-9079` 都是示例），以及 `gen_single.py` 的 `ARM_PART_NAMES`
（MIDR 部件号 → 型号名的显示对照表，含 0xD80 Cortex-A520、0xD81 Cortex-A720）和 `machine_id == "unknown"`（探针输出的哨兵值）。

## 3. `gen/insn_utils.py`（任务 2.2）

纯函数模块，只 `import re` 与 `collections`，不读文件、不起进程：

- `encode_with_regs(template, skeleton_word, reg_map)`：按 `bitfields[]` 的 `(start, width)` 只写寄存器位域；键可以是位域名或 `(start, width)`。
  编号被拆成两个位域的寄存器（按元素的 SIMD 模板里第三个操作数占 `Rm` 低 4 位 + 第 20 位 `M`，模板库把 `M` 标成 `reg_simd` 的全库 15 条、池里 3 条）
  写 `Rm` 时两位域一起写。**2026-12-25 更正**：此前这里和第 7 节写的“16 条”把 `M` 标成 `imm` 的那些也算进去了——那一类（全库 43 条、池里 13 条）的第 20 位
  是方括号里元素下标的一位，不是寄存器号，不归并；用 llvm-mc 把这一位逐条翻转核对过（变的是下标），没有例外。改正规则时骨架池已经建好，
  按新规则重新生成（见第 5.1 节）。
- `skeleton_of(template, insn_word)`：把寄存器位域清零，得到只含非寄存器位的骨架（任务 3 的骨架池用得上）。
- `check_insn(template, insn_word, semantics, policy="main")`：两种 policy 都查固定位、`field_constraints`、`reg_max`、偶寄存器对、`suspend_group`；
  `main` 另外拦同类寄存器撞号（按 `bitfields[]` 的寄存器类型比，`ld1 {v3}, [x3]` 不算、两个 31 号不算，寄存器对和列表连隐含的寄存器一起算）
  和“访存的基址 / 变址是 31 号而这位不可以是 SP”。约束求值器与 `gen_single.py` 的是同一套写法，测试里拿 222 条约束 × 20 个随机编码交叉比对过。
- `build_ir(...)` / `pack_ir(...)`：打包 888 字节 `TestCase` 之前的结构化中间表示（`template_uid`、`skeleton_word`、`slot_type`、`reg_map`、`env_profile`、
  `mem_base`、`fpcr` 等 21 个字段），`pack_ir` 把它交给 `common/testcase.py` 的 `pack_testcase`（函数从参数传入），结果与直接打包逐字节相同；有问题时拒绝打包。

`tests/test_insn_utils.py` 当时 31 项全过（任务 3–6 期间扩到 35 项），其中包括拿已有的 16422 条指令池样本反过来验证 `policy="main"`。

## 4. 这一轮查出来、需要您知道的事

1. **MTE 的挂起理由**（2026-12-25 按您的口径统一）：硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE` 致 EL0 不可见且缺少完整标签检查语义；
   直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；
   证据位于 `runs/cortex-a520-9247/mte_probe/`。现在 25 条 MTE 模板按任务六 0.1 第 3 条显式挂起。
   档案把这类字段判成“没有”而不是“未知”，已记进 README 12.2；**探针读内核配置这件事，您 2026-12-25 定：本轮不做**，
   以后把能力档案升级成三层（硬件 / 当前模式可见 / 执行器可测）时再统一设计。
2. **EL0 读 ID 寄存器是内核仿真**（第 6 节写了依据）：同一台机器上所有核读到的必然相同，所以**按特性档案分桶分不出大小核**，A520 只是多了一个档案条目。
   两者在当前内核下的 EL0 可见能力集合一致，因此进入相同桶；**2255 条试跑一致不代表隐藏硬件特性完全相同**（只覆盖档案里看得到的指令）。
3. **规范字面与实测不一致**（记进 12.2，待查）：规范 2026-06、2026-09 两版的 `AArch64.UnalignedAccessFaults()` 里，带 acquire / release 语义的访存
   只看 `SCTLR_ELx.nAA` 和 16 字节块，字面上与 `FEAT_LSE2` 无关；但六台没有 LSE2 的真机和 QEMU `-cpu cortex-a76` 对 16 字节块内非对齐的 LDAR / STLR 都报 SIGBUS。
   现在按实测处理（生成器给这一族对齐的地址，故障桶里的 18、19 号按 LSE2 分两侧），不影响已有结论。
   sidecar 的 `affected_by_lse2` 对 `acq_rel` 一族（57 条）按任务书的口径记 `true`（与现有规则对齐，也与实测一致），和规范字面的差异记在 README 12.2 那一行。
4. **旧对齐名单漏了 `LDAP1`、`STL1`**（缺 `FEAT_LRCPC3`）：sidecar 按规范的访问描述符构造函数判定后补上了。没有一台成员的指令池含它们，已有用例不受影响；
   README 12.2 留了记录。
5. **现有生成器的一个小缺口**：按元素的 SIMD 指令第三个寄存器的编号拆成两个位域，生成器分开分配，所以会撞号——16422 条已有样本里有 7 条
   （都是 `FMLS_asisdelem_RH_H`，V14 与 V14）。读在写之前，结果确定，各方一致，已有结果不用动。
   **您 2026-12-25 定：本轮不改**（任务 3–6 直接走 `gen/insn_utils.py`，不经过旧生成器的这条路径），记录保留在 README 12.2。
6. **`gen_buckets.py --naming number` 现在不能用**：它调用的 `existing_buckets()` 没有定义（历史遗留）。这条分支只用于重写冻结基线，本来就不该跑。
   **您 2026-12-25 定：本轮不改**，记录保留在 README 12.2。
7. **QEMU `-cpu max` 的 ID 说有 FEAT_MTE2，LDGM / STGM / STZGM 却是未定义指令**（板上也是）：这是**参考模型的缺陷项**，记在 README 12.2 的问题队列里，
   **不写进白名单**；不改 `FEAT_MTE` 的 EL0 可见值，也不动 `data/instruction_semantics_v1.jsonl` 的 `mte` 挂起组。
8. 往前做任务 6 时要注意：`ssh_targets.txt` 现在是八行，不带 `--machines` 跑 `gen_buckets.py` 会按八台分桶，README 第 10 节加了提醒；
   `pi-4b-4` 的家目录只剩 5.9G，是八台里最紧的。
9. **封板的模板库看不到“按位域取值才要求某个特性”的条件**（任务 6 第一轮 Stage 2B 熔断查出来的，已修，见第 5.4、5.5 节）：
   FCVTZS (scalar, fixed-point) 的半精度形式 `immh IN {'001x'}` 按 Arm 规范要 FEAT_FP16，模板的 `required_features` 只有 `FEAT_AdvSIMD`。
   sidecar 现在多了 `decode_undef` 字段（规范解码段里全部让编码未定义的条件），骨架池和调度脚本按成员的特性集逐条编码判断。
   全库 1570 条模板里，这样的只有 FCVTZS 一条。模板库本身没有改。
10. **规范解码段里还有 72 条模板的条件没解析全**（池里 30 条：独占 / 原子成对指令的 `case Constraint_UNDEF`、FMOV 一族、`n == 31` 这类整数比较），
   都是与特性无关的条件，记在 README 12.2；这些模板的保留编码目前只靠方框约束加 llvm-mc 挡
   （Stage 2A 三次、Stage 2B 重跑里，除故意留着的 UDF 对照之外没有出过全机一致的 SIGILL，这 30 条模板也没有一条用例非正常结束）。
11. **鲲鹏 920 的 `FJCVTZS` 在现行规范下与规范不符、在 2017-12 版规范下与规范一致**（Stage 2B 重跑查出来的，第 5.7 节）：输入是正的非规格化双精度数且 FPCR.FZ = 1 时，两台鲲鹏 920
    （kunpeng920、firefly-9078）把 Z 置 1；现行 Arm ARM 的 `FPToFixedJS` 伪代码要求这时 Z = 0，A720、A520、QEMU 也都是 0。
    但按您补充核对的 2017-12 版 Arm ARM，这段伪代码在这个输入下给出 Z = 1，与两台鲲鹏一致；现行规范的要求是后来加入的。
    定向实验 13 种输入里只有这一种偏离（与 DN 位无关）。回放稳定，是确定性的硬件行为，不是生成器、地址引擎或 sidecar 的缺口。
    按任务书写进了 `s2_boundary/whitelist_proposals.jsonl`（`machine_exception`、`known_bug`），但现有白名单格式写不出
    “Z 的值”和“目的寄存器”，这条规则只能写得偏宽。**用户 2026-12-25 定：不写进白名单、保留为待核实差异**；准确表述是“按现行规范为非一致实现，按 2017-12 版规范一致”，不能直接称“鲲鹏故意如此”或“华为已确认 bug”；
    草案已改名成 `.parked` 停用（第 5.8 节）。
    联网检索没有找到鲲鹏 920 关于 FJCVTZS 的公开勘误。
12. **我自己的两处错误**（都已修好并重跑，如实记下）：一是上面第 9 条的 sidecar 缺口；二是 QEMU 浓缩子集按“整条 TestCase 的哈希”去 Stage 2A 里
    找同一条用例，而 TestCase 里带批内编号，编号一错位就对不上——20,496 条里 15,948 条被跳过，表里却显示“不同 0 条”。
    是核对报告数字时发现的，改成按去掉编号后的哈希对号、对不上就整体判失败，并把整条路径写进了测试（第 5.6 节）。
    第一轮 2B 存档里的 QEMU 子集报告（`superseded_run1_2026-12-25T03/qemu_subset/`）同样是漏比的，不能当证据用。

## 5. 任务 3–6 的交付项

项目根目录 `el0_mvp/`。新写的脚本：`gen/build_skeleton_pool.py`、`gen/env_profiles.py`、`gen/replay_diffs.py`、`gen/run_s2_stages.py`、
`gen/decode_gates.py`（熔断后补的）；改动的：`gen/diff_results.py`（`--json-out`、`--more-whitelist`）、`gen/insn_utils.py`（拆位规则、操作数与寻址解析）、
`gen/build_semantics.py`（`decode_undef`）、`gen/insn_utils.py` 的测试；新写的测试：`tests/test_skeleton_pool.py`、`test_env_profiles.py`、
`test_replay_selfproof.py`、`test_decode_gates.py`、`test_insn_operands.py`。冻结区一个文件没动（第 8 节）。

### 5.1 骨架池摘要（任务 3）

`s2_boundary/skeleton_pool/skeletons.jsonl` 与 `manifest.json`，由 `gen/build_skeleton_pool.py` 离线生成（4 秒，`--check` 逐字节可复现）。

- 范围：`ssh_targets.txt` 的 8 台真机加 `qemu-aarch64@max` 的并集 **1113 条模板**，按支持集合分 6 个桶：
  `b_c3deb2a3` 708、`b_ea0a20ce` 338、`b_e7526744` 37、`b_e7d9a61e` 4、`b_d1f70ac4` 9、`b_01a18228` 17。没有无法实例化的模板，没有 0 骨架的模板。
- **53,856 条骨架：boundary 9,776、random 44,080**。三类：纯寄存器 518 条（各 1 条 boundary）、小位宽 353 条（不超过 64 种取值，全枚举成 boundary、0 条 random）、
  大位宽 / 耦合 242 条（其中耦合 217 条：`has_decode_undef`、逻辑立即数、跨位域约束；boundary 截到 16 条）。别名写法 1,796 条（`shape` 为假）。
- 合法性：`check_insn(policy="main")` 之后 llvm-mc 解码得出。拒绝：约束 0 个候选、llvm-mc 334 个候选（31 条模板）、规范解码段的条件 0 条骨架（见 5.5）。
  可行性规则（访存偏移 × 倍数 ≤ 0x3F00 字节、字面量加载的 label 在代码页里）涉及 12 条、7 条模板。没凑满 200 条 random 的 48 条模板都记了原因。
- `skeletons.jsonl` 的 SHA-256：`e57aeb4bfcdd018b1fb5df8d1ee32e60af785580b997a3f5b525c4d7dddec01c`。
- **重新生成过一次**：拆位规则改正（第 3 节）之后从 53,768 条变成 53,856 条，变的只有 13 条模板的 boundary
  （`FMLA/FMLS/FMUL/FMULX_asisdelem_RH_H` 各 4 → 8 条，另外 9 条各 8 → 16 条），别的模板一条没变；`tests/test_skeleton_pool.py` 24 项全过。
- 规范解码段的条件：只在部分成员上未定义的骨架有 21,679 条（402 条模板），其中要求的特性在模板 `required_features` 里的（RMIF 要 FEAT_FlagM、
  LSE 原子要 FEAT_LSE 这种）分桶时就避开了；**分桶避不开的只有 `FCVTZS_asisdshf_C` 的 16 条**（FEAT_FP16，pi-4b-4）。条件没解析全的 30 条模板列在
  `manifest.json` 的 `decode_gates.templates_unparsed` 里。

### 5.2 `replay_diffs.py` 的 1-bit 篡改自证（任务 5 第 3 点）

`tests/test_replay_selfproof.py` 13 项，离线 13/13；加 `--machines` 让 8 台真机也参与回放，13/13。`cross/b01` 原件没动（复制到临时目录再篡改）。

| 步骤 | 结果 |
|---|---|
| 篡改前 | `b01` 副本未解释分歧 0 条 |
| 篡改 | QEMU 结果的寄存器 1 条：case 3 的 `x26`，`0xAF066C5` → `0xAF066C4`；沙箱内存 1 字节：case 53，偏移 `0x8000`，`0x81` → `0x80`，并按“执行器真的写出了这个字节”重算哈希（`0xE1D50136A096498D` → `0x2AEE72CC86FA07E8`） |
| `diff_results.py --json-out` | 未解释分歧恰好 2 条（case 3、53），少数派只有 QEMU，不同的字段分别是 `x26`、`mem`，模板、编码、风险标签都在 |
| `replay`（`--mem sparse`，每台 5 遍） | 每台机器 5/5 逐字节相同（没有 FLAKY）；回放时各机一致 → NOT_REPRODUCED；`b01` 里本来有结果的真机回放出来与原始结果逐字节相同，只有 QEMU 与被篡改的原始结果不同；报告里印出的差异恰好各 1 位 |
| 命令行方式 | `--diff` 取未解释的分歧回放同样两条，结论相同 |
| 清理 | `/tmp` 下没有 `el0_selfproof_` 目录，`cross_campaigns/` 下没有 `_selfproof_` 目录 |

### 5.3 Stage 2A（排噪试跑，2026-12-25 03:55:36–03:56:55）

每条模板 2 条 boundary（第 0 条、最后一条）+ 第 0 条 random × 配方 I 的 12 组环境；8 台真机 + `qemu-aarch64@max`，`--mem none`，每条跑 1 遍。
下面是修补之后重跑的那一轮：用例集与第一轮逐字节相同，8 台真机和 QEMU 的结果文件也都与第一轮逐字节相同（各机结果文件的 SHA-256 一致）。

| 桶 | 用例 | 有效对拍 | 一致 | 分歧 | 其中已解释 | 未解释 | 非正常结束 |
|---|---:|---:|---:|---:|---:|---:|---|
| `b_c3deb2a3` | 17,016 | 17,016 | 16,980 | 36 | 36 | 0 | 36（都是 `udf`） |
| `b_ea0a20ce` | 4,992 | 4,992 | 4,992 | 0 | 0 | 0 | 0 |
| `b_e7526744` | 876 | 876 | 876 | 0 | 0 | 0 | 0 |
| `b_e7d9a61e` | 48 | 48 | 48 | 0 | 0 | 0 | 0 |
| `b_d1f70ac4` | 204 | 204 | 204 | 0 | 0 | 0 | 0 |
| `b_01a18228` | 264 | 264 | 264 | 0 | 0 | 0 | 0 |
| 合计 | **23,400** | 23,400 | 23,364 | 36 | 36 | **0** | 36 |

36 条分歧全部是故意留在池里的未定义对照 `UDF`（`udf #0`）：8 台真机 `SIGILL` 的 `si_code` = 1，QEMU = 2，白名单 `udf-si-code` 解释。
**非 UDF 的 SIGILL 0 条、SIGBUS 0 条、SIGSEGV 0 条**；异常 0、内存记录与结果对不上 0、没有对手 0、重叠 0；`asm_mismatch` 0、llvm-mc 解码不出 0；
包络（access_bytes 判不出）0、回退 0、FPAtomicOp 0；清理失败 0。23,400 条 = 纯寄存器 518 × 12 + 小位宽 353 × 24 + 大位宽 242 × 36。

| 机器 | 内核 | 17,016 条那一批的吞吐（条/秒） |
|---|---|---:|
| `cortex-a720-9247` | 6.1.44-cix-build-generic | **9,281** |
| `kunpeng920` | 5.15.0-191-generic | 5,278 |
| `firefly-9057` | 5.4.0-216-generic | 5,139 |
| `zgc-9079` | 6.6.51+rpt-rpi-2712 | 4,898 |
| `qemu-aarch64`（`-cpu max`，本机） | 6.14.0-37-generic | 4,831 |
| `firefly-9078` | 5.15.0-186-generic | 4,437 |
| `firefly-9067` | 7.0.0-31-generic | 3,764 |
| `pi-4b-4` | 6.12.47+rpt-rpi-v8 | 3,346 |
| `cortex-a520-9247` | 6.1.44-cix-build-generic | **2,358** |

大核 A720 的吞吐是小核 A520 的 3.9 倍（同一块板、同一份用例，A520 绑 cpu1–4）。

触发了什么（23,400 条）：路由 A 2,820 / B 8,736 / C 9,156 / D 576 / E 2,112；环境组 fp_edge 3,988、fpcr_sweep 3,052、int_edge 2,238、
mem_aligned_boundary 3,124、mem_unaligned_boundary 2,184、nzcv_sweep 1,014、random 7,800；以 SP 为基址 1,357；`unaligned_only` 324；
槽位 boundary 20,496 / random 2,904。FPCR 共 16 个值：默认 `0x02000000`（DN=1、FZ=0、RN）17,570 条；RMode = RP / RM / RZ 各 1,060 / 1,041 / 1,073；
FZ=1 的四个值 309–750；带 FZ16=1 的八个值 69–343。

QEMU 异步浓缩子集（2B 的 QEMU 侧：只有本机 `qemu-aarch64@max` 跑，不占真机的时间）：20,496 条（`b_c3deb2a3` 14,328、`b_ea0a20ce` 4,944、
`b_e7526744` 708、`b_e7d9a61e` 48、`b_d1f70ac4` 204、`b_01a18228` 264；纯寄存器的 518 条模板只有 1 条 boundary，所以到不了 26,712 的上限），
QEMU 一共用了 4.2 秒（每桶 2.2–4.9 千条/秒）。与 Stage 2A 逐条比（下面表里的数字是修好对号方式之后单独重跑的，原因见第 5.6 节末尾）：

| 桶 | 用例 | 对回 Stage 2A | QEMU 与 Stage 2A 里的 QEMU 结果不同 | QEMU 与 8 台真机结果不同 |
|---|---:|---:|---:|---|
| `b_c3deb2a3` | 14,328 | 14,328 | 0 | 24 |
| `b_ea0a20ce` | 4,944 | 4,944 | 0 | 0 |
| `b_e7526744` | 708 | 708 | 0 | 0 |
| `b_e7d9a61e` | 48 | 48 | 0 | 0 |
| `b_d1f70ac4` | 204 | 204 | 0 | 0 |
| `b_01a18228` | 264 | 264 | 0 | 0 |
| 合计 | 20,496 | 20,496 | **0** | **24** |

24 条都是 `udf #0` / `udf #16385`（`si_code` 的已知差异，Stage 2A 里已由白名单 `udf-si-code` 解释）；其余 20,472 条 QEMU 与 8 台真机完全一致。
报告在 `cross_campaigns/s2_boundary/qemu_subset/qemu_subset_report.md`。

### 5.4 Stage 2B 第一轮：熔断（2026-12-25 03:01:19–03:04:26）

这一轮是修补前跑的，记录留在 `cross_campaigns/s2_boundary/superseded_run1_2026-12-25T03/`（批次日志、对拍报告、熔断那批的回放报告；
`cases.bin`、结果文件这类可再生的大文件已删）。

- Phase 1 第一批 `2b-p1-b_c3deb2a3-00`：50,000 条全部一致（非正常结束 192 条都是 UDF）。
- 第二批 `2b-p1-b_c3deb2a3-01`：50,000 条，一致 49,976，**未解释分歧 24 条，超过熔断阈值 20**，03:04:26 停下来，现场保留。
- 24 条都是 `A64/simd_dp/asisdshf/FCVTZS_asisdshf_C`：骨架池里这条模板 boundary 的第 1 条（`fcvtzs h1, h2, #16`）和第 6 条（`fcvtzs h1, h2, #8`）
  × 配方 I 的 12 组环境（case 30340–30351、30400–30411；编码如 `0x5F10FCD8` = `fcvtzs h24, h6, #16`）。
  **少数派只有 pi-4b-4**：`SIGILL`（`si_code` = 1、`pc_offset` = 0、出错地址就是这条指令的地址 `0x20000008`、没有写内存；类别记作 `ill`，不是 `udf`）；
  其余 7 台真机正常结束。不同的字段是 `signo`、`pc_offset`、`fault_addr`、目标寄存器 `v<d>`（24 条里有 8 条还有 `out_fpsr`）。
  Stage 2B 只有真机参与，QEMU 不在这一批里。
- 回放：8 台真机各 5 遍（`--mem sparse`），**24/24 DETERMINISTIC**，每台机器与原始结果逐字节相同。

**定性**（Arm 机读规范 `fcvtzs_advsimd_fix.xml`，`FCVTZS_asisdshf_C` 的解码伪代码）：

```
if !IsFeatureImplemented(FEAT_AdvSIMD) then EndOfDecode(Decode_UNDEF); end;
if immh IN {'000x'} || (immh IN {'001x'} && !IsFeatureImplemented(FEAT_FP16)) then EndOfDecode(Decode_UNDEF); end;
let esize = if immh IN {'1xxx'} then 64 else if immh IN {'01xx'} then 32 else 16;
let fracbits = (esize * 2) - UInt(immh::immb);
```

`<V>` 的取值表也写着 `immh = 001x → H，需要 FEAT_FP16`。`0x5F10FCD8` 的 `immh:immb = 0010000`，是半精度形式（fbits = 32 − 16 = 16，
与 llvm-mc 的反汇编一致）。pi-4b-4 是 9 台里唯一没有 FEAT_FP16 的，它报 SIGILL 是对的；其余机器正常执行也是对的。
**不是架构差异该进白名单，也不是哪台机器或 QEMU 的缺陷，是 sidecar 的缺口**：封板的模板库里这条模板 `required_features` 只有 `FEAT_AdvSIMD`、
`feature_logic = all_of`，位域约束只有 `immh != '0000'`；llvm-mc 按全特性解码，骨架池的合法性判据也看不到它。
按任务书的红线（“属 sidecar 缺口的必须立即修好重跑”），补 sidecar、重跑两个阶段，没有写提案文件。

### 5.5 修补与验证

- **`gen/decode_gates.py`（新，纯函数）**：解析规范解码段里全部 `if … then EndOfDecode(Decode_UNDEF)` 的条件（嵌套的 `if` 展平成合取、`else` 分支取反、
  `Decode_NOP` 不算；位串切片、拼接、两个位域相比都认），按 32 位编码和特性集求值；不认的写法抛 `Unsupported`，照实记下。
- **sidecar**（`gen/build_semantics.py` 加 `decode_undef` 字段，重新生成）：1570 条模板里没有这类条件 186、都解析了 1312、有解析不了的 72
  （都与特性无关）；**带特性项却解析不了的 0 条**；规范页写死的位与模板库 `mask` / `fixed` 对不上的 0 条。
  在每条模板自己的取值空间里归纳：按位域取值才要求某个特性、而 `required_features` 里没有这个特性的，**全库只有 `FCVTZS_asisdshf_C` 一条**。
  除新增字段外其余记录逐条没变，`--check` 通过。
- **骨架池**：`skeletons.jsonl` 逐字节没变（规范解码段的条件一条骨架都没丢——保留编码早被 llvm-mc 挡住了）；`manifest.json` 多了 `decode_gates`。
- **调度脚本** `gen/run_s2_stages.py`：骨架在发给一个桶之前逐条按这个桶每个成员的特性集判断，未定义的不发。6 个桶里只有 `b_c3deb2a3` 受影响
  （FCVTZS 的 16 条半精度骨架：boundary 2、random 14；剩 boundary 7、random 89），没有模板因此没有可用骨架。生成每条用例时再按实际编码复核，
  不为 0 就不发这一批。
- **验证**：`tests/test_decode_gates.py` 36 项（解析、求值、拿真的规范页 / 模板库 / sidecar / 骨架池核对、调度脚本按桶过滤、QEMU 浓缩子集的对号）；
  其余套件回归：`test_skeleton_pool` 24、`test_insn_utils` 35、`test_insn_operands` 41、`test_env_profiles` 34、`test_whitelist` 68 过 1 跳过（与改动前一样）、
  `test_replay_selfproof` 13；两个 `--check` 通过。QEMU 预跑 Stage 2A（23,400 条）和 Stage 2B 头 4 批，复核计数 `decode_undef_on_member` 都是 0。
- Stage 2A 重跑：与第一轮逐项相同（第 5.3 节）。

### 5.6 Stage 2B 重跑（2026-12-25 03:57:04–04:43:20）

只有 8 台真机参与（QEMU 不占真机的时间）；每条跑 1 遍、`--mem none`；墙钟预算 45 分钟、累计 400 万条先到即停，每批开始前查预算。

**收场**：Phase 1 跑完（8 批 117,288 条）；Phase 2 完整跑了 8 轮（每轮 55,650 条、6 批），第 9 轮跑完第一个桶（`b_c3deb2a3`，35,400 条）之后，
下一批开始前“墙钟预算 45 分钟已到”，平稳停下。累计 **597,888 条、57 批**，用时 2,776 秒（最后一批是在预算内开始的，跑完超出 76 秒）。
`state.json` 记着游标（`b_c3deb2a3` 的 708 条模板到 45，其余 405 条到 40）和轮次，`--resume` 能接着跑。没有触发熔断，没有清理失败的机器。
调度脚本在这一轮里用的版本指纹是 `9ef531eb…`（之后只改了 QEMU 浓缩子集的对号，见本节末尾）。

| 桶 | 真机 | Phase 1 | Phase 2（轮数） | 合计 | 有效对拍 | 一致 | 分歧 | 未解释 | 非正常结束 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---|
| `b_c3deb2a3` | 8 | 100,464 | 318,600（8 轮 + 第 9 轮的 1 批） | 419,064 | 419,064 | 419,064 | 0 | 0 | `udf` 5,136 |
| `b_ea0a20ce` | 7 | 9,828 | 135,200（8 轮） | 145,028 | 145,028 | 145,028 | 0 | 0 | 0 |
| `b_e7526744` | 2 | 4,968 | 14,800（8 轮） | 19,768 | 19,768 | 19,768 | 0 | 0 | 0 |
| `b_e7d9a61e` | 5 | 48 | 1,600（8 轮） | 1,648 | 1,648 | 1,648 | 0 | 0 | 0 |
| `b_d1f70ac4` | 4 | 876 | 3,600（8 轮） | 4,476 | 4,476 | 4,472 | 4 | 4 | 0 |
| `b_01a18228` | 3 | 1,104 | 6,800（8 轮） | 7,904 | 7,904 | 7,904 | 0 | 0 | 0 |
| **合计** | | **117,288** | **480,600** | **597,888** | **597,888** | **597,884** | **4** | **4** | `udf` 5,136 |

真机之间一共只有 **4 条分歧，全是同一种**（第 5.7 节），已解释 0、未解释 4。非正常结束只有故意留着的 UDF 对照（642 条用例，各机一致）。
异常 0、内存记录与结果对不上 0、没有对手 0、重叠 0；`asm_mismatch` 0；按解码段条件复核的计数 `decode_undef_on_member` 0；
白名单命中 0（白名单里的条目都是 QEMU 对真机、或按 FEAT_LSE2 分两侧的，这一轮没有 QEMU，也没有出对齐故障）；清理失败 0。

| 轮 | 用例 | 这一轮用时（秒） | 累计用例 | 累计用时（秒） | 结束时刻 |
|---|---:|---:|---:|---:|---|
| Phase 1 | 117,288 | — | 117,288 | 328 | 04:02:31 |
| 第 1 轮 | 55,650 | 180 | 172,938 | 508 | 04:05:31 |
| 第 2 轮 | 55,650 | 283 | 228,588 | 791 | 04:10:15 |
| 第 3 轮 | 55,650 | 304 | 284,238 | 1,095 | 04:15:18 |
| 第 4 轮 | 55,650 | 324 | 339,888 | 1,419 | 04:20:43 |
| 第 5 轮 | 55,650 | 308 | 395,538 | 1,727 | 04:25:50 |
| 第 6 轮 | 55,650 | 230 | 451,188 | 1,957 | 04:29:40 |
| 第 7 轮 | 55,650 | 251 | 506,838 | 2,208 | 04:33:51 |
| 第 8 轮 | 55,650 | 268 | 562,488 | 2,476 | 04:38:19 |
| 第 9 轮（只跑了 `b_c3deb2a3` 这一批就到点） | 35,400 | — | 597,888 | 2,776 | 04:43:19 |


各机实测吞吐（执行器自己报的耗时，不含分发与取回）：

| 机器 | 内核 | 累计执行（条） | 执行器累计耗时（秒） | 吞吐（条/秒） | 单批吞吐范围 | 批数 | 状态 |
|---|---|---:|---:|---:|---|---:|---|
| `cortex-a720-9247` | 6.1.44-cix-build-generic | 597,888 | 69.6 | **8,591** | 3,547–9,532 | 57 | ok 57 |
| `kunpeng920` | 5.15.0-191-generic | 568,568 | 108.5 | **5,242** | 4,670–5,366 | 30 | ok 30 |
| `firefly-9057` | 5.4.0-216-generic | 565,740 | 110.3 | **5,128** | 2,447–5,146 | 30 | ok 30 |
| `zgc-9079` | 6.6.51+rpt-rpi-2712 | 565,740 | 115.5 | **4,896** | 4,298–4,910 | 30 | ok 30 |
| `firefly-9078` | 5.15.0-186-generic | 568,568 | 128.1 | **4,437** | 4,071–4,448 | 30 | ok 30 |
| `firefly-9067` | 7.0.0-31-generic | 573,644 | 150.2 | **3,820** | 920–3,959 | 39 | ok 39 |
| `pi-4b-4` | 6.12.47+rpt-rpi-v8 | 419,064 | 125.9 | **3,328** | 3,231–3,351 | 12 | ok 12 |
| `cortex-a520-9247` | 6.1.44-cix-build-generic | 597,888 | 253.7 | **2,357** | 1,694–2,381 | 57 | ok 57 |


大核 A720 的吞吐是小核 A520 的 3.65 倍（Stage 2A 那一批是 3.9 倍；同一块板、同一份用例，A520 绑 cpu1–4）。

**时间花在哪**：生成 132 秒、执行环节 2,406 秒、对拍 180 秒、清理 1 秒。执行环节里执行器真正在跑的时间很短（A720 累计 69.6 秒就跑完了 597,888 条），
大头是把用例推到各机、把结果取回来（这一段没有单独计时；每条用例 888 字节、每条结果 832 字节）。所以每轮 55,650 条要 3–5 分钟，
45 分钟跑了不到 60 万条，离 400 万条的上限很远。要提上去得改分发方式（比如在目标机上生成、或压缩结果），这是以后的事。

触发了什么（597,888 条；Phase 1 是配方 I，Phase 2 是配方 II）：

| 统计项 | Phase 1 | Phase 2 | 合计 |
|---|---:|---:|---:|
| 路由 A | 6,252 | 85,200 | 91,452 |
| 路由 B | 56,016 | 130,500 | 186,516 |
| 路由 C | 36,432 | 214,650 | 251,082 |
| 路由 D | 4,128 | 10,800 | 14,928 |
| 路由 E | 14,460 | 39,450 | 53,910 |
| 环境组 fp_edge | 17,276 | 82,575 | 99,851 |
| 环境组 fpcr_sweep | 12,144 | 64,395 | 76,539 |
| 环境组 int_edge | 13,852 | 43,980 | 57,832 |
| 环境组 mem_aligned_boundary | 16,088 | 51,660 | 67,748 |
| 环境组 mem_unaligned_boundary | 14,004 | 26,100 | 40,104 |
| 环境组 nzcv_sweep | 4,828 | 19,650 | 24,478 |
| 环境组 random | 39,096 | 192,240 | 231,336 |
| envelope | 0 | 0 | 0 |
| fallback | 0 | 0 | 0 |
| fp_atomic | 0 | 0 | 0 |
| 数据极值 fp_edge | 68,268 | 306,900 | 375,168 |
| 数据极值 int_edge | 49,020 | 173,700 | 222,720 |
| 骨架槽位 boundary | 117,288 | 372,600 | 489,888 |
| 骨架槽位 random | 0 | 108,000 | 108,000 |
| sp_base | 4,873 | 28,780 | 33,653 |
| unaligned_only | 2,586 | 3,600 | 6,186 |

| FPCR | 含义 | Phase 1 | Phase 2 | 合计 |
|---|---|---:|---:|---:|
| `0x02000000` | 默认：DN=1，FZ=0，RN | 94,290 | 338,880 | 433,170 |
| `0x02400000` | RMode=RP | 4,289 | 16,708 | 20,997 |
| `0x02800000` | RMode=RM | 4,280 | 16,996 | 21,276 |
| `0x02C00000` | RMode=RZ | 4,360 | 17,576 | 21,936 |
| `0x03000000` | FZ=1，RN | 3,723 | 17,580 | 21,303 |
| `0x03400000` | FZ=1，RP | 1,315 | 16,862 | 18,177 |
| `0x03800000` | FZ=1，RM | 1,258 | 16,388 | 17,646 |
| `0x03C00000` | FZ=1，RZ | 1,342 | 16,086 | 17,428 |
| `0x02080000` | FZ16=1，FZ=0，RN | 502 | 4,982 | 5,484 |
| `0x02480000` | FZ16=1，RP | 232 | 2,311 | 2,543 |
| `0x02880000` | FZ16=1，RM | 182 | 2,287 | 2,469 |
| `0x02C80000` | FZ16=1，RZ | 205 | 2,283 | 2,488 |
| `0x03080000` | FZ16=1，FZ=1，RN | 648 | 4,869 | 5,517 |
| `0x03480000` | FZ16=1，FZ=1，RP | 198 | 2,232 | 2,430 |
| `0x03880000` | FZ16=1，FZ=1，RM | 240 | 2,312 | 2,552 |
| `0x03C80000` | FZ16=1，FZ=1，RZ | 224 | 2,248 | 2,472 |

**QEMU 浓缩子集这一段为什么重做过**：2B 开跑时后台线程跑的浓缩子集，按“整条 TestCase 的哈希”到 Stage 2A 里找同一条用例。TestCase 里带批内编号
（`case_id`），浓缩子集比 Stage 2A 少了 random 那部分，编号整体错位，于是 20,496 条里只有 15,948 条没对上号、被跳过，报告里却写“不同 0 条”。
用例本身没有问题（随机种子只取决于种子、模板、环境序号、骨架序号，与编号无关）。发现之后改成按去掉编号后的哈希（`s2a_sigs.json` 里的 `tc_key`）对号，
有一条对不上就整体判失败；`tests/test_decode_gates.py` 加了 5 项锁住（含真跑本机 QEMU 的那项）。然后重跑了 Stage 2A（第三次，04:44–04:48，
与前两次逐字节相同）和 `--stage qemu-subset`，第 5.3 节表里是这次的结果。`state.json` 里的 `qemu_subset` 字段还是 2B 结束时那一版写的（状态 ok），
以 `qemu_subset/qemu_subset_report.md` 为准。

### 5.7 那 4 条未解释分歧：`FJCVTZS` 在鲲鹏 920 上的 Z 标志

**现象**（都在 Stage 2B 的 4 台真机桶 `b_d1f70ac4`：kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247；8 台真机里只有它们支持 `FEAT_JSCVT`。QEMU `-cpu max` 也支持，作为独立参考另测；Stage 2A 的 5 成员记录里包含 QEMU）：

| 批次 | case | 指令 | 输入（源寄存器的低 64 位，都是正的非规格化双精度数） | FPCR | 分组 |
|---|---:|---|---|---|---|
| `2b-p2-r03-b_d1f70ac4` | 445 | `fjcvtzs w21, d0` | d0 = `0x0000000100000000` | `0x03000000`（FZ=1，DN=1，RN） | A720、A520 一组；两台鲲鹏 920 一组 |
| `2b-p2-r04-b_d1f70ac4` | 414 | `fjcvtzs w29, d20` | d20 = `0x0000000000000001` | `0x03400000`（FZ=1，DN=1，RP） | 同上 |
| `2b-p2-r07-b_d1f70ac4` | 434 | `fjcvtzs w25, d22` | d22 = `0x0000FFFFFE01FE00` | `0x03000000` | 同上 |
| `2b-p2-r07-b_d1f70ac4` | 435 | `fjcvtzs w9, d19` | d19 = `0x00010000FFFFFE01` | `0x03400000` | 同上 |

四条里每组各 2 台，**不同的字段只有 `out_nzcv`**：两台鲲鹏 920 是 `0x40000000`（Z = 1），A720、A520 是 `0`（Z = 0）。目标寄存器都是 0，
FPSR 都只置 IDC（输入非规格化、被冲零），结束方式都是正常结束。调度脚本对每一条都自动回放了 5 遍（`--mem sparse`）：**4/4 DETERMINISTIC**，
每台机器每一遍都逐字节相同、与原始结果相同。回放报告在 `cross_campaigns/s2_boundary/diffs/2b-p2-r0{3,4,7}-b_d1f70ac4/replay_report.md`。

**为什么其余四台没有报 SIGILL**：`FEAT_JSCVT` 是可选扩展，当前 8 台真机里只有上面这 4 台支持；其余 4 台——`zgc-9079`（Cortex-A76）、`pi-4b-4`（Cortex-A72）、`firefly-9057`（Neoverse-N1）、`firefly-9067`（FTC862）——探针读到的 `ID_AA64ISAR1_EL1.JSCVT` 为 0，`HWCAP_JSCVT` 也未置位，所以分桶时不会收到 `FJCVTZS` 用例。它们没执行这条指令，因此没有 SIGILL；这正说明按特性筛指令的流程在工作。QEMU `-cpu max` 支持 JSCVT，是额外的第 5 个参考结果，只在 QEMU 对照里出现，不是 Stage 2B 的 8 台真机之一。

**直接执行复核（2026-12-25）**：为了排除“特性档案漏报、其实能执行”的可能，我另写了一个不经过 sidecar/白名单的独立探针，直接把 `fjcvtzs w0,d0`（`0x1e7e0000`）在 8 台真机上各执行一次，输入仍是正的非规格化数、FPCR.FZ=1。结果：两台鲲鹏 920、A720、A520 正常执行（两台鲲鹏 `NZCV=0x40000000`，A720/A520 `NZCV=0`）；`zgc-9079`、`pi-4b-4`、`firefly-9057`、`firefly-9067` 均 `SIGILL`（`si_code=1`）。这与上表的特性档案和分桶完全一致，特别是 `firefly-9057`（Neoverse-N1）直接执行也是 `SIGILL`，不是“能执行但没被分到”。源码和结果见 `s2_boundary/fjcvtzs_direct_probe/`。

**规范怎么说**（`ISA_A64_xml_A_profile-2026-09`；2026-06 版这几段逐字相同）：

```
// fjcvtzs.xml，操作段
(intval, z) = FPToFixedJS(fltval, FPCR());
X{32}(d) = intval;
PSTATE.[N,Z,C,V] = '0'::z::'00';

// shared_pseudocode.xml，FPUnpackBase（N == 64）：FZ = 1 时非规格化输入
elsif fz || fiz then
    fptype = FPType_Zero;  value = 0.0;
    if fz then ... FPProcessException(FPExc_InputDenorm, fpcr); end;      // 省略了注释；这个异常累计到 FPSR.IDC

// shared_pseudocode.xml，FPToFixedJS
let (fptype,sign,value) = FPUnpack{64}(op, fpcr, fpexc_idenorm);
var z : bit = '1';
if fptype == FPType_SNaN || fptype == FPType_QNaN then ... z = '0'; end;
...
if int_result < -(2^31) || int_result > (2^31)-1 then ... z = '0';
elsif error != 0.0 then ... z = '0';
elsif sign == '1' && value == 0.0 then z = '0';
elsif sign == '0' && value == 0.0 && !IsZero(op[51:0]) then z = '0';     // 正的非规格化数被冲零：Z = 0
end;
return (result[31:0], z);
```

按这段伪代码推演：输入冲零后 value = 0、结果 0、没有不精确，但操作数的尾数位不全为零，命中最后那一条，`z = '0'`。
**所以现行规范要求 NZCV = `0000`——A720、A520 是对的，两台鲲鹏 920 的 Z = 1 与现行规范不符。**

> **规范版本补充（2026-12-25 下午）**：按用户补充核对的 2017-12 版 Arm ARM，同样输入在 `FPToFixedJS` 伪代码下得到 `z = '1'`，两台鲲鹏 920 的结果与该版一致；现行 Arm ARM（2026-06、2026-09 两版）才加入“输入为正的非规格化数且被冲零时 Z = 0”这一条件。
> 因此这里要区分两句话：
>
> - **按现行规范**：两台鲲鹏 920 是非一致实现；
> - **按 2017-12 版规范**：它们的 Z = 1 是正确的。
>
> 现有公开证据不足以判断“鲲鹏故意这样实现”，也不足以说“华为已确认这是 bug”。本报告保留这批实测数据和 4 条未解释记录；4 条仍未进白名单。规范从哪个版本开始修改、厂商如何解释，还需继续核对。

**QEMU**：把出分歧的那条原样重新生成出来让本机 QEMU（`-cpu max`）跑 5 遍，结果签名 `16584ce9`，与 A720、A520 的完全相同
（`diffs/2b-p2-r03-b_d1f70ac4/replay_with_qemu/`）。

**定向实验**：同一条指令、同一种子和环境，只换 d0 的低 64 位和 FPCR，13 种输入在 4 台真机加 QEMU 上各跑 5 遍
（`diffs/2b-p2-r03-b_d1f70ac4/fjcvtzs_probe/replay_report.md`）。预期值是按上面的伪代码逐条推出来的：

| 变体 | d0（低 64 位） | FPCR | 规范：Z / x21 / FPSR | A520 | A720 | 鲲鹏 920（firefly-9078） | 鲲鹏 920（kunpeng920） | QEMU |
|---|---|---|---|---|---|---|---|---|
| V00 +非规格化 2^-1034，FZ=1、DN=1（出过分歧的原始输入） | `0x0000000100000000` | `0x03000000` | Z=0 / 0x00000000 / IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC | **✗** Z=1 x21=0x0 FPSR=IDC | **✗** Z=1 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC |
| V01 +0.0，FZ=1、DN=1 | `0x0000000000000000` | `0x03000000` | Z=1 / 0x00000000 / 无 | ✓ Z=1 x21=0x0 FPSR=无 | ✓ Z=1 x21=0x0 FPSR=无 | ✓ Z=1 x21=0x0 FPSR=无 | ✓ Z=1 x21=0x0 FPSR=无 | ✓ Z=1 x21=0x0 FPSR=无 |
| V02 -0.0，FZ=1、DN=1 | `0x8000000000000000` | `0x03000000` | Z=0 / 0x00000000 / 无 | ✓ Z=0 x21=0x0 FPSR=无 | ✓ Z=0 x21=0x0 FPSR=无 | ✓ Z=0 x21=0x0 FPSR=无 | ✓ Z=0 x21=0x0 FPSR=无 | ✓ Z=0 x21=0x0 FPSR=无 |
| V03 +非规格化 2^-1034，FZ=0、DN=1 | `0x0000000100000000` | `0x02000000` | Z=0 / 0x00000000 / IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC |
| V04 -非规格化 -2^-1034，FZ=1、DN=1 | `0x8000000100000000` | `0x03000000` | Z=0 / 0x00000000 / IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC |
| V05 +非规格化 2^-1034，FZ=1、DN=0 | `0x0000000100000000` | `0x01000000` | Z=0 / 0x00000000 / IDC | ✓ Z=0 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC | **✗** Z=1 x21=0x0 FPSR=IDC | **✗** Z=1 x21=0x0 FPSR=IDC | ✓ Z=0 x21=0x0 FPSR=IDC |
| V06 最小正规格化数 2^-1022，FZ=1、DN=1 | `0x0010000000000000` | `0x03000000` | Z=0 / 0x00000000 / IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC |
| V07 qNaN，FZ=1、DN=1 | `0x7FF8000000000000` | `0x03000000` | Z=0 / 0x00000000 / IOC | ✓ Z=0 x21=0x0 FPSR=IOC | ✓ Z=0 x21=0x0 FPSR=IOC | ✓ Z=0 x21=0x0 FPSR=IOC | ✓ Z=0 x21=0x0 FPSR=IOC | ✓ Z=0 x21=0x0 FPSR=IOC |
| V08 2^31（越界），FZ=1、DN=1 | `0x41E0000000000000` | `0x03000000` | Z=0 / 0x80000000 / IOC | ✓ Z=0 x21=0x80000000 FPSR=IOC | ✓ Z=0 x21=0x80000000 FPSR=IOC | ✓ Z=0 x21=0x80000000 FPSR=IOC | ✓ Z=0 x21=0x80000000 FPSR=IOC | ✓ Z=0 x21=0x80000000 FPSR=IOC |
| V09 +0.5，FZ=1、DN=1 | `0x3FE0000000000000` | `0x03000000` | Z=0 / 0x00000000 / IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC |
| V10 -0.5，FZ=1、DN=1 | `0xBFE0000000000000` | `0x03000000` | Z=0 / 0x00000000 / IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC | ✓ Z=0 x21=0x0 FPSR=IXC |
| V11 +1.0，FZ=1、DN=1 | `0x3FF0000000000000` | `0x03000000` | Z=1 / 0x00000001 / 无 | ✓ Z=1 x21=0x1 FPSR=无 | ✓ Z=1 x21=0x1 FPSR=无 | ✓ Z=1 x21=0x1 FPSR=无 | ✓ Z=1 x21=0x1 FPSR=无 | ✓ Z=1 x21=0x1 FPSR=无 |
| V12 -1.0，FZ=1、DN=1 | `0xBFF0000000000000` | `0x03000000` | Z=1 / 0xFFFFFFFF / 无 | ✓ Z=1 x21=0xFFFFFFFF FPSR=无 | ✓ Z=1 x21=0xFFFFFFFF FPSR=无 | ✓ Z=1 x21=0xFFFFFFFF FPSR=无 | ✓ Z=1 x21=0xFFFFFFFF FPSR=无 | ✓ Z=1 x21=0xFFFFFFFF FPSR=无 |

（✓ 是结果寄存器、Z、FPSR 三项都与规范一致；✗ 是与规范不一致。每台机器 5 遍都相同。）

结论：**鲲鹏 920 只在“正的非规格化数 + FZ = 1”这一种输入上偏离**（V00、V05，与 DN 位无关）；负的非规格化数（V04）、关掉 FZ 的非规格化数（V03）、
负零（V02）这些容易一起出错的情况都符合规范。两台鲲鹏 920 的表现完全相同。这是确定性的硬件行为，指令合法、输入是规范定义的值，
**不是生成器、地址引擎或 sidecar 的缺口**，不需要重跑；联网检索没有找到鲲鹏 920 关于 FJCVTZS 的公开勘误。上述“符合/偏离”均以现行规范为准；
按 2017-12 版规范，V00、V05 的两个 Z = 1 也是正确的。

### 5.8 红线核对与提案

| 红线 | Stage 2A（跑了三次，结果相同） | Stage 2B（重跑） |
|---|---|---|
| 未解释的分歧全部回放 | 没有未解释的分歧 | 4 条，全部回放 5 遍，4/4 DETERMINISTIC |
| 非 UDF 的 SIGILL | 0 | 0（第一轮的 24 条是 sidecar 缺口，修好之后不再出现） |
| 意外的 SIGBUS / SIGSEGV | 0 | 0 |
| 生成器 / 地址引擎 / sidecar 引发的异常信号 | 0 | 0 |
| 白名单命中 | 36（全是 `udf-si-code`） | 0 |
| 熔断 | 无 | 无 |

- **不需要写提案的**：FCVTZS 那 24 条。它是我这边的 sidecar 缺口，按任务书的红线修好重跑，不属于架构差异或 QEMU 缺陷。
- **提案的处理**（**用户 2026-12-25 定：不写进白名单、保留为待核实差异**）：草案原在 `s2_boundary/whitelist_proposals.jsonl`，现在改名成 `whitelist_proposals.jsonl.parked`——
  调度脚本只认前者，所以不会再被自动加载；这 4 条在之后的对拍里继续算未解释、照常触发回放。下面是当初的草案和它的局限，留作记录。
  `kunpeng920-fjcvtzs-flushed-denormal-zflag`：`rule_type` = `machine_exception`，
  `status` = `known_bug`，`version_scope` = `all`，`mnemonic` = `FJCVTZS`，按机器分两侧（`kunpeng920`、`firefly-9078` 一侧，其余支持
  `FEAT_JSCVT` 的机器一侧），两侧预期都是正常结束、沙箱不变；依据写了规范出处、4 条实测、回放与定向实验的位置。
  **这条规则偏宽**：现有白名单格式里，一侧的预期只能写结束方式、哪些寄存器可能变、沙箱改动字节数，没法写“Z 应该是 1 还是 0”，
  也没法指代“这条指令的目的寄存器”（只能把 x0–x30 全列上）。于是 FJCVTZS 上别的结果差异也会被它解释。
  调度脚本发现 `whitelist_proposals.jsonl` 存在且非空时会自动把它当追加白名单，所以当时提了两个选择：
  ① 给白名单格式加“NZCV / FPSR 的预期值”和“目的寄存器”两项，把这条收紧（要改 `gen/diff_results.py` 和它的测试）；
  ② 不收进去，这 4 条在之后的对拍里继续算未解释。**您定的是 ②**；日后要是想收成一条写得紧的规则，得先做 ①。冻结的 `cross/whitelist.jsonl` 没有动。

## 6. 环境清理

- **冻结区零改动**：`template_builder/`（12-24 以来 0 个文件被改）、`runner/`、`common/`（`common/testcase.h` 的修改时间是 12-24 11:42，是您自己的改动，我没碰）、
  `cross/b01`–`b05` 与 `cross/faults`（指纹 116/116）。`cross/` 里本轮只改了允许改的 `cross/whitelist.jsonl`。
  `cross_campaigns/all7_smoke/`、各机 `runs/<机器>/` 的上一阶段产出没有覆盖；新的东西只在 `runs/cortex-a520-9247/`、`data/`、`s2_boundary/` 和上述代码、文档里。
- **目标机**：八台都查过 `/tmp`，没有 `el0_*` 残留（板上的 `/tmp/el0_mte_probe_t6` 已删）。`~/el0_mvp/` 每台 58–69 MB，`~/el0_mvp/cross_campaigns/` 每台 3.5–5.5 MB。
  本轮没有往目标机放大文件。

  | 机器 | 家目录可用 / 总量（已用） |
  |---|---|
  | `zgc-9079` | 21G / 29G（25%） |
  | `kunpeng920` | 99G / 437G（77%） |
  | `pi-4b-4` | 5.9G / 29G（79%） |
  | `firefly-9057` | 460G / 938G（49%） |
  | `firefly-9067` | 1.7T / 1.8T（2%） |
  | `firefly-9078` | 74G / 98G（21%） |
  | `cortex-a720-9247` / `cortex-a520-9247`（同一块板） | 20G / 54G（63%） |
  | 本机 `/` | 608G / 672G（5%）；`/tmp` 6.7G / 7.2G |

- **临时 ssh-agent**：PID 298199（12-24 23:07 启动）已用 `ssh-agent -k` 结束并确认进程不在了，环境文件 `/tmp/el0_mvp_agent.env` 随后删除；
  桌面自己的 `gcr-ssh-agent`（2296）和 `/usr/bin/ssh-agent -D …`（15472）没有动。私钥没有落盘、没有打印。
- **本机临时文件**：`/tmp/el0_t6_scratch/`（备份、补丁脚本、下载的 Linux 源码、试分桶与对拍的临时目录）和测试用的 `/tmp/el0_a76_*`、`/tmp/el0_wltest_*` 都已删除。
- `el0_mvp/` 下没有 `__pycache__`。

## 7. 文档层收口（2026-12-25，您拍板之后）

**您的三项拍板**：

1. `version_scope` 超出：**维持现状**（报告提示、不自动作废），暂不改动。
2. 探针读内核配置：**本轮不做**；以后把能力档案升级成三层（硬件 / 当前模式可见 / 执行器可测）时再统一设计。
3. 旧生成器的 `Rm` 加 `M` 拆位域缺口、`gen_buckets.py --naming number` 里没定义的 `existing_buckets()`：**本轮都不改**，保留问题记录
   （任务 3–6 直接走新的 `gen/insn_utils.py`，不会踩旧生成器的这个缺口）。

**这一轮只改了文字和记录**：没有改任何主流程的筛选、执行、对拍代码；没有重跑旧结果和探针；`data/instruction_semantics_v1.jsonl` 没有重新生成
（sha256 仍是 `0674d5c4…` 开头，`mte` 挂起组没有动）；`FEAT_MTE` 的 EL0 可见值没有改；`cross/whitelist.jsonl` 没有动。

**五条更正落在哪里**：

| 条目 | 改法 | 落在哪里 |
|---|---|---|
| 1. `raw_id_regs` 的语义 | 写明它是“Linux EL0 内核仿真过滤后的可见 ID 值”，不是硅片原始值；字段名不改、探针不重跑，待 schema 升级时再考虑加别名 | README 第 6 节、12.2；本报告第 1 节 |
| 2. MTE 的挂起理由 | 统一成：“硅片实现 `FEAT_MTE`、当前内核未编 `CONFIG_ARM64_MTE` 致 EL0 不可见且缺少完整标签检查语义；直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；证据位于 `runs/cortex-a520-9247/mte_probe/`”。删掉了“只有 QEMU 支持 MTE”“A720 没有 MTE”这类说法 | README 第 6、7.5、10、11、12.1、12.2、12.3 节（7.4 是上一轮已经更正过的，这次核对过）；本报告第 1、4 节 |
| 3. QEMU 的 MTE2 不一致 | 记成 README 12.2 的【参考模型缺陷】；不写进白名单，不改 `FEAT_MTE` 的 EL0 可见值，不动 sidecar 的 `mte` 挂起组 | README 11、12.2；本报告第 4 节第 7 条 |
| 4. A520 / A720 的表述 | 涉及两者对比的地方统一写：“在当前内核下的 EL0 可见能力集合一致，因此进入相同桶；2255 条试跑一致不代表隐藏硬件特性完全相同” | README 7.5；本报告第 1、4 节 |
| 5. 问题队列的备注 | `feature_ast`（52 条 SME2）、`LDAP1` / `STL1`（缺 `FEAT_LRCPC3`）、`existing_buckets()`、`affected_by_lse2` 的 `acq_rel` 字面与实测差异、`version_scope` 保守策略，五项都在 README 12.2 留了档 | README 12.2：`feature_ast` 和 `version_scope` 是这次补的两行，`acq_rel` 那一行加上了 sidecar 口径的说明，其余三行原来就有、这次加上了您的决定 |

**改动清单**：

- `README.md`：第 6 节（`raw_id_regs` 的语义、第 2 条 MTE 表述）、7.5（“特性档案”一行、试跑段落、MTE 探查段落）、第 9 节（四条各加上“用户 2026-12-25 定”）、
  第 10 节（`all7_smoke` 里 MTE 那一句）、第 11 节（MTE 那一条、“QEMU 的 ID 寄存器不等于指令真的实现了”那一条）、12.1（`mte` 行、“MTE 这一组的现象”）、
  12.2（MTE 行、“档案判成没有”行、QEMU MTE2 行、acq / rel 行、`Rm` 加 `M` 行、`existing_buckets()` 行；新增 `feature_ast`、`version_scope` 两行）、12.3（MTE 行）。
- `s2_boundary/report.md`：就是本文件。开头加了收口说明；第 1 节（`raw_id_regs`、MTE、A520 试跑）；第 2 节（`version_scope` 的拍板）；
  第 4 节（第 1–7 条）；新增本节；后面转录里那句旧说法加了标注。
- 核对后没有改：`data/instruction_semantics_v1.md`（没有旧表述）、`data/instruction_semantics_v1.jsonl`、`cross/whitelist.jsonl`、
  `machines/hardware_profiles.json` / `.md`，以及所有 `.py`、`.c`、`.h`。

**收尾复核**（2026-12-25 01:07 实跑）：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → 退出码 0，**116 个 OK、0 个不是 OK**；
`el0_mvp/` 下没有 `__pycache__`；这一段时间戳晚于 01:02 的文件只有 `README.md` 和本文件两个（冻结的 `template_builder/`、`runner/`、`common/`、
`cross/b01`–`b05`、`cross/faults`、`cross_campaigns/all7_smoke/` 都没有动；`common/testcase.h` 的修改时间仍是 12-24 11:42，您自己的改动）。







---

## 8. 任务 3–6 收尾（2026-12-25 04:50 前后）

- **冻结区**：`cd cross && LC_ALL=C sha256sum -c ../machines/cross_frozen.sha256` → 116 个通过。`cross/whitelist.jsonl` 的修改时间仍是 12-24 23:58
  （任务 3–6 没有动它，新差异只进了提案文件）；`common/testcase.h` 仍是 12-24 11:42（您改的那处注释还在）；`template_builder/` 和 `cross/`
  （不含 `cross_campaigns/`）12-25 以来没有任何文件被改。
- **本地**：`cross_campaigns/s2_boundary/` 共 13 MB、471 个文件，没有 `cases.bin`、`cases_meta.jsonl`、`bucket.json`、`.part/`。
  留下的是批次日志（1.7 MB）、各桶的对拍报告、各桶的 `s2a_sigs.json`（最大的 3.4 MB）、QEMU 浓缩子集报告、回放证据（`diffs/` 下三个批次的迷你用例、
  各机 5 遍的结果、`replay_report.md`，以及 FJCVTZS 的 `replay_with_qemu/`、`fjcvtzs_probe/`，共 1.3 MB）和第一轮的存档（2.8 MB）。
- **目标机**（8 台、7 个连接，A720 与 A520 同一块板）：`~/el0_mvp/cross_campaigns/s2_boundary/` 下没有任何文件，空目录已用 `rmdir` 收掉；
  `~/el0_mvp/cross_campaigns/` 下没有大于 5 MB 的文件；`/tmp` 下没有 `el0_*`。

  | 机器 | 家目录可用 / 总量（已用） |
  |---|---|
  | `zgc-9079` | 21G / 29G（25%） |
  | `kunpeng920` | 99G / 437G（77%） |
  | `pi-4b-4` | **5.9G** / 29G（79%），与开跑前一样 |
  | `firefly-9057` | 460G / 938G（49%） |
  | `firefly-9067` | 1.7T / 1.8T（2%） |
  | `firefly-9078` | 74G / 98G（21%） |
  | `cortex-a720-9247` / `cortex-a520-9247` | 20G / 54G（63%） |
  | 本机 `/` | 608G / 672G（5%）；`/tmp` 6.6G / 7.2G |

- **临时 ssh-agent**：PID 314436（`ssh-agent -s`，12-25 02:45 启动）在所有机器相关的步骤做完之后用 `ssh-agent -k` 结束，
  `pgrep` 确认进程已不在；环境文件 `/tmp/el0_s2_agent_env` 随后删除。桌面自己的 `gcr-ssh-agent`（2296）和 `/usr/bin/ssh-agent -D …`（15472）没有动。
  私钥没有落盘、没有打印。
- **本机临时文件**：`/tmp/el0_t6b_scratch/`（备份、汇总与拼装报告的脚本、日志）在写完这份报告后删除；定向实验用的临时批次目录、
  测试的临时目录都已不在。`el0_mvp/` 下没有 `__pycache__`。
- **回归**（修补之后又跑了一遍）：`test_decode_gates` 36、`test_skeleton_pool` 24、`test_env_profiles` 34、`test_insn_operands` 41、`test_insn_utils` 35、
  `test_whitelist` 69（68 过 1 跳过）、`test_replay_selfproof` 13（离线）；加 8 台真机参与的自证 13/13（04:49，9 台机器各 5 遍）；
  `build_semantics.py --check`、`build_skeleton_pool.py --check` 通过。

> **说明**：以下（从“GLM对用户输出”这一行起）是 2026-12-24 晚到 12-25 这一轮对话输出的转录，不是这份汇报的正文，正文到第 8 节为止。
> 转录按时间顺序留着，所以里面有先说错、后来更正的话（下面第一条批注就是）；汇报以第 1–8 节为准。

GLM对用户输出：
任务书已读完，冻结基线复核 116/116 没问题。现在在只读预检阶段——先核对现有代码（生成器里挂起集合和对齐规则是硬编码的，白名单里 `by_machine` 还点名了 `qemu-aarch64`），再把文件结构列出来。

预检进展汇报（只读部分已完成）：

- **档案结构**：已区分 `feats` / `feats_absent` / `feats_unknown`（`FEAT_CHK`、`FEAT_D128` 在九份档案里都记为“无法判定”，没有被默认写成 false）和 `behavior_traits`（`value` + `how` + `evidence`）。
- **A720 的 MTE 原值**：`ID_AA64PFR1_EL1 = 0x0000000000000021`，`MTE[11:8] = 0`——~~是**硅片本身没有实现 MTE**，不是内核 `AT_HWCAP2` 没暴露~~
  **【2026-12-25 标注：这一句是错的，已被取代。** `raw_id_regs` 记的是“Linux EL0 内核仿真过滤后的可见 ID 值”，不是硅片原始值；硅片实现 `FEAT_MTE`，
  当前内核未编 `CONFIG_ARM64_MTE` 致 EL0 不可见且缺少完整标签检查语义。直接试探显示 22 条 `FEAT_MTE` 可执行且与 QEMU 一致，
  3 条 `FEAT_MTE2`（LDGM/STGM/STZGM）板上与 QEMU 均未定义；证据位于 `runs/cortex-a520-9247/mte_probe/`。见第 1、4、7 节和 README 12.1、12.2**】
  （`AT_HWCAP2 = 0x801af3ff` 也没有 MTE 位，这个读数本身是对的。）
- **52 条 `feature_ast`**：全部是 SME2 多向量指令，没有任何一个成员实现 `FEAT_SME2`，稍后用程序逐条核实。
- **磁盘**：本机 608G 可用；最紧的是 `pi-4b-4`（5.9G 可用，已用 79%），其余都在 20G 以上；各机 `~/el0_mvp/cross_campaigns/` 都只有 3.5–5.5M，`/tmp/el0_*` 无残留。
- **发现一处遗留**：板上 `~/el0_mvp/probe/probe_hw.c` 还是旧版探针（上次没有 rsync，新探针是在临时目录里编的）。给 A520 跑探针前我先把当前源码同步过去重编。

A520 的探针跑出来了，有一个需要先告诉你的发现，我再读一段对拍代码就做执行验证。

A520 试跑结果出来了：七个桶 2255 条对拍全部与成员一致（0 未解释）。再核一下“EL0 读到的 `ID_AA64MMFR1_EL1` 与内核自己读到的值不一样”这件事的出处，然后给你完整的任务 0 汇报和文件结构清单。

任务 0 的预检查出一个需要更正的事实，先报告：

- **EL0 读 ID 寄存器不是硬件原值**：Linux 对 EL0 的 `mrs` ID 寄存器一律走内核仿真（`arch/arm64/kernel/cpufeature.c` 的 `mrs_hook`，文档 `cpu-feature-registers.rst`），返回的是“全系统安全值 + 只保留 `FTR_VISIBLE` 字段”。板上实测吻合：EL0 读 `ID_AA64MMFR1_EL1 = 0x0000100000000000`（只剩可见字段 AFP），内核自己读到的是 `0x1001111010/1312122`；`REVIDR_EL1` EL0 读到 0，sysfs 里是 1/3。
- **所以 A520 与 A720 的 EL0 读数必然相同**（全系统安全值），不是“两种核特性一样”的证据。
- **A720 “没有 MTE”这个旧结论是错的**：该内核没编 `CONFIG_ARM64_MTE`，MTE 字段被隐藏成 0。直接执行 `ADDG/SUBG/IRG/GMI/SUBP/SUBPS`，A720 核和 A520 核都正常执行，结果与 QEMU `-cpu max` 逐位相同——**硅片实现了 FEAT_MTE，只是内核不支持、不暴露**。你 12-23 文档里写的“有 MTE”是对的。

A520 试跑 7 个桶 2255 条全部与成员一致，0 未解释。我把 25 条 MTE 模板也在两种核上跑一遍，把这个事实的证据补全。

任务 0 的执行部分完成，汇报并给出接下来任务 1–2 的文件结构（任务书已定范围，我列完就继续做）。

## 任务 0 阶段汇报

**A520 入档（零改代码）**
- 删了 `probe/feat_rules.h`、`probe/read_ids.c`（全仓确认无代码引用，只有 README 和任务书提到）。
- `ssh_targets.txt` 加了 `cortex-a520-9247 … pin_cpu=1-4`；板上 `~/el0_mvp/probe/` 的旧探针源码换成当前版重编，绑 cpu1-4 跑探针，并入档案。此刻主流程四个脚本一行未改，`gen_buckets.py` 就认出了它。
- **它进的是和 A720 完全相同的桶**（主流程代码未改时试分桶，`cases.bin` 与 `all7_smoke` 逐字节相同）：

| all7_smoke | 8 台试分桶 | 成员数 |
|---|---|---|
| `b_8a9d31e3` | `b_c3deb2a3` | 8 → 9 |
| `b_90d19185` | `b_ea0a20ce` | 7 → 8 |
| `b_146a182e` | `b_e7d9a61e` | 5 → 6 |
| `b_fd028415` | `b_d1f70ac4` | 4 → 5 |
| `b_f1292126` | `b_01a18228` | 3 → 4 |
| `b_2d9ef37c` | `b_e7526744` | 2 → 3 |

- A520 核试跑 `all7_smoke` 七个桶：2255 条对拍 0 未解释分歧，自检 8 条全过。
- 25 条 MTE 模板在 A720/A520 核上执行：22 条 FEAT_MTE 的正常执行且与 QEMU `-cpu max` 逐字节相同；3 条 FEAT_MTE2 的 `LDGM/STGM/STZGM` 两边都是未定义指令（QEMU 的 ID 寄存器说支持 MTE2 但指令没实现——参考模型自身的一处不一致，只差 `si_code`）。证据留在 `runs/cortex-a520-9247/mte_probe/`。

**52 条 `feature_ast`**：全是 SME2 多向量指令，10 份档案上 520 次判定全部是“缺 `FEAT_SME2`”，求值器没走到位域枚举，无误判风险。

## 任务 1–2 的文件结构

**新建**：`data/instruction_semantics_v1.jsonl`（自动生成）、`gen/build_semantics.py`、`gen/insn_utils.py`、`tests/test_insn_utils.py`（任务书没列，纯函数没有测试我不放心，加的）、`s2_boundary/report.md`（任务 0–2 部分）、`runs/cortex-a520-9247/`。
**修改**：`gen/gen_single.py`、`gen/gen_buckets.py`（改读 sidecar，去掉硬编码的 `SUSPENDED_FAMILIES` 和 17 个指令组）、`gen/diff_results.py`（白名单治理字段校验 + `sem` 筛选）、`cross/whitelist.jsonl`、`tests/test_whitelist.py`、`machines/hardware_profiles.json/.md`（重新生成：多了 A520，MTE 挂起后各机统计变化）、`README.md`、`probe/derive_features.py`（只改说明文字）。
**不动**：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`、`cross_campaigns/all7_smoke/`。

现在开始写 sidecar 生成脚本。

Sidecar 已生成并自检通过（1570 条模板，`--check` 可复现；pauth 48、mte 25；交叉核对发现旧 17 组规则漏了 `LDAP1`/`STL1` 两条，稍后单独说）。现在把 `gen_single.py` / `gen_buckets.py` 改成读 sidecar。

回归通过：用改读 sidecar 后的代码按七台机器加 QEMU max 重新生成，六个桶和 faults 的 `cases.bin`、`cases_meta.jsonl` 与 `cross_campaigns/all7_smoke` 全部逐字节相同（临时目录里比的，没动 all7_smoke）。顺便确认一下 LDAP1/STL1 那两条落在谁的指令池里，再重新生成十份档案。

任务 1 的重构这一段收尾了，小结一下现状再往下做任务 2.1：

- `gen_single.py` / `gen_buckets.py` 已不含任何名单（`SUSPENDED_FAMILIES`、`ALIGN_STRICT_GROUPS` 都删了），挂起集合和对齐规则读 sidecar。
- 十份档案重新生成：**只有每台的 `mvp` 段变了**（`feats`、行为特性、ID 读数等逐字段相同）。QEMU max 的指令池 1138 → 1113，25 条 MTE 模板从“本机特性不满足”挪进暂存队列；七台真机和 A520 的指令池条数不变。
- 之前提到的 `LDAP1`/`STL1`：它们要 `FEAT_LRCPC3`，十份档案里没有一台的指令池含这两条，所以旧的 17 组规则漏掉它们**没有影响任何已生成的用例**；sidecar 的修正只在以后有 LRCPC3 机器进来时才起作用。
- 顺带发现一个旧问题（不在本轮清单里，没动）：`gen_buckets.py --naming number` 分支调用的 `existing_buckets()` 在文件里没有定义，真用会 `NameError`。那是“重写冻结基线”才用的路径，本来就不该跑，写进汇报里。

现在做白名单治理字段。

在写测试前发现一处需要核实的语义点：sidecar 里 `affected_by_lse2` 对 57 条 acq_rel 模板（LDAR/STLR 一族）记的是 `true`，而我上次从规范里摘的对齐规则里这一族走的是“nAA == 0 且跨 16 字节块”那条，字面上不涉及 LSE2。但实测没有 LSE2 的机器对块内非对齐的 LDAR/STLR 确实报 SIGBUS。先回规范原文核对，再决定这个字段怎么记。

核实结果：规范 2026-09 版 `AArch64_UnalignedAccessFaults()` 的字面确实是 acqsc/relsc 一族只看 nAA 和 16 字节块、不涉及 LSE2；但六台无 LSE2 真机、QEMU `-cpu cortex-a76` 实测都在块内非对齐的 LDAR/STLR 上报 SIGBUS，有 LSE2 的照常执行。这一点我上次已经写进 sidecar 文件头的 `align_rule = block16` 说明里了（“规范字面与 FEAT_LSE2 无关；实测……”），`affected_by_lse2` 按任务书的口径（与现有 502 条规则对齐）对这一族记 `true`，和实测一致，不用改。继续补测试。

白名单治理这一块做完了，进展汇报：

- `cross/whitelist.jsonl` 5 条都补了 `rule_type` / `status` / `version_scope`；`unaligned-atomic-by-lse2` 现在是 `feature_rule`，助记符清单换成了 sidecar 的 `sem: {mem_class: [atomic, exclusive, acq_rel]}`，依据里原来点名的机器（qemu、cortex-a720-9247、cortex-a76、neoverse-n1）都去掉了。
- `diff_results.py` 会校验这些字段：缺失或取值不合法、`feature_rule` 却按机器分两侧或文字里带机器/模拟器代号、`machine_exception` 却按特性分，都直接报错；QEMU 版本超出条目的 `version_scope` 时报告里给注意（仍照常对拍，不自动作废——这是我定的保守口径，可以在汇报里再议）。
- `tests/test_whitelist.py` 从 46 项加到 70 项（含 `-cpu cortex-a76` 真实结果那一组），**70 项全过**；七机六个桶加 faults 用新白名单重跑对拍，结果和以前一样（分歧全部解释、退出码 0）。
- `gen/` 硬编码核对：没有任何按机器代号的分支；剩下参与判断的只有 `.log` 里 `qemu:` 这个日志格式的键，和一个专门用来拒绝机器名的校验名单。其余都是文档、帮助和报告文字，汇报里逐条列。

接下来写 `gen/insn_utils.py`（任务 2.2）。先看模板的位域和约束结构。

任务 2.2 完成：`gen/insn_utils.py`（纯函数，只 import `re` 和 `collections`）加 `tests/test_insn_utils.py`，31 项全过。其中一项是拿已有的 16422 条指令池样本反过来验证 `check_insn(policy="main")`：只有 7 条被标出，全是同一类（`FMLS_asisdelem_RH_H`，每个机器集一条）——这是现有生成器的一个小缺口，稍后在汇报里细说。现在更新 README。

任务六的子任务 0、1、2 都做完了，测试全过，冻结区没有改动。完整汇报在 [s2_boundary/report.md](/home/asus/桌面/毕设——ARM模糊测试/el0_mvp/s2_boundary/report.md)，子任务 3–6 没动。

## 做了什么

- **任务 0**
  - `probe/feat_rules.h`、`probe/read_ids.c` 已删，全仓库无引用；冻结指纹复核 116/116。
  - 52 条 `feature_ast` 模板全是要 `FEAT_SME2` 的，没有任何成员的指令池含它们，不存在误判。
  - `cortex-a520-9247` 入档：只加了一行 `ssh_targets.txt`（`pin_cpu=1-4`），没改任何筛选、执行、对拍代码。
  - A520 会加进 A720 在的每一个桶，用例不变；新桶名与 `all7_smoke` 的对照表在报告里。
  - A520 试跑七个桶：有效对拍 2255 条，16 条分歧全部由白名单解释，未解释 0 条，结果与 A720 逐字节相同。
- **任务 1**
  - sidecar `data/instruction_semantics_v1.jsonl` 覆盖 1570 条模板（候选 1545 加 PAuth 48），暂存 pauth 48、mte 25。
  - 访问字节数判不出的有 73 条，记成 `null`，清单在 `.md` 里。
  - `gen_single.py`、`gen_buckets.py` 里的两张名单都删了，改读 sidecar。
  - 回归：七台加 QEMU 重新生成 `all7_smoke` 的七个桶，`cases.bin` 逐字节相同；十份档案重新生成，只有 `mvp` 段变了。
- **任务 2.1**
  - 白名单 5 条都补了 `rule_type`、`status`、`version_scope`；LSE2 那条的助记符清单换成了 sidecar 的 `mem_class`，依据里不再出现机器名。
  - `diff_results.py` 把治理字段当必填项校验，写坏了直接报错。
  - `test_whitelist.py` 从 46 项加到 69 项（带 `-cpu cortex-a76` 结果是 70 项），全过。
  - `gen/` 里没有任何按机器代号的分支；参与判断的只有 `.log` 的 `qemu:` 行键和一个专门拒绝机器名的校验名单。
- **任务 2.2**
  - `gen/insn_utils.py` 是纯函数模块，含 `encode_with_regs`、`check_insn` 和打包前的中间表示。
  - `test_insn_utils.py` 31 项全过，其中一项是拿已有的 16422 条指令池样本反过来验证 `check_insn`。

## 需要您知道的

1. **MTE 的说法要更正**：之前我写的“A720 没有 MTE”是错的，您 12-23 文档里的“有 MTE”是对的。硅片实现了 FEAT_MTE，是内核没启用，所以 EL0 读到 0。档案现在仍把这类字段判成“没有”而不是“未知”，已记进 README 12.2。
2. **EL0 读到的 ID 寄存器是内核仿真的值**：同一台机器上所有核读到的相同，所以按特性档案分桶分不出大小核，A520 和 A720 的档案逐字段相同。
3. **规范字面与实测不一致（待查）**：规范 2026-06、2026-09 两版都写带 acquire/release 语义的访存在 16 字节块内非对齐不报故障、与 LSE2 无关；但六台无 LSE2 的真机和 QEMU `-cpu cortex-a76` 对 LDAR/STLR 都报 SIGBUS。现在按实测处理，不影响已有结论。
4. **现有生成器的一个小缺口**：16 条按元素的 SIMD 模板，第三个寄存器编号拆成两个位域，生成器分开分配会撞号。已有样本里有 7 条（都是 `FMLS_asisdelem_RH_H`），读在写之前、各方一致，结果不用动。
5. **`gen_buckets.py --naming number` 现在不能用**：它调用的 `existing_buckets()` 没有定义，是历史遗留。这条分支只用于重写冻结基线，我没改。
6. **做任务 6 时注意**：`ssh_targets.txt` 现在是八行，不带 `--machines` 会按八台分桶，README 第 10 节加了提醒；`pi-4b-4` 家目录只剩 5.9G，是最紧的一台。

## 需要您定的

- **模拟器版本超出 `version_scope`**：我现在只在报告里提示，条目照常参与解释。要不要改成自动作废？
- **探针要不要读内核配置**：读了才能把“内核没启用”和“硬件没有”分开，现在只影响 MTE。
- **生成器的小缺口和 `--naming number`**：两处都无害，我都没动；要修的话说一声。

## 清理

- 冻结区零改动，`cross/` 里只改了允许改的 `whitelist.jsonl`；`common/testcase.h` 您的改动没碰。
- 八台目标机 `/tmp` 没有 `el0_*` 残留；本轮没有往目标机放大文件。
- 临时 ssh-agent 已关闭并确认进程不在，环境文件已删；本机临时目录已清。
- README 已同步更新（目录树、第 4/6/7/9/10/11/12 节，新增 7.5 A520）。
