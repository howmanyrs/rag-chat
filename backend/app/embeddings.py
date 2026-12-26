from pathlib import Path

from fastembed import TextEmbedding
from fastembed.common.model_description import ModelSource, PoolingType

MODEL = "intfloat/multilingual-e5-small"
DIMENSION = 384


class Embeddings:
    def __init__(self, cache_path: Path):
        if not any(model["model"] == MODEL for model in TextEmbedding.list_supported_models()):
            TextEmbedding.add_custom_model(
                model=MODEL,
                sources=ModelSource(hf=MODEL),
                model_file="onnx/model.onnx",
                pooling=PoolingType.MEAN,
                normalization=True,
                dim=DIMENSION,
            )
        self.encoder = TextEmbedding(model_name=MODEL, cache_dir=str(cache_path), threads=4)

    def passages(self, texts: list[str]) -> list[list[float]]:
        documents = [f"passage: {text}" for text in texts]
        return [vector.tolist() for vector in self.encoder.embed(documents, batch_size=16)]

    def query(self, text: str) -> list[float]:
        return next(self.encoder.embed([f"query: {text}"])).tolist()

    def offsets(self, text: str) -> list[tuple[int, int]]:
        # E5 returns the rest of long inputs in padded overflow windows.
        encoded = self.encoder.model.tokenizer.encode(text, add_special_tokens=False)
        return [
            (start, end)
            for part in [encoded, *encoded.overflowing]
            for start, end in part.offsets
            if end > start
        ]
