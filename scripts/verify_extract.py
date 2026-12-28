#!/usr/bin/env python3
"""把 7z l -slt 的列表和磁盘上的解压结果逐条比对（目录存在、文件类型 + 大小一致）。

用法: python verify_extract.py <listing.slt.txt> <解压基目录> [--report report.json] [--label LABEL]

验收口径：清单必须有至少一个文件条目；缺目录/文件计入 missing，类型或大小不符、
条目没有大小计入 mismatch。只有 exit=0、missing=0、mismatch=0 且 files>0 才 passed。
报告只描述清单验收，不替代 7z x 的解压退出码记录。
"""
import argparse
import json
import os
import sys


def parse_manifest(txt):
    """只解析 7z l -slt 的条目区（技术头后的全横线分隔行之后）。"""
    entries = []
    cur = None
    started = False
    for raw in txt.splitlines():
        line = raw.rstrip("\r")
        if not started:
            s = line.strip()
            if len(s) >= 3 and set(s) == {"-"}:
                started = True
            continue
        if line.startswith("Path = "):
            if cur is not None:
                entries.append(cur)
            cur = {"path": line[7:], "size": None, "size_seen": False, "dir": False}
        elif cur is not None and line.startswith("Size = "):
            cur["size_seen"] = True
            try:
                cur["size"] = int(line[7:].strip())
            except ValueError:
                cur["size"] = None
        elif cur is not None and line.startswith("Attributes = "):
            val = line.split("=", 1)[1].strip()
            if val.upper().startswith("D"):
                cur["dir"] = True
        elif cur is not None and line.startswith("Folder = "):
            if line.split("=", 1)[1].strip() == "+":
                cur["dir"] = True
    if cur is not None:
        entries.append(cur)
    return entries


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

    ap = argparse.ArgumentParser(description="Verify 7z -slt manifest against extracted files")
    ap.add_argument("listing")
    ap.add_argument("base")
    ap.add_argument("--report", default=None, help="write machine-checkable JSON report")
    ap.add_argument("--label", default=None, help="unique archive label used by the cleanup gate")
    args = ap.parse_args()

    base_abs = os.path.abspath(args.base)
    label = args.label or os.path.basename(args.listing)
    entries = []
    differences = []
    missing = 0
    mismatch = 0
    listing_ok = True
    try:
        with open(args.listing, encoding="utf-8-sig", errors="replace") as fh:
            txt = fh.read()
        entries = parse_manifest(txt)
    except OSError as exc:
        listing_ok = False
        differences.append({"kind": "manifest-unreadable", "detail": str(exc)})
        print("CANNOT READ MANIFEST:", exc)

    files = [e for e in entries if not e["dir"]]
    if listing_ok:
        for e in entries:
            p = os.path.join(base_abs, e["path"])
            if e["dir"]:
                if not os.path.isdir(p):
                    missing += 1
                    differences.append({"kind": "missing-dir", "path": e["path"]})
                    print("MISSING DIR:", e["path"])
                continue
            if not os.path.exists(p):
                missing += 1
                differences.append({"kind": "missing", "path": e["path"]})
                print("MISSING:", e["path"])
                continue
            if not os.path.isfile(p):
                mismatch += 1
                differences.append({"kind": "not-a-file", "path": e["path"]})
                print("NOT A FILE:", e["path"])
                continue
            if not e["size_seen"] or e["size"] is None:
                mismatch += 1
                differences.append({"kind": "manifest-size-missing", "path": e["path"]})
                print("NO SIZE IN MANIFEST:", e["path"])
                continue
            try:
                got = os.path.getsize(p)
            except OSError as exc:
                mismatch += 1
                differences.append({"kind": "unreadable", "path": e["path"], "detail": str(exc)})
                print("CANNOT STAT:", e["path"], exc)
                continue
            if got != e["size"]:
                mismatch += 1
                differences.append({"kind": "size-mismatch", "path": e["path"], "actual": got, "expected": e["size"]})
                print("SIZE MISMATCH:", e["path"], got, e["size"])

    if not listing_ok:
        exit_code = 2
        print("VERIFY ERROR: manifest unreadable; fail closed")
    elif not files:
        exit_code = 1
        print("EMPTY MANIFEST: no file entries; fail closed")
    else:
        exit_code = 0 if missing == 0 and mismatch == 0 else 1

    passed = exit_code == 0
    report = {
        "label": label,
        "listing": os.path.abspath(args.listing),
        "base": base_abs,
        "exit": exit_code,
        "passed": passed,
        "entries": len(entries),
        "files": len(files),
        "dirs": len(entries) - len(files),
        "missing": missing,
        "mismatch": mismatch,
        "differences": differences,
    }
    if args.report:
        try:
            parent = os.path.dirname(os.path.abspath(args.report))
            os.makedirs(parent, exist_ok=True)
            with open(args.report, "w", encoding="utf-8") as fh:
                json.dump(report, fh, ensure_ascii=False, indent=2)
        except OSError as exc:
            print("CANNOT WRITE REPORT:", exc)
            return 2

    print(f"entries={len(entries)} files={len(files)} missing={missing} mismatch={mismatch}")
    return exit_code


if __name__ == "__main__":
    sys.exit(main())
