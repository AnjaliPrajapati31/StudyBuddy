import pytest
from app.services.extraction import Section, chunk_sections, extract
from app.services import rag, retrieval
from app.services.providers import ProviderError


def test_chunk_overlap_and_location():
    chunks = list(chunk_sections([Section(' '.join(str(i) for i in range(300)), 'Page 7')], size=100, overlap=20))
    assert len(chunks) == 4
    assert chunks[0].text.split()[-20:] == chunks[1].text.split()[:20]
    assert all(c.location == 'Page 7' for c in chunks)
    assert chunks[-1].text.split()[-1] == '299'
    assert list(chunk_sections([Section('', 'Page 1')])) == []
    with pytest.raises(ValueError):
        list(chunk_sections([], size=20, overlap=20))


def test_pdf_page_locations(tmp_path):
    import pymupdf
    path = tmp_path / 'notes.pdf'
    pdf = pymupdf.open()
    pdf.new_page().insert_text((72, 72), 'The forget gate retains information.')
    pdf.new_page().insert_text((72, 72), 'The input gate adds new information.')
    pdf.save(path)
    pdf.close()
    sections = list(extract(path))
    assert [s.location for s in sections] == ['Page 1', 'Page 2']
    assert 'forget gate' in sections[0].text


def test_pptx_text_tables_notes(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches
    path = tmp_path / 'notes.pptx'
    deck = Presentation()
    slide = deck.slides.add_slide(deck.slide_layouts[1])
    slide.shapes.title.text = 'LSTM'
    slide.placeholders[1].text = 'Forget gate'
    slide.notes_slide.notes_text_frame.text = 'Revision: retained cell state'
    table = slide.shapes.add_table(1, 1, Inches(1), Inches(4), Inches(2), Inches(1)).table
    table.cell(0, 0).text = 'Sigmoid'
    deck.save(path)
    result = list(extract(path))
    assert result[0].location == 'Slide 1'
    assert all(word in result[0].text for word in ['LSTM', 'Forget gate', 'retained cell state', 'Sigmoid'])


@pytest.mark.parametrize('raw', ['{"answer":"Invented [2]","source_ids":[2]}', '{"answer":"Unmatched [1]","source_ids":[]}', '{"answer":"No inline citation","source_ids":[1]}', 'not json'])
def test_invalid_citations_rejected(monkeypatch, raw):
    monkeypatch.setattr(rag, 'complete', lambda *args, **kwargs: raw)
    sources = [{'filename': 'notes.pdf', 'location': 'Page 1', 'text': 'Cell state.'}]
    with pytest.raises(ProviderError):
        rag.answer('Explain', sources, [], 'simple')


def test_uncited_provider_answer_abstains(monkeypatch):
    monkeypatch.setattr(rag, 'complete', lambda *args, **kwargs: '{"answer":"An unsupported fact","source_ids":[]}')
    text, sources = rag.answer('Explain', [{'filename': 'x', 'location': 'Page 1', 'text': 'notes'}], [], 'simple')
    assert 'could not find' in text
    assert not sources


def test_missing_inline_citation_gets_one_format_repair(monkeypatch):
    responses = iter([
        '{"answer":"The forget gate retains state.","source_ids":[1]}',
        '{"answer":"The forget gate retains state. [1]","source_ids":[1]}',
    ])
    calls = []
    def complete(messages, **kwargs):
        calls.append(list(messages))
        return next(responses)
    monkeypatch.setattr(rag, 'complete', complete)
    text, cited = rag.answer('Explain', [{'filename': 'x', 'location': 'Page 1', 'text': 'The forget gate retains state.'}], [], 'simple')
    assert len(calls) == 2 and 'validation' in calls[1][-1]['content']
    assert '[1]' in text and cited[0]['citation'] == 1


def test_citation_repair_is_bounded_and_still_rejects_unknown_sources(monkeypatch):
    calls = []
    def complete(*args, **kwargs):
        calls.append(1)
        return '{"answer":"A claim [99]","source_ids":[99]}'
    monkeypatch.setattr(rag, 'complete', complete)
    with pytest.raises(ProviderError):
        rag.answer('Explain', [{'filename': 'x', 'location': 'Page 1', 'text': 'Notes'}], [], 'simple')
    assert len(calls) == 2


def test_real_chroma_owner_filter_and_delete(tmp_path):
    import chromadb
    store = chromadb.PersistentClient(path=str(tmp_path / 'chroma')).create_collection('test_owner_isolation', embedding_function=None)
    store.add(ids=['alice-1', 'bob-1'], embeddings=[[1.0, 0.0, 0.0], [1.0, 0.0, 0.0]], documents=['Alice notes', 'Bob private notes'], metadatas=[{'user_id': 'alice', 'document_id': 'a'}, {'user_id': 'bob', 'document_id': 'b'}])
    result = store.query(query_embeddings=[[1.0, 0.0, 0.0]], n_results=5, where=retrieval.scope('alice', ['a', 'b']))
    assert result['documents'] == [['Alice notes']]
    store.delete(where=retrieval.scope('alice', ['a']))
    assert store.get()['ids'] == ['bob-1']


def test_audio_transcript_preserves_timestamps(tmp_path, monkeypatch):
    from app.services import extraction
    monkeypatch.setattr(extraction, 'transcribe', lambda path: [{'start': 65.4, 'end': 78.2, 'text': 'The input gate adds new information.'}])
    sections = list(extract(tmp_path / 'lecture.mp3'))
    assert sections[0].location == '01:05–01:18'
    assert 'input gate' in sections[0].text


def test_image_combines_ocr_and_caption(tmp_path, monkeypatch):
    from PIL import Image
    import pytesseract
    from app.services import extraction
    monkeypatch.setattr(pytesseract, 'image_to_string', lambda image: 'Forget gate')
    monkeypatch.setattr(extraction, 'describe_image', lambda data: 'An arrow connects the forget gate to the cell state.')
    path = tmp_path / 'diagram.png'
    Image.new('RGB', (20, 20)).save(path)
    sections = list(extract(path))
    assert sections[0].location == 'Image'
    assert 'Forget gate' in sections[0].text
    assert 'arrow connects' in sections[0].text
