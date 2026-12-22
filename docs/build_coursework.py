"""Пояснительная записка к курсовой работе.

Оформление повторяет шаблон пояснительной записки Финансового университета
и требования ГОСТ 7.32–2017: формат А4, Times New Roman 14, поля 30/15/20/20 мм,
интервал 1,5, абзацный отступ 1,25 см, нумерация снизу по центру начиная
с введения. Содержание собрано вручную, с отточием.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from docx import Document
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Mm, Pt, RGBColor

ROOT = Path(__file__).resolve().parents[1]
REPORT_PATH = ROOT / "output" / "report.json"
FIGURES = ROOT / "output" / "figures"
OUT_PATH = ROOT / "Пояснительная_записка.docx"

BLACK = RGBColor(0, 0, 0)
FONT = "Times New Roman"


def pct(value: float) -> str:
    return f"{value * 100:.2f}".replace(".", ",")


def num(value: float, digits: int = 2) -> str:
    return f"{value:.{digits}f}".replace(".", ",")


def money(value: float) -> str:
    whole, fraction = f"{value:.2f}".split(".")
    grouped = f"{int(whole):,}".replace(",", " ")
    return f"{grouped},{fraction}"


class Paper:
    def __init__(self) -> None:
        self.doc = Document()
        self.table_no = 0
        self.figure_no = 0
        self.listing_no = 0
        self._bookmark_id = 0
        self._setup_styles()
        self._setup_section(self.doc.sections[0], numbered=False)

    def _setup_styles(self) -> None:
        normal = self.doc.styles["Normal"]
        normal.font.name = FONT
        normal.font.size = Pt(14)
        normal.font.color.rgb = BLACK
        normal.font.bold = False
        normal.font.italic = False
        self._font_xml(normal.element.get_or_add_rPr())
        pf = normal.paragraph_format
        pf.line_spacing = 1.5
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.first_line_indent = Cm(1.25)
        pf.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        rpr = normal.element.get_or_add_rPr()
        existing = rpr.find(qn("w:lang"))
        if existing is not None:
            rpr.remove(existing)
        language = OxmlElement("w:lang")
        language.set(qn("w:val"), "ru-RU")
        language.set(qn("w:eastAsia"), "ru-RU")
        rpr.append(language)

        for name, level in (("Heading 1", "1"), ("Heading 2", "2")):
            style = self.doc.styles[name]
            style.font.name = FONT
            style.font.size = Pt(14)
            style.font.bold = True
            style.font.color.rgb = BLACK
            style.font.italic = False
            self._font_xml(style.element.get_or_add_rPr())
            pf = style.paragraph_format
            pf.line_spacing = 1.5
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            pf.first_line_indent = Cm(1.25)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
            pf.keep_with_next = True
            pf.page_break_before = False
            ppr = style.element.get_or_add_pPr()
            outline = ppr.find(qn("w:outlineLvl"))
            if outline is None:
                outline = OxmlElement("w:outlineLvl")
                ppr.append(outline)
            outline.set(qn("w:val"), "0" if level == "1" else "1")

        for style_name, left in (("TOC 1", 0), ("TOC 2", 0.75), ("toc 1", 0), ("toc 2", 0.75)):
            try:
                style = self.doc.styles[style_name]
            except KeyError:
                from docx.enum.style import WD_STYLE_TYPE
                style = self.doc.styles.add_style(style_name, WD_STYLE_TYPE.PARAGRAPH)
            style.font.name = FONT
            style.font.size = Pt(14)
            style.font.bold = False
            style.font.color.rgb = BLACK
            self._font_xml(style.element.get_or_add_rPr())
            pf = style.paragraph_format
            pf.line_spacing = 1.5
            pf.space_before = Pt(0)
            pf.space_after = Pt(0)
            pf.left_indent = Cm(left)
            pf.first_line_indent = Cm(0)
            pf.alignment = WD_ALIGN_PARAGRAPH.LEFT
        self._black_hyperlink_style()

    def title_line(self, text, *, size=14, bold=False, align="center", before=0, after=0):
        alignment = {
            "center": WD_ALIGN_PARAGRAPH.CENTER,
            "right": WD_ALIGN_PARAGRAPH.RIGHT,
            "left": WD_ALIGN_PARAGRAPH.LEFT,
        }[align]
        return self._paragraph(
            text, align=alignment, indent=False, size=size, bold=bold,
            before=before / 20, after=after / 20, line=1.0,
        )

    def _font_xml(self, rpr) -> None:
        fonts = rpr.find(qn("w:rFonts"))
        if fonts is None:
            fonts = OxmlElement("w:rFonts")
            rpr.append(fonts)
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(attr), FONT)

    def _setup_section(self, section, numbered: bool) -> None:
        section.page_width = Mm(210)
        section.page_height = Mm(297)
        section.left_margin = Mm(30)
        section.right_margin = Mm(15)
        section.top_margin = Mm(20)
        section.bottom_margin = Mm(20)
        section.header_distance = Cm(1.25)
        section.footer_distance = Cm(1.25)
        section.different_first_page_header_footer = False
        section.header.is_linked_to_previous = False
        section.footer.is_linked_to_previous = False
        self._clear_container(section.header)
        if numbered:
            self._clear_container(section.footer)
            paragraph = section.footer.paragraphs[0]
            paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.0
            self._page_field(paragraph)
            self._page_start(section, 3)
        else:
            self._clear_container(section.footer)
            self._continuous_numbering(section)

    def _clear_container(self, container) -> None:
        for paragraph in container.paragraphs:
            paragraph.clear()
            paragraph.paragraph_format.first_line_indent = Cm(0)

    def _page_start(self, section, start: int) -> None:
        sect = section._sectPr
        node = sect.find(qn("w:pgNumType"))
        if node is None:
            node = OxmlElement("w:pgNumType")
            sect.append(node)
        node.set(qn("w:fmt"), "decimal")
        node.set(qn("w:start"), str(start))

    def _continuous_numbering(self, section) -> None:
        sect = section._sectPr
        node = sect.find(qn("w:pgNumType"))
        if node is None:
            node = OxmlElement("w:pgNumType")
            sect.append(node)
        node.set(qn("w:fmt"), "decimal")
        if qn("w:start") in node.attrib:
            del node.attrib[qn("w:start")]

    def _page_field(self, paragraph) -> None:
        run = paragraph.add_run()
        self._run_font(run, 14, False)
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = " PAGE "
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        run._r.append(begin)
        run._r.append(instr)
        run._r.append(separate)
        run2 = paragraph.add_run()
        self._run_font(run2, 14, False)
        run2._r.append(end)

    def _black_hyperlink_style(self) -> None:
        from docx.enum.style import WD_STYLE_TYPE
        try:
            style = self.doc.styles["Hyperlink"]
        except KeyError:
            style = self.doc.styles.add_style("Hyperlink", WD_STYLE_TYPE.CHARACTER)
        style.font.name = FONT
        style.font.size = Pt(14)
        style.font.color.rgb = BLACK
        style.font.underline = False
        style.font.bold = False
        self._font_xml(style.element.get_or_add_rPr())
        rpr = style.element.get_or_add_rPr()
        color = rpr.find(qn("w:color"))
        if color is None:
            color = OxmlElement("w:color")
            rpr.append(color)
        color.set(qn("w:val"), "000000")
        underline = rpr.find(qn("w:u"))
        if underline is None:
            underline = OxmlElement("w:u")
            rpr.append(underline)
        underline.set(qn("w:val"), "none")

    def _bookmark(self, paragraph, text: str) -> None:
        name = ANCHORS.get(text)
        if name is None:
            return
        self._bookmark_id += 1
        start = OxmlElement("w:bookmarkStart")
        start.set(qn("w:id"), str(self._bookmark_id))
        start.set(qn("w:name"), name)
        end = OxmlElement("w:bookmarkEnd")
        end.set(qn("w:id"), str(self._bookmark_id))
        ppr = paragraph._p.find(qn("w:pPr"))
        if ppr is None:
            paragraph._p.insert(0, start)
        else:
            ppr.addnext(start)
        paragraph._p.append(end)

    def _hyperlink_run(self, link, text: str | None = None, *, tab: bool = False) -> None:
        run = OxmlElement("w:r")
        rpr = OxmlElement("w:rPr")
        style = OxmlElement("w:rStyle")
        style.set(qn("w:val"), "Hyperlink")
        rpr.append(style)
        fonts = OxmlElement("w:rFonts")
        for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
            fonts.set(qn(attr), FONT)
        rpr.append(fonts)
        for tag in ("w:sz", "w:szCs"):
            node = OxmlElement(tag)
            node.set(qn("w:val"), "28")
            rpr.append(node)
        color = OxmlElement("w:color")
        color.set(qn("w:val"), "000000")
        rpr.append(color)
        underline = OxmlElement("w:u")
        underline.set(qn("w:val"), "none")
        rpr.append(underline)
        run.append(rpr)
        if tab:
            run.append(OxmlElement("w:tab"))
        else:
            node = OxmlElement("w:t")
            node.set(qn("xml:space"), "preserve")
            node.text = text
            run.append(node)
        link.append(run)

    def _run_font(self, run, size: int, bold: bool) -> None:
        run.font.name = FONT
        run.font.size = Pt(size)
        run.bold = bold
        run.italic = False
        run.font.color.rgb = BLACK
        self._font_xml(run._r.get_or_add_rPr())

    def _paragraph(self, text, *, align, indent, size=14, bold=False, before=0, after=0,
                   line=1.5, style=None, page_break=False, center_tabs=False):
        paragraph = self.doc.add_paragraph(style=style)
        paragraph.alignment = align
        pf = paragraph.paragraph_format
        pf.line_spacing = line
        pf.space_before = Pt(before)
        pf.space_after = Pt(after)
        pf.first_line_indent = Cm(1.25) if indent else Cm(0)
        pf.page_break_before = page_break
        if text:
            run = paragraph.add_run(text)
            self._run_font(run, size, bold)
        return paragraph

    def body(self, text: str):
        return self._paragraph(text, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=True)

    def center(self, text: str, *, size=14, bold=False, before=0, after=0, line=1.0,
               page_break=False):
        return self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False,
            size=size, bold=bold, before=before, after=after, line=line,
            page_break=page_break,
        )

    def left_note(self, text: str, *, size=12):
        return self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False,
            size=size, bold=False, line=1.0,
        )

    def item(self, text: str):
        paragraph = self._paragraph(text, align=WD_ALIGN_PARAGRAPH.JUSTIFY, indent=False)
        paragraph.paragraph_format.left_indent = Cm(1.25)
        paragraph.paragraph_format.first_line_indent = Cm(0)
        return paragraph

    def structural(self, text: str, *, page_break=False):
        paragraph = self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, bold=True,
            page_break=page_break,
        )
        paragraph.paragraph_format.keep_with_next = True
        self._bookmark(paragraph, text)
        return paragraph

    def section_heading(self, text: str):
        paragraph = self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, bold=True,
            page_break=True,
        )
        paragraph.paragraph_format.keep_with_next = True
        self._bookmark(paragraph, text)
        return paragraph

    def subsection(self, text: str):
        paragraph = self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.LEFT, indent=True, bold=True,
        )
        paragraph.paragraph_format.keep_with_next = True
        self._bookmark(paragraph, text)
        return paragraph

    def caption(self, text: str, *, center=True):
        paragraph = self._paragraph(
            text, align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=6, after=6,
        )
        paragraph.paragraph_format.keep_with_next = True
        return paragraph

    def formula(self, expression: str, number: int):
        self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False)
        table = self.doc.add_table(rows=1, cols=3)
        table.autofit = False
        widths = (2.2, 12.1, 2.2)
        self._set_table_width(table, 16.5)
        self._set_column_widths(table, widths)
        self._nil_table_borders(table)
        values = ("", expression, f"({number})")
        aligns = (
            WD_ALIGN_PARAGRAPH.LEFT,
            WD_ALIGN_PARAGRAPH.CENTER,
            WD_ALIGN_PARAGRAPH.RIGHT,
        )
        for index, (value, align, width) in enumerate(zip(values, aligns, widths)):
            cell = table.rows[0].cells[index]
            cell.width = Cm(width)
            tc_pr = cell._tc.get_or_add_tcPr()
            tc_w = tc_pr.find(qn("w:tcW"))
            if tc_w is None:
                tc_w = OxmlElement("w:tcW")
                tc_pr.append(tc_w)
            tc_w.set(qn("w:type"), "dxa")
            tc_w.set(qn("w:w"), str(int(Cm(width).twips)))
            paragraph = cell.paragraphs[0]
            paragraph.alignment = align
            paragraph.paragraph_format.first_line_indent = Cm(0)
            paragraph.paragraph_format.line_spacing = 1.5
            paragraph.paragraph_format.space_before = Pt(0)
            paragraph.paragraph_format.space_after = Pt(0)
            if value:
                run = paragraph.add_run(value)
                self._run_font(run, 14, False)
        self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False)

    def _nil_table_borders(self, table) -> None:
        tbl_pr = table._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            node = OxmlElement(f"w:{edge}")
            node.set(qn("w:val"), "nil")
            borders.append(node)
        tbl_pr.append(borders)

    def toc_line(self, title: str, page: str, anchor: str):
        paragraph = self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False)
        ppr = paragraph._p.get_or_add_pPr()
        tabs = OxmlElement("w:tabs")
        tab = OxmlElement("w:tab")
        tab.set(qn("w:val"), "right")
        tab.set(qn("w:leader"), "dot")
        tab.set(qn("w:pos"), "9354")
        tabs.append(tab)
        ppr.append(tabs)
        link = OxmlElement("w:hyperlink")
        link.set(qn("w:anchor"), anchor)
        link.set(qn("w:history"), "1")
        self._hyperlink_run(link, title)
        self._hyperlink_run(link, tab=True)
        self._hyperlink_run(link, page)
        paragraph._p.append(link)
        return paragraph

    def where(self, first: str, rest: list[str]):
        self.body("где " + first)
        for line in rest[:-1]:
            self.body(line)
        self.body(rest[-1])

    def listing(self, text: str):
        for line in text.splitlines():
            paragraph = self._paragraph(
                line if line else " ",
                align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, size=10, line=1.0,
            )
            for run in paragraph.runs:
                run.font.name = "Courier New"
                rpr = run._r.get_or_add_rPr()
                fonts = rpr.find(qn("w:rFonts"))
                if fonts is None:
                    fonts = OxmlElement("w:rFonts")
                    rpr.append(fonts)
                for attr in ("w:ascii", "w:hAnsi", "w:cs", "w:eastAsia"):
                    fonts.set(qn(attr), "Courier New")

    def listing_caption(self, title: str):
        self.listing_no += 1
        self.caption(f"Листинг {self.listing_no} — {title}")

    def figure(self, path: Path, title: str):
        self.figure_no += 1
        paragraph = self._paragraph("", align=WD_ALIGN_PARAGRAPH.CENTER, indent=False, before=6)
        run = paragraph.add_run()
        run.add_picture(str(path), width=Cm(15.5))
        paragraph.paragraph_format.keep_with_next = True
        self.caption(f"Рисунок {self.figure_no} — {title}", center=True)

    def table(self, title: str, headers: list[str], rows: list[list[str]], widths: list[float]):
        self.table_no += 1
        self.caption(f"Таблица {self.table_no} — {title}", center=True)
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        self._set_table_width(table, sum(widths))
        self._set_column_widths(table, widths)
        self._borders(table)
        self._cell_margins(table)
        for index, header in enumerate(headers):
            self._cell(table.rows[0].cells[index], header, bold=True, width=widths[index])
        self._repeat_header(table.rows[0])
        for row in rows:
            cells = table.add_row().cells
            for index, value in enumerate(row):
                self._cell(cells[index], value, bold=False, width=widths[index])
            self._dont_split(table.rows[-1])
        self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, line=1.0)
        return table

    def appendix_table(self, number: str, title: str, headers, rows, widths):
        self.caption(f"Таблица {number} — {title}", center=True)
        table = self.doc.add_table(rows=1, cols=len(headers))
        table.alignment = WD_TABLE_ALIGNMENT.CENTER
        table.autofit = False
        self._set_table_width(table, sum(widths))
        self._set_column_widths(table, widths)
        self._borders(table)
        self._cell_margins(table)
        for index, header in enumerate(headers):
            self._cell(table.rows[0].cells[index], header, bold=True, width=widths[index], size=12)
        self._repeat_header(table.rows[0])
        for row in rows:
            cells = table.add_row().cells
            for index, value in enumerate(row):
                self._cell(cells[index], value, bold=False, width=widths[index], size=12)
            self._dont_split(table.rows[-1])
        self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False, line=1.0)

    def _set_table_width(self, table, width_cm: float) -> None:
        tbl = table._tbl
        tbl_pr = tbl.tblPr
        tbl_w = tbl_pr.find(qn("w:tblW"))
        if tbl_w is None:
            tbl_w = OxmlElement("w:tblW")
            tbl_pr.append(tbl_w)
        tbl_w.set(qn("w:type"), "dxa")
        tbl_w.set(qn("w:w"), str(int(Cm(width_cm).twips)))
        jc = tbl_pr.find(qn("w:jc"))
        if jc is None:
            jc = OxmlElement("w:jc")
            tbl_pr.append(jc)
        jc.set(qn("w:val"), "center")

    def _set_column_widths(self, table, widths) -> None:
        tbl = table._tbl
        grid = tbl.find(qn("w:tblGrid"))
        if grid is not None:
            tbl.remove(grid)
        grid = OxmlElement("w:tblGrid")
        tbl.tblPr.addnext(grid)
        for width in widths:
            column = OxmlElement("w:gridCol")
            column.set(qn("w:w"), str(int(Cm(width).twips)))
            grid.append(column)

    def _borders(self, table) -> None:
        tbl_pr = table._tbl.tblPr
        borders = OxmlElement("w:tblBorders")
        for edge in ("top", "left", "bottom", "right", "insideH", "insideV"):
            node = OxmlElement(f"w:{edge}")
            node.set(qn("w:val"), "single")
            node.set(qn("w:sz"), "4")
            node.set(qn("w:space"), "0")
            node.set(qn("w:color"), "000000")
            borders.append(node)
        tbl_pr.append(borders)

    def _cell_margins(self, table) -> None:
        tbl_pr = table._tbl.tblPr
        margins = OxmlElement("w:tblCellMar")
        for name, value in (("top", "40"), ("left", "60"), ("bottom", "40"), ("right", "60")):
            node = OxmlElement(f"w:{name}")
            node.set(qn("w:w"), value)
            node.set(qn("w:type"), "dxa")
            margins.append(node)
        tbl_pr.append(margins)

    def _cell(self, cell, text: str, *, bold: bool, width: float, size: int = 12) -> None:
        cell.width = Cm(width)
        tc = cell._tc
        tc_pr = tc.get_or_add_tcPr()
        tc_w = tc_pr.find(qn("w:tcW"))
        if tc_w is None:
            tc_w = OxmlElement("w:tcW")
            tc_pr.append(tc_w)
        tc_w.set(qn("w:type"), "dxa")
        tc_w.set(qn("w:w"), str(int(Cm(width).twips)))
        paragraph = cell.paragraphs[0]
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.first_line_indent = Cm(0)
        paragraph.paragraph_format.line_spacing = 1.0
        paragraph.paragraph_format.space_before = Pt(0)
        paragraph.paragraph_format.space_after = Pt(0)
        if paragraph.runs:
            paragraph.runs[0].text = text
            run = paragraph.runs[0]
        else:
            run = paragraph.add_run(text)
        self._run_font(run, size, bold)
        if bold:
            shd = OxmlElement("w:shd")
            shd.set(qn("w:val"), "clear")
            shd.set(qn("w:fill"), "F2F2F2")
            tc_pr.append(shd)

    def _repeat_header(self, row) -> None:
        tr_pr = row._tr.get_or_add_trPr()
        mark = OxmlElement("w:tblHeader")
        tr_pr.append(mark)

    def _dont_split(self, row) -> None:
        tr_pr = row._tr.get_or_add_trPr()
        mark = OxmlElement("w:cantSplit")
        tr_pr.append(mark)

    def add_section(self, numbered: bool):
        section = self.doc.add_section(WD_SECTION.NEW_PAGE)
        self._setup_section(section, numbered)
        return section

    def toc(self) -> None:
        paragraph = self._paragraph("", align=WD_ALIGN_PARAGRAPH.LEFT, indent=False)
        run = paragraph.add_run()
        self._run_font(run, 14, False)
        begin = OxmlElement("w:fldChar")
        begin.set(qn("w:fldCharType"), "begin")
        instr = OxmlElement("w:instrText")
        instr.set(qn("xml:space"), "preserve")
        instr.text = r' TOC \o "1-2" \h \z \u '
        separate = OxmlElement("w:fldChar")
        separate.set(qn("w:fldCharType"), "separate")
        run._r.append(begin)
        run._r.append(instr)
        run._r.append(separate)
        placeholder = paragraph.add_run(
            "Откройте документ в Microsoft Word и обновите поле содержания, "
            "если номера страниц не подставились автоматически."
        )
        self._run_font(placeholder, 14, False)
        end_run = paragraph.add_run()
        end = OxmlElement("w:fldChar")
        end.set(qn("w:fldCharType"), "end")
        end_run._r.append(end)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        self.doc.save(path)


def load_report() -> dict:
    if not REPORT_PATH.exists():
        raise SystemExit("Сначала выполните: python -m insurance_dq all")
    return json.loads(REPORT_PATH.read_text(encoding="utf-8"))


def by_id(report: dict) -> dict:
    return {item["rule_id"]: item for item in report["rules"]}


def _check_note_matches_report(report: dict) -> None:
    """Текст записки называет эти числа прямо. Сборка падает, если отчёт уехал."""
    mid = {
        "V-policies-premium", "K-policies-period", "K-policies-status-period",
        "A-policies-age", "K-claims-draft", "K-claims-paid-flag",
        "K-claims-order", "A-claims-sum",
    }
    low = {"C-clients-email", "V-clients-email"}
    found_mid = {item["rule_id"] for item in report["rules"] if item["weight"] == 1.5}
    found_low = {item["rule_id"] for item in report["rules"] if item["weight"] == 0.5}
    if found_mid != mid or found_low != low or len(report["rules"]) != 82:
        raise SystemExit("Каталог правил разошёлся с текстом раздела 2.4")
    scores = {item["title"]: item["score"] for item in report["dimensions"]}
    shortfall = {
        item["title"]: item["weight"] * (1 - item["score"]) for item in report["dimensions"]
    }
    if min(scores, key=scores.get) != "Согласованность":
        raise SystemExit("Наименьшая оценка больше не у согласованности")
    if max(shortfall, key=shortfall.get) != "Согласованность":
        raise SystemExit("Наибольший недобор больше не у согласованности")
    if any(item["checked"] == 0 for item in report["rules"]):
        raise SystemExit("В каталоге есть неприменимое правило, приложение А этого не описывает")


def build() -> None:
    report = load_report()
    _check_note_matches_report(report)
    rules = by_id(report)
    paper = Paper()
    title_page(paper)
    contents_page(paper)
    paper.add_section(numbered=True)
    introduction(paper)
    chapter_one(paper)
    chapter_two(paper, report)
    chapter_three(paper, report, rules)
    conclusion(paper, report)
    sources(paper)
    appendix_rules(paper, report)
    appendix_report(paper)
    appendix_run(paper)
    paper.save(OUT_PATH)
    print(f"Записка записана: {OUT_PATH}")


def title_page(paper: Paper) -> None:
    paper.title_line("Федеральное государственное образовательное бюджетное учреждение")
    paper.title_line("высшего образования")
    paper.title_line("«Финансовый университет при Правительстве Российской Федерации»")
    paper.title_line("(Финансовый университет)", after=360)
    paper.title_line("Кафедра анализа данных и машинного обучения", after=560)
    paper.title_line("Пояснительная записка", size=16, bold=True)
    paper.title_line("к курсовой работе по дисциплине")
    paper.title_line("«Современные технологии программирования»", after=320)
    paper.title_line("на тему:")
    paper.title_line("«Система оценки качества данных", size=16, bold=True, before=120)
    paper.title_line("хранилища страховой компании»", size=16, bold=True, after=720)
    paper.title_line("Выполнила: студентка группы ИД23-1", align="right", before=480)
    paper.title_line("Воронина Е. Д.", align="right", after=240)
    paper.title_line("Научный руководитель: ассистент", align="right")
    paper.title_line("Эбрахим Али", align="right", after=960)
    paper.title_line("Москва — 2026", before=720)


CONTENTS = [
    ("Введение", "ВВЕДЕНИЕ", "3", "h_vvedenie"),
    ("1. Теоретические основы оценки качества данных страхового хранилища", "1. Теоретические основы оценки качества данных страхового хранилища", "6", "h_1"),
    ("1.1. Понятие качества данных и границы оценки", "1.1. Понятие качества данных и границы оценки", "6", "h_11"),
    ("1.2. Измерения и метрики", "1.2. Измерения и метрики", "7", "h_12"),
    ("1.3. Данные страховщика и корпоративное хранилище", "1.3. Данные страховщика и корпоративное хранилище", "8", "h_13"),
    ("1.4. Подходы к оценке", "1.4. Подходы к оценке", "10", "h_14"),
    ("2. Проектирование системы оценки", "2. Проектирование системы оценки", "11", "h_2"),
    ("2.1. Требования к системе", "2.1. Требования к системе", "11", "h_21"),
    ("2.2. Архитектура", "2.2. Архитектура", "11", "h_22"),
    ("2.3. Логическая модель витрин", "2.3. Логическая модель витрин", "12", "h_23"),
    ("2.4. Каталог правил", "2.4. Каталог правил", "13", "h_24"),
    ("2.5. Индекс качества и шлюз допуска", "2.5. Индекс качества и шлюз допуска", "16", "h_25"),
    ("3. Реализация и экспериментальная оценка", "3. Реализация и экспериментальная оценка", "19", "h_3"),
    ("3.1. Средства реализации", "3.1. Средства реализации", "19", "h_31"),
    ("3.2. Алгоритм оценки", "3.2. Алгоритм оценки", "19", "h_32"),
    ("3.3. Контрольный набор", "3.3. Контрольный набор", "21", "h_33"),
    ("3.4. Результаты эксперимента", "3.4. Результаты эксперимента", "22", "h_34"),
    ("3.5. Рекомендации по результатам оценки", "3.5. Рекомендации по результатам оценки", "27", "h_35"),
    ("3.6. Ограничения и направление развития", "3.6. Ограничения и направление развития", "28", "h_36"),
    ("Заключение", "ЗАКЛЮЧЕНИЕ", "30", "h_zakl"),
    ("Список использованных источников", "СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", "32", "h_sources"),
    ("Приложение А. Каталог правил контроля качества", "ПРИЛОЖЕНИЕ А. Каталог правил контроля качества", "34", "h_app_a"),
    ("Приложение Б. Текстовый отчёт программы", "ПРИЛОЖЕНИЕ Б. Текстовый отчёт программы", "39", "h_app_b"),
    ("Приложение В. Порядок запуска и проверки", "ПРИЛОЖЕНИЕ В. Порядок запуска и проверки", "41", "h_app_c"),
]
ANCHORS = {heading: anchor for _title, heading, _page, anchor in CONTENTS}


def contents_page(paper: Paper) -> None:
    paper.center("СОДЕРЖАНИЕ", bold=True, line=1.5, page_break=True)
    for title, _heading, page, anchor in CONTENTS:
        paper.toc_line(title, page, anchor)


def introduction(paper: Paper) -> None:
    paper.structural("ВВЕДЕНИЕ")
    paper.body(
        "Страховая компания принимает решения о тарифе, резерве и выплате не по одной "
        "карточке договора на экране операционной системы, а по показателям, которые "
        "собраны в корпоративном хранилище. В хранилище сходятся учёт договоров, "
        "урегулирование убытков, биллинг и карточка клиента. Ошибка, возникшая на стыке "
        "этих контуров, не видна сотруднику, который работает в одной системе, и становится "
        "видна тогда, когда показатель уже попал в отчёт или в расчёт убыточности."
    )
    paper.body(
        "Качество данных в национальном стандарте определено как степень, в которой данные "
        "удовлетворяют требованиям потребителя [1]. Потребитель данных страховщика — это "
        "актуарий, бухгалтер отчётности, андеррайтер и Банк России как получатель форм. "
        "Одни и те же строки для них годны в разной мере: пустой телефон не мешает расчёту "
        "премии, но мешает урегулированию, а договор без клиента непригоден уже для "
        "соединения витрин."
    )
    paper.body(
        "Управление качеством данных выделено в самостоятельную функцию: у него есть "
        "измерения, правила, владельцы и метрики, а не только разовая чистка перед "
        "внедрением [2]. Для хранилища это означает регулярную оценку выгрузки на дату "
        "среза, а не проверку «на глаз» нескольких договоров."
    )
    paper.body(
        "С 1 января 2026 года страховщики составляют отчётность в порядке надзора и "
        "статистическую отчётность по Указанию Банка России от 30.06.2025 № 7124-У [3]. "
        "Закон Российской Федерации от 27.11.1992 № 4015-1 обязывает страховщика вести "
        "учёт своих операций [4]. Форма, заполненная из витрины с разорванными ссылками "
        "или с премией, которая не сходится с платежами, создаёт регуляторный риск. "
        "Поэтому оценка качества нужна до закрытия периода, а не после замечания к отчёту."
    )
    paper.body(
        "Операционные системы проверяют карточку в момент ввода. Хранилище добавляет "
        "собственные дефекты: повторная загрузка удваивает платёж, опоздание пакета "
        "оставляет договор за границей среза, ссылка на клиента теряется при разной "
        "кодировке идентификатора. Эти дефекты нельзя обнаружить правилами одного окна "
        "ввода. Нужен контроль уже собранной витрины."
    )
    paper.body(
        "Цель работы — разработать систему оценки качества данных хранилища страховой "
        "компании, которая измеряет полноту, достоверность, уникальность, согласованность, "
        "точность и своевременность витрин и сводит измерения в интегральный индекс "
        "качества данных (далее — DQI) вместе с отдельным решением о допуске витрины "
        "к закрытию периода."
    )
    paper.body("Для достижения цели поставлены задачи:")
    paper.item("– проанализировать понятие качества данных и модели его измерения;")
    paper.item("– выделить особенности данных страховщика и требования, которые хранилище предъявляет к этим данным;")
    paper.item("– спроектировать каталог правил, веса измерений и правило допуска витрины;")
    paper.item("– реализовать систему на языке Python;")
    paper.item("– провести эксперимент на контрольном наборе с заранее известными нарушениями и сопоставить индекс с решением о допуске.")
    paper.body(
        "Объект работы — данные корпоративного хранилища страховой компании в составе "
        "витрин клиента, договора, убытка и платежа. Предмет работы — методы и программные "
        "средства оценки качества этих данных."
    )
    paper.body(
        "В работе применены анализ стандартов и литературы, логическое моделирование "
        "витрин, проектирование правил и индекса, программная реализация и эксперимент. "
        "Контрольный набор построен детерминированно: число нарушений по каждому правилу "
        "известно до запуска оценки и проверяется тестом. Это отличает эксперимент от "
        "демонстрации на случайной выборке, где нельзя отделить найденный дефект от "
        "ложного срабатывания."
    )
    paper.body(
        "Практическая значимость состоит в том, что каталог правил и шлюз допуска можно "
        "перенести на регулярную выгрузку хранилища перед сдачей отчётности. Система не "
        "исправляет строки и не выгружает отдельные файлы годных строк. Она определяет "
        "годные и проблемные записи и возвращает владельцу данных идентификаторы "
        "проблемных строк: бизнес-ключ и номер строки исходного файла."
    )
    paper.body(
        "Работа состоит из введения, трёх разделов, заключения, списка использованных "
        "источников и трёх приложений. В первом разделе рассмотрены измерения качества и "
        "состав данных страховщика. Во втором спроектированы архитектура, модель витрин "
        "и индекс. В третьем описаны реализация и результаты эксперимента."
    )


def chapter_one(paper: Paper) -> None:
    paper.section_heading("1. Теоретические основы оценки качества данных страхового хранилища")
    paper.subsection("1.1. Понятие качества данных и границы оценки")
    paper.body(
        "Наиболее цитируемое определение пригодности данных принадлежит Вангу и Стронг: "
        "качество — это пригодность к использованию, а не только совпадение с некоторым "
        "эталоном [5]. Авторы разложили ожидания потребителей на внутренние свойства "
        "(точность, достоверность), контекстные (полнота, своевременность, уместность), "
        "свойства представления и доступность. Для витрины хранилища рабочим оказывается "
        "не весь перечень, а та его часть, которую можно проверить по строкам и связям "
        "без опроса пользователей."
    )
    paper.body(
        "Модель ИСО/МЭК 25012 делит характеристики качества данных на внутренне присущие "
        "и зависящие от системы [6]. Полнота, согласованность, точность и актуальность "
        "относятся к самим данным. Доступность, переносимость и время отклика зависят от "
        "системы хранения. В этой работе оценивается выгрузка, уже извлечённая из "
        "хранилища, поэтому характеристики системы управления базами данных не измеряются. "
        "Оценка отвечает на другой вопрос: можно ли считать показателем то, что лежит "
        "в файле витрины на дату среза."
    )
    paper.body(
        "Батини и Сканнапьеко сводят измерение к доле единиц данных, которые удовлетворяют "
        "заданному требованию [7]. Единицей может быть значение, строка, связь между "
        "строками или группа строк. Такое определение удобно тем, что разные по смыслу "
        "правила получают число одной природы — оценку от нуля до единицы — и дальше "
        "могут быть свёрнуты. Национальный стандарт добавляет к этому четыре принципа: "
        "качество относится к данным, которые участвуют в решении; данные должны быть "
        "уместны в нужном месте и в нужное время; требования задаёт потребитель; повтор "
        "дефекта следует предотвращать, а не только обнаруживать [1]."
    )
    paper.body(
        "Из этих положений следуют границы работы. Не оценивается качество страхового "
        "продукта и не оценивается качество программы, которая ведёт договор. Не "
        "восстанавливается «истинная» премия, если для неё нет второго источника: "
        "точность без эталона заменяется бизнес-правилом, и это ограничение явно "
        "удерживается в каталоге. Не выполняется очистка. Результат оценки — измерение, "
        "перечень ключей и решение, допускается ли витрина к закрытию периода."
    )

    paper.subsection("1.2. Измерения и метрики")
    paper.body(
        "В функции управления качеством данных свод знаний по управлению данными выделяет "
        "измерения, по которым организация договаривается о правилах [2]. Для структурированной "
        "витрины в работе приняты шесть измерений. Они не повторяют дословно все пятнадцать "
        "характеристик ИСО/МЭК 25012 и не покрывают представление и доступность. Их состав "
        "определён тем, что удаётся устойчиво посчитать по четырём таблицам страховщика. "
        "Сопоставление приведено в таблице 1."
    )
    paper.table(
        "Измерения качества, принятые в системе",
        ["Измерение", "Что проверяется", "Пример для страховщика"],
        [
            ["Полнота", "Обязательное поле не пусто", "У клиента заполнено ФИО"],
            ["Достоверность", "Формат, домен, контрольное число", "ИНН проходит проверку разрядов"],
            ["Уникальность", "Ключ не повторяется", "Номер договора встречается один раз"],
            ["Согласованность", "Связи и статусы не противоречат друг другу", "Убыток ссылается на договор"],
            ["Точность", "Значение согласовано с бизнес-правилом", "Страхователю от 18 до 100 лет на дату начала"],
            ["Своевременность", "Данные успевают к дате среза", "Договор загружен в пределах двух суток"],
        ],
        [3.6, 6.2, 6.7],
    )
    paper.body(
        "Достоверность и точность разведены намеренно. Достоверность отвечает на вопрос, "
        "может ли значение вообще существовать: телефон имеет вид «+7» и десять цифр, "
        "код продукта входит в справочник, контрольное число ИНН сходится. Точность "
        "отвечает на вопрос, похоже ли значение на действительное обстоятельство. "
        "Без внешнего эталона действительность недоступна, поэтому точность в системе "
        "приближена правилами предметной области: возраст страхователя, коридор премии, "
        "соразмерность страховой суммы [8]. Коридор премии — это порог регламента "
        "проверки, а не тариф, установленный законом. Строка внутри коридора ещё не "
        "доказана как верная, строка вне коридора подлежит разбору."
    )
    paper.body(
        "Уникальность ключа является условием соединения витрин. Повтор идентификатора "
        "клиента или номера договора делает неоднозначным присоединение убытка и платежа. "
        "В реляционной модели такой повтор запрещён ограничением ключа [9]. В выгрузке "
        "ограничения уже нет: файл может содержать дубль, который база-источник не "
        "пропустила бы. Поэтому уникальность проверяется заново на витрине."
    )
    paper.body(
        "Своевременность в работе тоже двойная. Для карточки клиента это давность "
        "обновления: запись старше года к дате среза считается устаревшей. Для договора, "
        "убытка и платежа это лаг загрузки: витрина должна получить строку в пределах "
        "заданного числа суток после делового события. Путаница этих двух смыслов "
        "завысила бы или занизила одну общую «свежесть». В каталоге они записаны "
        "разными правилами одного измерения."
    )
    paper.body(
        "Метрика правила строится как доля годных единиц среди тех единиц, к которым "
        "правило применимо [7, 10]. Пустой телефон — нарушение полноты и не является "
        "дополнительным нарушением формата. Несуществующий клиент — нарушение ссылки "
        "и не является дополнительно нарушением возраста, потому что дату рождения взять "
        "неоткуда. Два независимых дефекта одной строки, например неверный телефон и "
        "неверный ИНН, учитываются оба. Так оценка не наказывает дважды за одну пустую "
        "ячейку и не прячет второй дефект заполненной строки."
    )

    paper.subsection("1.3. Данные страховщика и корпоративное хранилище")
    paper.body(
        "Классическое хранилище Инмона предметно ориентировано, интегрировано, хранит "
        "историю и не переписывается операционными правками [11]. Подход Кимбалла собирает "
        "показатель вокруг бизнес-процесса в многомерной витрине [12]. Страховщику нужны "
        "оба свойства: единый клиент и договор как исторические сущности и витрина "
        "убыточности как многомерный отчёт. Система оценки не выбирает между этими "
        "архитектурами. Она проверяет выгрузку, которую может отдать и нормализованное "
        "хранилище, и витрина. Состав выгрузки ограничен четырьмя сущностями, без которых "
        "нельзя ответить на четыре вопроса закрытия периода: кто страхователь, действует ли "
        "договор, сошлась ли премия с оплатой и входит ли убыток в покрытие."
    )
    paper.body(
        "Резервы, учёт по МСФО (IFRS) 17 и перестрахование в работу не входят. Их правила "
        "опираются на актуарные модели и на другой набор витрин. Добавление этих контуров "
        "не меняет способ измерения, но расширяет каталог. Граница названа здесь, чтобы "
        "индекс не воспринимался как оценка всей отчётности компании."
    )
    paper.body(
        "Персональные данные клиента должны быть точными и достаточными для цели обработки "
        "[13]. Для страховщика цель включает идентификацию. Федеральный закон от 07.08.2001 "
        "№ 115-ФЗ требует актуальных идентификационных сведений о клиенте, а страховые "
        "организации входят в круг организаций, на которые закон распространяется [14]. "
        "ИНН физического лица по статье 7 указывается при его наличии. Обязательная "
        "заполненность ИНН в каталоге — внутреннее требование модели витрины, а не чтение "
        "закона как обязанности проставить ИНН каждому клиенту. Контрольное число при "
        "этом остаётся полезным: оно не заменяет проверку по государственному реестру, "
        "но отсекает номер, который не мог быть выдан. Паспорт в выгрузке проверяется по "
        "формату серии и номера по той же причине: формальный отказ дешевле, чем анкета "
        "с заведомо битым реквизитом."
    )
    paper.body(
        "Формы Указания № 7124-У связывают одни и те же договоры, премии и выплаты "
        "в разных разрезах [3]. Если в хранилище действующий договор не оплачен, убыток "
        "висит на отсутствующем договоре, а выплата больше заявленной суммы, расхождение "
        "проявится как нестыковка форм, даже когда каждая операционная система по "
        "отдельности выглядит исправной. Типовые дефекты страхового хранилища поэтому "
        "группируются вокруг связей, а не вокруг опечаток в адресе: потерянный клиент, "
        "повтор номера договора, событие вне срока покрытия, премия без платежа, "
        "опоздание пакета к дате среза."
    )

    paper.subsection("1.4. Подходы к оценке")
    paper.body(
        "Практическая оценка складывается из профилирования, правил и сверки [10, 15]. "
        "Профилирование описывает столбец: доля пустых значений, число различных кодов, "
        "крайние даты. Оно не говорит, годится ли строка, но показывает, где правило "
        "вообще имеет смысл. Правила проверяют строку или пару строк. Сверка сопоставляет "
        "агрегаты, в этой работе — сумму успешных платежей по назначению «премия» и "
        "начисленную премию действующего договора."
    )
    paper.body(
        "Олсон отдельно разбирает точность и показывает, что она требует точки отсчёта [8]. "
        "Там, где точки отсчёта нет, честнее назвать правило контролем правдоподобия и не "
        "включать его в измерение с тем же весом, что ссылочная целостность. В каталоге "
        "работы коридор премии имеет вес 1, а ссылка договора на клиента — вес 2."
    )
    paper.body(
        "Проекты улучшения качества данных описывают цикл: определить требование, измерить, "
        "найти причину, исправить процесс, измерить снова [16]. Разрабатываемая система "
        "закрывает определение, измерение и выдачу рекомендации. Исправление остаётся "
        "у владельца операционной системы. Такой разрыв сознательный. Хранилище, которое "
        "само «дописывает» телефон или премию, скрывает дефект источника и делает "
        "следующую оценку несопоставимой с предыдущей."
    )
    paper.body(
        "Носителем проверки выбран файл выгрузки, а не коммерческая платформа качества "
        "данных. Правило является активом компании и должно читаться вместе с пояснением. "
        "Небольшой движок на Python позволяет проследить оценку от маски строки до индекса. "
        "Тот же каталог позже можно перенести в промышленный планировщик. На шаге курсовой "
        "работы важнее доказуемость расчёта, чем число поддерживаемых коннекторов."
    )


def chapter_two(paper: Paper, report: dict) -> None:
    paper.section_heading("2. Проектирование системы оценки")
    paper.subsection("2.1. Требования к системе")
    paper.body(
        "Функциональные требования ограничены контуром измерения. Система читает четыре "
        "витрины, применяет каталог правил, считает оценку правила, оценку измерения и "
        "DQI, формирует перечень блокирующих правил, примеры ключей, текстовый отчёт, "
        "файл JSON и диаграммы. Система не изменяет исходные файлы и не записывает "
        "исправленные значения обратно."
    )
    paper.body(
        "Нефункциональные требования таковы. Расчёт детерминирован: одна и та же выгрузка "
        "даёт те же оценки. Каждое срабатывание объясняется идентификатором правила и "
        "ключом строки. Новое правило добавляется без изменения агрегации. Пороги вынесены "
        "в настройки: дата среза, коридоры премии, допустимый лаг загрузки, целевое "
        "значение DQI и порог критического правила. Отчёт формируется на русском языке."
    )
    paper.body(
        "Вне границ системы остаются подключение к промышленной базе, расписание запуска, "
        "ведение инцидента на владельца данных и юридическая проверка тарифа. Коридоры "
        "премии нельзя читать как требование страхового законодательства. Тридцать суток "
        "на заявление убытка — контрольный срок компании в этом проекте, а не универсальный "
        "срок из правил страхования. Оба порога заменяемы без правки формул."
    )

    paper.subsection("2.2. Архитектура")
    paper.body(
        "Система собрана из шести модулей. Настройки хранят дату среза и пороги. Модуль "
        "контрольных чисел проверяет ИНН и СНИЛС. Модуль оценки загружает витрины и "
        "применяет правила. Модуль отчёта записывает JSON и текст. Модуль диаграмм строит "
        "рисунки для пояснительной записки и для разбора результата. Командная строка "
        "связывает генерацию контрольного набора и оценку. Генератор не входит в контур, "
        "которым проверяли бы боевую выгрузку: он нужен, чтобы у эксперимента был заранее "
        "известный ответ. Поток данных показан на рисунке 1."
    )
    paper.figure(FIGURES / "architecture.png", "Архитектура системы оценки качества данных")
    paper.body(
        "Выгрузка считается уже собранной витриной. Профилирование считает пустые значения "
        "по столбцам и сохраняется в отчёте как справочная часть, а не как замена правилам. "
        "Дальше каждое правило возвращает число проверенных единиц, число нарушений, "
        "вес, измерение и до пяти примеров. Агрегация не смотрит в исходные строки "
        "повторно. Из-за этого формула индекса проверяется отдельно от предметных правил: "
        "тест на контрольном наборе сверяет числа нарушений, а тест индекса сверяет "
        "взвешенную сумму."
    )

    paper.subsection("2.3. Логическая модель витрин")
    paper.body(
        "Модель содержит четыре сущности. Клиент задаётся идентификатором. Договор "
        "ссылается на клиента и имеет номер, продукт, статус, срок, премию, страховую "
        "сумму и объект страхования. Убыток ссылается на договор. Платёж ссылается на "
        "договор и имеет назначение «премия» или «возврат». Состав и ключи приведены "
        "в таблице 2."
    )
    paper.table(
        "Сущности витрин хранилища",
        ["Сущность", "Ключ", "Обязательная связь", "Что сознательно не обязательно"],
        [
            ["Клиент", "client_id", "—", "—"],
            ["Договор", "policy_id, номер", "Клиент", "Объект обязателен для ОСАГО и каско"],
            ["Убыток", "claim_id", "Договор", "Выплата пуста, пока убыток не оплачен и не отклонён"],
            ["Платёж", "payment_id", "Договор", "Неуспешный платёж не входит в оплату премии"],
        ],
        [3.0, 3.6, 4.7, 5.2],
    )
    paper.body(
        "В файлах витрин справочники записаны латинскими кодами. Договор: DRAFT — "
        "черновик, ACTIVE — действует, EXPIRED — истёк, CANCELLED — расторгнут. "
        "Убыток: OPEN — открыт, APPROVED — одобрен, REJECTED — отклонён, PAID — оплачен. "
        "Платёж: SUCCESS — успех, FAILED — отказ, PENDING — ожидание; назначение "
        "PREMIUM — премия, REFUND — возврат. Продукты: OSAGO — ОСАГО, KASKO — каско, "
        "PROPERTY — имущество, LIFE — жизнь, DMS — ДМС. В контрольный набор специально "
        "внесены коды вне справочника: продукт TRAVEL и статус договора HOLD. Такое "
        "значение не исправляется на ближайшее. Оно считается нарушением достоверности, "
        "а правила коридора и страховой суммы к неизвестному продукту не применяются, "
        "чтобы не выдумывать для него порог."
    )
    paper.body(
        "Дата среза контрольного эксперимента — 31 октября 2026 года. Действующим считается "
        "договор, у которого эта дата лежит между началом и окончанием ответственности "
        "включительно. Истёкшим считается договор, у которого окончание раньше даты среза. "
        "Черновик не должен иметь уже наступившую дату начала. Расторгнутый договор по "
        "сроку дополнительно не судится: его статус сам выводит договор из действующего "
        "портфеля."
    )

    paper.subsection("2.4. Каталог правил")
    counts = {item["title"]: item["rules"] for item in report["dimensions"]}
    paper.body(
        f"Каталог содержит {len(report['rules'])} правила. По измерениям они распределены "
        f"так: полнота — {counts['Полнота']}, достоверность — {counts['Достоверность']}, "
        f"уникальность — {counts['Уникальность']}, согласованность — {counts['Согласованность']}, "
        f"точность — {counts['Точность']}, своевременность — {counts['Своевременность']}. "
        "Полный перечень с числом нарушений на контрольном наборе приведён в приложении А."
    )
    paper.body(
        "У правила есть идентификатор, измерение, таблица, вес, условие применимости и "
        "условие годности. Вес 2 назначен тем правилам, нарушение которых либо разрывает "
        "соединение витрин, либо искажает премию, покрытие и выплату, либо портит "
        "идентификационный реквизит. Вес 2 поэтому стоит и на заполненности идентификаторов, "
        "даты рождения, паспорта, ИНН, премии, заявленной суммы и суммы платежа, и на "
        "уникальности ключей, ссылках, сроке покрытия, потолке выплаты, сверке премии, "
        "контрольном числе ИНН и формате паспорта. Восемь правил весят 1,5: положительная "
        "премия, срок и статус договора, возраст страхователя, убыток по черновику, "
        "согласованность выплаты со статусом, порядок дат убытка и заявка в пределах "
        "страховой суммы. Заполненность и формат электронной почты весят 0,5. Остальные "
        "правила весят 1."
    )
    paper.body(
        "Условие применимости важнее длинного текста правила. Формат телефона проверяет "
        "только заполненные номера. Возраст страхователя проверяется, если клиент найден "
        "и обе даты заполнены: неразобранная дата здесь нарушение, а не пропуск. Сверка "
        "премии охватывает действующие договоры с положительной премией. В сумму входят "
        "успешные платежи назначения «премия», из неё вычитаются успешные возвраты. "
        "Неуспешный платёж остаётся в проверке знака суммы и даты, но не создаёт ложную "
        "недоплату. Черновик не входит в сверку оплаты: требовать деньги по договору, "
        "который ещё не вступил в силу, означало бы смешать два разных дефекта."
    )
    paper.body(
        "Отдельно удержано двойное наказание. Заниженная страховая сумма в контрольном "
        "наборе остаётся выше любого заявленного убытка, поэтому правила суммы договора "
        "и суммы убытка не срабатывают на одной и той же ошибке. Сдвиг даты выпуска "
        "сопровождается тем же сдвигом даты платежа, иначе правило даты платежа считало "
        "бы чужое нарушение. Такая изоляция нужна эксперименту. В боевой выгрузке одна "
        "поломка процесса часто задевает несколько правил сразу, и это нормально: каталог "
        "как раз должен показать все задетые требования. Изоляция относится только к "
        "доказательству, что правило ловит свой дефект."
    )
    paper.body(
        "Числовые пороги правдоподобия заданы в настройках и собраны в таблице 3. "
        "Это параметры модели, а не тарифы Банка России и не нормы закона об организации "
        "страхового дела. Нижняя граница отсекает символическую премию, верхняя — значение, "
        "которое для учебного набора уже неправдоподобно. Множитель требует, чтобы страховая "
        "сумма была не ниже премии. Для каско, имущества и жизни он равен пяти: у этих "
        "продуктов покрытие обычно заметно больше взноса. Для ОСАГО и ДМС в модели принята "
        "более тесная связь суммы и премии, поэтому множитель равен единице."
    )
    paper.table(
        "Параметры коридора премии и страховой суммы",
        ["Продукт", "Коридор премии, руб.", "Множитель страховой суммы"],
        [
            ["ОСАГО", "1 500–60 000", "1"],
            ["Каско", "10 000–500 000", "5"],
            ["Имущество", "500–100 000", "5"],
            ["Жизнь", "1 000–200 000", "5"],
            ["ДМС", "3 000–300 000", "1"],
        ],
        [4.5, 6.0, 6.0],
    )
    paper.body(
        "Возраст клиента считается нормальным от 18 до 100 лет на дату среза. Договор "
        "требует того же диапазона на дату начала, а не только нижней границы в 18 лет. В этой "
        "модели клиент — совершеннолетний страхователь. Условие не следует переносить на "
        "всех застрахованных лиц: детей, застрахованных по ДМС, и выгодоприобретателей "
        "в выгрузке нет."
    )
    paper.body(
        "Заполненность ИНН обязательна для каждой строки клиента как внутреннее требование "
        "модели. Статья 7 Федерального закона № 115-ФЗ предписывает указывать ИНН "
        "физического лица при его наличии. Неверное контрольное число всё равно делает "
        "реквизит недостоверным: такой номер нельзя считать выданным [14]."
    )

    paper.subsection("2.5. Индекс качества и шлюз допуска")
    paper.body(
        "Оценка одного правила — доля единиц, которые прошли проверку, среди единиц, "
        "к которым правило применимо:"
    )
    paper.formula("s_r = 1 − e_r / n_r", 1)
    paper.where(
        "s_r — оценка правила r;",
        [
            "e_r — число несоответствующих единиц;",
            "n_r — число проверенных единиц. При n_r = 0 правило в агрегат не входит.",
        ],
    )
    paper.body(
        "Оценка измерения — взвешенное среднее оценок его правил, а не доля всех "
        "проверенных ячеек. Вес правила задан экспертом. Объём таблицы вес не заменяет: "
        "иначе платежи, которых больше, чем убытков, подавили бы правила убытка."
    )
    paper.formula("Q_d = Σ w_r s_r / Σ w_r", 2)
    paper.where(
        "Q_d — оценка измерения d;",
        [
            "w_r — вес правила внутри измерения; сумма берётся по правилам этого измерения.",
        ],
    )
    paper.body(
        "Интегральный индекс — взвешенная сумма оценок измерений. Веса измерений в сумме "
        "дают единицу и приведены в таблице 4. Наибольший вес у согласованности: именно "
        "она ломает соединение витрин и сверку премии. Наименьший — у своевременности: "
        "лаг загрузки серьёзен к дате сдачи отчёта, но не подменяет собой отсутствующую ссылку."
    )
    paper.formula("DQI = Σ_d v_d Q_d", 3)
    paper.where(
        "v_d — вес измерения, Σ v_d = 1.",
        [
            "Индекс лежит на отрезке от 0 до 1.",
        ],
    )
    paper.table(
        "Веса измерений в интегральном индексе",
        ["Измерение", "Вес", "Почему вес выбран таким"],
        [
            ["Полнота", "0,18", "Пустое обязательное поле выводит строку из расчёта"],
            ["Достоверность", "0,18", "Формат и контрольное число отсекают заведомо невозможное значение"],
            ["Уникальность", "0,14", "Повтор ключа редко, но делает соединение неоднозначным"],
            ["Согласованность", "0,22", "Связи, статусы и сверка премии определяют годность витрины"],
            ["Точность", "0,16", "Бизнес-правила приближают эталон, которого в выгрузке нет"],
            ["Своевременность", "0,12", "Лаг опасен в дату среза и менее опасен для уже собранной связи"],
        ],
        [4.0, 2.0, 10.5],
    )
    paper.body(
        "Взвешенное среднее компенсирует слабое правило сильными. Это свойство среднего, "
        "а не ошибка реализации. Поэтому индекс дополнен недобором измерения и шлюзом "
        "допуска. Недобор показывает, какую часть единицы индекс потерял из-за конкретного "
        "измерения:"
    )
    paper.formula("Δ_d = v_d (1 − Q_d)", 4)
    paper.where(
        "Δ_d — вклад измерения в отклонение индекса от единицы;",
        [
            "сумма недоборов по всем измерениям равна 1 − DQI.",
        ],
    )
    paper.body(
        "Для сравнения в отчёте считается и объёмная оценка измерения: единица минус "
        "отношение суммы нарушений к сумме проверок внутри измерения, без весов правил. "
        "Из неё тем же вектором v_d собирается второй индекс. Если оба индекса близки, "
        "способ свёртки не является причиной решения. Если они расходятся, в записке "
        "нужно показывать оба, а не выбирать удобный."
    )
    paper.body(
        "Шлюз допуска устроен жёстче индекса. Сначала проверяется, что в каждой из четырёх "
        "витрин есть строки. Пустой файл не получает индекс 100 %: DQI не рассчитывается, "
        "уровень называется «недостаточно данных», допуск запрещён. Если строки есть, "
        "витрина допускается к закрытию периода только если DQI не ниже 0,90 и ни одно "
        "правило веса 2 и выше не имеет оценку ниже 0,95. Достаточность высокого индекса "
        "не заложена в шлюз специально. "
        "Шкала словесной оценки индекса при этом сохраняется и приведена в таблице 5 "
        "вместе с условием допуска. Словесная шкала описывает средний уровень. Допуск "
        "описывает отсутствие критического провала."
    )
    paper.table(
        "Шкала индекса и условие допуска витрины",
        ["Условие", "Решение"],
        [
            ["DQI не ниже 0,95", "Уровень «высокий»"],
            ["DQI от 0,85 и ниже 0,95", "Уровень «допустимый»"],
            ["DQI от 0,70 и ниже 0,85", "Уровень «требующий внимания»"],
            ["DQI ниже 0,70", "Уровень «критический»"],
            ["DQI не ниже 0,90 и нет критического правила ниже 0,95", "Допуск к закрытию периода"],
            ["Иначе", "Допуск не даётся, даже при высоком индексе"],
        ],
        [9.5, 7.0],
    )
    paper.body(
        "Порог 0,95 для критического правила означает не более пяти негодных единиц "
        "на сто проверенных. Для сверки премии это всё ещё много с точки зрения "
        "бухгалтера, но как входной порог курсового контура он отделяет единичный сбой "
        "от системного расхождения. Порог вынесен в настройки и может быть ужесточён "
        "без изменения каталога."
    )


def chapter_three(paper: Paper, report: dict, rules: dict) -> None:
    paper.section_heading("3. Реализация и экспериментальная оценка")
    paper.subsection("3.1. Средства реализации")
    paper.body(
        "Система написана на Python 3. Таблицы обрабатываются библиотекой pandas, "
        "диаграммы — библиотекой matplotlib, пояснительная записка собирается библиотекой "
        "python-docx. Отдельная система управления базами данных не используется: "
        "проверяется выгрузка, то есть тот слой, который уже является входом отчёта. "
        "Назначение модулей приведено в таблице 6."
    )
    paper.table(
        "Модули программной системы",
        ["Модуль", "Назначение"],
        [
            ["settings.py", "Дата среза, веса, коридоры, лаги и пороги шлюза"],
            ["checksums.py", "Контрольные числа ИНН и СНИЛС после проверки формата"],
            ["synthetic.py", "Детерминированный контрольный набор и ожидаемые числа нарушений"],
            ["assess.py", "Загрузка витрин, правила, индекс и шлюз"],
            ["report.py", "Текстовый отчёт и JSON"],
            ["figures.py", "Диаграммы измерений, витрин, правил и схема архитектуры"],
            ["__main__.py", "Команды generate, assess и all"],
            ["tests/test_quality.py", "Совпадение найденных нарушений с внесёнными и проверка формулы индекса"],
        ],
        [4.5, 12.0],
    )
    paper.body(
        "Запуск из каталога проекта состоит из двух команд: одна строит набор и отчёт, "
        "вторая выполняет проверки. Текст команд вынесен в приложение В, чтобы раздел "
        "не подменял руководство по установке."
    )

    paper.subsection("3.2. Алгоритм оценки")
    paper.body(
        "Загрузчик читает все поля как строки и не превращает пустую ячейку в признак "
        "пропущенного числа по правилам библиотеки. Иначе значение, похожее на служебное "
        "слово, исчезло бы из проверки формата. Дата принимается только целиком в виде "
        "ГГГГ-ММ-ДД: символы после дня дату не делают годной, поэтому «1990-01-01garbage» "
        "датой не является. Число допускается с запятой, точкой и пробелом между разрядами; "
        "NaN и бесконечность числом не считаются. СНИЛС сначала сверяется с записью "
        "«XXX-XXX-XXX YY» или с одиннадцатью цифрами без разделителей, и только затем "
        "считается контрольное число. Буквы вокруг верных цифр номер не делают годным. "
        "Пустое поле остаётся правилу полноты и в смысловое правило не входит, чтобы "
        "одна ячейка не наказывалась дважды. Заполненное, но неразобранное значение входит "
        "и в число нарушений, и в знаменатель оценки: дата «31.99.2026» или текст вместо "
        "суммы считаются несоответствием, а не пропуском проверки. Отсутствие родительской "
        "строки по-прежнему оставляет зависимое правило неприменимым: такую связь ловит "
        "отдельное правило ссылки. Если хотя бы одна витрина не содержит строк, оценка "
        "останавливается до формулы индекса. В контрольном наборе неразобранных дат, "
        "сумм и пустых витрин нет."
    )
    paper.body(
        "Правило полноты помечает пустую строку и строку из пробелов. Правило формата "
        "и правило домена смотрят только заполненные значения. Уникальность тоже не "
        "наказывает пустой ключ: его уже поймала полнота, и вторая оценка за ту же ячейку "
        "не ставится. Считаются только заполненные ключи. Из их числа вычитается число "
        "различных значений. Так один повторённый идентификатор даёт одно нарушение на "
        "лишнюю копию, а не два нарушения на обе строки. В перечень попадает идентификатор "
        "строки, а не само повторённое значение: лишний номер договора возвращает "
        "policy_id копии. Для соединения таблиц важна именно лишняя копия. Одного "
        "бизнес-ключа недостаточно: повтор client_id не различает физические строки. "
        "Поэтому у каждого нарушения есть ещё номер строки исходного CSV. Заголовок "
        "считается строкой 1, первая запись — строкой 2. Если сам ключ пуст, правило "
        "полноты подписывает нарушение этим номером."
    )
    paper.body(
        "Сверка премии обходит договоры, а не платежи. Для каждого действующего договора "
        "с положительной премией складываются успешные платежи назначения «премия» и "
        "вычитаются успешные возвраты. Нарушение фиксируется, если модуль разницы с "
        "премией больше одной копейки: и недоплата, и переплата. Неразобранная сумма "
        "такого платежа тоже делает сверку неуспешной. Пустая сумма успешного платежа "
        "назначения «премия» или «возврат» помечает договор даже тогда, когда другой "
        "успешный платёж уже покрывает премию. Иначе сверка договора прошла бы, а дефект "
        "остался бы только в правиле полноты. Нулевая премия остаётся правилу "
        "достоверности и в сверку не входит. Платёж без договора остаётся нарушением "
        "ссылки и в сумму известного договора не входит."
    )
    paper.body(
        "Решение о допуске принимается после агрегации. Фрагмент, который соответствует "
        "формуле (3) и условию таблицы 5, приведён в листинге 1. Имена переменных совпадают "
        "с полями отчёта."
    )
    paper.listing_caption("Фрагмент решения о допуске витрины")
    paper.listing(
        "if not data_sufficient:\n"
        "    dqi = None\n"
        "    release_allowed = False\n"
        "else:\n"
        "    dqi = sum(item[\"weight\"] * item[\"score\"] for item in dimensions)\n"
        "    blocking = [\n"
        "        item for item in rules\n"
        "        if item[\"weight\"] >= 2.0 and item[\"score\"] < 0.95 and item[\"failed\"] > 0\n"
        "    ]\n"
        "    release_allowed = dqi >= 0.90 and not blocking"
    )
    paper.body(
        "Текстовый отчёт показывает не больше трёх примеров на правило, JSON хранит "
        "не больше пяти. Полный перечень идентификаторов пишется в поле failed_keys, "
        "а номера строк исходного файла — в поле failed_rows. Длины обоих перечней "
        "равны числу нарушений. Пояснительная записка эти перечни не повторяет."
    )

    paper.subsection("3.3. Контрольный набор")
    volumes = report["volumes"]
    paper.body(
        f"Дата среза набора — {report['as_of']}. Сначала построены согласованные строки: "
        "взрослые страхователи, договоры со сроком и статусом, которые не противоречат "
        "дате среза, убытки внутри покрытия и успешная оплата премии каждого нечернового "
        "договора. Затем в копию внесены дефекты. Объём после внесения дефектов, включая "
        "добавленные дубли и служебные строки, приведён в таблице 7."
    )
    paper.table(
        "Объём контрольного набора на дату среза",
        ["Витрина", "Число строк"],
        [
            ["Клиенты", str(volumes["clients"])],
            ["Договоры", str(volumes["policies"])],
            ["Убытки", str(volumes["claims"])],
            ["Платежи", str(volumes["payments"])],
        ],
        [8.0, 8.5],
    )
    failures = sum(item["failed"] for item in report["dimensions"])
    paper.body(
        f"Ожидаемые числа нарушений записаны генератором и не вычисляются модулем оценки. "
        f"Модульный тест требует точного совпадения по каждому из {len(report['rules'])} правил: "
        f"и пропуск внесённого дефекта, и лишнее срабатывание завершают тест с ошибкой. "
        f"На этом наборе правила сработали {failures} раз. Это число срабатываний, а не "
        "число испорченных строк: одна строка может нарушить два независимых правила, "
        "например формат телефона и контрольное число ИНН."
    )
    paper.body(
        "Персональные сведения в наборе вымышлены. Адреса, паспорта и идентификаторы "
        "собраны программой и не относятся к реальным лицам. Дефекты внесены по "
        "непересекающимся группам строк там, где нужна изоляция правил. В реальном "
        "хранилище дефекты коррелируют: опоздание пакета портит сразу много договоров "
        "одного дня. Контрольный набор такую корреляцию не воспроизводит и не претендует "
        "на оценку качества какого-либо страховщика. Он проверяет измеритель."
    )

    paper.subsection("3.4. Результаты эксперимента")
    dims = report["dimensions"]
    terms = " + ".join(
        f"{num(item['weight'])} · {num(item['score'], 4)}" for item in dims
    )
    shortfall = [(item["title"], item["weight"] * (1 - item["score"])) for item in dims]
    short_total = sum(value for _, value in shortfall)
    worst_dim = max(shortfall, key=lambda pair: pair[1])
    share = worst_dim[1] / short_total * 100 if short_total else 0
    gap = abs(report["dqi_volume"] - report["dqi"]) * 100
    paper.body(
        f"Интегральный индекс составил {pct(report['dqi'])} %. По шкале таблицы 5 это "
        f"уровень «{report['grade']}». Целевое значение 90 % превышено. Объёмный вариант "
        f"индекса, в котором правила внутри измерения сложены без весов, составил "
        f"{pct(report['dqi_volume'])} %. Разница равна {num(gap)} процентного пункта. "
        "На этом наборе способ свёртки не меняет словесный уровень и не должен быть "
        "поводом выбирать «лучшую» формулу после просмотра результата."
    )
    paper.body(
        "Подстановка в формулу (3) оценок, округлённых до четырёх знаков после запятой, "
        f"имеет вид: DQI = {terms}. Программа считает сумму по полным значениям, без "
        f"промежуточного округления, и получает {pct(report['dqi'])} %."
    )
    paper.body("Оценки измерений собраны в таблице 8 и на рисунке 2.")
    paper.table(
        "Оценки измерений на контрольном наборе",
        ["Измерение", "Вес", "Оценка, %", "Нарушения", "Недобор"],
        [
            [
                item["title"],
                num(item["weight"]),
                pct(item["score"]),
                str(item["failed"]),
                num(item["weight"] * (1 - item["score"]), 4),
            ]
            for item in dims
        ],
        [4.2, 2.0, 3.0, 3.3, 4.0],
    )
    paper.figure(
        FIGURES / "dimensions.png",
        "Оценки измерений качества. Штриховая линия — порог 95 % для критического правила",
    )
    paper.body(
        f"Наименьшая оценка у согласованности — {pct(next(i['score'] for i in dims if i['title']=='Согласованность'))} %. "
        f"Её недобор равен {num(worst_dim[1], 4)} и составляет {num(share)} % всего отклонения "
        f"индекса от единицы. Полнота при {next(i['failed'] for i in dims if i['title']=='Полнота')} нарушениях "
        f"остаётся на уровне {pct(next(i['score'] for i in dims if i['title']=='Полнота'))} %: "
        "пустые телефоны и фамилии тонут среди десятков полностью заполненных полей. "
        "Это компенсация уже внутри измерения. Индекс, который смотрят без каталога, "
        "такую компенсацию не показывает."
    )
    paper.body("Вклад измерений в недобор индекса по формуле (4) приведён в таблице 9.")
    paper.table(
        "Вклад измерений в отклонение индекса от единицы",
        ["Измерение", "Недобор", "Доля недобора, %"],
        [
            [title, num(value, 4), num(value / short_total * 100)]
            for title, value in sorted(shortfall, key=lambda pair: pair[1], reverse=True)
        ],
        [6.0, 5.0, 5.5],
    )
    decision = "разрешён" if report["release_allowed"] else "не разрешён"
    paper.body(
        f"Допуск витрины к закрытию периода {decision}. Индекс выше цели, но шлюз "
        f"отклонил набор: {len(report['blocking_rules'])} правил веса 2 имеют оценку "
        "ниже 95 %. Эти правила перечислены в таблице 10. Решение шлюза и словесный "
        "уровень индекса расходятся сознательно. Именно это расхождение является "
        "основным результатом эксперимента."
    )
    paper.table(
        "Правила, из-за которых допуск не дан",
        ["Код", "Оценка, %", "Нарушения", "Суть"],
        [
            [item["rule_id"], pct(item["score"]), f"{item['failed']} из {item['checked']}", item["title"]]
            for item in report["blocking_rules"]
        ],
        [3.8, 2.6, 2.8, 7.3],
    )
    premium = rules["K-payments-premium"]
    detail = premium["examples"][0]["detail"]
    found = re.search(r"оплачено ([0-9.]+) при премии ([0-9.]+)", detail)
    if not found:
        raise SystemExit("Не найден пример сверки премии")
    paid, prem = float(found.group(1)), float(found.group(2))
    paper.body(
        f"Худшее критическое правило — сверка премии: {premium['failed']} из "
        f"{premium['checked']} действующих договоров оплачены не полностью, оценка "
        f"{pct(premium['score'])} %. Пример из отчёта: по договору {premium['examples'][0]['key']} "
        f"учтено {money(paid)} руб. при премии {money(prem)} руб., то есть ровно половина. "
        "Для закрытия периода такой договор нельзя показывать как оплаченный действующий "
        "портфель. То же правило отклоняет переплату и успешный возврат, если остаток "
        "отличается от премии больше чем на копейку; в контрольном наборе таких строк нет. "
        "При этом сам индекс остаётся высоким, потому что остальные правила "
        "тянут среднее вверх."
    )
    phone = rules["C-clients-phone"]
    name = rules["C-clients-full_name"]
    paper.body(
        f"Число нарушений и критичность не совпадают. Пустой телефон даёт {phone['failed']} "
        f"нарушений и оценку {pct(phone['score'])} %, но вес правила равен 1, поэтому шлюз "
        f"его не блокирует. Пустое ФИО даёт {name['failed']} нарушений и оценку "
        f"{pct(name['score'])} % и тоже не блокирует допуск. Идентификатор клиента весит 2, "
        "потому что без него распадается связь. ФИО весит 1, потому что пустое имя связь "
        "не рвёт. Для анкеты идентификации это спорно: вес ФИО является параметром "
        "настройки. Эксперимент как раз делает эту настройку видимой, а не прячет её "
        "внутри одного процента."
    )
    paper.body(
        "Оценки витрин приведены в таблице 11 и на рисунке 3. Витрина платежей выглядит "
        f"почти чистой — {pct(next(t['score'] for t in report['tables'] if t['table']=='payments'))} %. "
        "Сверка премии отнесена к договору, поскольку единицей проверки является договор. "
        "Наблюдатель, который смотрит только оценку платёжной витрины, недоплату не увидит. "
        "Отсюда практическое требование к отчёту: рядом с оценкой таблицы нужен перечень "
        "блокирующих правил, даже если таблица формально принадлежит другому файлу."
    )
    paper.table(
        "Оценки витрин",
        ["Витрина", "Строк", "Оценка, %", "Нарушения"],
        [
            [item["title"], str(item["rows"]), pct(item["score"]), str(item["failed"])]
            for item in report["tables"]
        ],
        [4.0, 3.5, 4.5, 4.5],
    )
    paper.figure(
        FIGURES / "tables.png",
        "Оценки витрин. Штриховая линия — целевой уровень индекса 90 %",
    )
    paper.body(
        "Правила с наибольшим числом нарушений показаны на рисунке 4. Среди них есть и "
        "критические, и некритические. Диаграмма нужна как очередь разбора, а не как "
        "замена шлюза: верхняя позиция по числу строк не означает автоматический запрет "
        "допуска, если вес правила меньше 2 и организация сознательно оставила его некритическим."
    )
    paper.figure(FIGURES / "rules.png", "Правила с наибольшим числом нарушений")

    paper.subsection("3.5. Рекомендации по результатам оценки")
    paper.body(
        "Пока допуск не дан, витрину не следует использовать для форм на дату среза. "
        "Исправление выполняется в источнике, а не подменой чисел в хранилище. Система "
        "уже формирует тексты рекомендаций для худших и блокирующих правил. Их содержание "
        "сводится к следующим действиям."
    )
    paper.item(
        "– по сверке премии вернуть владельцу биллинга список действующих договоров, "
        "у которых успешные платежи не сходятся с начислением: недоплата, переплата, "
        "возврат или пустая сумма успешного платежа. До повторной загрузки не включать "
        "эти договоры в оплаченный портфель;"
    )
    paper.item(
        "– убыток вне срока договора и убыток без договора не ставить в резерв "
        "заявленных убытков: первая строка искажает частоту, вторая не присоединяется "
        "ни к продукту, ни к клиенту;"
    )
    paper.item(
        "– выплату больше заявленной суммы передать в урегулирование до выяснения, "
        "нет ли повторной выплаты, сдвига знака или чужой валюты;"
    )
    paper.item(
        "– договор без клиента исключить из регуляторной витрины до восстановления "
        "ссылки;"
    )
    paper.item(
        "– ИНН с неверной контрольной цифрой не отправлять во внешнюю сверку. "
        "Обязательность поля для каждой строки — внутреннее правило модели. По статье 7 "
        "Федерального закона № 115-ФЗ ИНН физического лица указывается при наличии, "
        "но номер с неверной цифрой нельзя передавать как выданный реквизит [14]."
    )
    paper.body(
        "Пустой телефон и пустое ФИО передаются владельцу карточки клиента отдельным "
        "списком. Они не блокируют шлюз при текущих весах, но остаются в очереди, потому "
        "что число таких строк велико. Менять вес ФИО на 2 разумно, если витрина питает "
        "анкету идентификации. Менять его не нужно, если витрина питает только расчёт "
        "премии и связи. Выбор должен быть записан в настройке, а не подразумеваться."
    )

    paper.subsection("3.6. Ограничения и направление развития")
    paper.body(
        "Эксперимент доказывает различимость правил на известном наборе и не оценивает "
        "долю дефектов у действующего страховщика. Для промышленного контура тот же "
        "каталог нужно направить на регулярную выгрузку и хранить ряд значений DQI, "
        "иначе единичный индекс не отличит разовый сбой загрузки от устойчивого "
        "дефекта процесса."
    )
    paper.body(
        "Точность останется приближением, пока не появится второй источник: государственный "
        "идентификатор, эталон тарифа или подтверждённая выплата. До этого момента правила "
        "возраста, коридора и страховой суммы правильно называть контролем правдоподобия. "
        "Сверка премии отклоняет и недоплату, и переплату, а успешный возврат уменьшает "
        "оплаченную сумму. В контрольном наборе переплаты и возврата нет, поэтому "
        "эксперимент показывает только недоплату. Неуспешный и ожидающий платёж в сверку "
        "не входят: они не являются фактом оплаты."
    )
    paper.body(
        "Срок заявления в тридцать суток одинаков для всех продуктов. В правилах ОСАГО, "
        "каско и ДМС сроки различаются. Параметр стоит сделать зависящим от продукта, "
        "не меняя формулу своевременности. Лаг загрузки договора и платежа равен двум "
        "суткам, лаг убытка — трём. В день сдачи формы даже двух суток может оказаться мало."
    )
    paper.body(
        "Следующий шаг после измерения — маршрут ключа к владельцу, а не новая формула. "
        "Индекс и шлюз уже отделяют «в среднем хорошо» от «критическое правило провалено». "
        "Без маршрута этот вывод останется отчётом. С маршрутом он становится запретом "
        "на включение конкретных строк в форму [15, 16]."
    )


def conclusion(paper: Paper, report: dict) -> None:
    paper.structural("ЗАКЛЮЧЕНИЕ", page_break=True)
    paper.body(
        "В работе спроектирована и реализована система оценки качества данных хранилища "
        "страховой компании. Система проверяет витрины клиента, договора, убытка и платежа "
        "и не подменяет собой хранилище и не исправляет данные."
    )
    paper.body(
        "По первой задаче качество данных принято как пригодность к использованию и как "
        "степень выполнения требований потребителя. Для выгрузки хранилища из моделей "
        "Ванга и Стронг, ИСО/МЭК 25012 и свода знаний по управлению данными взяты шесть "
        "измерений, которые считаются по строкам и связям: полнота, достоверность, "
        "уникальность, согласованность, точность и своевременность. Характеристики "
        "самой системы хранения не оценивались."
    )
    paper.body(
        "По второй задаче показаны дефекты, которые возникают именно на интеграции: "
        "потерянная ссылка, повтор ключа, событие вне покрытия, несходимость премии и "
        "платежей, опоздание загрузки к дате среза. Эти дефекты связаны с требованиями "
        "учёта страховщика, с персональными и идентификационными данными и с формами "
        "отчётности, которые с 2026 года сдаются по Указанию № 7124-У."
    )
    paper.body(
        "По третьей задаче построен каталог правил с явной применимостью: пустое "
        "значение не наказывается вторым правилом формата, а неразобранная дата или "
        "сумма входит в оценку. Индекс DQI определён как "
        "взвешенная сумма оценок измерений. Веса отданы согласованности больше, чем "
        "своевременности. Компенсация среднего учтена заранее: шлюз допуска требует и "
        "индекс не ниже 90 %, и оценку не ниже 95 % у каждого правила веса 2. "
        "Витрина без строк получает состояние «недостаточно данных» и к закрытию периода "
        "не допускается."
    )
    paper.body(
        "По четвёртой задаче система реализована на Python. Контрольные числа ИНН и СНИЛС, "
        "правила предметной области, агрегация и отчёт разделены по модулям. Пороги "
        "вынесены в настройки."
    )
    paper.body(
        f"По пятой задаче на детерминированном наборе из {report['volumes']['clients']} клиентов, "
        f"{report['volumes']['policies']} договоров, {report['volumes']['claims']} убытков и "
        f"{report['volumes']['payments']} платежей получен DQI {pct(report['dqi'])} %, "
        f"уровень «{report['grade']}». Объёмная свёртка дала {pct(report['dqi_volume'])} % "
        "и не изменила вывод. Допуск к закрытию периода не дан: "
        f"{len(report['blocking_rules'])} критических правил "
        "ниже 95 %, худшее из них — оплата премии действующего договора "
        f"({pct(next(i['score'] for i in report['blocking_rules'] if i['rule_id']=='K-payments-premium'))} %). "
        "Следовательно, одного индекса для решения о витрине недостаточно. Нужны и индекс, "
        "и шлюз по критическим правилам, и перечень ключей с номерами строк для владельца данных."
    )
    paper.body(
        "Поставленная цель достигнута. Каталог и шлюз пригодны как проектный контур "
        "контроля выгрузки перед закрытием отчётного периода. Промышленное применение "
        "потребует регулярного запуска, истории индекса и маршрута дефекта в систему-источник."
    )


def sources(paper: Paper) -> None:
    paper.structural("СПИСОК ИСПОЛЬЗОВАННЫХ ИСТОЧНИКОВ", page_break=True)
    items = [
        "ГОСТ Р 56214-2014/ISO/TS 8000-1:2011. Качество данных. Часть 1. Обзор. — Москва : Стандартинформ, 2019. — 12 с.",
        "DAMA International. DAMA-DMBOK: Data Management Body of Knowledge. — 2nd ed. — Basking Ridge : Technics Publications, 2017. — 644 p.",
        "Указание Банка России от 30.06.2025 № 7124-У «О формах, сроках и порядке составления и представления в Банк России отчетности страховщиков, о порядке сообщения страховщиками Банку России информации о лицах, которым поручено проведение идентификации, упрощенной идентификации, обновление информации о клиентах, представителях клиентов, выгодоприобретателях и бенефициарных владельцах, о порядке сообщения страховщиками в Банк России сведений об опубликовании годовой бухгалтерской (финансовой) отчетности страховщика, а также о порядке и сроках представления страховщиками в Банк России сведений и документов в отношении их филиалов, представительств и иных обособленных подразделений» (зарегистрировано Минюстом России 30.10.2025, регистрационный № 84011).",
        "Закон РФ от 27.11.1992 № 4015-1 «Об организации страхового дела в Российской Федерации».",
        "Wang R. Y., Strong D. M. Beyond Accuracy: What Data Quality Means to Data Consumers // Journal of Management Information Systems. — 1996. — Vol. 12, № 4. — P. 5–33.",
        "ISO/IEC 25012:2008. Software engineering — Software product Quality Requirements and Evaluation (SQuaRE) — Data quality model. — Geneva : ISO, 2008.",
        "Batini C., Scannapieco M. Data and Information Quality: Dimensions, Principles and Techniques. — Cham : Springer, 2016.",
        "Olson J. E. Data Quality: The Accuracy Dimension. — San Francisco : Morgan Kaufmann, 2003.",
        "Дейт К. Дж. Введение в системы баз данных : пер. с англ. — 8-е изд. — Москва : Вильямс, 2006. — 1328 с.",
        "Maydanchik A. Data Quality Assessment. — Bradley Beach : Technics Publications, 2007.",
        "Inmon W. H. Building the Data Warehouse. — 4th ed. — Indianapolis : Wiley Publishing, 2005.",
        "Kimball R., Ross M. The Data Warehouse Toolkit: The Definitive Guide to Dimensional Modeling. — 3rd ed. — Indianapolis : John Wiley & Sons, 2013.",
        "Федеральный закон от 27.07.2006 № 152-ФЗ «О персональных данных».",
        "Федеральный закон от 07.08.2001 № 115-ФЗ «О противодействии легализации (отмыванию) доходов, полученных преступным путем, и финансированию терроризма».",
        "Loshin D. The Practitioner's Guide to Data Quality Improvement. — Burlington : Morgan Kaufmann, 2011.",
        "McGilvray D. Executing Data Quality Projects: Ten Steps to Quality Data and Trusted Information. — 2nd ed. — London : Academic Press, 2021.",
    ]
    for index, item in enumerate(items, start=1):
        paper.body(f"{index}. {item}")


def appendix_rules(paper: Paper, report: dict) -> None:
    paper.structural("ПРИЛОЖЕНИЕ А. Каталог правил контроля качества", page_break=True)
    paper.body(
        "В таблицах А.1–А.6 приведены все правила, которые вошли в оценку контрольного "
        "набора. Оценка указана в процентах. Нарушения даны дробью: число негодных единиц "
        "к числу проверенных. Правила с нулём нарушений на этом наборе оставлены в каталоге, "
        "потому что нулевой результат тоже является измерением: правило было применимо и "
        "не сработало ложно."
    )
    titles = {
        "completeness": ("А.1", "Правила полноты"),
        "validity": ("А.2", "Правила достоверности"),
        "uniqueness": ("А.3", "Правила уникальности"),
        "consistency": ("А.4", "Правила согласованности"),
        "accuracy": ("А.5", "Правила точности"),
        "timeliness": ("А.6", "Правила своевременности"),
    }
    order = [code for code, _title, _weight in (
        ("completeness", "", 0),
        ("validity", "", 0),
        ("uniqueness", "", 0),
        ("consistency", "", 0),
        ("accuracy", "", 0),
        ("timeliness", "", 0),
    )]
    for code in order:
        number, title = titles[code]
        rows = []
        for item in report["rules"]:
            if item["dimension"] != code:
                continue
            rows.append([
                item["rule_id"],
                item["title"],
                num(item["weight"]),
                pct(item["score"]),
                f"{item['failed']} из {item['checked']}",
            ])
        paper.appendix_table(
            number, title,
            ["Код", "Правило", "Вес", "Оценка, %", "Нарушения"],
            rows,
            [3.6, 5.6, 1.5, 2.9, 2.9],
        )


def appendix_report(paper: Paper) -> None:
    paper.structural("ПРИЛОЖЕНИЕ Б. Текстовый отчёт программы", page_break=True)
    paper.body(
        "Ниже приведён отчёт, который система записала по контрольному набору. "
        "Текст сформирован программой и не отредактирован вручную."
    )
    paper.listing_caption("Текстовый отчёт системы по контрольному набору")
    text = (ROOT / "output" / "report.txt").read_text(encoding="utf-8").strip()
    for line in text.splitlines():
        paper.listing(line if line else " ")


def appendix_run(paper: Paper) -> None:
    paper.structural("ПРИЛОЖЕНИЕ В. Порядок запуска и проверки", page_break=True)
    paper.body(
        "Команды выполняются в каталоге проекта. Первая создаёт виртуальное окружение "
        "и устанавливает библиотеки. Вторая строит контрольные витрины в каталоге data "
        "и отчёт в каталоге output. Третья проверяет, что найденные нарушения совпали "
        "с внесёнными и что индекс равен взвешенной сумме оценок измерений."
    )
    paper.listing_caption("Команды подготовки окружения, оценки и проверки")
    paper.listing(
        "python3 -m venv .venv\n"
        ".venv/bin/pip install -r requirements.txt\n"
        ".venv/bin/python -m insurance_dq all --data data --out output\n"
        ".venv/bin/python -m unittest tests.test_quality"
    )
    paper.body(
        "Повторный запуск на тех же исходных текстах воспроизводит те же оценки: "
        "генератор не использует случайные числа. Для оценки собственной выгрузки "
        "страховщика каталог data заменяют четырьмя файлами clients.csv, policies.csv, "
        "claims.csv и payments.csv с теми же столбцами и выполняют только команду assess."
    )


if __name__ == "__main__":
    raise SystemExit(
        "Эта сборка больше не записывает пояснительную записку. "
        "Актуальная записка собирается командой: python docs/build_ecology_note.py"
    )
