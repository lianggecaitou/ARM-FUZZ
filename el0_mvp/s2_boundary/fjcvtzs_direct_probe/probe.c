#define _GNU_SOURCE
#include <stdio.h>
#include <stdint.h>
#include <signal.h>
#include <setjmp.h>
#include <string.h>

/*
 * Direct FEAT_JSCVT probe, 2026-12-25.
 *
 * Executes the single instruction encoding for "fjcvtzs w0, d0"
 * (0x1e7e0000) with d0 = +2^-1034 (a positive subnormal double)
 * and FPCR = 0x03000000 (FZ=1, DN=1, RN).  A SIGILL means the
 * implementation either does not implement FEAT_JSCVT or traps it
 * at EL0; otherwise the instruction executed and x0/NZCV are printed.
 *
 * The probe is independent of the project's feature filter and
 * runner; it does not use the sidecar or whitelist.
 */

static sigjmp_buf jb;
static volatile sig_atomic_t caught_sig;
static volatile sig_atomic_t caught_code;

static void on_sigill(int sig, siginfo_t *si, void *ctx)
{
    (void)ctx;
    caught_sig = sig;
    caught_code = si ? si->si_code : -1;
    siglongjmp(jb, 1);
}

int main(void)
{
    struct sigaction sa;
    uint64_t in = 0x0000000100000000ULL; /* +2^-1034, positive subnormal */
    uint64_t fpcr = 0x03000000ULL;       /* FZ=1, DN=1, RN */
    uint64_t out = 0, nzcv = 0, old_fpcr = 0;

    memset(&sa, 0, sizeof(sa));
    sa.sa_sigaction = on_sigill;
    sa.sa_flags = SA_SIGINFO;
    sigemptyset(&sa.sa_mask);
    if (sigaction(SIGILL, &sa, NULL) != 0)
        return 2;

    __asm__ volatile("mrs %0, fpcr" : "=r"(old_fpcr));
    __asm__ volatile("msr fpcr, %0" :: "r"(fpcr));

    if (sigsetjmp(jb, 1) == 0) {
        __asm__ volatile(
            "fmov d0, %[in]\n\t"
            ".inst 0x1e7e0000\n\t"      /* fjcvtzs w0, d0 */
            "str x0, %[out]\n\t"
            "mrs x1, nzcv\n\t"
            "str x1, %[nzcv]\n\t"
            : [out] "=m"(out), [nzcv] "=m"(nzcv)
            : [in] "r"(in)
            : "x0", "x1", "d0");
        __asm__ volatile("msr fpcr, %0" :: "r"(old_fpcr));
        printf("EXECUTED x0=0x%016lx nzcv=0x%016lx\n",
               (unsigned long)out, (unsigned long)nzcv);
        return 0;
    }

    __asm__ volatile("msr fpcr, %0" :: "r"(old_fpcr));
    printf("SIGILL sig=%d si_code=%d\n", (int)caught_sig, (int)caught_code);
    return 1;
}
