"""Export structured grant proposals or MAG workspaces to real OOXML .docx files.

Uses python-docx when installed, otherwise falls back to a zero-dependency
stdlib zipfile + WordprocessingML generator so exports work in bare Python 3.12+.
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
from typing import Any, Mapping
from xml.sax.saxutils import escape
import zipfile

_CONTENT_TYPES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
  <Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
  <Default Extension="xml" ContentType="application/xml"/>
  <Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>
  <Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>
</Types>
"""

_ROOT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>
</Relationships>
"""

_DOCUMENT_RELS_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
  <Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>
"""

_STYLES_XML = """<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<w:styles xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">
  <w:docDefaults>
    <w:rPrDefault>
      <w:rPr>
        <w:rFonts w:ascii="Calibri" w:hAnsi="Calibri" w:eastAsia="Songti SC" w:cs="Calibri"/>
        <w:sz w:val="22"/>
        <w:szCs w:val="22"/>
      </w:rPr>
    </w:rPrDefault>
    <w:pPrDefault>
      <w:pPr>
        <w:spacing w:after="120" w:line="276" w:lineRule="auto"/>
      </w:pPr>
    </w:pPrDefault>
  </w:docDefaults>
  <w:style w:type="paragraph" w:default="1" w:styleId="Normal">
    <w:name w:val="Normal"/>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Title">
    <w:name w:val="Title"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:spacing w:before="120" w:after="200"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="36"/><w:szCs w:val="36"/><w:color w:val="1B365D"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading1">
    <w:name w:val="heading 1"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="240" w:after="100"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="28"/><w:szCs w:val="28"/><w:color w:val="1F4E79"/></w:rPr>
  </w:style>
  <w:style w:type="paragraph" w:styleId="Heading2">
    <w:name w:val="heading 2"/>
    <w:basedOn w:val="Normal"/>
    <w:pPr><w:keepNext/><w:spacing w:before="160" w:after="80"/></w:pPr>
    <w:rPr><w:b/><w:sz w:val="24"/><w:szCs w:val="24"/><w:color w:val="2E6E9E"/></w:rPr>
  </w:style>
</w:styles>
"""


def _as_text(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value.strip()
    return str(value).strip()


def _as_paragraphs(value: Any) -> list[str]:
    if isinstance(value, str):
        return [line.strip() for line in value.splitlines() if line.strip()]
    if isinstance(value, list):
        return [text for item in value if (text := _as_text(item))]
    text = _as_text(value)
    return [text] if text else []


def _select_active_draft(document: Mapping[str, Any]) -> Mapping[str, Any]:
    drafts = [item for item in document.get("application_drafts", []) if isinstance(item, Mapping)]
    if not drafts:
        return {}
    selection = document.get("current_selection")
    active_id = selection.get("active_draft_id") if isinstance(selection, Mapping) else None
    if isinstance(active_id, str) and active_id:
        for draft in drafts:
            if draft.get("draft_id") == active_id:
                return draft
    return drafts[-1]


def proposal_from_workspace(document: Mapping[str, Any]) -> dict[str, Any]:
    """Normalize a MAG workspace document into a structured proposal dictionary."""
    draft = _select_active_draft(document)
    brief = document.get("funding_opportunity_brief")
    brief_map = brief if isinstance(brief, Mapping) else {}
    applicant = document.get("applicant_profile")
    applicant_map = applicant if isinstance(applicant, Mapping) else {}

    title = (
        _as_text(draft.get("project_title"))
        or _as_text(document.get("title"))
        or _as_text(brief_map.get("funding_program"))
        or _as_text(document.get("workspace_id"))
        or "Medical Grant Proposal"
    )
    metadata: dict[str, str] = {}
    for label, raw in (
        ("Workspace ID", document.get("workspace_id")),
        ("Grant Run ID", document.get("grant_run_id")),
        ("Lifecycle Stage", document.get("lifecycle_stage")),
        ("Funding Program", brief_map.get("funding_program") or brief_map.get("program_name")),
        ("Applicant", applicant_map.get("applicant_name") or applicant_map.get("name")),
        ("Draft ID", draft.get("draft_id")),
    ):
        text = _as_text(raw)
        if text:
            metadata[label] = text

    specific_aims: list[str] = []
    for card in document.get("scientific_question_cards", []):
        if not isinstance(card, Mapping):
            continue
        q_title = _as_text(card.get("title") or card.get("core_question") or card.get("question"))
        hypothesis = _as_text(card.get("hypothesis") or card.get("working_hypothesis"))
        if q_title and hypothesis:
            specific_aims.append(f"{q_title} — {hypothesis}")
        elif q_title or hypothesis:
            specific_aims.append(q_title or hypothesis)

    sections: list[dict[str, Any]] = []
    for raw_sec in draft.get("sections", []):
        if not isinstance(raw_sec, Mapping):
            continue
        heading = _as_text(raw_sec.get("section_title") or raw_sec.get("heading") or raw_sec.get("title"))
        body = raw_sec.get("content") or raw_sec.get("body") or raw_sec.get("text")
        bullets = _as_paragraphs(raw_sec.get("bullets") or raw_sec.get("key_points"))
        if heading or body or bullets:
            sections.append(
                {
                    "heading": heading or "Section",
                    "body": _as_paragraphs(body),
                    "bullets": bullets,
                }
            )
    if not sections:
        for item in draft.get("outline", []):
            if isinstance(item, Mapping):
                heading = _as_text(item.get("section_title") or item.get("title"))
                body = _as_paragraphs(item.get("summary") or item.get("goal"))
                if heading or body:
                    sections.append({"heading": heading or "Outline Item", "body": body, "bullets": []})

    proposal: dict[str, Any] = {
        "title": title,
        "metadata": metadata,
        "abstract": _as_paragraphs(draft.get("abstract") or draft.get("summary")),
        "keywords": _as_paragraphs(draft.get("keywords")),
        "specific_aims": specific_aims,
        "sections": sections,
        "references": _as_paragraphs(draft.get("references")),
    }
    return proposal


def _normalize_proposal(data: Mapping[str, Any]) -> dict[str, Any]:
    if "application_drafts" in data or "workspace_id" in data:
        return proposal_from_workspace(data)
    metadata = data.get("metadata") if isinstance(data.get("metadata"), Mapping) else {}
    sections: list[dict[str, Any]] = []
    for raw_sec in data.get("sections", []):
        if not isinstance(raw_sec, Mapping):
            continue
        sections.append(
            {
                "heading": _as_text(raw_sec.get("heading") or raw_sec.get("section_title") or raw_sec.get("title")) or "Section",
                "body": _as_paragraphs(raw_sec.get("body") or raw_sec.get("content") or raw_sec.get("text")),
                "bullets": _as_paragraphs(raw_sec.get("bullets")),
                "subsections": [
                    {
                        "heading": _as_text(sub.get("heading") or sub.get("title")) or "Subsection",
                        "body": _as_paragraphs(sub.get("body") or sub.get("content") or sub.get("text")),
                        "bullets": _as_paragraphs(sub.get("bullets")),
                    }
                    for sub in raw_sec.get("subsections", [])
                    if isinstance(sub, Mapping)
                ],
            }
        )
    aims: list[str] = []
    for item in data.get("specific_aims", []):
        if isinstance(item, Mapping):
            t = _as_text(item.get("title") or item.get("aim"))
            d = _as_text(item.get("hypothesis") or item.get("summary") or item.get("description"))
            combined = f"{t}: {d}" if t and d else (t or d)
            if combined:
                aims.append(combined)
        else:
            text = _as_text(item)
            if text:
                aims.append(text)
    tables: list[dict[str, Any]] = []
    for tbl in data.get("tables", []):
        if isinstance(tbl, Mapping):
            headers = [_as_text(h) for h in tbl.get("headers", [])]
            rows = [[_as_text(cell) for cell in row] for row in tbl.get("rows", []) if isinstance(row, list)]
            if headers or rows:
                tables.append({"title": _as_text(tbl.get("title")), "headers": headers, "rows": rows})
    return {
        "title": _as_text(data.get("title") or data.get("project_title")) or "Medical Grant Proposal",
        "metadata": {_as_text(k): _as_text(v) for k, v in metadata.items() if _as_text(k) and _as_text(v)},
        "abstract": _as_paragraphs(data.get("abstract")),
        "keywords": _as_paragraphs(data.get("keywords")),
        "specific_aims": aims,
        "sections": sections,
        "tables": tables,
        "references": _as_paragraphs(data.get("references")),
    }


def _w_p(text: str, *, style: str | None = None, bold: bool = False) -> str:
    p_pr = f'<w:pPr><w:pStyle w:val="{escape(style)}"/></w:pPr>' if style else ""
    r_pr = "<w:rPr><w:b/></w:rPr>" if bold else ""
    escaped = escape(text)
    space_attr = ' xml:space="preserve"' if text != text.strip() or "  " in text else ""
    return f'<w:p>{p_pr}<w:r>{r_pr}<w:t{space_attr}>{escaped}</w:t></w:r></w:p>'


def _w_table(headers: list[str], rows: list[list[str]]) -> str:
    tbl_pr = (
        "<w:tblPr>"
        '<w:tblW w:w="9000" w:type="dxa"/>'
        "<w:tblBorders>"
        '<w:top w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
        '<w:left w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
        '<w:bottom w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
        '<w:right w:val="single" w:sz="4" w:space="0" w:color="BFBFBF"/>'
        '<w:insideH w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        '<w:insideV w:val="single" w:sz="4" w:space="0" w:color="D9D9D9"/>'
        "</w:tblBorders>"
        "</w:tblPr>"
    )
    xml_rows: list[str] = []
    if headers:
        cells = "".join(
            f"<w:tc><w:tcPr><w:shd w:val=\"clear\" w:color=\"auto\" w:fill=\"EAF1F8\"/></w:tcPr>"
            f"{_w_p(cell, bold=True)}</w:tc>"
            for cell in headers
        )
        xml_rows.append(f"<w:tr>{cells}</w:tr>")
    for row in rows:
        cells = "".join(f"<w:tc>{_w_p(cell)}</w:tc>" for cell in row)
        xml_rows.append(f"<w:tr>{cells}</w:tr>")
    return f"<w:tbl>{tbl_pr}{''.join(xml_rows)}</w:tbl>"


def _render_stdlib_ooxml_docx(proposal: dict[str, Any], target: Path) -> None:
    blocks: list[str] = [_w_p(proposal["title"], style="Title")]
    if proposal["metadata"]:
        blocks.append(_w_table(["Field", "Value"], [[k, v] for k, v in proposal["metadata"].items()]))
    if proposal["abstract"]:
        blocks.append(_w_p("Abstract", style="Heading1"))
        blocks.extend(_w_p(p) for p in proposal["abstract"])
    if proposal["keywords"]:
        blocks.append(_w_p(f"Keywords: {'; '.join(proposal['keywords'])}", bold=True))
    if proposal["specific_aims"]:
        blocks.append(_w_p("Specific Aims", style="Heading1"))
        blocks.extend(_w_p(f"{idx}. {aim}") for idx, aim in enumerate(proposal["specific_aims"], start=1))
    for idx, section in enumerate(proposal["sections"], start=1):
        blocks.append(_w_p(f"{idx}. {section['heading']}", style="Heading1"))
        blocks.extend(_w_p(p) for p in section["body"])
        blocks.extend(_w_p(f"• {bullet}") for bullet in section["bullets"])
        for sub_idx, sub in enumerate(section.get("subsections", []), start=1):
            blocks.append(_w_p(f"{idx}.{sub_idx} {sub['heading']}", style="Heading2"))
            blocks.extend(_w_p(p) for p in sub["body"])
            blocks.extend(_w_p(f"• {bullet}") for bullet in sub["bullets"])
    for tbl in proposal.get("tables", []):
        if tbl["title"]:
            blocks.append(_w_p(tbl["title"], style="Heading2"))
        blocks.append(_w_table(tbl["headers"], tbl["rows"]))
    if proposal["references"]:
        blocks.append(_w_p("References", style="Heading1"))
        blocks.extend(_w_p(f"[{idx}] {ref}") for idx, ref in enumerate(proposal["references"], start=1))
    blocks.append(
        "<w:sectPr>"
        '<w:pgSz w:w="11906" w:h="16838"/>'
        '<w:pgMar w:top="1440" w:right="1440" w:bottom="1440" w:left="1440"/>'
        "</w:sectPr>"
    )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{''.join(blocks)}</w:body>"
        "</w:document>"
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=".mag-docx-", suffix=".docx", dir=str(target.parent))
    os.close(fd)
    tmp_path = Path(tmp_name)
    try:
        with zipfile.ZipFile(tmp_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
            zf.writestr("[Content_Types].xml", _CONTENT_TYPES_XML)
            zf.writestr("_rels/.rels", _ROOT_RELS_XML)
            zf.writestr("word/_rels/document.xml.rels", _DOCUMENT_RELS_XML)
            zf.writestr("word/styles.xml", _STYLES_XML)
            zf.writestr("word/document.xml", document_xml)
        os.replace(tmp_path, target)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def _render_python_docx(proposal: dict[str, Any], target: Path) -> None:
    import docx  # type: ignore[import-not-found]

    doc = docx.Document()
    doc.add_heading(proposal["title"], level=0)
    if proposal["metadata"]:
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = "Field"
        table.rows[0].cells[1].text = "Value"
        for k, v in proposal["metadata"].items():
            cells = table.add_row().cells
            cells[0].text = k
            cells[1].text = v
    if proposal["abstract"]:
        doc.add_heading("Abstract", level=1)
        for p in proposal["abstract"]:
            doc.add_paragraph(p)
    if proposal["keywords"]:
        p = doc.add_paragraph()
        p.add_run(f"Keywords: {'; '.join(proposal['keywords'])}").bold = True
    if proposal["specific_aims"]:
        doc.add_heading("Specific Aims", level=1)
        for idx, aim in enumerate(proposal["specific_aims"], start=1):
            doc.add_paragraph(f"{idx}. {aim}")
    for idx, section in enumerate(proposal["sections"], start=1):
        doc.add_heading(f"{idx}. {section['heading']}", level=1)
        for p in section["body"]:
            doc.add_paragraph(p)
        for bullet in section["bullets"]:
            doc.add_paragraph(f"• {bullet}")
        for sub_idx, sub in enumerate(section.get("subsections", []), start=1):
            doc.add_heading(f"{idx}.{sub_idx} {sub['heading']}", level=2)
            for p in sub["body"]:
                doc.add_paragraph(p)
            for bullet in sub["bullets"]:
                doc.add_paragraph(f"• {bullet}")
    for tbl in proposal.get("tables", []):
        if tbl["title"]:
            doc.add_heading(tbl["title"], level=2)
        cols = max([len(tbl["headers"]), *(len(r) for r in tbl["rows"])] or [1])
        table = doc.add_table(rows=0, cols=cols)
        if tbl["headers"]:
            cells = table.add_row().cells
            for ci, val in enumerate(tbl["headers"]):
                cells[ci].text = val
        for row in tbl["rows"]:
            cells = table.add_row().cells
            for ci, val in enumerate(row):
                cells[ci].text = val
    if proposal["references"]:
        doc.add_heading("References", level=1)
        for idx, ref in enumerate(proposal["references"], start=1):
            doc.add_paragraph(f"[{idx}] {ref}")
    target.parent.mkdir(parents=True, exist_ok=True)
    doc.save(str(target))


def export_proposal_to_docx(
    proposal: Mapping[str, Any],
    output_path: str | Path,
    *,
    prefer_python_docx: bool = True,
) -> dict[str, Any]:
    """Write a structured proposal dictionary (or MAG workspace) to a .docx file."""
    normalized = _normalize_proposal(proposal)
    target = Path(output_path).expanduser().resolve()
    backend = "stdlib_ooxml"
    if prefer_python_docx:
        try:
            import docx  # noqa: F401
        except ImportError:
            _render_stdlib_ooxml_docx(normalized, target)
        else:
            backend = "python-docx"
            _render_python_docx(normalized, target)
    else:
        _render_stdlib_ooxml_docx(normalized, target)
    return {
        "backend": backend,
        "output_path": str(target),
        "byte_size": target.stat().st_size,
        "title": normalized["title"],
        "section_count": len(normalized["sections"]),
        "table_count": len(normalized.get("tables", [])) + (1 if normalized["metadata"] else 0),
    }


def export_docx_from_file(input_path: str | Path, output_path: str | Path) -> dict[str, Any]:
    """Load a MAG workspace or structured proposal JSON and export it as .docx."""
    source = Path(input_path).expanduser().resolve()
    payload = json.loads(source.read_text(encoding="utf-8"))
    if not isinstance(payload, Mapping):
        raise ValueError(f"Expected JSON object in {source}")
    result = export_proposal_to_docx(payload, output_path)
    return {
        "ok": True,
        "command": "export-docx",
        "input_path": str(source),
        **result,
    }
