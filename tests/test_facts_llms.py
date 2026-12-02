from __future__ import annotations

import textwrap
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path

import pytest

from limen_common.facts import ANSWER_RULES, SHARED_RULES, answer_rules, rounded, stamp
from limen_common.llms import Page, Site, api_markdown, build, llms_full, llms_txt, main


def test_stamp() -> None:
    rome = timezone(timedelta(hours=2))
    assert stamp(datetime(2026, 10, 10, 8, 0, 30, tzinfo=rome)) == "2026-10-10T06:00Z"
    assert stamp(datetime(2026, 10, 10, 6, 0, 30, tzinfo=UTC), "seconds") == "2026-10-10T06:00:30Z"
    with pytest.raises(ValueError, match="no zone"):
        stamp(datetime(2026, 10, 10))


def test_rounded() -> None:
    assert rounded(1.26) == 1.3
    assert rounded(-0.001, 2) == 0.0
    assert str(rounded(-0.001, 2)) == "0.0"
    assert rounded(None) is None
    assert rounded(float("nan")) is None


def test_answer_rules() -> None:
    assert ANSWER_RULES.startswith("Rules for whoever answers with these facts:")
    assert all(line.startswith(("- ", "  ")) for line in ANSWER_RULES.splitlines()[2:])
    assert "not measured" in ANSWER_RULES and "112" in ANSWER_RULES
    text = answer_rules("Rain over   Italy\nfrom the DPC radar.", "rain_ahead is a forecast.", "  ")
    head, _, rules = text.partition("\n\n")
    assert head == "Rain over Italy from the DPC radar."
    assert rules.count("\n- ") == len(SHARED_RULES) + 1
    assert text.rstrip().endswith("- rain_ahead is a forecast.")
    alone = answer_rules("Rain.", "Only this.", shared=False)
    assert alone == "Rain.\n\nRules for whoever answers with these facts:\n\n- Only this.\n"
    assert answer_rules("Rain.", shared=False) == "Rain.\n"
    with pytest.raises(ValueError, match="about"):
        answer_rules("  ")


ZENSICAL = """\
[project]
site_name = "demo-lib"
site_url = "https://example.org/demo-lib"
repo_url = "https://github.com/example/demo-lib"
nav = [
  {"Guide" = "index.md"},
  "notes.md",
  {"API" = [{"demo" = "api.md"}]},
  {"Changelog" = "changelog.md"},
]
"""


def make_site(root: Path) -> Site:
    (root / "docs").mkdir()
    (root / "site").mkdir()
    (root / "skills/demo-lib").mkdir(parents=True)
    (root / "src/demo").mkdir(parents=True)
    (root / "zensical.toml").write_text(ZENSICAL)
    (root / "docs/index.md").write_text(
        '<p align="center">\n<img src="logo.png">\n</p>\nThe guide. See :func:`demo.go`.\n'
        '--8<-- "README.md"\n'
    )
    (root / "README.md").write_text("Included readme.\n")
    (root / "docs/notes.md").write_text("Some notes.\n")
    (root / "docs/api.md").write_text("::: demo\n")
    (root / "docs/changelog.md").write_text("## 0.1.0\n")
    (root / "skills/demo-lib/SKILL.md").write_text("# The skill\n")
    (root / "src/demo/__init__.py").write_text(
        textwrap.dedent('''\
        """A demo module, with ``code``.

        More words.
        """

        LIMIT: int = 3
        """How many."""


        def go(x: int, *, y: str = "a", **rest: object) -> int:
            """Go :func:`somewhere`."""
            return x


        async def run(*args: int, z: int) -> None:
            """Run."""


        class Thing:
            """A thing."""

            def size(self) -> int:
                """Its size."""
                return 1

            def _hidden(self) -> None:
                """Hidden."""
        ''')
    )
    return Site(
        root=root,
        skill="skills/demo-lib/SKILL.md",
        summary="A demo library.",
        notes="- Install: `pip install demo-lib`.",
        descriptions={"index.md": "the guide", "notes.md": "notes", "changelog.md": "what changed"},
        links=(("Data", "https://example.org/data", "the data"),),
    )


def test_pages(tmp_path: Path) -> None:
    site = make_site(tmp_path)
    assert site.pages() == [
        Page("", "Guide", "index.md"),
        Page("", "notes", "notes.md"),
        Page("API", "demo", "api.md"),
        Page("", "Changelog", "changelog.md"),
    ]
    assert site.pages()[0].url == "" and site.pages()[1].url == "notes/"
    assert site.url() == "https://example.org/demo-lib/"


def test_llms_txt(tmp_path: Path) -> None:
    text = llms_txt(make_site(tmp_path))
    assert text.startswith("# demo-lib\n\n> A demo library.\n\n- Install:")
    assert "- [Guide](https://example.org/demo-lib/): the guide" in text
    assert (
        "## API\n\n- [demo](https://example.org/demo-lib/api/): A demo module, with `code`" in text
    )
    assert "- [Data](https://example.org/data): the data" in text
    assert "(https://example.org/demo-lib/skills/demo-lib/SKILL.md)" in text


def test_llms_full(tmp_path: Path) -> None:
    text = llms_full(make_site(tmp_path))
    assert "<img" not in text
    assert "See :func:`demo.go`" in text and "Included readme." in text
    assert "## 0.1.0" not in text  # the changelog is skipped
    assert "### `go(x: int, *, y: str = 'a', **rest: object) -> int`" in text
    assert "### `async run(*args: int, z: int) -> None`" in text
    assert "### `class Thing()`" in text and "#### `Thing.size() -> int`" in text
    assert "_hidden" not in text
    assert "### `LIMIT: int`" in text
    assert text.rstrip().endswith("# The skill")


def test_build_and_main(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    site = make_site(tmp_path)
    assert main(site) == 0
    assert (tmp_path / "site/llms.txt").exists()
    assert (tmp_path / "site/skills/demo-lib/SKILL.md").read_text() == "# The skill\n"
    assert "site/llms-full.txt" in capsys.readouterr().out
    assert [p.name for p in build(site)] == ["llms.txt", "llms-full.txt", "SKILL.md"]
    (tmp_path / "site/llms.txt").unlink()
    for p in (tmp_path / "site").rglob("*"):
        if p.is_file():
            p.unlink()
    for p in sorted((tmp_path / "site").rglob("*"), reverse=True):
        p.rmdir()
    (tmp_path / "site").rmdir()
    assert main(site) == 1
    assert "build the site first" in capsys.readouterr().err


def test_a_page_with_no_description_fails(tmp_path: Path) -> None:
    site = make_site(tmp_path)
    (tmp_path / "docs/notes.md").write_text("words\n")
    bare = Site(root=site.root, skill=site.skill, summary="s")
    with pytest.raises(ValueError, match=r"no description for index\.md"):
        llms_txt(bare)
    (tmp_path / "src/demo/__init__.py").write_text("X = 1\n")
    only_api = Site(
        root=site.root,
        skill=site.skill,
        summary="s",
        descriptions={"index.md": "i", "notes.md": "n", "changelog.md": "c"},
    )
    with pytest.raises(ValueError, match="demo has no docstring"):
        llms_txt(only_api)
    assert api_markdown("demo", tmp_path / "src").startswith("## `demo`")
