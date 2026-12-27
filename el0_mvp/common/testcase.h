/*
 * testcase.h —— 用例（TestCase）与结果（TestResult）的二进制结构，C 与 Python 严格对齐。
 *
 * Python 侧的对照定义在 common/testcase.py。两边各自断言了结构体大小，
 * 改任何一侧的字段时另一侧也要改，并核对 TESTCASE_SIZE / TESTRESULT_SIZE。
 *
 * 约定：
 *   - 所有多字节字段都是小端（AArch64 Linux）；
 *   - 寄存器 X0–X30 在 init_x / out_x 里按下标 0–30 存放。31 号不占位置：读作 XZR（恒为 0），写入被丢弃；
 *     SP 单独用 init_sp / out_sp；
 *   - 128 位向量寄存器拆成两个 uint64_t：[0] 是低 64 位，[1] 是高 64 位，避开不同编译器对 __int128 对齐的差异；
 *   - 标志位 NZCV 只取 PSTATE 的 [31:28]，即 N Z C V 四位。
 */
#ifndef EL0_MVP_TESTCASE_H
#define EL0_MVP_TESTCASE_H

#include <stddef.h>
#include <stdint.h>

#define MAX_INSNS 16

#define TESTCASE_MAGIC   0x36414354u     /* "TCA6" */
#define TESTCASE_VERSION 1u
#define TESTRESULT_MAGIC 0x36415254u     /* "TRA6" */
#define TESTRESULT_VERSION 1u

#define BRK0 0xD4200000u                  /* BRK #0：正常执行完测试指令后撞上它，产生 SIGTRAP */

/* 所有用例统一的初始 FPCR（位域位置取自规范 Registers.json）：
 *   DN（Default NaN，第 25 位）= 1   非数结果统一成默认 NaN，输出不随 NaN 载荷传播方式变化
 *   FZ（第 24 位）= 0                 不启用 Flush-to-Zero，按 IEEE 规则处理非规格化数
 *   RMode（[23:22]）= 00              舍入到最近偶数
 * 其余位全 0（不启用任何浮点异常陷阱）。Python 侧的同一个常量在 common/testcase.py */
#define INIT_FPCR 0x02000000u

/* ---------------------------------------------------------------- 地址空间布局（固定地址）
 * 跑之前必须先确认这些地址在本进程里是空闲的（runner_el0.c 映射时会核对）。
 * 页大小不写死：有的内核用 16KB 或 64KB 页，护栏页和代码页的映射大小由执行器运行时向系统询问。 */
#define SANDBOX_ADDR  0x10000000u        /* 64KB 沙箱数据区 */
#define SANDBOX_SIZE  0x10000u
#define CODE_PAGE_ADDR 0x20000000u       /* 可执行代码页：只用前 4KB，映射大小按系统页大小向上取整 */
#define CODE_PAGE_SIZE 0x1000u

/* 代码页内部布局：
 *   0x000  ldr x16, 字面量     ┐ 2 条 PC 相对加载序言：从页尾字面量池还原跳板占用的 X16、X30
 *   0x004  ldr x30, 字面量     ┘
 *   0x008  测试指令 code[0] … code[insn_count-1]
 *          BRK #0
 *   0xFF0  字面量：X16 的初始值（8 字节）
 *   0xFF8  字面量：X30 的初始值（8 字节）
 */
#define CODE_PROLOGUE_BYTES 8
#define CODE_TEST_OFFSET    CODE_PROLOGUE_BYTES     /* 测试指令的起点；pc_offset 以它为基准 */
#define CODE_LIT_X16_OFFSET 0xFF0u
#define CODE_LIT_X30_OFFSET 0xFF8u

/* LDR（字面量）指令：0101 1000 imm19 Rt，imm19 = (字面量地址 - 本指令地址) / 4 */
#define LDR_LITERAL(rt, imm19) (0x58000000u | (((imm19) & 0x7FFFFu) << 5) | (rt))

/* ---------------------------------------------------------------- struct TestCase */
struct TestCase {
    /* 扩展头 */
    uint32_t magic;              /* "TCA6" */
    uint32_t version;            /* 1 */
    uint32_t flags;              /* 0；预留给后续的 SVE / 内存补丁等 */
    uint32_t case_id;
    uint32_t insn_count;         /* 1–MAX_INSNS 条；M1 的生成器只产 1 条，执行器与自检支持多条 */
    uint32_t sve_vl_bytes;       /* 0；预留给 SVE */
    /* 控制与状态 */
    uint32_t init_fpcr;          /* 统一舍入模式与 Default NaN，取值 INIT_FPCR */
    uint32_t init_fpsr;          /* 初始清 0 */
    uint32_t init_nzcv;          /* 只用 [31:28] */
    uint32_t pad0;               /* 显式填充：补齐到 8 字节边界 */
    /* 寄存器 */
    uint64_t init_x[31];         /* X0–X30 */
    uint64_t init_sp;
    uint64_t init_v[32][2];      /* V0–V31，[0] 低 64 位、[1] 高 64 位 */
    /* 内存种子 */
    uint64_t mem_seed;           /* 执行器用 SplitMix64 把它展开成 64KB 沙箱的初始镜像 */
    /* 代码载荷 */
    uint32_t code[MAX_INSNS + 1];/* 测试指令；code[insn_count] 固定为 BRK #0 */
    uint32_t pad1;               /* 显式填充：17 个 uint32_t 之后补齐到 8 字节边界 */
};

/* ---------------------------------------------------------------- struct TestResult */
struct TestResult {
    /* 头部与退出状态 */
    uint32_t magic;              /* "TRA6" */
    uint32_t version;            /* 1 */
    uint32_t case_id;
    uint32_t signo;              /* 结束这条用例的信号：SIGTRAP / SIGILL / SIGSEGV / SIGBUS / SIGFPE */
    uint32_t si_code;            /* 信号的 si_code */
    uint32_t pc_offset;          /* 出信号时 PC 相对测试指令起点的偏移（字节） */
    uint64_t fault_addr;         /* 信号的 si_addr */
    /* 执行后快照（从 ucontext 取，零污染） */
    uint32_t out_fpcr;
    uint32_t out_fpsr;
    uint32_t out_nzcv;           /* 只用 [31:28] */
    uint32_t pad0;               /* 显式填充 */
    uint64_t out_x[31];
    uint64_t out_sp;
    uint64_t out_v[32][2];
    /* 内存摘要 */
    uint64_t out_mem_hash;       /* 64KB 沙箱的 FNV-1a 64 */
    uint32_t mem_changed_bytes;  /* 相对初始镜像改动了的字节数 */
    uint32_t pad1;               /* 显式填充 */
};

#define TESTCASE_SIZE  888u
#define TESTRESULT_SIZE 832u
_Static_assert(sizeof(struct TestCase) == TESTCASE_SIZE, "TestCase 大小变了：同步修改 testcase.py 与 TESTCASE_SIZE");
_Static_assert(sizeof(struct TestResult) == TESTRESULT_SIZE, "TestResult 大小变了：同步修改 testcase.py 与 TESTRESULT_SIZE");

/* 跳板与信号处理函数依赖的布局关系：
 * 跳板把 &init_fpcr 当作“控制字数组”用，所以 FPCR、FPSR、NZCV 必须相邻；
 * init_x / init_v 在结构体内部必须按 8 字节对齐（Python 侧与汇编跳板都按紧密排列的 64 位整数来读写）。 */
#define OFF_INIT_FPCR offsetof(struct TestCase, init_fpcr)
#define OFF_INIT_X    offsetof(struct TestCase, init_x)
#define OFF_INIT_V    offsetof(struct TestCase, init_v)
#define OFF_OUT_X     offsetof(struct TestResult, out_x)
#define OFF_OUT_V     offsetof(struct TestResult, out_v)
_Static_assert(offsetof(struct TestCase, init_fpsr) == OFF_INIT_FPCR + 4, "FPCR 与 FPSR 必须相邻");
_Static_assert(offsetof(struct TestCase, init_nzcv) == OFF_INIT_FPCR + 8, "FPCR 与 NZCV 必须相邻");
_Static_assert(OFF_INIT_X % 8 == 0 && OFF_INIT_V % 8 == 0 && OFF_OUT_X % 8 == 0 && OFF_OUT_V % 8 == 0,
               "寄存器数组必须 8 字节对齐");
_Static_assert(sizeof(((struct TestCase *)0)->init_v) == 32 * 16, "init_v 必须是 32 个 16 字节");

/* ---------------------------------------------------------------- 结果文件头与内存记录
 * 结果文件 <out> = 1 个 struct ResultHeader + N 条 struct TestResult。
 * 执行器第 1 版写的结果文件没有文件头（第一条记录的魔数就是 "TRA6"），读取工具两种都认。
 *
 * 执行后沙箱里改动过的字节不进 TestResult（记录保持 832 字节），按用例顺序写到伴随文件里：
 *   <out> 去掉末尾的 .bin，加 _mem.bin   每条用例 1 个 struct MemDiffHead，后跟 n_chunks 个“struct MemChunk + length 个字节”
 *   <out> 去掉末尾的 .bin，加 _full.bin  仅 --mem full 时写：每条用例执行后的完整 64KB 沙箱，没有记录头
 * 初始镜像可以由 TestCase.mem_seed 重建，所以内存记录里只存改动块：初始镜像 + 改动块 = 执行后的沙箱（回放）。
 * 两块改动之间隔着的未改动字节不超过 MEM_MERGE_GAP 个时并成一块，省掉一个块头。
 * 一条用例的改动块超过 MEM_MAX_CHUNKS 块，或数据超过 MEM_MAX_BYTES 字节时，只存装得下的前一部分，
 * MemDiffHead.flags 的 MEM_DIFF_TRUNCATED 置 1（单条指令最多写 64 字节，现在的用例碰不到这个上限）。
 * 伴随文件的 Python 侧读取在 common/testcase.py（iter_memdiffs、replay_image）。 */
#define RESULTHEADER_MAGIC    0x36485254u     /* "TRH6" */
#define RESULTHEADER_VERSION  1u
#define RESULTHEADER_SIZE     128u
#define RUNNER_VERSION        "2"             /* 执行器版本：结果文件的格式或执行器的行为变了就加 1 */

#define MEM_MODE_NONE   0u                    /* 不写内存记录文件 */
#define MEM_MODE_SPARSE 1u                    /* 只写改动块（默认） */
#define MEM_MODE_FULL   2u                    /* 改动块之外，再写每条用例执行后的完整沙箱 */

#define MEM_DIFF_TRUNCATED 1u                 /* MemDiffHead.flags：改动块超过上限，只存了一部分 */
#define MEM_MERGE_GAP     8u
#define MEM_MAX_CHUNKS    64u
#define MEM_MAX_BYTES     8192u

struct ResultHeader {
    char     magic[4];            /* "TRH6" */
    uint32_t version;             /* 1 */
    uint32_t header_size;         /* sizeof(struct ResultHeader) */
    uint32_t record_size;         /* sizeof(struct TestResult) */
    uint32_t case_count;          /* 用例条数 N，后面跟着 N 条记录 */
    uint32_t mem_mode;            /* MEM_MODE_* */
    uint32_t flags;               /* 0 */
    uint32_t pad0;                /* 显式填充 */
    uint64_t cases_fnv1a64;       /* 输入 cases.bin 全文的 FNV-1a 64 */
    uint64_t started_unix;        /* 开始执行的时间（秒，time(NULL)） */
    char     machine_id[32];      /* --machine 给的机器代号，不足补 0 */
    char     kernel[32];          /* uname().release，超长截断 */
    char     runner_version[8];   /* RUNNER_VERSION */
    uint32_t page_size;           /* 系统页大小 */
    uint8_t  reserved[4];         /* 留作以后加字段：补齐到 RESULTHEADER_SIZE */
};

struct MemDiffHead {                /* 内存记录文件里每条用例的记录头 */
    uint32_t case_id;              /* 与 TestCase.case_id 相同 */
    uint32_t n_chunks;
    uint32_t payload_bytes;        /* 后面所有块的数据字节数之和 */
    uint32_t flags;                /* MEM_DIFF_TRUNCATED */
};

struct MemChunk {                  /* 一块连续的区域：紧跟 length 个字节的数据 */
    uint32_t offset;               /* 相对沙箱起点的偏移 */
    uint32_t length;
};

_Static_assert(sizeof(struct ResultHeader) == RESULTHEADER_SIZE, "ResultHeader 大小变了：同步修改 testcase.py 与 RESULTHEADER_SIZE");
_Static_assert(sizeof(struct MemDiffHead) == 16, "MemDiffHead 大小变了：同步修改 testcase.py");
_Static_assert(sizeof(struct MemChunk) == 8, "MemChunk 大小变了：同步修改 testcase.py");

#endif /* EL0_MVP_TESTCASE_H */
