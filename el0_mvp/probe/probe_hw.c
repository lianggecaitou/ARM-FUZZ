/*
 * probe_hw.c —— 轻量硬件能力探针（原生 AArch64 编译，无第三方依赖）：只采集，不判定。
 *
 * 采集并原样导出四样东西。判定全部在控制机侧做（probe/derive_features.py 按声明式规则表 probe/feat_rules.json），
 * 所以规则变了不用重新编译、重新分发探针：
 *   1. raw_id_regs    Op0 = 3、Op1 = 0、CRn = 0 这片 Feature ID 空间的每个槽位（CRm 0–7 × Op2 0–7，共 64 个）：
 *                     "0x…" 是读到的值；"sigill" 是硬件没有这个寄存器或内核不认识这个编码；"no_cpuid" 是内核不许 EL0 读
 *   2. hwcap          AT_HWCAP / AT_HWCAP2 / AT_HWCAP3 / AT_HWCAP4 的原始值
 *   3. cpu_topology   每个核的 MIDR：先读 /sys/devices/system/cpu/cpu<N>/regs/identification/midr_el1，读不到退到 /proc/cpuinfo，
 *                     再退到当前核；按 MIDR 归并成核类型并给出 CPU 编号列表，调度时据此绑核
 *   4. kernel / board / cpu   uname、机型、/proc/cpuinfo 概况
 *
 * 读 ID 寄存器用 sigsetjmp / siglongjmp 兜住 SIGILL：读不到只是记一笔，探针照常跑完，退出码不受影响。
 *
 * 用法：
 *   gcc -O2 -Wall -Wextra -o probe_hw probe_hw.c
 *   ./probe_hw --machine-id <机器代号> > <机器代号>.probe.json     # JSON 写到标准输出
 *   ./probe_hw --machine-id qemu-aarch64 --cpu-model max --emulator "qemu-aarch64-static 9.2.1"
 *                                                                   # 在 QEMU 里跑时写明 CPU 型号与工具版本，对拍时要核对
 */
#define _GNU_SOURCE
#include <errno.h>
#include <sched.h>
#include <setjmp.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/auxv.h>
#include <sys/utsname.h>
#include <time.h>

#ifndef AT_HWCAP3                      /* glibc 2.39 之前没有定义；编号取自 Linux include/uapi/linux/auxvec.h */
#define AT_HWCAP3 29                   /* 注意 26 是 AT_HWCAP2，27、28 是 AT_RSEQ_* */
#define AT_HWCAP4 30
#endif

#define MAX_CPUS 4096
#define MAX_GROUPS 256                 /* 核类型（不同的 MIDR）最多记这么多，超出的核记进 dropped */

/* ---------------------------------------------------------------- 1. Feature ID 空间的槽位表
 *
 * 编码是 MRS 的通用写法 S<op0>_<op1>_C<CRn>_<CRm>_<op2>，交给汇编器去编码，不手写指令字。
 * 标准助记名取自 Arm AARCHMRS 规范 2026-09_rel（build 868）的 Registers.json；规范里没有定义的槽位写 NULL。
 * CRm = 0 是 MIDR / MPIDR / REVIDR，CRm = 1 是 AArch32 的 ID_PFR / ID_DFR / ID_AFR / ID_MMFR0–3，CRm = 3 的前三个是 MVFR。 */
#define FOR_EACH_ID_SLOT(X) \
    X(s3_0_c0_c0_0, "MIDR_EL1")          X(s3_0_c0_c0_1, NULL)                 X(s3_0_c0_c0_2, NULL) \
    X(s3_0_c0_c0_3, NULL)                X(s3_0_c0_c0_4, NULL)                 X(s3_0_c0_c0_5, "MPIDR_EL1") \
    X(s3_0_c0_c0_6, "REVIDR_EL1")        X(s3_0_c0_c0_7, NULL) \
    X(s3_0_c0_c1_0, "ID_PFR0_EL1")       X(s3_0_c0_c1_1, "ID_PFR1_EL1")        X(s3_0_c0_c1_2, "ID_DFR0_EL1") \
    X(s3_0_c0_c1_3, "ID_AFR0_EL1")       X(s3_0_c0_c1_4, "ID_MMFR0_EL1")       X(s3_0_c0_c1_5, "ID_MMFR1_EL1") \
    X(s3_0_c0_c1_6, "ID_MMFR2_EL1")      X(s3_0_c0_c1_7, "ID_MMFR3_EL1") \
    X(s3_0_c0_c2_0, "ID_ISAR0_EL1")      X(s3_0_c0_c2_1, "ID_ISAR1_EL1")       X(s3_0_c0_c2_2, "ID_ISAR2_EL1") \
    X(s3_0_c0_c2_3, "ID_ISAR3_EL1")      X(s3_0_c0_c2_4, "ID_ISAR4_EL1")       X(s3_0_c0_c2_5, "ID_ISAR5_EL1") \
    X(s3_0_c0_c2_6, "ID_MMFR4_EL1")      X(s3_0_c0_c2_7, "ID_ISAR6_EL1") \
    X(s3_0_c0_c3_0, "MVFR0_EL1")         X(s3_0_c0_c3_1, "MVFR1_EL1")          X(s3_0_c0_c3_2, "MVFR2_EL1") \
    X(s3_0_c0_c3_3, NULL)                X(s3_0_c0_c3_4, "ID_PFR2_EL1")        X(s3_0_c0_c3_5, "ID_DFR1_EL1") \
    X(s3_0_c0_c3_6, "ID_MMFR5_EL1")      X(s3_0_c0_c3_7, NULL) \
    X(s3_0_c0_c4_0, "ID_AA64PFR0_EL1")   X(s3_0_c0_c4_1, "ID_AA64PFR1_EL1")    X(s3_0_c0_c4_2, "ID_AA64PFR2_EL1") \
    X(s3_0_c0_c4_3, NULL)                X(s3_0_c0_c4_4, "ID_AA64ZFR0_EL1")    X(s3_0_c0_c4_5, "ID_AA64SMFR0_EL1") \
    X(s3_0_c0_c4_6, NULL)                X(s3_0_c0_c4_7, "ID_AA64FPFR0_EL1") \
    X(s3_0_c0_c5_0, "ID_AA64DFR0_EL1")   X(s3_0_c0_c5_1, "ID_AA64DFR1_EL1")    X(s3_0_c0_c5_2, "ID_AA64DFR2_EL1") \
    X(s3_0_c0_c5_3, NULL)                X(s3_0_c0_c5_4, "ID_AA64AFR0_EL1")    X(s3_0_c0_c5_5, "ID_AA64AFR1_EL1") \
    X(s3_0_c0_c5_6, NULL)                X(s3_0_c0_c5_7, NULL) \
    X(s3_0_c0_c6_0, "ID_AA64ISAR0_EL1")  X(s3_0_c0_c6_1, "ID_AA64ISAR1_EL1")   X(s3_0_c0_c6_2, "ID_AA64ISAR2_EL1") \
    X(s3_0_c0_c6_3, "ID_AA64ISAR3_EL1")  X(s3_0_c0_c6_4, NULL)                 X(s3_0_c0_c6_5, NULL) \
    X(s3_0_c0_c6_6, NULL)                X(s3_0_c0_c6_7, NULL) \
    X(s3_0_c0_c7_0, "ID_AA64MMFR0_EL1")  X(s3_0_c0_c7_1, "ID_AA64MMFR1_EL1")   X(s3_0_c0_c7_2, "ID_AA64MMFR2_EL1") \
    X(s3_0_c0_c7_3, "ID_AA64MMFR3_EL1")  X(s3_0_c0_c7_4, "ID_AA64MMFR4_EL1")   X(s3_0_c0_c7_5, NULL) \
    X(s3_0_c0_c7_6, NULL)                X(s3_0_c0_c7_7, NULL)

struct id_slot {
    const char *enc, *name;
    uint64_t (*read)(void);
    const char *value;                  /* "0x…" / "sigill" / "no_cpuid" */
    char text[20];                      /* 读到的值的文字，存在这里 */
};

/* 每个槽位一个读取函数，函数体只有一条 mrs 指令。 */
#define DEFINE_SLOT_READER(enc, name) \
    static uint64_t read_##enc(void) { uint64_t v; __asm__ volatile("mrs %0, " #enc : "=r"(v)); return v; }
FOR_EACH_ID_SLOT(DEFINE_SLOT_READER)

#define SLOT_ENTRY(enc, name) { #enc, name, read_##enc, NULL, "" },
static struct id_slot k_slots[] = { FOR_EACH_ID_SLOT(SLOT_ENTRY) };
#define N_ID_SLOTS (sizeof k_slots / sizeof k_slots[0])
static uint64_t g_ctr;

/*
 * 读 ID 寄存器时的 SIGILL 兜底。
 * 硬件没有这个寄存器，或内核不认识这个编码时，EL0 上的 mrs 被当成未定义指令，进程收到 SIGILL。
 * 处理函数里用 siglongjmp 直接跳回读取之前：sigsetjmp 存过信号屏蔽字，跳回时一并恢复（SIGILL 不会被一直屏蔽着）。
 * 不是在读寄存器的过程中触发的 SIGILL，恢复默认处理，返回后重新执行那条指令。
 */
static sigjmp_buf g_jmp;
static volatile sig_atomic_t g_reading;
static volatile uint64_t g_value;

static void on_sigill(int signo)
{
    (void)signo;
    if (g_reading) {
        g_reading = 0;
        siglongjmp(g_jmp, 1);
    }
    struct sigaction sa = {0};
    sa.sa_handler = SIG_DFL;
    sigaction(SIGILL, &sa, NULL);
}

/* 读一个寄存器：读到返回 true，值在 g_value；触发 SIGILL 返回 false。
 * 读取函数先存进全局量再 sigsetjmp：跳回以后不依赖任何局部变量 */
static uint64_t (*g_reader)(void);

static bool read_guarded(uint64_t (*reader)(void))
{
    g_reader = reader;
    if (sigsetjmp(g_jmp, 1) != 0)
        return false;
    g_reading = 1;
    g_value = g_reader();
    g_reading = 0;
    return true;
}

static uint64_t read_CTR_EL0(void) { uint64_t v; __asm__ volatile("mrs %0, ctr_el0" : "=r"(v)); return v; }

/* HWCAP_CPUID 没置位时内核不许 EL0 直接读 ID 寄存器（读了会被当成未定义指令，或被仿真成 0），那就一个都不读 */
static void collect_id_slots(bool cpuid)
{
    for (size_t i = 0; i < N_ID_SLOTS; i++) {
        struct id_slot *s = &k_slots[i];
        if (!cpuid)
            s->value = "no_cpuid";
        else if (read_guarded(s->read)) {
            snprintf(s->text, sizeof s->text, "0x%016llx", (unsigned long long)g_value);
            s->value = s->text;
        } else {
            s->value = "sigill";
        }
    }
    /* CTR_EL0 给出缓存行大小，EL0 始终可读；它不在上面那片空间里（Op1 = 3），单独读 */
    g_ctr = read_guarded(read_CTR_EL0) ? g_value : 0;
}

/* ---------------------------------------------------------------- 2. HWCAP */

/* 下标依次对应 AT_HWCAP、AT_HWCAP2、AT_HWCAP3、AT_HWCAP4（名字里的编号 0、2、3、4） */
#define N_HWCAP_WORDS 4
static const unsigned long k_auxv_type[N_HWCAP_WORDS] = { AT_HWCAP, AT_HWCAP2, AT_HWCAP3, AT_HWCAP4 };
static const char *const k_auxv_name[N_HWCAP_WORDS] = { "AT_HWCAP", "AT_HWCAP2", "AT_HWCAP3", "AT_HWCAP4" };
static uint64_t g_hwcap[N_HWCAP_WORDS];
static bool g_hwcap_ok[N_HWCAP_WORDS];
#define HWCAP_CPUID_BIT 11

static void collect_hwcap(void)
{
    for (int i = 0; i < N_HWCAP_WORDS; i++) {
        errno = 0;
        unsigned long v = getauxval(k_auxv_type[i]);
        g_hwcap[i] = v;
        g_hwcap_ok[i] = !(v == 0 && errno == ENOENT);    /* 内核太旧，auxv 里没有这一项 */
    }
}

static bool hwcap_bit_set(int word, int bit)
{
    int i = word == 0 ? 0 : word - 1;
    return g_hwcap_ok[i] && (g_hwcap[i] >> bit) & 1;
}

/* ---------------------------------------------------------------- 小工具 */

static void json_str(const char *s)
{
    putchar('"');
    for (const unsigned char *p = (const unsigned char *)s; *p; p++) {
        switch (*p) {
        case '"':  fputs("\\\"", stdout); break;
        case '\\': fputs("\\\\", stdout); break;
        case '\n': fputs("\\n", stdout); break;
        case '\r': fputs("\\r", stdout); break;
        case '\t': fputs("\\t", stdout); break;
        default:
            if (*p < 0x20)
                printf("\\u%04x", *p);
            else
                putchar(*p);
        }
    }
    putchar('"');
}

static void json_hex(uint64_t v)
{
    printf("\"0x%016llx\"", (unsigned long long)v);
}

/* 读一个小文件开头的文本（到第一个 NUL 或换行为止），读不到返回 false */
static bool read_small(const char *path, char *buf, size_t size)
{
    FILE *f = fopen(path, "r");
    if (!f)
        return false;
    size_t n = fread(buf, 1, size - 1, f);
    fclose(f);
    buf[n] = 0;
    for (size_t i = 0; i < n; i++) {
        if (buf[i] == '\0' || buf[i] == '\n' || buf[i] == '\r') {
            buf[i] = 0;
            break;
        }
    }
    return buf[0] != 0;
}

/* 去掉字符串两端的空白，原地修改 */
static char *trim(char *s)
{
    while (*s == ' ' || *s == '\t')
        s++;
    char *end = s + strlen(s);
    while (end > s && (end[-1] == ' ' || end[-1] == '\t' || end[-1] == '\n' || end[-1] == '\r'))
        *--end = 0;
    return s;
}

/* ---------------------------------------------------------------- 3. cpuinfo、机型、核拓扑 */

struct cpu_desc {
    char implementer[32], part[32], variant[32], revision[32], model[96];
};

static struct cpu_desc g_cpus[MAX_CPUS];                  /* /proc/cpuinfo 里的处理器，按 processor 号排 */
static int g_ncpu;
static char g_features[8192];
static char g_board[128];                                 /* 整机型号，如 Raspberry Pi 5 Model B Rev 1.0 */
static struct utsname g_uts;

static void collect_cpuinfo(void)
{
    /* 设备树里的整机型号（没有再试 DMI） */
    if (!read_small("/proc/device-tree/model", g_board, sizeof g_board))
        read_small("/sys/devices/virtual/dmi/id/product_name", g_board, sizeof g_board);
    FILE *f = fopen("/proc/cpuinfo", "r");
    if (f) {
        char line[8192];
        int idx = -1;
        while (fgets(line, sizeof line, f)) {
            char *colon = strchr(line, ':');
            if (!colon)
                continue;
            *colon = 0;
            char *key = trim(line), *val = trim(colon + 1);
            if (!strcmp(key, "processor")) {             /* 每个处理器的第一行：给出它在表里的下标 */
                char *end;
                long n = strtol(val, &end, 10);
                idx = (*end == 0 && n >= 0 && n < MAX_CPUS) ? (int)n : g_ncpu;
            } else if (idx < 0) {                        /* 没有 processor 行：从头到尾算一个处理器 */
                idx = g_ncpu;
            }
            if (idx >= MAX_CPUS)
                continue;
            if (idx >= g_ncpu)
                g_ncpu = idx + 1;
            struct cpu_desc *cur = &g_cpus[idx];
            if (!strcmp(key, "CPU implementer"))
                snprintf(cur->implementer, sizeof cur->implementer, "%s", val);
            else if (!strcmp(key, "CPU part"))
                snprintf(cur->part, sizeof cur->part, "%s", val);
            else if (!strcmp(key, "CPU variant"))
                snprintf(cur->variant, sizeof cur->variant, "%s", val);
            else if (!strcmp(key, "CPU revision"))
                snprintf(cur->revision, sizeof cur->revision, "%s", val);
            else if (!strcmp(key, "model name"))         /* 有的内核不输出这一项 */
                snprintf(cur->model, sizeof cur->model, "%s", val);
            else if (!strcmp(key, "Features"))           /* arm64 上各处理器的 Features 行相同，保留一份 */
                snprintf(g_features, sizeof g_features, "%s", val);
        }
        fclose(f);
    }
    uname(&g_uts);
}

/* CPU 列表（"0-11"、"0-3,5,9-11"）→ 位图。任何一段超出 MAX_CPUS 都算失败 */
static bool parse_cpulist(const char *s, bool *bits)
{
    bool any = false;
    while (*s) {
        char *end;
        long a = strtol(s, &end, 10);
        if (end == s || a < 0)
            return false;
        long b = a;
        if (*end == '-') {
            s = end + 1;
            b = strtol(s, &end, 10);
            if (end == s || b < a)
                return false;
        }
        if (b >= MAX_CPUS)
            return false;
        for (long i = a; i <= b; i++)
            bits[i] = true;
        any = true;
        s = (*end == ',') ? end + 1 : end;
    }
    return any;
}

/* 位图 → 紧凑的 CPU 列表文字；放不下就截断 */
static void format_cpulist(const bool *bits, char *out, size_t size)
{
    size_t n = 0;
    out[0] = 0;
    for (int i = 0; i < MAX_CPUS; i++) {
        if (!bits[i])
            continue;
        int j = i;
        while (j + 1 < MAX_CPUS && bits[j + 1])
            j++;
        int w = snprintf(out + n, size - n, "%s%d", n ? "," : "", i);
        if (w < 0 || (size_t)w >= size - n)
            return;
        n += (size_t)w;
        if (j > i) {
            w = snprintf(out + n, size - n, "-%d", j);
            if (w < 0 || (size_t)w >= size - n)
                return;
            n += (size_t)w;
        }
        i = j;
    }
}

static int hex_field(const char *s)
{
    char *end;
    long v = strtol(s, &end, 16);
    return (*end == 0 && end != s && v >= 0 && v <= 0xFFFF) ? (int)v : 0;
}

/* /proc/cpuinfo 的 implementer / variant / part / revision 按 MIDR_EL1 的位布局拼一个 MIDR：
 * [31:24] implementer，[23:20] variant，[19:16] architecture（0xF），[15:4] part，[3:0] revision */
static uint64_t midr_of(const struct cpu_desc *d)
{
    return ((uint64_t)hex_field(d->implementer) << 24) | ((uint64_t)hex_field(d->variant) << 20) | (0xFull << 16)
         | ((uint64_t)hex_field(d->part) << 4) | (uint64_t)hex_field(d->revision);
}

/* 核类型：MIDR 相同的核归为一组。每个核属于哪一组记在 g_group_of 里 */
struct core_group {
    uint64_t midr;
    bool has_midr, has_revidr;
    uint64_t revidr;
    struct cpu_desc desc;                                 /* 这一组的第一个核在 /proc/cpuinfo 里的描述 */
};
static struct core_group g_groups[MAX_GROUPS];
static int g_ngroups, g_dropped;
static int g_group_of[MAX_CPUS];                          /* -1：不属于任何一组 */
static const char *g_topo_source = "none";
static bool g_present[MAX_CPUS];
static char g_present_text[4096], g_affinity_text[4096];
static int g_current_cpu = -1;

static void add_core(int cpu, bool has_midr, uint64_t midr, bool has_revidr, uint64_t revidr, const struct cpu_desc *desc)
{
    if (!has_midr) {
        midr = midr_of(desc);                             /* sysfs 读不到 MIDR：用 cpuinfo 的四个字段拼 */
        has_midr = desc->implementer[0] && desc->part[0];
    }
    int g = -1;
    for (int i = 0; i < g_ngroups && g < 0; i++)
        if (has_midr && g_groups[i].has_midr && g_groups[i].midr == midr)
            g = i;
    if (g < 0) {
        if (g_ngroups >= MAX_GROUPS) {
            g_dropped++;
            return;
        }
        g = g_ngroups++;
        memset(&g_groups[g], 0, sizeof g_groups[g]);
        g_groups[g].midr = midr, g_groups[g].has_midr = has_midr;
        g_groups[g].desc = *desc;
    }
    if (has_revidr && !g_groups[g].has_revidr)
        g_groups[g].has_revidr = true, g_groups[g].revidr = revidr;
    g_group_of[cpu] = g;
}

/*
 * 核拓扑，逐级降级，任何一级失败都不报错：
 *   sysfs    /sys/devices/system/cpu/present 给出 CPU 编号，每个 CPU 的 regs/identification/midr_el1 给出 MIDR
 *   cpuinfo  sysfs 读不到时，用 /proc/cpuinfo 每个处理器的 implementer / variant / part / revision 拼 MIDR
 *   current  两者都没有时（如在 qemu-user 下），只记当前核和它读到的 MIDR_EL1
 */
static void collect_topology(uint64_t midr_el1, bool has_midr_el1)
{
    char buf[4096];
    g_current_cpu = sched_getcpu();
    for (int i = 0; i < MAX_CPUS; i++)
        g_group_of[i] = -1;
    size_t size = CPU_ALLOC_SIZE(MAX_CPUS);
    cpu_set_t *set = CPU_ALLOC(MAX_CPUS);
    if (set) {
        static bool affinity[MAX_CPUS];
        if (sched_getaffinity(0, size, set) == 0)
            for (int i = 0; i < MAX_CPUS; i++)
                affinity[i] = CPU_ISSET_S(i, size, set) != 0;
        format_cpulist(affinity, g_affinity_text, sizeof g_affinity_text);
        CPU_FREE(set);
    }
    static const struct cpu_desc empty;

    int n_sysfs = 0;
    if (read_small("/sys/devices/system/cpu/present", buf, sizeof buf) && parse_cpulist(trim(buf), g_present)) {
        for (int cpu = 0; cpu < MAX_CPUS; cpu++) {
            if (!g_present[cpu])
                continue;
            char path[128], midr[64], revidr[64];
            snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/regs/identification/midr_el1", cpu);
            if (!read_small(path, midr, sizeof midr))
                continue;
            snprintf(path, sizeof path, "/sys/devices/system/cpu/cpu%d/regs/identification/revidr_el1", cpu);
            bool hasrev = read_small(path, revidr, sizeof revidr);
            n_sysfs++;
            add_core(cpu, true, strtoull(trim(midr), NULL, 16), hasrev, hasrev ? strtoull(trim(revidr), NULL, 16) : 0,
                     cpu < g_ncpu ? &g_cpus[cpu] : &empty);
        }
    }
    if (n_sysfs > 0) {
        g_topo_source = "sysfs";
    } else if (g_ncpu > 0 && g_cpus[0].implementer[0] && g_cpus[0].part[0]) {
        for (int i = 0; i < g_ncpu; i++) {
            if (g_cpus[i].implementer[0] && g_cpus[i].part[0]) {
                g_present[i] = true;
                add_core(i, false, 0, false, 0, &g_cpus[i]);
            }
        }
        g_topo_source = "cpuinfo";
    }
    if (g_ngroups == 0) {                                 /* 只知道当前核 */
        int cpu = g_current_cpu >= 0 ? g_current_cpu : 0;
        g_present[cpu] = true;
        if (has_midr_el1)
            add_core(cpu, true, midr_el1, false, 0, cpu < g_ncpu ? &g_cpus[cpu] : &empty);
        if (g_ngroups == 0) {                             /* 连 MIDR_EL1 也读不到：留一个空组，至少记下 CPU 编号 */
            g_groups[0] = (struct core_group){0};
            g_group_of[cpu] = 0;
            g_ngroups = 1;
        }
        g_topo_source = "current";
    }
    format_cpulist(g_present, g_present_text, sizeof g_present_text);
}

/* ---------------------------------------------------------------- 4. 输出 */

static void print_topology(void)
{
    fputs("  \"cpu_topology\": { \"source\": ", stdout);
    json_str(g_topo_source);
    fputs(", \"present_cpus\": ", stdout);
    json_str(g_present_text);
    printf(",\n    \"current_cpu\": %d, \"affinity\": ", g_current_cpu);
    json_str(g_affinity_text);
    printf(", \"dropped\": %d, \"groups\": [", g_dropped);
    for (int i = 0; i < g_ngroups; i++) {
        static bool cpus[MAX_CPUS];
        for (int c = 0; c < MAX_CPUS; c++)
            cpus[c] = g_group_of[c] == i;
        char text[4096];
        format_cpulist(cpus, text, sizeof text);
        const struct core_group *g = &g_groups[i];
        fputs(i ? ",\n      " : "\n      ", stdout);
        fputs("{ \"cpus\": ", stdout);
        json_str(text);
        fputs(", \"midr_el1\": ", stdout);
        if (g->has_midr)
            json_hex(g->midr);
        else
            fputs("null", stdout);
        fputs(", \"revidr_el1\": ", stdout);
        if (g->has_revidr)
            json_hex(g->revidr);
        else
            fputs("null", stdout);
        fputs(", \"implementer\": ", stdout);
        json_str(g->desc.implementer);
        fputs(", \"part\": ", stdout);
        json_str(g->desc.part);
        fputs(", \"variant\": ", stdout);
        json_str(g->desc.variant);
        fputs(", \"revision\": ", stdout);
        json_str(g->desc.revision);
        fputs(", \"model_name\": ", stdout);
        json_str(g->desc.model);
        fputs(" }", stdout);
    }
    fputs(g_ngroups ? "\n    ] },\n" : " ] },\n", stdout);
}

static void print_json(const char *machine_id, const char *cpu_model, const char *emulator)
{
    char when[64];
    time_t now = time(NULL);
    struct tm tm;
    localtime_r(&now, &tm);
    strftime(when, sizeof when, "%Y-%m-%dT%H:%M:%S%z", &tm);
    bool cpuid = hwcap_bit_set(0, HWCAP_CPUID_BIT);

    printf("{\n  \"schema_version\": 2,\n  \"machine_id\": ");
    json_str(machine_id);
    printf(",\n  \"probed_at\": ");
    json_str(when);
    fputs(",\n  \"emulator\": ", stdout);
    if (cpu_model || emulator) {
        fputs("{ \"cpu_model\": ", stdout);
        json_str(cpu_model ? cpu_model : "");
        fputs(", \"tool\": ", stdout);
        json_str(emulator ? emulator : "");
        fputs(" }", stdout);
    } else {
        fputs("null", stdout);
    }

    printf(",\n  \"kernel\": { \"sysname\": ");
    json_str(g_uts.sysname);
    printf(", \"release\": ");
    json_str(g_uts.release);
    printf(", \"version\": ");
    json_str(g_uts.version);
    printf(", \"machine\": ");
    json_str(g_uts.machine);
    fputs(", \"board\": ", stdout);
    if (g_board[0])
        json_str(g_board);
    else
        fputs("null", stdout);
    fputs(" },\n", stdout);

    /* /proc/cpuinfo 的概况：型号相同的核合并成一条 */
    printf("  \"cpu\": { \"ncpu\": %d, \"variants\": [", g_ncpu);
    bool first = true;
    for (int i = 0; i < g_ncpu; i++) {
        if (!g_cpus[i].implementer[0] && !g_cpus[i].part[0])
            continue;
        bool seen = false;
        for (int j = 0; j < i && !seen; j++)
            seen = !memcmp(&g_cpus[i], &g_cpus[j], sizeof g_cpus[i]);
        if (seen)
            continue;
        int count = 0;
        for (int j = i; j < g_ncpu; j++)
            count += !memcmp(&g_cpus[i], &g_cpus[j], sizeof g_cpus[i]);
        fputs(first ? "\n    " : ",\n    ", stdout);
        first = false;
        printf("{ \"count\": %d, \"implementer\": ", count);
        json_str(g_cpus[i].implementer);
        printf(", \"part\": ");
        json_str(g_cpus[i].part);
        printf(", \"variant\": ");
        json_str(g_cpus[i].variant);
        printf(", \"revision\": ");
        json_str(g_cpus[i].revision);
        printf(", \"model_name\": ");
        json_str(g_cpus[i].model);
        fputs(" }", stdout);
    }
    fputs(first ? "]" : "\n  ]", stdout);
    printf(", \"features_line\": ");
    json_str(g_features);
    fputs(" },\n", stdout);

    print_topology();

    fputs("  \"hwcap\": { ", stdout);
    for (int i = 0; i < N_HWCAP_WORDS; i++) {
        fputs(i ? ", " : "", stdout);
        json_str(k_auxv_name[i]);
        fputs(": ", stdout);
        if (g_hwcap_ok[i])
            json_hex(g_hwcap[i]);
        else
            fputs("null", stdout);
    }
    printf(", \"cpuid\": %s },\n", cpuid ? "true" : "false");

    fputs("  \"raw_id_regs\": [\n", stdout);
    int n_read = 0, n_sigill = 0, n_nocpuid = 0;
    for (size_t i = 0; i < N_ID_SLOTS; i++) {
        const struct id_slot *s = &k_slots[i];
        n_read += s->value[0] == '0';
        n_sigill += !strcmp(s->value, "sigill");
        n_nocpuid += !strcmp(s->value, "no_cpuid");
        fputs(i ? ",\n" : "", stdout);
        fputs("    { \"encoding\": ", stdout);
        json_str(s->enc);
        fputs(", \"name\": ", stdout);
        if (s->name)
            json_str(s->name);
        else
            fputs("null", stdout);
        fputs(", \"value\": ", stdout);
        json_str(s->value);
        fputs(" }", stdout);
    }
    printf("\n  ],\n  \"id_slot_summary\": { \"slots\": %u, \"readable\": %d, \"sigill\": %d, \"no_cpuid\": %d },\n",
           (unsigned)N_ID_SLOTS, n_read, n_sigill, n_nocpuid);
    fputs("  \"CTR_EL0\": ", stdout);
    json_hex(g_ctr);
    /* CTR_EL0：I-Cache 行大小在 [3:0]、D-Cache 行大小在 [27:23]，单位都是 4 字节 */
    printf(", \"icache_line_bytes\": %u, \"dcache_line_bytes\": %u\n}\n",
           4u * (unsigned)(g_ctr & 0xF), 4u * (unsigned)((g_ctr >> 23) & 0x1F));
}

static void print_text(void)
{
    printf("内核：%s %s %s；机型：%s\n", g_uts.sysname, g_uts.release, g_uts.machine, g_board[0] ? g_board : "（读不到）");
    for (int i = 0; i < N_HWCAP_WORDS; i++) {
        fputs(i ? "            " : "HWCAP：      ", stdout);
        if (g_hwcap_ok[i])
            printf("%s = 0x%016llx\n", k_auxv_name[i], (unsigned long long)g_hwcap[i]);
        else
            printf("%s = （auxv 里没有）\n", k_auxv_name[i]);
    }
    int n_read = 0;
    for (size_t i = 0; i < N_ID_SLOTS; i++)
        n_read += k_slots[i].value[0] == '0';
    printf("ID 寄存器槽位 %u 个，读到 %d 个：\n", (unsigned)N_ID_SLOTS, n_read);
    for (size_t i = 0; i < N_ID_SLOTS; i++)
        printf("  %-16s %-20s %s\n", k_slots[i].enc, k_slots[i].name ? k_slots[i].name : "（规范里没有定义）", k_slots[i].value);
    printf("核拓扑（来源 %s）：CPU %s，当前核 %d，允许运行在 %s\n", g_topo_source, g_present_text, g_current_cpu, g_affinity_text);
    for (int i = 0; i < g_ngroups; i++) {
        static bool cpus[MAX_CPUS];
        for (int c = 0; c < MAX_CPUS; c++)
            cpus[c] = g_group_of[c] == i;
        char text[4096];
        format_cpulist(cpus, text, sizeof text);
        printf("  CPU %-16s MIDR 0x%016llx  implementer %s part %s  %s\n", text, (unsigned long long)g_groups[i].midr,
               g_groups[i].desc.implementer, g_groups[i].desc.part, g_groups[i].desc.model);
    }
    printf("CTR_EL0 = 0x%016llx\n", (unsigned long long)g_ctr);
}

int main(int argc, char **argv)
{
    const char *machine_id = "unknown", *cpu_model = NULL, *emulator = NULL;
    bool text = false;
    for (int i = 1; i < argc; i++) {
        if (!strcmp(argv[i], "--machine-id") && i + 1 < argc)
            machine_id = argv[++i];
        else if (!strcmp(argv[i], "--cpu-model") && i + 1 < argc)
            cpu_model = argv[++i];
        else if (!strcmp(argv[i], "--emulator") && i + 1 < argc)
            emulator = argv[++i];
        else if (!strcmp(argv[i], "--text"))
            text = true;
        else {
            fprintf(stderr, "用法: %s [--machine-id <机器代号>] [--cpu-model <型号>] [--emulator <工具与版本>] [--text]\n", argv[0]);
            return 2;
        }
    }

    /* 先接管 SIGILL 再去读 ID 寄存器：读不到只是少一项证据，不能让探针崩溃 */
    struct sigaction sa = {0};
    sa.sa_handler = on_sigill;
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGILL, &sa, NULL) != 0) {
        perror("sigaction");
        return 1;
    }

    collect_cpuinfo();
    collect_hwcap();
    collect_id_slots(hwcap_bit_set(0, HWCAP_CPUID_BIT));
    /* MIDR_EL1 槽位（下标 0）读到了的话，留给“只知道当前核”的那一级降级用 */
    bool has_midr = k_slots[0].value[0] == '0';
    collect_topology(has_midr ? strtoull(k_slots[0].value, NULL, 16) : 0, has_midr);

    if (text)
        print_text();
    else
        print_json(machine_id, cpu_model, emulator);
    return 0;
}
