# src/python/match_organisation_uid.py

import json
import re
import time
from pathlib import Path

import duckdb
import pandas as pd
from rapidfuzz import fuzz
from zeep import Client
from zeep.exceptions import Fault
from zeep.helpers import serialize_object

from src.python.utils.helper_functions import load_namespaces, load_rdf_mappings

UID_WSDL = "https://www.uid-wse.admin.ch/V5.0/PublicServices.svc?wsdl"
CACHE_PATH = Path("data/interim/uid_search_cache.json")
OUT_PATH = Path("data/interim/uid_match_candidates.csv")
CURATED_PATH = Path("data/reference/organisation_uid.csv")
PAUSE_SECONDS = 3.5  # public service is rate limited, stay conservative

LEGAL_FORMS = r"\b(ag|sa|gmbh|sàrl|sarl|ltd|llc|inc|bv|nv|spa|srl|kg|cie|co)\b"


def normalise_name(name: str) -> str:
    s = str(name).lower()
    s = re.sub(r"[.,()/'\"&-]", " ", s)
    s = re.sub(LEGAL_FORMS, " ", s)
    return re.sub(r"\s+", " ", s).strip()


def format_uid(category: str, number) -> str:
    n = f"{int(number):09d}"
    return f"{category or 'CHE'}-{n[0:3]}.{n[3:6]}.{n[6:9]}"


def flatten_choice(address: dict) -> dict:
    """zeep puts xsd:choice elements into '_value_1' as a list of single-key dicts."""
    flat = {k: v for k, v in address.items() if k != "_value_1"}
    for part in address.get("_value_1") or []:
        if isinstance(part, dict):
            flat.update(part)
    return flat

def unwrap_items(raw) -> list:
    data = serialize_object(raw)
    if data is None:
        return []
    if isinstance(data, dict):
        # Response wrapper such as {'uidEntitySearchResultItem': [...]}
        lists = [v for v in data.values() if isinstance(v, list)]
        return lists[0] if lists else [data]
    return list(data)
    
def parse_candidates(raw) -> list[dict]:
    items = unwrap_items(raw)
    candidates = []
    for item in items:
        org = (item.get("organisation") or {}).get("organisation") or {}
        ident = org.get("organisationIdentification") or {}
        uid = ident.get("uid") or {}
        if not uid.get("uidOrganisationId"):
            continue

        addresses = [flatten_choice(a) for a in org.get("address") or []]
        legal = next(
            (a for a in addresses if a.get("addressCategory") == "LEGAL"),
            addresses[0] if addresses else {},
        )
        uidreg = (item.get("organisation") or {}).get("uidregInformation") or {}
        hr = (item.get("organisation") or {}).get("commercialRegisterInformation") or {}

        candidates.append({
            "uid": format_uid(uid.get("uidOrganisationIdCategorie"), uid["uidOrganisationId"]),
            "uid_name": ident.get("organisationLegalName") or ident.get("organisationName"),
            "uid_zip": str(legal.get("swissZipCode") or "").strip(),
            "uid_town": legal.get("town"),
            "uid_rating": item.get("rating"),
            "uid_history_match": item.get("isHistoryMatch"),
            "uid_status": uidreg.get("uidregStatusEnterpriseDetail"),
            "hr_status": hr.get("commercialRegisterStatus"),
        })
    return candidates

def search_uid(client: Client, name: str) -> list[dict]:
    try:
        result = client.service.Search(
            searchParameters={
                "uidEntitySearchParameters": {"organisationName": name}
            },
        )
    except Fault as error:
        print(f"  fault for '{name}': {error.message}")
        return []
    return parse_candidates(result)

def load_swiss_organisations(db_path: str) -> pd.DataFrame:
    con = duckdb.connect(db_path, read_only=True)
    df = con.execute("""
        SELECT organisation_id, organisation_name, postal_code, city_name, country_id
        FROM OrganisationCode
    """).df()
    con.close()

    # Foreign permission holders have no UID, so only query Swiss ones.
    # Adjust the check if your country mapping uses another URI pattern.
    country_mapping = load_rdf_mappings(
        load_namespaces(), namespace_map={"country_mapping": "country"}
    )["country_mapping"]
    is_swiss = df["country_id"].fillna("").str.strip().str.lower().map(
        lambda c: str(country_mapping.get(c, "")).rstrip("/").upper().endswith("CHE")
    )
    print(f"[i] {is_swiss.sum()} of {len(df)} organisations are Swiss")
    return df[is_swiss].reset_index(drop=True)


def match_organisation_uid(db_path: str = "data/processed/psmv-data.duckdb", top_n: int = 3):
    orgs = load_swiss_organisations(db_path)

    cache = json.loads(CACHE_PATH.read_text()) if CACHE_PATH.exists() else {}
    client = Client(UID_WSDL)
    rows = []

    for i, org in orgs.iterrows():
        name = str(org["organisation_name"]).strip()
        zip_code = str(org["postal_code"] or "").strip()

        if name not in cache:
            print(f"[{i + 1}/{len(orgs)}] searching '{name}'")
            candidates = search_uid(client, name)
            # Retry without legal form if nothing came back
            if not candidates and normalise_name(name) != name.lower():
                time.sleep(PAUSE_SECONDS)
                candidates = search_uid(client, normalise_name(name))
            cache[name] = candidates
            CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
            CACHE_PATH.write_text(json.dumps(cache, ensure_ascii=False, indent=1))
            time.sleep(PAUSE_SECONDS)

        scored = []
        for cand in cache[name]:
            score = fuzz.token_sort_ratio(normalise_name(name), normalise_name(cand["uid_name"] or ""))
            zip_match = bool(zip_code) and zip_code == cand["uid_zip"]
            scored.append({**cand, "name_score": score, "zip_match": zip_match})
        scored.sort(key=lambda c: (c["zip_match"], c["name_score"]), reverse=True)

        if not scored:
            rows.append({"organisation_id": org["organisation_id"], "organisation_name": name,
                         "postal_code": zip_code, "rank": 1, "status": "no_candidate"})
            continue

        for rank, cand in enumerate(scored[:top_n], start=1):
            if cand["name_score"] >= 95 and cand["zip_match"]:
                status = "auto"
            elif cand["name_score"] >= 80:
                status = "review"
            else:
                status = "weak"
            rows.append({"organisation_id": org["organisation_id"], "organisation_name": name,
                         "postal_code": zip_code, "rank": rank, "status": status, **cand})

    out = pd.DataFrame(rows)
    out["accept"] = ""  # fill with 1 during manual review
    OUT_PATH.parent.mkdir(parents=True, exist_ok=True)
    out.to_csv(OUT_PATH, index=False)
    print(f"[i] Wrote {len(out)} candidate rows to {OUT_PATH}")
    print(out[out["rank"] == 1]["status"].value_counts().to_string())


def export_accepted():
    """Rank-1 'auto' matches plus anything marked accept=1 go to the curated file."""
    review = pd.read_csv(OUT_PATH, dtype=str)
    auto = (review["status"] == "auto") & (review["rank"] == "1")
    manual = review["accept"].fillna("").str.strip() == "1"
    accepted = review[auto | manual][["organisation_id", "uid", "uid_name"]]
    accepted = accepted.drop_duplicates("organisation_id", keep="last")
    CURATED_PATH.parent.mkdir(parents=True, exist_ok=True)
    accepted.to_csv(CURATED_PATH, index=False)
    print(f"[i] {len(accepted)} UIDs written to {CURATED_PATH}")


if __name__ == "__main__":
    match_organisation_uid()