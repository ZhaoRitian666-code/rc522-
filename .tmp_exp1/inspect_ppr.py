# -*- coding: utf-8 -*-
from docx import Document
from docx.oxml.ns import qn

path = r"E:\CUBEmx\project_package\rc522\实验报告一_基于华为云的系统分析.docx"
doc = Document(path)

def show(cell, idxs, label):
    print(f"--- {label}")
    for i in idxs:
        p = cell.paragraphs[i]
        print(f"[{i}] {p.text[:50]!r}")
        print(p._p.xml[:1600].replace('\n', ' '))
        print()

show(doc.tables[3].rows[3].cells[0], [0, 1, 2, 13, 14, 34, 35], "table3")
show(doc.tables[4].rows[0].cells[0], [0, 1, 2, 21, 22, 23, 26, 27], "table4")

# row height rule
for ti in (3, 4):
    tbl = doc.tables[ti]
    for ri, row in enumerate(tbl.rows):
        trPr = row._tr.trPr
        h = trPr.find(qn('w:trHeight')) if trPr is not None else None
        print(ti, ri, 'hRule=', h.get(qn('w:hRule')) if h is not None else None,
              'val=', h.get(qn('w:val')) if h is not None else None)
