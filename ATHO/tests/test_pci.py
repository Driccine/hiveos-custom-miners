"""Compile the actual PCI selector against a fake OpenCL inventory, without a GPU."""
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

PATCH = Path(__file__).resolve().parents[1] / "pci.patch"

MOCK = r"""
#include <cassert>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

using cl_uint = unsigned;
using cl_device_info = cl_uint;
constexpr int CL_SUCCESS = 0, CL_INVALID_VALUE = -30, CL_DEVICE_NOT_FOUND = -1;
constexpr int CL_DEVICE_TYPE_GPU = 4, CL_DEVICE_VENDOR_ID = 0x1001, CL_DEVICE_EXTENSIONS = 0x1030;
struct Fake {
    unsigned bus;
    std::string ext = "cl_khr_pci_bus_info";
    unsigned device = 0, function = 0, domain = 0, vendor = 0x10de;
    bool old = false;
};
using cl_device_id = Fake*;
using cl_platform_id = std::vector<cl_device_id>*;

int clGetDeviceIDs(cl_platform_id p, int type, cl_uint n, cl_device_id* out, cl_uint* total) {
    assert(type == CL_DEVICE_TYPE_GPU);
    if (p->empty()) return CL_DEVICE_NOT_FOUND;
    *total = p->size();
    if (out) {
        assert(n == *total);
        for (size_t i = 0; i < p->size(); ++i) out[i] = p->at(i);
    }
    return CL_SUCCESS;
}

int clGetDeviceInfo(cl_device_id d, cl_device_info key, size_t n, void* dest, size_t* used) {
    auto copy = [&](const void* input, size_t size) {
        if (used) *used = size;
        if (dest) {
            assert(size <= n);
            std::memcpy(dest, input, size);
        }
        return CL_SUCCESS;
    };
    if (key == CL_DEVICE_VENDOR_ID) return copy(&d->vendor, sizeof(unsigned));
    if (key == CL_DEVICE_EXTENSIONS) return copy(d->ext.c_str(), d->ext.size() + 1);
    if (key == 0x410F) {
        const unsigned pci[4] = {d->domain, d->bus, d->device, d->function};
        return copy(pci, sizeof(pci));
    }
    if (key == 0x4008) return copy(&d->bus, sizeof(unsigned));
    if (key == 0x4009) {
        const unsigned slot = 8*d->device + d->function;
        return copy(&slot, sizeof(slot));
    }
    if (key == 0x400A && !d->old) return copy(&d->domain, sizeof(unsigned));
    return CL_INVALID_VALUE;
}
"""

TEST = r"""
int main() {
    Fake gpu[] = {{1},{2},{3},{4},{5},{6},{7}};
    Fake other{1};
    other.vendor = 0x1002;
    std::vector<cl_device_id> empty;
    std::vector<cl_device_id> first{&other,&gpu[6],&gpu[2]};
    std::vector<cl_device_id> second{&gpu[3],&gpu[4],&gpu[0],&gpu[1],&gpu[5]};
    cl_platform_id platform = nullptr;
    cl_device_id selected = nullptr;
    auto find = [&](std::string target) {
        selected = nullptr;
        return atho_pick_by_pci({&empty,&first,&second}, target, platform, selected);
    };
    for (unsigned i = 0; i < 7; ++i) {
        assert(find("00000000:0" + std::to_string(i+1) + ":00.0"));
        assert(selected == &gpu[i]);
        assert(platform == (i == 6 || i == 2 ? &first : &second));
    }
    assert(!find("") && !find("0000:01:00.0x") && !find("0000:08:00.0"));
    assert(!find("0000:01:00.1") && !find("0001:01:00.0"));
    first.push_back(&gpu[0]);
    assert(!find("0000:01:00.0"));
    first.pop_back();
    auto& d = gpu[0];
    d = Fake{0xab, "cl_nv_device_attribute_query", 0x1f, 3, 5};
    assert(find("0005:AB:1F.3") && selected == &d);
    assert(!find("0000:ab:1f.3"));
    d.old = true;
    assert(find("0000:ab:1f.3") && !find("0005:ab:1f.3"));
    d.ext = "extra cl_khr_pci_bus_info cl_nv_device_attribute_query";
    assert(find("0005:ab:1f.3") && !find("0000:ab:1f.3"));
    d.ext = "cl_nv_device_attribute_query_other";
    assert(!find("0000:ab:1f.3"));
}
"""


class PciSelection(unittest.TestCase):
    @unittest.skipUnless(shutil.which("g++"), "C++17 compiler required")
    def test_device_selection(self):
        diff = PATCH.read_text()
        self.assertIn('std::getenv("ATHO_GPU_PCI")', diff)
        self.assertIn("return atho_pick_by_pci(platforms, pci, out_platform, out_device);", diff)
        source = diff.split("+// BEGIN ATHO_PCI\n")[1].split("+// END ATHO_PCI")[0]
        body = "\n".join(line[1:] for line in source.splitlines() if line.startswith("+"))
        with tempfile.TemporaryDirectory() as work:
            exe = Path(work) / "selector"
            subprocess.run(["g++", "-std=c++17", "-Wall", "-Wextra", "-Werror",
                            "-x", "c++", "-", "-o", str(exe)], text=True,
                           input=MOCK + body + TEST, check=True, timeout=30)
            subprocess.run([str(exe)], check=True, timeout=10)
