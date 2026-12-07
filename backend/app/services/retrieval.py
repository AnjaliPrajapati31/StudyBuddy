from functools import lru_cache
from ..config import settings


@lru_cache(maxsize=1)
def collection():
    import chromadb
    from chromadb.utils.embedding_functions.onnx_mini_lm_l6_v2 import ONNXMiniLM_L6_V2
    from chromadb.utils.embedding_functions import DefaultEmbeddingFunction
    ONNXMiniLM_L6_V2.DOWNLOAD_PATH = settings.data_dir / 'models' / 'all-MiniLM-L6-v2'
    client = chromadb.PersistentClient(path=str(settings.data_dir / 'chroma'))
    # Chroma's ONNX all-MiniLM-L6-v2 avoids requiring a full PyTorch installation.
    return client.get_or_create_collection('studybuddy_minilm_v1', embedding_function=DefaultEmbeddingFunction(), metadata={'hnsw:space': 'cosine'})


def scope(user_id, document_ids):
    return {'$and': [{'user_id': user_id}, {'document_id': {'$in': document_ids}}]}


def index_document(document, sections):
    store = collection()
    for start in range(0, len(sections), 64):
        batch = sections[start:start + 64]
        store.upsert(ids=[f'{document.id}:{i}' for i in range(start, start + len(batch))], documents=[s.text for s in batch], metadatas=[{'user_id': document.user_id, 'document_id': document.id, 'filename': document.filename, 'location': s.location, 'kind': document.kind} for s in batch])


def remove_document(user_id, document_id):
    collection().delete(where=scope(user_id, [document_id]))


def retrieve(question, user_id, document_ids, limit=5):
    if not document_ids:
        return []
    result = collection().query(query_texts=[question], n_results=limit, where=scope(user_id, document_ids), include=['documents', 'metadatas', 'distances'])
    return [dict(meta, text=text, distance=round(distance, 4)) for text, meta, distance in zip(result['documents'][0], result['metadatas'][0], result['distances'][0]) if distance <= settings.retrieval_max_distance]
