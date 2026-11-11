# -*- coding: utf-8 -*-
"""Structural verification of 实验报告二 (body-level layout)."""
import json
import os
import re

from docx import Document

DOCX = r"E:\CUBEmx\project_package\rc522\软件工程大作业\实验报告二_系统的设计与实现.docx"
OUT = r"E:\CUBEmx\project_package\rc522\.tmp_exp1\verify.json"


def main():
    doc = Document(DOCX)
    paras = [p.text.strip() for p in doc.paragraphs]
    text = "\n".join(paras)

    fig_caps = re.findall(r"^图(\d+)\s", text, re.M)
    tab_caps = re.findall(r"^表(\d+)\s", text, re.M)
    heads = [
        p for p in paras
        if (p.startswith("第") and "部分" in p[:6])
        or re.match(r"^[一二三]、", p)
        or re.match(r"^（[一二三四五六七]）", p)
    ]

    header_rows = [[c.text for c in row.cells] for row in doc.tables[1].rows]

    section = doc.sections[0]
    body_xml = doc.element.body.xml

    result = {
        "file_kb": round(os.path.getsize(DOCX) / 1024),
        "top_tables": len(doc.tables),
        "paragraphs": len(paras),
        "figures": len(doc.inline_shapes),
        "fig_captions": fig_caps,
        "table_captions": tab_caps,
        "heading_count": len(heads),
        "headings": heads,
        "header_table_rows": len(doc.tables[1].rows),
        "header_table": header_rows,
        "page_cm": [round(section.page_width.cm, 2), round(section.page_height.cm, 2)],
        "margins_cm": [
            round(section.top_margin.cm, 2),
            round(section.bottom_margin.cm, 2),
            round(section.left_margin.cm, 2),
            round(section.right_margin.cm, 2),
        ],
        "different_first_page": section.different_first_page_header_footer,
        "cantSplit_rows": body_xml.count("cantSplit"),
        "tblHeader_rows": body_xml.count("tblHeader"),
        "content_chars": len(text),
        "template_notes_left": any(
            s in text for s in ["正文中删去此行", "记录所采用的测试工具"]
        ),
    }

    fig_seq = [int(x) for x in fig_caps] == list(range(1, len(fig_caps) + 1))
    tab_seq = [int(x) for x in tab_caps] == list(range(1, len(tab_caps) + 1))
    result["figure_numbering_ok"] = fig_seq
    result["table_numbering_ok"] = tab_seq

    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(result, f, ensure_ascii=False, indent=1)

    print("tables", len(doc.tables), "figures", len(doc.inline_shapes))
    print("fig captions", fig_caps)
    print("table captions 1..", len(tab_caps), "sequential", tab_seq)
    print("headings", len(heads))
    print("header rows", len(doc.tables[1].rows))
    print("template notes left", result["template_notes_left"])
    print("file KB", result["file_kb"], "content chars", result["content_chars"])


if __name__ == "__main__":
    main()
