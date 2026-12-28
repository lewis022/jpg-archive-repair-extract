#!/usr/bin/env python3
"""把 7z l -slt 的列表和磁盘上的解压结果逐条比对（文件是否存在 + 大小一致）。

用法: python verify_extract.py <listing.slt.txt> <解压基目录>
"""
import sys, os


def main():
    if len(sys.argv) != 3:
        print(__doc__); sys.exit(2)
    lst, base = sys.argv[1], sys.argv[2]
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    txt = open(lst, encoding="utf-8-sig", errors="replace").read()
    entries = []; cur = None
    for line in txt.splitlines():
        line = line.rstrip("\r")
        if line.startswith("Path = "):
            p = line[7:]
            if ":\\" in p[:4] or p.startswith("/"):
                continue  # archive itself
            if cur:
                entries.append(cur)
            cur = {"path": p, "size": None, "dir": False}
        elif cur is not None and line.startswith("Size = "):
            try:
                cur["size"] = int(line[7:].strip())
            except ValueError:
                pass
        elif cur is not None and line.startswith("Attributes = "):
            cur["dir"] = "D" in line.split("=", 1)[1]
    if cur:
        entries.append(cur)
    files = [e for e in entries if not e["dir"]]
    missing = 0; mismatch = 0
    for e in files:
        p = os.path.join(base, e["path"])
        if not os.path.exists(p):
            missing += 1; print("MISSING:", e["path"])
        elif e["size"] is not None and os.path.getsize(p) != e["size"]:
            mismatch += 1; print("SIZE MISMATCH:", e["path"], os.path.getsize(p), e["size"])
    print(f"entries={len(entries)} files={len(files)} missing={missing} mismatch={mismatch}")
    sys.exit(0 if missing == 0 and mismatch == 0 else 1)


if __name__ == "__main__":
    main()