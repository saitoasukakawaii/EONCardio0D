"""Enforce an exact impact-review allowlist, not a blanket archive bypass."""
import json
from check_registry import REGISTRY, check, git_hash

r=json.loads(REGISTRY.read_text(encoding="utf-8"))
report=check(r)
print(json.dumps(report,indent=2,ensure_ascii=False))
expected={
    "src/main.cpp":"4b2739107a507058881c9b2050fb5a8732a633e7",
    "CMakeLists.txt":"7e15451604bf7dcb6856e9e218f7dc469dae2100",
    "Makefile":"14dacd463bd8c424afaf4390dce7d634a1a2a8ff",
}
actual={p for paths in report["changed"].values() for p in paths}
if actual!=set(expected) or any(git_hash(p)!=v for p,v in expected.items()):
    raise SystemExit("Unexpected dependency change; impact review required")
print("Expected reporting/build changes only. Historical paper thresholds and core kernels unchanged.")
