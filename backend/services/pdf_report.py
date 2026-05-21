from datetime import datetime
from html import escape
from io import BytesIO
from typing import Any, Dict, Iterable, List


def _require_reportlab():
    try:
        from reportlab.lib import colors
        from reportlab.lib.enums import TA_CENTER
        from reportlab.lib.pagesizes import A4
        from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
        from reportlab.lib.units import mm
        from reportlab.pdfbase import pdfmetrics
        from reportlab.pdfbase.cidfonts import UnicodeCIDFont
        from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
    except ModuleNotFoundError as exc:
        raise RuntimeError("PDF导出依赖 reportlab 未安装，请先执行：python3 -m pip install -r backend/requirements.txt") from exc

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    return {
        "colors": colors,
        "TA_CENTER": TA_CENTER,
        "A4": A4,
        "ParagraphStyle": ParagraphStyle,
        "getSampleStyleSheet": getSampleStyleSheet,
        "mm": mm,
        "Paragraph": Paragraph,
        "SimpleDocTemplate": SimpleDocTemplate,
        "Spacer": Spacer,
        "Table": Table,
        "TableStyle": TableStyle,
    }


def _p(text: Any, style: Any, paragraph_cls: Any) -> Any:
    value = escape("" if text is None else str(text)).replace("\n", "<br/>")
    return paragraph_cls(value, style)


def _first_items(items: Iterable[Dict[str, Any]], limit: int = 20) -> List[Dict[str, Any]]:
    return list(items or [])[:limit]


def build_compliance_pdf(payload: Dict[str, Any]) -> bytes:
    rl = _require_reportlab()
    colors = rl["colors"]
    mm = rl["mm"]
    Paragraph = rl["Paragraph"]
    SimpleDocTemplate = rl["SimpleDocTemplate"]
    Spacer = rl["Spacer"]
    Table = rl["Table"]
    TableStyle = rl["TableStyle"]

    report = payload.get("report") or payload.get("detect") or {}
    doc_stats = payload.get("doc_stats") or {}
    title = payload.get("title") or "隐私政策合规检测报告"
    generated_at = payload.get("generated_at") or datetime.now().strftime("%Y-%m-%d %H:%M")

    styles = rl["getSampleStyleSheet"]()
    normal = styles["Normal"]
    normal.fontName = "STSong-Light"
    normal.fontSize = 10
    normal.leading = 16

    title_style = rl["ParagraphStyle"](
        "ReportTitle",
        parent=normal,
        fontName="STSong-Light",
        fontSize=20,
        leading=28,
        alignment=rl["TA_CENTER"],
        textColor=colors.HexColor("#0f172a"),
        spaceAfter=8,
    )
    subtitle_style = rl["ParagraphStyle"](
        "Subtitle",
        parent=normal,
        fontName="STSong-Light",
        fontSize=9,
        leading=14,
        alignment=rl["TA_CENTER"],
        textColor=colors.HexColor("#64748b"),
        spaceAfter=14,
    )
    section_style = rl["ParagraphStyle"](
        "Section",
        parent=normal,
        fontName="STSong-Light",
        fontSize=14,
        leading=20,
        textColor=colors.HexColor("#1d4ed8"),
        spaceBefore=12,
        spaceAfter=8,
    )
    small_style = rl["ParagraphStyle"](
        "Small",
        parent=normal,
        fontName="STSong-Light",
        fontSize=8,
        leading=12,
        textColor=colors.HexColor("#475569"),
    )
    cell_style = rl["ParagraphStyle"](
        "Cell",
        parent=normal,
        fontName="STSong-Light",
        fontSize=8,
        leading=12,
        wordWrap="CJK",
    )
    header_style = rl["ParagraphStyle"](
        "HeaderCell",
        parent=cell_style,
        fontName="STSong-Light",
        fontSize=8,
        leading=12,
        textColor=colors.white,
    )

    buffer = BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=rl["A4"],
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=18 * mm,
        bottomMargin=16 * mm,
        title=title,
    )

    def table(rows: List[List[Any]], widths: List[Any], header: bool = True) -> Any:
        data = []
        for row_index, row in enumerate(rows):
            style = header_style if header and row_index == 0 else cell_style
            data.append([_p(cell, style, Paragraph) for cell in row])
        tbl = Table(data, colWidths=widths, repeatRows=1 if header else 0, hAlign="LEFT")
        commands = [
            ("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#cbd5e1")),
            ("INNERGRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#e2e8f0")),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 7),
            ("RIGHTPADDING", (0, 0), (-1, -1), 7),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ]
        if header:
            commands.append(("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#2563eb")))
        tbl.setStyle(TableStyle(commands))
        return tbl

    summary = report.get("summary") or {}
    missing = _first_items((report.get("integrity") or {}).get("missing"), 30)
    hard = _first_items((report.get("readability") or {}).get("hard"), 30)
    ambiguity = _first_items((report.get("ambiguity") or {}).get("items"), 30)

    story: List[Any] = [
        _p(title, title_style, Paragraph),
        _p(f"生成时间：{generated_at}", subtitle_style, Paragraph),
        table(
            [
                ["完整性评分", "可读性评分", "模糊性评分", "章节数", "条款数", "字符数"],
                [
                    summary.get("integrity", 0),
                    summary.get("readability", 0),
                    summary.get("ambiguity", 0),
                    doc_stats.get("chapters", "-"),
                    doc_stats.get("clauses", "-"),
                    doc_stats.get("chars", "-"),
                ],
            ],
            [26 * mm, 26 * mm, 26 * mm, 22 * mm, 22 * mm, 24 * mm],
        ),
        Spacer(1, 8),
        _p("报告摘要", section_style, Paragraph),
        _p(
            f"本报告按完整性、可读性、模糊性三个维度汇总检测结果。当前识别缺失要点 {len((report.get('integrity') or {}).get('missing') or [])} 项，难读段落 {len((report.get('readability') or {}).get('hard') or [])} 项，模糊表达 {len((report.get('ambiguity') or {}).get('items') or [])} 项。",
            normal,
            Paragraph,
        ),
    ]

    story.extend([_p("完整性缺失要点", section_style, Paragraph)])
    if missing:
        story.append(table(
            [["要点", "级别", "建议补充位置"]] + [[i.get("key", ""), i.get("severity", ""), i.get("suggest", "")] for i in missing],
            [42 * mm, 22 * mm, 88 * mm],
        ))
    else:
        story.append(_p("未发现明显完整性缺失项。", normal, Paragraph))

    story.extend([_p("可读性问题", section_style, Paragraph)])
    if hard:
        story.append(table(
            [["位置", "分值", "原因", "修改建议"]] + [[i.get("path", ""), i.get("score", ""), i.get("reason", ""), i.get("suggest", "")] for i in hard],
            [42 * mm, 16 * mm, 42 * mm, 52 * mm],
        ))
    else:
        story.append(_p("未发现明显难读段落。", normal, Paragraph))

    story.extend([_p("模糊表达", section_style, Paragraph)])
    if ambiguity:
        story.append(table(
            [["位置", "表达", "类型", "修改建议"]] + [[i.get("path", ""), i.get("text", ""), i.get("type", ""), i.get("suggest", "")] for i in ambiguity],
            [42 * mm, 28 * mm, 22 * mm, 60 * mm],
        ))
    else:
        story.append(_p("未发现明显模糊表达。", normal, Paragraph))

    story.append(Spacer(1, 8))
    story.append(_p("注：表格最多展示前 30 条问题，完整结构化数据可通过 JSON 导出留档。", small_style, Paragraph))

    def footer(canvas: Any, doc_obj: Any) -> None:
        canvas.saveState()
        canvas.setFont("STSong-Light", 8)
        canvas.setFillColor(colors.HexColor("#64748b"))
        canvas.drawString(18 * mm, 9 * mm, "隐私政策合规检测报告")
        canvas.drawRightString(192 * mm, 9 * mm, f"第 {doc_obj.page} 页")
        canvas.restoreState()

    doc.build(story, onFirstPage=footer, onLaterPages=footer)
    return buffer.getvalue()
