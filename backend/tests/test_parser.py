from pathlib import Path
from unittest.mock import patch

from app.embeddings import Embeddings
from app.parser import CHUNK_SIZE, OVERLAP, article_paths, parse_article
from tokenizers import Tokenizer, models, pre_tokenizers


def test_vitepress_paths_and_headings(tmp_path):
    for name in (
        "index.md",
        "public/readme.md",
        ".vitepress/nested/page.md",
        "about.md",
        "ai/index.md",
    ):
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.touch()
    assert set(article_paths(tmp_path)) == {Path("about.md"), Path("ai/index.md")}

    raw = """---
title: "Справочник: поиск"
---
# Другое название
Введение.
## 1. Ёж и **чай**
Первый раздел.
~~~python
## Это комментарий в коде
~~~
## 1. Ёж и чай
Второй раздел.
### Условия {#rules}
::: info
См. [статью](/about).
:::
"""
    chunks = list(parse_article(Path("ai/index.md"), raw.encode(), lambda text: []))
    assert [chunk.url for chunk in chunks] == [
        "/ai/",
        "/ai/#_1-еж-и-чаи",
        "/ai/#_1-еж-и-чаи-1",
        "/ai/#rules",
    ]
    assert {chunk.title for chunk in chunks} == {"Справочник: поиск"}
    assert "комментарий в коде" in chunks[1].text
    assert chunks[-1].section == "Условия"
    assert chunks[-1].text == "См. статью."


def test_long_section_preserves_the_tail_and_overlap(tmp_path):
    tokenizer = Tokenizer(models.WordLevel({"[UNK]": 0}, unk_token="[UNK]"))
    tokenizer.pre_tokenizer = pre_tokenizers.WhitespaceSplit()
    tokenizer.enable_truncation(max_length=512)
    tokenizer.enable_padding()
    with patch("app.embeddings.TextEmbedding") as model:
        model.return_value.model.tokenizer = tokenizer
        encoder = Embeddings(tmp_path)
    words = [f"word{i}" for i in range(1200)]
    raw = "# Заголовок\n## Длинная секция\n" + " ".join(words)
    chunks = list(parse_article(Path("long.md"), raw.encode(), encoder.offsets))
    assert all(c.title == "Заголовок" and c.url == "/long#длинная-секция" for c in chunks)
    assert chunks[0].text.split() == words[:CHUNK_SIZE]
    assert chunks[1].text.split()[:OVERLAP] == words[CHUNK_SIZE - OVERLAP : CHUNK_SIZE]
    recovered = chunks[0].text.split()
    for chunk in chunks[1:]:
        recovered.extend(chunk.text.split()[OVERLAP:])
    assert recovered == words
