---
name: jpg-archive-repair-extract
description: 修复“伪装成 .jpg 的压缩包/分卷”并安全解压：扫描 JPEG 前缀后内嵌的 RAR5/RAR4/7z/ZIP 签名与偏移，按真实格式和分卷命名生成可解压文件（如 part1.jpg→part1.rar、part2.jpg→part2.rar），用 7-Zip 校验卷完整性与密码并按需解压、递归解出内层归档，逐归档做清单验收，只有全部归档通过才按用户要求清理原伪装图片卷并报告释放空间；当用户说“这些 jpg 其实是压缩包/隐藏了后缀/改后缀/改回 zip 或 rar/分卷 part1 part2 解压/带密码解压/改后缀后解压/解压后删掉原 jpg”时使用。
whenToUse: 用户给出一批 .jpg（或别的图片后缀）其实是压缩包或被切成 partN 分卷，需要改回正确格式再解压；解压时要密码；或解压后要求删除原始伪装图片卷。
version: 2
---

# 伪装成 JPG 的压缩包：修后缀 / 切前缀 / 校验 / 解压 / 安全清理

核心判断：**以文件签名（magic）定格式，不凭用户口头的“改成 zip”**——用户以为的后缀可能与真实格式不同，按错后缀命名会打不开。

另一个关键点：不少这类文件在压缩数据**前面贴了一张真 JPEG**（假封面）。这时**不能只改后缀**——7z 靠签名扫描有时能 `l` 列出来，但改名成 `.rar` 后会直接报 `Cannot open the file as archive`（卷头偏移不对）。必须把前缀切掉，写出干净的 `.partN.rar`。前缀长度一律由扫描得到，不要猜测或写死。

## 工具与约定（Windows）

- 7-Zip：`C:\Program Files\7-Zip\7z.exe`（26.00 x64 实测）；没有时用 Bandizip `C:\Program Files\Bandizip\bz.exe`。
- 捆绑 Python（跑本 skill 的 scripts 用）：`C:\Users\Admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe`（脚本只用标准库）。脚本目录：`C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts\`。
- 本 skill 的脚本：`scan_archive.py` 扫签名、`strip_prefix.py` 流式切前缀、`verify_extract.py` 逐条清单验收并写 JSON 报告、`cleanup_gate.py` 删除安全闸门、`selftest.py` 可重复合成回归。
- PowerShell 中文不乱码：每次调用 7z 前设置 `$OutputEncoding=[Text.Encoding]::UTF8; [Console]::OutputEncoding=[Text.Encoding]::UTF8`，并给 7z 加 `-sccUTF-8`。
- 路径里常有 `[ ]`、空格、中文：PowerShell 一律 `-LiteralPath`；`-Filter` 只作用在目录上，别把带 `[]` 的完整路径传给 `-Filter`。
- 非 ASCII 密码：按用户给出的字符的实际 Unicode 码点构造字符串，BMP 字符可用 `[string][char]` 加码点，补充平面用 `[char]::ConvertFromUtf32` 加码点；不要靠终端粘贴或错误代码页转码。真实密码只放在调用时的临时变量中，不写进本 skill、脚本、计划 JSON 或交付报告。
- 7z 退出码：0 成功；1 警告（非致命，看输出）；2 致命错误。解压与清单验收都必须以 **exit=0** 为准；exit=1 不得当作验收通过。
- **非交互下永远带 `-p`**：不传 `-p` 时 7z 会停下来等密码输入，把整个调用挂住。不知道密码就传占位 `-p__nopw__` 探测它报什么，占位不是真实密码。

## 步骤

### 1. 盘点目录

```powershell
Get-ChildItem -LiteralPath '<目录>' -Force | Sort-Object Name |
  Select-Object @{n='GiB';e={if(-not $_.PSIsContainer){[math]::Round($_.Length/1GB,3)}}},Name |
  Format-Table -AutoSize | Out-String -Width 200
```

看：`.jpg` 文件名是否带 `part1`/`part2`/`.001`/`.z01`；同名前缀组有几个文件；盘剩余空间（把 `<盘符>` 换成实际值：`(Get-PSDrive -Name '<盘符>').Free/1GB`）；是否已有解好的文件夹（不要重复解）。记录每个原件的完整路径与字节数，后面报告释放空间要以实际删除结果为准。

### 2. 判型：扫描签名与偏移

```powershell
$py='C:\Users\Admin\.dsh\dsh-runtimes\dsh-primary-runtime\dependencies\python\python.exe'
$scripts='C:\Users\Admin\.dsh\skills\jpg-archive-repair-extract\scripts'
& $py "$scripts\scan_archive.py" '<目录>' --json '<批次工作目录>\_scan.json'
```

输出每个文件的：大小、前 16 字节、`hits`（各签名首次出现的偏移）、`prefix_sha256`（前 64KB 哈希）、格式与建议。判读：

- 最早命中的归档签名就是归档起点；`offset=0` → 纯改名；`offset>0` → 要切前缀（常见是整张 JPEG 的长度）。
- 同一组文件的 `prefix_sha256` 相同 → 可能都贴了同一张假封面 JPEG。哈希只是线索，仍以每个文件自己的签名和偏移为准。
- 签名对应后缀：`rar5`/`rar4`→`.rar`；`7z`→`.7z`；`zip`→`.zip`；`xz`→`.xz`；`zstd`→`.zst`；`gzip`→`.gz`。
- **区分真实图片与伪装卷**：真正的封面图/照片是独立图片，没有内嵌归档签名（通常以图片 magic 开头）；伪装卷虽显示图片后缀和封面头，但扫描能在某个偏移找到归档签名。不要把解出的真实小图、真照片或仅名字像压缩包的文件当成待删原卷；扫不到任何归档签名的，如实作为真实图片保留，别硬改。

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
& $py "$scripts\strip_prefix.py" '<源.jpg>' '<目标.rar>' --offset <N>
```

- 脚本按 32MB 块流式拷贝，打印进度，写完 `fsync`，并校验 `输出大小 == 输入大小 - offset`；目标已存在时默认拒绝（`--force` 覆盖）。
- 大文件（几 GB 一个卷）放后台：`pwsh run_in_background:true`，拿 jobId，用 `job_output({job_id, wait:true, timeout_ms})` 等；约 110–120 MB/s 写速参考。
- 原 `.jpg` 默认**保留不删**，只有用户明确要求清理才按第 10 步的全量验收闸门处理；不要边切边删。

### 5. 校验卷完整性 & 是否加密

```powershell
$7z='C:\Program Files\7-Zip\7z.exe'
$pw='用户提供的密码'   # 已知密码时替换；未知时才用 __nopw__ 探测
& $7z l "-p$pw" -sccUTF-8 '<目录>\X.part1.rar'
```

看输出：`Type = Rar5`（或 7z/Zip）、`Multivolume = +`、`Volumes = N`、`Total Physical Size = ...`、`Volume Index`，以及文件名列表（大小 + 名字）。

- 校验：**Volumes = 实际卷数**，`Total Physical Size = 各卷文件大小之和`。不符合 → 命名不对或还有卷没切好。
- 加密判断：列表里 `Encrypted = +` 计数 >0 → 内容加密；RAR5 的加密头（签名后 `HEAD_TYPE=4`）连列目录都要密码。
- 密码已知：直接过。`7z` 报 `Wrong password` / `Cannot open encrypted archive` / `Data Error` → 密码不对或文件损坏。

### 6. 密码策略（按用户要求）

1. **用户在这次对话已经给了密码 → 直接用，不要再问。**
2. **没给、且上面发现需要密码 → 用 `ask_user_question` 弹一次问**（不要自己在正文里问、也不要瞎猜）。问法：header「解压密码」，question「这几个压缩包需要解压密码，密码是什么？」，留自填；可给“没有密码/不知道”选项。
3. 用户答了就拿去试 `7z l`/`7z t`；不对再回问一次并说明“这个密码试过不行”。
4. 用户说“不知道/算了” → 停在“已改好名、已校验卷完整，但解不开”，把改好的文件名交出来；原件保留。

### 7. 解压

```powershell
& $7z x -y "-p$pw" -sccUTF-8 '<目录>\X.part1.rar' '-o<输出目录>'
```

- 只传 `part1`/`.001`/`.zip`（最后一卷）这类入口，7z 自己找同目录其余卷。
- 成功输出末尾应有 `Everything is Ok`，且 `exit=0`；顺手记下 `Files: N`、`Size:`、`Compressed:`。若为 exit=1 警告，先查清，不能作为本批验收通过或删除依据。
- 大包放后台，用日志文件记 `START ... / END exit=... elapsed=...`，再用 `job_output(wait:true)` 等；解完读日志确认每个都是 `exit=0`。为每个归档保留独立的解压目录与退出码，供第 10 步闸门核对。

### 8. 内层再解 + 每个归档逐条清单验收（很常见，不能漏）

RAR/ZIP 里常只有一个大 `.7z`（或 `.zip`）游戏包，外加一张真实封面图。解出后：

- 对每个新出现的 `.7z`/`.zip`/`.rar` 再 `7z l` 一次看 `Encrypted = +` 数量——很多内层包**不加密**。不加密就用占位 `-p__nopw__`；加密才用已确认的密码。
- 循环“列目录 → 解压 → 检查新归档”直到没有新的归档；多层的最后一般是一个带顶层文件夹的游戏目录。每一层（最外层与所有内层）都必须有自己独立的解压退出码、`7z l -slt` 清单和 `verify_extract.py` JSON 报告，不能只验最外层。
- 解出的真实封面图没有归档签名，不是内层归档，不要尝试当压缩包循环，更不要列入删除。

对**每个已解压归档**执行下面的模式（`$out` 必须就是该归档实际的解压根目录，`$label` 与该归档一一对应）：

```powershell
$work='<本次批次工作目录>'
New-Item -ItemType Directory -Force -Path "$work\listings", "$work\reports" | Out-Null
$archive='<当前归档的绝对路径>'
$out='<该归档的解压根目录>'
$label='outer:01'           # 每个归档唯一；内层另取 inner:... 不可复用
$pw='用户提供的密码'         # 该归档无需密码时用 __nopw__；不要把真实密码写进文件
$listing=Join-Path $work 'listings\outer_01.slt.txt'
$report=Join-Path $work 'reports\outer_01.json'

& $7z x -y "-p$pw" -sccUTF-8 $archive "-o$out"
$extractExit=$LASTEXITCODE
if ($extractExit -ne 0) { throw "解压未达到 exit=0：$extractExit $archive" }

& $7z l -slt -sccUTF-8 "-p$pw" $archive | Out-File -LiteralPath $listing -Encoding utf8
if ($LASTEXITCODE -ne 0) { throw "清单生成失败：$archive" }

& $py "$scripts\verify_extract.py" $listing $out --report $report --label $label
if ($LASTEXITCODE -ne 0) { Write-Host "清单验收未通过，保留全部原件并报告差异：$report" }
```

`verify_extract.py` 要求清单有非空文件条目（空清单/格式异常不会假通过），逐条检查目录是否存在、文件类型与 `Size` 是否吻合；通过时打印 `entries=... files=... missing=0 mismatch=0` 并返回 exit=0，否则打印 `MISSING:` / `SIZE MISMATCH:` 等差异并返回非 0。`--report` 写出的 JSON 含 `passed`、`exit`、`entries`、`files`、`missing`、`mismatch`、`differences`，供清理闸门读取。

### 9. 验收（必须做）

- 逐条核对每个归档的 `7z x` 退出码：必须 `exit=0` / `Everything is Ok`。
- 逐条核对每个归档的清单报告：`exit=0`、`missing=0`、`mismatch=0`、`files>0`，即 **最外层和每个内层归档都通过**。
- 看最终交付目录的文件总数、总大小与可执行入口是否齐全；可执行入口只是目录检查，不代表实际启动过。
- 任一归档失败、缺失、大小不符、报告没生成或未验，整个批次不得进入删除步骤；保留全部原件并报告差异。

### 10. 清理与交付（删除安全闸门）

- 默认保留所有原 `.jpg`、修复生成的 `.rar`/`.7z` 与解出的真实图片。只清理由本 skill 创建的临时脚本/日志/工作目录；绝不顺手删用户文件。
- 用户明确要求删除原 `.jpg` 时，**删除前置条件不是“解压目录存在”，而是该批每个归档（含每一层内层）都达到 `7z x exit=0` 且清单验收 `exit=0, missing=0, mismatch=0, files>0`**。任一未通过、未验证或报告缺失 → 保留该批全部原件并报告差异，不执行删除。
- 用 `cleanup_gate.py` 作为执行闸门。先在工作目录写 `cleanup_plan.json`，`delete` 只能列用户点名要清理的原伪装图片卷；`real_images` 列本次识别并保留的真实封面图/真照片（没有就写 `[]`）。`archives` 必须覆盖该批实际解压过的每一个外层与内层归档，`report` 是第 8 步生成且相对计划文件位置解析或绝对路径的报告；JSON 反斜杠要正确转义，推荐用 `ConvertTo-Json` 或 Python 写计划。

```json
{
  "batch": "<本次批次标识>",
  "archives": [
    {"label": "outer:01", "extract_exit": 0, "report": "reports/outer_01.json"},
    {"label": "inner:01", "extract_exit": 0, "report": "reports/inner_01.json"}
  ],
  "delete": ["<要清理的原伪装卷绝对路径>"],
  "real_images": ["<要保留的真实图片绝对路径>"]
}
```

```powershell
# 先预演：只校验并列出将删/将保留的对象，不删除任何文件
& $py "$scripts\cleanup_gate.py" '<工作目录>\cleanup_plan.json'
# 预演确认无误后才执行删除
& $py "$scripts\cleanup_gate.py" '<工作目录>\cleanup_plan.json' --execute
```

闸门行为：

- 删除前先一次性校验计划：`archives` 非空、标签与报告不重复、每个 `extract_exit` 为整数 0、每份报告 `passed=true` 且 `exit=0, missing=0, mismatch=0, files>0, entries>0`。任何一项不满足，打印 `REFUSED` 并 **整批一个文件也不删**，原件全部保留；把差异（归档标签、缺失/大小不符的实际值与期望值）报告给用户，修复并重新验收前不要绕过闸门手动 `Remove-Item`。
- 每个待删对象还必须是真实存在的普通文件、图片后缀，并且当前仍能扫到内嵌归档签名；扫不到签名（可能是真实封面/照片）或不是图片卷时整批拒绝。闸门拒绝删除修复后的 `.rar`/`.7z`，这些不因清理原卷而被连带删除。
- 通过后逐个删除并确认消失；只有确认删除成功的原伪装卷才计入释放空间，输出 `FREED: n/N ... bytes (... GiB)`（GiB 按字节数除以 2^30）。`real_images` 中的真实图片只校验并列为 `KEPT real-image`，绝不删除，也不计入释放空间。
- 交付报告分开写：① 原伪装卷 → 修复后的名字/大小/真实格式与 `Volumes`；② 每个外层/内层归档的验收证据（解压 exit、清单 exit、missing、mismatch）；③ 最终目录/可执行入口，未实际启动就注明未验证；④ **已删除的原伪装卷清单与释放空间**；⑤ **保留的修复 `.rar`/`.7z`（名称、大小、可另行清理但不是本次释放量）**；⑥ **保留的真实封面图/照片（各自名称、大小，与伪装卷明确区分）**。
- 若用户以后再要求清理修复后的 `.rar`/`.7z`，也先确认同批全部验收报告仍通过，再逐项列明路径与字节数并单独报告释放量，不混入本次原伪装卷的释放空间。

## 可重复脚本自检（修改脚本后必跑）

```powershell
& $py "$scripts\selftest.py"
if ($LASTEXITCODE -ne 0) { throw 'jpg-archive-repair-extract selftest failed' }
```

自检只在本机临时目录生成一次性夹具，不接触真实归档：合成带 JPEG 前缀的 ZIP（外层含内层 ZIP 和一张无归档签名的真实小图），验证扫描找到正确格式/偏移、流式切前缀字节守恒、7z 解外层与内层、逐归档清单报告全部通过；再验证闸门干跑不删、通过后才删掉伪装卷而保留真实图，并篡改内层解压结果制造 `missing/mismatch` 后确认闸门拒绝且原卷仍在、把真实图误列待删也被拒绝。7z 不在默认路径时加 `--7z '<7z.exe路径>'` 或设环境变量 `SEVEN_ZIP`；调试可加 `--keep` 保留临时夹具，脚本正常结束自动清理。

## 常见坑（都踩过）

1. **只改后缀**：RAR 卷前有 JPEG 头时，改名 `.rar` 后 7z 报 `Cannot open the file as archive`。必须切前缀；偏移用扫描得到，不要写死。
2. **被 `7z l` 能列出来骗了**：7z 会按签名扫描嵌入的归档，`l` 成功 ≠ 改名可用，不等于能解压；仍要切前缀并看 `Type`/`Volumes`。
3. **中文乱码**：7z 输出没有 `-sccUTF-8` + 控制台没设 UTF8 → 文件名显示成乱码。另外别用 `-Filter` 去匹配含 `[ ]` 的名字（会被当通配符）。
4. **不带 `-p` 挂住**：非交互运行 7z 一定要给 `-p`（已知密码或占位符）。
5. **路径里的 `[ ]` 被当通配符**：PowerShell 文件操作全用 `-LiteralPath`；`-o` 后面直接跟路径不要空格（`-o<目录>`）。
6. **卷数不对**：`Volumes` 与文件数不一致 → 改名顺序（part1..N 连续）或前缀偏移错了；`Volume Index` 从 0 开始。
7. **内存**：几 GB 的卷不能用 Python `read()` 整读；至少 8–32MB 分块流式 + `with open(...,'wb',buffering=0)`。
8. **目录存在/解压过就删原件**：目录存在不代表每个条目齐全、大小正确。必须每个外层和内层清单都 `exit=0 missing=0 mismatch=0`；一个失败就整批保留并报告差异。
9. **只验外层漏内层、或空清单假通过**：内层归档也要逐层报告；验收脚本对空清单/无可读报告返回非 0，闸门只认完整字段，不认“看起来解出来了”。
10. **把真实封面图当伪装卷删掉**：真实图片没有归档签名；只用 `delete` 列带签名的原伪装卷，真实图放 `real_images` 保留，闸门对无签名候选整批拒绝。
11. **释放空间报大**：只统计确认删除成功的原伪装卷实际字节数；保留的修复 `.rar`/`.7z`、真实封面图都不算已释放。
12. **密码/探针混用**：密码没试对前别反复重试同一密码；不要把真实密码写入技能、脚本、计划 JSON、日志或报告；非 ASCII 密码按实际 Unicode 码点构造，不要用错编码的替代文本。
13. **合成回归只做一次**：脚本改动后用 `selftest.py` 可重复验证正反路径，不要依赖一次性手工测试。

## 验收清单

- [ ] 每个原 `.jpg` 都扫过签名并知道 offset、格式、是否真实图片；真实封面与伪装卷已区分
- [ ] 生成的文件名正确（part1..N 连续、后缀与签名一致）
- [ ] 7z `l`：`Volumes = N`、`Total Physical Size` = 各卷之和
- [ ] 密码：已知直接用；未知已 `ask_user_question` 问过；真实密码未落盘
- [ ] 每个外层与内层 `7z x` 都是 `exit=0` / `Everything is Ok`
- [ ] 每个外层与内层都有报告：`exit=0, missing=0, mismatch=0, files>0`
- [ ] 如用户要求删原 `.jpg`：`cleanup_gate.py` 全批通过并 `--execute` 成功；否则原件全保留且差异已报告
- [ ] 交付报告分别列出已删除伪装卷与释放字节/GiB、保留的修复 `.rar`/`.7z`、保留的真实图片；未实际启动等未验证项如实注明
- [ ] 只清理了自己的临时文件；修改脚本后 `selftest.py` 返回 0
