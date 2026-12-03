"""Facts about FIRE Lab's own source code, read live from the repository files.

Used by the "Pod maską" page, so the numbers shown during a presentation always
match the deployed code (no hand-maintained counters). Pure Python: no Streamlit.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

LAYERS: dict[str, str] = {
    "core": "Silnik obliczeniowy: Markowitz, CAPM, backtest, Monte Carlo, podatki, obligacje. Czysty Python, bez Streamlita.",
    "services": "Logika aplikacji: stan sesji, baza danych, dane rynkowe, kreator, logowanie, raporty.",
    "views": "Strony aplikacji (Streamlit): tylko formularze, wykresy i wywołania usług.",
    "components": "Wspólne klocki interfejsu: wykresy, motyw, karty KPI, ilustracje.",
    "tests": "Testy automatyczne: modele finansowe, baza, kreator i interfejs przez AppTest.",
    "scripts": "Narzędzia uruchamiane ręcznie: pobranie notowań, migracja SQLite → PostgreSQL.",
}

# Streamlit mechanisms worth talking about: pattern -> (label, why it matters)
MECHANISMS: dict[str, tuple[str, str]] = {
    "st.navigation": ("st.navigation + st.Page", "Wielostronicowa aplikacja z menu w sekcjach i własnymi adresami stron."),
    "st.session_state": ("st.session_state", "Stan sesji: szkic kreatora i aktywny scenariusz między stronami i kliknięciami."),
    "st.cache_data": ("st.cache_data", "Wyniki kosztownych obliczeń zapamiętane dla tych samych argumentów."),
    "st.form": ("st.form", "Grupuje pola: ciężkie obliczenia startują raz, po zatwierdzeniu, a nie przy każdej zmianie."),
    "st.fragment": ("st.fragment", "Przelicza tylko fragment strony zamiast całego skryptu."),
    "st.data_editor": ("st.data_editor", "Edytowalna tabela jako formularz: wagi portfela, konta, obligacje, zdarzenia."),
    "st.dialog": ("st.dialog", "Okna modalne: powitanie kreatora, edycja i usuwanie scenariuszy."),
    "st.login": ("st.login", "Logowanie przez Google (OpenID Connect) bez własnego backendu."),
    "st.query_params": ("st.query_params", "Adresy, które da się udostępnić: wybrany scenariusz i krok kreatora."),
    "st.download_button": ("st.download_button", "Eksport: raporty, CSV, JSON z danymi użytkownika."),
    "AppTest": ("streamlit.testing (AppTest)", "Testy interfejsu bez przeglądarki: każda strona się renderuje, przyciski działają."),
}

SNIPPETS: dict[str, tuple[str, str, str]] = {
    # key -> (file, function name, caption)
    "Brak zaglądania w przyszłość": ("tests/test_backtest.py", "test_no_lookahead",
                                     "Zmieniam dane po miesiącu k i sprawdzam, że żadna decyzja do miesiąca k się nie zmieniła."),
    "Dekompozycja ryzyka": ("core/portfolio.py", "risk_contributions",
                            "Dekompozycja Eulera: udziały aktywów w zmienności portfela sumują się do σ."),
    "Ryzyko sekwencji": ("core/sequence.py", "simulate_sequence",
                         "Wypłata na początku roku, potem stopa zwrotu. Tylko tyle wystarczy, żeby kolejność zaczęła mieć znaczenie."),
    "st.fragment w praktyce": ("views/post_fire.py", "sequence_experiment",
                               "Eksperyment z ekranu „Życie po FIRE”: suwaki przeliczają tylko ten fragment strony."),
}


@dataclass(frozen=True)
class LayerStats:
    name: str
    files: int
    lines: int
    description: str


def _py_files(folder: Path) -> list[Path]:
    return sorted(p for p in folder.rglob("*.py") if "__pycache__" not in p.parts)


def _all_sources(root: Path = ROOT) -> list[Path]:
    files = [root / "app.py"] if (root / "app.py").exists() else []
    for layer in LAYERS:
        if (root / layer).is_dir():
            files += _py_files(root / layer)
    return files


def _code_lines(path: Path) -> int:
    """Non-empty lines (comments and docstrings included: they are part of the code base)."""
    return sum(1 for line in path.read_text(encoding="utf-8").splitlines() if line.strip())


def layer_stats(root: Path = ROOT) -> list[LayerStats]:
    out = []
    for name, desc in LAYERS.items():
        folder = root / name
        if not folder.is_dir():
            continue
        files = _py_files(folder)
        out.append(LayerStats(name, len(files), sum(_code_lines(f) for f in files), desc))
    return out


def total_lines(root: Path = ROOT) -> int:
    return sum(_code_lines(f) for f in _all_sources(root))


def count_tests(root: Path = ROOT) -> int:
    """Test functions (``def test_*``) in the tests package; parametrised cases count once."""
    n = 0
    for f in _py_files(root / "tests"):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        n += sum(1 for node in ast.walk(tree)
                 if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_"))
    return n


def count_pages(root: Path = ROOT) -> int:
    return len(re.findall(r"\bst\.Page\(", (root / "app.py").read_text(encoding="utf-8")))


def streamlit_imports(folder: str, root: Path = ROOT) -> list[str]:
    """Files in ``folder`` that import streamlit (an empty list proves the layer is UI-free)."""
    hits = []
    for f in _py_files(root / folder):
        tree = ast.parse(f.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = ([a.name for a in node.names] if isinstance(node, ast.Import)
                     else [node.module or ""] if isinstance(node, ast.ImportFrom) else [])
            if any(n == "streamlit" or n.startswith("streamlit.") for n in names):
                hits.append(str(f.relative_to(root)))
                break
    return hits


def mechanism_usage(root: Path = ROOT) -> list[dict]:
    """How often each Streamlit mechanism is used and in which files (app code + tests)."""
    own = {Path(__file__).resolve(), (root / "views" / "under_the_hood.py").resolve(),
           (root / "tests" / "test_codebase.py").resolve()}  # don't count this page itself
    files = [f for f in _all_sources(root) if f.resolve() not in own]
    texts = {f: f.read_text(encoding="utf-8") for f in files}
    rows = []
    for pattern, (label, why) in MECHANISMS.items():
        rx = re.compile(re.escape(pattern) + r"\b")
        where = {str(f.relative_to(root)): len(rx.findall(t)) for f, t in texts.items()}
        where = {k: v for k, v in where.items() if v}
        rows.append({"Mechanizm": label, "Użycia": sum(where.values()), "Po co": why,
                     "Gdzie": ", ".join(sorted(where, key=lambda k: -where[k])[:4]) + ("…" if len(where) > 4 else "")})
    return rows


def function_source(rel_path: str, name: str, root: Path = ROOT) -> str | None:
    """Source of a top-level (or nested) function, decorators included, read from the file."""
    path = root / rel_path
    if not path.exists():
        return None
    text = path.read_text(encoding="utf-8")
    for node in ast.walk(ast.parse(text)):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == name:
            start = min([d.lineno for d in node.decorator_list] + [node.lineno])
            return "\n".join(text.splitlines()[start - 1: node.end_lineno])
    return None


def dependencies(root: Path = ROOT) -> list[tuple[str, str]]:
    """Pinned packages from requirements.txt as (name, version)."""
    out = []
    for line in (root / "requirements.txt").read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if "==" in line:
            name, ver = line.split("==", 1)
            out.append((name.strip(), ver.strip()))
    return out
