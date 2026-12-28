#!/usr/bin/env python3
"""流式切掉伪装前缀：把 源.jpg 从 offset 字节起拷贝成 目标.rar。

用法: python strip_prefix.py <输入> <输出> --offset N [--chunk-mb 32] [--force]
"""
import sys, os, time


def main():
    args = sys.argv[1:]
    offset = None; chunk = 32 << 20; force = False
    pos = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--offset":
            offset = int(args[i + 1]); i += 2; continue
        if a == "--chunk-mb":
            chunk = int(args[i + 1]) << 20; i += 2; continue
        if a == "--force":
            force = True; i += 1; continue
        pos.append(a); i += 1
    if len(pos) != 2 or offset is None:
        print(__doc__); sys.exit(2)
    src, dst = pos
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    if offset < 0 or offset >= os.path.getsize(src):
        print("bad offset"); sys.exit(2)
    if os.path.exists(dst) and not force:
        print("目标已存在（--force 覆盖）:", dst); sys.exit(3)
    total = os.path.getsize(src) - offset
    t0 = time.time(); done = 0; last = t0
    with open(src, "rb") as fh, open(dst, "wb", buffering=0) as out:
        fh.seek(offset)
        while True:
            b = fh.read(chunk)
            if not b:
                break
            out.write(b); done += len(b)
            if time.time() - last > 15:
                last = time.time()
                print(f"{done / 1e9:.2f}/{total / 1e9:.2f} GB  {done / 1e6 / max(1e-9, time.time() - t0):.0f} MB/s", flush=True)
        out.flush()
        os.fsync(out.fileno())
    ok = os.path.getsize(dst) == total
    print(f"DONE {dst}  {done} B  in {time.time() - t0:.0f}s  size_ok={ok}")
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()