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


def pdf(out, project, areas, metadata):
    from reportlab.lib import colors
    from reportlab.lib.styles import getSampleStyleSheet
    from reportlab.platypus import Image as PDFImage, LongTable, Paragraph, SimpleDocTemplate, Spacer, TableStyle, PageBreak

    styles = getSampleStyleSheet()
    styles["Title"].textColor = colors.HexColor("#" + GREEN)
    p = lambda value, style="BodyText": Paragraph(escape(str(value)), styles[style])
    content = [p("Laporan inventaris kelapa sawit", "Title"), p(project["name"], "Heading2"),
               p(metadata), p(NOTE), Spacer(1, 16)]
    table = LongTable([[p(label) for label in HEADERS]] +
                      [[p("–" if item is None else item) for item in row] for row in rows(areas)],
                      colWidths=(65, 92, 82, 82, 110), repeatRows=1)
    table.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#AFD6C5")),
                               ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#" + MINT)]),
                               ("VALIGN", (0, 0), (-1, -1), "TOP")]))
    content.append(table)
    for area, view in areas:
        picture = preview(area, view)
        ratio = min(440 / picture.width, 450 / picture.height)
        buf = BytesIO()
        picture.save(buf, "JPEG", quality=84)
        buf.seek(0)
        content.extend([PageBreak(), p(area.area["name"], "Heading1"), p(", ".join(area.area.get("source_files", []))),
                        p(f'{len(view["points"])} pohon | Kuning: model | Hijau: koreksi | Biru: jalur'), Spacer(1, 16),
                        PDFImage(buf, width=picture.width * ratio, height=picture.height * ratio)])
    SimpleDocTemplate(out, title="CrownTrace - Laporan inventaris", author="CrownTrace").build(content)


def document(out, project, areas, metadata):
    from docx import Document
    from docx.shared import Inches, RGBColor

    word = Document()
    word.styles["Title"].font.color.rgb = RGBColor.from_string(GREEN)
    word.core_properties.title = "CrownTrace | Laporan inventaris"
    word.add_heading("Laporan inventaris kelapa sawit", 0)
    word.add_heading(project["name"], 1)
    word.add_paragraph(metadata)
    word.add_paragraph(NOTE)
    table = word.add_table(rows=1, cols=len(HEADERS))
    table.style = "Light Shading Accent 3"
    for cell, label in zip(table.rows[0].cells, HEADERS):
        cell.text = label
    for values in rows(areas):
        for cell, value in zip(table.add_row().cells, values):
            cell.text = "–" if value is None else str(value)
    for area, view in areas:
        word.add_page_break()
        word.add_heading(area.area["name"], 1)
        word.add_paragraph(", ".join(area.area.get("source_files", [])))
        word.add_paragraph(f'{len(view["points"])} pohon | Kuning: model | Hijau: koreksi | Biru: jalur')
        image = preview(area, view)
        buf = BytesIO()
        image.save(buf, "JPEG", quality=84)
        buf.seek(0)
        word.add_picture(buf, width=Inches(min(6, 6 * image.width / image.height)))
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
