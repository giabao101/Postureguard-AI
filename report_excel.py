"""
report_excel.py — Xuất báo cáo tuần ra file Excel (.xlsx) kèm biểu đồ
═══════════════════════════════════════════════════════════════════════════
Đầu vào: learning.week_stats(...) (+ văn bản báo cáo của quan sát viên nếu đã viết).
Ba trang tính:
  • "Theo ngày"   bảng 7 ngày (ngồi đúng / ngồi sai / tổng phút, điểm TB) + 2 biểu đồ:
                  cột chồng thời gian ngồi đúng–sai, đường điểm tư thế TB (hai biểu đồ riêng, không hai trục)
  • "Lỗi tư thế"  số lần bị nhắc theo từng lỗi + biểu đồ cột ngang
  • "Báo cáo"     văn bản báo cáo tuần (nếu có)
Không gọi mạng; chỉ cần openpyxl.
"""

from datetime import date
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

WEEKDAYS = ["Thứ Hai", "Thứ Ba", "Thứ Tư", "Thứ Năm", "Thứ Sáu", "Thứ Bảy", "Chủ nhật"]
# Màu dữ liệu (nền trắng của Excel): ngồi đúng = xanh dương, ngồi sai = cam, điểm TB = xanh dương
COLOR_GOOD = "257DE0"
COLOR_BAD = "F47230"
INK = "191919"
INK_2 = "666666"
HEAD_FILL = PatternFill("solid", fgColor="EFF4FB")
THIN = Side(style="thin", color="D9D9D9")
BOX = Border(left=THIN, right=THIN, top=THIN, bottom=THIN)


def daily_rows(stats: dict) -> list[dict]:
    """7 dòng theo ngày: ngồi đúng = tổng − ngồi sai (không âm)."""
    out = []
    for i, d in enumerate((stats.get("posture") or {}).get("daily") or []):
        total = int(d.get("minutes") or 0)
        bad = min(int(d.get("bad_minutes") or 0), total)
        y, m, dd = (int(x) for x in d["day"].split("-"))
        out.append({"day": d["day"], "label": f"{dd:02d}/{m:02d}",
                    "weekday": WEEKDAYS[date(y, m, dd).weekday()] if i < 7 else "",
                    "total": total, "good": total - bad, "bad": bad, "avg_score": d.get("avg_score")})
    return out


def _title(ws, text: str, sub: str):
    ws["A1"] = text
    ws["A1"].font = Font(size=14, bold=True, color=INK)
    ws["A2"] = sub
    ws["A2"].font = Font(size=10, color=INK_2)


def _header(ws, row: int, names: list[str]):
    for c, name in enumerate(names, 1):
        cell = ws.cell(row=row, column=c, value=name)
        cell.font = Font(bold=True, color=INK)
        cell.fill = HEAD_FILL
        cell.border = BOX
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)


def _style_series(series, color: str, line: bool = False):
    if line:
        series.graphicalProperties.line.solidFill = color
        series.graphicalProperties.line.width = 25400          # 2 pt
        series.marker.symbol = "circle"
        series.marker.size = 7
        series.marker.graphicalProperties.solidFill = color
        series.marker.graphicalProperties.line.solidFill = "FFFFFF"
        series.smooth = False
    else:
        series.graphicalProperties.solidFill = color
        series.graphicalProperties.line.solidFill = "FFFFFF"   # khe sáng giữa hai khối chồng


def _daily_sheet(wb: Workbook, stats: dict):
    ws = wb.active
    ws.title = "Theo ngày"
    p = stats.get("posture") or {}
    _title(ws, f"Báo cáo tư thế — {stats.get('label', stats.get('week', ''))}",
           f"Ngồi {p.get('present_minutes', 0)} phút · điểm TB "
           f"{p.get('avg_score') if p.get('avg_score') is not None else '--'} · ngồi sai {p.get('bad_minutes', 0)} phút "
           f"· bị nhắc {p.get('alerts', 0)} lần")
    head = 4
    _header(ws, head, ["Ngày", "Thứ", "Ngồi đúng (phút)", "Ngồi sai (phút)", "Tổng thời gian ngồi (phút)",
                       "Điểm tư thế TB (0–100)"])
    rows = daily_rows(stats)
    for i, r in enumerate(rows, head + 1):
        vals = [r["label"], r["weekday"], r["good"], r["bad"], r["total"], r["avg_score"]]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=c, value=v)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="center")
    last = head + len(rows)
    tot = last + 1
    ws.cell(row=tot, column=1, value="Cả tuần").font = Font(bold=True)
    ws.cell(row=tot, column=2, value="")
    for col in (3, 4, 5):
        L = get_column_letter(col)
        ws.cell(row=tot, column=col, value=f"=SUM({L}{head + 1}:{L}{last})").font = Font(bold=True)
    ws.cell(row=tot, column=6, value=p.get("avg_score")).font = Font(bold=True)
    for c in range(1, 7):
        ws.cell(row=tot, column=c).border = BOX
        ws.cell(row=tot, column=c).alignment = Alignment(horizontal="center")
    for col, w in zip("ABCDEF", (10, 11, 15, 15, 18, 18)):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[head].height = 32
    ws.freeze_panes = ws.cell(row=head + 1, column=1)
    if not rows:
        return

    cats = Reference(ws, min_col=1, min_row=head + 1, max_row=last)

    bar = BarChart()
    bar.type = "col"
    bar.grouping = "stacked"
    bar.overlap = 100
    bar.gapWidth = 80
    bar.title = "Thời gian ngồi mỗi ngày (phút)"
    bar.y_axis.title = "Phút"
    bar.y_axis.majorGridlines.spPr = None
    bar.add_data(Reference(ws, min_col=3, max_col=4, min_row=head, max_row=last), titles_from_data=True)
    bar.set_categories(cats)
    _style_series(bar.series[0], COLOR_GOOD)
    _style_series(bar.series[1], COLOR_BAD)
    bar.legend.position = "b"
    bar.height, bar.width = 8.5, 17
    bar.x_axis.delete = False
    bar.y_axis.delete = False
    ws.add_chart(bar, f"H{head}")

    line = LineChart()
    line.title = "Điểm tư thế trung bình mỗi ngày"
    line.y_axis.title = "Điểm"
    line.y_axis.scaling.min = 0
    line.y_axis.scaling.max = 100
    line.y_axis.majorUnit = 20
    line.add_data(Reference(ws, min_col=6, min_row=head, max_row=last), titles_from_data=True)
    line.set_categories(cats)
    _style_series(line.series[0], COLOR_GOOD, line=True)
    line.legend = None                                         # một chuỗi: tiêu đề đã gọi tên
    line.height, line.width = 7.5, 17
    line.x_axis.delete = False
    line.y_axis.delete = False
    ws.add_chart(line, f"H{head + 18}")


def _error_sheet(wb: Workbook, stats: dict):
    from posture_memory import VIETNAMESE_ERROR_NAMES as N
    ws = wb.create_sheet("Lỗi tư thế")
    counts = (stats.get("posture") or {}).get("error_counts") or {}
    _title(ws, "Số lần bị nhắc theo lỗi tư thế", stats.get("label", ""))
    _header(ws, 4, ["Lỗi tư thế", "Số lần"])
    items = sorted(counts.items(), key=lambda kv: -int(kv[1] or 0))
    for i, (code, n) in enumerate(items, 5):
        name = str(N.get(code, code))
        ws.cell(row=i, column=1, value=name[:1].upper() + name[1:]).border = BOX
        c = ws.cell(row=i, column=2, value=int(n or 0))
        c.border = BOX
        c.alignment = Alignment(horizontal="center")
    ws.column_dimensions["A"].width = 30
    ws.column_dimensions["B"].width = 10
    if not items:
        ws.cell(row=5, column=1, value="Tuần này chưa bị nhắc lần nào.")
        return
    bar = BarChart()
    bar.type = "bar"
    bar.title = "Số lần bị nhắc"
    bar.add_data(Reference(ws, min_col=2, min_row=4, max_row=4 + len(items)), titles_from_data=True)
    bar.set_categories(Reference(ws, min_col=1, min_row=5, max_row=4 + len(items)))
    _style_series(bar.series[0], COLOR_GOOD)
    bar.legend = None
    bar.gapWidth = 60
    bar.height, bar.width = max(5.0, 1.1 * len(items) + 2), 15
    bar.x_axis.delete = False
    bar.y_axis.delete = False
    ws.add_chart(bar, "D4")


def _report_sheet(wb: Workbook, stats: dict, report: str):
    ws = wb.create_sheet("Báo cáo")
    _title(ws, "Báo cáo tuần của quan sát viên", stats.get("label", ""))
    ws.column_dimensions["A"].width = 110
    text = (report or "").strip() or 'Chưa có báo cáo — bấm "Viết báo cáo tuần này" trên dashboard.'
    r = 4
    for para in text.split("\n"):
        cell = ws.cell(row=r, column=1, value=para)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if para[:2].rstrip(".").isdigit():
            cell.font = Font(bold=True, color=INK)
        r += 1


def build_weekly_xlsx(stats: dict, report: str = "") -> bytes:
    wb = Workbook()
    _daily_sheet(wb, stats)
    _error_sheet(wb, stats)
    _report_sheet(wb, stats, report)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def filename(week: str) -> str:
    return f"bao-cao-tu-the-{week}.xlsx"
