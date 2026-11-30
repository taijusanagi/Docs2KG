"""Convert the whole PDF with PDFDocling, then suggest entity types from its Markdown.

Run from any directory with the Docs2KG virtual environment. --dry-run validates
inputs and prints the plan without conversion, writes, or Codex requests.
No predefined types are used; Docling manages PDF parsing and OCR.
"""

import argparse
import json
import os
from pathlib import Path
import tempfile

import yaml

def find_project_root():
    # Locate the source checkout even when this script moves under custom/.
    for candidate in Path(__file__).resolve().parents:
        if (candidate / "Docs2KG/cli.py").is_file() and (candidate / "setup.py").is_file():
            return candidate
    raise RuntimeError("Cannot locate the Docs2KG checkout containing this script.")


ROOT = find_project_root()
DEFAULT_DESCRIPTION = (
    "Discover concise, reusable entity categories grounded in the supplied "
    "annual report, for document understanding and knowledge graph construction. "
    "Infer categories from the document rather than assume a predefined taxonomy."
)


def read_chunks(markdown_path, max_chars):
    text = markdown_path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError("Docling produced empty Markdown; no LLM requests made.")
    # Include all Markdown content, without dropping pages or truncating the input.
    return [text[start:start + max_chars] for start in range(0, len(text), max_chars)]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pdf", type=Path, default=ROOT / "data/input/446596_2025_AFC_Annual_Report.pdf")
    parser.add_argument("--output", type=Path, default=ROOT / "data/ontology")
    parser.add_argument("--model", default="gpt-6-luna")
    parser.add_argument("--config", type=Path, default=ROOT / "config.yml")
    parser.add_argument("--description", help="Override the existing domain description")
    parser.add_argument("--chunk-chars", type=int, default=16000)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if args.chunk_chars < 1000:
        parser.error("--chunk-chars must be at least 1000")
    pdf_path, output = args.pdf.resolve(), args.output.resolve()
    if not pdf_path.is_file():
        parser.error(f"PDF not found: {pdf_path}")
    existing_ontology = output / "ontology.json"
    if existing_ontology.exists():
        existing = json.loads(existing_ontology.read_text())
        if any(existing.get(key) for key in ("entity_types", "relation_types", "connections")):
            raise SystemExit("Ontology already contains types. Use an empty --output folder to start from scratch.")
    existing_entities = output / "entity_list.csv"
    if existing_entities.exists():
        import csv
        with existing_entities.open() as source:
            if any(csv.DictReader(source)):
                raise SystemExit("Entity list contains predefined entities. Use an empty --output folder.")
    description_path = output / "domain_description.txt"
    description = args.description or (
        description_path.read_text() if description_path.exists() else DEFAULT_DESCRIPTION
    )
    config = yaml.safe_load(args.config.resolve().read_text())
    if args.dry_run:
        print(f"PDF: {pdf_path}")
        print("Plan: PDFDocling (entire PDF) -> Markdown -> batched entity-type generation")
        print(f"Output: {output}; batch size: {args.chunk_chars} characters; model: {args.model}")
        print("Dry run: no conversion, file writes, or LLM requests made.")
        return
    output.mkdir(parents=True, exist_ok=True)
    ontology_path = output / "ontology.json"
    ontology = {"entity_types": [], "relation_types": [], "connections": []}
    ontology_path.write_text(json.dumps(ontology, indent=2) + "\n")
    (output / "entity_list.csv").write_text("entity,entity_type\n")
    (output / "relation_list.csv").write_text("relation,relation_type\n")
    description_path.write_text(description.rstrip() + "\n")
    config["semantic_kg"] = {
        "ontology": str(ontology_path),
        "entity_list": str(output / "entity_list.csv"),
        "relation_list": str(output / "relation_list.csv"),
        "domain_description": str(output / "domain_description.txt"),
    }
    # Resolve the existing config's relative data paths from the Docs2KG root.
    for key, value in config["data"].items():
        config["data"][key] = str((ROOT / value).resolve())
    config["data"]["ontology_dir"] = str(output)
    # Keep copied backend configuration temporary; do not save credentials in the output folder.
    with tempfile.TemporaryDirectory(prefix="docs2kg-ontology-") as directory:
        config_path = Path(directory) / "config.yml"
        config_path.write_text(yaml.safe_dump(config))
        os.environ["CONFIG_FILE"] = str(config_path)
        from Docs2KG.kg_construction.semantic_kg.ontology.entity_type_llm import EntityTypesLLMGenerator

        from Docs2KG.digitization.image.pdf_docling import PDFDocling

        print("Converting the entire PDF with Docs2KG PDFDocling...", flush=True)
        markdown_path = PDFDocling(file_path=pdf_path).process()
        chunks = read_chunks(markdown_path, args.chunk_chars)
        print(f"Markdown: {markdown_path}; {len(chunks)} text batches.", flush=True)

        generator = EntityTypesLLMGenerator(
            project_id="afc_ontology_generation", agent_name=args.model, agent_type="codex"
        )
        discovered, seen = [], set()
        progress = {
            "source_pdf": pdf_path.name, "source_markdown": str(markdown_path),
            "batches_total": len(chunks), "batches_completed": 0, "model": args.model,
        }
        for index, chunk in enumerate(chunks, 1):
            print(f"Generating types: batch {index}/{len(chunks)}", flush=True)
            suggestions = generator.generate_entity_types(content=chunk)
            if not isinstance(suggestions, list) or not all(isinstance(t, str) for t in suggestions):
                raise RuntimeError(f"Invalid suggestions in batch {index}; earlier results remain saved.")
            for value in suggestions:
                value = value.strip()
                if value and value.casefold() not in seen:
                    seen.add(value.casefold())
                    discovered.append(value)
            generator.entity_type_list = discovered.copy()
            ontology["entity_types"] = discovered
            ontology_path.write_text(json.dumps(ontology, indent=2) + "\n")
            progress["batches_completed"] = index
            (output / "generation.json").write_text(json.dumps(progress, indent=2) + "\n")
    print(f"Saved {len(discovered)} proposed entity types to {ontology_path}")
    print("Review these types before extraction. Relationships are not generated.")
    print("Your config.yml was not changed. Generated entity types are now in the output ontology.")


if __name__ == "__main__":
    main()
