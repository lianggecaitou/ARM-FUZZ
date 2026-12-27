/*
 * trampoline.S —— 汇编跳板：无损灌入寄存器并起跳到代码页。
 *
 * void trampoline_enter(const uint64_t *init_x, const uint32_t *ctrl, const uint64_t *init_v,
 *                       uint64_t sp, uint64_t *host, const void *entry)
 *   x0 = init_x   X0–X30 的初始值，31 个 64 位字
 *   x1 = ctrl     init_fpcr / init_fpsr / init_nzcv，三个 32 位字相邻（testcase.h 里有静态断言）
 *   x2 = init_v   V0–V31 的初始值，每个 16 字节
 *   x3 = sp       执行测试指令时的 SP
 *   x4 = host     用来存放执行器自身 FPCR / FPSR / NZCV 的 3 个 64 位字
 *   x5 = entry    代码页的入口（序言）地址
 *
 * X16、X30 是跳板占用的两个临时寄存器。跳板自己不恢复它们，而是跳到代码页，由代码页开头的
 * 2 条 PC 相对加载从页尾的字面量池把它们还原成用例给定的值。所以执行到测试指令时，
 * X0–X30、SP、V0–V31、FPCR/FPSR/NZCV 全部等于用例的初始值。
 *
 * 本函数不返回：测试指令末尾的 BRK #0 触发 SIGTRAP，信号处理函数里 siglongjmp 回到主循环。
 */
    .text
    .balign 4
    .globl trampoline_enter
    .type trampoline_enter, %function
trampoline_enter:
    /* 0. 保存执行器自身的标志与浮点控制状态，用例结束后由 restore_host_state 还原 */
    mrs x17, nzcv
    str x17, [x4, #16]
    mrs x17, fpsr
    str x17, [x4, #8]
    mrs x17, fpcr
    str x17, [x4]

    /* 起跳地址先放进 X30，最后用 ret 跳过去。X30 的测试初始值由代码页的序言从字面量池还原 */
    mov x30, x5

    /* 1. 控制寄存器 FPCR、FPSR、NZCV。X17 只作过渡 */
    ldr w17, [x1]
    msr fpcr, x17
    ldr w17, [x1, #4]
    msr fpsr, x17
    ldr w17, [x1, #8]
    msr nzcv, x17                 /* msr nzcv 只影响 N Z C V 四位 */

    /* 2. SP。这一条之后跳板不能再访问栈：没有压栈，也没有函数调用 */
    mov sp, x3

    /* 3. V0–V31：X16 作游标，每读 16 字节后自增 16 */
    mov x16, x2
    ldr q0,  [x16], #16
    ldr q1,  [x16], #16
    ldr q2,  [x16], #16
    ldr q3,  [x16], #16
    ldr q4,  [x16], #16
    ldr q5,  [x16], #16
    ldr q6,  [x16], #16
    ldr q7,  [x16], #16
    ldr q8,  [x16], #16
    ldr q9,  [x16], #16
    ldr q10, [x16], #16
    ldr q11, [x16], #16
    ldr q12, [x16], #16
    ldr q13, [x16], #16
    ldr q14, [x16], #16
    ldr q15, [x16], #16
    ldr q16, [x16], #16
    ldr q17, [x16], #16
    ldr q18, [x16], #16
    ldr q19, [x16], #16
    ldr q20, [x16], #16
    ldr q21, [x16], #16
    ldr q22, [x16], #16
    ldr q23, [x16], #16
    ldr q24, [x16], #16
    ldr q25, [x16], #16
    ldr q26, [x16], #16
    ldr q27, [x16], #16
    ldr q28, [x16], #16
    ldr q29, [x16], #16
    ldr q30, [x16], #16
    ldr q31, [x16], #16

    /* 4. X0–X30，X16 和 X30 除外（见上）。X16 改作 X 数组的基址，用固定偏移读 */
    mov x16, x0
    ldr x0,  [x16]
    ldr x1,  [x16, #8]
    ldr x2,  [x16, #16]
    ldr x3,  [x16, #24]
    ldr x4,  [x16, #32]
    ldr x5,  [x16, #40]
    ldr x6,  [x16, #48]
    ldr x7,  [x16, #56]
    ldr x8,  [x16, #64]
    ldr x9,  [x16, #72]
    ldr x10, [x16, #80]
    ldr x11, [x16, #88]
    ldr x12, [x16, #96]
    ldr x13, [x16, #104]
    ldr x14, [x16, #112]
    ldr x15, [x16, #120]
    ldr x17, [x16, #136]
    ldr x18, [x16, #144]
    ldr x19, [x16, #152]
    ldr x20, [x16, #160]
    ldr x21, [x16, #168]
    ldr x22, [x16, #176]
    ldr x23, [x16, #184]
    ldr x24, [x16, #192]
    ldr x25, [x16, #200]
    ldr x26, [x16, #208]
    ldr x27, [x16, #216]
    ldr x28, [x16, #224]
    ldr x29, [x16, #232]

    /* 5. 起跳到代码页的序言：序言还原 X16、X30，然后执行测试指令 */
    ret x30
    .size trampoline_enter, . - trampoline_enter

    .balign 4
    .globl restore_host_state
    .type restore_host_state, %function
/* void restore_host_state(const uint64_t *host)
 * 用例结束后，把执行器自己的 FPCR / FPSR / NZCV 恢复成跳板进来时保存的值。 */
restore_host_state:
    ldr x1, [x0]
    msr fpcr, x1
    ldr x1, [x0, #8]
    msr fpsr, x1
    ldr x1, [x0, #16]
    msr nzcv, x1
    ret
    .size restore_host_state, . - restore_host_state

    .section .note.GNU-stack,"",%progbits
