import re
import unicodedata
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import quote

import yaml
from markdown_it import MarkdownIt
from markdown_it.token import Token

MARKDOWN = MarkdownIt("commonmark").enable("table")
FRONTMATTER = re.compile(r"\A---[ \t]*\n(.*?)^---[ \t]*(?:\n|\Z)", re.MULTILINE | re.DOTALL)
CUSTOM_ID = re.compile(r"\s*\{#([^\s{}]+)\}\s*$")
CHUNK_SIZE = 400
OVERLAP = 64


@dataclass(frozen=True)
class Chunk:
    title: str
    section: str | None
    url: str
    text: str


def article_paths(docs_dir: Path) -> Iterator[Path]:
    if not docs_dir.is_dir():
        raise FileNotFoundError(f"Каталог статей не найден: {docs_dir}")
    for path in sorted(docs_dir.rglob("*.md")):
        relative = path.relative_to(docs_dir)
        if relative.parts[0] in {".vitepress", "public"} or relative == Path("index.md"):
            continue
        if path.is_file() and not path.is_symlink():
            yield relative


def vitepress_slugify(text: str) -> str:
    """Keep anchors in sync with @mdit-vue/shared, including Russian й and ё."""
    normalized = unicodedata.normalize("NFKD", text)
    normalized = re.sub(r"[\u0000-\u001f\u0300-\u036f]", "", normalized)
    slug = re.sub(r"""[\s~\x60!@#$%^&*()\-_+=[\]{}|\\;:"'“”‘’<>,.?/]+""", "-", normalized)
    return re.sub(r"^([0-9])", r"_\1", slug.strip("-")).lower()


def table_rows(text: str) -> Iterator[str]:
    """Keep row-level matches attached to their full table and section."""
    if "|" not in text:
        return
    lines = text.split("\n")
    for token in MARKDOWN.parse(text):
        if token.type == "tbody_open" and token.map:
            start, end = token.map
            yield from lines[start:end]


def _heading(token: Token, used: set[str]) -> tuple[str, str]:
    title = "".join(
        child.content for child in token.children or [] if child.type in {"text", "code_inline"}
    ).strip()
    custom = CUSTOM_ID.search(title)
    if custom:
        title = title[: custom.start()].strip()
        anchor = custom[1]
    else:
        anchor = vitepress_slugify(title)
    candidate = anchor
    suffix = 1
    while candidate in used:
        candidate = f"{anchor}-{suffix}"
        suffix += 1
    used.add(candidate)
    return title, candidate


def _sections(path: Path, markdown: str) -> Iterator[Chunk]:
    markdown = markdown.replace("\r\n", "\n").replace("\r", "\n")
    title = ""
    frontmatter = FRONTMATTER.match(markdown)
    if frontmatter:
        metadata = yaml.safe_load(frontmatter[1]) or {}
        title = str(metadata.get("title") or "").strip()
        markdown = markdown[frontmatter.end() :]

    url = "/" + quote(path.with_suffix("").as_posix())
    if path.stem == "index":
        url = url.removesuffix("index")
    lines = markdown.split("\n")
    tokens = MARKDOWN.parse(markdown)
    used: set[str] = set()
    headings: list[tuple[int, str | None, str]] = [(0, None, url)]
    for i, token in enumerate(tokens):
        if not token.map:
            continue
        start, end = token.map
        if token.type == "html_block":
            lines[start:end] = [""] * (end - start)
        if token.type != "heading_open":
            continue
        heading, anchor = _heading(tokens[i + 1], used)
        if token.tag == "h1":
            title = title or heading
        elif token.tag in {"h2", "h3"}:
            headings.append((start, heading, f"{url}#{anchor}" if anchor else url))
        else:
            continue
        lines[start:end] = [""] * (end - start)

    for i, (start, section, source_url) in enumerate(headings):
        end = headings[i + 1][0] if i + 1 < len(headings) else len(lines)
        text = "\n".join(line for line in lines[start:end] if not line.lstrip().startswith(":::"))
        text = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", text)
        text = re.sub(r"\n{3,}", "\n\n", text).strip()
        if text:
            yield Chunk(title or path.stem, section, source_url, text)


def parse_article(
    path: Path, raw: bytes, offsets: Callable[[str], list[tuple[int, int]]]
) -> Iterator[Chunk]:
    """Split long sections on E5 token boundaries, preserving their source URL."""
    for section in _sections(path, raw.decode("utf-8-sig")):
        spans = offsets(section.text)
        if len(spans) <= CHUNK_SIZE:
            yield section
            continue
        start = 0
        while start < len(spans):
            end = min(start + CHUNK_SIZE, len(spans))
            text = section.text[spans[start][0] : spans[end - 1][1]].strip()
            yield Chunk(section.title, section.section, section.url, text)
            if end == len(spans):
                break
            start = end - OVERLAP
