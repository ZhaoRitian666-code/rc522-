# -*- coding: utf-8 -*-
"""Inspect the Lab 1 docx and the blank Lab 2 template structure."""
import sys
from docx import Document
from docx.shared import Twips

path = r"E:\CUBEmx\project_package\rc522\实验报告一_基于华为云的系统分析.docx"
doc = Document(path)

print("=== body order ===")
from docx.oxml.ns import qn
body = doc.element.body
ti = 0
for child in body.iterchildren():
    tag = child.tag.split('}')[-1]
    if tag == 'tbl':
        print(f"[TABLE {ti}]")
        ti += 1
    elif tag == 'p':
        texts = child.findall('.//' + qn('w:t'))
        s = ''.join(t.text or '' for t in texts).strip()
        if s:
            print(f"  P: {s[:80]}")
        else:
            print("  P: <empty>")

print("\n=== tables ===")
for i, tbl in enumerate(doc.tables):
    print(f"\n--- table {i}: rows={len(tbl.rows)} cols={len(tbl.columns)} style={tbl.style.name if tbl.style else None}")
    for ri, row in enumerate(tbl.rows):
        trh = row._tr.trPr.find(qn('w:trHeight')) if row._tr.trPr is not None else None
        h = trh.get(qn('w:val')) if trh is not None else None
        for ci, cell in enumerate(row.cells):
            paras = cell.paragraphs
            nonempty = sum(1 for p in paras if p.text.strip())
            print(f"  r{ri}c{ci}: paras={len(paras)} nonempty={nonempty} trHeight={h}")
            for p in paras[:3]:
                pf = p.paragraph_format
                print(f"     text={p.text[:60]!r} style={p.style.name!r} align={p.alignment} first_line={pf.first_line_indent} line={pf.line_spacing} after={pf.space_after}")
