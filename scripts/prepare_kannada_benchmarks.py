"""Prepare isolated Kannada Dakshina and FLORES-200 benchmarks."""
import argparse
import hashlib
import json
import tarfile

from expand_datasets import DAKSHINA, FLORES_URL, RAW, ROOT, get_range, lexicon, write_rows

OUTPUT = ROOT / 'output/kannada-data'
SPLITS = ('train', 'dev', 'test')
# Verified member offsets in the official, uncompressed Dakshina v1.0 tar.
MEMBERS = ((611544064, 2004624), (613549568, 190913), (613741056, 194253))


def download():
    RAW.mkdir(parents=True, exist_ok=True)
    for split, (offset, size) in zip(SPLITS, MEMBERS):
        path = RAW / f'kn.{split}.tsv'
        if not path.exists():
            header = tarfile.TarInfo.frombuf(get_range(DAKSHINA, offset - 512, 512), 'utf-8', 'strict')
            name = f'dakshina_dataset_v1.0/kn/lexicons/kn.translit.sampled.{split}.tsv'
            if header.name != name or not header.isfile() or header.size != size:
                raise ValueError(f'Dakshina archive member changed: {name}')
            path.write_bytes(get_range(DAKSHINA, offset, size))
    archive = RAW / 'flores200.tar.gz'
    if not archive.exists():
        archive.write_bytes(get_range(FLORES_URL, 0, 25585843))


def exclude_overlaps(rows, heldout):
    natives = {row['native'] for row in heldout}
    aliases = {alias for row in heldout for alias in row['aliases']}
    return [row for row in rows if row['native'] not in natives and aliases.isdisjoint(row['aliases'])]


def flores_devtest(archive):
    codes = {'hindi': 'hin_Deva', 'kannada': 'kan_Knda'}
    with tarfile.open(archive, 'r:gz') as tar:
        columns = {}
        for member in tar:
            for language, code in codes.items():
                if member.name.endswith(f'/devtest/{code}.devtest'):
                    if not member.isfile() or member.size > 2_000_000:
                        raise ValueError(f'Unexpected FLORES member {member.name}')
                    columns[language] = tar.extractfile(member).read().decode('utf-8').splitlines()
    if set(columns) != set(codes) or any(len(column) != 1012 for column in columns.values()):
        raise ValueError('Kannada/Hindi FLORES devtest columns are missing or misaligned.')
    return [{'id': f'flores200-devtest-{index}', 'sentences': {'hindi': hindi, 'kannada': kannada},
             'source': 'FLORES-200', 'source_split': 'devtest', 'license': 'CC-BY-SA-4.0'}
            for index, (hindi, kannada) in enumerate(zip(columns['hindi'], columns['kannada']), 1)]


def prepare():
    train, validation, test = [lexicon('kn', split, language='kannada') for split in SPLITS]
    flores = flores_devtest(RAW / 'flores200.tar.gz')
    rows_by_file = {
        'lexicon.jsonl': exclude_overlaps(train, validation + test),
        'validation.jsonl': exclude_overlaps(validation, test),
        'test.jsonl': test,
        'flores-devtest.jsonl': flores,
    }
    for filename, rows in rows_by_file.items():
        write_rows(OUTPUT / filename, rows)
    manifest = {'counts': {file: len(rows) for file, rows in rows_by_file.items()},
                'sha256': {file: hashlib.sha256((OUTPUT / file).read_bytes()).hexdigest() for file in rows_by_file},
                'sources': {'Google Dakshina v1.0': DAKSHINA, 'FLORES-200': FLORES_URL},
                'license': 'CC-BY-SA-4.0'}
    (OUTPUT / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--download', action='store_true', help='Fetch missing official archive members and FLORES.')
    args = parser.parse_args()
    if args.download:
        download()
    print(json.dumps(prepare(), indent=2))
