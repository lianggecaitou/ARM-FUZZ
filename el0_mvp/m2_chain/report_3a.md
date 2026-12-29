# 任务七（M2-a）报告：多指令依赖链生成器、序列级检查与 Stage 3A 小规模噪声测试

日期：2026-12-29。对应《ARM功能性模糊测试，任务七.md》。全部命令在 `el0_mvp/` 下执行；种子 20261225。

> 数值口径：本报告按实际生成、执行和文件统计记录；与任务书的估算或不一致处，以本报告的实际值为准。3A 现场实际 212 MB，暂时保留，是否压缩以后再讨论。

一句话结论：**2,000 条链 × 8 组环境 = 16,000 条多指令用例，8 台真机 + QEMU（`-cpu max`）全部完整执行（100%），不带白名单对拍 15,999 条一致、
1 条分歧——就是已知的两台鲲鹏 920 上 `FJCVTZS` 的 Z 标志差异在链末的级联，回放 5 遍 × 5 台 DETERMINISTIC；其余分歧 0，SIGSEGV / SIGBUS / SIGILL 0，
生成器与 `check_seq` 没有需要闭环修复的问题。**

---

## 1. 任务 0：只读核对

### 1.1 执行器常量（`runner/runner_el0.c`、`common/testcase.h`，一个字节没改）

| 项 | 值 | 对本任务的含义 |
|---|---|---|
| `MAX_INSNS` | 16 | 序列长度上限 16 步（任务书 2.1 的“长度 1–16”） |
| `CODE_PAGE_ADDR` / `CODE_PAGE_SIZE` | `0x20000000` / `0x1000` | **`code_page_size = 4096`** |
| `CODE_PROLOGUE_BYTES` = `CODE_TEST_OFFSET` | 8 | 序言是 2 条 `ldr`（借 x16 / x30 从页尾字面量池取回初值），测试指令从页内偏移 8 起 → **`code_base_offset = 8`**；`pc_offset = pc − (CODE_PAGE_ADDR + 8)` |
| 字面量池 | `CODE_LIT_X16_OFFSET 0xFF0`、`CODE_LIT_X30_OFFSET 0xFF8` | PC 相对加载的落点限定在这两段与“序言 + 本条序列”之内（3.3 节） |
| `BRK0` | `0xD4200000` | `code[L]`，撞上它且 `pc_offset == 4L` 才算完整执行 |
| `struct TestCase` / `TestResult` | 888 / 832 字节 | code 字段在字节偏移 816，17 个字（16 条 + BRK0，其余补 BRK0） |

`check_seq` / `build_seq_ir` / `pack_seq_ir` 的 `code_base_offset` 都是**必填的关键字参数**（不给默认值 0，免得有人拿 0 当真值）；
本仓库里所有调用处传的都是 8。

### 1.2 兼容改动（单指令 API 与测试 100% 兼容）

| 文件 | 改动 | 回归 |
|---|---|---|
| `gen/insn_utils.py` | 新增常量（`BRK0`、`MAX_SEQ_STEPS`、`SEQ_SAFE`、`SEQ_SP_RANGE`、`ENVELOPE_SPAN/ALIGN`、`ROLE_LIMITS`）与 8 个纯函数：`check_reg_roles`、`seq_ops`、`seq_mem`、`mem_address`、`check_seq`、`build_seq_ir`、`pack_seq_ir`（以及给 `seq_mem` 用的寻址推导）。既有函数签名与行为不变 | `test_insn_utils.py` 35 → **46 项**（新增 S1–S11：必填关键字、3 步链、打包 / 888 / BRK0 / 偏移 816、单步与 `build_ir`/`pack_ir` 逐字节相同、32 个不变量反例、`code_base_offset` 敏感性、角色错误、`seq_ops`、`seq_mem`、拒绝打包、本机 QEMU 真跑）全过；`test_insn_operands.py` 41 项不变 |
| `gen/inspect_results.py` | `insn_count_of`（TestCase 的 insn_count → 元数据 → 1）；`outcome` 的正常结束判据改为 `pc_offset == 4 × insn_count`；`outcome_note` 能说出“第几步之后撞上 BRK” | 单指令目录的类别不变（`test_replay_selfproof.py`、`test_whitelist.py`） |
| `gen/show_case.py` | 多指令的来源标签；代码页清单逐步打印反汇编并标出锚点；序列没有单一访存起点时跳过“读进来的值核对” | 3A 回放报告生成时用到（4.3 节） |
| `gen/diff_results.py` | `env_of` 带上序列字段（`seq_id`、`mode`、`anchor_indices`、`contains_kp920_watch`…）；寄存器重叠检查一节把序列单独计数（`chains`） | `test_whitelist.py` 69 项（68 过 + 1 项原有跳过） |
| `gen/replay_diffs.py` | 报告里的环境元数据 `ENV_KEYS` 加序列字段 | `test_replay_selfproof.py` 13 项 |

`diff_results.py` 没有 `--no-whitelist`：`--whitelist <空文件>` 就是不带白名单（报告里写明“`…` 里没有条目：所有分歧都按未解释处理”）。

## 2. 生成器 `gen/gen_chain.py`

### 2.1 性能：热路径零 llvm-mc

| 指标 | 值 |
|---|---|
| 生成 2,000 条链（含 8 组环境绑定、每个 seq_ir 独立过 `check_seq`） | **17.769 秒** |
| llvm-mc | 只在全部生成**之后**调用：反汇编 1 批 + 版本 1 次 = **2 次、0.062 秒**（`llvm-mc` 20.1.2） |
| 生成过程的子进程 | 0（`tests/test_gen_chain.py` G3 把 `subprocess.run` / `Popen` 换成抛异常的桩，小规模生成全程不触发） |
| 解码不出的编码 | 0 |
| `asm_mismatch` | 31 / 17,295 个唯一编码（0.18%），全是 llvm-mc 的别名写法：`sbc`+`zr` → `ngc`、`msub`+`zr` → `mneg`、`orr`+`zr` → `mov`、`madd`+`zr` → `mul` 等；编码本身与骨架一致 |
| 确定性 | 同一种子两次生成 `cases.bin` 的 SHA-256 相同；换种子不同（G6） |

### 2.2 活跃池与覆盖率

- 骨架池 1113 条模板，多指令主轨去掉 UDF 1 条与独占访问族（`mem_class == exclusive`）24 条 → **多指令有效活跃池 1088 条**。
- **覆盖率 100%（1088 / 1088，红线 ≥ 99%）**：每条有效模板至少在一条链里出现过。最终有 1,087 个不同模板成为过锚点；唯一没有成为最终锚点的是
  `A64/ldst/ldst_regoff/PRFM_P_ldst_regoff`，它出现在 18 条链 / 144 条用例的普通步骤中。按桶的最终锚点唯一模板数是
  682 / 683、338 / 338、4 / 4、9 / 9、17 / 17、37 / 37；b_c3deb2a3 的这一条缺口不影响 1088 / 1088 的活跃池覆盖。
- 最终元数据里每条链都含桶锚点，锚点共 **3,000 个**（`general_dep` 1,000 条链各 2 个，其余三种模式共 1,000 条链各 1 个）。
  `gen_stats.json` 的 `anchors_placed = 3008` 包含生成过程中被丢弃的尝试，不是最终锚点数。

### 2.3 分桶配额与链长（任务书 4.1）

| 桶 | 成员（真机 + QEMU） | 链 | general_dep | stlf_chain | flag_chain | cross_domain_chain | 用例 |
|---|---|---:|---:|---:|---:|---:|---:|
| b_c3deb2a3 | 9 | 800 | 400 | 200 | 100 | 100 | 6,400 |
| b_ea0a20ce | 8 | 500 | 250 | 125 | 63 | 62 | 4,000 |
| b_e7d9a61e | 6 | 100 | 50 | 25 | 13 | 12 | 800 |
| b_d1f70ac4 | 5 | 120 | 60 | 30 | 15 | 15 | 960 |
| b_01a18228 | 4 | 180 | 90 | 45 | 23 | 22 | 1,440 |
| b_e7526744 | 3 | 300 | 150 | 75 | 38 | 37 | 2,400 |
| 合计 | | **2,000** | 1,000 | 500 | 252 | 248 | **16,000** |

链长（步）：2,000 条链共 17,424 步，平均 8.71。按模式：general_dep 6–16（各桶平均 10.75–11.81）、stlf_chain 4–8（5.73–6.28）、
flag_chain 4–10（6.75–8.07；b_e7d9a61e、b_d1f70ac4、b_01a18228 三个桶下限是 5，见 6.1）、cross_domain_chain 4–10（6.00–7.73；b_01a18228 下限 5）。
`case_id = seq_id × 8 + env_idx`，`seq_id` 在桶内按模式顺序从 0 连续编号，每条用例的 `seed = sha256_u64(20261225, bucket_id, seq_id, env_idx)`。

### 2.4 依赖密度（每条链的平均条数）

| 桶 | raw_near | raw_far | waw | war | STLF exact / sub / partial | STLF 双基址 / 同基址 | flag 边（每链，下限） | cross 边（每链） |
|---|---:|---:|---:|---:|---|---|---|---:|
| b_c3deb2a3 | 3.54 | 2.24 | 1.84 | 1.79 | 80 / 60 / 60 | 140 / 60 | 3.72（2） | 2.60 |
| b_ea0a20ce | 3.74 | 2.30 | 1.95 | 2.03 | 50 / 37 / 38 | 88 / 37 | 3.52（2） | 2.60 |
| b_e7d9a61e | 3.18 | 1.92 | 2.18 | 1.60 | 11 / 6 / 8 | 18 / 7 | 3.00（2） | 2.33 |
| b_d1f70ac4 | 4.02 | 2.59 | 1.89 | 2.19 | 12 / 9 / 9 | 21 / 9 | 4.13（3） | 2.33 |
| b_01a18228 | 4.62 | 2.95 | 2.39 | 2.66 | 18 / 14 / 13 | 32 / 13 | 3.74（2） | 2.82 |
| b_e7526744 | 3.81 | 2.54 | 1.84 | 2.07 | 31 / 21 / 23 | 53 / 22 | 3.58（2） | 2.81 |
| 合计 / 范围 | 3.18–4.62 | 1.92–2.95 | 1.80–2.39 | 1.60–2.66 | **202 / 147 / 151** | **352 / 148（29.6%）** | 2–4.13 | 2.33–2.82 |

按模式（各桶范围）：general_dep raw_near 3.28–5.64、raw_far 2.76–4.46、waw 2.81–3.77、war 2.26–3.80；
stlf_chain 2.33–2.91 / 0.53–0.96 / 0.49–1.00 / 0.86–1.16；flag_chain 2.24–3.20 / 1.33–3.04 / 0.71–1.46 / 0.92–1.57；
cross_domain_chain 4.25–6.41 / 0.33–0.91 / 1.08–1.77 / 0.75–2.18。

STLF 链的重叠类别与基址模式**按链序号分层**（每 10 条一组：4 exact / 3 sub / 3 partial，3 同基址 / 7 双基址，组内顺序按桶种子洗牌），
所以小桶也正好按 40 / 30 / 30 与 30 % 分：实际 exact 40.4%、sub 29.4%、partial 30.2%，同基址 29.6%，各桶“想要 = 实现”（零退回）。
同基址直连要求 `imm_l − imm_s == delta`，生成器把所有能配上的 (写, 读, delta) 三元组联合枚举出来随机挑。

flag_chain 每条至少 2 条 flag_set → flag_use 边（下限 2，各桶平均 3.0–4.13）；cross_domain_chain 每条至少 2 次跨域（平均 2.33–2.82）。

### 2.5 8 组环境（按元数据逐条核对，G4）

Env 0 整数极值、FPCR `0x02000000`、锚点 `0x8000`；Env 1 浮点四通道极值；Env 2 沿用 Env 1 的数据、FPCR 按 `seq_id % 3` ∈ {`0x02400000`, `0x02800000`, `0x02C00000`}；
Env 3 FZ / FZ16：成员全员支持 FEAT_FP16 的桶按 `seq_id % 2` 交替 `0x03080000`（FZ + FZ16）/ `0x02080000`（只 FZ16），否则固定 `0x03000000`（只 FZ）——
现在的机器里只有 b_c3deb2a3 是后者（pi-4b-4 没有 FP16），与任务书 3.7 的桶划分一致；Env 4 锚点按 `seq_id % 5` ∈ {0x4000, 0x8000, 0xC000, 0x8040, 0x4040}、
NZCV = `seq_id % 16`；Env 5–7 随机、FPCR `0x02000000`、锚点在 [0x2000, 0xE000] 内 16 字节对齐。SP 恒为 `sandbox + 0xC000`（只读）。
小规模 320 条用例逐条核对：编号、编码、锚点、双池归属、两类排除、寄存器角色、FPCR / NZCV 规则全部合规；每条用例都能由元数据
（`steps[].uid / skeleton_word / reg_map / slot_type / access_bytes`）原样重建 `seq_ir`、`check_seq` 零问题、重新打包与 `cases.bin` 逐字节相同。

### 2.6 完整执行率（SIGTRAP 且 `pc_offset == 4 × insn_count`）

**35 个（桶, 机器）组合、四种模式全部 100.00%**（红线 ≥ 99.5%）；逐桶逐机器的表在 `m2_chain/run_3a.md`“完整执行率”一节，
每台机器的结束方式都只有 `ok`。本机 QEMU 预跑也是 16,000 / 16,000（`tests/test_gen_chain.py` G11）。

## 3. Stage 3A 吞吐（`--mem none`，每台 1 遍）

执行用时：真机取自执行器日志的 `elapsed_ns`，QEMU 取进程墙钟；墙钟含推送与取回。整轮（6 桶 × 最多 9 台，含对拍）02:24:54 → 02:25:22，约 **28 秒**。

| 机器 | CPU | 条/s（各桶范围） | b_c3deb2a3 6,400 条用时 | 内核 |
|---|---|---|---:|---|
| cortex-a720-9247 | Cortex-A720（绑 cpu0,5-11） | 6,805–8,942 | 0.716 s | 6.1.44-cix-build-generic |
| kunpeng920 | 鲲鹏 920 | 5,195–5,253 | 1.218 s | 5.15.0-191-generic |
| firefly-9057 | Neoverse-N1 | 4,888–5,102 | 1.255 s | 5.4.0-216-generic |
| zgc-9079 | Cortex-A76（树莓派 5） | 4,864–4,904 | 1.305 s | 6.6.51+rpt-rpi-2712 |
| qemu-aarch64 | QEMU 9.2.1，`-cpu max`（TCG） | 4,571–4,893 | 1.308 s | 6.14.0-37-generic（宿主） |
| firefly-9078 | 鲲鹏 920 | 4,304–4,413 | 1.450 s | 5.15.0-186-generic |
| firefly-9067 | FTC862 | 3,276–3,913 | 1.734 s | 7.0.0-31-generic |
| pi-4b-4 | Cortex-A72（树莓派 4B） | 2,766 | 2.314 s | 6.12.47+rpt-rpi-v8 |
| cortex-a520-9247 | Cortex-A520（绑 cpu1-4） | 2,253–2,349 | 2.725 s | 6.1.44-cix-build-generic |

TCG 翻译开销：每条用例都是一段全新的指令序列写在同一个代码页地址上，QEMU 每条都要重新翻译一个翻译块；尽管如此 QEMU 的吞吐与 A76 / N1 同一量级
（约 0.2 ms / 条，链长 4–16 步），说明单条用例的时间主要花在灌寄存器、信号处理与沙箱哈希这些固定开销上，翻译没有成为瓶颈。
真机之间 4 倍的差距主要来自单核性能（A720 → A520），与多指令序列本身无关。逐桶逐机器的全部数字在 `m2_chain/run_3a.md` 与 `run_3a.json`。

## 4. 分歧台账（不带白名单）

### 4.1 逐桶

| 桶 | 参与机器 | 对拍 | 一致 | 分歧 | 未解释 | (a) 鲲鹏 FJCVTZS 级联 | (b) 其余 | 无法对拍 | 寄存器重叠 | 异常 |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| b_c3deb2a3 | 9 | 6,400 | 6,400 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_ea0a20ce | 8 | 4,000 | 4,000 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_e7d9a61e | 6 | 800 | 800 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_d1f70ac4 | 5 | 960 | 959 | **1** | 1 | **1** | 0 | 0 | 0 | 0 |
| b_01a18228 | 4 | 1,440 | 1,440 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| b_e7526744 | 3 | 2,400 | 2,400 | 0 | 0 | 0 | 0 | 0 | 0 | 0 |
| **合计** | | **16,000** | **15,999** | **1** | **1** | **1** | **0** | 0 | 0 | 0 |

“已解释”0 条（`m2_chain/empty_whitelist.jsonl` 是空文件；`cross/whitelist.jsonl` 一个字节没动）。各桶的对拍报告在 `cross_campaigns/m2_chain_3a/<桶>/diff_3a.md`（与 `diff_3a.json`）。

### 4.2 那一条分歧：b_d1f70ac4 case 19

- 链（`general_dep`，`seq_id = 2`，Env 3 `fpcr_fz`，FPCR `0x03080000` 即 FZ=1，14 步，锚点在第 2、14 步）：
  `st3 {v18.d,v19.d,v20.d}[0],[x13],x15 ; fmlal v18.4s,v10.4h,v13.h[2] ; frintp d18,d10 ; ucvtf h27,xzr ; fmaxnm h10,h27,h19 ; ld2 {v6.h,v7.h}[4],[x24],x15 ;
  stur b28,[x26,#2] ; fcvtzs d30,d10,#64 ; fcvtpu h1,h6 ; ld2 {v13.b,v14.b}[8],[x26] ; cls x4,x17 ; fmax v13.8h,v1.8h,v30.8h ; frintn h26,h1 ; fjcvtzs w17,d1`
- 分组：少数派恰好是 **kunpeng920 + firefly-9078**（两台鲲鹏 920），多数派 cortex-a720-9247 + cortex-a520-9247 + qemu-aarch64；
  **不同的字段只有 `out_nzcv`**（鲲鹏 `0x40000000` 即 Z=1，其余 0），X / V / SP / FPCR / FPSR 全同，沙箱逐字节相同。`contains_kp920_watch = True`。
- 与任务六的结论（`s2_boundary/report.md` 5.7 节）完全一致：输入是正的非规格化双精度数且 FPCR.FZ = 1 时，两台鲲鹏 920 给 Z = 1，
  现行 Arm ARM 要求 Z = 0（2017-12 版的伪代码与鲲鹏一致）。这里 `fjcvtzs` 的输入 d1 是由 `fcvtpu h1, h6` 写入半精度后高位清零的寄存器——
  一个正的非规格化 double；FJCVTZS 是链的最后一步，Z 位直接留在了 `out_nzcv` 里。
- **级联规模**：b_d1f70ac4 的 120 条链里 47 条含 FJCVTZS（376 条用例），其中 26 条在它之后没有再改标志位的指令（208 条用例能让 Z 位暴露），
  只有这 1 条命中了触发条件。b_e7526744 另有 4 条链经公共池含 FJCVTZS，但该桶没有鲲鹏机器，差异无从显现（2,400 / 2,400 一致）。
  其余四个桶 0 条链含 FJCVTZS。

### 4.3 回放（`replay_diffs.py --mem sparse --reps 5`）

| 类别 | 条数 | 回放 | 结论 |
|---|---:|---|---|
| (a) 鲲鹏 FJCVTZS 级联 | 1 | 5 台（kunpeng920、firefly-9078、cortex-a720-9247、cortex-a520-9247、qemu-aarch64）各 5 遍 | **DETERMINISTIC 1 / 1**：每台 5 遍逐字节相同、与原始结果相同，每遍都分成同样的两组；`m2_chain/replay_3a_kp920/b_d1f70ac4/replay_report.md` |
| (b) 其余 | 0 | — | 没有要回放的，`m2_chain/replay_3a/` 没有生成 |
| 非正常信号（SIGSEGV / SIGBUS / SIGILL） | 0 | — | 闭环红线没有触发，生成器与 `check_seq` 没有需要修的地方 |

### 4.4 白名单提案

**0 条，`m2_chain/whitelist_proposals.jsonl` 没有创建。** 本轮没有发现新的合法差异；唯一的分歧就是已知的鲲鹏 920 FJCVTZS 偏离，
按用户 2026-12-25 的决定不写进白名单、保留为待核实差异（不称“厂商已确认的 bug”），本轮只以 `contains_kp920_watch` 标注、单独分类、单独回放。

## 5. 收尾

- 冻结基线 `machines/cross_frozen.sha256`：在 `cross/` 下 `sha256sum -c ../machines/cross_frozen.sha256` → **成功 116 / 116**。
- 冻结区零改动（`git status` / `git diff HEAD --stat`）：`template_builder/`、`runner/`、`common/`、`cross/b01`–`b05`、`cross/faults`、`cross/whitelist.jsonl`、
  `cross_campaigns/all7_smoke/`、`s2_boundary/`（骨架池只读复用）、`runs/cortex-a520-9247/mte_probe/` 均无变化；`common/testcase.h` 的 mtime 仍是 2026-12-24 11:42。
- 目标机：8 台上 `~/el0_mvp/cross_campaigns/m2_chain_3a/`、`~/el0_mvp/m2_chain/` 的文件在取回结果时就删了，空目录随后用 `rmdir` 收掉（第一轮 `levels` 给小了，
  留下空目录——已在 `gen/run_chain_3a.py` 改成 3 层并复核 8 台全部“已清”）；`/tmp` 下没有本轮留下的文件；别人的文件（如 kunpeng920 上 gantiantian 的 `/tmp/el0_build*.log`）没有碰。
- 磁盘 `df -h`（`$HOME` 所在分区）：

| 机器 | 分区 | 大小 | 已用 | 可用 | 使用率 |
|---|---|---|---:|---:|---:|
| 本机（控制机） | /dev/nvme0n1p5 | 672G | 32G | 607G | 5% |
| zgc-9079 | /dev/mmcblk0p2 | 29G | 6.8G | 21G | 25% |
| kunpeng920 | /dev/mapper/ubuntu--vg-ubuntu--lv | 437G | 317G | 101G | 76% |
| **pi-4b-4** | /dev/mmcblk0p2 | 29G | 22G | **5.8G** | **79%** |
| firefly-9057 | /dev/nvme0n1p2 | 938G | 431G | 460G | 49% |
| firefly-9067 | /dev/sda2 | 1.8T | 19G | 1.7T | 2% |
| firefly-9078 | /dev/mapper/ubuntu--vg--3-ubuntu--lv | 98G | 20G | 74G | 21% |
| cortex-a720-9247 / cortex-a520-9247（同一块板） | /dev/root | 54G | 32G | 20G | 62% |

  pi-4b-4 只剩 5.8 G，本轮推上去的最大一个文件是 5.7 MB 的 `cases.bin`，跑完即删；下一轮要往它上面推大文件前得先清空间。
- 临时 ssh-agent 起了三次（真机执行那一轮 PID 425444，按文档原样跑一遍不带参数的命令 426869，最后一次复核目标机 427016）：都是 `ssh-add -` 从标准输入加载
  `~/id_ed25519`，密钥没有落盘、没有打印；每次真机工作结束后 `ssh-agent -k`，`kill -0` 确认进程已不存在，然后才删 `/tmp` 下的环境文件；
  桌面自己的 `gcr-ssh-agent`（2296）与 `/usr/bin/ssh-agent -D`（15472）没有碰。
- 本机没有留下 `__pycache__`（所有脚本用 `-B` / `PYTHONDONTWRITEBYTECODE=1`）。

## 6. 偏离、决定与遗留

### 6.1 与任务书字面不完全一致的地方（都是有意的，已写进代码文档）

1. **cross_domain_chain 的 L = 4 省掉末尾那条消费 x_b 的整数指令**：5 个环节（x_a → V → x_b → 消费 → 整数）放不进 4 步，GP → V → GP 的往返仍完整。
2. **flag_chain 的长度下限在三个桶是 5**（b_01a18228、b_e7d9a61e、b_d1f70ac4）：这些桶的独占模板没有能当 flag_set / flag_use 的，锚点要占掉一个填充步，L = 4 放不下两个单元。
3. **模式配额按逐桶表执行**：六桶逐桶配额相加为 `general_dep` 1,000 / `stlf_chain` 500 / `flag_chain` 252 / `cross_domain_chain` 248；
   任务书 4.1 的合计行写 251 / 249，与逐桶表相加不一致。实际生成按逐桶配额，合计 252 / 248；本报告以实际值为准。
   同一表头“独占模板数”的逐桶合计 1,113 是原始支持集合计数；按 2.1 去掉 UDF 1 条与 exclusive 24 条后，实际有效活跃池为 1,088。
4. **idx_value 按链取一次**（任务书没写按链还是按用例）：同一链的 8 组环境用同一个变址值，环境之间只差数据 / FPCR / 锚点。
5. **PC 相对加载的落点**限定在代码页里确定不变的两段（序言 + 本条序列、页尾字面量池），不读上一条用例留下的陈旧指令字。
6. **STLF 中间的访存锚点只用 base_0**，免得它抢在读之前成为 base_1 的参考偏移。
7. **STLF 的类别 / 基址模式按链序号分层**而不是逐条独立抽样（2.4 节）。
8. **3A 的执行通道**用 `gen/replay_diffs.py` 的 `run_remote` / `run_local_qemu`（它们接受 `--mem none`）；单指令的 `gen/run_buckets.py` 与 `cross/qemu/run_qemu.sh` 未改（它们默认 `--mem sparse`）。
   目标机上只推 `cases.bin` + `bucket.json`（执行器不需要元数据）。
9. **场景大小实际 212 MB**：`cases.bin` 合计 14.2 MB；逐步元数据（`cases_meta.jsonl`，每行 ~7 KB，含每步的 `mem` / `asm` / `reg_map`）
   约 107.9 MiB；35 份结果文件（每条 832 字节）约 89.0 MiB。任务书原估约 15 MB；本报告按实际记录。现场暂时保留、不压缩，
   之后另行讨论是否压缩或改变入库方式。

### 6.2 过程中修掉的问题

- 生成器：`mode_quotas` 把配额首项当总数（生成 3,504 而不是 2,000）；同基址直连先选写再找读导致大多退回双基址（12%–24%）→ 联合枚举 + 分层后 29.6%；
  独占模板不读 GPR 时 STLF 锚点放不进中间步（强制 `n_mid ≥ 1`）；严格对齐锚点要 16 的倍数且靠近的写立即数（`stores_stlf`）；`], <imm>` 后索引写法被寻址推导当成“基址”形式（按基址位的读写判定回写）；
  `new_wb` 没排除已写过的寄存器导致不变量 4 失败；Env 4 下多个基址各自的对齐余量（`base_align`）。
- 工具：`show_case.render` 对多指令序列 + 内存记录的用例取不到访存起点（`start` 为 None）崩溃——3A 回放报告生成时暴露，已加判定并写进 G12；
  `diff_results.py` 的“无法检查”提示把序列也算进去，措辞不准 → 单独计数。
- 编排：`run_remote` 的 `levels` 给小了，目标机留下空目录 → 改 3 层并清理复核。

### 6.3 没做的（任务书划在范围外）

Stage 3B、P / Q 屏障自差分、M3（变异 + 反馈）、PAuth / MTE / SVE / SME / pass_partial / 分支 / 系统指令、审计追踪。
另外 `insn_utils.addressing()` 对 `LD1/ST1…_asisdlsep_I*_i*`、`LD1R…_asisdlso_R*_i` 这 12 条模板的 `], <imm>` 写法仍归为 `base` 形式（Rn 其实是 RW）——
没有在原地改（单指令兼容），在 `seq_ops` / `seq_mem` 里按基址位的访问属性判定回写。

## 7. 文件清单

新建：`gen/gen_chain.py`、`gen/run_chain_3a.py`、`tests/test_gen_chain.py`（12 项）、`cross_campaigns/m2_chain_3a/`（6 个桶目录）、
`m2_chain/`（`report_3a.md`、`gen_stats.json`、`run_3a.json`、`run_3a.md`、`run_3a_exec_pass.log`（真机执行那一轮的屏幕输出）、`empty_whitelist.jsonl`、
`replay_3a_kp920/b_d1f70ac4/`）。
修改：`gen/insn_utils.py`、`gen/inspect_results.py`、`gen/show_case.py`、`gen/diff_results.py`、`gen/replay_diffs.py`、`tests/test_insn_utils.py`、`README.md`。
`el0_mvp/HANDOFF_deepseek.md` 的改动不是本轮做的（2026-12-29 00:30，内容是补 Git 仓库的说明），没有碰。

每个桶目录里：`bucket.json`（成员、模式配额、独占 / 公共池大小）、`cases.bin`、`cases_meta.jsonl`（任务书 4.2 的字段 + 兼容键 + `steps[]`）、
`results/<机器>.bin` / `.log` / `.run.json`（用时、吞吐、内核）、`diff_3a.md` / `diff_3a.json`。

## 8. 复现命令（都在 `el0_mvp/` 下执行；下面每一条都原样执行过）

```bash
python3 -I -B tests/test_insn_utils.py                      # 46 项
python3 -I -B tests/test_gen_chain.py                       # 12 项，含足量生成与本机 QEMU 真跑，约 40 秒；GEN_CHAIN_FAST=1 跳过足量那几项
python3 -I -B gen/gen_chain.py --emit cross_campaigns/m2_chain_3a        # 重新生成（同种子 cases.bin / cases_meta.jsonl 逐字节相同）；统计写到 m2_chain/gen_stats.json
python3 -I -B gen/gen_chain.py --emit /tmp/x --buckets b_d1f70ac4 --scale 0.1 --no-llvm --stats -   # 小规模试跑：不调 llvm-mc、不写统计文件（不带 --stats - 会覆盖 m2_chain/gen_stats.json）
python3 -I -B gen/run_chain_3a.py --qemu-only               # 只跑本机 QEMU（先把流程走通）；汇总写到 m2_chain/qemu_only/，回放也只在 QEMU 上做；跑完可删
python3 -I -B gen/run_chain_3a.py --no-replay               # 本轮第一轮（02:24）：8 台真机 + QEMU → 对拍（先看分歧规模，暂不回放；需要 ssh-agent 提供密钥）
python3 -I -B gen/run_chain_3a.py --diff-only               # 本轮第二轮（02:26–02:28）：复用 results/ 里的结果，重新对拍、分类、回放
python3 -I -B gen/run_chain_3a.py                           # 不带参数 = 上面两轮合起来（02:36 按这条原样跑了一遍，结果全部复用，m2_chain/run_3a.json 就是它写的）
python3 -I -B gen/show_case.py --run cross_campaigns/m2_chain_3a/b_d1f70ac4 --case 19   # 看那一条用例本身（代码页逐步反汇编、执行前）；执行后的差异看 diff_3a.md 与回放报告
```

`gen/show_case.py` 只认 `runs/<机器>/` 那种带 `results.bin` 的运行目录；3A 的桶目录结果在 `results/<机器>.bin`，要看执行后的状态得看
`diff_3a.md`（逐字段差异）或回放目录里的 `replay_report.md`（它内部调用同一个渲染函数）。
