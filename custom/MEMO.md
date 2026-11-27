# Memo

## Setup

```
# Create and activate the environment.
python3.11 -m venv .venv
source .venv/bin/activate

python -m pip install --upgrade pip

# Install local source with the compatible Docling dependencies.
python -m pip install -e . \
  "docling-core[chunking]==2.12.1" \
  "docling-ibm-models==3.1.0"

# Download spaCy's English model, bypassing its CLI issue.
python -c 'from spacy.cli.download import download; download("en_core_web_sm")'
```

## Suggest Ontology

```
python - <<'PY'
from pathlib import Path
from Docs2KG.kg_construction.semantic_kg.ontology.entity_type_llm import (
    EntityTypesLLMGenerator,
)

generator = EntityTypesLLMGenerator(
    project_id="first_test",
    agent_name="gpt-6-luna",
    agent_type="codex",
)

content = Path(
    "data/output/Docs2KG.v2/PDFDocling/Docs2KG.v2.md"
).read_text()

suggestions = generator.generate_entity_types(content=content)
print("Suggested entity types:", suggestions)
PY
```

## Execute

```
docs2kg batch-process ./data/input \
  --agent-type codex \
  --agent-name gpt-6-luna \
  --project-id first_test
```

## Issue in the first run

Docs2KG’s extraction has both implementation and ontology limitations: splitting text at every period and stripping whitespace causes incorrect entity positions—130 spans in this output—and generates unnecessary LLM calls for line numbers and fragmented text. Entity IDs lack document/block context, causing collisions, while failed requests are skipped without retrying. The starter ontology’s four broad categories limit coverage and allow questionable classifications; aliases are not normalized, and its relationship definitions are not used for automatic relationship extraction. The result is a set of candidate entity mentions that needs correction and review before use as a reliable knowledge graph.

The PDF processing commands do not generate metadata_kg.json because they never call MetadataKGConstruction, although the Neo4j loader expects that file. A possible fix is to add metadata extraction to the PDF pipeline and pass the extracted document details to MetadataKGConstruction before loading the results into Neo4j.

## Neo4j

```
docs2kg neo4j first_test --mode docker_start
docs2kg neo4j first_test --mode load
```

```
Username: neo4j
Password: testpassword
```

```
MATCH (block)-[r:HAS_ENTITY]->(entity)
WHERE entity.project_id = 'first_test'
RETURN block, r, entity
LIMIT 50;
```

## Screenshot

![graph_1](./graph_1.png)

It extracts entities and links them to the paragraphs that mention them, but does not automatically extract semantic relationships between entities.