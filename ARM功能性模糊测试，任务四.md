# 步骤 1 任务书：底座收尾验证 + pi-4b-4 格式拉齐 + Cortex-A720 最小入网摸底

本轮只做 目前封板后的收尾加固与新机摸底，**不要**提前实现骨架池、单指令边界压测、多指令依赖链生成器、SVE/SVE2 状态保存（Z/P/FFR）或 audit 审计轨。`template_builder/` 全程只读。

## 目标信息（执行前请按需确认）
- **pi-4b-4**：沿用 `ssh_targets.txt` 中已有记录（现已在线）。
- **Cortex-A720**：
  - 连接方式：ssh -i id_ed25519 cyl@cpufuzz.ddns.net -p 9247

---

## 具体任务（5 项，按顺序推进）

### 1. 核对模板库口径（只读脚本，几秒完成）
对 `template_builder/output/a64_templates_v1.jsonl` 跑一次只读统计，并把输出贴在最终汇报里，核对以下口径是否一致：
- V1 全库：`has_decode_undef`、`has_constrained_unpredictable`、`has_impdef`、`pass_partial`、以及双口径 SVE/SME（`top_group` 计数 vs `uses_sve` / `uses_sme` 计数）。
- 当前六台并集（1,076 条 `pass_all` 池）内的：`has_decode_undef`、`has_constrained_unpredictable`、`has_impdef`；以及池外满足当前六台特性与 MVP 范围、仅因 `llvm_status != pass_all` 被排除的 `pass_partial` 条数。
- 顺带确认本地私钥 `~/id_ed25519` 当前权限，若仍为 `644` 请提醒我执行 `chmod 600`。

### 2. `runner_el0` 补 2 条多指令 `--selftest` 用例
先检查 `runner/runner_el0.c` 中是否存在写死 `insn_count == 1` 的检查或隐含假设（仅报告或最小修正，不改结构体布局）。在 `--selftest` 中新增 2 条硬编码多指令用例（自检从 6 条扩为 8 条），验证 `insn_count > 1` 路径可用：
- **用例 7（正常 4 指令依赖链）**：例如 `ADD` → `SUB` → `ORR` → `STR`（或纯寄存器依赖链 + 访存），断言 `SIGTRAP`、`pc_offset == 16`（`insn_count * 4`）、最终寄存器与内存变动字节精确匹配手算结果，且无关寄存器未被污染。
- **用例 8（中途异常定位）**：4 指令链中第 3 条故意访问护栏页或未映射地址触发 `SIGSEGV`，断言 `pc_offset == 8`、第 4 条未执行（目标寄存器保持初值）、且执行器不崩溃、紧接着后续用例（如有）或进程退出干净。
- 编译新版 `runner_el0`（及按需确认 `cross/qemu/runner_el0.static` 是否一并更新；如本轮未改动执行路径、仅增自检，注明是否重编静态版即可）。

### 3. 打乱执行顺序验证无串扰
- 拿一份现有桶用例（如 `cross/b01/cases.bin`，1,417 条），生成一份随机洗牌（固定种子，或倒序 + 洗牌各一）的临时 `cases_shuffled.bin`。
- 在至少一台在线真机（如 `zgc-9079` 或 `firefly-9078`）上用新版 `runner_el0` 执行，将输出按 `case_id` 重新排回原序，去掉 128 字节 `TRH6` 头后与原序 `results.bin`（及 `_mem.bin`）**逐字节比对**，理论上是 0 差异，这一步为了验证同一批用例、不同执行顺序、按用例对比结果，确认执行器没有状态残留。
- 验证完将结果摘要记入报告，临时洗牌文件不要污染正式桶目录。

### 4. 补跑 `pi-4b-4`（拉齐新格式基线）
用新版 `runner_el0` 在 `pi-4b-4` 上补跑：
1. 新版 `--selftest`（8 条全过）；
2. `runs/pi-4b-4/`（单机全量 1,417 条 + `faults/` 23 条）；
3. `cross/b01/results/pi-4b-4.bin` + `_mem.bin`；
4. `cross/faults/results/pi-4b-4.bin` + `_mem.bin`。
验收要求：
- 去掉 128 字节 `TRH6` 文件头后，新 `results.bin` 的 832 字节记录与阶段 0/1 的旧文件**逐字节一致**；
- 重新运行 `cross/b01` 与 `cross/faults` 的 `diff_results.py`，确认 6 台真机全部切换为“新格式 + 逐字节比内存”，且零分歧（Pi 4 的 4 条缺 LSE 故障用例仍正确归类）。

### 5. Cortex-A720 最小入网摸底（不启用 SVE 状态保存）
目的不是复验执行器逻辑，而是获取真实硬件档案并反查探针映射是否准确：
1. 编译运行 `probe/probe_hw.c`，将结果追加写入 `machines/hardware_profiles.json` 与 `hardware_profiles.md`（**不覆盖旧 6 台记录**）；重点汇报：
   - CPU implementer/part/model、内核版本、系统页大小；
   - `FEAT_*` 全量清单（特别留意 `SVE/SVE2`、`LSE2`、`PAuth`、`MTE`、`BF16`、`I8MM`、`SM3/SM4/SHA3/SHA512`、`FHM`/`JSCVT`）；
   - 是否出现 `feats_not_in_probe_rules`（未收录特性）以及 `SVE` 上下文是否影响现有 `ucontext_t` / `FPSIMD` 提取。
2. 在 A720 上跑新版 `runner_el0 --selftest`（8 条全过）。
3. 跑一次 A720 的 MVP 非 SVE 单指令全量体检（维持 `!uses_sve`、`!uses_sme`、`pass_all` 过滤不变）存入 `runs/<a720_id>/`，重点确认**非 `UDF` 的 `SIGILL` 为 0**（验证 `probe_hw` 未误报）。
4. **先试跑、不改旧桶编号**：拿现有的 `cross/faults/cases.bin`、`cross/b01/cases.bin`（及 A720 支持的其他既有桶 `b02`/`b03`/`b04`/`b05` 的临时对拍）在 A720 上跑一遍，重点汇报：
   - `b01`–`b05` 是否与现有真机零分歧（注意检查 A720 与 FTC862 / 鲲鹏 920 是否共享新扩展，记录潜在新 `|S|≥2` 交集，但**本轮先不重算桶编号**）；
   - **`faults` 桶中 `FEAT_LSE2` 用例的真实表现**（观察是否像 QEMU `-cpu max` 一样不再报 `SIGBUS`，还是与旧 6 台一致），**先如实汇报差异并提出白名单按特性条件化的建议，不要擅自改动 `cross/whitelist.jsonl`**。

---

## 本轮边界与交付要求
- 交付物：更新后的 `runs/pi-4b-4/`、`runs/<a720_id>/`、`machines/hardware_profiles.json/.md`、更新后的 `cross/b01` 与 `cross/faults` 的 `diff.md`、以及简明汇报（含第 1 项口径核对表、第 2 项自检输出、第 3 项洗牌比对结果、第 5 项 A720 档案及 `faults` 观察）。
- 所有修改限定在 `el0_mvp/` 内，临时测试文件与 `ssh-agent` 用完清理。
- **不做**：骨架池、边界环境压测、多指令链生成器、SVE/SME 状态保存、PAuth/MTE 专门测试、`pass_partial` 回收、审计轨脚本。