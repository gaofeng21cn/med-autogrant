from __future__ import annotations

import json
import xml.etree.ElementTree as ET
import zipfile
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path

from med_autogrant.cli import main
from med_autogrant.docx_export import export_proposal_to_docx


REPO_ROOT = Path(__file__).resolve().parents[1]
REQUIRED_PARTS = {
    "[Content_Types].xml",
    "_rels/.rels",
    "word/_rels/document.xml.rels",
    "word/styles.xml",
    "word/document.xml",
}


def _assert_valid_docx(path: Path) -> str:
    assert path.is_file()
    assert path.stat().st_size > 0
    with zipfile.ZipFile(path, "r") as zf:
        names = set(zf.namelist())
        assert REQUIRED_PARTS <= names
        for name in names:
            ET.fromstring(zf.read(name))
        return zf.read("word/document.xml").decode("utf-8")


def test_export_proposal_dict_creates_valid_ooxml_docx(tmp_path: Path) -> None:
    proposal = {
        "title": "周细胞乳酸化修饰驱动微血管无复流机制研究 & 靶向干预 <2027>",
        "metadata": {
            "Funding Program": "NSFC General Program",
            "Applicant": "[AUTHOR INPUT: PI Name]",
        },
        "abstract": "本研究探讨缺血再灌注早期周细胞乳酸化调控机制。",
        "keywords": ["心肌梗死", "乳酸化", "微血管无复流"],
        "specific_aims": [
            {"title": "Aim 1", "hypothesis": "Lactylation activates CaSR signaling in pericytes."},
            "Aim 2: Validate targeted inhibition in vivo.",
        ],
        "sections": [
            {
                "heading": "立项依据",
                "body": "急性心肌梗死再灌注后仍有约 28% 患者发生微血管无复流。",
                "bullets": ["临床痛点明确", "前期线索支持 <RNA-seq & proteomics>"],
                "subsections": [
                    {
                        "heading": "关键科学问题",
                        "body": "代谢重编程如何解除钙敏感受体抑制？",
                    }
                ],
            }
        ],
        "tables": [
            {
                "title": "研究计划与预算概览",
                "headers": ["阶段", "经费(万元)"],
                "rows": [["第1年", "15"], ["第2年", "20"]],
            }
        ],
        "references": ["Zhang et al. Circulation. 2025."],
    }
    output = tmp_path / "proposal.docx"

    result = export_proposal_to_docx(proposal, output, prefer_python_docx=False)

    assert result["backend"] == "stdlib_ooxml"
    assert result["section_count"] == 1
    assert result["table_count"] == 2
    xml_text = _assert_valid_docx(output)
    assert "周细胞乳酸化修饰驱动微血管无复流机制研究 &amp; 靶向干预 &lt;2027&gt;" in xml_text
    assert "[AUTHOR INPUT: PI Name]" in xml_text
    assert "Aim 1: Lactylation activates CaSR signaling in pericytes." in xml_text
    assert "研究计划与预算概览" in xml_text
    assert "Zhang et al. Circulation. 2025." in xml_text


def test_cli_export_docx_from_workspace_fixture(tmp_path: Path) -> None:
    workspace = REPO_ROOT / "examples" / "nsfc_workspace_p2c_drafting.json"
    output = tmp_path / "workspace-export.docx"
    stdout, stderr = StringIO(), StringIO()
    with redirect_stdout(stdout), redirect_stderr(stderr):
        exit_code = main(
            [
                "package",
                "export-docx",
                "--input",
                str(workspace),
                "--output",
                str(output),
                "--format",
                "json",
            ]
        )

    assert exit_code == 0
    assert stderr.getvalue() == ""
    payload = json.loads(stdout.getvalue())
    assert payload["ok"] is True
    assert payload["command"] == "export-docx"
    assert payload["output_path"] == str(output.resolve())
    assert payload["byte_size"] > 0
    xml_text = _assert_valid_docx(output)
    assert "nsfc-demo-001" in xml_text
