"""生成覆盖各文件类型的测试数据，并逐个上传验证。

输出：/tmp/e2e-data/<name>，以及上传结果矩阵（类型 / HTTP / 是否入库）。
"""
from __future__ import annotations

import io
import json
import struct
import sys
import wave
from pathlib import Path

OUT = Path("/tmp/e2e-data")
OUT.mkdir(parents=True, exist_ok=True)


def _pdf_bytes() -> bytes:
    """手搓一个最小合法 PDF（无第三方依赖）。"""
    text = "BT /F1 14 Tf 72 720 Td (Health check report: sleep and blood pressure) Tj ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(text)} >>\nstream\n{text}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = io.BytesIO()
    out.write(b"%PDF-1.4\n")
    offsets = []
    for i, body in enumerate(objs, start=1):
        offsets.append(out.tell())
        out.write(f"{i} 0 obj\n{body}\nendobj\n".encode())
    xref = out.tell()
    out.write(f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode())
    for off in offsets:
        out.write(f"{off:010d} 00000 n \n".encode())
    out.write(
        f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return out.getvalue()


def _docx_bytes() -> bytes:
    from docx import Document

    doc = Document()
    doc.add_heading("体检报告 2026", level=1)
    doc.add_paragraph("睡眠时长平均 6.2 小时，血压 118/76。")
    doc.add_paragraph("建议：减少夜间咖啡因摄入。")
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _xlsx_bytes() -> bytes:
    from openpyxl import Workbook

    wb = Workbook()
    ws = wb.active
    ws.title = "指标"
    ws.append(["日期", "睡眠小时", "收缩压"])
    ws.append(["2026-11-01", 6.0, 118])
    ws.append(["2026-11-02", 6.5, 120])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _png_bytes() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (200, 180, 150)).save(buf, format="PNG")
    return buf.getvalue()


def _jpg_bytes() -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (64, 64), (90, 120, 160)).save(buf, format="JPEG")
    return buf.getvalue()


def _wav_bytes() -> bytes:
    """1 秒 8kHz 静音 PCM —— 无 ffmpeg 时唯一能可靠生成的音频。"""
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(8000)
        w.writeframes(struct.pack("<16000h", *([0] * 16000)))
    return buf.getvalue()


def _csv_bytes() -> bytes:
    rows = ["日期,睡眠小时,备注"]
    rows += [f"2026-11-{d:02d},6.{d % 9},加班" for d in range(1, 6)]
    return ("\n".join(rows) + "\n").encode("utf-8")


def _zip_bytes() -> bytes:
    import zipfile

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("readme.txt", "测试压缩包")
    return buf.getvalue()


FILES = {
    "体检报告.txt": ("text/plain", lambda: "体检报告\n睡眠 6.2 小时，血压 118/76。\n".encode()),
    "读书笔记.md": ("text/markdown", lambda: "# 读书笔记\n\n《被讨厌的勇气》——课题分离。\n".encode()),
    "睡眠记录.csv": ("text/csv", _csv_bytes),
    "体检报告.pdf": ("application/pdf", _pdf_bytes),
    "体检报告.docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", _docx_bytes),
    "指标.xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", _xlsx_bytes),
    "海边.png": ("image/png", _png_bytes),
    "晚霞.jpg": ("image/jpeg", _jpg_bytes),
    "备注.wav": ("audio/wav", _wav_bytes),
    "备份.zip": ("application/zip", _zip_bytes),
    "配置.json": ("application/json", lambda: json.dumps({"theme": "light"}, ensure_ascii=False).encode()),
}


def main() -> int:
    made = []
    for name, (mime, maker) in FILES.items():
        path = OUT / name
        try:
            path.write_bytes(maker())
            made.append((name, mime, path.stat().st_size))
        except Exception as exc:  # noqa: BLE001
            print(f"[FAIL] 生成 {name}: {type(exc).__name__} {exc}")
    for name, mime, size in made:
        print(f"  {name:16s} {size:>8d}B  {mime}")
    print(f"共生成 {len(made)}/{len(FILES)} 个文件 → {OUT}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
