import duckdb

CONTENT_COLS = ["in_gram_per_litre", "in_gram_per_litre_round", "in_percent", "in_percent_round"]

# Legacy names that differ from the UUID name only in spelling
NAME_ALIASES = [
    ("1,2-benzisothiazol-3(2h)-on", "1,2-benzothiazol-3(2h)-on"),
    # Benzenesulfonic acid C10-14 vs C10-13: pending Fach decision
]


def process_substance_code(db_path: str = "data/processed/psmv-data.duckdb") -> None:
    alias_values = ", ".join(f"('{a}', '{b}')" for a, b in NAME_ALIASES)
    null_content = ",\n               ".join(
        f"CASE WHEN co_formulant_id IS NOT NULL THEN NULL ELSE {c} END AS {c}"
        for c in CONTENT_COLS
    )

    with duckdb.connect(db_path) as con:
        con.execute("""
        CREATE OR REPLACE VIEW code_typed AS
        SELECT *,
            LOWER(TRIM(code_id)) AS norm_id,
            CASE WHEN TRY_CAST(code_id AS INTEGER) IS NOT NULL
                 THEN 'legacy' ELSE 'uuid' END AS id_type
        FROM Code
        WHERE text_key = 'Substance';

        CREATE OR REPLACE VIEW pivot_vals AS
        SELECT
            norm_id AS nk_codetable_substance_id,
            id_type,
            MAX(CASE WHEN language = 'en' THEN value END) AS EN,
            MAX(CASE WHEN language = 'de' THEN value END) AS DE,
            MAX(CASE WHEN language = 'fr' THEN value END) AS FR,
            MAX(CASE WHEN language = 'it' THEN value END) AS IT
        FROM code_typed
        GROUP BY norm_id, id_type;
        """)

        con.execute(f"""
        CREATE OR REPLACE TABLE ProductIngredientCode AS
        WITH name_alias(from_name, to_name) AS (VALUES {alias_values}),
        base AS (
            SELECT i.*, p.id_type, p.EN, p.DE, p.FR, p.IT,
                   TRY_CAST(i.nk_codetable_substance_id AS INTEGER) IS NOT NULL AS is_legacy,
                   COALESCE(a.to_name, LOWER(TRIM(COALESCE(i.public_name_de, p.DE)))) AS name_norm
            FROM ProductIngredient i
            LEFT JOIN pivot_vals p
                ON LOWER(TRIM(i.nk_codetable_substance_id)) = p.nk_codetable_substance_id
            LEFT JOIN name_alias a
                ON a.from_name = LOWER(TRIM(COALESCE(i.public_name_de, p.DE)))
        ),
        -- exact co-formulant duplicates from the source: keep one
        dedup AS (
            SELECT * FROM base
            QUALIFY co_formulant_id IS NULL
                 OR ROW_NUMBER() OVER (PARTITION BY product_ref_or_id, co_formulant_id) = 1
        )
        SELECT * EXCLUDE (is_legacy, name_norm)
               REPLACE (
               {null_content}
               )
        FROM dedup d
        -- legacy row with a UUID twin in the same product: drop
        WHERE NOT (
            d.is_legacy
            AND EXISTS (
                SELECT 1 FROM dedup u
                WHERE NOT u.is_legacy
                  AND u.product_ref_or_id = d.product_ref_or_id
                  AND u.name_norm = d.name_norm
            )
        )
        """)

        n_src = con.execute("SELECT COUNT(*) FROM ProductIngredient").fetchone()[0]
        n_out = con.execute("SELECT COUNT(*) FROM ProductIngredientCode").fetchone()[0]
        n_coform_content = con.execute(f"""
            SELECT COUNT(*) FROM ProductIngredientCode
            WHERE co_formulant_id IS NOT NULL
              AND ({" OR ".join(f"{c} IS NOT NULL" for c in CONTENT_COLS)})
        """).fetchone()[0]

    if n_out > n_src:
        raise RuntimeError(f"ProductIngredientCode fan-out: {n_src} -> {n_out} rows")
    if n_coform_content:
        raise RuntimeError(f"{n_coform_content} co-formulant rows still carry a content value")
    print(f"[i] ProductIngredientCode: {n_src} source rows -> {n_out} rows "
          f"({n_src - n_out} duplicates removed).")


if __name__ == "__main__":
    process_substance_code()