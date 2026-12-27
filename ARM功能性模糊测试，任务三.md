# 新阶段任务：单机 EL0 最小执行与采集通路（仅做 1–3 步）

本轮基于上一阶段已封板的 `template_builder/output/a64_templates_v1.jsonl`（**只读输入，严禁修改 `template_builder/` 内任何文件**），在一台真实 ARM64 Linux 机器上打通 **“硬件能力探测 → 执行器自检 → 单指令全量生成、执行与采集”** 的最小闭环。

## 目标机器信息（由我指定）
- **机器代号（`machine_id`）**：`[待我补充，例如 rpi4 / rpi5 / kp920 / ftc862 / n1]`
- **编译与运行方式**：`[待我补充，例如 本机直接运行 / SSH 到某 IP 原生编译 / x86 交叉编译后拷贝到板子执行]`

---

## 一、目录隔离与文件组织（必须严格遵守）

请在工作目录下新建独立的同级目录 `el0_mvp/`，与 `template_builder/` 完全隔离，结构清晰且便于后续扩展到多台机器：

```text
el0_mvp/
├── README.md                  # 简明说明各文件职责、二进制结构及编译运行命令（方便我通读理解）
├── common/
│   └── testcase.h             # TestCase / TestResult 二进制结构体与常量定义（C 与 Python 严格对齐）
├── probe/
│   └── probe_hw.c             # 轻量硬件能力探针（原生 AArch64 编译，无第三方依赖）
├── machines/
│   ├── hardware_profiles.json # 汇总所有测过机器的硬件特性（以 machine_id 为键，后续新机器追加写入）
│   └── hardware_profiles.md   # 面向人读的多机硬件特性汇总表（随新机器同步追加，不覆盖旧记录）
├── runner/
│   ├── runner_el0.c           # EL0 执行与现场采集主程序
│   ├── trampoline.S           # 汇编跳板（无损灌入寄存器与起跳）
│   └── Makefile
├── gen/
│   ├── gen_single.py          # 单指令全量生成器（读 v1.jsonl + hardware_profiles.json）
│   └── inspect_results.py     # 结果解析与汇总报告脚本
└── runs/
    └── <machine_id>/          # 按机器分目录存放运行产物（cases.bin / cases_meta.jsonl / results.bin / summary.md）
```
## 二、本轮边界（不要提前做后面的事）

- **只做单指令**（`insn_count = 1`），**不要**实现多指令依赖链、变异引擎、差分对比模块或 SVE/SME 向量状态保存（但结构体需预留好扩展头，方便以后平滑加字段）。
    
- 代码面向学习与人工审阅：**保持简洁、模块化，在关键底层逻辑（如汇编跳板、缓存刷新、`sigaltstack`、`ucontext_t` 提取）上写清楚中文注释**，避免过度封装。
    

## 三、具体任务（分 3 步依次验证）

### 步骤 1：摸清目标机器硬件能力，并建立可追加的多机特性文档

1. 编写 `probe/probe_hw.c` 在目标 ARM64 机器上编译运行，采集：
    
    - CPU 基本信息（`/proc/cpuinfo` 中的 implementer/part/model 及内核 `Features` 行、内核版本）；
        
    - 通过 `getauxval(AT_HWCAP)` 与 `getauxval(AT_HWCAP2)` 获取的硬件能力位（如支持 EL0 读取 `ID_AA64*` 寄存器也可辅助校验，不支持则安全回退不崩溃）；
        
    - 将探测到的能力映射为与 `a64_templates_v1.jsonl` 一致的 Arm `FEAT_*` 集合（注意基础隐含特性如 `FEAT_FP`、`FEAT_AdvSIMD`、`FEAT_LSE` 等映射准确，不要漏映射导致合法指令被误筛，也不要误报本机没有的特性）。
        
2. 将结果以 `machine_id` 为键写入 `machines/hardware_profiles.json`，并同步更新可读文档 `machines/hardware_profiles.md`（按“机器代号 / CPU 信息 / 支持的 `FEAT_*` 列表 / 筛出的 MVP 可用指令数”组织，**设计为增量追加格式**，之后测其他机器直接往同一文档里追加条目）。
    

### 步骤 2：定义数据结构并构建 EL0 执行器（通过 3+1 硬编码自检）

1. 在 `common/testcase.h` 中定义定长二进制结构体（带明确对齐填充，Python 侧用 `struct` 校验字节大小完全一致）：
    
    - **`struct TestCase`**：
        
        - 扩展头：`magic` (`"TCA6"`)、`version` (`1`)、`flags` (`0`，预留给后续 SVE/内存补丁)、`case_id`、`insn_count`、`sve_vl_bytes`（本轮填 `0`）；
            
        - 控制与状态：`init_fpcr`（统一舍入模式与 Default NaN）、`init_fpsr`（初始清 `0`）、`init_nzcv`；
            
        - 寄存器：`init_x[31]`、`init_sp`、`init_v[32][2]`（128-bit 拆为两个 `uint64_t` 避开跨编译器对齐差异）；
            
        - 内存种子：`mem_seed`（`uint64_t`，执行器与校验侧共用确定性 `SplitMix64` 展开为 64KB 沙箱）；
            
        - 代码载荷：`code[MAX_INSNS + 1]`（`MAX_INSNS = 16`，末尾 `code[insn_count]` 固定为 `BRK #0 = 0xD4200000`）。
            
    - **`struct TestResult`**：
        
        - 头部与退出状态：`magic` (`"TRA6"`)、`version`、`case_id`、`signo`、`si_code`、`pc_offset`、`fault_addr`；
            
        - 执行后快照：`out_fpcr`、`out_fpsr`、`out_nzcv`、`out_x[31]`、`out_sp`、`out_v[32][2]`；
            
        - 内存摘要：`out_mem_hash`（64KB 沙箱 FNV-1a 或 xxHash64）与 `mem_changed_bytes`（相对初始镜像改动的字节数）。
            
2. 实现 `runner/runner_el0.c` 与 `runner/trampoline.S`（支持 `./runner_el0 --selftest` 和 `./runner_el0 --in cases.bin --out results.bin`）：
    
    - **固定沙箱与防线**：固定映射 64KB 沙箱数据区（如 `0x10000000`，前后各贴 4KB `PROT_NONE` 护栏页）与 4KB 可执行代码页（如 `0x20000000`；若系统限制 `W^X` 则切换 `RW`/`RX`）；配置独立 64KB `sigaltstack` 并以 `SA_SIGINFO | SA_ONSTACK` 接管 `SIGTRAP`/`SIGILL`/`SIGSEGV`/`SIGBUS`/`SIGFPE`。
        
    - **无损寄存器灌入**：在代码页开头放置 2 条 PC 相对加载序言，从页尾字面量池还原跳板占用的临时寄存器（如 `X16`/`X30`），保证 `X0–X30`、`SP`、`V0–V31`、`FPCR`/`FPSR`/`NZCV` 全部精准灌入；每次写入机器码后必须调用 `__builtin___clear_cache` 刷新 ARM I-Cache。
        
    - **统一快照回收**：正常撞上 `BRK #0`（`SIGTRAP`）与中途异常均进入同一信号处理函数，直接从内核 `ucontext_t`（含 `fpsimd_context`）读取全部寄存器零污染快照，计算沙箱哈希与改动字节数后通过 `siglongjmp` 安全返回主循环。
        
3. **强制验收 `--selftest`**：内置 4 条硬编码用例并自动断言通过：
    
    - 用例 1（算术）：`ADD X0, X1, X2`（`3 + 5 = 8`），验证 `SIGTRAP`、`pc_offset == 4`、`out_x[0] == 8` 且其余寄存器（尤其 `X16`/`X30`）未被跳板污染；
        
    - 用例 2（访存）：`STR X1, [X20]`（`X20 = SANDBOX_ADDR + 0x8000`），验证 `SIGTRAP`、`mem_changed_bytes == 8` 且哈希变化；
        
    - 用例 3（非法指令）：`UDF #0`（`0x00000000`），验证捕获 `SIGILL`、`pc_offset == 0` 且进程不退出；
        
    - 用例 4（异常后恢复验证）：紧接在 `UDF` 后再跑一条普通算术/浮点指令，验证执行器从异常恢复后状态完全干净。
        

### 步骤 3：单指令全量生成、真机执行与结果汇总

1. 编写 `gen/gen_single.py`：
    
    - 从 `template_builder/output/a64_templates_v1.jsonl` 中按当前机器的 `hardware_profiles.json` 筛选 MVP 单指令池：
        
        - `semantics.min_el == "EL0"` 且 `xml_file != null`；
            
        - `feature_clauses` 被本机 `FEAT_*` 满足；
            
        - 排除 `is_branch`、`is_system`、`uses_sve`、`uses_sme`；
            
        - 仅取 `validation.llvm_status == "pass_all"` 的模板；
            
        - 额外显式加入 1 条 `UDF` 作为负向测试。
            
    - 对筛出的**全部**模板逐条实例化（每条生成 1–2 个合规样本）：
        
        - 从 `fixed | soft_value` 起底，按 `(start, width)` 定位位域（严禁按名字建字典），满足所有 `field_constraints`；
            
        - 若含 `is_mem_base` 位域，将对应寄存器初始化到沙箱中央（`SANDBOX_ADDR + 0x8000`，16 字节对齐）；若含 `is_mem_index` 位域，将对应寄存器初始化为小范围偏移（如 `-256..256`）；`init_sp` 指向沙箱内安全位置（如 `SANDBOX_ADDR + 0xC000`）；其余寄存器按边界值（`0`/`1`/`-1`/`INT_MIN`/`INT_MAX`/特殊浮点）与随机值混合填充。
            
    - 输出 `runs/<machine_id>/cases.bin` 和配套可读元数据 `runs/<machine_id>/cases_meta.jsonl`（记录 `case_id`、`uid`、`mnemonic`、`top_group`、生成的 32 位机器码与关键初始寄存器）。
        
2. 在目标机器上执行 `./runner_el0 --in runs/<machine_id>/cases.bin --out runs/<machine_id>/results.bin`，确保全程无崩溃退出。
    
3. 编写 `gen/inspect_results.py`，联合 `cases_meta.jsonl` 与 `results.bin` 生成可读报告 `runs/<machine_id>/summary.md`，必须包含：
    
    - 按 `top_group` × 退出信号（`SIGTRAP`/`SIGILL`/`SIGSEGV`/`SIGBUS`/`SIGFPE`）的统计汇总表；
        
    - **完整列出所有非 `UDF` 却触发 `SIGILL` 的指令**（这是检查 `probe_hw` 特性映射是否误报的关键信号；若发现明显映射错误，需定位原因并修正探针后重跑）；
        
    - `SIGSEGV`/`SIGBUS` 的触发原因简析（如大偏移、非对齐或原子指令对齐要求）；
        
    - 抽取 **5 条正常执行样本**（覆盖整数、浮点/SIMD、Load、Store、标志位修改），直观打印执行前后的寄存器值与内存改动字节数，便于我人工核对。
        

## 四、执行原则

- 按步骤 1 → 2 → 3 顺序推进，每步跑通并确认输出合理后再进入下一步；本轮不做步骤 4（多指令链）。
    
- 所有代码与脚本以清晰可读为先，完成后更新 `el0_mvp/README.md`，说明文件分工和一键复现命令。