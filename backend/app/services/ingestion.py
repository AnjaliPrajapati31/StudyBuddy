from pathlib import Path
from ..database import SessionLocal, Document
from .extraction import extract, chunk_sections
from . import retrieval


def ingest(document_id):
    with SessionLocal() as db:
        document = db.get(Document, document_id)
        if not document:
            return
        document.status, document.error = 'processing', None
        db.commit()
        try:
            sections = list(chunk_sections(extract(Path(document.path))))
            if not sections:
                raise ValueError('No readable content found. Try a clearer scan or another document.')
            retrieval.index_document(document, sections)
            document.status, document.chunks = 'ready', len(sections)
        except Exception as exc:
            document.status = 'failed'
            # Provider and extraction messages are actionable; unknown errors stay private.
            from .providers import ProviderError
            document.error = str(exc) if isinstance(exc, (ValueError, ProviderError)) else 'Processing failed. Check OCR installation, file validity, and embedding model connectivity, then retry.'
            try:
                retrieval.remove_document(document.user_id, document.id)
            except Exception:
                pass  # Failed records are excluded from retrieval even if cleanup is unavailable.
        db.commit()
