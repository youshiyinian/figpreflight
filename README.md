# FigPreflight：本地论文版本管理

用版本而不是文件名管理初稿、导师修改、投稿和返修。将稿件、图表、参考文献、答复和投稿 PDF 放在同一个专用目录，保存时写一句说明。后续可以对比、标记投稿版，并把旧版本恢复到单独的文件夹。**不会上传稿件，也不要求安装 Git。**

## 快速开始（Windows / macOS / Linux）

需要 Python 3.10 或以上。桌面版依赖 Python 自带的 Tk 支持；仅使用命令行不需要 Tk。

```sh
python -m pip install .
figpreflight gui
```

1. **打开论文文件夹**，首次选择初始化，然后用**保存全部**建立「初稿」。
2. 在 Word 或其他编辑器里修改并保存文件。点**看未保存修改**，确认差异后写一句修改说明。用**选择保存**只保存改好的文件，其他文件的修改仍留在工作区。
3. 选中两版可比较。定稿后可添加 `submission-v1` 等里程碑。把稿件和这次导出的 PDF 一起保存，再添加里程碑并从该版本运行图片预检。只保存 Word 改动不会自动更新历史版本中的 PDF。
4. 选中投稿版，点**导出投稿 ZIP**，只选择要交的稿件、图表和附件。不要把内部笔记、盲审不允许的身份信息或无关文件选进去。
5. 用 Ctrl 或 Shift 选中两版，点**导出修订报告**。Markdown 默认只包括版本信息和文件清单，可按需附上正文差异。
6. 用**恢复到新目录**取出任一历史版本，当前稿件不受影响。用**备份历史**把历史另存到其他目录或磁盘。

Word 比较显示 `.docx` 主文档段落文字（含表格）和原生 Office Math 公式。分式、根号、上下标等以线性形式显示，不复刻公式版式；图片公式、旧版 OLE 公式、排版、批注、页眉和修订标记本身不比较。Markdown、LaTeX、BibTeX 和常见 UTF-8 文本显示逐行差异；PDF、图片和其他二进制文件显示文件级新增、修改或删除。恢复会保留这些文件的原始字节。

## 命令行

在稿件目录内运行以下命令；也可以在 `paper` 后加 `--project 路径`。

```sh
figpreflight paper init
figpreflight paper save -m "初稿"
figpreflight paper status
figpreflight paper diff
figpreflight paper save -m "返修：重写实验结果" --files "稿件.docx" "图/结果.png"
figpreflight paper log
figpreflight paper tag submission-v1
figpreflight paper diff 旧版本号 submission-v1
figpreflight paper report 旧版本号 submission-v1 ../revision-report.md
figpreflight paper preflight submission-v1 submission.pdf --ppi 300
figpreflight paper export submission-v1 ../submission.zip --files submission.pdf "图/fig1.png"
figpreflight paper restore submission-v1 ../submission-v1-copy
figpreflight paper backup ../figpreflight-history.sqlite3
```

- 不加 `--files` 保存全目录快照；加了则只记录列出的新增、修改或删除。请传入相对于论文目录的文件路径，子目录用 `/`。未选文件保留上一版本的内容，不回写工作区。移动或重命名一个文件时，选中旧路径的删除和新路径的新增。
- 状态和差异中的 `A/M/D` 分别表示新增、修改、删除；`latest` 是最新版，`work` 是当前文件。版本也可用唯一的 ID 前缀指定。
- 默认跟踪专用目录里的普通文件和子目录，排除本工具元数据、Git 元数据、常见缓存、Word/WPS 锁文件、链接和部分临时文件。不要把桌面或整个用户目录设为稿件目录。请在编辑器完成保存后再创建快照。
- `.figpreflight/history.sqlite3` 是本地历史，按内容去重。历史包含旧稿乃至后来删除的文件，备份应与论文一样妥善保存。若要从历史备份恢复，在原目录未被其他进程使用时，把备份复制为一个新目录中的 `.figpreflight/history.sqlite3`，打开该目录或在其中运行 `paper log` 即可读取历史；随后可用 `restore` 导出稿件。
- 这是单人、线性的本地历史：暂不提供多端同步、版本分支、多人合并或 Word 格式级比较。建议把备份另存到独立磁盘或受保护的位置。一直在变的视频和大型数据文件更适合独立归档，当前快照按文件读取到内存。
- 修订报告对比两份已保存版本，不读取工作区；默认不写正文和版本备注（文件名仍会显示）。仅在需要时加 `--include-text`。报告另存到论文目录外，不覆盖已有文件。包含正文时每个文件最多列出前 500 行差异。
- ZIP 固定读取选定历史版本，不打包后续工作区修改、软件历史或额外清单。可用 `--all` 导出该版本的全部快照文件；目标 ZIP 必须在论文目录外且不能已存在。
- 恢复目录必须不存在、位于当前论文目录外，且其父目录已存在；恢复中若磁盘写入失败，原稿仍不变，目标目录可能留有部分文件，请换一个新目标重试。

## 投稿 PDF 图片预检

也可以单独检查尚未保存入版本的 PDF：

```sh
figpreflight pdf-gui
figpreflight check examples/sample-submission.pdf --ppi 300 --all
```

PDF 检查按版面实际尺寸计算有效 PPI，而不是看源图的 DPI 标签。默认 300 PPI 是筛查阈值，不代表期刊要求。独立 PDF 窗口如需拖放，使用 `python -m pip install ".[gui]"`。WPS 导出的合成示例包含两张 450 和 120 PPI 的图片。命令行退出码 0 表示没有低于阈值的位图（也可能没有位图），1 表示有低于阈值的位图，2 表示操作失败。

## 如何解读

- 用 PDF 中保留的像素数除以图片在页面上的英寸数，不读取原始 PNG 文件的 DPI 标签；任一方向低于阈值就提示。
- 图序号是该页检测到的位图序号，不是稿件中的 Figure 编号。同一张图在不同位置使用时分别计算；一个论文图也可能包含多个位图。
- 本工具不检查矢量内容、字体或其他投稿规定，也不能仅从 PDF 判断图片在何处被降采样。它不分析复杂遮挡、裁剪路径或可选图层；预览显示页面对应区域，而非提取原始位图。面向使用常规页面单位的投稿 PDF。
- 换图时应从绘图源重新导出，或调整版面尺寸。把低分辨率原图插值放大虽然可能通过阈值，但不会恢复细节。

## 开发与演示

```sh
python -m pip install -e ".[gui,test]"
python -m unittest discover -s tests -v
```

`examples/word_demo.py` 用合成图片创建 `.demo/sample.docx`。下面的命令在装有桌面版 Microsoft Word 的 Windows 上还会生成「标准」和「最小文件大小」两份 PDF：

```powershell
python -m pip install python-docx pywin32
python examples/word_demo.py --export
figpreflight check .demo/standard.pdf --all
figpreflight check .demo/minimum-size.pdf --all
```

没有 Windows 桌面版 Word 时，去掉 `--export` 生成 DOCX，再用自己的 Word 手动导出。两份 PDF 是否有差别取决于实际的导出设置；比较两份报告即可确认。
