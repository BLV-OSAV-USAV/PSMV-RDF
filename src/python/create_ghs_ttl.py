import duckdb
from pathlib import Path
import pandas as pd
from rdflib import Graph, Namespace, URIRef, Literal
from rdflib.namespace import RDF

# local imports
from src.python.utils.helper_functions import load_namespaces, add_lang_labels

# Pictogram images, keyed by the stable GHS identifier (code UUIDs may change per dump)
WIKIMEDIA = "https://commons.wikimedia.org/wiki/Special:FilePath/"
GHS_PICTOGRAM_IMAGES = {
    "GHS01": "GHS-pictogram-explos.svg",
    "GHS02": "GHS-pictogram-flamme.svg",
    "GHS03": "GHS-pictogram-rondflam.svg",
    "GHS04": "GHS-pictogram-bottle.svg",
    "GHS05": "GHS-pictogram-acid.svg",
    "GHS06": "GHS-pictogram-skull.svg",
    "GHS07": "GHS-pictogram-exclam.svg",
    "GHS08": "GHS-pictogram-silhouette.svg",
    "GHS09": "GHS-pictogram-pollu.svg",
}


def ghs_ttl(
    db_path="data/processed/psmv-data.duckdb",
    out_path="rdf/data/ghs.ttl"
):
    """
    Creates a ghs_ttl graph extracting GHS-related entities from the Code table.
    """
    # Set namespaces
    namespaces = load_namespaces()

    BASE = namespaces["base"]
    SCHEMA = namespaces["schema"]

    # Fallback instantiation if explicitly missing in namespaces.yaml
    CODE = namespaces.get("code", Namespace(str(BASE) + "code/"))
    GHS = namespaces.get("ghs", Namespace("https://agriculture.ld.admin.ch/plant-protection/ghs/"))

    # Create empty graph
    graph = Graph()

    # Bind namespaces
    graph.bind("", BASE)
    graph.bind("code", CODE)
    graph.bind("ghs", GHS)
    graph.namespace_manager.bind("schema", SCHEMA, override=True, replace=True)

    # Read data
    con = duckdb.connect(db_path, read_only=True)
    ghs_df = con.execute("SELECT * FROM ProductGHS").df()
    con.close()

    type_mapping = {
        "SignalWords": BASE.SignalWord,                 # Danger
        "DangerSymbol": BASE.HazardPictogram,           # GHS01
        "CodeR": BASE.HazardStatement,                  # EUH und H
        "CodeS": BASE.PlantProtectionStatement,         # PSM-Saetze
        # GHS.PrecautionaryStatement
    }

    missing_images = set()

    # Create GHS triples
    for i, row in ghs_df.iterrows():
        code_id = None
        try:
            if pd.isna(row.get("code_id")):
                continue

            code_id = str(row["code_id"]).strip().lower()
            ghs_uri = CODE[code_id]

            text_key = str(row.get("text_key")).strip()
            rdf_type = type_mapping.get(text_key)

            if not rdf_type:
                continue

            # Add Type
            graph.add((ghs_uri, RDF.type, rdf_type))

            # Add Identifier (CODE_VALUE)
            code_val = None
            if pd.notna(row.get("code_value")):
                code_val = str(row["code_value"]).strip()
                if code_val:
                    graph.add((ghs_uri, SCHEMA.identifier, Literal(code_val)))

            # Add pictogram image
            if rdf_type == BASE.HazardPictogram:
                ident = (code_val or "").upper().replace(" ", "")
                image = GHS_PICTOGRAM_IMAGES.get(ident)
                if image:
                    graph.add((ghs_uri, SCHEMA.image, URIRef(WIKIMEDIA + image)))
                else:
                    missing_images.add((code_val, code_id))

            # Add language-tagged Names
            add_lang_labels(graph, ghs_uri, SCHEMA.name, row)

        except Exception as error:
            print(f"Row {i} (GHS Entity {code_id}): {error}")

    if missing_images:
        print(f"[!] No image for hazard pictogram(s): {sorted(missing_images, key=str)}")

    # Print graph info
    print(f"[i] Total GHS triples: {len(graph)}")

    # Save to file
    out_file = Path(out_path)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=str(out_file), format="turtle")
    print(f"\nSaved to `{out_file}`")

    return graph


if __name__ == "__main__":
    ghs_ttl()