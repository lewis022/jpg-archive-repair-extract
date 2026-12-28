---
name: jpg-archive-repair-extract
description: 修复“伪装成 .jpg 的压缩包/分卷”并解压：扫描 JPEG 前缀后内嵌的 RAR5/RAR4/7z/ZIP 签名与偏移，按真实格式和分卷命名生成可解压文件（如 part1.jpg→part1.rar、part2.jpg→part2.rar），用 7-Zip 校验卷数完整性并解压，密码已知直接用、未知时弹窗问用户；当用户说“这些 jpg 其实是压缩包/隐藏了后缀/改后缀/改回 zip 或 rar/分卷 part1 part2 解压/带密码解压/改后缀后解压”时使用。
whenToUse: 用户给出一批 .jpg（或别的图片后缀）其实是压缩包或被切成 partN 分卷，需要改回正确格式再解压；或者解压时提示要密码。
version: 1
---

# 伪装成 JPG 的压缩包：修后缀 / 切前缀 / 校验 / 解压

核心判断：**以文件签名（magic）定格式，不凭用户口头的“改成 zip”**——真实案例里 .jpg 里面是 RAR5，改成 .zip 打不开。
另一个关键点：不少这类文件在压缩数据**前面贴了一张真 JPEG**（假封面）。这时**不能只改后缀**——7z 靠签名扫描有时能 `l` 列出来，但改名成 `.rar` 后会直接报 `Cannot open the file as archive`（卷头偏移不对）。必须把前缀切掉，写出干净的 `.partN.rar`。

## 工具与约定（Windows）

- 7-Zip：`C:\Program Files\7-Zip\7z.exe`（26.00 x64 实测）；没有时用 Bandizip `C:\Program Files\Bandizip\bz.exe`。
- 捆绑 Python（跑本 skill 的 scripts 用）：`C:\Users\Admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（脚本只用标准库）。脚本目录：`C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts\`。
- PowerShell 中文不乱码：每次调用 7z 前设置
  `$OutputEncoding=[Text.Encoding]::UTF8; [Console]::OutputEncoding=[Text.Encoding]::UTF8`，并给 7z 加 `-sccUTF-8`。
- 路径里常有 `[ILLGAMES]`、`[]`、空格：PowerShell 一律 `-LiteralPath`；`-Filter` 只作用在目录上，别把带 `[]` 的完整路径传给 `-Filter`。
- 密码是非 ASCII 时（如 ⑨ = U+2468）：`$pw=[string][char]0x2468`，再传 `"-p$pw"`；BMP 之外用 `[char]::ConvertFromUtf32(0x1F600)`。
- 7z 退出码：0 成功；1 警告（非致命，看输出）；2 致命错误。
- **非交互下永远带 `-p`**：不传 `-p` 时 7z 会停下来等密码输入，把整个调用挂住。不知道密码就传一个占位 `-p__nopw__` 看它报什么。

## 步骤

### 1. 盘点目录

```powershell
Get-ChildItem -LiteralPath '<目录>' -Force | Sort-Object Name |
  Select-Object @{n='GiB';e={if(-not $_.PSIsContainer){[math]::Round($_.Length/1GB,3)}}},Name |
  Format-Table -AutoSize | Out-String -Width 200
```

看：`.jpg` 文件名是否带 `part1`/`part2`/`.001`/`.z01`；同名前缀组有几个文件；盘剩余空间（`(Get-PSDrive W).Free/1GB`）；是否已有解好的文件夹（不要重复解）。

### 2. 判型：扫描签名与偏移

```powershell
$py='C:\Users\Admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
& $py 'C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts\scan_archive.py' '<目录>' --json '<目录>\_scan.json'
```

输出每个文件的：大小、前 16 字节、`hits`（各签名首次出现的偏移）、`prefix_sha256`（前 64KB 哈希）、建议。判读：
- 最早命中的签名就是归档起点；`offset=0` → 纯改名；`offset>0` → 要切前缀（常见是整张 JPEG 的长度，几百 KB）。
- 同一组文件的 `prefix_sha256` 相同 → 都贴了同一张假封面 JPEG（解出来通常叫 `灵梦御所.jpg` / `谨防被骗.jpg` 之类）。
- 签名对应后缀：`rar5`/`rar4`→`.rar`；`7z`→`.7z`；`zip`→`.zip`；`xz`→`.xz`；`zstd`→`.zst`；`gzip`→`.gz`。
- 扫完还找不到任何签名 → 它可能真的是图片，如实告诉用户，别硬改。

### 3. 确定分卷命名

| 原始命名 | 改成 |
|---|---|
| `X.part1.jpg`, `X.part2.jpg` …（RAR5） | `X.part1.rar`, `X.part2.rar` … |
| 单文件、非分卷 | 把 `.jpg` 换成真实后缀即可（`X.rar` / `X.zip` / `X.7z`） |
| split 的 7z | `X.7z.001`, `X.7z.002` …（7z 原生切法） |
| split 的 zip（7z 切的） | `X.zip.001`, `X.zip.002` … |
| zip 传统分卷（WinRAR/Bandizip） | `X.z01`, `X.z02` … `X.zip`（最后一个是 `.zip`） |
| RAR4 老式分卷 | `X.rar`（第一卷）+ `X.r00`, `X.r01` … |

经验：`partN.rar` 是 RAR5 的标准；`Volumes=N` 必须等于实际卷数，否则命名/偏移错了。

### 4. 生成真正的归档文件（切前缀）

`offset=0` 的：直接 `Rename-Item -LiteralPath`（或复制一份再改）。`offset>0` 的：用脚本流式拷贝切掉前缀，**不要整文件读内存**：

```powershell
& $py 'C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts\strip_prefix.py' '<源.jpg>' '<目标.rar>' --offset <N>
```

- 脚本按 32MB 块流式拷贝，打印进度，写完 `fsync`，并校验 `输出大小 == 输入大小 - offset`；目标已存在时默认拒绝（`--force` 覆盖）。
- 大文件（几 GB 一个卷）放后台：`pwsh run_in_background:true`，拿 jobId，用 `job_output({job_id, wait:true, timeout_ms})` 等；约 110–120 MB/s 写速参考。
- 原 `.jpg` 默认**保留不删**（本轮用户要求删才删），最后再报告占了多少空间。

### 5. 校验卷完整性 & 是否加密

```powershell
$7z='C:\Program Files\7-Zip\7z.exe'; $pw=[string][char]0x2468   # 已知密码才传；未知用 __nopw__
& $7z l "-p$pw" -sccUTF-8 'W:\...\R4265 V1.03.part1.rar'
```

看输出：`Type = Rar5`（或 7z/Zip）、`Multivolume = +`、`Volumes = N`、`Total Physical Size = ...`、`Volume Index`，以及文件名列表（大小 + 名字）。
- 校验：**Volumes = 实际卷数**，`Total Physical Size = 各卷文件大小之和`。不符合 → 命名不对或还有卷没切好。
- 加密判断：列表里 `Encrypted = +` 计数 >0 → 内容加密；RAR5 的加密头（签名后 `HEAD_TYPE=4`）连列目录都要密码。
- 密码已知：直接过。`7z` 报 `Wrong password` / `Cannot open encrypted archive` / `Data Error` → 密码不对或文件损坏。

### 6. 密码策略（按用户要求）

1. **用户在这次对话已经给了密码 → 直接用，不要再问。**
2. **没给、且上面发现需要密码 → 用 `ask_user_question` 弹一次问**（不要自己在正文里问、也不要瞎猜）。问法：header「解压密码」，question「这几个压缩包需要解压密码，密码是什么？」，留自填；可给“没有密码/不知道”选项。
3. 用户答了就拿去试 `7z l`/`7z t`；不对再回问一次并说明“这个密码试过不行”。
4. 用户说“不知道/算了” → 停在“已改好名、已校验卷完整，但解不开”，把改好的文件名交出来。

### 7. 解压

```powershell
$pw=[string][char]0x2468
& $7z x -y "-p$pw" -sccUTF-8 'W:\...\X.part1.rar' '-oW:\...\<输出目录>'
```

- 只传 `part1`/`.001`/`.zip`（最后一卷）这类入口，7z 自己找同目录其余卷。
- 成功输出末尾应有 `Everything is Ok`，`exit=0`；顺手记下 `Files: N`、`Size:`、`Compressed:`。
- 大包放后台，用日志文件记 `START ... / END exit=... elapsed=...`，再用 `job_output(wait:true)` 等；解完读日志确认每个都是 `exit=0`。

### 8. 内层再解（很常见）

RAR 里常只有一个大 `.7z`（或 `.zip`）游戏包，外加一张假封面图。解出后：
- 对每个新出现的 `.7z`/`.zip`/`.rar` 再 `7z l` 一次看 `Encrypted = +` 数量——很多内层包**不加密**。不加密就直接 `7z x -y -sccUTF-8 <包> -o<目录>` 再解一层（不再要密码）。
- 循环“列目录 → 解压 → 检查新归档”直到没有新的归档；多层的最后一般是一个带顶层文件夹的游戏目录。
- 7z 的文件名列表用 `7z l -slt -sccUTF-8 <包> > _list.txt`（PowerShell 用 `Out-File -Encoding utf8`），之后用 `verify_extract.py` 做磁盘比对。

### 9. 验收（必须做）

```powershell
& $py 'C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts\verify_extract.py' '<_list.txt>' '<解压目录>'
```

逐条比对列表里的 `Path`/`Size` 与磁盘上的文件：`missing 0, mismatch 0` 才算过。再看每个游戏目录的文件数、总 GiB、启动 exe（如 `Aicomi.exe`、`AmanatsuLocation.exe`、`SoD_SH.exe`）。

### 10. 清理与交付

- 删掉自己产生的临时脚本/日志/扫描 json（只删自己建的，别动用户文件）。
- 报告结构：原文件 → 改成的名字和大小（表）；怎么验证的（Volumes、Total Physical Size、exit=0、missing/mismatch=0）；解压出的目录/启动器；原件是否保留（默认保留，用户要删再删）；还有什么没验证（比如没实际启动游戏）。
- 用户后来要删原 `.jpg`（或 `.rar`/`.7z`）：先确认解压目录在，再 `Remove-Item -LiteralPath`，报告释放的空间。

## 常见坑（都踩过）

1. **只改后缀**：RAR 卷前有 JPEG 头时，改名 `.rar` 后 7z 报 `Cannot open the file as archive`。必须切前缀。
2. **被 `7z l` 能列出来骗了**：7z 会按签名扫描嵌入的归档，`l` 成功 ≠ 改名可用，不等于能解压；仍要切前缀并看 `Type`/`Volumes`。
3. **中文乱码**：7z 输出没有 `-sccUTF-8` + 控制台没设 UTF8 → 文件名显示成「¼«」。另外别用 `-Filter` 去匹配含 `[ ]` 的名字（会被当通配符）。
4. **不带 `-p` 挂住**：非交互运行 7z 一定要给 `-p`（已知密码或占位符）。
5. **路径里 `[ILLGAMES]` 被当通配符**：PowerShell 全用 `-LiteralPath`；`-o` 后面直接跟路径不要空格（`-oW:\game`）。
6. **卷数不对**：`Volumes` 与文件数不一致 → 改名顺序（part1..N 连续）或前缀偏移错了；`Volume Index` 从 0 开始。
7. **内存**：几 GB 的卷不能用 Python `read()` 整读；至少 8–32MB 分块流式 + `with open(...,'wb',buffering=0)`。
8. **不要在解压成功前删原件**。
9. **密码没试对前别反复重试同一密码**；`⑦`/`⑨` 这类圈号数字是 U+2466/U+2468 等单个字符，不是 “(9)”，用码点构造最稳。

## 验收清单

- [ ] 每个 .jpg 都扫出归档签名并知道 offset 与格式
- [ ] 生成的文件名正确（part1..N 连续、后缀与签名一致）
- [ ] 7z `l`：`Volumes = N`、`Total Physical Size` = 各卷之和
- [ ] 密码：已知直接用；未知已 `ask_user_question` 问过
- [ ] `7z x` 每个都是 `exit=0` / `Everything is Ok`
- [ ] 内层归档已递归解完
- [ ] `verify_extract.py`：missing 0, mismatch 0
- [ ] 临时文件已清，报告给出目录/启动器/原件去留