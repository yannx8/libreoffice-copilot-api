"""The fixed list of changes the API can make to a document. Nothing outside OPERATIONS can run."""

import hashlib

import uno
from com.sun.star.style.NumberingType import ARABIC
from com.sun.star.table.CellContentType import TEXT as CELL_TEXT
from com.sun.star.text.ControlCharacter import PARAGRAPH_BREAK
from com.sun.star.text.PageNumberType import CURRENT

# Styles a user may apply: API name -> LibreOffice style name.
STYLES = {
    "body": "Text body",
    "title": "Title",
    "heading1": "Heading 1",
    "heading2": "Heading 2",
    "heading3": "Heading 3",
    "quotation": "Quotations",
}
MAX_BLOCKS = 5000


class OperationError(Exception):
    def __init__(self, code, message):
        super().__init__(message)
        self.code = code
        self.message = message


def text_hash(text):
    return hashlib.sha256(text.encode()).hexdigest()


def is_writer(document):
    return document.supportsService("com.sun.star.text.TextDocument")


def _elements(container):
    enumeration = container.createEnumeration()
    while enumeration.hasMoreElements():
        yield enumeration.nextElement()


def _paragraphs(text):
    return (item for item in _elements(text) if item.supportsService("com.sun.star.text.Paragraph"))


def _block(location, kind, text, style, target, container):
    return {
        "location": location, "kind": kind, "text": text, "style": style,
        "_target": target, "_container": container,
    }


def _writer_blocks(document):
    paragraph = table = 0
    for item in _elements(document.Text):
        if item.supportsService("com.sun.star.text.TextTable"):
            table += 1
            for name in item.CellNames:
                cell = item.getCellByName(name)
                for part in _paragraphs(cell):
                    yield _block(f"Table {table}, {name}", "cell", part.String, part.ParaStyleName, part, cell)
        elif item.supportsService("com.sun.star.text.Paragraph"):
            paragraph += 1
            yield _block(f"Paragraph {paragraph}", "paragraph", item.String, item.ParaStyleName, item, document.Text)


def _calc_blocks(document):
    for sheet in document.Sheets:
        # 1 value, 2 date, 4 text, 16 formula
        for area in sheet.queryContentCells(1 | 2 | 4 | 16).Cells:
            address = area.CellAddress
            name = area.AbsoluteName.rsplit(".", 1)[-1].replace("$", "")
            cell = sheet.getCellByPosition(address.Column, address.Row)
            # Only text is editable: rewriting a number or a formula would change calculations.
            kind = "cell" if cell.Type == CELL_TEXT else "value"
            yield _block(f"{sheet.Name}!{name}", kind, cell.String, None, cell, None)


def _impress_blocks(document):
    for number, page in enumerate(document.DrawPages, start=1):
        for shape_number, shape in enumerate(page, start=1):
            if not shape.supportsService("com.sun.star.drawing.Text") and not hasattr(shape, "createEnumeration"):
                continue
            if getattr(shape, "IsEmptyPresentationObject", False):
                continue
            for part in _paragraphs(shape):
                yield _block(f"Slide {number}, shape {shape_number}", "paragraph", part.String, None, part, shape)


def list_blocks(document):
    if is_writer(document):
        source = _writer_blocks(document)
    elif document.supportsService("com.sun.star.sheet.SpreadsheetDocument"):
        source = _calc_blocks(document)
    elif document.supportsService("com.sun.star.presentation.PresentationDocument"):
        source = _impress_blocks(document)
    else:
        raise OperationError("UNREADABLE_DOCUMENT", "This is not a text document, spreadsheet or presentation")
    blocks = []
    for block in source:
        if len(blocks) == MAX_BLOCKS:
            raise OperationError("DOCUMENT_TOO_LARGE", f"The document has more than {MAX_BLOCKS} text blocks")
        blocks.append({"index": len(blocks), **block})
    return blocks


def public(blocks):
    return [{key: value for key, value in block.items() if not key.startswith("_")} for block in blocks]


def _find(document, operation, blocks=None):
    """The block the user saw: same position and same text, or the only block with that text."""
    blocks = blocks if blocks is not None else list_blocks(document)
    index, expected = operation["blockIndex"], operation["blockHash"]
    if index < len(blocks) and text_hash(blocks[index]["text"]) == expected:
        return blocks[index]
    same_text = [block for block in blocks if text_hash(block["text"]) == expected]
    if len(same_text) == 1:
        return same_text[0]
    raise OperationError("STALE", "The text has changed since this proposal was made")


def _write(text, cursor, value):
    """In UNO a "\\n" is a line break inside the paragraph, so real paragraphs are inserted one by one."""
    first, *others = value.split("\n")
    cursor.setString(first)
    cursor.collapseToEnd()
    for part in others:
        text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        text.insertString(cursor, part, False)


def _select(cursor, expected):
    """Extend the cursor over `expected`, or refuse if the document holds something else there."""
    # Writer moves by character and Impress by UTF-16 unit, so read the selection back until it is long enough.
    while (missing := len(expected) - len(_selected(cursor))) > 0:
        if not cursor.goRight(min(missing, 30000), True):
            break
    if _selected(cursor) != expected:
        raise OperationError("UNSUPPORTED_TEXT", "This text contains elements that cannot be edited safely")


def _selected(cursor):
    return cursor.String.replace("\r\n", "\n")


def _replace_in(block, start, end, value):
    """Replace text[start:end] of a block, leaving the formatting around it alone."""
    target, container, old = block["_target"], block["_container"], block["text"]
    if container is None:  # Calc cell
        block["text"] = old[:start] + value + old[end:]
        target.setString(block["text"])
        return
    cursor = container.createTextCursorByRange(target.Start)
    _select(cursor, old[:start])
    cursor.collapseToEnd()
    _select(cursor, old[start:end])
    _write(container, cursor, value)


def replace_text(document, operation):
    block = _find(document, operation)
    if block["kind"] == "value":
        raise OperationError("NOT_EDITABLE", "Numbers and formulas cannot be edited")
    first, last = operation["start"], operation["end"]
    old, new = block["text"][first:last], operation["text"]
    # Touch only the part that differs, so bold or links elsewhere in the paragraph survive.
    start = 0
    while start < min(len(old), len(new)) and old[start] == new[start]:
        start += 1
    tail = 0
    while tail < min(len(old), len(new)) - start and old[-1 - tail] == new[-1 - tail]:
        tail += 1
    _replace_in(block, first + start, first + len(old) - tail, new[start : len(new) - tail])
    return {"index": block["index"], "location": block["location"]}


def find_replace(document, operation):
    find, count = operation["find"], 0
    for block in list_blocks(document):
        if block["kind"] == "value":
            continue
        # From the end, so earlier positions stay valid.
        position = block["text"].rfind(find)
        while position != -1:
            _replace_in(block, position, position + len(find), operation["replace"])
            count += 1
            position = block["text"].rfind(find, 0, position)
    if "expectedCount" in operation and count != operation["expectedCount"]:
        raise OperationError("STALE", "The number of matches has changed since this proposal was made")
    return {"count": count}


def _paragraph_after(document, operation):
    """Open a new empty paragraph after the chosen block and return a cursor in it."""
    block = _find(document, operation)
    if block["kind"] != "paragraph":
        raise OperationError("NOT_EDITABLE", "Choose a paragraph outside a table")
    text = document.Text
    cursor = text.createTextCursorByRange(block["_target"].End)
    text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
    # The new paragraph copies the previous one, including a direct page break or numbering.
    cursor.setPropertyToDefault("BreakType")
    cursor.setPropertyToDefault("PageDescName")
    cursor.ParaStyleName = STYLES["body"]
    cursor.setAllPropertiesToDefault()
    return text, cursor, block


def insert_paragraphs(document, operation):
    text, cursor, block = _paragraph_after(document, operation)
    for number, part in enumerate(operation["paragraphs"]):
        if number:
            text.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
        cursor.ParaStyleName = STYLES[part["style"]]
        text.insertString(cursor, part["text"], False)
    return {"index": block["index"] + 1, "location": f"after {block['location']}"}


def insert_table(document, operation):
    text, cursor, block = _paragraph_after(document, operation)
    rows = operation["rows"]
    table = document.createInstance("com.sun.star.text.TextTable")
    table.initialize(len(rows), len(rows[0]))
    text.insertTextContent(cursor, table, False)
    table.setDataArray(tuple(tuple(row) for row in rows))
    table.RepeatHeadline = True
    for column in range(len(rows[0])):
        header = table.getCellByPosition(column, 0)
        header_cursor = header.createTextCursor()
        header_cursor.gotoEnd(True)
        header_cursor.CharWeight = 150.0
    return {"index": block["index"] + 1, "location": f"after {block['location']}"}


def apply_style(document, operation):
    block = _find(document, operation)
    if block["kind"] != "paragraph":
        raise OperationError("NOT_EDITABLE", "Choose a paragraph outside a table")
    block["_target"].ParaStyleName = STYLES[operation["style"]]
    return {"index": block["index"], "location": block["location"]}


def insert_page_numbers(document, operation):
    styles = document.StyleFamilies.getByName("PageStyles")
    page_style = styles.getByName(document.Text.createTextCursor().PageStyleName)
    page_style.FooterIsOn = True
    footer = page_style.FooterText
    cursor = footer.createTextCursor()
    cursor.gotoEnd(False)
    if footer.String:
        footer.insertControlCharacter(cursor, PARAGRAPH_BREAK, False)
    cursor.ParaAdjust = uno.Enum("com.sun.star.style.ParagraphAdjust", "CENTER")
    field = document.createInstance("com.sun.star.text.TextField.PageNumber")
    field.NumberingType = ARABIC
    field.SubType = CURRENT
    footer.insertTextContent(cursor, field, False)
    return {"location": "page footer"}


OPERATIONS = {
    "replace_text": replace_text,
    "find_replace": find_replace,
    "insert_paragraphs": insert_paragraphs,
    "insert_table": insert_table,
    "apply_style": apply_style,
    "insert_page_numbers": insert_page_numbers,
}
