# jpg-archive-repair-extract

DSH（DeepSeek Harness）技能：修复“伪装成 .jpg 的压缩包/分卷”并解压。

## 它解决什么问题

- 文件看起来是 `.jpg`，实际是 RAR5 / RAR4 / 7z / ZIP 压缩包或分卷（后缀被隐藏或故意改错）。
- 压缩数据前贴了一张真 JPEG（假封面）：只改后缀会报 `Cannot open the file as archive`，必须按签名偏移切掉前缀。
- 按真实格式生成正确分卷名（`part1.rar`、`.7z.001` 等），用 7-Zip 校验卷数完整性，按需带密码解压，并把内层归档递归解完、逐条验收。

## 文件

| 文件 | 作用 |
|---|---|
| `SKILL.md` | 完整流程、约定和验收清单（agent 加载的入口） |
| `scripts/scan_archive.py` | 扫描文件签名与偏移，判断真实格式（RAR5 / RAR4 / 7z / ZIP / XZ / ZSTD / GZIP） |
| `scripts/strip_prefix.py` | 流式切掉假封面前缀，生成干净的分卷文件 |
| `scripts/verify_extract.py` | 把 `7z l -slt` 列表与磁盘上的解压结果逐条比对（缺失 / 大小不符） |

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
& $py "$skill\scan_archive.py" '<目录>' --json '<目录>\_scan.json'

# 2) 切前缀生成可用的分卷（offset 来自第 1 步）
& $py "$skill\strip_prefix.py" '<源 part1.jpg>' '<目标 part1.rar>' --offset <N>

# 3) 7-Zip 列目录校验卷数并解压
$pw = [string][char]0x2468   # ⑨，按实际密码替换
& 'C:\Program Files\7-Zip\7z.exe' l "-p$pw" -sccUTF-8 '<目录>\X.part1.rar'
& 'C:\Program Files\7-Zip\7z.exe' x -y "-p$pw" -sccUTF-8 '<目录>\X.part1.rar' '-o<输出目录>'

# 4) 验收
& $py "$skill\verify_extract.py" '<7z l -slt 的输出文件>' '<解压目录>'
```

## 已实测

- 3 组伪装成 `.jpg` 的 RAR5 加密分卷（假封面 JPEG + RAR5 卷，密码为单字符 ⑨）：切前缀 → 7z 校验卷数 → 解压 → 递归解内层 7z → `verify_extract.py` 全部 `missing=0 mismatch=0`。
- 合成假封面 ZIP 测试：scan → strip → 解压 → verify 全过。

## 说明

- 默认保留原 `.jpg` / `.rar` / `.7z`，不自动删除。
- 密码在对话里已给出就直接用；没有给出且确实需要密码时，会弹窗询问。
- 大文件（GB 级）请放后台运行，分卷按 32MB 块流式处理。

## 许可证

[MIT](LICENSE) © 2026 lewis022