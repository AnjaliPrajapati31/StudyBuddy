from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
from .providers import transcribe, describe_image


@dataclass
class Section:
    text: str
    location: str


def image_text(image):
    import pytesseract
    buffer = BytesIO()
    image.convert('RGB').save(buffer, format='PNG')
    caption = describe_image(buffer.getvalue())
    try:
        ocr = pytesseract.image_to_string(image)
    except pytesseract.TesseractNotFoundError:
        if not caption:
            raise ValueError('Install Tesseract OCR or configure VISION_MODEL to read images and scanned pages.')
        ocr = ''
    return '\n'.join(part for part in [ocr.strip(), caption] if part)


def extract(path: Path):
    suffix = path.suffix.lower()
    if suffix in {'.txt', '.md'}:
        yield Section(path.read_text(encoding='utf-8'), 'Text')
    elif suffix == '.pdf':
        import pymupdf
        from PIL import Image
        from ..config import settings
        with pymupdf.open(path) as pdf:
            if len(pdf) > 300:
                raise ValueError('Please split PDFs longer than 300 pages before uploading.')
            for number, page in enumerate(pdf, 1):
                text = page.get_text().strip()
                if not text or (settings.vision_model and page.get_images()):
                    pix = page.get_pixmap(matrix=pymupdf.Matrix(1.5, 1.5))
                    text += '\n' + image_text(Image.open(BytesIO(pix.tobytes('png'))))
                if text.strip():
                    yield Section(text, f'Page {number}')
    elif suffix == '.pptx':
        from pptx import Presentation
        from PIL import Image
        from ..config import settings
        presentation = Presentation(path)
        if len(presentation.slides) > 300:
            raise ValueError('Please split presentations longer than 300 slides.')
        for number, slide in enumerate(presentation.slides, 1):
            texts = [shape.text for shape in slide.shapes if shape.has_text_frame]
            if slide.has_notes_slide:
                texts.append(slide.notes_slide.notes_text_frame.text)
            for shape in slide.shapes:
                if shape.has_table:
                    texts.extend(' | '.join(cell.text for cell in row.cells) for row in shape.table.rows)
                if shape.shape_type == 13 and settings.vision_model:
                    texts.append(image_text(Image.open(BytesIO(shape.image.blob))))
            yield Section('\n'.join(texts), f'Slide {number}')
    elif suffix in {'.png', '.jpg', '.jpeg', '.webp'}:
        from PIL import Image
        with Image.open(path) as image:
            image.load()
            yield Section(image_text(image), 'Image')
    else:
        for segment in transcribe(path):
            start, end = int(segment['start']), int(segment['end'])
            yield Section(segment['text'], f'{start//60:02d}:{start%60:02d}–{end//60:02d}:{end%60:02d}')


def chunk_sections(sections, size=180, overlap=35):
    # MiniLM's 256-token window favors small chunks; word counts approximate tokens.
    if not 0 <= overlap < size:
        raise ValueError('Overlap must be smaller than chunk size')
    for section in sections:
        words = section.text.split()
        for start in range(0, len(words), size - overlap):
            yield Section(' '.join(words[start:start + size]), section.location)
            if start + size >= len(words):
                break
