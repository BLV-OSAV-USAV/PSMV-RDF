from pathlib import Path

import duckdb
import pytest
from rdflib import Graph

from src.python.db_processing.process_culture_code import process_culture_code
from src.python.db_processing.process_pest_code import process_pest_code
from src.python.create_crops_ttl import crops_ttl
from src.python.create_pests_ttl import pests_ttl
from src.python.utils.helper_functions import load_namespaces

REAL_DB = Path("data/processed/psmv-data.duckdb")

# --------------------------------------------------------------------------
# Synthetic data: Winterroggen has two parents, stored as two rows per
# language, exactly like the source dump
# --------------------------------------------------------------------------
ROGGEN, WINTERGETREIDE, WINTERROGGEN = "R-1", "WG-1", "WR-1"
PEST_PARENT, PEST_CHILD = "P-1", "P-2"

pytestmark = pytest.mark.graph

CODE_ROWS = [
    # code_id, parent_id, language, value, text_key
    (ROGGEN, None, "de", "Roggen", "Culture"),
    (ROGGEN, None, "fr", "Seigle", "Culture"),
    (WINTERGETREIDE, None, "de", "Wintergetreide", "Culture"),
    (WINTERGETREIDE, None, "fr", "Céréales d'automne", "Culture"),
    (WINTERROGGEN, ROGGEN, "de", "Winterroggen", "Culture"),
    (WINTERROGGEN, ROGGEN, "fr", "Seigle d'automne", "Culture"),
    (WINTERROGGEN, WINTERGETREIDE, "de", "Winterroggen", "Culture"),
    (WINTERROGGEN, WINTERGETREIDE, "fr", "Seigle d'automne", "Culture"),
    (PEST_PARENT, None, "de", "Insekten", "Pest"),
    (PEST_CHILD, PEST_PARENT, "de", "Blattläuse", "Pest"),
    (PEST_CHILD, "", "fr", "Pucerons", "Pest"),   # empty parent must be ignored
]


@pytest.fixture
def synthetic_db(tmp_path):
    db = tmp_path / "test.duckdb"
    con = duckdb.connect(str(db))
    con.execute("""
        CREATE TABLE Code (
            code_id VARCHAR, parent_id VARCHAR, language VARCHAR,
            value VARCHAR, text_key VARCHAR
        )
    """)
    con.executemany("INSERT INTO Code VALUES (?, ?, ?, ?, ?)", CODE_ROWS)
    con.close()

    process_culture_code(str(db))
    process_pest_code(str(db))
    return db


def _edges(db, table):
    con = duckdb.connect(str(db), read_only=True)
    rows = set(con.execute(f"SELECT code_id, parent_id FROM {table}").fetchall())
    con.close()
    return rows


def _is_part_of(graph, ns):
    schema = load_namespaces()["schema"]
    prefix = str(ns)
    return {
        (str(s).removeprefix(prefix), str(o).removeprefix(prefix))
        for s, o in graph.subject_objects(schema.isPartOf)
    }


# --------------------------------------------------------------------------
# Unit tests
# --------------------------------------------------------------------------
def test_culture_keeps_all_parents(synthetic_db):
    assert _edges(synthetic_db, "CultureParent") == {
        (WINTERROGGEN, ROGGEN),
        (WINTERROGGEN, WINTERGETREIDE),
    }


def test_culture_code_one_row_per_code(synthetic_db):
    con = duckdb.connect(str(synthetic_db), read_only=True)
    n, n_distinct = con.execute(
        "SELECT count(*), count(DISTINCT code_id) FROM CultureCode"
    ).fetchone()
    con.close()
    assert n == n_distinct == 3


def test_pest_ignores_empty_parent(synthetic_db):
    assert _edges(synthetic_db, "PestParent") == {(PEST_CHILD, PEST_PARENT)}


def test_crops_ttl_has_both_parents(synthetic_db, tmp_path):
    g = crops_ttl(db_path=str(synthetic_db), out_path=str(tmp_path / "crops.ttl"))
    crop_ns = load_namespaces().get("crop") or (str(load_namespaces()["base"]) + "crop/")
    assert _is_part_of(g, crop_ns) == {
        (WINTERROGGEN.lower(), ROGGEN.lower()),
        (WINTERROGGEN.lower(), WINTERGETREIDE.lower()),
    }


def test_pests_ttl_hierarchy(synthetic_db, tmp_path):
    g = pests_ttl(db_path=str(synthetic_db), out_path=str(tmp_path / "pests.ttl"))
    pest_ns = load_namespaces().get("pest") or (str(load_namespaces()["base"]) + "pest/")
    assert _is_part_of(g, pest_ns) == {(PEST_CHILD.lower(), PEST_PARENT.lower())}


# --------------------------------------------------------------------------
# Integration tests against the real dump (skipped if not present)
# --------------------------------------------------------------------------
needs_real_db = pytest.mark.skipif(not REAL_DB.exists(), reason="no processed DB")


@needs_real_db
@pytest.mark.parametrize("text_key,table,code_table", [
    ("Culture", "CultureParent", "CultureCode"),
    ("Pest", "PestParent", "PestCode"),
])
def test_real_db_hierarchy(text_key, table, code_table):
    con = duckdb.connect(str(REAL_DB), read_only=True)

    source = set(con.execute("""
        SELECT DISTINCT code_id, parent_id FROM Code
        WHERE text_key = ? AND parent_id IS NOT NULL AND trim(parent_id) <> ''
    """, [text_key]).fetchall())
    result = set(con.execute(f"SELECT code_id, parent_id FROM {table}").fetchall())

    dangling = con.execute(f"""
        SELECT count(*) FROM {table} e
        LEFT JOIN {code_table} c ON c.code_id = e.parent_id
        WHERE c.code_id IS NULL
    """).fetchone()[0]
    con.close()

    assert result == source, f"missing: {source - result}, extra: {result - source}"
    assert dangling == 0