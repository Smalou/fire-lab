"""The "Pod maską" page reads facts from the repository; they must stay true."""

from services import codebase


def test_core_is_streamlit_free():
    assert codebase.streamlit_imports("core") == []


def test_views_do_use_streamlit():
    assert codebase.streamlit_imports("views")


def test_counts_are_plausible():
    assert codebase.count_pages() >= 11
    assert codebase.count_tests() >= 190
    assert codebase.total_lines() > sum(x.lines for x in codebase.layer_stats() if x.name == "core")


def test_every_snippet_resolves():
    for path, fn, _ in codebase.SNIPPETS.values():
        src = codebase.function_source(path, fn)
        assert src and f"def {fn}" in src


def test_fragment_snippet_keeps_decorator():
    assert codebase.function_source("views/post_fire.py", "sequence_experiment").startswith("@st.fragment")


def test_mechanisms_are_all_used():
    rows = codebase.mechanism_usage()
    assert all(r["Użycia"] > 0 for r in rows), [r["Mechanizm"] for r in rows if not r["Użycia"]]
