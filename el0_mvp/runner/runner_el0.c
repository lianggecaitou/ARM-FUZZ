/*
 * runner_el0.c —— EL0 执行与现场采集主程序
 *
 *   ./runner_el0 --selftest                              8 条硬编码用例，全部断言通过才返回 0
 *   ./runner_el0 --in cases.bin --out results.bin --machine <代号> [--mem none|sparse|full]
 *                                                         逐条执行用例，逐条写出结果
 *
 * 结果文件 = 1 个文件头（机器代号、内核、用例集哈希等）+ 逐条 struct TestResult。
 * 执行后沙箱里改动过的字节不进 TestResult，按用例顺序写进伴随文件（结构见 ../common/testcase.h）：
 *   --mem sparse（默认）  <out>_mem.bin：每条用例只存改动块（没改内存的用例只占 16 字节的记录头）
 *   --mem none           不写内存记录（TestResult 里的哈希与改动字节数照旧有）
 *   --mem full           在 sparse 之外再写 <out>_full.bin：每条用例执行后的完整 64KB 沙箱（调试用）
 *
 * 地址空间布局（固定地址，定义在 ../common/testcase.h；护栏页和代码页的映射大小取系统页大小，
 * 4KB / 16KB / 64KB 页的内核都能跑）：
 *   0x10000000 前一页    护栏页（PROT_NONE）
 *   0x10000000   64KB  沙箱：每条用例执行前由 mem_seed 重新填充
 *   0x10010000 后一页    护栏页（PROT_NONE）
 *   0x20000000   4KB   代码页（可执行）：2 条序言 + 测试指令 + BRK #0，页尾是字面量池
 *
 * 一条用例的执行过程：
 *   主循环                      跳板 trampoline.S                 代码页
 *   sigsetjmp 保存返回点
 *   沙箱重新填充，写代码页
 *   调用跳板 ──────────────────► 灌入 FPCR/FPSR/NZCV、V0–V31、X0–X30、SP ──► 序言：从字面量池还原 X16、X30
 *                                                                     测试指令
 *                                                                     BRK #0 ──► SIGTRAP
 *   ◄────────────────────────── 信号处理函数（在独立的信号栈上）从 ucontext 读走全部寄存器，siglongjmp
 *   恢复执行器自身的 FP 状态，计算沙箱哈希与改动字节数
 * 中途的 SIGILL / SIGSEGV / SIGBUS / SIGFPE 走同一个信号处理函数，同样回到主循环，进程不会退出。
 */
#define _GNU_SOURCE
#include <errno.h>
#include <setjmp.h>
#include <signal.h>
#include <stdarg.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/ucontext.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

#include "testcase.h"

/* trampoline.S */
void trampoline_enter(const uint64_t *init_x, const uint32_t *ctrl, const uint64_t *init_v,
                      uint64_t sp, uint64_t *host, const void *entry) __attribute__((noreturn));
void restore_host_state(const uint64_t *host);

/* 内核放在信号栈里的附加现场记录。布局与数值取自 Linux arch/arm64/include/uapi/asm/sigcontext.h
 * （本机上是 /usr/lib/linux/uapi/arm64/asm/sigcontext.h）。这里自己写一份，不依赖系统头文件是否导出；
 * 如果 <signal.h> 顺带带进了系统头文件里的 FPSIMD_MAGIC，下面用静态断言核对两处数值一致。 */
#define EL0_FPSIMD_MAGIC 0x46508001u
#ifdef FPSIMD_MAGIC
_Static_assert(FPSIMD_MAGIC == EL0_FPSIMD_MAGIC, "EL0_FPSIMD_MAGIC 与系统头文件的 FPSIMD_MAGIC 不一致");
#endif
struct kernel_ctx_head {
    uint32_t magic;
    uint32_t size;              /* 含本记录头在内的字节数 */
};
struct kernel_fpsimd_context {
    struct kernel_ctx_head head;        /* magic = 0x46508001，size = 0x210 */
    uint32_t fpsr;
    uint32_t fpcr;
    uint64_t vregs[32][2];              /* V0–V31，每个寄存器低 64 位在前 */
};

#define SANDBOX_WORDS (SANDBOX_SIZE / 8)
#define SPLITMIX_GOLDEN 0x9E3779B97F4A7C15ull
#define REF_SEED 0x0123456789ABCDEFull      /* 自检用的参考种子，common/testcase.py 打印同样的参考值 */
#define INIT_FPCR 0x02000000u               /* 所有用例统一的初始 FPCR：见 common/testcase.h 的 INIT_FPCR */
#define SIGSTACK_SIZE (64 * 1024)
#define MEMDIFF_BUF_SIZE (16 + MEM_MAX_CHUNKS * 8 + MEM_MAX_BYTES)   /* 一条用例的内存记录最多这么多字节 */

static uint8_t *g_sandbox;                 /* 沙箱起点（SANDBOX_ADDR） */
static uint32_t *g_code;                   /* 代码页起点（CODE_PAGE_ADDR） */
static long g_page;                        /* 系统页大小：4KB、16KB 或 64KB，运行时问系统 */
static size_t g_code_map_size;             /* 代码页实际映射的大小：按系统页大小向上取整 */
static uint64_t g_golden[SANDBOX_WORDS];   /* 当前用例沙箱的初始镜像 */
static uint64_t g_host_state[3];           /* 执行器自身的 FPCR / FPSR / NZCV */
static char g_sigstack[SIGSTACK_SIZE];     /* 独立的信号栈 */
static sigjmp_buf g_jmp;
static volatile sig_atomic_t g_case_active;    /* 正在执行用例 */
static struct TestResult *g_res;               /* 当前用例的结果，信号处理函数往这里写 */
static uint32_t g_mem_mode = MEM_MODE_SPARSE;  /* --mem */
static _Alignas(8) uint8_t g_membuf[MEMDIFF_BUF_SIZE];   /* 当前用例的内存记录 */
static struct {
    long no_fpsimd;                           /* 信号栈里没找到 FPSIMD 记录 */
    long pc_outside;                          /* 出信号时 PC 不在测试指令区内 */
    long mem_truncated;                       /* 改动块超过上限、只存了一部分的用例数 */
} g_anomalies;

/* ---------------------------------------------------------------- 小工具 */

static void die(const char *fmt, ...)
{
    va_list ap;
    va_start(ap, fmt);
    fprintf(stderr, "runner_el0: ");
    vfprintf(stderr, fmt, ap);
    fputc('\n', stderr);
    va_end(ap);
    exit(1);
}

static void die_errno(const char *what)
{
    die("%s: %s", what, strerror(errno));
}

/* SplitMix64：与 common/testcase.py 的 splitmix64_words 逐步相同，把 mem_seed 展开成 64KB 的初始镜像 */
static void sandbox_seed(uint64_t seed)
{
    uint64_t state = seed;
    for (size_t i = 0; i < SANDBOX_WORDS; i++) {
        state += SPLITMIX_GOLDEN;
        uint64_t z = (state ^ (state >> 30)) * 0xBF58476D1CE4E5B9ull;
        z = (z ^ (z >> 27)) * 0x94D049BB133111EBull;
        g_golden[i] = z ^ (z >> 31);
    }
}

/* FNV-1a 64，逐字节 */
static uint64_t fnv1a64(const uint8_t *p, size_t n)
{
    uint64_t h = 0xcbf29ce484222325ull;
    for (size_t i = 0; i < n; i++) {
        h ^= p[i];
        h *= 0x100000001b3ull;
    }
    return h;
}

/* ---------------------------------------------------------------- 地址空间布局 */

static void map_layout(void)
{
    /* 页大小不写死 4KB：有的内核（比如树莓派 5 的 16K 页内核）页更大，护栏页和代码页都要按它来 */
    g_page = sysconf(_SC_PAGESIZE);
    if (g_page < 0x1000 || g_page > 0x10000 || (g_page & (g_page - 1)) != 0)
        die("无法识别的页大小 %ld", g_page);

    /* 带地址提示的匿名映射：该地址空闲时内核就把页面放在这里；放不到别处说明地址被占用，直接报错。
       沙箱在 0x10000000，64KB 对齐，往前退一页仍然是页对齐的 */
    uintptr_t base_addr = SANDBOX_ADDR - g_page;
    uint8_t *base = mmap((void *)base_addr, 2 * g_page + SANDBOX_SIZE, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (base == MAP_FAILED)
        die_errno("mmap 沙箱");
    if ((uintptr_t)base != base_addr)
        die("沙箱区没有映射到固定地址 %#lx（实际 %p，页大小 %ld）", (unsigned long)base_addr, base, g_page);
    g_sandbox = base + g_page;
    /* 中间 64KB 开成可读写；前后各一页保持 PROT_NONE，越界访问会触发 SIGSEGV */
    if (mprotect(g_sandbox, SANDBOX_SIZE, PROT_READ | PROT_WRITE) != 0)
        die_errno("mprotect 沙箱");

    /* 代码页只用 4KB，但映射和权限切换都按系统页大小来 */
    g_code_map_size = ((CODE_PAGE_SIZE + g_page - 1) / g_page) * g_page;
    g_code = mmap((void *)CODE_PAGE_ADDR, g_code_map_size, PROT_NONE, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (g_code == MAP_FAILED)
        die_errno("mmap 代码页");
    if ((uintptr_t)g_code != CODE_PAGE_ADDR)
        die("代码页没有映射到固定地址 %#x（实际 %p）", CODE_PAGE_ADDR, (void *)g_code);
}

/* W^X：代码页在“可写”与“可执行”之间切换，任何时刻都不同时可写又可执行 */
static void code_page_writable(bool writable)
{
    if (mprotect(g_code, g_code_map_size, writable ? PROT_READ | PROT_WRITE : PROT_READ | PROT_EXEC) != 0)
        die_errno("mprotect 代码页");
}

/* 把用例的指令、BRK #0 和字面量池写进代码页，然后切成可执行 */
static void code_page_load(const struct TestCase *tc)
{
    code_page_writable(true);
    g_code[0] = LDR_LITERAL(16, (CODE_LIT_X16_OFFSET - 0x0) / 4);     /* ldr x16, 页尾字面量 */
    g_code[1] = LDR_LITERAL(30, (CODE_LIT_X30_OFFSET - 0x4) / 4);     /* ldr x30, 页尾字面量 */
    for (uint32_t i = 0; i < tc->insn_count; i++)
        g_code[CODE_PROLOGUE_BYTES / 4 + i] = tc->code[i];
    g_code[CODE_PROLOGUE_BYTES / 4 + tc->insn_count] = BRK0;
    uint64_t *lit = (uint64_t *)((uint8_t *)g_code + CODE_LIT_X16_OFFSET);
    lit[0] = tc->init_x[16];
    lit[1] = tc->init_x[30];
    /* 机器码是当作数据写进去的：要把数据缓存刷到统一点并让 I-Cache 里对应的行失效，
     * 之后取指才看得到新指令。__builtin___clear_cache 在 AArch64 上做的正是这两件事。 */
    __builtin___clear_cache((char *)g_code, (char *)g_code + CODE_PAGE_SIZE);
    code_page_writable(false);
}

/* ---------------------------------------------------------------- 信号处理 */

/* ucontext 的 __reserved 里是一串记录，每条以 {magic, size} 开头。找出保存 V0–V31 / FPSR / FPCR 的那条 */
static struct kernel_fpsimd_context *find_fpsimd(ucontext_t *uc)
{
    uintptr_t p = (uintptr_t)uc->uc_mcontext.__reserved;
    uintptr_t end = p + sizeof uc->uc_mcontext.__reserved;
    while (p + sizeof(struct kernel_ctx_head) <= end) {
        struct kernel_ctx_head *head = (struct kernel_ctx_head *)p;
        if (head->magic == 0 || head->size < sizeof *head || p + head->size > end)
            break;
        if (head->magic == EL0_FPSIMD_MAGIC && head->size >= sizeof(struct kernel_fpsimd_context))
            return (struct kernel_fpsimd_context *)p;
        p += head->size;
    }
    return NULL;
}

/*
 * 统一的信号处理函数：正常撞上 BRK #0（SIGTRAP）和中途异常都走这里。
 * 内核在进入处理函数之前已经把被打断时的全部现场保存进信号栈上的 ucontext：
 *   X0–X30、SP、PC、PSTATE 在 uc_mcontext 里；V0–V31、FPSR、FPCR 在后面的 FPSIMD 记录里。
 * 所以这里的寄存器已经不包含测试指令的状态，直接从 ucontext 读就是零污染的快照。
 * 读完用 siglongjmp 回主循环。
 */
static void on_signal(int signo, siginfo_t *info, void *uctx_raw)
{
    if (!g_case_active) {
        /* 不是在执行用例时来的信号：执行器自己出了问题。恢复默认处理后返回，
         * 被打断的指令会重新执行，进程按默认行为终止，不会带着坏掉的状态继续跑 */
        struct sigaction sa = {0};
        sa.sa_handler = SIG_DFL;
        sigaction(signo, &sa, NULL);
        return;
    }
    ucontext_t *uc = uctx_raw;
    struct TestResult *res = g_res;
    res->signo = (uint32_t)signo;
    res->si_code = (uint32_t)info->si_code;
    res->fault_addr = (uint64_t)(uintptr_t)info->si_addr;
    int64_t off = (int64_t)(uc->uc_mcontext.pc - (CODE_PAGE_ADDR + CODE_TEST_OFFSET));
    if (off < 0 || off > 4 * MAX_INSNS) {
        res->pc_offset = 0xFFFFFFFFu;
        g_anomalies.pc_outside++;
    } else {
        res->pc_offset = (uint32_t)off;
    }
    for (int i = 0; i < 31; i++)
        res->out_x[i] = uc->uc_mcontext.regs[i];
    res->out_sp = uc->uc_mcontext.sp;
    res->out_nzcv = (uint32_t)uc->uc_mcontext.pstate & 0xF0000000u;     /* N Z C V */
    struct kernel_fpsimd_context *fp = find_fpsimd(uc);
    if (fp) {
        res->out_fpsr = fp->fpsr;
        res->out_fpcr = fp->fpcr;
        memcpy(res->out_v, fp->vregs, sizeof res->out_v);
    } else {
        g_anomalies.no_fpsimd++;
    }
    g_case_active = 0;
    /* siglongjmp 回到 sigsetjmp 处。sigsetjmp 的第二个参数是 1，说明当时保存了信号屏蔽字，
     * 这里跳回去时会把它恢复；否则 SIGILL 等信号会一直处于屏蔽状态，下一条用例就收不到信号了 */
    siglongjmp(g_jmp, 1);
}

static void setup_signals(void)
{
    /* 独立的信号栈。测试指令执行时 SP 指向沙箱内部，如果没有信号栈，内核会把信号现场压进沙箱，
     * 直接改写被测内存。信号栈放在沙箱之外，就不会碰被测内存。 */
    stack_t ss = {0};
    ss.ss_sp = g_sigstack;
    ss.ss_size = sizeof g_sigstack;
    if (sigaltstack(&ss, NULL) != 0)
        die_errno("sigaltstack");

    static const int signals[] = { SIGTRAP, SIGILL, SIGSEGV, SIGBUS, SIGFPE };
    for (size_t i = 0; i < sizeof signals / sizeof signals[0]; i++) {
        struct sigaction sa = {0};
        sa.sa_sigaction = on_signal;
        sa.sa_flags = SA_SIGINFO | SA_ONSTACK;     /* SA_ONSTACK：处理函数跑在上面设置的信号栈上 */
        sigemptyset(&sa.sa_mask);
        if (sigaction(signals[i], &sa, NULL) != 0)
            die_errno("sigaction");
    }
}

/* ---------------------------------------------------------------- 执行一条用例 */

static void run_case(const struct TestCase *tc_in, struct TestResult *res_in)
{
    /* siglongjmp 跳回 sigsetjmp 之后，只有在 sigsetjmp 和 siglongjmp 之间被改过的局部变量才会变得不确定。
       这两个指针本身没有被改过，但按 C 标准的谨慎做法声明成 volatile，避免编译器把它们留在会被跳板冲掉的寄存器里 */
    const struct TestCase * volatile tc = tc_in;
    struct TestResult * volatile res = res_in;
    memset(res, 0, sizeof *res);
    res->magic = TESTRESULT_MAGIC;
    res->version = TESTRESULT_VERSION;
    res->case_id = tc->case_id;

    /* 1. 沙箱恢复成本用例的初始镜像：上一条用例留下的任何痕迹都被覆盖 */
    sandbox_seed(tc->mem_seed);
    memcpy(g_sandbox, g_golden, SANDBOX_SIZE);
    /* 2. 写代码页 */
    code_page_load(tc);
    g_res = res;
    /* 3. 保存返回点（含信号屏蔽字），然后进跳板。跳板不返回，控制权从信号处理函数里跳回来 */
    if (sigsetjmp(g_jmp, 1) == 0) {
        g_case_active = 1;
        trampoline_enter(tc->init_x, &tc->init_fpcr, &tc->init_v[0][0], tc->init_sp, g_host_state,
                         (void *)CODE_PAGE_ADDR);
    }
    /* 4. 回到主循环：先把执行器自己的 FP 状态和标志位恢复，再做其余的工作 */
    restore_host_state(g_host_state);
    res->out_mem_hash = fnv1a64(g_sandbox, SANDBOX_SIZE);
    uint32_t changed = 0;
    for (size_t i = 0; i < SANDBOX_SIZE; i++)
        changed += g_sandbox[i] != ((const uint8_t *)g_golden)[i];
    res->mem_changed_bytes = changed;
}

/*
 * 把刚执行完的沙箱相对初始镜像的改动整理成一条内存记录，写进 buf：struct MemDiffHead + n_chunks 个（struct MemChunk + 数据）。
 * 连续改动的字节是一块；两块之间隔着的未改动字节不超过 MEM_MERGE_GAP 个时并成一块（块里连那几个没改的字节一起存）。
 * 块数或数据量超过上限就不再记录，flags 记 MEM_DIFF_TRUNCATED。返回写进 buf 的字节数。
 * 要在 run_case 之后、下一条用例重新填充沙箱之前调用。
 */
static size_t build_memdiff(uint32_t case_id, uint8_t *buf, size_t cap)
{
    const uint8_t *golden = (const uint8_t *)g_golden;
    struct MemDiffHead head = {.case_id = case_id};
    size_t pos = sizeof head, start = 0, run_end = 0;     /* [start, run_end) 是正在收集的一块改动 */
    bool open = false;
    for (size_t i = 0; i <= SANDBOX_SIZE; i++) {
        bool changed = i < SANDBOX_SIZE && g_sandbox[i] != golden[i];
        /* 已经开着一块，后面又隔了太多没改的字节，或者已经到了沙箱尽头：这一块到此为止。
           尽头这一条不能少：改动贴着沙箱最后几个字节时，不会再有“后面隔了太多没改的字节”的机会 */
        if (open && (i == SANDBOX_SIZE || i - run_end > MEM_MERGE_GAP)) {
            size_t len = run_end - start;
            if (head.n_chunks >= MEM_MAX_CHUNKS || head.payload_bytes + len > MEM_MAX_BYTES
                || pos + sizeof(struct MemChunk) + len > cap) {
                head.flags |= MEM_DIFF_TRUNCATED;
                g_anomalies.mem_truncated++;
                break;
            }
            struct MemChunk chunk = {.offset = (uint32_t)start, .length = (uint32_t)len};
            memcpy(buf + pos, &chunk, sizeof chunk);
            memcpy(buf + pos + sizeof chunk, g_sandbox + start, len);
            pos += sizeof chunk + len;
            head.n_chunks++;
            head.payload_bytes += (uint32_t)len;
            open = false;
        }
        if (changed) {
            if (!open) {
                start = i;
                open = true;
            }
            run_end = i + 1;
        }
    }
    memcpy(buf, &head, sizeof head);
    return pos;
}

/* 回放：初始镜像加上内存记录里的改动块，应当与执行后的沙箱逐字节相同（被截断的记录不算） */
static bool replay_matches(const uint8_t *rec, size_t len)
{
    static uint8_t image[SANDBOX_SIZE];
    struct MemDiffHead head;
    memcpy(&head, rec, sizeof head);
    if (len < sizeof head || (head.flags & MEM_DIFF_TRUNCATED))
        return false;
    memcpy(image, g_golden, SANDBOX_SIZE);
    size_t pos = sizeof head;
    for (uint32_t k = 0; k < head.n_chunks; k++) {
        struct MemChunk chunk;
        if (pos + sizeof chunk > len)
            return false;
        memcpy(&chunk, rec + pos, sizeof chunk);
        pos += sizeof chunk;
        if (chunk.offset + (size_t)chunk.length > SANDBOX_SIZE || pos + chunk.length > len)
            return false;
        memcpy(image + chunk.offset, rec + pos, chunk.length);
        pos += chunk.length;
    }
    return pos == len && memcmp(image, g_sandbox, SANDBOX_SIZE) == 0;
}

/* 伴随文件的名字：<out> 去掉末尾的 ".bin" 再加后缀（没有 .bin 就直接加）。与 common/testcase.py 的 mem_path 相同 */
static char *sidecar_path(const char *out_path, const char *suffix)
{
    size_t n = strlen(out_path), cut = n;
    if (n > 4 && !strcmp(out_path + n - 4, ".bin"))
        cut = n - 4;
    char *p = malloc(cut + strlen(suffix) + 1);
    if (!p)
        die("内存不足");
    memcpy(p, out_path, cut);
    strcpy(p + cut, suffix);
    return p;
}

static void setup(void)
{
    map_layout();
    setup_signals();
}

/* ---------------------------------------------------------------- 自检 */

static int g_failures;

static void check(int cond, const char *what)
{
    printf("  [%s] %s\n", cond ? "ok" : "FAIL", what);
    if (!cond)
        g_failures++;
}

/* 用显眼且互不相同的值填满全部寄存器：哪个寄存器被跳板或执行器碰过，都能看出来。 */
static void fill_state(struct TestCase *tc, uint32_t insn, uint32_t tag)
{
    memset(tc, 0, sizeof *tc);
    tc->magic = TESTCASE_MAGIC;
    tc->version = TESTCASE_VERSION;
    tc->insn_count = 1;
    tc->code[0] = insn;
    tc->code[1] = BRK0;
    for (int i = 0; i < 31; i++)
        tc->init_x[i] = 0x1111000000000000ull | ((uint64_t)tag << 32) | (unsigned)i;
    tc->init_x[16] = 0xDEAD000000000000ull | ((uint64_t)tag << 16) | 0x16;    /* 跳板占用的两个寄存器，特意用显眼的值 */
    tc->init_x[30] = 0xCAFE000000000000ull | ((uint64_t)tag << 16) | 0x1E;
    tc->init_sp = SANDBOX_ADDR + 0xC000;
    for (int i = 0; i < 32; i++) {
        tc->init_v[i][0] = 0xAAAA000000000000ull | ((uint64_t)tag << 32) | (unsigned)i;
        tc->init_v[i][1] = 0xBBBB000000000000ull | ((uint64_t)tag << 32) | (unsigned)i;
    }
    /* FPCR = 0x02000000：DN（Default NaN，第 25 位）= 1，FZ（第 24 位）= 0，RMode（[23:22]）= 00 即舍入到最近偶数。
       位域位置取自规范 Registers.json 的 FPCR。所有用例统一用这个值，在 common/testcase.py 里是同一个常量 */
    tc->init_fpcr = INIT_FPCR;
    tc->init_fpsr = 0;
    tc->init_nzcv = 0x50000000;          /* Z = 1，C = 1 */
    tc->mem_seed = 0x0123456700000000ull | tag;
}

/* 允许变动的通用寄存器、向量寄存器各用一张位掩码给出（第 i 位是寄存器 i）；掩码之外的寄存器、SP、三个控制字都必须与初始值相同 */
static bool untouched_except(const struct TestCase *tc, const struct TestResult *res, uint32_t xmask, uint32_t vmask)
{
    for (int i = 0; i < 31; i++)
        if (!((xmask >> i) & 1u) && res->out_x[i] != tc->init_x[i])
            return false;
    for (int i = 0; i < 32; i++)
        if (!((vmask >> i) & 1u) && (res->out_v[i][0] != tc->init_v[i][0] || res->out_v[i][1] != tc->init_v[i][1]))
            return false;
    return res->out_sp == tc->init_sp && res->out_fpcr == tc->init_fpcr && res->out_fpsr == tc->init_fpsr
        && res->out_nzcv == tc->init_nzcv;
}

/* 除 skip_x 之外的所有通用寄存器、除 skip_v 之外的所有向量寄存器、SP、三个控制字都与初始值相同（序号给负数表示没有例外） */
static bool untouched(const struct TestCase *tc, const struct TestResult *res, int skip_x, int skip_v)
{
    return untouched_except(tc, res, skip_x < 0 ? 0u : 1u << skip_x, skip_v < 0 ? 0u : 1u << skip_v);
}

static int selftest(void)
{
    struct TestCase tc;
    struct TestResult res;

    printf("sizeof(struct TestCase) = %zu，sizeof(struct TestResult) = %zu，sizeof(struct ResultHeader) = %zu\n",
           sizeof(struct TestCase), sizeof(struct TestResult), sizeof(struct ResultHeader));
    struct MemDiffHead mhead;
    struct MemChunk mchunk;
    size_t mlen;
    sandbox_seed(REF_SEED);
    printf("SplitMix64(seed=0x%016llX) 前两个字: 0x%016llX 0x%016llX\n", (unsigned long long)REF_SEED,
           (unsigned long long)g_golden[0], (unsigned long long)g_golden[1]);
    printf("FNV-1a 64 of 64KB image(seed=0x%016llX): 0x%016llX\n", (unsigned long long)REF_SEED,
           (unsigned long long)fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE));

    printf("\n用例 1（算术）：ADD X0, X1, X2，X1 = 3，X2 = 5\n");
    fill_state(&tc, 0x8B020020, 1);          /* ADD X0, X1, X2 */
    tc.case_id = 1;
    tc.init_x[1] = 3;
    tc.init_x[2] = 5;
    run_case(&tc, &res);
    check(res.signo == SIGTRAP, "以 SIGTRAP 结束");
    check(res.pc_offset == 4, "pc_offset == 4（BRK 在第 2 条指令的位置）");
    check(res.out_x[0] == 8, "X0 == 3 + 5 == 8");
    check(res.out_x[16] == tc.init_x[16] && res.out_x[30] == tc.init_x[30], "X16、X30 没有被跳板污染");
    check(untouched(&tc, &res, 0, -1), "其余寄存器、SP、FPCR/FPSR/NZCV 全部保持初始值");
    check(res.mem_changed_bytes == 0 && res.out_mem_hash == fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE),
          "沙箱没有任何改动，哈希等于初始镜像的哈希");
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
    memcpy(&mhead, g_membuf, sizeof mhead);
    check(mlen == sizeof mhead && mhead.case_id == 1 && mhead.n_chunks == 0 && mhead.payload_bytes == 0 && mhead.flags == 0,
          "内存记录：没有改动，只有一个 16 字节的记录头");

    printf("\n用例 2（访存）：STR X1, [X20]，X20 = 沙箱 + 0x8000\n");
    fill_state(&tc, 0xF9000281, 2);          /* STR X1, [X20] */
    tc.case_id = 2;
    sandbox_seed(tc.mem_seed);
    tc.init_x[20] = SANDBOX_ADDR + 0x8000;
    tc.init_x[1] = ~g_golden[0x8000 / 8];    /* 存入值取该处原值的按位取反：8 个字节都会变 */
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);      /* 要在下面改动 g_golden 之前整理 */
    check(res.signo == SIGTRAP && res.pc_offset == 4, "以 SIGTRAP 结束，pc_offset == 4");
    check(res.mem_changed_bytes == 8, "沙箱恰好改动了 8 个字节");
    check(res.out_mem_hash != fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE), "沙箱哈希发生了变化");
    uint64_t expected = tc.init_x[1];
    memcpy((uint8_t *)g_golden + 0x8000, &expected, 8);
    check(res.out_mem_hash == fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE), "改动正是“X1 写到沙箱 0x8000 处”");
    check(untouched(&tc, &res, -1, -1), "所有寄存器保持初始值");
    memcpy(&mhead, g_membuf, sizeof mhead);
    memcpy(&mchunk, g_membuf + sizeof mhead, sizeof mchunk);
    uint64_t stored = 0;
    memcpy(&stored, g_membuf + sizeof mhead + sizeof mchunk, 8);
    check(mhead.case_id == 2 && mhead.n_chunks == 1 && mhead.payload_bytes == 8 && mhead.flags == 0
              && mchunk.offset == 0x8000 && mchunk.length == 8 && stored == expected
              && mlen == sizeof mhead + sizeof mchunk + 8,
          "内存记录：一块，偏移 0x8000、长 8 字节，数据正是 X1");

    printf("\n用例 3（非法指令）：UDF #0\n");
    fill_state(&tc, 0x00000000, 3);          /* UDF #0 */
    tc.case_id = 3;
    run_case(&tc, &res);
    check(res.signo == SIGILL, "以 SIGILL 结束");
    check(res.si_code == ILL_ILLOPC, "si_code == ILL_ILLOPC");
    check(res.pc_offset == 0, "pc_offset == 0（异常发生在第 1 条指令上）");
    check(untouched(&tc, &res, -1, -1) && res.mem_changed_bytes == 0, "所有寄存器保持初始值，沙箱没有改动");

    printf("\n用例 4（异常之后的恢复）：紧接着跑一条浮点指令 FADD D0, D1, D2\n");
    fill_state(&tc, 0x1E622820, 4);          /* FADD D0, D1, D2（编码用 llvm-mc 核对过） */
    tc.case_id = 4;
    tc.init_v[1][0] = 0x3FF8000000000000ull; /* D1 = 1.5 */
    tc.init_v[2][0] = 0x4002000000000000ull; /* D2 = 2.25 */
    run_case(&tc, &res);
    check(res.signo == SIGTRAP && res.pc_offset == 4, "以 SIGTRAP 结束，pc_offset == 4");
    check(res.out_v[0][0] == 0x400E000000000000ull, "D0 == 1.5 + 2.25 == 3.75");
    /* 规范 fadd_float.xml：result = Zeros{128}; result[0+:esize] = FPAdd(...); V{128}(d) = result。
       即标量双精度指令写的是整个 V0，高 64 位是 0（合并写法要 FEAT_FPMR，本机没有） */
    check(res.out_v[0][1] == 0, "V0 的高 64 位被清零（标量指令按规范写整个寄存器）");
    check(untouched(&tc, &res, -1, 0), "其余寄存器、SP、FPCR/FPSR/NZCV 全部是本用例的初始值（不是上一条用例留下的）");
    check(res.mem_changed_bytes == 0 && res.out_mem_hash == fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE),
          "沙箱是本用例的初始镜像，没有上一条用例留下的痕迹");

    printf("\n用例 5（内存记录，两条指令）：STRB W1, [X20]; STRB W2, [X20, #10]; STRB W3, [X20, #14]\n");
    fill_state(&tc, 0x39000281, 5);          /* STRB W1, [X20]（三条编码都用 llvm-mc 核对过） */
    tc.case_id = 5;
    tc.insn_count = 3;
    tc.code[1] = 0x39002A82;                 /* STRB W2, [X20, #10] */
    tc.code[2] = 0x39003A83;                 /* STRB W3, [X20, #14] */
    tc.code[3] = BRK0;
    tc.init_x[20] = SANDBOX_ADDR + 0x8000;
    sandbox_seed(tc.mem_seed);
    static const int spots[3] = {0, 10, 14};
    for (int k = 0; k < 3; k++)              /* 三个字节都存成与原值不同的值 */
        tc.init_x[k + 1] = ((const uint8_t *)g_golden)[0x8000 + spots[k]] ^ 0x5A;
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
    check(res.signo == SIGTRAP && res.pc_offset == 12, "以 SIGTRAP 结束，pc_offset == 12（BRK 在第 4 条指令的位置）");
    check(res.mem_changed_bytes == 3 && untouched(&tc, &res, -1, -1), "沙箱恰好改动了 3 个字节，所有寄存器保持初始值");
    /* 第 1 个字节与第 2 个之间隔着 9 个没改的字节：分成两块；第 2、3 个之间只隔 3 个：并成一块。
       记录的排法是“记录头、第 1 块的头、第 1 块的数据、第 2 块的头、第 2 块的数据” */
    memcpy(&mhead, g_membuf, sizeof mhead);
    memcpy(&mchunk, g_membuf + sizeof mhead, sizeof mchunk);
    const uint8_t *d1 = g_membuf + sizeof mhead + sizeof mchunk;
    size_t p2 = sizeof mhead + sizeof mchunk + mchunk.length;            /* 第 2 块的记录头的位置 */
    struct MemChunk chunk2;
    memcpy(&chunk2, g_membuf + p2, sizeof chunk2);
    const uint8_t *d2 = g_membuf + p2 + sizeof chunk2;
    check(mhead.case_id == 5 && mhead.n_chunks == 2 && mhead.flags == 0 && mhead.payload_bytes == 6
              && mlen == sizeof mhead + 2 * sizeof mchunk + 6,
          "内存记录：两块，共 6 个字节");
    check(mchunk.offset == 0x8000 && mchunk.length == 1 && d1[0] == (uint8_t)tc.init_x[1],
          "第 1 块：偏移 0x8000、长 1，数据是 W1 的低字节");
    check(chunk2.offset == 0x800A && chunk2.length == 5 && d2[0] == (uint8_t)tc.init_x[2] && d2[4] == (uint8_t)tc.init_x[3]
              && memcmp(d2 + 1, (const uint8_t *)g_golden + 0x800B, 3) == 0,
          "第 2 块：偏移 0x800A、长 5（两个改动字节连中间 3 个没改的一起存）");
    check(replay_matches(g_membuf, mlen), "回放：初始镜像 + 内存记录里的改动块 == 执行后的沙箱");

    printf("\n用例 6（内存记录，沙箱尽头）：STR X1, [X20]，X20 = 沙箱 + 0xFFF8，写的正好是最后 8 个字节\n");
    fill_state(&tc, 0xF9000281, 6);          /* STR X1, [X20] */
    tc.case_id = 6;
    sandbox_seed(tc.mem_seed);
    tc.init_x[20] = SANDBOX_ADDR + 0xFFF8;
    tc.init_x[1] = ~g_golden[0xFFF8 / 8];
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
    check(res.signo == SIGTRAP && res.pc_offset == 4 && res.mem_changed_bytes == 8,
          "以 SIGTRAP 结束，沙箱最后 8 个字节都变了");
    memcpy(&mhead, g_membuf, sizeof mhead);
    memcpy(&mchunk, g_membuf + sizeof mhead, sizeof mchunk);
    memcpy(&stored, g_membuf + sizeof mhead + sizeof mchunk, 8);
    check(mhead.n_chunks == 1 && mchunk.offset == 0xFFF8 && mchunk.length == 8 && stored == tc.init_x[1]
              && replay_matches(g_membuf, mlen),
          "内存记录：一块，偏移 0xFFF8、长 8 字节（贴着沙箱尽头的改动也记下来了），回放与沙箱相同");

    printf("\n用例 7（4 条指令的依赖链）：ADD X0, X1, X2; SUB X3, X0, X4; ORR X5, X3, X6; STR X5, [X8]\n");
    fill_state(&tc, 0x8B020020, 7);          /* ADD X0, X1, X2（四条编码都用 llvm-mc 核对过） */
    tc.case_id = 7;
    tc.insn_count = 4;
    tc.code[1] = 0xCB040003;                 /* SUB X3, X0, X4 */
    tc.code[2] = 0xAA060065;                 /* ORR X5, X3, X6 */
    tc.code[3] = 0xF9000105;                 /* STR X5, [X8] */
    tc.code[4] = BRK0;
    tc.init_x[1] = 0x0000000100000003ull;
    tc.init_x[2] = 0x0000000200000005ull;
    tc.init_x[4] = 0x0000000100000002ull;
    tc.init_x[6] = 0x00000000F000000Full;
    tc.init_x[8] = SANDBOX_ADDR + 0x8100;
    sandbox_seed(tc.mem_seed);
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);      /* 要在下面临时改动 g_golden 之前整理 */
    check(res.signo == SIGTRAP && res.pc_offset == 16,
          "以 SIGTRAP 结束，pc_offset == 16 == insn_count * 4（BRK 在第 5 条指令的位置）");
    check(res.out_x[0] == 0x0000000300000008ull, "X0 == X1 + X2 == 0x0000000300000008");
    check(res.out_x[3] == 0x0000000200000006ull, "X3 == X0 - X4 == 0x0000000200000006");
    check(res.out_x[5] == 0x00000002F000000Full, "X5 == X3 | X6 == 0x00000002F000000F");
    static const uint8_t bytes7[8] = {0x0F, 0x00, 0x00, 0xF0, 0x02, 0x00, 0x00, 0x00};    /* X5 的小端字节，手算 */
    uint32_t changed7 = 0;
    for (int k = 0; k < 8; k++)              /* 这个种子下 0x8100 处原值是 5B 64 0E 53 C5 05 FC 48，8 个字节都会变 */
        changed7 += ((const uint8_t *)g_golden)[0x8100 + k] != bytes7[k];
    check(memcmp(g_sandbox + 0x8100, bytes7, 8) == 0 && changed7 == 8 && res.mem_changed_bytes == 8,
          "沙箱 0x8100 处的 8 个字节正是 X5 的小端表示，改动字节数 == 8");
    uint64_t saved7 = g_golden[0x8100 / 8];
    memcpy(g_golden + 0x8100 / 8, bytes7, 8);
    check(res.out_mem_hash == fnv1a64((const uint8_t *)g_golden, SANDBOX_SIZE),
          "沙箱哈希 == 只把 0x8100 处 8 个字节换成 X5 的镜像的哈希");
    memcpy(g_golden + 0x8100 / 8, &saved7, 8);
    check(untouched_except(&tc, &res, (1u << 0) | (1u << 3) | (1u << 5), 0),
          "除了 X0、X3、X5，其余寄存器（含 X16、X30）、SP、FPCR/FPSR/NZCV 全部保持初始值");
    memcpy(&mhead, g_membuf, sizeof mhead);
    memcpy(&mchunk, g_membuf + sizeof mhead, sizeof mchunk);
    memcpy(&stored, g_membuf + sizeof mhead + sizeof mchunk, 8);
    check(mhead.case_id == 7 && mhead.n_chunks == 1 && mhead.payload_bytes == 8 && mhead.flags == 0
              && mchunk.offset == 0x8100 && mchunk.length == 8 && stored == 0x00000002F000000Full
              && mlen == sizeof mhead + sizeof mchunk + 8,
          "内存记录：一块，偏移 0x8100、长 8 字节，数据正是 X5");
    check(replay_matches(g_membuf, mlen), "回放：初始镜像 + 内存记录里的改动块 == 执行后的沙箱");

    printf("\n用例 8（链中途出异常）：ADD X0, X1, X2; STR X0, [X8]; LDR X9, [X10]（X10 指向沙箱之后的护栏页）; ADD X11, X12, X13\n");
    fill_state(&tc, 0x8B020020, 8);          /* ADD X0, X1, X2（四条编码都用 llvm-mc 核对过） */
    tc.case_id = 8;
    tc.insn_count = 4;
    tc.code[1] = 0xF9000100;                 /* STR X0, [X8] */
    tc.code[2] = 0xF9400149;                 /* LDR X9, [X10] */
    tc.code[3] = 0x8B0D018B;                 /* ADD X11, X12, X13 */
    tc.code[4] = BRK0;
    tc.init_x[1] = 0x0000000100000003ull;
    tc.init_x[2] = 0x0000000200000005ull;
    tc.init_x[8] = SANDBOX_ADDR + 0x8200;
    tc.init_x[10] = SANDBOX_ADDR + SANDBOX_SIZE;     /* 沙箱末尾之后的一页是 PROT_NONE 的护栏页 */
    sandbox_seed(tc.mem_seed);
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
    check(res.signo == SIGSEGV && res.si_code == SEGV_ACCERR && res.fault_addr == SANDBOX_ADDR + SANDBOX_SIZE,
          "以 SIGSEGV 结束，si_code == SEGV_ACCERR，fault_addr == 护栏页的地址");
    check(res.pc_offset == 8, "pc_offset == 8（异常发生在第 3 条指令上）");
    check(res.out_x[0] == 0x0000000300000008ull, "第 1 条执行了：X0 == X1 + X2 == 0x0000000300000008");
    static const uint8_t bytes8[8] = {0x08, 0x00, 0x00, 0x00, 0x03, 0x00, 0x00, 0x00};    /* X0 的小端字节，手算 */
    check(memcmp(g_sandbox + 0x8200, bytes8, 8) == 0 && res.mem_changed_bytes == 8,
          "第 2 条执行了：沙箱 0x8200 处的 8 个字节是 X0 的小端表示，改动字节数 == 8");
    check(res.out_x[9] == tc.init_x[9], "出错的那条是读内存：目标寄存器 X9 保持初始值");
    check(res.out_x[11] == tc.init_x[11], "第 4 条没有执行：X11 保持初始值（执行了的话会变成 X12 + X13）");
    check(untouched_except(&tc, &res, 1u << 0, 0),
          "除了 X0，其余寄存器（含 X16、X30）、SP、FPCR/FPSR/NZCV 全部保持初始值");
    memcpy(&mhead, g_membuf, sizeof mhead);
    memcpy(&mchunk, g_membuf + sizeof mhead, sizeof mchunk);
    memcpy(&stored, g_membuf + sizeof mhead + sizeof mchunk, 8);
    check(mhead.case_id == 8 && mhead.n_chunks == 1 && mhead.payload_bytes == 8 && mhead.flags == 0
              && mchunk.offset == 0x8200 && mchunk.length == 8 && stored == 0x0000000300000008ull
              && replay_matches(g_membuf, mlen),
          "内存记录：一块，偏移 0x8200、长 8 字节（出错之前已经写进沙箱的那 8 个字节），回放与沙箱相同");

    /* 紧接着再跑同一条链，只把 X10 改回沙箱内：出过 SIGSEGV 之后执行器照常工作，这条链能走完 */
    printf("紧接着再跑一次同一条链，X10 改成沙箱 + 0x8300\n");
    tc.init_x[10] = SANDBOX_ADDR + 0x8300;
    sandbox_seed(tc.mem_seed);
    uint64_t word8300 = g_golden[0x8300 / 8];
    uint64_t sum8 = tc.init_x[12] + tc.init_x[13];
    run_case(&tc, &res);
    mlen = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
    check(res.signo == SIGTRAP && res.pc_offset == 16,
          "以 SIGTRAP 结束，pc_offset == 16 == insn_count * 4，这条链走完了");
    check(res.out_x[9] == word8300 && res.out_x[11] == sum8,
          "X9 == 沙箱 0x8300 处读出的字，X11 == X12 + X13（第 3、4 条都执行了）");
    check(memcmp(g_sandbox + 0x8200, bytes8, 8) == 0 && res.mem_changed_bytes == 8
              && untouched_except(&tc, &res, (1u << 0) | (1u << 9) | (1u << 11), 0),
          "沙箱只有 0x8200 处的 8 个字节变了，除了 X0、X9、X11 其余寄存器全部保持初始值");
    memcpy(&mhead, g_membuf, sizeof mhead);
    check(mhead.n_chunks == 1 && mhead.flags == 0 && replay_matches(g_membuf, mlen),
          "内存记录：一块，回放与沙箱相同");

    /* 执行器自身的状态：信号屏蔽字里不该残留任何屏蔽，信号栈仍然可用 */
    sigset_t cur;
    sigprocmask(SIG_SETMASK, NULL, &cur);
    static const int signals[] = { SIGTRAP, SIGILL, SIGSEGV, SIGBUS, SIGFPE };
    bool blocked = false;
    for (size_t i = 0; i < sizeof signals / sizeof signals[0]; i++)
        blocked |= sigismember(&cur, signals[i]) == 1;
    check(!blocked, "五个被接管的信号都没有残留在信号屏蔽字里");
    stack_t ss;
    sigaltstack(NULL, &ss);
    check(ss.ss_flags == 0 && ss.ss_size == SIGSTACK_SIZE, "信号栈仍然有效");

    check(g_anomalies.no_fpsimd == 0 && g_anomalies.pc_outside == 0, "没有出现“找不到 FPSIMD 记录”或“PC 跑出测试区”");
    printf("\n自检%s（失败 %d 项）\n", g_failures ? "未通过" : "通过", g_failures);
    return g_failures ? 1 : 0;
}

/* ---------------------------------------------------------------- 批量执行 */

static const char *signo_name(int signo)
{
    switch (signo) {
    case SIGTRAP: return "SIGTRAP";
    case SIGILL:  return "SIGILL";
    case SIGSEGV: return "SIGSEGV";
    case SIGBUS:  return "SIGBUS";
    case SIGFPE:  return "SIGFPE";
    default:      return "其他";
    }
}

static int run_file(const char *in_path, const char *out_path, const char *machine_id, uint32_t mem_mode)
{
    size_t id_len = strlen(machine_id);
    if (id_len == 0 || id_len >= sizeof ((struct ResultHeader *)0)->machine_id)
        die("--machine 给的机器代号长度要在 1–%zu 个字符之间", sizeof ((struct ResultHeader *)0)->machine_id - 1);

    FILE *fin = fopen(in_path, "rb");
    if (!fin)
        die_errno(in_path);
    if (fseek(fin, 0, SEEK_END) != 0)
        die_errno("fseek");
    long size = ftell(fin);
    if (size < 0)
        die_errno("ftell");
    if (size % sizeof(struct TestCase) != 0)
        die("%s 的长度 %ld 不是 %zu 的整数倍", in_path, size, sizeof(struct TestCase));
    long n = size / sizeof(struct TestCase);
    struct TestCase *cases = malloc(size ? size : 1);
    if (!cases)
        die("内存不足");
    if (fseek(fin, 0, SEEK_SET) != 0 || fread(cases, sizeof(struct TestCase), n, fin) != (size_t)n)
        die("读取 %s 失败", in_path);
    fclose(fin);

    /* 执行之前先把全部用例校验一遍：任何一条有问题都在跑之前报出来 */
    for (long i = 0; i < n; i++) {
        const struct TestCase *tc = &cases[i];
        if (tc->magic != TESTCASE_MAGIC || tc->version != TESTCASE_VERSION)
            die("第 %ld 条用例的 magic / 版本不对", i);
        if (tc->insn_count < 1 || tc->insn_count > MAX_INSNS || tc->code[tc->insn_count] != BRK0)
            die("第 %ld 条用例的 insn_count 或末尾的 BRK #0 不对", i);
    }

    FILE *fout = fopen(out_path, "wb");
    if (!fout)
        die_errno(out_path);
    char *mem_path = NULL, *full_path = NULL;
    FILE *fmem = NULL, *ffull = NULL;
    if (mem_mode != MEM_MODE_NONE) {
        mem_path = sidecar_path(out_path, "_mem.bin");
        fmem = fopen(mem_path, "wb");
        if (!fmem)
            die_errno(mem_path);
    }
    if (mem_mode == MEM_MODE_FULL) {
        full_path = sidecar_path(out_path, "_full.bin");
        ffull = fopen(full_path, "wb");
        if (!ffull)
            die_errno(full_path);
    }
    g_mem_mode = mem_mode;

    /* 文件头先写下去：万一中途断了，拿到文件的人也知道这是哪台机器、哪个用例集跑出来的。
       用例集的哈希是整个输入文件的 FNV-1a 64，生成机用 common/testcase.py 的 fnv1a64 算出来的一样 */
    struct ResultHeader hdr = {0};
    memcpy(hdr.magic, "TRH6", 4);
    hdr.version = RESULTHEADER_VERSION;
    hdr.header_size = sizeof hdr;
    hdr.record_size = sizeof(struct TestResult);
    hdr.case_count = (uint32_t)n;
    hdr.mem_mode = mem_mode;
    hdr.cases_fnv1a64 = fnv1a64((const uint8_t *)cases, (size_t)size);
    hdr.started_unix = (uint64_t)time(NULL);
    memcpy(hdr.machine_id, machine_id, id_len);
    struct utsname uts;
    if (uname(&uts) != 0)
        die_errno("uname");
    memcpy(hdr.kernel, uts.release, strnlen(uts.release, sizeof hdr.kernel - 1));     /* 超长就截断，hdr 其余字节是 0 */
    memcpy(hdr.runner_version, RUNNER_VERSION, strnlen(RUNNER_VERSION, sizeof hdr.runner_version - 1));
    hdr.page_size = (uint32_t)g_page;
    if (fwrite(&hdr, sizeof hdr, 1, fout) != 1)
        die_errno("写结果文件头失败");

    long counts[64] = {0};
    struct TestResult res;
    for (long i = 0; i < n; i++) {
        run_case(&cases[i], &res);
        if (res.signo < 64)
            counts[res.signo]++;
        if (fwrite(&res, sizeof res, 1, fout) != 1)
            die_errno("写出结果失败");
        if (fmem) {
            size_t len = build_memdiff(res.case_id, g_membuf, sizeof g_membuf);
            if (fwrite(g_membuf, 1, len, fmem) != len)
                die_errno("写内存记录失败");
        }
        if (ffull && fwrite(g_sandbox, 1, SANDBOX_SIZE, ffull) != SANDBOX_SIZE)
            die_errno("写完整沙箱失败");
        if ((i + 1) % 256 == 0 || i + 1 == n) {
            fflush(fout);                  /* 定期落盘：即使后面出了意外，已跑完的结果也在 */
            fprintf(stderr, "\r已执行 %ld / %ld", i + 1, n);
        }
    }
    /* 有内存记录被截断时，把这件事也记进文件头（文件头在文件开头，回头重写一次） */
    if (g_anomalies.mem_truncated) {
        hdr.flags = 1u;
        if (fseek(fout, 0, SEEK_SET) != 0 || fwrite(&hdr, sizeof hdr, 1, fout) != 1)
            die_errno("重写结果文件头失败");
    }
    if (fclose(fout) != 0)
        die_errno("关闭结果文件失败");
    if (fmem && fclose(fmem) != 0)
        die_errno("关闭内存记录文件失败");
    if (ffull && fclose(ffull) != 0)
        die_errno("关闭完整沙箱文件失败");
    fputc('\n', stderr);

    printf("共执行 %ld 条用例：", n);
    const char *sep = "";
    for (int s = 0; s < 64; s++) {
        if (counts[s]) {
            printf("%s%s %ld", sep, signo_name(s), counts[s]);
            sep = "，";
        }
    }
    printf("\n结果文件 %s：文件头（机器 %s，内核 %s）+ %ld 条记录\n", out_path, machine_id, uts.release, n);
    if (fmem)
        printf("内存记录 %s（%s）%s%s\n", mem_path, full_path ? "sparse + full" : "sparse",
               full_path ? "，完整沙箱 " : "", full_path ? full_path : "");
    else
        printf("不写内存记录（--mem none）\n");
    printf("异常：找不到 FPSIMD 记录 %ld 次，PC 跑出测试区 %ld 次，内存记录被截断 %ld 条\n",
           g_anomalies.no_fpsimd, g_anomalies.pc_outside, g_anomalies.mem_truncated);
    free(mem_path);
    free(full_path);
    free(cases);
    return 0;
}

static int usage(const char *prog)
{
    fprintf(stderr, "用法: %s --selftest\n"
                    "      %s --in <cases.bin> --out <results.bin> --machine <机器代号> [--mem none|sparse|full]\n"
                    "      --machine 必填：写进结果文件头，对拍时用来核对结果是谁跑的\n"
                    "      --mem 默认 sparse：改动过的内存字节写进伴随文件；none 不写；full 再加完整沙箱\n",
            prog, prog);
    return 2;
}

int main(int argc, char **argv)
{
    const char *in_path = NULL, *out_path = NULL, *machine_id = NULL;
    uint32_t mem_mode = MEM_MODE_SPARSE;
    if (argc == 2 && !strcmp(argv[1], "--selftest")) {
        setup();
        return selftest();
    }
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--in") && i + 1 < argc) {
            in_path = argv[++i];
        } else if (!strcmp(argv[i], "--out") && i + 1 < argc) {
            out_path = argv[++i];
        } else if (!strcmp(argv[i], "--machine") && i + 1 < argc) {
            machine_id = argv[++i];
        } else if (!strcmp(argv[i], "--mem") && i + 1 < argc) {
            const char *m = argv[++i];
            if (!strcmp(m, "none"))
                mem_mode = MEM_MODE_NONE;
            else if (!strcmp(m, "sparse"))
                mem_mode = MEM_MODE_SPARSE;
            else if (!strcmp(m, "full"))
                mem_mode = MEM_MODE_FULL;
            else
                return usage(argv[0]);
        } else {
            return usage(argv[0]);
        }
    }
    if ((in_path == NULL) != (out_path == NULL) || (in_path && machine_id == NULL))
        return usage(argv[0]);
    if (in_path) {
        setup();
        return run_file(in_path, out_path, machine_id, mem_mode);
    }
    return usage(argv[0]);
}
