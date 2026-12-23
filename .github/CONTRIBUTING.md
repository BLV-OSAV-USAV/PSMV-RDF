# Contributing to PSMV-RDF

Thank you for helping to improve PSMV-RDF. Please follow these steps so that your change can be reviewed and merged quickly.

## 1. Open an issue

[Open an issue](https://github.com/BLV-OSAV-USAV/PSMV-RDF/issues) **before you write any code**. Describe the bug, feature or change, so that we can agree on the scope first.

## 2. Create a branch

Create the branch from the issue (**Development > Create a branch**). GitHub then names it after the issue, which makes its purpose clear.

## 3. Make and test your change

Set up the project as described in the [README](README.md#run-the-pipeline-locally). Before you push, run:

```bash
uv run python -m service.pipeline
uv run pytest -v
```

Do not edit files in `rdf/processed/`. The pipeline generates them.

## 4. Submit a pull request

1. Open a **draft** pull request against `main`.
2. Summarize what you changed and why.
3. Link the issue it resolves, for example `Closes #42`.
4. When there are no merge conflicts and all tests pass, mark it as **Ready for review**.

## Commit messages

Use [Conventional Commits](https://www.conventionalcommits.org/). They determine the next version number and the changelog.

| Commit | Before 1.0.0 | From 1.0.0 |
|---|---|---|
| `fix: ...` | patch | patch |
| `feat: ...` | patch | minor |
| `feat!: ...` (breaking change) | minor | major |

Use `docs: ...`, `ci: ...` or `chore: ...` for everything else.

## Ontology naming conventions

| Element | Style | Example |
|---|---|---|
| Classes (`owl:Class`) | PascalCase | `:ApplicationArea` |
| Properties (`owl:ObjectProperty`, `owl:DatatypeProperty`) | camelCase | `:applicationArea` |

- Choose names that are meaningful and descriptive.
- Leave out verbs that add no meaning: use `:indication`, not `:hasIndication`.

## License

By contributing, you agree that your contribution is published under the [GNU Affero General Public License v3.0](LICENSE).