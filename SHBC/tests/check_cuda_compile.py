#!/usr/bin/env python3
"""Compile the unchanged official CUDA kernels offline and verify the CPU vector.

Uses NVRTC from the private pinned runtime. This needs no NVIDIA device and
proves compilation/reference integrity, not actual GPU execution or pool shares.
Run with the private runtime Python after bootstrap.py ensure.
"""
import argparse
import ctypes
import importlib.util
import pathlib
import sysconfig

ROOT = pathlib.Path(__file__).resolve().parents[1]
REFERENCE_HASH = "199e7168f69ba1d0c40ae84f0050e064256493eff9425fce4f8931ab786947dd"


def load_reference():
    spec = importlib.util.spec_from_file_location("shbc_reference", str(ROOT / "hiveos/miner/shbeebhash.py"))
    reference = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(reference)
    actual = reference.pow_hash_hex(bytes(range(80)))
    if actual != REFERENCE_HASH:
        raise RuntimeError("Official CPU ShbeebHash vector mismatch: " + actual)
    seed = reference.sha256d(b"shbeeb")
    if list(reference.expand(seed, 1000)) != reference.expand_list(seed, 1000):
        raise RuntimeError("NumPy expansion differs from the plain-Python reference")
    print("CPU ShbeebHash reference vector: PASS (00..4f)", flush=True)


def compile_all(nvrtc_path, architectures):
    lib = ctypes.CDLL(str(nvrtc_path))
    cprogram = ctypes.c_void_p
    signatures = {
        "nvrtcVersion": [ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ctypes.c_int)],
        "nvrtcGetErrorString": [ctypes.c_int],
        "nvrtcCreateProgram": [ctypes.POINTER(cprogram), ctypes.c_char_p, ctypes.c_char_p,
                               ctypes.c_int, ctypes.POINTER(ctypes.c_char_p), ctypes.POINTER(ctypes.c_char_p)],
        "nvrtcCompileProgram": [cprogram, ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)],
        "nvrtcGetProgramLogSize": [cprogram, ctypes.POINTER(ctypes.c_size_t)],
        "nvrtcGetProgramLog": [cprogram, ctypes.c_char_p],
        "nvrtcGetPTXSize": [cprogram, ctypes.POINTER(ctypes.c_size_t)],
        "nvrtcGetPTX": [cprogram, ctypes.c_char_p],
        "nvrtcGetCUBINSize": [cprogram, ctypes.POINTER(ctypes.c_size_t)],
        "nvrtcGetCUBIN": [cprogram, ctypes.c_char_p],
        "nvrtcDestroyProgram": [ctypes.POINTER(cprogram)],
    }
    for name, argtypes in signatures.items():
        fn = getattr(lib, name)
        fn.argtypes = argtypes
        fn.restype = ctypes.c_int
    lib.nvrtcGetErrorString.restype = ctypes.c_char_p

    def check(code, name):
        if code:
            raise RuntimeError(name + ": " + lib.nvrtcGetErrorString(code).decode("utf-8", "replace"))

    major, minor = ctypes.c_int(), ctypes.c_int()
    check(lib.nvrtcVersion(ctypes.byref(major), ctypes.byref(minor)), "nvrtcVersion")
    if (major.value, minor.value) != (12, 8):
        raise RuntimeError("Expected pinned NVRTC12.8, got {}.{}".format(major.value, minor.value))
    source = (ROOT / "hiveos/miner/shbeebhash.cl").read_bytes()
    for architecture in architectures:
        # CuPy13.6 defaults to native CUBIN for these devices. Also validate PTX
        # because CUPY_COMPILE_WITH_PTX can select that documented fallback.
        for target, output in (("compute_", "PTX"), ("sm_", "CUBIN")):
            program = cprogram()
            check(lib.nvrtcCreateProgram(ctypes.byref(program), source, b"shbeebhash.cl", 0, None, None), "create")
            try:
                option = "--gpu-architecture=" + target + architecture
                options = (ctypes.c_char_p * 2)(b"--std=c++14", option.encode("ascii"))
                result = lib.nvrtcCompileProgram(program, len(options), options)
                logsize = ctypes.c_size_t()
                check(lib.nvrtcGetProgramLogSize(program, ctypes.byref(logsize)), "log-size")
                log = ctypes.create_string_buffer(max(logsize.value, 1))
                check(lib.nvrtcGetProgramLog(program, log), "log")
                if result:
                    raise RuntimeError(target + architecture + ": " + log.value.decode("utf-8", "replace"))
                size = ctypes.c_size_t()
                check(getattr(lib, "nvrtcGet" + output + "Size")(program, ctypes.byref(size)), output + "-size")
                binary = ctypes.create_string_buffer(size.value)
                check(getattr(lib, "nvrtcGet" + output)(program, binary), output)
                if size.value < 1000:
                    raise RuntimeError("Missing compiler output for " + target + architecture)
                if output == "PTX" and (".target sm_" + architecture).encode("ascii") not in binary.raw:
                    raise RuntimeError("PTX missing expected target sm_" + architecture)
                if output == "CUBIN" and not binary.raw.startswith(b"\x7fELF"):
                    raise RuntimeError("CUBIN output is not an ELF image")
                print("NVRTC12.8 {}{}: PASS ({} bytes {}; no GPU execution)".format(target, architecture, size.value, output), flush=True)
            finally:
                check(lib.nvrtcDestroyProgram(ctypes.byref(program)), "destroy")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    default = pathlib.Path(sysconfig.get_paths()["purelib"]) / "nvidia/cuda_nvrtc/lib/libnvrtc.so.12"
    parser.add_argument("--nvrtc", type=pathlib.Path, default=default)
    parser.add_argument("--architectures", nargs="+", default=["75", "86", "89", "120"])
    args = parser.parse_args()
    load_reference()
    compile_all(args.nvrtc, args.architectures)


if __name__ == "__main__":
    main()
