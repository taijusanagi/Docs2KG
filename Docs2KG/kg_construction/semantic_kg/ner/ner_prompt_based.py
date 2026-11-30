import json
import hashlib
import os
import tempfile
from pathlib import Path
from typing import Any, Dict, List

from loguru import logger

from Docs2KG.agents.manager import AgentManager
from Docs2KG.kg_construction.semantic_kg.base import SemanticKGConstructionBase
from Docs2KG.utils.config import PROJECT_CONFIG


class ExtractionInterrupted(RuntimeError):
    """Extraction stopped; successful chunks remain available for restart."""


def atomic_json(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    descriptor, temporary = tempfile.mkstemp(dir=path.parent, prefix=".checkpoint-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(value, stream, ensure_ascii=False)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class NERLLMPromptExtractor(SemanticKGConstructionBase):
    """
    Extract named entities using LLM and Entity Type List
    """

    def __init__(
        self,
        project_id: str,
        agent_name="phi3.5",
        agent_type="ollama",
        **kwargs,
    ):
        """
        Initialize LLM NER Extractor

        Args:
            llm_entity_type_agent: Whether to use LLM for entity type judgement
        """
        super().__init__(
            project_id=project_id,
        )

        self._checkpoint_model = {"name": agent_name, "type": agent_type.lower()}
        self._checkpoint_dir = None
        self._checkpoint_block = 0
        self.llm_ner_extract_agent = AgentManager(agent_name, agent_type, **kwargs)
        self.entity_type_list = []
        self.load_entity_type()

    def extract_entities(self, text: str) -> List[Dict[str, Any]]:
        """
        Extract entities from the given text, handling long texts by splitting into chunks

        Args:
            text: Text to extract entities from

        Returns:
            list: List of dictionaries containing entity information with format:
            {
                "id": str,          # Unique identifier for the entity
                "end": int,         # End position in text
                "start": int,       # Start position in text
                "text": str,        # Matched text
                "label": str,       # Entity type/label
                "confidence": float # Confidence score
            }
        """
        if not text or (len(self.entity_type_list) == 0):
            return []

        # Split text into chunks, preserving the periods
        text_chunks = [
            chunk.strip() + "." for chunk in text.split(".") if chunk.strip()
        ]

        # Process each chunk while tracking overall character position
        all_entities = []
        current_position = 0

        for chunk_index, chunk in enumerate(text_chunks):
            # Create prompt for current chunk
            chunk_prompt = f"""
            Extract entities from the given text:
            {chunk.lower()}

            It should be one of the following entity types:
            {", ".join(self.entity_type_list)}

            Please output a list of entities in the following format via JSON:
            [
                    {{
                        "text": "entity text",
                        "label": "entity type",
                        "confidence": 1.0
                    }},
                    ...
                ]

            entity text is the matched text
            entity type is the label of the entity
            confidence is the confidence score of the entity, it should be within [0.0, 1.0]
            You should return it as an array of JSON objects.
            """

            try:
                checkpoint = None
                if self._checkpoint_dir is not None:
                    checkpoint = self._checkpoint_dir / f"{self._checkpoint_block}-{chunk_index}.json"
                reused = checkpoint is not None and checkpoint.exists()
                if reused:
                    verified_chunk_entities = json.loads(checkpoint.read_text())
                    if not isinstance(verified_chunk_entities, list):
                        raise ValueError(f"Invalid checkpoint: {checkpoint}")
                else:
                    res = self.llm_ner_extract_agent.process_input(
                        chunk_prompt, reset_session=True
                    )
                    entities_json = json.loads(res["response"].strip())
                    if isinstance(entities_json, dict):
                        entities_json = [entities_json]
                    verified_chunk_entities = self.verify_output_entities(
                        chunk.lower(), entities_json
                    )
                    # Save chunk-local positions before adjusting them for the block.
                    # Empty successful results count as completed too.
                    if checkpoint is not None:
                        atomic_json(checkpoint, verified_chunk_entities)

                logger.info(
                    f"Verified entities for chunk: {len(verified_chunk_entities)}. \n{verified_chunk_entities}"
                )
                # Adjust start and end positions based on current position in overall text
                for entity in verified_chunk_entities:
                    entity["start"] += current_position
                    entity["end"] += current_position
                    entity["method"] = self.__class__.__name__

                all_entities.extend(verified_chunk_entities)
                if getattr(self, "_progress", None) is not None:
                    if not reused:
                        self._progress["new"] += 1
                    if not reused:
                        self._report_progress()

            except Exception as e:
                raise ExtractionInterrupted(
                    "LLM extraction stopped. Completed chunks are saved; rerun the "
                    "same command to resume. Failed chunk was not marked complete. "
                    f"Cause: {e}"
                ) from e

            # Update current position for next chunk
            current_position += len(chunk)

        logger.critical(
            f"All extracted and verified entities: {len(all_entities)}. \n{all_entities}"
        )
        return all_entities

    def _report_progress(self):
        progress = self._progress
        completed = progress["saved"] + progress["new"]
        total = progress["total"]
        percent = 100 * completed / total if total else 100
        logger.info(
            f"LLM progress: {completed}/{total} chunks completed ({percent:.1f}%)"
        )

    def verify_output_entities(
        self, text, entities: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        Verify the extracted entities, the start and end indices is correct

        Args:
            text: Text to extract entities from
            entities: List of extracted entities

        Returns:
            list: List of verified entities
        """
        verified_entities = []
        for entity in entities:
            if entity["label"] not in self.entity_type_list:
                logger.info(
                    f"Dropping entity: {entity} for entity type: {entity['label']}"
                )
                logger.warning(f"Entity type {entity['label']} not in entity type list")
                continue
            entity["start"], entity["end"] = self.locate_text_start_end(text, entity)
            if entity["start"] is None or entity["end"] is None:
                logger.error(f"Failed to locate entity: {entity}")
                continue
            entity["start"], entity["end"] = int(entity["start"]), int(entity["end"])
            # add a unique id for the entity
            entity["id"] = (
                f"ner-llm-{hash(entity['text'] + str(entity['start']) + str(entity['end']) + entity['label'])}"
            )
            verified_entities.append(entity)
        return verified_entities

    @staticmethod
    def verify_entity_position(start, end, text, entity):
        """
        Verify the entity position in the text

        Args:
            start: Start index of the entity
            end: End index of the entity
            text: Text to extract entities from
            entity: Extracted entity

        Returns:
            bool: True if the entity position is correct, False otherwise
        """
        try:
            return text[start:end] == entity["text"]
        except Exception as e:
            logger.error(f"Failed to verify entity position: {str(e)}")
            return False

    @staticmethod
    def locate_text_start_end(text, entity):
        """
        Locate the start and end index of the entity in the text

        Args:
            text: Text to extract entities from
            entity: Extracted entity

        Returns:
            tuple: Start and end index of the entity
        """
        try:
            start = text.find(entity["text"])
            # if start == -1, which means the entity is not found in the text
            if start == -1:
                return None, None
            end = start + len(entity["text"])
            return start, end
        except Exception as e:
            logger.error(f"Failed to locate entity in text: {str(e)}")
            return None, None

    def construct_kg(self, input_data: List[Path]) -> None:
        """
        Construct a semantic knowledge graph from input data.

        Args:
            input_data: Input data to construct the knowledge graph
        """
        logger.info(
            f"Extracting entities from {len(input_data)} layout knowledge graphs"
        )
        for layout_kg_path in input_data:
            if not layout_kg_path.exists():
                logger.error(f"Layout knowledge graph not found at {layout_kg_path}")
                continue
            layout_kg = self.load_layout_kg(layout_kg_path)

            if "data" not in layout_kg:
                logger.error(f"Document data not found in {layout_kg_path}")
                continue

            identity = {
                "version": 1,
                "model": self._checkpoint_model,
                "entity_types": sorted(self.entity_type_list),
                "blocks": [item.get("text") for item in layout_kg["data"]],
            }
            fingerprint = hashlib.sha256(
                json.dumps(identity, sort_keys=True, ensure_ascii=False).encode()
            ).hexdigest()
            self._checkpoint_dir = (
                self.project_folder / "checkpoints" / layout_kg_path.stem / fingerprint
            )
            self._checkpoint_dir.mkdir(parents=True, exist_ok=True)
            logger.debug(f"LLM checkpoints: {self._checkpoint_dir}")
            total = saved = 0
            if self.entity_type_list:
                for block_index, item in enumerate(layout_kg["data"]):
                    chunks = [part for part in item.get("text", "").split(".") if part.strip()]
                    total += len(chunks)
                    for chunk_index in range(len(chunks)):
                        checkpoint = self._checkpoint_dir / f"{block_index}-{chunk_index}.json"
                        if checkpoint.is_file():
                            try:
                                valid = isinstance(json.loads(checkpoint.read_text()), list)
                            except (OSError, ValueError):
                                valid = False
                            if not valid:
                                raise ExtractionInterrupted(f"Invalid saved checkpoint: {checkpoint}")
                            saved += 1
            self._progress = {"total": total, "saved": saved, "new": 0}
            if saved:
                logger.info(f"Checkpoint found: {saved}/{total} chunks already processed.")
            else:
                logger.info("No completed checkpoint found; starting extraction from the beginning.")
            self._report_progress()

            for block_index, item in enumerate(layout_kg["data"]):
                self._checkpoint_block = block_index
                if "text" not in item:
                    logger.error(f"Text not found in document item: {item}")
                    continue
                text = item["text"]
                try:
                    entities = self.extract_entities(text)
                except BaseException:
                    # Preserve completed blocks on interruption, including Ctrl+C.
                    atomic_json(layout_kg_path, layout_kg)
                    raise
                # extend the extracted entities to the layout knowledge graph
                item["entities"].extend(entities)
                # remove duplicated entities based on start and end positions, text and label
                item["entities"] = self.unique_entities(item["entities"])

            atomic_json(layout_kg_path, layout_kg)


if __name__ == "__main__":
    # Test entity extraction
    example_project_id = "wamex"
    example_json = (
        PROJECT_CONFIG.data.output_dir
        / "projects"
        / example_project_id
        / "layout"
        / "gsdRec_2024_08.json"
    )
    # ner_extractor = NERLLMExtractor(
    #     project_id=example_project_id,
    #     agent_name="gpt-4o",
    #     agent_type="cloud",
    # )
    ner_extractor = NERLLMPromptExtractor(
        project_id=example_project_id,
        agent_name="phi3.5",
        agent_type="ollama",
    )
    ner_extractor.construct_kg([example_json])
