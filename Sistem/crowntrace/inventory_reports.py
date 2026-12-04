"""Downloads from the same corrected census snapshot used by the workspace."""
from collections import Counter
from io import BytesIO
import json
from xml.sax.saxutils import escape
from zipfile import ZipFile, ZIP_DEFLATED

from PIL import Image, ImageDraw

from .inventory import geo_transform, read

GREEN = "173E34"
MINT = "E7F1E8"
NOTE = ("Jumlah adalah hasil interpretasi citra dan koreksi pengguna. Foto yang tidak dapat "
        "diselaraskan dilaporkan per area. Jumlah antararea belum tentu mewakili pohon unik.")
HEADERS = ("Area", "Blok", "Deteksi awal area", "Pohon tercatat", "Jenis peta")


def rows(areas):
    for area, result in areas:
        counts = Counter(row.get("block") or ("Di luar blok" if result["blocks"] else "Seluruh area") for row in result["points"])
        for block in result["blocks"]:
            counts.setdefault(block["name"], 0)
        if not counts:
            counts["Seluruh area"] = 0
        for index, (block, amount) in enumerate(sorted(counts.items())):
            yield (area.area["name"], block, result["original_count"] if index == 0 else None,
                   amount, "Geografis" if area.area["mode"] == "geotiff" else "Relatif / piksel")


def factual_note(project, results):
    counts = Counter(item["status"] for item in project["files"])
    pending = len(project["files"]) - sum(counts[k] for k in ("done", "duplicate", "error"))
    incomplete = " Hasil masih diperbarui." if pending or project["status"] in {"queued", "running", "mapping", "pausing"} else ""
    unresolved = sum(result["unresolved"] for _, result in results)
    review = f" {unresolved} koreksi perlu ditinjau setelah susun ulang peta." if unresolved else ""
    return (f'{counts["done"]} berkas diproses | {counts["duplicate"]} duplikat | '
            f'{counts["error"]} gagal | {pending} belum selesai.{incomplete}{review}')


def preview(area, view):
    with Image.open(area.image) as source:
        image = source.convert("RGB")
    image.thumbnail((1000, 660), Image.Resampling.LANCZOS)
    sx, sy = image.width / area.width, image.height / area.height
    draw = ImageDraw.Draw(image)
    for road in view["roads"]:
        draw.line([(x * sx, y * sy) for x, y in road["path"]], fill="#72dfff", width=3)
    for row in view["points"]:
        x, y = row["center"]
        x, y = x * sx, y * sy
        color = "#b5ffaf" if row["source"] == "manual" else "#fff088"
        draw.ellipse((x - 3, y - 3, x + 3, y + 3), fill=color, outline="#183831")
    return image


def spreadsheet(out, project, areas, metadata):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.utils import get_column_letter

    work = Workbook()
    summary = work.active
    summary.title = "Rekap sensus"
    summary.append(["CrownTrace | " + project["name"]])
    summary.append([metadata])
    summary.append([NOTE])
    for row in range(1, 4):
        summary.merge_cells(start_row=row, start_column=1, end_row=row, end_column=len(HEADERS))
        summary.cell(row, 1).alignment = Alignment(wrap_text=True, vertical="center")
        summary.row_dimensions[row].height = 29
    summary["A1"].font = Font(size=18, bold=True, color=GREEN)
    summary.append(HEADERS)
    for values in rows(areas):
        summary.append(values)
    markers = work.create_sheet("Titik pohon")
    markers.append(["Area", "ID", "Blok", "Sumber", "Skor model", "X (piksel)", "Y (piksel)", "Bujur", "Lintang"])
    for area, result in areas:
        transform = geo_transform(area) if area.geo else None
        for point in result["points"]:
            x, y = point["center"]
            lon, lat = transform(x, y) if transform else point.get("coordinates", (None, None))
            markers.append([area.area["name"], point["id"], point["block"], point["source"], point.get("score"), x, y, lon, lat])
    for sheet, heading in ((summary, 4), (markers, 1)):
        sheet.freeze_panes = f"A{heading + 1}"
        sheet.print_title_rows = f"1:{heading}"
        sheet.oddHeader.left.text = "CrownTrace | Inventaris kelapa sawit"
        sheet.oddFooter.right.text = "Halaman &P"
        sheet.auto_filter.ref = f"A{heading}:{get_column_letter(sheet.max_column)}{sheet.max_row}"
        for column in range(1, sheet.max_column + 1):
            sheet.column_dimensions[get_column_letter(column)].width = 26 if column < 5 else 20
        for row in sheet.iter_rows():
            for cell in row:
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                if cell.row == heading:
                    cell.fill = PatternFill("solid", fgColor=GREEN)
                    cell.font = Font(bold=True, color="FFFFFF")
                elif cell.row > heading and cell.row % 2 == 0:
                    cell.fill = PatternFill("solid", fgColor=MINT)
    work.save(out)


def overview(project, areas):
    return (
        ("Catatan pohon", sum(len(view["points"]) for _, view in areas)),
        ("Area terpetakan", len(areas)),
        ("Citra diproses", sum(item["status"] == "done" for item in project["files"])),
    )


def number(value):
    return f"{value:,}".replace(",", ".")


def pdf(out, project, areas, metadata):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import Image as PDFImage, LongTable, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle, PageBreak

    green = colors.HexColor("#" + GREEN)
    mint = colors.HexColor("#" + MINT)
    ink = colors.HexColor("#18352C")
    muted = colors.HexColor("#4D665B")
    rule = colors.HexColor("#D4E2D7")
    margin = 46
    width = A4[0] - 2 * margin
    styles = {
        "title": ParagraphStyle("Title", fontName="Helvetica-Bold", fontSize=29, leading=32, textColor=green, spaceAfter=10),
        "section": ParagraphStyle("Section", fontName="Helvetica-Bold", fontSize=18, leading=22, textColor=green, spaceAfter=9, keepWithNext=True),
        "body": ParagraphStyle("Body", fontSize=10, leading=15, textColor=ink, spaceAfter=7),
        "caption": ParagraphStyle("Caption", fontSize=9, leading=13, textColor=muted, spaceAfter=6),
        "table": ParagraphStyle("Table body", fontSize=9, leading=12, textColor=ink),
        "heading": ParagraphStyle("Table heading", fontName="Helvetica-Bold", fontSize=9, leading=12, textColor=colors.white),
        "metric": ParagraphStyle("Metric number", fontName="Helvetica-Bold", fontSize=22, leading=26, textColor=green),
    }

    def p(value, style="body"):
        return Paragraph(escape(str(value)), styles[style])

    def page_frame(canvas, doc):
        page_width, page_height = doc.pagesize
        canvas.setFillColor(green)
        canvas.rect(0, page_height - 66, page_width, 66, fill=1, stroke=0)
        canvas.setFillColor(colors.HexColor("#DFF3AC"))
        canvas.roundRect(margin, page_height - 46, 25, 25, 7, fill=1, stroke=0)
        canvas.setStrokeColor(green)
        canvas.setLineWidth(1.3)
        x, y = margin + 12.5, page_height - 34
        canvas.line(x, y - 7, x, y + 3)
        canvas.bezier(x - 7, y, x - 5, y + 5, x - 2, y + 5, x, y + 3)
        canvas.bezier(x, y + 3, x + 2, y + 5, x + 5, y + 5, x + 7, y)
        canvas.setFillColor(colors.white)
        canvas.setFont("Helvetica-Bold", 14)
        canvas.drawString(margin + 33, page_height - 37, "CrownTrace")
        canvas.setFillColor(mint)
        canvas.setFont("Helvetica", 9)
        canvas.drawRightString(page_width - margin, page_height - 36, "INVENTARIS KELAPA SAWIT")
        canvas.setStrokeColor(rule)
        canvas.line(margin, 46, page_width - margin, 46)
        canvas.setFillColor(muted)
        canvas.setFont("Helvetica", 9)
        canvas.drawString(margin, 32, "CrownTrace / WebGIS inventaris")
        canvas.drawRightString(page_width - margin, 32, f"Halaman {doc.page}")

    metrics = Table([[[p(number(value), "metric"), p(label, "caption")] for label, value in overview(project, areas)]],
                    colWidths=[width / 3] * 3)
    metrics.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (0, 0), colors.HexColor("#FFF0D7")),
        ("BACKGROUND", (1, 0), (1, 0), colors.HexColor("#E4EFFB")),
        ("BACKGROUND", (2, 0), (2, 0), colors.HexColor("#ECE8F8")),
        ("INNERGRID", (0, 0), (-1, -1), 2, colors.white),
        ("LEFTPADDING", (0, 0), (-1, -1), 14), ("TOPPADDING", (0, 0), (-1, -1), 12),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 9),
    ]))
    table = LongTable([[p(label, "heading") for label in HEADERS]] +
                      [[p("—" if item is None else number(item) if isinstance(item, int) else item, "table")
                        for item in row] for row in rows(areas)],
                      colWidths=[width * fraction for fraction in (.19, .22, .19, .18, .22)], repeatRows=1)
    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), green),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, mint]),
        ("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("TOPPADDING", (0, 0), (-1, -1), 7), ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
    ]))
    content = [p("Laporan inventaris", "title"), p(project["name"], "section"), p(metadata, "caption"),
               Spacer(1, 8), metrics, Spacer(1, 13), p(NOTE, "caption"), Spacer(1, 8),
               p("Rekap area dan blok", "section"), table]
    for index, (area, view) in enumerate(areas, 1):
        picture = preview(area, view)
        ratio = min(width / picture.width, 435 / picture.height)
        buf = BytesIO()
        picture.save(buf, "JPEG", quality=86)
        buf.seek(0)
        mode = "Peta berkoordinat" if area.geo else "Peta relatif / piksel"
        content.extend([
            PageBreak(), p(f"Peta area {index} dari {len(areas)}", "caption"),
            p(area.area["name"], "section"), p(f'{number(len(view["points"]))} pohon tercatat · {mode}'),
            p("Kuning: deteksi model   •   Hijau: koreksi manual   •   Biru: jalur", "caption"),
            Spacer(1, 9), PDFImage(buf, width=picture.width * ratio, height=picture.height * ratio),
            Spacer(1, 9), p("Citra sumber"),
            p(", ".join(area.area.get("source_files", [])) or "—", "caption"),
        ])
    doc = SimpleDocTemplate(out, pagesize=A4, leftMargin=margin - 6, rightMargin=margin - 6,
                            topMargin=88, bottomMargin=60, title="CrownTrace - Laporan inventaris", author="CrownTrace")
    doc.build(content, onFirstPage=page_frame, onLaterPages=page_frame)


def document(out, project, areas, metadata):
    from docx import Document
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Inches, Pt, RGBColor

    word = Document()
    section = word.sections[0]
    section.left_margin = section.right_margin = Inches(.77)
    section.top_margin = section.bottom_margin = Inches(.83)
    word.styles["Normal"].font.name = "Calibri"
    word.styles["Normal"].font.size = Pt(11)
    for name in ("Title", "Heading 1", "Heading 2"):
        word.styles[name].font.color.rgb = RGBColor.from_string(GREEN)
    word.core_properties.title = "CrownTrace | Laporan inventaris"

    def decorate(text, color=GREEN, size=10):
        text.font.color.rgb = RGBColor.from_string(color)
        text.font.size = Pt(size)
        return text

    def fill(cell, color):
        shading = OxmlElement("w:shd")
        shading.set(qn("w:fill"), color)
        cell._tc.get_or_add_tcPr().append(shading)

    header = section.header.paragraphs[0]
    header.style = "Header"
    decorate(header.add_run("CrownTrace"), size=15).bold = True
    decorate(header.add_run("   /   INVENTARIS KELAPA SAWIT"), "4D665B")
    footer = section.footer.paragraphs[0]
    footer.alignment = WD_ALIGN_PARAGRAPH.RIGHT
    decorate(footer.add_run("CrownTrace  /  Halaman "), "4D665B")
    page_field = OxmlElement("w:fldSimple")
    page_field.set(qn("w:instr"), "PAGE")
    footer._p.append(page_field)

    word.add_heading("Laporan inventaris", 0)
    word.add_heading(project["name"], 1)
    word.add_paragraph(metadata)
    metrics = word.add_paragraph()
    colors = ("83511C", "244F78", "594B83")
    for index, ((label, value), color) in enumerate(zip(overview(project, areas), colors)):
        if index:
            metrics.add_run("   ·   ")
        decorate(metrics.add_run(f"{number(value)} {label.lower()}"), color, 11).bold = True
    word.add_paragraph(NOTE)
    word.add_heading("Rekap area dan blok", 2)
    table = word.add_table(rows=1, cols=len(HEADERS))
    table.style = "Light Shading Accent 3"
    table.rows[0]._tr.get_or_add_trPr().append(OxmlElement("w:tblHeader"))
    for cell, label in zip(table.rows[0].cells, HEADERS):
        fill(cell, GREEN)
        decorate(cell.paragraphs[0].add_run(label), "FFFFFF").bold = True
    for values in rows(areas):
        for cell, value in zip(table.add_row().cells, values):
            cell.text = "—" if value is None else str(value)
    for index, (area, view) in enumerate(areas, 1):
        word.add_page_break()
        word.add_paragraph(f"Peta area {index} dari {len(areas)}")
        word.add_heading(area.area["name"], 1)
        word.add_paragraph(f'{number(len(view["points"]))} pohon tercatat')
        word.add_paragraph("Kuning: deteksi model • Hijau: koreksi manual • Biru: jalur")
        image = preview(area, view)
        buf = BytesIO()
        image.save(buf, "JPEG", quality=84)
        buf.seek(0)
        word.add_picture(buf, width=Inches(min(6, 5.8 * image.width / image.height)))
        word.add_heading("Citra sumber", 2)
        word.add_paragraph(", ".join(area.area.get("source_files", [])) or "—")
    word.save(out)


def feature(kind, coords, **props):
    return {"type": "Feature", "geometry": {"type": kind, "coordinates": coords}, "properties": props}


def layers(out, areas):
    with ZipFile(out, "w", ZIP_DEFLATED) as bundle:
        bundle.writestr("Baca.txt", NOTE + "\nWGS84: GeoJSON untuk GIS. Piksel: JSON relatif terhadap citra area, tanpa koordinat GPS."
                        "\nmask-model.png menampilkan keluaran segmentasi awal. Gunakan layer piksel untuk marker yang sudah dikoreksi.")
        for index, (area, view) in enumerate(areas, 1):
            prefix = f"Area-{index}/"
            def save(name, payload):
                bundle.writestr(prefix + name, json.dumps(payload, ensure_ascii=False, allow_nan=False))
            if area.geo:
                gps = geo_transform(area)
                points = [feature("Point", gps(*p["center"]), id=p["id"], block=p["block"], source=p["source"])
                          for p in view["points"]]
                roads = [feature("LineString", [gps(*p) for p in line["path"]], id=line["id"]) for line in view["roads"]]
                blocks = [feature("MultiPolygon", [[[gps(*p) for p in ring] for ring in poly] for poly in b["polygons"]],
                                  name=b["name"]) for b in view["blocks"]]
                crowns = []
                for point in view["points"]:
                    if point.get("rings"):
                        crowns.append(feature("Polygon", [[gps(*xy) for xy in ring] for ring in point["rings"]], id=point["id"]))
                for name, items in (("pohon", points), ("jalan", roads), ("blok", blocks), ("tajuk", crowns)):
                    save(name + ".geojson", {"type": "FeatureCollection", "features": items})
            else:
                save("layer-piksel.json", {"coordinate_unit": "pixel", **view})
                masks = area.image.with_name("crowns.png")
                if masks.is_file():
                    bundle.write(masks, prefix + "mask-model.png")
            buf = BytesIO()
            preview(area, view).save(buf, "JPEG", quality=88)
            bundle.writestr(prefix + "peta-hasil.jpg", buf.getvalue())


def build(project, areas, fmt):
    results = [(area, area.view(project)) for area in areas]
    metadata = factual_note(project, results)
    output = BytesIO()
    if fmt == "layers":
        layers(output, results)
        return output.getvalue(), "application/zip", "CrownTrace-layer.zip"
    writers = {
        "xlsx": (spreadsheet, "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"),
        "docx": (document, "application/vnd.openxmlformats-officedocument.wordprocessingml.document"),
        "pdf": (pdf, "application/pdf"),
    }
    writer, mime = writers[fmt]
    writer(output, project, results, metadata)
    return output.getvalue(), mime, f"CrownTrace-inventaris.{fmt}"
