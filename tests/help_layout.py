"""Inspect native help pages the way the catalog tests describe them."""

from src.hotkey import notes_help


def _render(**options):
    """Render one page and require success.

    Parameters: options - help_request arguments.
    Returns: the renderer's result.
    """
    print(f"options={sorted(options)}")
    result = notes_help.run_help_renderer(notes_help.help_request(**options))
    assert "error" not in result, result
    print(f"pages={result['pages']}")
    return result


def help_page_count(row_budget, query="", search_active=False, sections=notes_help.HELP_SECTIONS):
    """Count the pages of a sheet.

    Parameters: row_budget - overlay rows; query - search; search_active - box open; sections - catalog.
    Returns: the page count.
    """
    print(f"row_budget={row_budget} query={query!r}")
    result = _render(
        page_index=0, row_budget=row_budget, query=query, search_active=search_active, sections=sections,
    )["pages"]
    print(result)
    return result


def terminal_help_page_count(row_budget):
    """Count the pages of the terminal sheet.

    Parameters: row_budget - overlay rows.
    Returns: the page count.
    """
    print(f"row_budget={row_budget}")
    result = help_page_count(row_budget, sections=notes_help.TERMINAL_HELP_SECTIONS)
    print(result)
    return result


def help_pages(row_budget, query="", search_active=False, sections=notes_help.HELP_SECTIONS):
    """Collect the body rows of every page.

    Parameters: row_budget - overlay rows; query - search; search_active - box open; sections - catalog.
    Returns: one list of rows per page, without title, search box and footer.
    """
    print(f"row_budget={row_budget} query={query!r}")
    options = {"row_budget": row_budget, "query": query, "search_active": search_active, "sections": sections}
    first = 2 if query or search_active else 1
    result = [
        _render(page_index=page, **options)["text"].split("\n")[first:-1]
        for page in range(_render(page_index=0, **options)["pages"])
    ]
    print(f"pages={len(result)}")
    return result


def help_match_count(query, sections=notes_help.HELP_SECTIONS):
    """Read the match count shown in the search box.

    Parameters: query - search, blank matches everything; sections - catalog.
    Returns: the number of matching hotkeys.
    """
    print(f"query={query!r}")
    row = _render(page_index=0, row_budget=40, query=query or " ", sections=sections)["text"].split("\n")[1]
    result = int(row.rsplit("(", 1)[1].split()[0])
    print(result)
    return result


def filter_help_sections(query, sections=notes_help.HELP_SECTIONS):
    """Find the hotkeys a search keeps by searching each one alone.

    Parameters: query - search, blank matches everything; sections - catalog.
    Returns: the sections that still have entries.
    """
    print(f"query={query!r}")
    result = []
    for section in sections:
        entries = tuple(
            entry for entry in section.entries
            if help_match_count(query, (notes_help.HelpSection(section.title, (entry,)),))
        )
        if entries:
            result.append(notes_help.HelpSection(section.title, entries))
    print(f"sections={len(result)}")
    return tuple(result)
