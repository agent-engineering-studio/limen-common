"""``llms.txt``, ``llms-full.txt`` and the agent skill, written into a built site.

``llms.txt`` (https://llmstxt.org) is a site's index for language models: one
link per page, with what it holds. ``llms-full.txt`` is the whole
documentation as plain Markdown, with the API reference rendered from the
docstrings (the same source as the HTML reference), so an assistant reads
everything in one request. The agent skill (``skills/<lib>/SKILL.md``) is
published as is.

Every library had its own ``tools/build_llms.py``, the same 240 lines with a
different summary. Now a library keeps only what is its own, as data::

    # tools/build_llms.py
    from pathlib import Path
    from limen_common.llms import Site, main

    SITE = Site(
        root=Path(__file__).resolve().parent.parent,
        skill="skills/dpc-radar/SKILL.md",
        summary="A small, typed, async Python client for ...",
        notes="- Install: `pip install dpc-radar`. ...",
        descriptions={"index.md": "the guide: ..."},
        links=(("Radar DPC", "https://radar.protezionecivile.gov.it", "the platform"),),
    )

    if __name__ == "__main__":
        raise SystemExit(main(SITE))

The site is described by ``zensical.toml`` (``project.site_name``,
``site_url``, ``repo_url``, ``nav``). A page in the nav with neither a
description nor a ``::: module`` API block fails the build. API pages need
the extra ``[llms]`` (``griffe``).
"""

from __future__ import annotations

import re
import shutil
import sys
import tomllib
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

__all__ = ["Page", "Site", "api_markdown", "build", "llms_full", "llms_txt", "main"]

_INCLUDE = re.compile(r'^--8<-- "(?P<path>[^"]+)"\s*$', re.MULTILINE)
_API = re.compile(r"^::: (?P<module>[\w.]+)\s*$", re.MULTILINE)
_HTML_BLOCK = re.compile(r'^<p align="center">.*?^</p>\n', re.MULTILINE | re.DOTALL)
_ROLE = re.compile(r":(?:mod|func|class|meth|data|attr|exc):`~?([^`]+)`")


@dataclass(frozen=True, slots=True)
class Page:
    """A page of the nav: its group (``""`` at the top), its title and its file."""

    group: str
    title: str
    file: str

    @property
    def url(self) -> str:
        """The page's path from the site root: ``""`` for the index, ``name/`` otherwise."""
        return "" if self.file == "index.md" else self.file.removesuffix(".md") + "/"


@dataclass(frozen=True, slots=True, kw_only=True)
class Site:
    """What a library says of itself; the rest comes from ``zensical.toml``.

    ``links`` are ``(title, url, what)`` for the "Optional" section, after the
    source code. ``skip_full`` are pages left out of ``llms-full.txt`` (long,
    and linked from ``llms.txt``).
    """

    root: Path
    skill: str
    summary: str
    notes: str = ""
    descriptions: Mapping[str, str] = field(default_factory=dict)
    links: Sequence[tuple[str, str, str]] = ()
    skip_full: frozenset[str] = frozenset({"changelog.md"})
    docs: str = "docs"
    out: str = "site"
    config: str = "zensical.toml"

    def project(self) -> dict[str, Any]:
        """``[project]`` of the site's configuration."""
        loaded = tomllib.loads((self.root / self.config).read_text(encoding="utf-8"))
        project: dict[str, Any] = loaded["project"]
        return project

    def pages(self) -> list[Page]:
        """The pages of the nav, in order."""
        return list(_pages(self.project()["nav"]))

    def url(self) -> str:
        """The site's URL, ending in ``/``."""
        return str(self.project()["site_url"]).rstrip("/") + "/"


def main(site: Site) -> int:
    """Write the three files; print their sizes. 1 if the site is not built."""
    out = site.root / site.out
    if not out.is_dir():
        print(f"{out} is not there: build the site first", file=sys.stderr)
        return 1
    for path in build(site):
        print(f"{path.relative_to(site.root)}: {path.stat().st_size:,} bytes")
    return 0


def build(site: Site) -> list[Path]:
    """Write ``llms.txt``, ``llms-full.txt`` and the skill into the built site."""
    out = site.root / site.out
    written = [out / "llms.txt", out / "llms-full.txt", out / site.skill]
    written[0].write_text(llms_txt(site), encoding="utf-8")
    written[1].write_text(llms_full(site), encoding="utf-8")
    written[2].parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(site.root / site.skill, written[2])
    return written


def llms_txt(site: Site) -> str:
    """The index: the summary, the notes, one link per page, then the agent files."""
    project, url = site.project(), site.url()
    sections: dict[str, list[str]] = {}
    for page in site.pages():
        link = f"- [{page.title}]({url}{page.url}): {_describe(site, page.file)}"
        sections.setdefault(page.group or "Docs", []).append(link)
    lines = [f"# {project['site_name']}", "", f"> {site.summary}"]
    if site.notes:
        lines += ["", site.notes.rstrip()]
    for heading, links in sections.items():
        lines += ["", f"## {heading}", "", *links]
    lines += [
        "",
        "## For agents",
        "",
        f"- [Full documentation as text]({url}llms-full.txt): every page above, "
        "with the API reference rendered from the docstrings",
        f"- [Agent skill]({url}{site.skill}): how to use the library and the traps "
        "of the data, for coding agents",
        "",
        "## Optional",
        "",
        f"- [Source code]({project['repo_url']}): the repository",
        *(f"- [{title}]({link}): {what}" for title, link, what in site.links),
        "",
    ]
    return "\n".join(lines)


def llms_full(site: Site) -> str:
    """Every page as Markdown, API pages rendered from the docstrings, then the skill."""
    project, url = site.project(), site.url()
    parts = [f"# {project['site_name']}\n\n> {site.summary}\n\nSource: {url}\n"]
    for page in site.pages():
        if page.file in site.skip_full:
            continue
        label = f"{page.group} / {page.title}" if page.group else page.title
        parts.append(f"\n\n<!-- page: {label} · {url}{page.url} -->\n\n")
        parts.append(_markdown(site, page.file))
    parts.append(f"\n\n<!-- agent skill · {url}{site.skill} -->\n\n")
    parts.append((site.root / site.skill).read_text(encoding="utf-8"))
    return "".join(parts)


def _pages(nav: list[Any], group: str = "") -> Iterator[Page]:
    for item in nav:
        if isinstance(item, str):
            yield Page(group, item.removesuffix(".md"), item)
            continue
        ((title, value),) = item.items()
        if isinstance(value, list):
            yield from _pages(value, title)
        else:
            yield Page(group, title, value)


def _source(site: Site, file: str) -> str:
    return (site.root / site.docs / file).read_text(encoding="utf-8")


def _describe(site: Site, file: str) -> str:
    if file in site.descriptions:
        return site.descriptions[file]
    api = _API.search(_source(site, file))
    if api is None:
        raise ValueError(f"llms: no description for {file}: add it to Site.descriptions")
    doc = _module(site, api["module"]).docstring
    if doc is None:
        raise ValueError(f"llms: {api['module']} has no docstring: describe {file}")
    return _plain(doc.value.split("\n", 1)[0].rstrip("."))


def _markdown(site: Site, file: str) -> str:
    text = _source(site, file)
    text = _INCLUDE.sub(lambda m: (site.root / m["path"]).read_text(encoding="utf-8"), text)
    text = _API.sub(lambda m: api_markdown(m["module"], site.root / "src"), text)
    return _HTML_BLOCK.sub("", text).strip() + "\n"


# The API reference, from the same docstrings mkdocstrings renders.


def _module(site: Site, name: str) -> Any:
    return _load(name, site.root / "src")


def _load(name: str, src: Path) -> Any:
    try:
        import griffe
    except ImportError as exc:  # pragma: no cover - depends on the extra
        raise ImportError("API pages need griffe: pip install 'limen-common[llms]'") from exc
    return griffe.load(name, search_paths=[str(src)])


def api_markdown(name: str, src: Path) -> str:
    """The API reference of module ``name`` (found under ``src``) as Markdown."""
    module = _load(name, src)
    out = [f"## `{name}`", ""]
    if module.docstring:
        out += [_plain(module.docstring.value), ""]
    for member in _public(module):
        out += _member(member, level=3)
    return "\n".join(out)


def _plain(text: str) -> str:
    """Docstring markup as Markdown: Sphinx roles and ``double`` backticks as code."""
    return _ROLE.sub(r"`\1`", text).replace("``", "`")


def _public(obj: Any) -> list[Any]:
    return [
        m
        for n, m in obj.members.items()
        if not n.startswith("_") and not m.is_alias and (m.is_function or m.is_class or m.docstring)
    ]


def _member(member: Any, *, level: int, owner: str = "") -> list[str]:
    hashes = "#" * level
    name = f"{owner}.{member.name}" if owner else member.name
    if member.is_class:
        head = f"class {name}({_params(member)})"
    elif member.is_function:
        prefix = "async " if "async" in member.labels else ""
        returns = f" -> {member.returns}" if member.returns else ""
        head = f"{prefix}{name}({_params(member)}){returns}"
    else:
        annotation = f": {member.annotation}" if member.annotation else ""
        head = f"{name}{annotation}"
    out = [f"{hashes} `{head}`", ""]
    if member.docstring:
        out += [_plain(member.docstring.value), ""]
    if member.is_class:
        for sub in _public(member):
            if sub.is_function or sub.docstring:
                out += _member(sub, level=level + 1, owner=member.name)
    return out


def _params(obj: Any) -> str:
    import griffe

    params = [p for p in obj.parameters if p.name not in ("self", "cls")]
    text: list[str] = []
    star = False
    for p in params:
        if p.kind is griffe.ParameterKind.keyword_only and not star:
            text.append("*")
            star = True
        if p.kind is griffe.ParameterKind.var_positional:
            star = True
        stars = {"var_positional": "*", "var_keyword": "**"}.get(p.kind.name, "")
        item = stars + p.name
        if p.annotation is not None:
            item += f": {p.annotation}"
        if p.default is not None and not stars:  # griffe gives *args a default of ()
            item += f" = {p.default}"
        text.append(item)
    return ", ".join(text)
