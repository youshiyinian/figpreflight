# FigPreflight

FigPreflight 在本地检查 Word 等软件导出的投稿 PDF。它找出低于指定分辨率的位图，给出所在页、实际像素、横纵有效 PPI，以及保持当前排版尺寸时需要的最低像素数。稿件不会上传。

FigPreflight is a local raster-image resolution checker for submission PDFs. It reports the page, effective PPI, and minimum replacement dimensions at the current print size. The desktop interface is currently in Chinese; the CLI is in English.

## 使用

需要 Python 3.10 或以上。桌面版还需要 Python 的 Tk 支持（Windows 官方安装器默认包含）。

```sh
python -m pip install ".[gui]"
figpreflight gui
```

将投稿 PDF 拖入窗口或点击「打开 PDF」，即可查看低于阈值的图片。点选一行显示页面局部预览；勾选「显示全部位图」可查看其他图片。修改 PPI 后点击「检查」重新计算。默认 `300 PPI` 是筛查阈值，不代表期刊要求。

仓库中的示例 `examples/sample-submission.pdf` 由合成图片生成，经过 WPS 文字导出，不含真实稿件。它有两张按 4 英寸宽排版的位图，分别为 450 和 120 PPI。

只用命令行时，可不安装 GUI 扩展：

```sh
python -m pip install .
figpreflight check examples/sample-submission.pdf --ppi 300
figpreflight check "submission.pdf" --ppi 300 --all
```

```text
1 page(s), 2 raster placement(s), 1 below 300 PPI
LOW  page 1, image 2: 120.0 x 120.0 PPI (480 x 240 px); needs 1200 x 600 px at this size
```

退出码 `0` 表示没有低于阈值的位图（也可能没有位图），`1` 表示有低于阈值的位图，`2` 表示输入或检查错误。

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
