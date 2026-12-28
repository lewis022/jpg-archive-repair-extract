# jpg-archive-repair-extract

DSH（DeepSeek Harness）技能：修复“伪装成 .jpg 的压缩包/分卷”并安全解压。

## 它解决什么问题

- 文件看起来是 `.jpg`，实际是 RAR5 / RAR4 / 7z / ZIP 压缩包或分卷（后缀被隐藏或故意改错）。
- 压缩数据前贴了一张真 JPEG（假封面）：只改后缀会报 `Cannot open the file as archive`，必须按签名偏移切掉前缀。
- 按真实格式生成正确分卷名（`part1.rar`、`.7z.001` 等），用 7-Zip 校验卷数完整性，按需带密码解压，并把内层归档递归解完、逐归档清单验收。
- 默认保留原件。只有用户明确要求清理原伪装图片卷，且该批**每个外层与内层归档**都达到解压 `exit=0`、清单 `exit=0, missing=0, mismatch=0`，清理闸门才允许删除；否则保留原件并报告差异。真实封面图不是伪装卷，始终单列保留。

## 文件

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 完整流程、删除安全闸门、约定和验收清单（agent 加载的入口） |
| `scripts/scan_archive.py` | 扫描文件签名与偏移，判断真实格式（RAR5 / RAR4 / 7z / ZIP / XZ / ZSTD / GZIP） |
| `scripts/strip_prefix.py` | 流式切掉假封面前缀，生成干净的分卷文件 |
| `scripts/verify_extract.py` | 逐条核对 `7z l -slt` 清单与解压目录（目录、类型、大小），可选写 JSON 报告；空清单或差异返回非 0 |
| `scripts/cleanup_gate.py` | 清理闸门：核对整批报告后才删除原伪装卷，拒绝真实图片，统计实际释放空间 |
| `scripts/selftest.py` | 可重复合成回归：JPEG 前缀嵌套 ZIP 的扫描、切前缀、递归解压、验收及闸门正反用例 |

## 安装

把本目录放到 DSH 的技能目录（Windows 默认 `%USERPROFILE%\.dsh\skills\jpg-archive-repair-extract`），等技能目录刷新后在对话中提到“这些 jpg 其实是压缩包 / 改后缀 / 分卷解压”即可触发。

## 依赖

- Windows + 7-Zip 26+（命令行 `7z.exe`）
- Python 3（脚本只用标准库）

## 手动使用（不经 agent）

```powershell
$py = 'python'
$skill = '.\scripts'

# 1) 扫描签名和偏移
& $py "$skill\scan_archive.py" '<目录>' --json '<工作目录>\_scan.json'

# 2) 切前缀生成可用的分卷（offset 来自第 1 步的扫描结果）
& $py "$skill\strip_prefix.py" '<源 part1.jpg>' '<目标 part1.rar>' --offset <N>

# 3) 7-Zip 列目录校验卷数并解压（密码用本次用户提供的实际值；无密码归档用 __nopw__）
$pw = '用户提供的密码'
& 'C:\Program Files\7-Zip\7z.exe' l "-p$pw" -sccUTF-8 '<目录>\X.part1.rar'
& 'C:\Program Files\7-Zip\7z.exe' x -y "-p$pw" -sccUTF-8 '<目录>\X.part1.rar' '-o<输出目录>'

# 4) 每个外层与内层分别验收并写报告
& 'C:\Program Files\7-Zip\7z.exe' l -slt -sccUTF-8 "-p$pw" '<目录>\X.part1.rar' | Out-File -LiteralPath '<工作目录>\listings\outer.slt.txt' -Encoding utf8
& $py "$skill\verify_extract.py" '<工作目录>\listings\outer.slt.txt' '<外层解压目录>' --report '<工作目录>\reports\outer.json' --label 'outer:01'

# 5) 用户要求清理原伪装卷时：先干跑，再执行闸门（任一层验收未通过会整批拒绝）
& $py "$skill\cleanup_gate.py" '<工作目录>\cleanup_plan.json'
& $py "$skill\cleanup_gate.py" '<工作目录>\cleanup_plan.json' --execute
```

`cleanup_plan.json` 示例（`archives` 必须包含每个外层与内层；`delete` 只列原伪装图片卷；`real_images` 必填，没有用 `[]`）：

```json
{
  "batch": "本次批次说明",
  "archives": [
    {"label": "outer:01", "extract_exit": 0, "report": "reports/outer.json"},
    {"label": "inner:01", "extract_exit": 0, "report": "reports/inner.json"}
  ],
  "delete": ["<原伪装卷绝对路径>"],
  "real_images": ["<真实封面图绝对路径>"]
}
```

报告路径相对计划文件所在目录解析。闸门默认只预演；确认后才加 `--execute`。它只把确认删除成功的原伪装卷字节计入 `FREED`，真实图片列为 `KEPT real-image`，修复后的 `.rar`/`.7z` 不连带删除。

## 可重复自检

```powershell
& $py "$skill\selftest.py"
```

7z 不在默认路径时加 `--7z '<7z.exe路径>'` 或设置环境变量 `SEVEN_ZIP`；调试可加 `--keep` 保留临时夹具。自检只写系统临时目录并自动清理，覆盖合成伪装包的扫描→切前缀→解压外层/内层→逐归档报告→闸门成功清理，以及缺失/大小不符、误把真实图列待删时的拒绝路径。

## 已实测

- 多组伪装成 `.jpg` 的加密 RAR5 分卷（假封面 JPEG + 真实 RAR5 卷）：切前缀 → 7z 校验卷数 → 解压 → 递归解内层归档 → `verify_extract.py` 对真实归档清单核验到 `missing=0 mismatch=0`。真实封面小图与修复后的归档均单独保留。
- 合成 JPEG 前缀归档的扫描、切前缀、解压与清单验收曾端到端通过；现由 `selftest.py` 固化为可重复回归，并增加清理闸门的正反用例。

## 说明

- 默认保留原 `.jpg` / `.rar` / `.7z`，不自动删除。用户明确要求清理原伪装卷时，必须整批所有外层与内层清单验收通过；否则保留原件并报告差异。
- 密码在对话里已给出就直接用；没有给出且确实需要密码时，会弹窗询问。不要把真实密码写入文件或报告。
- 大文件（GB 级）请放后台运行，分卷按 32MB 块流式处理。

## 许可证

[MIT](LICENSE) © 2026 lewis022
