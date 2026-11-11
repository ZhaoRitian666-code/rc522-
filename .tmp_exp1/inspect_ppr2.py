# -*- coding: utf-8 -*-
from docx import Document
from docx.oxml.ns import qn

path = r"E:\CUBEmx\project_package\rc522\实验报告一_基于华为云的系统分析.docx"
doc = Document(path)

def compact(el):
    if el is None:
        return None
    import re
    x = el.xml
    # strip namespace declarations
    x = re.sub(r'\s+xmlns:[a-zA-Z0-9]+="[^"]*"', '', x)
    x = re.sub(r'\s+mc:Ignorable="[^"]*"', '', x)
    return x

def show(cell, idxs, label):
    print(f"=== {label}")
    for i in idxs:
        p = cell.paragraphs[i]
        print(f"[{i}] {p.text[:45]!r}")
        print("  pPr:", compact(p._p.pPr))
        if p.runs:
            print("  r0Pr:", compact(p.runs[0]._r.rPr))
        print()

show(doc.tables[3].rows[3].cells[0], [0, 1, 13, 14, 34, 35], "table3 headings")
show(doc.tables[4].rows[0].cells[0], [0, 1, 2, 21, 22, 32, 33], "table4 headings")

sec = doc.sections[0]
print("page", sec.page_width.cm, sec.page_height.cm)
print("margins", sec.top_margin.cm, sec.bottom_margin.cm, sec.left_margin.cm, sec.right_margin.cm)
