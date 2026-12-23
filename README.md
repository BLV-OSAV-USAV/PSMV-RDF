# PSMV-RDF

**Swiss plant protection products as linked data.**

[![Primary Pipeline](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/psmv_rdf_primary_pipeline.yml/badge.svg)](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/psmv_rdf_primary_pipeline.yml)
[![SFTP files](https://img.shields.io/github/actions/workflow/status/BLV-OSAV-USAV/PSMV-RDF/check_ftp_files.yml?branch=main&label=SFTP%20files)](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/check_ftp_files.yml)
[![Data release](https://img.shields.io/github/v/release/BLV-OSAV-USAV/PSMV-RDF?filter=data-*&label=data)](https://github.com/BLV-OSAV-USAV/PSMV-RDF/releases)
[![Docs](https://img.shields.io/badge/docs-github--pages-blue)](https://blv-osav-usav.github.io/PSMV-RDF/)
![Python](https://img.shields.io/badge/python-3.12+-blue)
[![License](https://img.shields.io/github/license/BLV-OSAV-USAV/PSMV-RDF)](LICENSE)

PSMV-RDF converts the Swiss plant protection product registry to RDF and publishes it on [LINDAS](https://lindas.admin.ch/), the linked data service of the Swiss federal administration. It is maintained by the Federal Food Safety and Veterinary Office (FSVO).

> [!NOTE]
> This project is under active development. The data model and structure can still change.

## Use the data

| I want to | Go to |
|---|---|
| Search products without writing code | [Dashboard](https://www.dashboard.blv.admin.ch/plants/plant-protection/psm) |
| Copy ready-made queries | [SPARQL query guide](https://blv-osav-usav.github.io/PSMV-RDF/query-guide.html) |
| Understand the data model | [SHACL documentation](https://blv-osav-usav.github.io/PSMV-RDF/shacl-documentation.html) or [ontology diagram](https://service.tib.eu/webvowl/#iri=https://raw.githubusercontent.com/BLV-OSAV-USAV/PSMV-RDF/refs/heads/main/rdf/ontology/core.ttl) |
| Download the whole graph | [Releases](https://github.com/BLV-OSAV-USAV/PSMV-RDF/releases) |

Try an example in the SPARQL editor:

- [List some products][query-products]
- [List all products containing sulphur][query-sulphur]
- [Which products can be used on sweet corn against thrips?][query-thrips]

To query the graph from your own code:

| | |
|---|---|
| **Endpoint** | `https://lindas.admin.ch/query` |
| **Graph** | `https://lindas.admin.ch/fsvo/plant-protection-products` |
| **Namespace** | `https://agriculture.ld.admin.ch/plant-protection/` |

## How it works

```mermaid
flowchart TD
    A["Registry CSV files<br/>▶ Download CSVs"] --> B[Clean and process data<br/>DuckDB]
    M[Mappings] --> B
    B --> C[RDF data by class]
    C --> D[Merge and apply<br/>SPARQL rules]
    O[Ontology] --> D
    S[SHACL shapes] -->|published with the data| D
    D --> G[graph.ttl]
    G --> V[SHACL validation]
    S -->|rules to check against| V
    G --> I["LINDAS INT<br/>▶ Upload to INT"]
    V -->|errors and warnings| W[Validation report]
    I --> U[INT dashboard]
    W --> F{FSVO approval}
    U --> F
    F -->|approved and unchanged| P["LINDAS PROD<br/>▶ Upload to INT and PROD"]
    F -->|approved| R["Monthly data release<br/>▶ Release Monthly Data"]
 
    classDef action fill:#1c5dab,stroke:#123f75,color:#ffffff
    class A,I,P,R action
```
 
Blue boxes marked with ▶ are GitHub Actions that are started manually:
 
| Step | GitHub Action |
|---|---|
| Get new data (starts the pipeline automatically) | [Download CSVs](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/fetch_data.yml) |
| Upload to INT | [Upload Graph to LINDAS INT](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/upload_graph_int.yml) |
| Upload to PROD after approval | [Upload Graph to LINDAS INT and PROD](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/upload_graph_int_prod.yml) |
| Create the monthly data release | [Release Monthly Data](https://github.com/BLV-OSAV-USAV/PSMV-RDF/actions/workflows/release_monthly_data.yml) |


## Run the pipeline locally

You need [uv](https://docs.astral.sh/uv/getting-started/installation/). It installs the exact package versions from `uv.lock`. The project requires the uv version set under `required-version` in [pyproject.toml](pyproject.toml).

```bash
git clone https://github.com/BLV-OSAV-USAV/PSMV-RDF.git
cd PSMV-RDF
uv sync
uv run python -m service.pipeline
```

Run the tests:

```bash
uv run pytest -v
```

## Project structure

```text
.
├── .github/workflows/   GitHub Actions
├── data/
│   ├── raw/             input CSV files
│   └── mapping/         YAML mapping files
├── docs/                documentation website
├── rdf/
│   ├── ontology/        OWL ontology
│   ├── shapes/          SHACL shapes (data model)
│   ├── data/            RDF data, split by class
│   ├── example/         example Turtle files
│   └── processed/       generated files, do not edit
├── service/             pipeline and LINDAS upload
├── src/
│   ├── python/          conversion scripts
│   └── sparql/          SPARQL queries and inference rules
└── tests/
```

## Releases

| | Data release | Code release |
|---|---|---|
| **Content** | Monthly state of the registry, with the graph as a download | Changes to the pipeline, ontology or shapes |
| **Tag** | `data-YYYY-MM` | Semantic version |
| **Created by** | `Release Monthly Data` workflow, started manually | [Release Please](https://github.com/googleapis/release-please), from the commit messages |

## Contributing

Please open an [issue](https://github.com/BLV-OSAV-USAV/PSMV-RDF/issues) before you start. The workflow and the naming conventions for the ontology are described in [CONTRIBUTING.md](CONTRIBUTING.md).

## License

Copyright (C) 2026 Federal Food Safety and Veterinary Office (FSVO)

The code is licensed under the [GNU Affero General Public License v3.0](LICENSE).

## Acknowledgments

- Built with [rdflib](https://github.com/RDFLib/rdflib)
- Integrates with [LINDAS](https://lindas.admin.ch/), the Swiss federal linked data service.
- Original ontology and pipeline by Damian Oswald with [plant protection pipeline](https://github.com/blw-ofag-ufag/plant-protection)

[query-products]: https://agriculture.ld.admin.ch/sparql/#query=PREFIX%20psmv%3A%20%3Chttps%3A%2F%2Fagriculture.ld.admin.ch%2Fplant-protection%2F%3E%0APREFIX%20schema%3A%20%3Chttp%3A%2F%2Fschema.org%2F%3E%0A%0ASELECT%20%3Fproduct%20%3Fname%20%3Fcode%0AFROM%20%3Chttps%3A%2F%2Flindas.admin.ch%2Ffsvo%2Fplant-protection-products%3E%0AWHERE%20%7B%0A%20%20%3Fproduct%20a%20psmv%3AProduct%20%3B%0A%20%20%20%20schema%3Aname%20%3Fname%20%3B%0A%20%20%20%20psmv%3AfederalAdmissionNumber%20%3Fcode%20.%0A%7D%0AORDER%20BY%20%3Fcode%0ALIMIT%2050&endpoint=https%3A%2F%2Fagriculture.ld.admin.ch%2Fquery&requestMethod=POST&tabTitle=Query&headers=%7B%7D&contentTypeConstruct=application%2Fn-triples%2C*%2F*%3Bq%3D0.9&contentTypeSelect=application%2Fsparql-results%2Bjson%2C*%2F*%3Bq%3D0.9&outputFormat=table
[query-sulphur]: https://agriculture.ld.admin.ch/sparql/#query=PREFIX%20psmv%3A%20%3Chttps%3A%2F%2Fagriculture.ld.admin.ch%2Fplant-protection%2F%3E%0APREFIX%20schema%3A%20%3Chttp%3A%2F%2Fschema.org%2F%3E%0A%0ASELECT%20DISTINCT%20%3Fproduct%20%3Fname%0AWHERE%20%7B%0A%20%20GRAPH%20%3Chttps%3A%2F%2Flindas.admin.ch%2Ffsvo%2Fplant-protection-products%3E%20%7B%0A%0A%20%20%20%20%3Fproduct%20%3Fp%20%3Fingredient%20.%0A%20%20%20%20%3Fingredient%20psmv%3Asubstance%20%3Fsubstance%20.%0A%0A%20%20%20%20%3Fsubstance%20schema%3Aname%20%3Fname%20.%0A%0A%20%20%20%20FILTER(%0A%20%20%20%20%20%20REGEX(STR(%3Fname)%2C%20%22sulphur%22%2C%20%22i%22)%0A%20%20%20%20)%0A%20%20%7D%0A%7D&endpoint=https%3A%2F%2Fagriculture.ld.admin.ch%2Fquery&requestMethod=POST&tabTitle=Query%201&headers=%7B%7D&contentTypeConstruct=application%2Fn-triples%2C*%2F*%3Bq%3D0.9&contentTypeSelect=application%2Fsparql-results%2Bjson%2C*%2F*%3Bq%3D0.9&outputFormat=table
[query-thrips]: https://agriculture.ld.admin.ch/sparql/#query=PREFIX%20%3A%20%3Chttps%3A%2F%2Fagriculture.ld.admin.ch%2Fplant-protection%2F%3E%0APREFIX%20schema%3A%20%3Chttp%3A%2F%2Fschema.org%2F%3E%0A%0ASELECT%20DISTINCT%20%0A%20%20%3Fproduct%20%3FproductName%20%0A%20%20%3FcropName%20%0A%20%20%3FpestName%20%0A%20%20%3FareaName%0AWHERE%20%7B%0A%20%20GRAPH%20%3Chttps%3A%2F%2Flindas.admin.ch%2Ffsvo%2Fplant-protection-products%3E%20%7B%0A%0A%20%20%20%20%3Findication%20a%20%3AIndication%20%3B%0A%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%3Acrop%20%3Fcrop%20%3B%0A%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%3AfullEffect%20%3Fpest%20%3B%0A%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%3AapplicationArea%20%3Farea%20%3B%0A%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%20%3Aproduct%20%3Fproduct%20.%0A%0A%20%20%20%20%3Fproduct%20schema%3Aname%20%3FproductName%20.%0A%0A%20%20%20%20%3Fcrop%20a%20%3ACrop%20%3B%0A%20%20%20%20%20%20%20%20%20%20schema%3Aname%20%3FcropName%20.%0A%0A%20%20%20%20%3Fpest%20a%20%3APest%20%3B%0A%20%20%20%20%20%20%20%20%20%20schema%3Aname%20%3FpestName%20.%0A%0A%20%20%20%20%3Farea%20a%20%3AApplicationArea%20%3B%0A%20%20%20%20%20%20%20%20%20%20schema%3Aname%20%3FareaName%20.%0A%0A%20%20%20%20FILTER%20(%0A%20%20%20%20%20%20lang(%3FcropName)%20%3D%20%22de%22%20%26%26%0A%20%20%20%20%20%20CONTAINS(LCASE(%3FcropName)%2C%20%22zuckermais%22)%20%26%26%0A%20%20%20%20%20%20lang(%3FpestName)%20%3D%20%22de%22%20%26%26%0A%20%20%20%20%20%20CONTAINS(LCASE(%3FpestName)%2C%20%22thripse%22)%20%26%26%0A%20%20%20%20%20%20lang(%3FareaName)%20%3D%20%22de%22%0A%20%20%20%20)%0A%20%20%7D%0A%7D&endpoint=https%3A%2F%2Fagriculture.ld.admin.ch%2Fquery&requestMethod=POST&tabTitle=Query%202&headers=%7B%7D&contentTypeConstruct=application%2Fn-triples%2C*%2F*%3Bq%3D0.9&contentTypeSelect=application%2Fsparql-results%2Bjson%2C*%2F*%3Bq%3D0.9&outputFormat=table