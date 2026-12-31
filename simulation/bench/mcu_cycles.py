"""
SIMULATION. Processor time of the firmware's kernels on a Cortex-M4F at 64 MHz.

The kernels are compiled with the Arm GCC that builds the firmware, then executed one
instruction at a time in the Unicorn emulator. Every executed instruction is charged the
cycles listed in the Cortex-M4 Technical Reference Manual (Arm DDI 0439, tables 3-1 and 7-1).

Result: a range, not a measurement. The low end assumes back-to-back loads pipeline and a
one-cycle branch refill. The high end charges every load two cycles and every taken branch
three refill cycles. Neither includes flash cache misses, DMA stalls or interrupts, so a real
board can be slower. A cycle-counter reading on the node is still needed.

Needs: pip install unicorn capstone pyelftools, the PlatformIO toolchain and the CMSIS sources
(scripts/fetch_cmsis_dsp.sh).   Run:  python -m simulation.bench.mcu_cycles
"""
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import numpy as np
from capstone import CS_ARCH_ARM, CS_MODE_MCLASS, CS_MODE_THUMB, Cs
from elftools.elf.elffile import ELFFile
from unicorn import UC_ARCH_ARM, UC_HOOK_CODE, UC_MODE_MCLASS, UC_MODE_THUMB, Uc
from unicorn.arm_const import (UC_ARM_REG_C1_C0_2, UC_ARM_REG_FPEXC, UC_ARM_REG_LR, UC_ARM_REG_SP, UC_CPU_ARM_CORTEX_M4)

ROOT = Path(__file__).resolve().parents[2]
DSP, CORE = ROOT / "build/cmsis/CMSIS-DSP", ROOT / "build/cmsis/CMSIS_5/CMSIS/Core/Include"
OUT = Path(__file__).with_name("results") / "mcu_cycles.json"
CLOCK = 64e6
FLASH, RAM, STOP = 0x26000, 0x20006000, 0x00F0_0000


def toolchain():
    home = Path(os.environ.get("PLATFORMIO_CORE_DIR", Path.home() / ".platformio"))
    exe = shutil.which("arm-none-eabi-g++") or shutil.which("arm-none-eabi-g++", path=str(home / "packages/toolchain-gccarmnoneeabi/bin"))
    if not exe:
        raise SystemExit("arm-none-eabi-g++ not found. Build the firmware once with PlatformIO.")
    return exe


def compile_elf(folder):
    gxx = toolchain()
    cpu = ["-mcpu=cortex-m4", "-mthumb", "-mfloat-abi=hard", "-mfpu=fpv4-sp-d16"]
    inc = [f"-I{p}" for p in (ROOT / "firmware/config", ROOT / "firmware/lib/bee_dsp", DSP / "Include", DSP / "PrivateInclude", CORE)]
    common = [*cpu, "-O2", "-ffunction-sections", "-fdata-sections", "-DARM_MATH_CM4", "-D__FPU_PRESENT=1", *inc]
    objects = []
    for name in ("arm_rfft_fast_f32", "arm_rfft_fast_init_f32", "arm_cfft_f32", "arm_cfft_init_f32", "arm_cfft_radix8_f32"):
        objects.append(DSP / f"Source/TransformFunctions/{name}.c")
    objects += [DSP / "Source/TransformFunctions/arm_bitreversal2.c", DSP / "Source/CommonTables/arm_common_tables.c",
                DSP / "Source/CommonTables/arm_const_structs.c"]
    gcc = str(Path(gxx).with_name(Path(gxx).name.replace("g++", "gcc")))
    subprocess.run([gcc, "-std=gnu11", *common, "-c", *map(str, objects)], cwd=folder, check=True)
    ld = Path(folder) / "m.ld"
    ld.write_text(f"""MEMORY {{ F (rx) : ORIGIN = {FLASH:#x}, LENGTH = 800K  R (rwx) : ORIGIN = {RAM:#x}, LENGTH = 200K }}
SECTIONS {{ .text : {{ *(.text*) *(.rodata*) *(.init_array*) }} > F  .ARM.exidx : {{ *(.ARM.exidx*) }} > F
 .data : {{ *(.data*) }} > R  .bss : {{ *(.bss*) *(COMMON) }} > R  end = .; }}""")
    elf = Path(folder) / "m.elf"
    subprocess.run([gxx, "-std=gnu++11", "-fno-exceptions", "-fno-rtti", "-fno-threadsafe-statics", *common, str(Path(__file__).with_name("mcu_kernels.cpp")),
                    *map(str, Path(folder).glob("*.o")), "-nostartfiles", "-Wl,--gc-sections", "--specs=nano.specs", "--specs=nosys.specs",
                    f"-T{ld}", "-Wl,-e,main", "-lm", "-o", str(elf)], check=True)
    version = subprocess.run([gxx, "-dumpversion"], capture_output=True, text=True).stdout.strip()
    return elf, version


def cost(ins, taken):
    """(low, high) cycles of one executed instruction."""
    m, ops = ins.mnemonic.split(".")[0], ins.op_str
    base = re.sub(r"(eq|ne|cs|cc|mi|pl|vs|vc|hi|ls|ge|lt|gt|le)$", "", m) if not m.startswith(("vmls", "mls", "vcle", "vcls", "bics", "lsls", "muls", "umull", "smull")) else m
    n = len(re.findall(r"\b(?:r\d+|s\d+|d\d+|lr|pc|sb|sl|fp|ip)\b", ops[ops.find("{"):])) if "{" in ops else 0
    if "{" in ops and "-" in ops:
        a, b = re.search(r"\{[a-z]+(\d+)-[a-z]+(\d+)\}|$", ops).groups() if re.search(r"\{[a-z]+(\d+)-[a-z]+(\d+)\}", ops) else (0, n - 1)
        n = int(b) - int(a) + 1
    words = n * (2 if re.search(r"\{d", ops) else 1)
    refill = (1, 3) if taken else (0, 0)
    if m.startswith(("vldm", "vstm", "vpush", "vpop", "ldm", "stm", "push", "pop")):
        return 1 + words + refill[0], 1 + words + refill[1]
    if m.startswith(("vdiv", "vsqrt")):
        return 14, 14
    if m.startswith(("vmla", "vmls", "vnmla", "vnmls", "vfma", "vfms", "vfnm")):
        return 3, 3
    if m.startswith(("vldr", "vstr")):
        d = 1 if ops.startswith("d") else 0
        return 1 + d, 2 + d
    if m.startswith(("ldrd", "strd")):
        return 2, 3
    if m.startswith(("ldr", "str")):
        return 1 + refill[0], 2 + refill[1]
    if m.startswith(("sdiv", "udiv")):
        return 2, 12
    if base in ("b", "bl", "bx", "blx", "cbz", "cbnz", "tbb", "tbh") or m[0] == "b" and taken:
        return 1 + refill[0], 1 + refill[1]
    return 1 + refill[0], 1 + refill[1]


class Board:
    def __init__(self, elf):
        self.uc = Uc(UC_ARCH_ARM, UC_MODE_THUMB | UC_MODE_MCLASS)
        self.uc.ctl_set_cpu_model(UC_CPU_ARM_CORTEX_M4)
        with open(elf, "rb") as f:
            e = ELFFile(f)
            self.sym = {s.name: s["st_value"] for s in e.get_section_by_name(".symtab").iter_symbols()}
            self.sizes = {s.name: s.data_size for s in e.iter_sections() if s.name in (".text", ".data", ".bss")}
            self.uc.mem_map(0, 0x200000)
            self.uc.mem_map(0x20000000, 0x40000)
            for seg in e.iter_segments():
                if seg["p_type"] == "PT_LOAD" and seg["p_filesz"]:
                    self.uc.mem_write(seg["p_vaddr"], seg.data())
        self.uc.mem_map(STOP & ~0xFFF, 0x1000)
        for reg, value in ((UC_ARM_REG_C1_C0_2, 0xF << 20), (UC_ARM_REG_FPEXC, 1 << 30)):
            try:
                self.uc.reg_write(reg, value)
            except Exception:
                pass
        self.cs = Cs(CS_ARCH_ARM, CS_MODE_THUMB | CS_MODE_MCLASS)
        self.cache = {}

    def call(self, name):
        trace = []
        hook = self.uc.hook_add(UC_HOOK_CODE, lambda uc, a, s, d: trace.append((a, s)))
        self.uc.reg_write(UC_ARM_REG_SP, 0x20040000)
        self.uc.reg_write(UC_ARM_REG_LR, STOP | 1)
        self.uc.emu_start(self.sym[name] | 1, STOP)
        self.uc.hook_del(hook)
        lo = hi = 0
        for k, (a, s) in enumerate(trace):
            if a not in self.cache:
                self.cache[a] = next(self.cs.disasm(bytes(self.uc.mem_read(a, s)), a))
            nxt = trace[k + 1][0] if k + 1 < len(trace) else -1
            c = cost(self.cache[a], nxt != a + s)
            lo, hi = lo + c[0], hi + c[1]
        return len(trace), lo, hi

    def write(self, name, x):
        self.uc.mem_write(self.sym[name], np.asarray(x, "<f4").tobytes())

    def read(self, name, n, dtype="<f4"):
        return np.frombuffer(bytes(self.uc.mem_read(self.sym[name], n * np.dtype(dtype).itemsize)), dtype)


def main():
    from paper_q1.features.f0_dsp import extract_f0_features
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        elf, version = compile_elf(tmp)
        b = Board(elf)
    t = np.arange(16384) / 16000
    audio = (0.3 * np.sin(2 * np.pi * 210 * t) + 0.1 * np.cos(2 * np.pi * 604 * t)).astype(np.float32)
    b.call("f_init")
    hops = []
    for k in range(0, len(audio), 1024):
        b.write("input", audio[k:k + 1024])
        hops.append(b.call("f_push_1024"))
    finish = b.call("f_finish")
    ref = extract_f0_features(audio)
    got = b.read("bytes", 8, "u1")
    if abs(got.astype(int) - ref["telemetry_bytes"].astype(int)).max() > 1:
        raise SystemExit(f"emulated bytes {got} differ from the reference {ref['telemetry_bytes']}")
    b.write("input", audio[:1024])
    fft = b.call("f_fft_512")
    steady = hops[-1]
    second = [round(h * 16000 / 1024) for h in steady[1:]]

    def row(name, n):
        return {"what": name, "instructions": n[0], "cycles": [n[1], n[2]], "ms_at_64_MHz": [round(c / CLOCK * 1e3, 4) for c in n[1:]]}
    res = {
        "provenance": "SIMULATION, instruction-level emulation with the Cortex-M4 cycle table", "hardware": "NOT_TESTED",
        "not_included": ["flash cache misses", "DMA and bus stalls", "interrupts", "microphone driver (not written)"],
        "compiler": f"arm-none-eabi-gcc {version} -O2", "clock_hz": CLOCK,
        "output_check": "the eight telemetry bytes match the Python reference within one code",
        "kernels": [row("512-point real FFT alone", fft), row("64 ms of audio: 31-tap FIR, decimation by 4, one windowed 512-point FFT, eight bands", steady),
                    row("final normalisation to eight bytes", finish), row("small network (exported weights)", b.call("f_mlp")),
                    row("brood alarm update", b.call("f_alarm"))],
        "processor_share_for_continuous_audio_percent": [round(100 * s / CLOCK, 2) for s in second],
        "static_bytes": {"code_and_tables": b.sizes[".text"], "ram": b.sizes.get(".bss", 0) + b.sizes.get(".data", 0)},
    }
    OUT.write_text(json.dumps(res, indent=1) + "\n", encoding="utf-8")
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
