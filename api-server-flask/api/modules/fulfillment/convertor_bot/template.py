# -*- encoding: utf-8 -*-
"""
The Excel the bot posts for a photo order: fill-in columns on the left, the order photo
on the right. A group member downloads it, fills Part No / Quantity, and sends the same
file back; the bot maps it to the order by the ORD number in the FILE NAME
("ORD-000423 - Dealer name.xlsx"). The number is also written inside the file (cell F1
and the workbook properties), so a renamed file can still be matched.

The filled file goes through dms.parse_part_convertor() like any other sheet, so the
header row must stay in row 1 of the first sheet.
"""

import re
from io import BytesIO

import openpyxl
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from api.shared.logging import get_logger

logger = get_logger(__name__)

XLSX_MIME = 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'
HEADERS = ['Part No', 'Quantity', 'Description / Part Name', 'MRP (₹)']
COL_WIDTHS = [22, 11, 38, 12, 3, 14]
FILL_ROWS = 60
PHOTO_WIDTH_PX = 640
PHOTO_MAX_EDGE = 1600          # stored size; keeps the file small on a phone link
ORD_RE = re.compile(r'\bORD[\s\-_#:.]*0*(\d{1,9})\b', re.IGNORECASE)


def safe_dealer_name(name, limit=60):
    """Dealer name reduced to what a file name can hold on Windows, Android and iOS."""
    s = re.sub(r'[\\/:*?"<>|\x00-\x1f]+', ' ', str(name or ''))
    s = re.sub(r'\s+', ' ', s).strip(' .-')
    return s[:limit].rstrip(' .-')


def file_name_for(order_number, dealer_name):
    """Order number first: phones truncate long names and append ' (1)' to duplicates."""
    dealer = safe_dealer_name(dealer_name)
    return f"{order_number} - {dealer}.xlsx" if dealer else f"{order_number}.xlsx"


def _prepare_photo(photo_bytes):
    """Photo -> (JPEG BytesIO, width, height) upright and downscaled, or None when Pillow
    cannot decode it (HEIC from some phones)."""
    try:
        from PIL import Image, ImageOps
        im = Image.open(BytesIO(photo_bytes))
        im = ImageOps.exif_transpose(im)
        if im.mode not in ('RGB', 'L'):
            im = im.convert('RGB')
        im.thumbnail((PHOTO_MAX_EDGE, PHOTO_MAX_EDGE))
        out = BytesIO()
        im.save(out, format='JPEG', quality=85)
        out.seek(0)
        return out, im.width, im.height
    except Exception as e:  # noqa: BLE001 — any undecodable image takes the fallback
        logger.warning("wa bot: order photo could not be embedded in the Excel (%s)", e)
        return None


def build_template(order_number, dealer_name, photo_bytes, note=None):
    """-> (xlsx bytes, photo_embedded: bool)."""
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = 'Order'

    thin = Side(style='thin', color='BFBFBF')
    border = Border(top=thin, left=thin, bottom=thin, right=thin)
    for i, w in enumerate(COL_WIDTHS, 1):
        ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

    for i, h in enumerate(HEADERS, 1):
        c = ws.cell(row=1, column=i, value=h)
        c.font = Font(bold=True, color='FFFFFF')
        c.fill = PatternFill('solid', fgColor='1F4E78')
        c.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[1].height = 22
    for r in range(1, FILL_ROWS + 2):
        for col in range(1, len(HEADERS) + 1):
            ws.cell(row=r, column=col).border = border
        if r > 1:
            ws.cell(row=r, column=1).number_format = '@'     # part numbers stay text

    ws['F1'] = f"{order_number}  |  {dealer_name or ''}".rstrip(' |')
    ws['F1'].font = Font(bold=True, size=12)
    ws['F2'] = ('Fill Part No and Quantity on the left. Do not rename this file. '
                'Send it back in the group.')
    ws['F2'].font = Font(italic=True, color='7F7F7F')
    if note:
        ws['F3'] = str(note)[:500]
        ws['F3'].font = Font(bold=True, color='C00000')
    ws.freeze_panes = 'A2'

    wb.properties.title = order_number
    wb.properties.keywords = order_number

    embedded = False
    photo = _prepare_photo(photo_bytes) if photo_bytes else None
    if photo:
        from openpyxl.drawing.image import Image as XlImage
        stream, w, h = photo
        img = XlImage(stream)
        img.width = PHOTO_WIDTH_PX
        img.height = int(PHOTO_WIDTH_PX * h / w) if w else PHOTO_WIDTH_PX
        ws.add_image(img, 'F5')
        embedded = True
    else:
        ws['F5'] = 'The photo is sent as a separate file with this message.'

    out = BytesIO()
    wb.save(out)
    return out.getvalue(), embedded


def order_number_in_file(file_bytes):
    """The ORD number written inside a template (properties, then row 1), as an int, or
    None. Lets a renamed file still find its order."""
    try:
        wb = openpyxl.load_workbook(BytesIO(file_bytes), read_only=True)
    except Exception:  # noqa: BLE001
        return None
    try:
        texts = [wb.properties.keywords, wb.properties.title]
        ws = wb.worksheets[0] if wb.worksheets else None
        if ws is not None:
            for row in ws.iter_rows(min_row=1, max_row=1, values_only=True):
                texts.extend(row)
        for t in texts:
            nums = {int(m) for m in ORD_RE.findall(str(t or ''))}
            if len(nums) == 1:
                return nums.pop()
    finally:
        wb.close()
    return None
