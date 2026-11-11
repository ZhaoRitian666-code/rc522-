# -*- coding: utf-8 -*-
"""Build 实验报告二 from the official template, embedding design figures and tests."""
import os
import shutil
import sys

from docx import Document
from docx.shared import Pt
from docx.enum.text import WD_ALIGN_PARAGRAPH, WD_BREAK
from docx.oxml.ns import qn
from docx.oxml import OxmlElement

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)

from docx_kit import CellWriter, Numbers, _set_font
import part1
import part2

TEMPLATE = os.path.join(ROOT, '实验报告一_基于华为云的系统分析.docx')
OUTPUT = os.path.join(ROOT, '软件工程大作业', '实验报告二_系统的设计与实现.docx')


def clear_cell(cell):
    tc = cell._tc
    for child in list(tc):
        if child.tag in (qn('w:p'), qn('w:tbl')):
            tc.remove(child)


def set_cell_plain(cell, text, size=10.5):
    """Fill a cover header cell without disturbing its centering."""
    p = cell.paragraphs[0]
    for r in list(p.runs):
        r._r.getparent().remove(r._r)
    run = p.add_run(text)
    _set_font(run, '宋体', size)
    p.alignment = WD_ALIGN_PARAGRAPH.CENTER


def body_paragraph_text(p):
    return ''.join(t.text or '' for t in p._p.findall('.//' + qn('w:t'))).strip()


def add_page_break_before(p):
    p_el = p._p if hasattr(p, '_p') else p
    br_run = OxmlElement('w:r')
    br = OxmlElement('w:br')
    br.set(qn('w:type'), 'page')
    br_run.append(br)
    pPr = p_el.pPr
    if pPr is not None:
        pPr.addnext(br_run)
    else:
        p_el.insert(0, br_run)


def remove_body_element(el):
    el.getparent().remove(el)


def main():
    shutil.copyfile(TEMPLATE, OUTPUT)
    doc = Document(OUTPUT)

    # ---- 1. remove the Lab-1 header/content tables and the Lab-1 course line ----
    t1, t2, t3, t4 = doc.tables[1], doc.tables[2], doc.tables[3], doc.tables[4]
    remove_body_element(t1._element)
    remove_body_element(t2._element)

    body = doc.element.body
    paragraphs = [c for c in body.iterchildren() if c.tag == qn('w:p')]

    lab1_line = None
    lab2_line = None
    semester_line = None
    for p in paragraphs:
        text = ''.join(t.text or '' for t in p.findall('.//' + qn('w:t'))).strip()
        if text.startswith('实验课程名称：') and '软件工程' in text:
            lab1_line = p
        elif text == '实验课程名称：':
            lab2_line = p
        elif '2026—2027学年' in text:
            semester_line = p

    if lab1_line is not None:
        remove_body_element(lab1_line)

    # remove empty paragraphs between the cover and the Lab-2 course line
    if semester_line is not None and lab2_line is not None:
        started = False
        for child in list(body.iterchildren()):
            if child is semester_line:
                started = True
                continue
            if not started:
                continue
            if child is lab2_line:
                break
            if child.tag == qn('w:tbl'):
                continue
            if child.tag == qn('w:p'):
                text = ''.join(t.text or '' for t in child.findall('.//' + qn('w:t'))).strip()
                if not text:
                    remove_body_element(child)

    # fill the Lab-2 course name and force a new page
    if lab2_line is not None:
        add_page_break_before(lab2_line)
        p = doc.paragraphs[[i for i, x in enumerate(doc.paragraphs) if x._p is lab2_line][0]]
        run = p.add_run('      软件工程')
        _set_font(run, '宋体', 10.5)

    # ---- 2. fill the Lab-2 header ----
    set_cell_plain(t3.rows[0].cells[1], '小型信息管理系统的设计与实现')
    set_cell_plain(t3.rows[1].cells[1], '赵文博')
    set_cell_plain(t3.rows[1].cells[3], '计算机zy2402', 9)
    set_cell_plain(t3.rows[2].cells[1], '无')
    set_cell_plain(t3.rows[2].cells[5], '2026年11月9日', 9)

    # The template puts all content in one merged table cell. Word will not
    # repeat header rows of tables nested in a cell, ignores page breaks in
    # the cell, and splits rows at arbitrary heights. Keep the header table
    # only, then place the body at document level so it paginates normally.
    t3._tbl.remove(t3.rows[3]._tr)
    remove_body_element(t4._element)

    # drop the empty paragraphs left between the header table and the body
    for child in list(body.iterchildren()):
        if child is t3._element:
            nxt = child.getnext()
            while nxt is not None and nxt.tag == qn('w:p'):
                text = ''.join(t.text or '' for t in nxt.findall('.//' + qn('w:t'))).strip()
                if text:
                    break
                after = nxt.getnext()
                remove_body_element(nxt)
                nxt = after
            break

    # ---- 3. build Part 1 at document level ----
    sep = doc.add_paragraph()
    sep.paragraph_format.space_before = Pt(0)
    sep.paragraph_format.space_after = Pt(0)
    sep.paragraph_format.line_spacing = Pt(10)
    sep.add_run(' ').font.size = Pt(1)
    nums = Numbers()
    part1.build(CellWriter(doc, nums))

    # ---- 4. page break before Part 2 ----
    bp = doc.add_paragraph()
    bp.add_run().add_break(WD_BREAK.PAGE)

    # ---- 5. build Part 2 ----
    part2.build(CellWriter(doc, nums))

    # ---- 6. page numbers in footer ----
    section = doc.sections[0]
    section.different_first_page_header_footer = True
    footer = section.footer
    fp = footer.paragraphs[0]
    fp.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in list(fp.runs):
        r._r.getparent().remove(r._r)
    run = fp.add_run('第 ')
    _set_font(run, '宋体', 9)
    fld = OxmlElement('w:fldSimple')
    fld.set(qn('w:instr'), 'PAGE')
    r = OxmlElement('w:r')
    rPr = OxmlElement('w:rPr')
    rFonts = OxmlElement('w:rFonts')
    rFonts.set(qn('w:ascii'), '宋体')
    rFonts.set(qn('w:eastAsia'), '宋体')
    rPr.append(rFonts)
    sz = OxmlElement('w:sz')
    sz.set(qn('w:val'), '18')
    rPr.append(sz)
    r.append(rPr)
    t = OxmlElement('w:t')
    t.text = '1'
    r.append(t)
    fld.append(r)
    fp._p.append(fld)
    run2 = fp.add_run(' 页')
    _set_font(run2, '宋体', 9)

    doc.core_properties.title = '实验二 小型信息管理系统的设计与实现'
    doc.core_properties.author = '赵文博'
    doc.core_properties.subject = '软件工程实验报告二'
    doc.save(OUTPUT)
    print('saved:', OUTPUT)
    print('tables:', nums.table, 'figures:', nums.figure)
    print('inline shapes:', len(doc.inline_shapes))


if __name__ == '__main__':
    main()
