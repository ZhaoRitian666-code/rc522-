# -*- coding: utf-8 -*-
"""Focused dump: page breaks and the two Lab-2 content cells."""
from docx import Document
from docx.oxml.ns import qn
from docx.shared import Emu

path = r"E:\CUBEmx\project_package\rc522\实验报告一_基于华为云的系统分析.docx"
doc = Document(path)

print("=== body paragraphs: page breaks ===")
for idx, child in enumerate(doc.element.body.iterchildren()):
    tag = child.tag.split('}')[-1]
    if tag != 'p':
        continue
    texts = child.findall('.//' + qn('w:t'))
    s = ''.join(t.text or '' for t in texts).strip()
    brs = child.findall('.//' + qn('w:br'))
    pbreaks = [b.get(qn('w:type')) for b in brs if b.get(qn('w:type')) == 'page']
    lr = child.findall('.//' + qn('w:lastRenderedPageBreak'))
    if pbreaks or lr or s:
        print(f"p{idx}: text={s[:40]!r} pagebr={len(pbreaks)} lastRendered={len(lr)}")
        if pbreaks:
            print("   XML:", child.xml[:500].replace('\n', ' '))

print("\n=== table 3 merged content cell ===")
cell = doc.tables[3].rows[3].cells[0]
for i, p in enumerate(cell.paragraphs):
    pf = p.paragraph_format
    runs = []
    for r in p.runs:
        runs.append({
            'text': r.text[:40],
            'font': r.font.name,
            'east': r.font.element.rPr.rFonts.get(qn('w:eastAsia')) if r.font.element.rPr is not None and r.font.element.rPr.rFonts is not None else None,
            'size': r.font.size.pt if r.font.size else None,
            'bold': r.font.bold,
        })
    print(f"[{i}] text={p.text!r} align={p.alignment} first={pf.first_line_indent} line={pf.line_spacing} before={pf.space_before} after={pf.space_after} runs={runs}")

print("\n=== table 4 content cell ===")
cell = doc.tables[4].rows[0].cells[0]
for i, p in enumerate(cell.paragraphs):
    pf = p.paragraph_format
    runs = []
    for r in p.runs:
        runs.append({
            'text': r.text[:40],
            'font': r.font.name,
            'east': r.font.element.rPr.rFonts.get(qn('w:eastAsia')) if r.font.element.rPr is not None and r.font.element.rPr.rFonts is not None else None,
            'size': r.font.size.pt if r.font.size else None,
            'bold': r.font.bold,
        })
    print(f"[{i}] text={p.text!r} align={p.alignment} first={pf.first_line_indent} line={pf.line_spacing} before={pf.space_before} after={pf.space_after} runs={runs}")
