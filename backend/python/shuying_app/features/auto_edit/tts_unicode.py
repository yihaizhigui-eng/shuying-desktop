"""Read native text resources through Unicode-aware Python I/O, inside the TTS process.

Pynini and SentencePiece both expose serialized-model APIs. Use the shipped
compiled grammars and tokenizer bytes directly; do not rebuild/write another
component's cache or require an English installation/user directory.
"""
from pathlib import Path


def bind_unicode_resources(runtime: Path):
    import pynini
    import sentencepiece
    import tn
    from tn.processor import Processor
    from indextts.utils import front

    class EditingNormalizer(front.TextNormalizer):
        def load(self):
            if self.zh_normalizer is not None and self.en_normalizer is not None:
                return
            zh_root = runtime / "indextts/utils/tagger_cache"
            en_root = Path(tn.__file__).parent
            for language, directory, order in [("zh", zh_root, "tn"), ("en", en_root, "en_tn")]:
                normalizer = Processor(name=f"{language}_normalizer", ordertype=order)
                normalizer.tagger = pynini.Fst.read_from_string((directory / f"{language}_tn_tagger.fst").read_bytes()).optimize()
                normalizer.verbalizer = pynini.Fst.read_from_string((directory / f"{language}_tn_verbalizer.fst").read_bytes()).optimize()
                setattr(self, f"{language}_normalizer", normalizer)

    def tokenizer_from_bytes(*args, **kwargs):
        model_file = kwargs.pop("model_file", None)
        if model_file is not None:
            kwargs["model_proto"] = Path(model_file).read_bytes()
        return sentencepiece.SentencePieceProcessor(*args, **kwargs)

    front.TextNormalizer = EditingNormalizer
    front.SentencePieceProcessor = tokenizer_from_bytes
