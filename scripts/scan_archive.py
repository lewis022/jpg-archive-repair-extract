#!/usr/bin/env python3
"""扫描文件开头是否内嵌压缩包签名（伪装成 .jpg 的压缩包/分卷）。

用法: python scan_archive.py <路径...> [--bytes N] [--json out.json]
路径可以是文件或目录（目录里直接子文件都扫）。
"""
import sys, os, json, hashlib

SIGS = [
    ("rar5", b"Rar!\x1a\x07\x01\x00"),
    ("rar4", b"Rar!\x1a\x07\x00"),
    ("7z", b"7z\xbc\xaf\x27\x1c"),
    ("zip", b"PK\x03\x04"),
    ("zip-empty", b"PK\x05\x06"),
    ("xz", b"\xfd7zXZ\x00"),
    ("zstd", b"\x28\xb5\x2f\xfd"),
    ("gzip", b"\x1f\x8b\x08"),
]
EXT = {"rar5": ".rar", "rar4": ".rar", "7z": ".7z", "zip": ".zip", "xz": ".xz", "zstd": ".zst", "gzip": ".gz"}


def scan_one(path, nbytes):
    size = os.path.getsize(path)
    with open(path, "rb") as fh:
        data = fh.read(nbytes)
        fh.seek(0)
        head = fh.read(16)
        fh.seek(0)
        pref = fh.read(min(size, 65536))
    hits = {}
    for name, sig in SIGS:
        i = data.find(sig)
        if i >= 0:
            hits[name] = i
    fmt = None
    offset = None
    if hits:
        fmt = min(hits, key=lambda k: hits[k])
        offset = hits[fmt]
    return {
        "name": os.path.basename(path),
        "path": os.path.abspath(path),
        "size": size,
        "head": head.hex(" "),
        "hits": hits,
        "format": fmt,
        "offset": offset,
        "ext": EXT.get(fmt) if fmt else None,
        "prefix_sha256": hashlib.sha256(pref).hexdigest()[:16],
    }


def main():
    args = sys.argv[1:]
    nbytes = 64 << 20
    out_json = None
    paths = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--bytes":
            nbytes = int(args[i + 1]); i += 2; continue
        if a == "--json":
            out_json = args[i + 1]; i += 2; continue
        paths.append(a); i += 1
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    files = []
    for p in paths:
        if os.path.isdir(p):
            for n in sorted(os.listdir(p)):
                fp = os.path.join(p, n)
                if os.path.isfile(fp):
                    files.append(fp)
        elif os.path.isfile(p):
            files.append(p)
    results = []
    for fp in files:
        r = scan_one(fp, nbytes)
        results.append(r)
        size = r["size"]
        if r["format"]:
            hint = (f"需切掉前缀 {r['offset']} 字节 -> 生成 {r['ext']}" if r["offset"] > 0
                    else f"签名在开头，直接改后缀 {r['ext']}")
        else:
            hint = "未发现归档签名（可能是真图片）"
        print(f"{r['name']}  {size} B ({size / 2**30:.3f} GiB)  head={r['head']}")
        print(f"   hits={json.dumps(r['hits'])} prefix16={r['prefix_sha256']}")
        print(f"   -> {hint}")
    if out_json:
        with open(out_json, "w", encoding="utf-8") as fh:
            json.dump(results, fh, ensure_ascii=False, indent=1)
        print("json ->", out_json)


if __name__ == "__main__":
    main()