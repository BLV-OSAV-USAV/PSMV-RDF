from pathlib import Path
import pandas as pd
import duckdb
from rdflib import Graph, Namespace, URIRef, Literal, BNode
from rdflib.namespace import RDF, RDFS

# local imports
from src.python.utils.helper_functions import load_namespaces, load_rdf_mappings, to_decimal, format_psm, UNSPECIFIED_ADJUVANT_ID

def products_ttl(
    db_path = "data/processed/psmv-data.duckdb",
    product_organisation_link_path = "data/processed/ProductOrganisation.csv"):

    """
    Creates products_ttl
    """
    # Set namespaces
    namespaces = load_namespaces()

    BASE = namespaces["base"]
    PRODUCT = namespaces["product"]
    SUBSTANCE = namespaces["substance"]
    SCHEMA = namespaces["schema"]
    UNIT = namespaces["unit"]
    ZEFIX = namespaces["zefix"]
    COMPANY = namespaces["company"]
    COUNTRY = namespaces["country"]
    XSD = namespaces["xsd"]
    
    # Required for GHS linking
    CODE = namespaces.get("code", Namespace(str(BASE) + "code/"))
    INGREDIENTADDTEXT = namespaces.get("ingredientaddtext", Namespace(str(BASE) + "ingredientaddtext/"))

    # Load all RDF mappings
    # Explicitly specify which namespace each mapping uses
    namespace_config = {
        "country_mapping": "country",
        "type_mapping": "base",
        "unit_mapping": "unit",
        "category_mapping": "base"
    }

    rdf_mappings = load_rdf_mappings(namespaces, namespace_map=namespace_config)  

    COUNTRY_MAPPING = rdf_mappings["country_mapping"]
    TYPE_MAPPING = rdf_mappings["type_mapping"]
    UNIT_MAPPING = rdf_mappings["unit_mapping"]

    # Dict comprehension to ensure safe uppercase key matching
    CATEGORY_MAPPING = {k.upper(): v for k, v in rdf_mappings.get("category_mapping", {}).items()}

    # Create empty graph
    graph = Graph()
    
    # Bind namespaces
    graph.bind("", BASE)
    graph.bind("product", PRODUCT)
    graph.bind("substance", SUBSTANCE)
    graph.bind("company", COMPANY)
    graph.bind("zefix", ZEFIX)
    graph.bind("unit", UNIT)
    graph.bind("country", COUNTRY)
    graph.bind("code", CODE)
    graph.bind("ingredientaddtext", INGREDIENTADDTEXT)
    graph.bind("rdfs", RDFS)
    graph.bind("xsd", XSD)
    graph.namespace_manager.bind("schema", SCHEMA, override=True, replace=True)

    # Read data
    con = duckdb.connect(db_path, read_only=True)
    products_df = con.execute("SELECT * FROM Product").df()
    pro_org_link_df = con.execute("SELECT * FROM ProductOrganisation").df()
    ingredient_df = con.execute("SELECT * FROM ProductIngredientCode").df()
    prod_cat_df = con.execute("SELECT * FROM ProductProductCategory").df()
    prod_formulation = con.execute("SELECT * FROM ProductFormulation").df()
    ingredient_text_df = con.execute("""
        SELECT code_id
        FROM AdditionalTextCode
        WHERE text_key = 'IngredientAdditionalText'
    """).df()
    ghs_df = con.execute("""
        SELECT g.product_ref_or_id, g.code_id, c.text_key, c.code_value, c.name_de
        FROM ProductGHS g
        LEFT JOIN (
            SELECT LOWER(TRIM(code_id)) AS code_id,
                MAX(text_key)   AS text_key,
                MAX(code_value) AS code_value,
                MAX(value) FILTER (WHERE language = 'de') AS name_de
            FROM Code
            GROUP BY 1
        ) c ON LOWER(TRIM(g.code_id)) = c.code_id
    """).df()
    cat_labels = con.execute("""
        SELECT upper(trim(code_id)) AS code_id, language, value
        FROM Code
        WHERE text_key = 'ProductCategory'
          AND language IN ('de', 'fr', 'it')
          AND nullif(trim(value), '') IS NOT NULL
    """).df()
    settlement_labels = con.execute("""
        SELECT lower(trim(code_id)) AS code_id, language, trim(value) AS value
        FROM Code
        WHERE text_key = 'UseInSettlement'
          AND language IN ('de', 'fr', 'it', 'en')
          AND nullif(trim(value), '') IS NOT NULL
    """).df()

    con.close()

    # Pre-process GHS mappings for O(1) lookup
    ghs_dict = {}
    for _, row in ghs_df.iterrows():
        pid = str(row["product_ref_or_id"]).strip().lower()
        cid = str(row["code_id"]).strip().lower()
        if pid not in ghs_dict:
            ghs_dict[pid] = set()
        ghs_dict[pid].add(cid)
    
    # Parallel imports inherit from the reference product:
    # - SP sentences (CodeS with an SP code: SP, SPe, SPo, SPr)
    # - two uncoded CodeS sentences, on request of the department (2026-12):
    #   «Zugelassen für die nichtberufliche Verwendung.»
    #   «Darf nicht in die Hände von Kindern gelangen.»
    # All other CodeS entries (uncoded or KP) are not inherited.
    INHERITED_UNCODED_CODE_IDS = {
        "15e2ee44-7c20-4b3d-8150-012bbd4d9370",  # Zugelassen für die nichtberufliche Verwendung.
        "2fef4640-8849-47dd-a0e3-2943929c2d09",  # Darf nicht in die Hände von Kindern gelangen.
    }

    is_sp = (
        (ghs_df["text_key"] == "CodeS")
        & ghs_df["code_value"].fillna("").str.strip().str.upper().str.startswith("SP")
    )
    pi_inheritable_ghs = (
        set(ghs_df.loc[is_sp, "code_id"].astype(str).str.strip().str.lower())
        | INHERITED_UNCODED_CODE_IDS
    )

    known_ids = set(ghs_df["code_id"].astype(str).str.strip().str.lower())
    missing = INHERITED_UNCODED_CODE_IDS - known_ids
    if missing:
        print(f"[!] Inherited PI statement code ids not found in source (ids changed?): {sorted(missing)}")

    # Pre-process Formulation mappings for O(1) lookup
    formulation_dict = {}
    for _, row in prod_formulation.iterrows():
        pid = str(row["product_ref_or_id"]).strip().lower()
        cid = str(row["code_id"]).strip().lower()
        if cid == "nan" or not cid:
            continue
        if pid not in formulation_dict:
            formulation_dict[pid] = set()
        formulation_dict[pid].add(cid)

    # Pre-process Organisation links for O(1) lookup
    org_dict = {}
    for _, row in pro_org_link_df.iterrows():
        pid = str(row["product_id"]).strip().lower()
        oid = str(row["organisation_id"]).strip().lower()
        if pid not in org_dict:
            org_dict[pid] = []
        org_dict[pid].append(oid)
        
    # Pre-process Ingredient links for O(1) lookup
    ingredient_dict = {}
    for _, row in ingredient_df.iterrows():
        pid = str(row["product_ref_or_id"]).strip().lower()
        if pid not in ingredient_dict:
            ingredient_dict[pid] = []
        ingredient_dict[pid].append(row)
    
    # Pre-process Ingredient additional texts for O(1) lookup
    ingredient_text_ids = set(
        ingredient_text_df["code_id"].astype(str).str.strip().str.lower()
    )
    
    # Pre-process Product Categories for O(1) lookup
    cat_dict = {}
    for _, row in prod_cat_df.iterrows():
        pid = str(row["product_ref_or_id"]).strip().lower()
        cid = str(row["code_id"]).strip().upper()
        if pid not in cat_dict:
            cat_dict[pid] = []
        cat_dict[pid].append(cid)

    # Add multilingual labels for product categories
    # UUIDs whose texts are only used as alternative names (register synonyms)
    ALT_CATEGORY_IDS = {"F60B64E7-8599-4D47-A381-1C71751C3F60"}

    cat_labels = cat_labels.assign(is_alt=cat_labels["code_id"].isin(ALT_CATEGORY_IDS))

    for _, r in cat_labels.sort_values(["is_alt", "code_id", "language"]).iterrows():
        cat_uri = CATEGORY_MAPPING.get(r["code_id"])
        if cat_uri is None:
            continue
        graph.add((cat_uri, RDF.type, BASE.ProductType))
        lit = Literal(str(r["value"]).strip(), lang=r["language"])
        if r["is_alt"]:
            if (cat_uri, SCHEMA.name, lit) not in graph:
                graph.add((cat_uri, SCHEMA.alternateName, lit))
        else:
            graph.add((cat_uri, SCHEMA.name, lit))

    # Use in settlement area: code list (text_key 'UseInSettlement')
    for _, r in settlement_labels.iterrows():
        code_uri = CODE[r["code_id"]]
        graph.add((code_uri, RDF.type, BASE.SettlementAreaUse))
        graph.add((code_uri, SCHEMA.name, Literal(r["value"], lang=r["language"])))

    settlement_ids = set(settlement_labels["code_id"])
    if not settlement_ids:
        print("[!] No 'UseInSettlement' codes found in Code table")

    # Own value per product, so sale permissions and parallel imports can fall back to the reference product
    settlement_by_product = {
        str(pid).strip().lower(): str(sid).strip().lower()
        for pid, sid in zip(products_df["product_id"], products_df["NK_USE_IN_SETTLEMENT_AREA"])
        if pd.notna(pid) and pd.notna(sid) and str(sid).strip()
    }
    unknown_settlement = set()

    # Create product triples
    for i, row in products_df.iterrows():
        try: 

            if pd.isna(row.get("product_id")) or not str(row.get("product_id")).strip():
                print(f"Product row {i}: missing product_id -> skipped")
                continue

            if pd.isna(row.get("schema:name")) or not str(row.get("schema:name")).strip():
                print(f"Product row {i}: missing schema:name -> skipped")
                continue            

            product_id_str = str(row.get("product_id")).strip().lower()
            product_ref_id_str = (
                str(row.get("product_ref_or_id")).strip().lower()
                if pd.notna(row.get("product_ref_or_id"))
                else product_id_str
            )
            product_uri = PRODUCT[product_id_str]
            
            graph.add((product_uri, SCHEMA.name, Literal(str(row.get("schema:name")).strip())))

            raw_type = row.get("rdf:type")
            is_parallel_import = raw_type == "PARALLEL_IMPORT"
            
            # Case 1: Regular Product
            if raw_type == "REGULAR":
                graph.add((product_uri, RDF.type, BASE.RegularProduct))
                if pd.notna(row.get("w_number")):
                    w_number_str = str(row.get("w_number")).strip()
                    fed_adm_num = f"W-{w_number_str}"
                    graph.add((product_uri, BASE.federalAdmissionNumber, Literal(fed_adm_num, datatype=XSD.string)))

            # Case 2: Sale Permission
            elif raw_type == "SALE_PERMISSION":
                graph.add((product_uri, RDF.type, BASE.SalePermission))
                if pd.notna(row.get("w_number")):
                    w_number_str = str(row.get("w_number")).strip()
                    fed_adm_num = f"W-{w_number_str}"
                    graph.add((product_uri, BASE.federalAdmissionNumber, Literal(fed_adm_num, datatype=XSD.string)))

            # Case 3: Parallel Import
            elif raw_type == "PARALLEL_IMPORT":
                graph.add((product_uri, RDF.type, BASE.ParallelImport))
                if pd.notna(row.get("record_id")):
                    id_val = str(row.get("record_id")).strip()
                    graph.add((product_uri, BASE.federalAdmissionNumber, Literal(id_val, datatype=XSD.string)))
                if pd.notna(row.get("admission_number")):
                    adm_num = str(row.get("admission_number")).strip()
                    graph.add((product_uri, BASE.foreignAdmissionNumber, Literal(adm_num, datatype=XSD.string)))
                if pd.notna(row.get("w_number_of_reference_product")):
                    pkg_val = row.get("w_number_of_reference_product")
                    pkg_ins_num = str(pkg_val).split('.')[0]
                    graph.add((product_uri, BASE.packageInsertNumber, Literal(pkg_ins_num, datatype=XSD.string)))

            # Add permission holder
            if product_id_str in org_dict:
                for oid in org_dict[product_id_str]:
                    graph.add((product_uri, BASE.permissionHolder, COMPANY[oid]))

            # Add producing country
            if pd.notna(row.get("producing_country_id")):
                country_uuid_str = str(row.get("producing_country_id")).strip()
                if country_uuid_str in COUNTRY_MAPPING:
                    country_uri = URIRef(COUNTRY_MAPPING[country_uuid_str])
                    graph.add((product_uri, SCHEMA.countryOfOrigin, country_uri))

            # Add dates (Exhaustion and Sold Out Deadlines)
            # Input format may be: "2027-01-01 00:00:00.0000000"
            # Output format needs to be: "2027-01-01"^^xsd:date
            if pd.notna(row.get("exhaustion_deadline")):
                exhaustion_raw = row.get("exhaustion_deadline")
                if str(exhaustion_raw).strip():
                    try:
                        dt = pd.to_datetime(exhaustion_raw)
                        date_str = dt.strftime("%Y-%m-%d")
                        graph.add((product_uri, BASE.exhaustionDeadline, Literal(date_str, datatype=XSD.date)))
                    except ValueError:
                        print(f"Product row {i}: invalid date '{exhaustion_raw}' -> skipped") 

            if pd.notna(row.get("sold_out_deadline")):
                sold_out_raw = row.get("sold_out_deadline")
                if str(sold_out_raw).strip():
                    try:
                        dt = pd.to_datetime(sold_out_raw)
                        date_str = dt.strftime("%Y-%m-%d")
                        graph.add((product_uri, BASE.soldOutDeadline, Literal(date_str, datatype=XSD.date)))
                    except ValueError:
                        print(f"Product row {i}: invalid date '{sold_out_raw}' -> skipped")  

            rdf_type_uri = TYPE_MAPPING.get(raw_type, BASE.Product)
            graph.add((product_uri, RDF.type, rdf_type_uri))

            # Add specific product categories from mapping as :productType
            if product_ref_id_str in cat_dict:
                for cat_id in cat_dict[product_ref_id_str]:
                    if cat_id in CATEGORY_MAPPING:
                        cat_uri = CATEGORY_MAPPING[cat_id]
                        graph.add((product_uri, BASE.productType, cat_uri))

            # Add link to reference product
            if pd.notna(row.get("product_ref_or_id")):
                ref_id_str = str(row.get("product_ref_or_id")).strip().lower()
                # Constraint: Only add triple if ID differs from Reference ID
                if product_id_str != ref_id_str:
                    ref_product_uri = PRODUCT[ref_id_str]
                    graph.add((product_uri, BASE.referenceProduct, ref_product_uri))
                    
            # Add ingredients as nested Blank Nodes
            added_ingredient = False
            for ing_row in ingredient_dict.get(product_ref_id_str, []):
                # Parallel imports do not expose co-formulants of the reference product
                if is_parallel_import and pd.isna(ing_row.get("active_substance_id")):
                    continue

                substance_id = str(ing_row.get("nk_codetable_substance_id")).strip().lower()
                if substance_id == "nan" or not substance_id:
                    continue

                ingredient_node = BNode()
                graph.add((product_uri, BASE.ingredient, ingredient_node))
                graph.add((ingredient_node, RDF.type, BASE.Ingredient))
                graph.add((ingredient_node, BASE.substance, SUBSTANCE[substance_id]))
                added_ingredient = True

                # Link additional text code (e.g. "entspricht 35 % Kupfer")
                text_id = str(ing_row.get("nk_additional_text_id")).strip().lower()
                if text_id in ingredient_text_ids:
                    graph.add((ingredient_node, BASE.additionalText, INGREDIENTADDTEXT[text_id]))

                share_columns = {
                    "in_gram_per_litre": "gram_per_litre",
                    "in_percent": "percent",
                }

                # Co-formulants are never published with a content value
                is_coformulant = (
                    pd.notna(ing_row.get("co_formulant_id"))
                    or pd.isna(ing_row.get("active_substance_id"))
                )
                if is_coformulant:
                    continue

                for col, unit_key in share_columns.items():
                    raw = ing_row.get(col)
                    if pd.isna(raw):
                        continue
                    value = format_psm(raw)
                    share_node = BNode()
                    graph.add((ingredient_node, BASE.share, share_node))
                    graph.add((share_node, RDF.type, SCHEMA.QuantitativeValue))
                    graph.add((share_node, SCHEMA.value, Literal(value, datatype=XSD.decimal)))
                    graph.add((share_node, SCHEMA.unitCode, URIRef(UNIT_MAPPING[unit_key])))

            # Adjuvants without any ingredient row: the PSM register only shows the
            # category name ("Netz- und Haftmittel"), so link to a shared placeholder
            is_adjuvant = (product_uri, BASE.productType, BASE.WettingAndAdhesionAgent) in graph
            has_source_rows = bool(ingredient_dict.get(product_ref_id_str))
            if is_adjuvant and not has_source_rows:
                ingredient_node = BNode()
                graph.add((product_uri, BASE.ingredient, ingredient_node))
                graph.add((ingredient_node, RDF.type, BASE.Ingredient))
                graph.add((ingredient_node, BASE.substance, SUBSTANCE[UNSPECIFIED_ADJUVANT_ID]))
                
            # Add GHS connections
            if product_ref_id_str in ghs_dict:
                for code_id in ghs_dict[product_ref_id_str]:
                    # Parallel imports keep only SP sentences from the reference product
                    if is_parallel_import and code_id not in pi_inheritable_ghs:
                        continue
                    graph.add((product_uri, BASE.ghsLabel, CODE[code_id]))


            # Add formulation code
            if product_ref_id_str in formulation_dict:
                for code_id in formulation_dict[product_ref_id_str]:
                    graph.add((product_uri, BASE.formulation, CODE[code_id]))

            # Add use in settlement area (own value, else reference product's)
            sid = settlement_by_product.get(product_id_str) or settlement_by_product.get(product_ref_id_str)
            if sid:
                if sid in settlement_ids:
                    graph.add((product_uri, BASE.useInSettlementArea, CODE[sid]))
                else:
                    unknown_settlement.add(sid)

        except Exception as error:
            print(f"Row {i} (Product {product_id_str}): {error}")
    
    if unknown_settlement:
        print(f"[!] Settlement area code ids not in Code table (ids changed?): {sorted(unknown_settlement)}")
        
    # Redirect dangling reference products to a shared placeholder
    DEPRECATED_PRODUCT = PRODUCT["deprecated"]

    labels = {
    "de": (
        "Nicht mehr bewilligtes Produkt",
        "Platzhalter für Referenzprodukte, die nicht mehr bewilligt sind "
        "und daher nicht im Datensatz enthalten sind.",
    ),
    "fr": (
        "Produit qui n'est plus autorisé",
        "Espace réservé pour les produits de référence qui ne sont plus autorisés "
        "et ne figurent donc pas dans le jeu de données.",
    ),
    "it": (
        "Prodotto non più autorizzato",
        "Segnaposto per i prodotti di riferimento che non sono più autorizzati "
        "e pertanto non figurano nel set di dati.",
    ),
    "en": (
        "Deprecated product",
        "Placeholder for reference products that are no longer registered "
        "and therefore not part of the dataset.",
    ),
    }

    dangling = [
        (s, o)
        for s, o in graph.subject_objects(BASE.referenceProduct)
        if (o, RDF.type, None) not in graph
    ]

    if dangling:
        graph.add((DEPRECATED_PRODUCT, RDF.type, BASE.DeprecatedProduct))
        for lang, (name, description) in labels.items():
            graph.add((DEPRECATED_PRODUCT, SCHEMA.name, Literal(name, lang=lang)))
            graph.add((DEPRECATED_PRODUCT, SCHEMA.description, Literal(description, lang=lang)))

        for s, o in dangling:
            graph.remove((s, BASE.referenceProduct, o))
            graph.add((s, BASE.referenceProduct, DEPRECATED_PRODUCT))
            graph.add((s, BASE.referenceProductId,
                       Literal(str(o).removeprefix(str(PRODUCT)), datatype=XSD.string)))

        print(f"[i] {len(dangling)} reference(s) redirected to {DEPRECATED_PRODUCT}")
    
    # Print graph info
    print(f"[i] Total triples: {len(graph)}")
    
    # Save to file
    out_path = Path("rdf/data/products.ttl")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    graph.serialize(destination=out_path, format="turtle")
    print(f"\nSaved to `{out_path}`")
    return graph

if __name__ == "__main__":
    products_ttl()