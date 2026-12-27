"""testcase.py —— common/testcase.h 的 Python 对照：结构体格式、常量、沙箱种子的展开、内存哈希。

字段顺序与 testcase.h 一一对应。两边的字节数各自断言（TESTCASE_SIZE、TESTRESULT_SIZE）；
另外 `runner_el0 --selftest` 与 `python3 -I common/testcase.py` 会打印同样三个参考值，两边必须相同，
以此确认 C 与 Python 对 64KB 沙箱镜像的理解完全一致。

约定（与 testcase.h 相同）：
  - 小端；X0–X30 在 init_x / out_x 里按 0–30 存放，SP 单独一个字段；
  - 128 位向量寄存器拆成 [低 64 位, 高 64 位]；
  - mem_seed 用 SplitMix64 依次产生 8192 个 64 位字，按小端排成 64KB，就是沙箱的初始镜像；
  - out_mem_hash 是整个 64KB 沙箱逐字节的 FNV-1a 64。

结果文件（执行器 --out 写出的文件）= 1 个文件头 struct ResultHeader + N 条 TestResult；执行器第 1 版写的
没有文件头，iter_results 两种都认。改动过的沙箱字节不在 TestResult 里，在伴随的内存记录文件里
（mem_path；每条用例一个 MemDiffHead + 若干 MemChunk），由 mem_seed 重建初始镜像再加改动块就是执行后的沙箱。
"""
import struct

MAX_INSNS = 16
VERSION = 1
TESTCASE_MAGIC = b"TCA6"
TESTRESULT_MAGIC = b"TRA6"

SANDBOX_ADDR = 0x10000000        # 64KB 沙箱数据区
SANDBOX_SIZE = 0x10000
CODE_PAGE_ADDR = 0x20000000      # 4KB 可执行代码页（映射大小按系统页大小向上取整，见 runner_el0.c）
CODE_PAGE_SIZE = 0x1000
CODE_TEST_OFFSET = 8             # 测试指令在代码页里的偏移：前面是 2 条序言
BRK0 = 0xD4200000                # BRK #0
INIT_FPCR = 0x02000000           # 统一的初始 FPCR：DN=1、FZ=0、舍入到最近偶数（位域位置见 testcase.h）

MASK64 = (1 << 64) - 1
SPLITMIX_GOLDEN = 0x9E3779B97F4A7C15
FNV_OFFSET_BASIS = 0xCBF29CE484222325
FNV_PRIME = 0x100000001B3

# (字段名, struct 格式)。顺序与 testcase.h 完全一致，pad0 / pad1 是 C 里的显式填充。
TESTCASE_FIELDS = [
    ("magic", "4s"), ("version", "I"), ("flags", "I"), ("case_id", "I"), ("insn_count", "I"),
    ("sve_vl_bytes", "I"), ("init_fpcr", "I"), ("init_fpsr", "I"), ("init_nzcv", "I"), ("pad0", "I"),
    ("init_x", "31Q"), ("init_sp", "Q"), ("init_v", "64Q"), ("mem_seed", "Q"),
    ("code", "17I"), ("pad1", "I"),
]
TESTRESULT_FIELDS = [
    ("magic", "4s"), ("version", "I"), ("case_id", "I"), ("signo", "I"), ("si_code", "I"),
    ("pc_offset", "I"), ("fault_addr", "Q"),
    ("out_fpcr", "I"), ("out_fpsr", "I"), ("out_nzcv", "I"), ("pad0", "I"),
    ("out_x", "31Q"), ("out_sp", "Q"), ("out_v", "64Q"),
    ("out_mem_hash", "Q"), ("mem_changed_bytes", "I"), ("pad1", "I"),
]
TESTCASE_FMT = "<" + "".join(fmt for _, fmt in TESTCASE_FIELDS)
TESTRESULT_FMT = "<" + "".join(fmt for _, fmt in TESTRESULT_FIELDS)

# 与 testcase.h 的 TESTCASE_SIZE / TESTRESULT_SIZE 相同的数字；两边各自断言
TESTCASE_SIZE = 888
TESTRESULT_SIZE = 832
assert struct.calcsize(TESTCASE_FMT) == TESTCASE_SIZE, "Python 侧算出的 TestCase 大小与 testcase.h 不一致"
assert struct.calcsize(TESTRESULT_FMT) == TESTRESULT_SIZE, "Python 侧算出的 TestResult 大小与 testcase.h 不一致"

# ---- 结果文件头（testcase.h 的 struct ResultHeader）。
# 结果文件 = 1 个文件头 + N 条 TestResult；执行器第 1 版写的结果文件没有文件头，读取工具两种都认。
RESULTHEADER_MAGIC = b"TRH6"
RESULTHEADER_VERSION = 1
RESULTHEADER_SIZE = 128
MEMDIFF_HEAD_SIZE = 16             # struct MemDiffHead
MEMCHUNK_SIZE = 8                  # struct MemChunk
MEM_NONE, MEM_SPARSE, MEM_FULL = 0, 1, 2
MEM_MODE_NAMES = {MEM_NONE: "none", MEM_SPARSE: "sparse", MEM_FULL: "full"}
MEM_DIFF_TRUNCATED = 1             # MemDiffHead.flags：改动块超过上限，只存了一部分
RESULTHEADER_FIELDS = [
    ("magic", "4s"), ("version", "I"), ("header_size", "I"), ("record_size", "I"), ("case_count", "I"),
    ("mem_mode", "I"), ("flags", "I"), ("pad0", "I"),
    ("cases_fnv1a64", "Q"), ("started_unix", "Q"),
    ("machine_id", "32s"), ("kernel", "32s"), ("runner_version", "8s"),
    ("page_size", "I"), ("reserved", "4s"),
]
RESULTHEADER_FMT = "<" + "".join(fmt for _, fmt in RESULTHEADER_FIELDS)
assert struct.calcsize(RESULTHEADER_FMT) == RESULTHEADER_SIZE, "Python 侧算出的 ResultHeader 大小与 testcase.h 不一致"
assert struct.calcsize("<IIII") == MEMDIFF_HEAD_SIZE and struct.calcsize("<II") == MEMCHUNK_SIZE


def splitmix64_words(seed):
    """SplitMix64：以 seed 为内部状态，每调用一次产生一个 64 位字。与 runner_el0.c 的 sandbox_seed 逐步相同。"""
    state = seed & MASK64
    while True:
        state = (state + SPLITMIX_GOLDEN) & MASK64
        z = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
        z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
        yield z ^ (z >> 31)


def sandbox_image(seed):
    """沙箱的初始镜像：8192 个 64 位字按小端排成 64KB。"""
    words = splitmix64_words(seed)
    return b"".join(struct.pack("<Q", next(words)) for _ in range(SANDBOX_SIZE // 8))


def splitmix64_word(seed, index):
    """SplitMix64 产生的第 index 个字（从 0 数起）。状态每步加一个常数，所以能按下标直接算，不用从头推；
    结果与 splitmix64_words 逐步产生的相同（文件末尾的自检里有断言）。"""
    state = (seed + (index + 1) * SPLITMIX_GOLDEN) & MASK64
    z = ((state ^ (state >> 30)) * 0xBF58476D1CE4E5B9) & MASK64
    z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK64
    return z ^ (z >> 31)


def golden_bytes(seed, off, size):
    """沙箱初始镜像里 [off, off + size) 的字节：只算用得到的那几个字。"""
    w0 = off // 8
    words = b"".join(struct.pack("<Q", splitmix64_word(seed, k)) for k in range(w0, (off + size + 7) // 8))
    return words[off - w0 * 8:off - w0 * 8 + size]


def fnv1a64(data):
    """FNV-1a 64，逐字节。"""
    h = FNV_OFFSET_BASIS
    for b in data:
        h = ((h ^ b) * FNV_PRIME) & MASK64
    return h


def pack_testcase(case_id, code, init_x, init_sp, init_v, mem_seed, init_fpcr=INIT_FPCR, init_fpsr=0,
                  init_nzcv=0, insn_count=None, flags=0):
    """把一条用例打包成 TESTCASE_SIZE 字节。

    init_x：31 个整数（X0–X30）；init_v：32 个 [低 64 位, 高 64 位]；code：测试指令列表，最多 MAX_INSNS 条。
    末尾的 BRK #0 和其余空位由这里补齐。
    """
    if insn_count is None:
        insn_count = len(code)
    assert 1 <= insn_count <= MAX_INSNS and len(code) == insn_count
    full = list(code) + [BRK0] * (MAX_INSNS + 1 - len(code))
    flat_v = [part for reg in init_v for part in reg]
    assert len(init_x) == 31 and len(flat_v) == 64
    return struct.pack(TESTCASE_FMT, TESTCASE_MAGIC, VERSION, flags, case_id, insn_count, 0,
                       init_fpcr, init_fpsr, init_nzcv, 0,
                       *init_x, init_sp, *flat_v, mem_seed, *full, 0)


def _field_counts(fields):
    """每个字段在 struct.unpack 的返回值里占几个元素（"31Q" 占 31 个；"4s" 是一个 4 字节的 bytes，占 1 个）。"""
    import re
    counts = []
    for _, fmt in fields:
        m = re.fullmatch(r"(\d*)([a-zA-Z])", fmt)
        n = int(m.group(1)) if m and m.group(1) and m.group(2) != "s" else 1
        counts.append(n)
    return counts


def _to_dict(fields, values):
    """把 struct.unpack 的平铺返回值还原成 {字段名: 值}；占多个元素的字段收成列表。"""
    out, i = {}, 0
    for (name, _), n in zip(fields, _field_counts(fields)):
        out[name] = values[i] if n == 1 else list(values[i:i + n])
        i += n
    return out


def unpack_testcase(buf):
    out = _to_dict(TESTCASE_FIELDS, struct.unpack(TESTCASE_FMT, buf))
    out["init_v"] = [out["init_v"][2 * i:2 * i + 2] for i in range(32)]
    return out


def unpack_result(buf):
    out = _to_dict(TESTRESULT_FIELDS, struct.unpack(TESTRESULT_FMT, buf))
    out["out_v"] = [out["out_v"][2 * i:2 * i + 2] for i in range(32)]
    return out


def _iter_records(data, size, unpack, what):
    """把一段字节按固定大小逐条解出来；长度不是记录大小的整数倍，或 magic 不对，直接报错。"""
    if len(data) % size:
        raise ValueError("%s 的长度 %d 不是 %d 的整数倍" % (what, len(data), size))
    for i in range(0, len(data), size):
        rec = unpack(data[i:i + size])
        if rec["magic"] not in (TESTCASE_MAGIC, TESTRESULT_MAGIC):
            raise ValueError("%s 第 %d 条记录的 magic 不对：%r" % (what, i // size, rec["magic"]))
        yield rec


def iter_records(path, size, unpack, what):
    with open(path, "rb") as f:
        data = f.read()
    return _iter_records(data, size, unpack, what)


def iter_testcases(path):
    for rec in iter_records(path, TESTCASE_SIZE, unpack_testcase, path):
        if rec["magic"] != TESTCASE_MAGIC:
            raise ValueError("%s 里混入了非 TestCase 记录" % path)
        yield rec


def _cstr(b):
    return b.split(b"\0", 1)[0].decode("utf-8", "replace")


def unpack_result_header(buf):
    out = _to_dict(RESULTHEADER_FIELDS, struct.unpack(RESULTHEADER_FMT, buf))
    for k in ("machine_id", "kernel", "runner_version"):
        out[k] = _cstr(out[k])
    del out["reserved"]
    return out


def load_result_file(path):
    """读一个结果文件，返回 (文件头, 记录部分的字节)。没有文件头的旧文件，文件头是 None。"""
    with open(path, "rb") as f:
        data = f.read()
    if data[:4] != RESULTHEADER_MAGIC:
        return None, data
    if len(data) < RESULTHEADER_SIZE:
        raise ValueError("%s 太短，装不下一个结果文件头" % path)
    h = unpack_result_header(data[:RESULTHEADER_SIZE])
    if h["version"] != RESULTHEADER_VERSION or h["header_size"] != RESULTHEADER_SIZE:
        raise ValueError("%s 的结果文件头版本或长度不对：版本 %d，长度 %d" % (path, h["version"], h["header_size"]))
    return h, data[RESULTHEADER_SIZE:]


def iter_results(path):
    """逐条读结果文件；有文件头（执行器第 2 版起）时自动跳过，旧文件照样能读。"""
    _, data = load_result_file(path)
    for rec in _iter_records(data, TESTRESULT_SIZE, unpack_result, path):
        if rec["magic"] != TESTRESULT_MAGIC:
            raise ValueError("%s 里混入了非 TestResult 记录" % path)
        yield rec


# ---- 内存记录（执行器 --mem sparse / full 时写在结果文件旁边的伴随文件）
def mem_path(out_path):
    """结果文件对应的内存记录文件：<out> 去掉末尾的 .bin，加 _mem.bin（与 runner_el0.c 的 sidecar_path 相同）。"""
    base = out_path[:-4] if out_path.endswith(".bin") else out_path
    return base + "_mem.bin"


def full_path(out_path):
    """--mem full 时每条用例执行后的完整沙箱：<out> 去掉末尾的 .bin，加 _full.bin。"""
    base = out_path[:-4] if out_path.endswith(".bin") else out_path
    return base + "_full.bin"


def iter_memdiffs(path):
    """逐条读内存记录文件，每条是 {"case_id", "chunks": [(偏移, 字节), ...], "payload_bytes", "flags"}。
    记录之间没有分隔，长度对不上就直接报错，不能带着错位继续读。"""
    with open(path, "rb") as f:
        data = f.read()
    pos, idx = 0, 0
    while pos < len(data):
        what = "%s 第 %d 条内存记录" % (path, idx)
        if pos + MEMDIFF_HEAD_SIZE > len(data):
            raise ValueError("%s 的记录头不完整" % what)
        case_id, n_chunks, payload, flags = struct.unpack_from("<IIII", data, pos)
        pos += MEMDIFF_HEAD_SIZE
        chunks, got = [], 0
        for _ in range(n_chunks):
            if pos + MEMCHUNK_SIZE > len(data):
                raise ValueError("%s 的第 %d 块不完整" % (what, len(chunks)))
            off, length = struct.unpack_from("<II", data, pos)
            pos += MEMCHUNK_SIZE
            if pos + length > len(data):
                raise ValueError("%s 的第 %d 块（偏移 %d，长 %d）的数据不完整" % (what, len(chunks), off, length))
            chunks.append((off, data[pos:pos + length]))
            pos += length
            got += length
        if got != payload:
            raise ValueError("%s 的记录头记了 %d 字节，各块加起来是 %d 字节" % (what, payload, got))
        yield {"case_id": case_id, "chunks": chunks, "payload_bytes": payload, "flags": flags}
        idx += 1


def memdiffs_by_case(path):
    """内存记录文件里全部记录，按 case_id 索引；case_id 重复直接报错。"""
    out = {}
    for m in iter_memdiffs(path):
        if m["case_id"] in out:
            raise ValueError("%s 里 case_id %d 出现了两次" % (path, m["case_id"]))
        out[m["case_id"]] = m
    return out


def memdiff_bytes(chunks):
    """把改动块摊开成 {偏移: 字节}，逐字节比较用。"""
    out = {}
    for off, data in chunks:
        for i, b in enumerate(data):
            out[off + i] = b
    return out


def memdiff_changed(seed, chunks):
    """内存记录的改动块里，真正与初始镜像不同的字节数（并块时带进来的没改的字节不算）。
    没被截断的记录，这个数应当等于 TestResult.mem_changed_bytes。"""
    return sum(a != b for off, data in chunks for a, b in zip(data, golden_bytes(seed, off, len(data))))


def replay_image(seed, chunks):
    """回放：由 mem_seed 重建初始镜像，加上改动块，得到执行后的沙箱。"""
    image = bytearray(sandbox_image(seed))
    for off, data in chunks:
        if off + len(data) > SANDBOX_SIZE:
            raise ValueError("改动块（偏移 %d，长 %d）超出了沙箱" % (off, len(data)))
        image[off:off + len(data)] = data
    return bytes(image)


def iter_full_images(path):
    """--mem full 写的完整沙箱镜像，按用例顺序逐条读出（每条 SANDBOX_SIZE 字节）。"""
    with open(path, "rb") as f:
        data = f.read()
    if len(data) % SANDBOX_SIZE:
        raise ValueError("%s 的长度 %d 不是 %d 的整数倍" % (path, len(data), SANDBOX_SIZE))
    for i in range(0, len(data), SANDBOX_SIZE):
        yield data[i:i + SANDBOX_SIZE]


if __name__ == "__main__":
    # 自检：结构体大小、FNV-1a 的公开测试向量、SplitMix64 的参考值，
    # 并打印三个参考值，它们必须与 `runner_el0 --selftest` 打印的完全相同。
    assert fnv1a64(b"") == 0xCBF29CE484222325
    assert fnv1a64(b"a") == 0xAF63DC4C8601EC8C
    assert fnv1a64(b"foobar") == 0x85944171F73967E8
    assert struct.calcsize(RESULTHEADER_FMT) == RESULTHEADER_SIZE
    # 内存记录的回放：初始镜像 + 改动块之后，改动处的字节就是块里的字节，其余不变
    image = replay_image(0x0123456789ABCDEF, [(0x8000, b"\x11\x22\x33\x44"), (0xFFFC, b"\xff" * 4)])
    base = sandbox_image(0x0123456789ABCDEF)
    assert image[0x8000:0x8004] == b"\x11\x22\x33\x44" and image[0xFFFC:] == b"\xff" * 4
    assert image[:0x8000] == base[:0x8000] and image[0x8004:0xFFFC] == base[0x8004:0xFFFC]
    reference_seed = 0x0123456789ABCDEF
    words = splitmix64_words(reference_seed)
    first_two = [next(words) for _ in range(2)]
    # 按下标直接算的 SplitMix64 与逐步推出来的相同；golden_bytes 与整块镜像的对应段相同
    stream = splitmix64_words(reference_seed)
    assert all(splitmix64_word(reference_seed, i) == next(stream) for i in range(64))
    tail = splitmix64_words(reference_seed)
    last = [next(tail) for _ in range(8192)][-1]
    assert splitmix64_word(reference_seed, 8191) == last
    image = sandbox_image(reference_seed)
    assert golden_bytes(reference_seed, 0x8003, 19) == image[0x8003:0x8016]
    # 并块带进来的没改的字节不算改动
    seed, base = 0xABCDEF, sandbox_image(0xABCDEF)
    chunk = bytes([base[0x8001] ^ 0xFF, base[0x8002], base[0x8003]])
    assert memdiff_changed(seed, [(0x8001, chunk)]) == 1
    print("selftest ok: TestCase %d 字节，TestResult %d 字节，ResultHeader %d 字节" % (TESTCASE_SIZE, TESTRESULT_SIZE, RESULTHEADER_SIZE))
    print("SplitMix64(seed=0x%016X) 前两个字: 0x%016X 0x%016X" % (reference_seed, first_two[0], first_two[1]))
    print("FNV-1a 64 of 64KB image(seed=0x%016X): 0x%016X" % (reference_seed, fnv1a64(sandbox_image(reference_seed))))
