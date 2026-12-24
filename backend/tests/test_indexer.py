import pytest

from backend.indexer import IndexingError, build_knowledge_base

CASE = """---
case_id: X-1
doc: הסכם
doc_type: contract
version: 3
signed: true
---
# כותרת
> הערה לפני עמוד
## עמוד 2
### סעיף 7 – כותרת הסעיף
שורה ראשונה.
שורה שנייה.
> הערת עורך
### סעיף 8
ללא כותרת.
"""


def write(tmp_path, text, folder="X-1"):
    path = tmp_path / "cases" / folder / "doc.md"
    path.parent.mkdir(parents=True)
    path.write_text(text, encoding="utf-8")


def test_case_metadata_and_sections(tmp_path):
    write(tmp_path, CASE)
    kb = build_knowledge_base(tmp_path)
    first, second = kb.case_chunks
    assert (first.case_id, first.doc, first.doc_type, first.version, first.signed) == (
        "X-1", "הסכם", "contract", 3, True)
    assert (first.page, first.section, first.title) == (2, "7", "כותרת הסעיף")
    assert first.text == "שורה ראשונה.\nשורה שנייה."
    assert (second.section, second.title) == ("8", "")


def test_real_kb_collections_are_separate(kb):
    assert kb.case_ids == ("A-101", "B-202")
    assert {(c.case_id, c.doc_type) for c in kb.case_chunks} == {
        ("A-101", "contract"), ("A-101", "amendment"), ("A-101", "draft"), ("B-202", "contract")}
    assert [c.signed for c in kb.case_chunks if c.doc_type == "draft"] == [False] * 3
    assert all(c.url.startswith("https://") and c.publisher and c.section for c in kb.public_chunks)
    assert not {c.text for c in kb.case_chunks} & {c.text for c in kb.public_chunks}


@pytest.mark.parametrize("old, new, message", [
    ("signed: true", "signed: maybe", "signed"),
    ("version: 3", "version: true", "version"),
    ("doc: הסכם\n", "", "doc"),
    ("---\ncase_id", "case_id", "front matter"),
    ("## עמוד 2\n", "", "needs a page"),
])
def test_bad_documents_are_rejected(tmp_path, old, new, message):
    write(tmp_path, CASE.replace(old, new, 1))
    with pytest.raises(IndexingError, match=message):
        build_knowledge_base(tmp_path)


def test_document_in_the_wrong_case_folder_is_rejected(tmp_path):
    write(tmp_path, CASE, folder="Y-2")
    with pytest.raises(IndexingError, match="does not match its folder"):
        build_knowledge_base(tmp_path)
