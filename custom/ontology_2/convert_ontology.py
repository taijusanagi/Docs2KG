"""Convert exported ontology connections to Docs2KG [relation, source, target] arrays.

Defaults to second_run_ontology_base/neon4j_exported_ontology.json and writes
ontology.json beside it. The input is preserved; existing output is not overwritten.
"""
import argparse
import json
from pathlib import Path

DEFAULT_INPUT = Path(__file__).resolve().parent / 'second_run_ontology_base/neon4j_exported_ontology.json'


def convert_ontology(data):
    if not isinstance(data, dict):
        raise ValueError('Ontology must be a JSON object.')
    for key in ('entity_types', 'relation_types'):
        values = data.get(key)
        if not isinstance(values, list) or not all(isinstance(v, str) and v.strip() for v in values):
            raise ValueError(f'{key} must be a list of nonempty strings.')
    connections = data.get('connections')
    if not isinstance(connections, list):
        raise ValueError('connections must be a list.')
    converted = []
    for index, connection in enumerate(connections):
        if isinstance(connection, dict):
            try:
                triple = [connection['relation'], connection['source'], connection['target']]
            except KeyError as error:
                raise ValueError(f'Connection {index}: missing {error.args[0]}.') from error
        elif isinstance(connection, (list, tuple)) and len(connection) == 3:
            triple = list(connection)
        else:
            raise ValueError(f'Connection {index}: expected an object or three-element array.')
        if not all(isinstance(value, str) for value in triple):
            raise ValueError(f'Connection {index}: values must be strings.')
        relation, source, target = triple
        if relation not in data['relation_types']:
            raise ValueError(f'Connection {index}: unknown relation type {relation!r}.')
        if source not in data['entity_types'] or target not in data['entity_types']:
            raise ValueError(f'Connection {index}: unknown source or target entity type.')
        converted.append(triple)
    return {**data, 'connections': converted}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('input', nargs='?', type=Path, default=DEFAULT_INPUT)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    source = args.input.resolve()
    target = args.output.resolve() if args.output else source.with_name('ontology.json')
    try:
        if source == target:
            raise ValueError('Choose a separate output file; the input must be preserved.')
        converted = convert_ontology(json.loads(source.read_text(encoding='utf-8')))
        # Exclusive creation protects an existing ontology from accidental replacement.
        with target.open('x', encoding='utf-8') as stream:
            json.dump(converted, stream, indent=2, ensure_ascii=False)
            stream.write('\n')
    except (OSError, ValueError) as error:
        parser.exit(1, f'Conversion failed: {error}\n')
    print(f'Converted {len(converted["connections"])} connections: {target}')
    print('Original export preserved.')


if __name__ == '__main__':
    main()
