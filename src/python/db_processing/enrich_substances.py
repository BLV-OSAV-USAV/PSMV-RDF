import yaml
import duckdb
import pandas as pd

ID_COLS = [
    "hasChebiIdentity",
    "hasPubChemCompoundIdentity",
    "hasPubChemSubstanceIdentity",
    "isDefinedByBiologicalTaxon",
]


def load_substances_mapping(
    yaml_path: str = "data/mapping/mapping_substances_enriched.yaml",
    db_path: str = "data/processed/psmv-data.duckdb",
) -> None:
    with open(yaml_path) as f:
        df = pd.DataFrame(yaml.safe_load(f)["substances"])

    # One row per schemaname, multi-values joined with "|"
    result = df[["schemaname"]].drop_duplicates().copy()
    for col in ID_COLS:
        if col in df.columns:
            agg = (
                df[["schemaname", col]]
                .explode(col)
                .dropna(subset=[col])
                .groupby("schemaname")[col]
                .agg(lambda x: "|".join(x.astype(str).unique()))
                .reset_index()
            )
            result = result.merge(agg, on="schemaname", how="left")
        else:
            result[col] = None
    result = result.astype("object")

    with duckdb.connect(db_path) as con:
        con.register("df_substances", result)

        # Replace instead of append (fixes the 190x duplication)
        con.execute(f"""
            CREATE OR REPLACE TABLE substances_mapping AS
            SELECT schemaname, {", ".join(ID_COLS)}
            FROM df_substances
        """)

        before = con.execute("SELECT COUNT(*) FROM ProductIngredientCode").fetchone()[0]

        # Drop identity columns from a previous run, if present
        existing = {
            c for (c,) in con.execute("""
                SELECT column_name FROM information_schema.columns
                WHERE table_name = 'ProductIngredientCode'
            """).fetchall()
        }
        drop = [c for c in ID_COLS if c in existing]
        p_cols = f"p.* EXCLUDE ({', '.join(drop)})" if drop else "p.*"

        # One row per key, so the join cannot fan out
        con.execute(f"""
            CREATE OR REPLACE TABLE ProductIngredientCode AS
            SELECT {p_cols},
                   {", ".join(f"s.{c}" for c in ID_COLS)}
            FROM ProductIngredientCode p
            LEFT JOIN (
                SELECT LOWER(TRIM(schemaname)) AS schemaname_key,
                       {", ".join(f"ANY_VALUE({c}) AS {c}" for c in ID_COLS)}
                FROM substances_mapping
                GROUP BY 1
            ) s
              ON LOWER(TRIM(p.DE)) = s.schemaname_key
        """)

        after = con.execute("SELECT COUNT(*) FROM ProductIngredientCode").fetchone()[0]

    if after != before:
        raise RuntimeError(f"ProductIngredientCode fan-out: {before} -> {after} rows")
    print(f"[i] substances_mapping: {len(result)} rows.")
    print(f"[i] ProductIngredientCode: {after} rows.")


if __name__ == "__main__":
    load_substances_mapping()