# -*- coding: utf-8 -*-
from docx import Document
from docx.oxml.ns import qn

path = r"E:\CUBEmx\project_package\rc522\实验报告一_基于华为云的系统分析.docx"
doc = Document(path)

for ti, ri in ((3, 3), (4, 0)):
    tr = doc.tables[ti].rows[ri]._tr
    trPr = tr.trPr
    print(f"table{ti} row{ri} trPr:", trPr.xml.replace('\n', ' ')[:800] if trPr is not None else None)

print("\nstyles containing table/grid:")
for s in doc.styles:
    if 'Table' in s.name or '网格' in s.name or '表' in s.name:
        print(repr(s.name), s.type)

print("\nheaders:")
for sec in doc.sections:
    for p in sec.header.paragraphs:
        print('HEADER:', repr(p.text))
    for p in sec.footer.paragraphs:
        print('FOOTER:', repr(p.text))

print("\nnumbering part present:", doc.part.package is not None)
