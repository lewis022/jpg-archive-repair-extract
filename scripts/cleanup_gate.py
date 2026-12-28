#!/usr/bin/env python3
"""清理安全闸门：只有整批所有归档（含内层）的清单验收全部通过，才删除用户指定的原伪装图片卷。

用法: python cleanup_gate.py <cleanup_plan.json> [--execute]

计划字段：
  batch        批次说明（可选）
  archives     非空列表；每项 {"label", "extract_exit": 0, "report": JSON报告路径}
               report 相对路径以计划文件所在目录为基准；外层与每个内层归档各占一项。
  delete       非空列表；用户要求清理的原伪装图片卷绝对路径。
  real_images  列表；本次识别并保留的真实封面图/照片路径（没有写 []）。

默认只做预演。任何校验失败都会整批拒绝且不删除任何文件。
"""
import json
import os
import sys

from scan_archive import scan_one

IMAGE_EXTS = {
    ".jpg", ".jpeg", ".jpe", ".jfif", ".png", ".webp", ".bmp", ".gif", ".tif", ".tiff"
}
SCAN_BYTES = 64 << 20


def is_zero_int(v):
    return type(v) is int and v == 0


def is_pos_int(v):
    return type(v) is int and v > 0


def resolve_path(base_dir, p):
    if not isinstance(p, str) or not p.strip():
        raise ValueError("path must be a non-empty string")
    if os.path.isabs(p):
        return os.path.abspath(p)
    return os.path.abspath(os.path.join(base_dir, p))


def check_plan(plan_path):
    errors = []
    candidates = []
    real_images = []
    archives_count = 0
    base_dir = os.path.dirname(os.path.abspath(plan_path))
    try:
        with open(plan_path, encoding="utf-8-sig") as fh:
            plan = json.load(fh)
    except (OSError, ValueError) as exc:
        return [f"cannot read plan: {exc}"], candidates, real_images, 0
    if not isinstance(plan, dict):
        return ["plan root must be a JSON object"], candidates, real_images, 0

    archives = plan.get("archives")
    if not isinstance(archives, list):
        errors.append("archives must be a non-empty list")
        archives = []
    elif not archives:
        errors.append("archives must be a non-empty list")
    archives_count = len(archives)
    seen_labels = set()
    seen_reports = set()
    for idx, a in enumerate(archives):
        where = f"archives[{idx}]"
        if not isinstance(a, dict):
            errors.append(f"{where}: must be an object")
            continue
        label = a.get("label")
        if not isinstance(label, str) or not label.strip():
            errors.append(f"{where}: label missing")
        elif label in seen_labels:
            errors.append(f"{where}: duplicate label {label!r}")
        else:
            seen_labels.add(label)
        if not is_zero_int(a.get("extract_exit")):
            errors.append(f"{where} ({label}): extract_exit must be integer 0, got {a.get('extract_exit')!r}")
        try:
            report_path = resolve_path(base_dir, a.get("report"))
        except ValueError as exc:
            errors.append(f"{where} ({label}): report {exc}")
            continue
        key = os.path.normcase(report_path)
        if key in seen_reports:
            errors.append(f"{where} ({label}): report reused by another archive: {report_path}")
            continue
        seen_reports.add(key)
        if not os.path.isfile(report_path):
            errors.append(f"{where} ({label}): report missing: {report_path}")
            continue
        try:
            with open(report_path, encoding="utf-8-sig") as fh:
                rep = json.load(fh)
        except (OSError, ValueError) as exc:
            errors.append(f"{where} ({label}): cannot read report {report_path}: {exc}")
            continue
        if not isinstance(rep, dict):
            errors.append(f"{where} ({label}): report is not an object: {report_path}")
            continue
        problems = []
        if rep.get("passed") is not True:
            problems.append("passed!=true")
        if not is_zero_int(rep.get("exit")):
            problems.append(f"exit={rep.get('exit')!r}")
        if not is_zero_int(rep.get("missing")):
            problems.append(f"missing={rep.get('missing')!r}")
        if not is_zero_int(rep.get("mismatch")):
            problems.append(f"mismatch={rep.get('mismatch')!r}")
        if not is_pos_int(rep.get("files")):
            problems.append(f"files={rep.get('files')!r}")
        if not is_pos_int(rep.get("entries")):
            problems.append(f"entries={rep.get('entries')!r}")
        if problems:
            errors.append(f"{where} ({label}): manifest gate failed: " + ", ".join(problems))

    delete_raw = plan.get("delete")
    if not isinstance(delete_raw, list):
        errors.append("delete must be a non-empty list of original disguised image volumes")
        delete_raw = []
    elif not delete_raw:
        errors.append("delete must be a non-empty list of original disguised image volumes")
    seen_delete = set()
    for idx, p in enumerate(delete_raw):
        where = f"delete[{idx}]"
        try:
            path = resolve_path(base_dir, p)
        except ValueError as exc:
            errors.append(f"{where}: {exc}")
            continue
        key = os.path.normcase(path)
        if key in seen_delete:
            errors.append(f"{where}: duplicate path: {path}")
            continue
        seen_delete.add(key)
        if os.path.islink(path):
            errors.append(f"{where}: symlink refused: {path}")
            continue
        if not os.path.isfile(path):
            errors.append(f"{where}: not an existing regular file: {path}")
            continue
        ext = os.path.splitext(path)[1].lower()
        if ext not in IMAGE_EXTS:
            errors.append(f"{where}: not an original image volume (refused): {path}")
            continue
        try:
            size = os.path.getsize(path)
            scan = scan_one(path, SCAN_BYTES)
        except OSError as exc:
            errors.append(f"{where}: cannot inspect {path}: {exc}")
            continue
        if not scan.get("format"):
            errors.append(f"{where}: no archive signature; treating as real image, refusing deletion: {path}")
            continue
        candidates.append({"path": path, "size": size, "format": scan["format"], "offset": scan["offset"]})

    real_raw = plan.get("real_images")
    if not isinstance(real_raw, list):
        errors.append("real_images must be a list (use [] if none)")
        real_raw = []
    for idx, p in enumerate(real_raw):
        where = f"real_images[{idx}]"
        try:
            path = resolve_path(base_dir, p)
        except ValueError as exc:
            errors.append(f"{where}: {exc}")
            continue
        if os.path.islink(path) or not os.path.isfile(path):
            errors.append(f"{where}: not an existing regular file: {path}")
            continue
        if os.path.normcase(path) in seen_delete:
            errors.append(f"{where}: also listed for deletion: {path}")
            continue
        try:
            scan = scan_one(path, SCAN_BYTES)
            size = os.path.getsize(path)
        except OSError as exc:
            errors.append(f"{where}: cannot inspect {path}: {exc}")
            continue
        if scan.get("format"):
            errors.append(f"{where}: contains archive signature ({scan['format']}); not a genuine standalone image: {path}")
            continue
        real_images.append({"path": path, "size": size})

    return errors, candidates, real_images, archives_count


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    execute = False
    positional = []
    args = sys.argv[1:]
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--execute":
            execute = True
            i += 1
        elif a in ("-h", "--help"):
            print(__doc__)
            return 0
        else:
            positional.append(a)
            i += 1
    if len(positional) != 1:
        print(__doc__)
        return 2

    errors, candidates, real_images, archives_count = check_plan(positional[0])
    if errors:
        print("REFUSED: cleanup gate failed; no files were deleted.")
        for e in errors:
            print(" - ", e)
        return 1

    print(f"GATE PASSED: {archives_count} archive(s) verified; all extract_exit=0, verify exit=0, missing=0, mismatch=0, files>0.")
    if not execute:
        for c in candidates:
            print(f"WOULD DELETE disguised-volume: {c['path']}  bytes={c['size']}  format={c['format']} offset={c['offset']}")
        for r in real_images:
            print(f"KEEP real-image: {r['path']}  bytes={r['size']}")
        print("DRY-RUN only; re-run with --execute to delete the listed original disguised volumes.")
        return 0

    deleted = []
    failure = None
    for c in candidates:
        try:
            os.remove(c["path"])
        except OSError as exc:
            failure = f"{c['path']}: {exc}"
            break
        if os.path.lexists(c["path"]):
            failure = f"{c['path']}: still exists after removal attempt"
            break
        deleted.append(c)

    freed = sum(c["size"] for c in deleted)
    for c in deleted:
        print(f"DELETED disguised-volume: {c['path']}  bytes={c['size']}")
    print(f"FREED: {len(deleted)}/{len(candidates)} original disguised volume(s), {freed} bytes ({freed / 2**30:.3f} GiB)")
    for r in real_images:
        print(f"KEPT real-image: {r['path']}  bytes={r['size']}")
    if failure:
        print("STOPPED on deletion error:", failure)
        print(f"RETAINED: {len(candidates) - len(deleted)} listed original(s) were not confirmed deleted.")
        return 1
    print("CLEANUP OK: only the listed original disguised volumes were removed.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
