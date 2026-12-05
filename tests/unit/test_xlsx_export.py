from io import BytesIO
from xml.etree import ElementTree
from zipfile import ZipFile

from tawar.application.services.xlsx_export import build_xlsx


def test_xlsx_export_is_a_valid_inline_string_workbook() -> None:
    data = build_xlsx(
        ["Producto", "Observación"],
        [["=HYPERLINK(\"https://example.invalid\")", "Bebidas & snacks"]],
    )
    with ZipFile(BytesIO(data)) as archive:
        assert set(archive.namelist()) == {
            "[Content_Types].xml",
            "_rels/.rels",
            "xl/workbook.xml",
            "xl/_rels/workbook.xml.rels",
            "xl/worksheets/sheet1.xml",
        }
        sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
    namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    cells = sheet.findall(".//x:c", namespace)
    assert len(cells) == 4
    assert all(cell.attrib.get("t") == "inlineStr" for cell in cells)
    assert "=HYPERLINK" in "".join(sheet.itertext())
