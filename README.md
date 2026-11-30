# Docs2KG

**A Human-LLM Collaborative Approach to Unified Knowledge Graph Construction from Heterogeneous Documents**

[![Paper](https://img.shields.io/badge/Paper-View-green?style=flat&logo=adobeacrobatreader)](./docs/files/Docs2KG.v2.pdf)
![PyPI](https://img.shields.io/pypi/v/Docs2KG)
[![Demo](https://img.shields.io/badge/Demo-Available-blue)](https://docs2kg.ai4wa.com/Video/)
![Lint](https://github.com/AI4WA/Docs2KG/actions/workflows/lint.yml/badge.svg)
![Documentation](https://github.com/AI4WA/Docs2KG/actions/workflows/docs.yml/badge.svg)
[![DOI](https://zenodo.org/badge/797819169.svg)](https://doi.org/10.5281/zenodo.14788362)

## Installation

We have published the package to PyPi: [Docs2KG](https://pypi.org/project/Docs2KG/),

You can install it via:

```bash
pip install Docs2KG

python -m spacy download en_core_web_sm
```

---

![Docs2KG Design](./docs/images/Docs2KG-Design.jpg)

---

## Setup and Tutorial

Detailed setup and tutorial can be found in the [documentation](https://docs2kg.ai4wa.com/Tutorial/1.GettingStarted/).

You have two ways to run the package:

- import the package in the code, and hook it with your own code
- run the package in the command line

### Command Line

```bash
# first setup the CONFIG_FILE environment variable to local one
export CONFIG_FILE=config.yml # or any other path for the configuration file
docs2kg # this command will tell you how to use the package

# we currently support the following commands
docs2kg process-document your_input_file --agent-name phi3.5 --agent-type ollama --project-id your_project_id
docs2kg batch-process your_input_dir --agent-name phi3.5 --agent-type ollama --project-id your_project_id
docs2kg list-formats # list all the supported formats
```

```text
Usage: docs2kg [OPTIONS] COMMAND [ARGS]...

  Docs2KG - Document to Knowledge Graph conversion tool.

  Supports multiple document formats: PDF, DOCX, HTML, and EPUB.

Options:
  -c, --config PATH  Path to the configuration file (default: ./config.yml)
  --help             Show this message and exit.

Commands:
  batch-process     Process all supported documents in a directory.
  list-formats      List all supported document formats.
  neo4j             Load data to Neo4j database.
  process-document  Process a single document file.
```

```text
Usage: docs2kg process-document [OPTIONS] FILE_PATH

  Process a single document file.

  FILE_PATH: Path to the document file (PDF, DOCX, HTML, or EPUB)

Options:
  -p, --project-id TEXT  Project ID for the knowledge graph construction
  -n, --agent-name TEXT  Name of the agent to use for NER extraction
  -t, --agent-type TEXT  Type of the agent to use for NER extraction
  --help                 Show this message and exit.
```

```text
Usage: docs2kg neo4j [OPTIONS] PROJECT_ID

  Load data to Neo4j database.

Options:
  -m, --mode [import|export|load|docker_start|docker_stop]
                                  Mode of operation (import or export)
  -u, --neo4j-uri TEXT            URI for the Neo4j database
  -U, --neo4j-user TEXT           Username for the Neo4j database
  -P, --neo4j-password TEXT       Password for the Neo4j database
  -r, --reset_db                  Reset the database before loading data
  --help      
```

### Codex app-server backend (source checkout)

The `codex` agent uses the local Codex CLI and its ChatGPT login, following
this workspace's Concordia integration. It does not use the OpenAI API key in
`config.yml`, and refuses API-key accounts or unavailable subscription allowance.
It has no dependency on Concordia. Each extraction request uses a fresh ephemeral
thread with tools disabled; it does not share conversation history.

With your `.venv` active and the editable installation complete:

1. Ensure the Codex CLI is installed and on PATH; run `codex login` and choose
   ChatGPT, then check `codex login status`.
2. Create `config.yml` from `config.example.yml` if needed. Configure the data
   directories and semantic KG/ontology files as usual. Keep the existing config
   sections: the shared configuration schema still requires them even when their
   backends are unused. Placeholder API keys are not used by the Codex agent.
3. Choose a model available to your Codex account and run:

```bash
export CONFIG_FILE="$PWD/config.yml"
docs2kg process-document "/absolute/path/to/document.pdf" \
  --agent-type codex \
  --agent-name YOUR_CODEX_MODEL \
  --project-id my_project
```

The same agent options work with `docs2kg batch-process`. From Python:

```python
from Docs2KG.agents.manager import AgentManager

agent = AgentManager(agent_name="YOUR_CODEX_MODEL", agent_type="codex")
result = agent.process_input('Extract entities as a JSON array from: Wellington.')
print(result["response"])
```

The optional `codex` configuration section sets the CLI path and per-request
timeout (seconds, default 300). Calls fail without API-key fallback or automatic
retries when login, allowance, or generation fails. Model sampling controls and
hard output token limits are not configured through this backend. Document
content is sent to Codex for inference; the CLI is launched from a temporary
working directory rather than the source checkout.

## Motivation

To digest diverse unstructured documents into a unified knowledge graph, there are two main challenges:

- **How to get the documents to be digitized?**
    - With the dual-path data processing
        - For image based documents, like scanned PDF, images, etc., we can process them through the layout analysis and
          OCR, etc. Docling and MinerU are focusing on this part.
        - For native digital documents, like ebook, docx, html, etc., we can process them through the programming parser
    - It is promising that we will have a robust solution soon.
- **How to construct a high-quality unified knowledge graph with less effort?**

For now, a lot of tools are focusing on the first challenge, however, overlook the second challenge.

To construct a high-quality unified knowledge graph with less effort, we propose the Docs2KG.

- We adapt both bottom-up and top-down approaches to construct the unified knowledge graph and its ontology with the
  help of LLM.
- We organise the knowledge graph from three aspects:
    - MetaKG: the knowledge about all documents, like the author, the publication date, etc.
    - LayoutKG: the knowledge about the layout of the documents, like title, subtitle, section, etc.
    - SemanticKG: the knowledge about the content of the documents, like entities, relations, etc.
- We provide a human-LLM collaborative interface which allows human to review and enhance the generated knowledge graph.
    - An updated version of ontology, entity list, relation list will in return help the KG Construction LLM agent to
      generate better results in the next iteration.
    - The output of the knowledge graph can be used in downstream applications, like RAG, etc.
    - Link for the human-LLM collaborative interface: [Docs2KG](https://docs2kg.kaiaperth.com/)
    - After the annotation, metrics to evaluate the quality of automatic construction will be provided.
        - How many entities are correctly extracted by each method?
        - How many relations are correctly extracted by each method?
        - Contribution and retention of each method in the final knowledge graph, including human annotation.

Example of the interface, you only need to register, and you can access it freely.

![Interface](./docs/images/interface-example.png)
![Metrics](./docs/images/metric-example.png)

---

## Development

```bash
python3 -m venv venv
source venv/bin/activate
pip install -r requirements.txt
pip install -r requirements.dev.txt

pip install -e .
```

---

## Citation

If you find this package useful, please consider citing our work:

```bibtex
@misc{sun2024docs2kg,
    title = {Docs2KG: Unified Knowledge Graph Construction from Heterogeneous Documents Assisted by Large Language Models},
    author = {Qiang Sun and Yuanyi Luo and Wenxiao Zhang and Sirui Li and Jichunyang Li and Kai Niu and Xiangrui Kong and Wei Liu},
    year = {2024},
    eprint = {2406.02962},
    archivePrefix = {arXiv},
    primaryClass = {cs.CL}
}
```
### Reuse Docling Markdown

After `custom/generate_pdf_ontology.py` has converted the PDF, add
`--skip-docling` to `process-document` to reuse its Markdown:

```bash
docs2kg process-document ./data/input/446596_2025_AFC_Annual_Report.pdf \
  --agent-type codex --agent-name gpt-6-luna --project-id afc_2025 \
  --skip-docling
```

The flag requires nonempty Markdown in the usual
`data/output/<PDF stem>/PDFDocling/<PDF stem>.md` location (under the configured
output directory). It does not check whether the PDF changed; omit the flag to
refresh conversion. Layout construction and entity extraction still run.
For `batch-process`, the flag reuses Markdown for PDFs while other formats are
processed normally. Without the flag, conversion behavior is unchanged.

### Restart LLM entity extraction

The prompt-based entity extractor automatically saves each successful chunk,
including empty results, under:

```text
data/output/projects/<project-id>/checkpoints/<document-stem>/<fingerprint>/
```

The actual root follows `data.output_dir`. Rerun the same command with the same
project ID to reuse saved chunks. Add `--skip-docling` to reuse the existing PDF
Markdown as well. Layout JSON can be rebuilt; the chunk checkpoints survive it.
The document text, model/backend, and allowed entity types determine the
fingerprint. Changes to any of these start a separate checkpoint set.

Failures now stop prompt-based extraction rather than silently skipping a chunk;
batch processing also stops on these extraction failures. After restoring login,
network access, or subscription allowance, rerun to retry the unfinished chunk.
Ctrl+C also keeps previously saved chunks. A request interrupted before its
checkpoint is saved may need to be repeated. Writes use atomic replacement.

This checkpoints the prompt-based extractor, not PDF conversion or spaCy's
candidate-verification calls. Existing running Python processes must be restarted
to load this change; results from earlier runs cannot be recovered retroactively.
Removing the matching checkpoint directory forces fresh LLM extraction.

### Project log file

`process-document` and `batch-process` append INFO-level and higher messages to
`data/output/projects/<project-id>/run.log` (under the configured output root),
while retaining console output. This includes extraction progress, results,
warnings, errors, and run boundaries. A restart appends to the same log.
The file captures Loguru messages during the command, not terminal progress bars,
third-party stdout, or configuration messages emitted before command startup.
