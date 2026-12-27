# 临时任务书（步骤 1.5）：通用化入网底座重构（全量 ID 导出 + 无状态动态分桶）

对你上一轮“等我定”的两项决定和后续要求回复如下：

1. **探针要改，但不要只多读一个 `ID_AA64MMFR2_EL1`**：一步到位改成**全量导出 Linux EL0 可读的 Feature ID 寄存器空间 + 离线声明式推导**，彻底去掉手工维护的 `cross/traits.json`（并查清 QEMU 下 `probe_hw` 退出码 1 无输出的问题）。
2. **A720 进桶要改 `run_buckets.py`（`tar` 传输 + 绑核），但不要重编号或覆盖现有 `cross/b01`–`b05` 和 `cross/faults`**：冻结旧基线，新调度流程改为**按成员集合哈希命名的动态分桶**。

本轮是一个**小而收束的通用化重构**，目标是“加一台已有扩展的新芯片 = 改一行 `ssh_targets.txt` + 跑一次探针，零改代码”。**本轮不要提前做步骤 2（骨架池 / 边界压测 / `replay_diffs.py`），也不要动 `template_builder/`、`runner_el0.c` / `trampoline.S` 或二进制结构体布局。**

---

## 任务 1：`probe_hw` 升级为“全量原始导出 + 离线特性推导”

### 1.1 探针侧（`probe/probe_hw.c`）只做采集，不做硬编码特性裁剪
1. **检查 `HWCAP_CPUID` 并原样导出系统寄存器原始值**：
   - 使用带 `sigsetjmp`/`siglongjmp` 保护的 `SIGILL` 处理器，逐个读取 Linux EL0 ABI 规定的标准 Feature ID 空间：`Op0=3, Op1=0, CRn=0, CRm ∈ {0, 2, 3, 4, 5, 6, 7}, Op2 ∈ {0..7}`（共 56 个槽位）。
   - 用静态内联汇编表实现（每个槽位写明标准助记名（如有）和 `S3_0_C0_C<m>_<op2>` 编码，**避免手写未验证的指令 hex 拼装**）。
   - 每个槽位在 `probe.json` 的 `raw_id_regs` 中记录为 `"0x%016llx"` 或 `"sigill"`（不因老内核缺少某个新寄存器就报错退出）。
2. **同步导出原始 `HWCAP` 与核拓扑信息**：
   - 记录 `AT_HWCAP`、`AT_HWCAP2`（若构建环境头文件定义了 `AT_HWCAP3` 也一并记录）原始十六进制值。
   - 读取 `/sys/devices/system/cpu/cpu*/regs/identification/midr_el1`（若可读；及可选 `revidr_el1`），记录每个在线核心的 `midr_el1` 与去重后的核心类型分组（例如区分大核 A720 与小核 A520 各自对应的 CPU ID 列表），供调度器绑核使用；若 sysfs 不可读，降级记录当前执行核信息且不报错。
3. **排查并修复 QEMU 下 `probe_hw` 退出码 1 无输出的问题**：
   - 定位原因并修复，使 **`qemu-aarch64-static -cpu max` 和 `-cpu cortex-a76` 也能直接跑通同一个静态编译版 `probe_hw`**（编译静态版放进 `cross/qemu/` 或 `probe/`），直接产出 QEMU 自己的 `probe.json`。
4. **全机队刷新与兼容核对**：
   - 在全部 7 台在线真机（及 QEMU `-cpu max`、`-cpu cortex-a76`）上重编并重跑新版 `probe_hw`，更新 `machines/hardware_profiles.json` 与 `.md`。
   - 保留旧版探针输出的回归比对（临时对比完清理），确保 7 台真机的原有字段/指令特性推导没有回归。

### 1.2 离线推导层（告别手工 `cross/traits.json`）
1. 将“原始 ID 寄存器 / HWCAP → `isa_features`（指令存在前提） + `behavior_traits`（如 `FEAT_LSE2` 这类影响旧指令行为的特性）”统一收口到**控制机侧的离线推导脚本**（如 `probe/derive_features.py`），规则来自声明式规则表（现有规则表 + 补入 `ID_AA64MMFR2_EL1.AT` 等行为特性规则；注明每条行为规则的 Arm 依据）。
2. **移除/淘汰手工 `cross/traits.json`**：
   - 改由 `gen/diff_results.py` 直接从各机 `probe.json` / `hardware_profiles.json` 读取离线推导出的 `behavior_traits`（例如 `FEAT_LSE2`）。
   - **保留并强化 QEMU 型号防呆校验**：QEMU 的 `.probe.json` 与运行脚本写出的 `.log` 都必须明确记录 `-cpu <model>` 字符串；`diff_results.py` 校验两者必须一致，防止误拿 `-cpu max` 的特性解释 `-cpu cortex-a76` 的结果。
3. `probe/read_ids.c` 如不再被流程依赖，在 README 中标注已由 `probe_hw` 全量导出替代（保留作独立调试工具或移入备注即可）。

---

## 任务 2：`run_buckets.py` 与 `gen_buckets.py` 改为通用无状态动态分桶

**严禁改动或重编号冻结的 `cross/b01`–`b05` 和 `cross/faults` 目录**（如需要用新 `diff_results.py` 验证这 6 个旧桶兼容通过，只做回归核对，不重写桶编号）。

1. **去掉 `rsync` 强依赖**：
   - 分发和回传统一改为 **`tar` over SSH**（推送时先 `mkdir -p <remote_dir>` 再 `tar -xzf - -C <remote_dir>`；拉回时远端 `tar -czf -` 管道到本地解包），并支持在精简系统上零额外装包直接跑通（若需要保留 `rsync` 作为可选开关可以，默认走 `tar`）。
   - 同时确认远端执行完毕不会再拼出嵌套目录（如之前的 `~/el0_mvp/el0_mvp/`）。
2. **增加异构核绑核支持（`--cpu` / `ssh_targets.txt` 可选列）**：
   - 在 `ssh_targets.txt`（保持对已有行的向后兼容，不破坏旧格式）或 `machines/` 配置里支持可选的 `pin_cpu=<core_id>`（或 `core_filter`），远端执行时自动包裹 `taskset -c <core_id>`。
   - 结合任务 1 导出的核拓扑，给 `A720` 配置显式绑到 A720 大核（避免被调度到 A520 小核），并在执行日志里记录实际绑核参数与 `taskset` 状态。
3. **动态内容哈希命名桶（不再用自增 `b01`/`b02`）**：
   - 给 `gen_buckets.py` 增加输出模式（例如 `--out-dir <campaign_dir>` + `--naming hash`），桶名由**排序后的成员机器集合**（或支持集签名）计算确定性短哈希（如 `b_<sha1_8>`），并自动写出人类可读的 `buckets.md` 索引（列明哈希桶名、成员列表、模板数、独有/交集特性摘要）。
   - 用新流程在**新目录**（如 `cross_campaigns/all7_smoke/`）把当前 **7 台真机（含 A720）** + `qemu-aarch64` 动态分桶生成并试跑一遍（只做现有单指令 MVP + `faults` 冒烟确认新管道打通，用 `--mem sparse` 即可，几秒完成）。
   - 预期验收：所有桶 **0 未解释分歧**（包括 A720 与 QEMU `-cpu max` 在 `faults` 的 `FEAT_LSE2` 用例上自动走新白名单并各自校验正确，A720 的 `PAuth` 已被暂存队列挂起且 `LDAPUR`/`STLUR` 对齐无误）。

---

## 任务 3：收口两个小尾巴（只读 / 归档，不扩范围）

1. **白名单回归测试入库**：
   - 把 `/tmp/el0_wltest_keep/` 里那套 36 项检查的验证脚本整理迁入 `el0_mvp/tests/test_whitelist.py`（不入库大体积 `.bin` 产物；若依赖 `cortex-a76` 真实结果文件，支持 `--qemu-a76-result <path>` 参数，未传入时自动跳过那 2–3 条真机/QEMU 依赖项并正常跑完其余离线反例测试）。
   - 跑一遍 `python3 tests/test_whitelist.py` 并把通过条数贴入汇报。
2. **一次性规范级前置条件只读排查（只列清单，不改筛选规则）**：
   - 扫一遍 `template_builder/output/a64_templates_v1.jsonl` 中当前非 SVE/SME、EL0、非分支、`pass_all` 的模板（含已被挂起和未挂起的），检查除已处理的 `FEAT_PAuth`（随机密钥/`FPAC`）和 502 条访存对齐外，是否还有明显依赖**隐藏/随机状态、系统计时器、内存标签或必须前后配对**的指令族（例如 `RNDR`、`MTE` 标签读写、缓存/TLB 维护等）。
   - **只输出发现清单和建议分类**，本轮不擅自修改过滤逻辑。

---

## 交付与验收清单

1. **`probe_hw` 全量导出结果**：7 台真机 + QEMU `-cpu max` / `-cpu cortex-a76` 的 `raw_id_regs` 可读槽位计数、`HWCAP`、核拓扑摘要（标明 A720 大核编号），以及 QEMU 退出码 1 的根因与修复说明。
2. **离线推导回归**：证明新推导出的 7 台真机特性与旧档案无回归，且 `FEAT_LSE2`（6 旧机 `false`、A720 `true`、QEMU `max` `true`、QEMU `cortex-a76` `false`）完全自动算出，不再依赖手工 `cross/traits.json`；并确认 `diff_results.py` 在 `-cpu` 型号不匹配时仍直接报错。
3. **动态分桶试跑结果**：`cross_campaigns/all7_smoke/`（含 `buckets.md` 和各桶 `diff.md`），确认走通 `tar` 分发、A720 绑大核、全部桶 0 未解释分歧（特别标明 A720 是否让原 `b05` 的 17 条 FTC862 独占指令升级成 `|S| >= 2`）；冻结的 `cross/b01`–`b05` 和 `cross/faults` 未被改写。
4. **`tests/test_whitelist.py` 输出**：全部通过（及 `/tmp/el0_wltest_keep/` 清理状态）。
5. **规范级前置条件只读排查清单**。
6. **文档与环境收尾**：更新 `README.md` 相关章节（探针导出、动态分桶、`tar`/绑核、`cross/traits.json` 已退役）；关闭临时 `ssh-agent`，清理各机器 `/tmp` 残留。