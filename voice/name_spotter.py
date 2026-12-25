"""Offline wake phrase for a renamed assistant: "Hey <name>" (sherpa-onnx keyword spotting).

The model (about 17 MB) is downloaded once, then everything runs on this computer."""
from __future__ import annotations

import logging
import tarfile
import tempfile
import urllib.request
from pathlib import Path

from core import paths

log = logging.getLogger(__name__)

MODEL = "sherpa-onnx-kws-zipformer-gigaspeech-3.3M-2024-01-01"
URL = f"https://github.com/k2-fsa/sherpa-onnx/releases/download/kws-models/{MODEL}.tar.bz2"
FILES = {
    "encoder": "encoder-epoch-12-avg-2-chunk-16-left-64.onnx",
    "decoder": "decoder-epoch-12-avg-2-chunk-16-left-64.onnx",
    "joiner": "joiner-epoch-12-avg-2-chunk-16-left-64.onnx",
    "tokens": "tokens.txt",
    "bpe": "bpe.model",
}


def model_dir() -> Path:
    return paths.app_dir() / "models" / "wake-name"


def download() -> None:
    """Fetch the model once. Only the files listed above are unpacked."""
    folder = model_dir()
    if all((folder / f).exists() for f in FILES.values()):
        return
    folder.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / "model.tar.bz2"
        with urllib.request.urlopen(URL, timeout=60) as src, open(archive, "wb") as out:
            while block := src.read(1 << 20):
                out.write(block)
        with tarfile.open(archive, "r:bz2") as tar:
            for name in FILES.values():
                part = folder / (name + ".part")
                part.write_bytes(tar.extractfile(f"{MODEL}/{name}").read())
                part.replace(folder / name)


class NameSpotter:
    def __init__(self, name: str, threshold: float = 0.05):
        import sentencepiece
        import sherpa_onnx

        if not name.isascii():
            raise ValueError("the wake phrase needs a name written in English letters")
        download()
        folder = model_dir()
        bpe = sentencepiece.SentencePieceProcessor(model_file=str(folder / FILES["bpe"]))
        pieces = " ".join(bpe.encode(f"HEY {name.upper()}", out_type=str))
        keywords = folder / "keywords.txt"
        keywords.write_text(pieces + "\n", encoding="utf-8")
        self._kws = sherpa_onnx.KeywordSpotter(
            tokens=str(folder / FILES["tokens"]), encoder=str(folder / FILES["encoder"]),
            decoder=str(folder / FILES["decoder"]), joiner=str(folder / FILES["joiner"]),
            keywords_file=str(keywords), keywords_score=3.0, keywords_threshold=threshold, num_threads=1)
        self.reset()

    def reset(self) -> None:
        self._stream = self._kws.create_stream()

    def heard(self, pcm: bytes) -> bool:
        """Feed 16 kHz mono int16 audio; True when the phrase was just said."""
        import numpy as np

        self._stream.accept_waveform(16000, np.frombuffer(pcm, dtype=np.int16).astype(np.float32) / 32768.0)
        while self._kws.is_ready(self._stream):
            self._kws.decode_stream(self._stream)
            if self._kws.get_result(self._stream):
                self.reset()
                return True
        return False
