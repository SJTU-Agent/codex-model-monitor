"""Optional public inputs. Download only with an explicit --download."""
import argparse
import hashlib
from pathlib import Path
import shutil
import tempfile
import urllib.request

CORPUS = Path(__file__).resolve().parents[1] / 'build' / 'corpus'
SWE = ('https://huggingface.co/datasets/MingZhong/SWE-IF-model-outputs/'
       'resolve/ee5a84b3b5f5868b6d670b0c96daa622cfe3215c/bigcodebench/generation/')
ZH = ('https://huggingface.co/datasets/opencsg/UltraFeedback-chinese/'
      'resolve/3aa96deec7b86670559026ee9aea5dae328edc71/ultrafeedback_zh.parquet')
DIGESTS = {
    'openai__gpt-4.1_0.jsonl': '29364692799316a41e3d8f48769679c982b9c4853807110dc831c548a46e7b6f',
    'openai__gpt-4.1-mini_0.jsonl': '83bf8dfa6f7368cd34457fe59a0aa1e3979f6e3774e91c1760972950399da283',
    'qwen__qwen-2.5-72b-instruct_0.jsonl': '1e6b85b51276f8a140aac7144bcf8048af2c5b18577316c28a64f67a70f9e1d5',
    'openai__gpt-4.1_3.jsonl': 'f38c80067ca3a3a0493cff684d07c4e84032e1f99b8b8f35e7ef699ded8a9875',
    'zh.parquet': '0ef7580cb2c2b9c1747802094bb92ed4af38edd79a69ed1245086b303927c635',
}


def url(name):
    return ZH if name == 'zh.parquet' else SWE + Path(name).stem + '-instructions.jsonl'


def check(path, name):
    with path.open('rb') as stream:
        observed = hashlib.file_digest(stream, 'sha256').hexdigest()
    if observed != DIGESTS[name]:
        raise ValueError(f'{name} differs from the pinned corpus. Check the dataset revision.')


def prepare(download=False):
    if download:
        CORPUS.mkdir(parents=True, exist_ok=True)
    for name in DIGESTS:
        path = CORPUS / name
        if path.is_file():
            check(path, name)
            continue
        if not download:
            raise FileNotFoundError(f'Missing {name}. See research/README.md to prepare inputs.')
        print(f'Downloading {name} from Hugging Face', flush=True)
        with tempfile.TemporaryDirectory(dir=CORPUS) as tmp:
            partial = Path(tmp) / name
            with urllib.request.urlopen(url(name), timeout=90) as res, partial.open('xb') as out:
                shutil.copyfileobj(res, out, length=1024 * 1024)
            check(partial, name)
            # Never replace an existing file, even on concurrent runs.
            path.hardlink_to(partial)
    return dict(DIGESTS)


if __name__ == '__main__':
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument('--download', action='store_true',
                      help='Fetch missing files (~333 MB) from the two public datasets.')
    prepare(args.parse_args().download)
    print('All five public inputs match their pinned SHA-256 digests.')
