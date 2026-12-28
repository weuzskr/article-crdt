"""Measure Windows process peaks for a reference replay at 32 replicas."""
import ctypes
import ctypes.wintypes as types
import json
import sys
from pathlib import Path

from config import Mode
from experiments.run_experiments import run_one
from experiments.scenarios import reference


class ProcessMemoryCounters(ctypes.Structure):
    _fields_ = [("cb", types.DWORD), ("PageFaultCount", types.DWORD)] + [
        (name, ctypes.c_size_t) for name in (
            "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage",
            "QuotaPagedPoolUsage", "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage",
            "PagefileUsage", "PeakPagefileUsage",
        )
    ]


def peak_memory():
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.GetCurrentProcess.restype = types.HANDLE
    query = ctypes.WinDLL("psapi", use_last_error=True).GetProcessMemoryInfo
    query.argtypes = [types.HANDLE, ctypes.POINTER(ProcessMemoryCounters), types.DWORD]
    query.restype = types.BOOL
    data = ProcessMemoryCounters()
    data.cb = ctypes.sizeof(data)
    if not query(kernel.GetCurrentProcess(), ctypes.byref(data), data.cb):
        raise ctypes.WinError(ctypes.get_last_error())
    return data.PeakWorkingSetSize, data.PeakPagefileUsage


def main():
    result = run_one(reference(32, quick=True), Mode.LWW, 0)
    working_set, commit = peak_memory()
    Path(sys.argv[1]).write_text(json.dumps({
        "result": result,
        "peak_working_set_bytes": working_set,
        "peak_commit_bytes": commit,
    }, indent=1))
    print("Working set:", working_set, "commit:", commit, flush=True)


if __name__ == "__main__":
    main()
