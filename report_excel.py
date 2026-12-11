"""
report_excel.py — Xuất báo cáo tuần ra file Excel (.xlsx) kèm biểu đồ
═══════════════════════════════════════════════════════════════════════════
Đầu vào: learning.week_stats(...) (+ văn bản báo cáo của quan sát viên nếu đã viết).
Các trang tính:
  • "Theo ngày"   bảng 7 ngày (ngồi đúng / ngồi sai / tổng phút, điểm TB) + 2 biểu đồ:
                  cột chồng thời gian ngồi đúng–sai, đường điểm tư thế TB (hai biểu đồ riêng, không hai trục)
  • "Lỗi tư thế"  số lần bị nhắc theo từng lỗi + biểu đồ cột ngang
  • "Phiên học"   kết quả từng phiên hẹn giờ + biểu đồ (nếu có phiên)
  • "Cảnh báo sai" các tình huống người dùng ghi lại (nếu có)
  • "Báo cáo"     văn bản báo cáo tuần (nếu có)
Biểu đồ phải đọc được trên Excel 2016: tiêu đề / chú giải KHÔNG đè lên vùng vẽ (overlay = 0), lưới xám nhạt,
trục số nguyên, có nhãn số liệu; đặt dưới bảng và không đóng băng ô (đóng băng sẽ cắt ngang biểu đồ).
Không gọi mạng; chỉ cần openpyxl.
"""

import math
from datetime import date, datetime
from io import BytesIO

from openpyxl import Workbook
from openpyxl.chart import BarChart, LineChart, Reference
from openpyxl.chart.axis import ChartLines
from openpyxl.chart.label import DataLabelList
from openpyxl.chart.shapes import GraphicalProperties
from openpyxl.drawing.line import LineProperties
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


def _polish(chart, top: float | None = None):
    """Chỉnh biểu đồ cho Excel hiển thị đúng: không đè chữ, lưới nhạt, trục số nguyên."""
    chart.title.overlay = False
    chart.roundedCorners = False
    if chart.legend is not None:
        chart.legend.position = "b"
        chart.legend.overlay = False
    chart.x_axis.delete = chart.y_axis.delete = False
    chart.y_axis.majorGridlines = ChartLines(
        spPr=GraphicalProperties(ln=LineProperties(solidFill="E3E6EA", w=6350)))
    chart.y_axis.number_format = "0"
    chart.y_axis.scaling.min = 0
    if top is not None:
        step = max(1, next(k * 10 ** e for e in range(6) for k in (1, 2, 5) if k * 10 ** e >= top / 5))
        chart.y_axis.majorUnit = step
        chart.y_axis.scaling.max = step * (math.floor(top / step) + 1)     # luôn chừa chỗ cho nhãn số


def _labels(series, pos: str | None = None):
    """Hiện số ngay trên biểu đồ để chèn thẳng vào bài báo cáo."""
    d = DataLabelList()
    d.showVal = True
    d.showSerName = d.showCatName = d.showLegendKey = d.showPercent = False
    if pos:
        d.dLblPos = pos
    series.dLbls = d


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
            if c in (3, 4):
                cell.number_format = "0;;;"                # ngày không ngồi → không in số 0 đè lên trục biểu đồ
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
    if not rows:
        return

    cats = Reference(ws, min_col=1, min_row=head + 1, max_row=last)

    bar = BarChart()
    bar.type = "col"
    bar.grouping = "stacked"
    bar.overlap = 100
    bar.gapWidth = 80
    bar.title = "Thời gian ngồi mỗi ngày (phút)"
    bar.add_data(Reference(ws, min_col=3, max_col=4, min_row=head, max_row=last), titles_from_data=True)
    bar.set_categories(cats)
    _style_series(bar.series[0], COLOR_GOOD)
    _style_series(bar.series[1], COLOR_BAD)
    for s in bar.series:
        _labels(s)
    _polish(bar, max(r["total"] for r in rows) or 4)
    bar.height, bar.width = 8.5, 18
    ws.add_chart(bar, f"A{tot + 2}")

    line = LineChart()
    line.title = "Điểm tư thế trung bình mỗi ngày"
    line.add_data(Reference(ws, min_col=6, min_row=head, max_row=last), titles_from_data=True)
    line.set_categories(cats)
    _style_series(line.series[0], COLOR_GOOD, line=True)
    line.legend = None                                         # một chuỗi: tiêu đề đã gọi tên
    _labels(line.series[0], "t")
    _polish(line)
    line.y_axis.scaling.max = 100
    line.y_axis.majorUnit = 20
    line.height, line.width = 7.5, 18
    ws.add_chart(line, f"A{tot + 21}")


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
    ws.column_dimensions["A"].width = 40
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
    _labels(bar.series[0], "outEnd")
    _polish(bar)
    bar.x_axis.scaling.orientation = "maxMin"      # nhiều lần nhất nằm trên cùng
    bar.y_axis.delete = True                       # đã có số ở đầu thanh
    bar.y_axis.majorGridlines = None
    bar.height, bar.width = max(5.0, 1.1 * len(items) + 2), 16
    ws.add_chart(bar, f"A{len(items) + 6}")


def _hm(ts) -> str:
    from learning import LOCAL_TZ
    return datetime.fromtimestamp(float(ts), LOCAL_TZ).strftime("%H:%M %d/%m")


def _session_sheet(wb: Workbook, sessions: list[dict]):
    ws = wb.create_sheet("Phiên học")
    _title(ws, "Kết quả từng phiên học", "Mỗi dòng là một lần hẹn giờ, phiên cũ ở trên")
    _header(ws, 4, ["Phiên", "Bắt đầu", "Thời gian học (phút)", "Số lần cảnh báo",
                    "Tư thế cần cải thiện nhiều nhất", "Thời gian tư thế cần chú ý (phút)", "Điểm TB"])
    rows = list(reversed(sessions))
    for i, s in enumerate(rows, 5):
        vals = [f"P{i - 4}", _hm(s["started"]), round(s["elapsed_sec"] / 60, 1), s["alerts"],
                s.get("top_error") or "Không có", round(s["attention_sec"] / 60, 1), s.get("avg_score")]
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=i, column=c, value=v)
            cell.border = BOX
            cell.alignment = Alignment(horizontal="center")
    for col, w in zip("ABCDEFG", (8, 14, 15, 13, 30, 20, 10)):
        ws.column_dimensions[col].width = w
    ws.row_dimensions[4].height = 34
    last = 4 + len(rows)
    cats = Reference(ws, min_col=1, min_row=5, max_row=last)
    for k, (col, title, color) in enumerate(((3, "Thời gian học mỗi phiên (phút)", COLOR_GOOD),
                                             (6, "Thời gian tư thế cần chú ý mỗi phiên (phút)", COLOR_BAD),
                                             (4, "Số lần cảnh báo mỗi phiên", COLOR_BAD))):
        bar = BarChart()
        bar.type = "col"
        bar.gapWidth = 80
        bar.title = title
        bar.add_data(Reference(ws, min_col=col, min_row=4, max_row=last), titles_from_data=True)
        bar.set_categories(cats)
        bar.legend = None
        _style_series(bar.series[0], color)
        _labels(bar.series[0], "outEnd")
        _polish(bar, max(float(ws.cell(row=r, column=col).value or 0) for r in range(5, last + 1)) or 4)
        bar.height, bar.width = 7, 18
        ws.add_chart(bar, f"A{last + 2 + k * 15}")


def _false_sheet(wb: Workbook, items: list[dict]):
    ws = wb.create_sheet("Cảnh báo sai")
    _title(ws, "Tình huống nhận diện sai / cảnh báo không hợp lý", f"{len(items)} tình huống đã ghi")
    _header(ws, 4, ["Thời điểm", "Loại", "Nội dung"])
    for i, r in enumerate(items, 5):
        for c, v in enumerate((_hm(r["ts"]), r["kind_name"], r["text"]), 1):
            cell = ws.cell(row=i, column=c, value=v)
            cell.data_type = "s" if isinstance(v, str) else cell.data_type    # chữ người dùng gõ, không phải công thức
            cell.border = BOX
            cell.alignment = Alignment(wrap_text=True, vertical="top")
    for col, w in zip("ABC", (16, 26, 80)):
        ws.column_dimensions[col].width = w


def _report_sheet(wb: Workbook, stats: dict, report: str):
    ws = wb.create_sheet("Báo cáo")
    _title(ws, "Báo cáo tuần của quan sát viên", stats.get("label", ""))
    ws.column_dimensions["A"].width = 110
    r = 4
    for para in report.strip().split("\n"):
        cell = ws.cell(row=r, column=1, value=para)
        cell.alignment = Alignment(wrap_text=True, vertical="top")
        if para[:2].rstrip(".").isdigit():
            cell.font = Font(bold=True, color=INK)
        r += 1


def build_weekly_xlsx(stats: dict, report: str = "", sessions: list | None = None,
                      false_reports: list | None = None) -> bytes:
    wb = Workbook()
    _daily_sheet(wb, stats)
    _error_sheet(wb, stats)
    if sessions:
        _session_sheet(wb, sessions)
    if false_reports:
        _false_sheet(wb, false_reports)
    if (report or "").strip():
        _report_sheet(wb, stats, report)
    buf = BytesIO()
    wb.save(buf)
    return buf.getvalue()


def filename(week: str) -> str:
    return f"bao-cao-tu-the-{week}.xlsx"
