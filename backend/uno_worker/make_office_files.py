"""Rebuild the document templates and the fictional samples: /usr/bin/python3 uno_worker/make_office_files.py"""

import os
from pathlib import Path

import uno
from com.sun.star.awt import Point, Size
from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK

from operations import STYLES
from worker import STORE_FILTERS, Office, _prop

REPO = Path(__file__).resolve().parents[2]
TEMPLATES = REPO / "backend" / "office_templates"
SAMPLES = REPO / "samples"

LETTER = [
    ("body", "{{sender_name}}"), ("body", "{{sender_address}}"), ("body", ""),
    ("body", "{{recipient_name}}"), ("body", "{{date}}"), ("body", ""),
    ("heading2", "Subject: {{subject}}"), ("body", "Dear {{recipient_name}},"),
    ("body", "{{message}}"), ("body", "Yours sincerely,"), ("body", "{{sender_name}}"),
]
AGENDA = [
    ("title", "{{meeting_title}}"), ("body", "Date: {{date}}"), ("body", "Place: {{place}}"),
    ("heading1", "Participants"), ("body", "{{participants}}"),
    ("heading1", "Topics"), ("body", "{{topics}}"),
    ("heading1", "Decisions"), ("body", "To be completed during the meeting."),
]
REPORT = [
    ("title", "{{title}}"), ("body", "Prepared by {{author}}, {{date}}"),
    ("heading1", "Summary"), ("body", "{{summary}}"),
    ("heading1", "Findings"), ("body", "Write the findings here."),
    ("heading1", "Recommendations"), ("body", "Write the recommendations here."),
]
PROPOSAL = [
    ("title", "Community library digitisation proposal"),
    ("body", "Prepared by the fictional Bonanjo Reading Association."),
    ("heading1", "Background"),
    ("body", "The library has got a lot of old books and it is a big problem because people cant find them "
             "and also the books are getting damaged by the humidity which is bad."),
    ("body", "She go to the library every week and she have noticed that the catalogue are incomplete."),
    ("heading1", "Objectives"),
    ("body", "We will scan two thousand books in twelve months and publish a searchable catalogue."),
    ("body", "Volunteers will be trained to handle fragile documents."),
    ("heading1", "Budget"),
    ("body", "The total cost is estimated at 3,500,000 CFA francs, mostly for scanners and storage."),
]


def _new(office, kind):
    return office._desktop.loadComponentFromURL(f"private:factory/{kind}", "_blank", 0, (_prop("Hidden", True),))


def _save(document, path, format_name):
    path.parent.mkdir(exist_ok=True)
    document.storeToURL(uno.systemPathToFileUrl(str(path)), (_prop("FilterName", STORE_FILTERS[format_name]),))
    print(path.relative_to(REPO))


def writer(office, content, *targets, bold=None):
    document = _new(office, "swriter")
    text = document.Text
    cursor = text.createTextCursor()
    for number, (style, value) in enumerate(content):
        if number:
            text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        cursor.ParaStyleName = STYLES[style]
        text.insertString(cursor, value, False)
    if bold:
        search = document.createSearchDescriptor()
        search.SearchString = bold
        document.findFirst(search).CharWeight = 150.0
    for path in targets:
        _save(document, path, path.suffix[1:])
    document.close(True)


def calc(office, path):
    document = _new(office, "scalc")
    sheet = document.Sheets.getByIndex(0)
    sheet.Name = "Budget"
    sheet.getCellRangeByName("A1:B4").setDataArray(
        (("Item", "Cost (CFA)"), ("Scanners bought for the project", 2100000), ("Storage", 900000), ("Training", 500000))
    )
    sheet.getCellRangeByName("A5").String = "Total"
    sheet.getCellRangeByName("B5").Formula = "=SUM(B2:B4)"
    _save(document, path, "ods")
    document.close(True)


def impress(office, path):
    document = _new(office, "simpress")
    page = document.DrawPages.getByIndex(0)
    for value, top, height in (
        ("Library digitisation", 2000, 2500),
        ("We want to scan the books because they are old and people cant find them.", 6000, 5000),
    ):
        shape = document.createInstance("com.sun.star.drawing.TextShape")
        shape.Position, shape.Size = Point(2000, top), Size(22000, height)
        page.add(shape)
        shape.String = value
    _save(document, path, "odp")
    document.close(True)


if __name__ == "__main__":
    if os.getpgid(0) != os.getpid():
        os.setpgid(0, 0)
    with Office() as office:
        writer(office, LETTER, TEMPLATES / "letter.odt")
        writer(office, AGENDA, TEMPLATES / "agenda.odt")
        writer(office, REPORT, TEMPLATES / "report.odt")
        writer(office, PROPOSAL, SAMPLES / "proposal.odt", SAMPLES / "proposal.docx", bold="two thousand books")
        calc(office, SAMPLES / "budget.ods")
        impress(office, SAMPLES / "presentation.odp")
