"""Download the reference embedding model over standard HTTPS, pinned and hashed."""
import hashlib
import json
import urllib.request
from pathlib import Path
from src.project_paths import PROJECT_ROOT

MODEL = 'sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2'
REVISION = 'e8f8c211226b894fcb81acc59f3b34ba3efd5f42'
DEST = PROJECT_ROOT / '.cache' / 'models' / 'paraphrase-multilingual-MiniLM-L12-v2'
FILES = ['config.json', 'config_sentence_transformers.json', 'modules.json',
    'sentence_bert_config.json', '1_Pooling/config.json', 'tokenizer.json',
    'tokenizer_config.json', 'special_tokens_map.json', 'sentencepiece.bpe.model', 'model.safetensors']
WEIGHTS_SHA256 = 'eaa086f0ffee582aeb45b36e34cdd1fe2d6de2bef61f8a559a1bbc9bd955917b'


def main():
    manifest = dict(model=MODEL, revision=REVISION, files={})
    for name in FILES:
        path = DEST / name
        path.parent.mkdir(parents=True, exist_ok=True)
        if not path.exists():
            request = urllib.request.Request(f'https://huggingface.co/{MODEL}/resolve/{REVISION}/{name}')
            temp = path.with_suffix(path.suffix+'.part')
            received = 0
            with urllib.request.urlopen(request, timeout=40) as response, temp.open('wb') as out:
                if response.status != 200:
                    raise RuntimeError('Expected complete file response')
                expected_length = response.headers.get('Content-Length')
                while chunk := response.read(4*1024*1024):
                    out.write(chunk)
                    received += len(chunk)
                    if received % (40*1024*1024) == 0:
                        print(f'{name}: {received//(1024*1024)} MiB',flush=True)
            if expected_length and received != int(expected_length):
                raise RuntimeError('Incomplete file')
            temp.replace(path)
        digest = hashlib.file_digest(path.open('rb'), 'sha256').hexdigest()
        if name=='model.safetensors' and digest != WEIGHTS_SHA256:
            raise RuntimeError('Model weight checksum mismatch')
        manifest['files'][name] = dict(bytes=path.stat().st_size, sha256=digest)
        print('Verified:',name,flush=True)
    (DEST/'download_manifest.json').write_text(json.dumps(manifest,indent=2),encoding='utf-8')
    print('Pinned multilingual model ready.',flush=True)


if __name__=='__main__':
    try:
        main()
    except Exception as exc:
        raise SystemExit('Model download failed: '+type(exc).__name__) from None
