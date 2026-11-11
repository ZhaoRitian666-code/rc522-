# -*- coding: utf-8 -*-
"""Docx layout helpers for the Lab 2 report (nested tables inside the template cell)."""
from docx.shared import Pt, Cm
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.enum.table import WD_TABLE_ALIGNMENT, WD_ALIGN_VERTICAL
from docx.oxml.ns import qn
from docx.oxml import OxmlElement


class Numbers:
    def __init__(self):
        self.table = 0
        self.figure = 0


def _set_font(run, name, size, bold=False):
    run.font.name = name
    run.font.size = Pt(size)
    run.bold = bold
    rPr = run._element.get_or_add_rPr()
    rFonts = rPr.find(qn('w:rFonts'))
    if rFonts is None:
        rFonts = OxmlElement('w:rFonts')
        rPr.insert(0, rFonts)
    rFonts.set(qn('w:ascii'), name)
    rFonts.set(qn('w:hAnsi'), name)
    rFonts.set(qn('w:eastAsia'), name)


def _shade_par(p, fill):
    pPr = p._p.get_or_add_pPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    pPr.append(shd)


def _shade_cell(cell, fill):
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement('w:shd')
    shd.set(qn('w:val'), 'clear')
    shd.set(qn('w:color'), 'auto')
    shd.set(qn('w:fill'), fill)
    tcPr.append(shd)


def _borders(table):
    tblPr = table._tbl.tblPr
    borders = OxmlElement('w:tblBorders')
    for edge in ('top', 'left', 'bottom', 'right', 'insideH', 'insideV'):
        el = OxmlElement(f'w:{edge}')
        el.set(qn('w:val'), 'single')
        el.set(qn('w:sz'), '4')
        el.set(qn('w:space'), '0')
        el.set(qn('w:color'), '000000')
        borders.append(el)
    tblPr.append(borders)


class CellWriter:
    """Append paragraphs, figures and nested tables to one merged template cell."""

    def __init__(self, cell, nums):
        self.cell = cell
        self.nums = nums

    # ---------- basic blocks ----------

    def para(self, text='', font='宋体', size=10.5, bold=False,
             align=WD_ALIGN_PARAGRAPH.JUSTIFY, first=0.74, line=1.4,
             before=0, after=2, keep=False):
        p = self.cell.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(before)
        pf.space_after = Pt(after)
        pf.line_spacing = line
        if first:
            pf.first_line_indent = Cm(first)
        p.alignment = align
        if keep:
            pf.keep_with_next = True
        if text:
            run = p.add_run(text)
            _set_font(run, font, size, bold)
        return p

    def body(self, text, **kw):
        return self.para(text, font='宋体', size=10.5, first=0.74,
                         line=1.4, align=WD_ALIGN_PARAGRAPH.JUSTIFY, **kw)

    def h1(self, text):
        return self.para(text, font='黑体', size=15, bold=True, first=0,
                         line=1.15, before=0, after=8,
                         align=WD_ALIGN_PARAGRAPH.LEFT, keep=True)

    def h2(self, text):
        return self.para(text, font='黑体', size=12, bold=True, first=0,
                         line=1.2, before=10, after=4,
                         align=WD_ALIGN_PARAGRAPH.LEFT, keep=True)

    def h3(self, text):
        return self.para(text, font='黑体', size=10.5, bold=True, first=0,
                         line=1.2, before=6, after=2,
                         align=WD_ALIGN_PARAGRAPH.LEFT, keep=True)

    def caption(self, text, kind='table'):
        if kind == 'table':
            self.nums.table += 1
            label = f'表{self.nums.table}  {text}'
        else:
            self.nums.figure += 1
            label = f'图{self.nums.figure}  {text}'
        return self.para(label, font='宋体', size=9.5, bold=True, first=0,
                         line=1.0, before=4, after=2,
                         align=WD_ALIGN_PARAGRAPH.CENTER, keep=True)

    def figure(self, path, width_cm, text):
        p = self.cell.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(4)
        pf.space_after = Pt(0)
        pf.line_spacing = 1.0
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pf.keep_with_next = True
        run = p.add_run()
        run.add_picture(path, width=Cm(width_cm))
        self.caption(text, kind='figure')

    def code(self, code_text, size=8.2):
        p = self.cell.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(2)
        pf.space_after = Pt(4)
        pf.line_spacing = 1.0
        pf.left_indent = Cm(0.4)
        pf.right_indent = Cm(0.2)
        p.alignment = WD_ALIGN_PARAGRAPH.LEFT
        _shade_par(p, 'F2F2F2')
        run = p.add_run()
        _set_font(run, 'Consolas', size)
        lines = code_text.strip('\n').split('\n')
        for i, line in enumerate(lines):
            if i:
                run.add_break()
            run.add_text(line)

    def spacer(self, pt=2):
        p = self.cell.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = Pt(pt)
        run = p.add_run(' ')
        run.font.size = Pt(1)

    # ---------- nested tables ----------

    def _cell_text(self, cell, text, bold=False, font_size=8.8,
                   align=WD_ALIGN_PARAGRAPH.CENTER):
        cell.vertical_alignment = WD_ALIGN_VERTICAL.CENTER
        # remove all existing paragraphs, keep tcPr
        for p in list(cell.paragraphs):
            p._p.getparent().remove(p._p)
        p = cell.add_paragraph()
        pf = p.paragraph_format
        pf.space_before = Pt(0)
        pf.space_after = Pt(0)
        pf.line_spacing = 1.0
        pf.first_line_indent = Cm(0)
        p.alignment = align
        lines = str(text).split('\n')
        run = p.add_run()
        _set_font(run, '宋体', font_size, bold)
        for i, line in enumerate(lines):
            if i:
                run.add_break()
            run.add_text(line)

    def table(self, caption, headers, rows, widths, font=8.8,
              first_col_left=False, header_size=None, new_page=False):
        if new_page:
            # A break paragraph before the caption, not inside it: Word
            # suppresses a break in a keep-with-next caption.
            bp = self.cell.add_paragraph()
            bp.add_run().add_break(WD_BREAK.PAGE)
        cap = self.caption(caption, kind='table')
        # No table may be wider than the 14.2 cm content box; an over-wide
        # nested table makes Word stretch the outer cell past the page edge.
        total_w = sum(widths)
        if total_w > 14.2:
            widths = [w * 14.2 / total_w for w in widths]
        n_rows = len(rows) + 1
        n_cols = len(headers)
        t = self.cell.add_table(rows=n_rows, cols=n_cols)
        t.alignment = WD_TABLE_ALIGNMENT.CENTER
        t.autofit = False
        _borders(t)

        tblPr = t._tbl.tblPr
        layout = OxmlElement('w:tblLayout')
        layout.set(qn('w:type'), 'fixed')
        tblPr.append(layout)

        # fixed table width in twips
        tblW = OxmlElement('w:tblW')
        tblW.set(qn('w:w'), str(int(sum(widths) * 567)))
        tblW.set(qn('w:type'), 'dxa')
        old = tblPr.find(qn('w:tblW'))
        if old is not None:
            tblPr.remove(old)
        tblPr.append(tblW)

        hs = header_size or font
        for j, h in enumerate(headers):
            c = t.rows[0].cells[j]
            c.width = Cm(widths[j])
            self._cell_text(c, h, bold=True, font_size=hs)
            _shade_cell(c, 'DCE6F1')

        for i, row in enumerate(rows):
            for j, val in enumerate(row):
                c = t.rows[i + 1].cells[j]
                c.width = Cm(widths[j])
                align = WD_ALIGN_PARAGRAPH.LEFT if (first_col_left and j == 0) else WD_ALIGN_PARAGRAPH.CENTER
                self._cell_text(c, val, bold=False, font_size=font, align=align)

        # never split a row across pages; a half row reads as corruption
        for row in t.rows:
            trPr = row._tr.get_or_add_trPr()
            trPr.append(OxmlElement('w:cantSplit'))

        # repeat header row on page breaks
        trPr = t.rows[0]._tr.get_or_add_trPr()
        tblHeader = OxmlElement('w:tblHeader')
        tblHeader.set(qn('w:val'), 'true')
        trPr.append(tblHeader)

        self.spacer(3)
        return t
