"""Reads the Markdown knowledge base and splits it into one chunk per section."""
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

FRONT_MATTER = re.compile(r"\A---\s*\n(.*?)\n---\s*(?:\n|\Z)", re.DOTALL)
PAGE = re.compile(r"^##\s+עמוד\s+(\d+)\s*$")
HEADING = re.compile(r"^###\s+(.+?)\s*$")
CASE_SECTION = re.compile(r"^סעיף\s+(\d+(?:\.\d+)*)\s*(?:[–—:-]\s*(.*))?$")


class IndexingError(Exception):
    """A knowledge base file does not follow the format in plan.md, section 3."""


@dataclass(frozen=True)
class CaseChunk:
    case_id: str
    doc: str
    doc_type: str
    version: int
    signed: bool
    page: int
    section: str
    title: str
    text: str

    @property
    def key(self) -> str:
        return f"{self.case_id}/{self.doc}/{self.page}/{self.section}"

    @property
    def search_text(self) -> str:
        return f"סעיף {self.section} {self.title} {self.text}"


@dataclass(frozen=True)
class PublicChunk:
    case_id: str
    name: str
    publisher: str
    url: str
    accessed: str
    section: str
    text: str

    @property
    def title(self) -> str:
        return self.section

    @property
    def key(self) -> str:
        return f"{self.case_id}/{self.name}/{self.section}"

    @property
    def search_text(self) -> str:
        return f"{self.section} {self.text}"


@dataclass(frozen=True)
class KnowledgeBase:
    """The two collections are never merged (plan.md, section 4.4)."""
    case_chunks: tuple[CaseChunk, ...]
    public_chunks: tuple[PublicChunk, ...]
    case_ids: tuple[str, ...]


def parse_front_matter(raw: str, path: Path, required: dict[str, type]) -> tuple[dict, str]:
    match = FRONT_MATTER.match(raw)
    if not match:
        raise IndexingError(f"{path}: missing front matter")
    try:
        meta = yaml.safe_load(match.group(1))
    except yaml.YAMLError as error:
        raise IndexingError(f"{path}: invalid front matter: {error}") from error
    if not isinstance(meta, dict):
        raise IndexingError(f"{path}: front matter must be key/value pairs")
    for field, expected in required.items():
        # type() and not isinstance(): in Python True is also an int
        if type(meta.get(field)) is not expected or meta[field] == "":
            raise IndexingError(f"{path}: '{field}' must be a non-empty {expected.__name__}")
    if meta["case_id"] != path.parent.name:
        raise IndexingError(f"{path}: case_id {meta['case_id']} does not match its folder")
    return meta, raw[match.end():]


def split_sections(body: str) -> list[tuple[int | None, str, str]]:
    """Returns (page, heading, text) per '###' heading. Editorial '>' notes are not evidence."""
    sections: list[tuple[int | None, str, list[str]]] = []
    page = None
    is_open = False
    for line in body.splitlines():
        if page_match := PAGE.match(line):
            page, is_open = int(page_match.group(1)), False
        elif heading := HEADING.match(line):
            sections.append((page, heading.group(1), []))
            is_open = True
        elif line.startswith("#"):
            is_open = False
        elif is_open and line.strip() and not line.lstrip().startswith(">"):
            sections[-1][2].append(line.strip())
    return [(p, h, "\n".join(lines)) for p, h, lines in sections if lines]


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8-sig")


def parse_case_file(path: Path) -> list[CaseChunk]:
    meta, body = parse_front_matter(
        _read(path), path, {"case_id": str, "doc": str, "doc_type": str, "version": int, "signed": bool})
    chunks = []
    for page, heading, text in split_sections(body):
        section = CASE_SECTION.match(heading)
        if page is None or not section:
            raise IndexingError(f"{path}: '{heading}' needs a page and a 'סעיף N' heading")
        chunks.append(CaseChunk(
            case_id=meta["case_id"], doc=meta["doc"], doc_type=meta["doc_type"],
            version=meta["version"], signed=meta["signed"], page=page,
            section=section.group(1), title=section.group(2) or "", text=text))
    if not chunks:
        raise IndexingError(f"{path}: no sections found")
    return chunks


def parse_public_file(path: Path) -> list[PublicChunk]:
    meta, body = parse_front_matter(
        _read(path), path, {"case_id": str, "source": str, "publisher": str, "url": str})
    chunks = [PublicChunk(
        case_id=meta["case_id"], name=meta["source"], publisher=meta["publisher"], url=meta["url"],
        accessed=str(meta.get("accessed", "")), section=heading, text=text)
        for _, heading, text in split_sections(body)]
    if not chunks:
        raise IndexingError(f"{path}: no sections found")
    return chunks


def build_knowledge_base(kb_dir: Path) -> KnowledgeBase:
    case_chunks = [c for p in sorted((kb_dir / "cases").glob("*/*.md")) for c in parse_case_file(p)]
    public_chunks = [c for p in sorted((kb_dir / "public").glob("*/*.md")) for c in parse_public_file(p)]
    if not case_chunks:
        raise IndexingError(f"{kb_dir / 'cases'}: no case documents found")
    return KnowledgeBase(tuple(case_chunks), tuple(public_chunks),
                         tuple(sorted({c.case_id for c in case_chunks})))
