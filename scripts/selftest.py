#!/usr/bin/env python3
"""可重复回归：合成带 JPEG 前缀的嵌套 ZIP 与真实小图，端到端验证本 skill 的脚本与清理闸门。

用法: python selftest.py [--7z <7z.exe路径>] [--keep]

只操作本机临时目录，不读取或删除真实归档。7z 默认查找 SEVEN_ZIP 环境变量、PATH 与
Windows 常见安装位置。正路径验证先干跑、再只删伪装卷并保留真实图；负路径制造
missing/mismatch 让验收失败，确认闸门整批拒绝；另验证把真实图误列待删会被拒绝。
"""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import zipfile

SCRIPT_DIR = Path(__file__).resolve().parent
PYTHON = sys.executable
PLACEHOLDER = "__nopw__"


def run(cmd, check=True):
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    proc = subprocess.run([str(x) for x in cmd], stdout=subprocess.PIPE, stderr=subprocess.STDOUT, env=env)
    raw = proc.stdout or b""
    text = raw.decode("utf-8", errors="replace")
    if check and proc.returncode != 0:
        raise AssertionError("command failed (exit %d): %s\n%s" % (proc.returncode, " ".join(str(x) for x in cmd), text))
    return proc.returncode, text, raw


def find_7z(explicit=None):
    candidates = []
    if explicit:
        candidates.append(explicit)
    env = os.environ.get("SEVEN_ZIP")
    if env:
        candidates.append(env)
    for name in ("7z", "7zz", "7z.exe"):
        found = shutil.which(name)
        if found:
            candidates.append(found)
    candidates += [
        r"C:\Program Files\7-Zip\7z.exe",
        r"C:\Program Files (x86)\7-Zip\7z.exe",
    ]
    seen = set()
    for c in candidates:
        if c and c not in seen:
            seen.add(c)
            if os.path.isfile(c):
                return c
    raise RuntimeError("7z not found; pass --7z <path> or set SEVEN_ZIP")


def list_manifest(sevenzip, archive, listing):
    _, _, raw = run([sevenzip, "l", "-slt", "-sccUTF-8", f"-p{PLACEHOLDER}", str(archive)])
    listing.write_bytes(raw)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def run_checks(root, sevenzip):
    inbox = root / "inbox"
    inbox.mkdir()
    work = root / "work"
    work.mkdir()
    listings = work / "listings"
    listings.mkdir()
    reports = work / "reports"
    reports.mkdir()
    outer_out = root / "outer_out"
    outer_out.mkdir()
    inner_out = root / "inner_out"
    inner_out.mkdir()
    stage = root / "fixture"
    stage.mkdir()

    prefix = bytes.fromhex("ffd8ffe000104a46494600010100000100010000") + b"synthetic-cover-prefix-" * 400
    real_cover = bytes.fromhex("ffd8ffe000104a46494600010100000100010000") + b"GENUINE-COVER-ONLY" + b"\x00" * 2048
    payload = bytes(((i * 29 + 7) & 0xFF) for i in range(250000))
    notes = b"synthetic payload for selftest\n"

    inner_zip = stage / "inner.zip"
    with zipfile.ZipFile(inner_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("payload/data.bin", payload)
        zf.writestr("payload/notes.txt", notes)
    outer_zip = stage / "outer.zip"
    with zipfile.ZipFile(outer_zip, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.write(inner_zip, arcname="inner.zip")
        zf.writestr("real_cover.jpg", real_cover)
    outer_bytes = outer_zip.read_bytes()
    disguised = inbox / "Synthetic sample.jpg"
    disguised.write_bytes(prefix + outer_bytes)

    print("[1/7] scan: find embedded format and scanned offset")
    scan_json = work / "scan.json"
    run([PYTHON, SCRIPT_DIR / "scan_archive.py", inbox, "--json", scan_json])
    records = read_json(scan_json)
    assert len(records) == 1, records
    rec = records[0]
    assert rec["format"] == "zip", rec
    assert rec["offset"] == len(prefix), (rec["offset"], len(prefix))
    assert rec["size"] == len(prefix) + len(outer_bytes), rec

    print("[2/7] strip prefix: output bytes equal the original archive payload")
    stripped = work / "Synthetic sample.zip"
    run([PYTHON, SCRIPT_DIR / "strip_prefix.py", disguised, stripped, "--offset", rec["offset"]])
    assert stripped.stat().st_size == len(outer_bytes)
    assert stripped.read_bytes() == outer_bytes

    print("[3/7] extract outer archive and verify its full manifest")
    run([sevenzip, "x", "-y", f"-p{PLACEHOLDER}", "-sccUTF-8", stripped, f"-o{outer_out}"])
    assert (outer_out / "inner.zip").read_bytes() == inner_zip.read_bytes()
    assert (outer_out / "real_cover.jpg").read_bytes() == real_cover
    outer_listing = listings / "outer.slt.txt"
    outer_report = reports / "outer.json"
    list_manifest(sevenzip, stripped, outer_listing)
    run([PYTHON, SCRIPT_DIR / "verify_extract.py", outer_listing, outer_out, "--report", outer_report, "--label", "outer:outer.zip"])
    rep = read_json(outer_report)
    assert rep["passed"] is True and rep["exit"] == 0 and rep["missing"] == 0 and rep["mismatch"] == 0 and rep["files"] >= 2, rep

    print("[4/7] extract inner archive and verify its full manifest")
    inner_src = outer_out / "inner.zip"
    run([sevenzip, "x", "-y", f"-p{PLACEHOLDER}", "-sccUTF-8", inner_src, f"-o{inner_out}"])
    data_file = inner_out / "payload" / "data.bin"
    notes_file = inner_out / "payload" / "notes.txt"
    assert data_file.read_bytes() == payload
    assert notes_file.read_bytes() == notes
    inner_listing = listings / "inner.slt.txt"
    inner_report = reports / "inner.json"
    list_manifest(sevenzip, inner_src, inner_listing)
    run([PYTHON, SCRIPT_DIR / "verify_extract.py", inner_listing, inner_out, "--report", inner_report, "--label", "inner:inner.zip"])
    rep = read_json(inner_report)
    assert rep["passed"] is True and rep["exit"] == 0 and rep["missing"] == 0 and rep["mismatch"] == 0 and rep["files"] >= 2, rep

    print("[5/7] cleanup gate: dry-run keeps files; execute deletes only the disguised volume")
    real_cover_path = outer_out / "real_cover.jpg"
    plan_good = work / "cleanup_good.json"
    plan_good.write_text(json.dumps({
        "batch": "selftest",
        "archives": [
            {"label": "outer:outer.zip", "extract_exit": 0, "report": "reports/outer.json"},
            {"label": "inner:inner.zip", "extract_exit": 0, "report": "reports/inner.json"},
        ],
        "delete": [str(disguised)],
        "real_images": [str(real_cover_path)],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    expected_bytes = disguised.stat().st_size
    _, out, _ = run([PYTHON, SCRIPT_DIR / "cleanup_gate.py", plan_good])
    assert disguised.exists() and "DRY-RUN" in out, out
    _, out, _ = run([PYTHON, SCRIPT_DIR / "cleanup_gate.py", plan_good, "--execute"])
    assert not disguised.exists()
    assert real_cover_path.exists() and real_cover_path.read_bytes() == real_cover
    assert "FREED: 1/1" in out and str(expected_bytes) in out, out
    assert "KEPT real-image" in out, out

    print("[6/7] cleanup gate: tampered extraction gives missing/mismatch and blocks deletion")
    precious = inbox / "precious original.jpg"
    precious.write_bytes(prefix + outer_bytes)
    precious_bytes = precious.read_bytes()
    data_file.write_bytes(data_file.read_bytes() + b"tamper")
    notes_file.unlink()
    bad_report = reports / "inner_bad.json"
    rc_bad, _, _ = run([PYTHON, SCRIPT_DIR / "verify_extract.py", inner_listing, inner_out, "--report", bad_report, "--label", "inner:tampered"], check=False)
    assert rc_bad != 0
    bad = read_json(bad_report)
    assert bad["passed"] is False and bad["exit"] != 0 and bad["missing"] >= 1 and bad["mismatch"] >= 1, bad
    plan_bad = work / "cleanup_bad.json"
    plan_bad.write_text(json.dumps({
        "batch": "selftest-bad",
        "archives": [
            {"label": "outer:outer.zip", "extract_exit": 0, "report": "reports/outer.json"},
            {"label": "inner:tampered", "extract_exit": 0, "report": "reports/inner_bad.json"},
        ],
        "delete": [str(precious)],
        "real_images": [str(real_cover_path)],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    rc, out, _ = run([PYTHON, SCRIPT_DIR / "cleanup_gate.py", plan_bad, "--execute"], check=False)
    assert rc != 0 and "REFUSED" in out, out
    assert precious.exists() and precious.read_bytes() == precious_bytes

    print("[7/7] cleanup gate: listing a genuine image for deletion is refused")
    plan_cover = work / "cleanup_cover.json"
    plan_cover.write_text(json.dumps({
        "batch": "selftest-cover",
        "archives": [
            {"label": "outer:outer.zip", "extract_exit": 0, "report": "reports/outer.json"},
            {"label": "inner:inner.zip", "extract_exit": 0, "report": "reports/inner.json"},
        ],
        "delete": [str(real_cover_path)],
        "real_images": [],
    }, ensure_ascii=False, indent=2), encoding="utf-8")
    rc, out, _ = run([PYTHON, SCRIPT_DIR / "cleanup_gate.py", plan_cover, "--execute"], check=False)
    assert rc != 0 and "no archive signature" in out.lower(), out
    assert real_cover_path.exists() and real_cover_path.read_bytes() == real_cover



def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    explicit = None
    keep = False
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--keep":
            keep = True
            i += 1
        elif a == "--7z" and i + 1 < len(args):
            explicit = args[i + 1]
            i += 2
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            print("unknown argument:", a)
            print(__doc__)
            return 2

    sevenzip = find_7z(explicit)
    tmp = Path(tempfile.mkdtemp(prefix="jpg-skill-selftest-"))
    try:
        run_checks(tmp, sevenzip)
    except Exception as exc:
        print("SELFTEST FAILED:", exc)
        if keep:
            print("kept temp fixtures:", tmp)
        else:
            shutil.rmtree(tmp, ignore_errors=True)
        return 1
    if keep:
        print("kept temp fixtures:", tmp)
    else:
        shutil.rmtree(tmp, ignore_errors=True)
    print("SELFTEST OK: scan, strip, nested extraction, manifest reports, cleanup gate positive and refusal cases.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
