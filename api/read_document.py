"""One-shot, resource-limited worker. Only document bytes travel over stdin."""
import io
import json
from pathlib import Path
import sys

if sys.platform == 'linux':
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (768 << 20, 768 << 20))
    resource.setrlimit(resource.RLIMIT_CPU, (22, 24))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))
    resource.setrlimit(resource.RLIMIT_FSIZE, (0, 0))  # stdout is a pipe
    resource.setrlimit(resource.RLIMIT_NOFILE, (64, 64))

from PIL import Image, ImageOps
import pypdfium2 as pdfium

Image.MAX_IMAGE_PIXELS = 20_000_000


def scan(image):
    image.thumbnail((2400, 2400))
    image = ImageOps.autocontrast(image.convert('L'))
    import tesserocr
    data = Path(__file__).resolve().parent / 'tessdata'
    with tesserocr.PyTessBaseAPI(lang='rus', path=str(data), psm=6) as api:
        api.SetImage(image)
        api.Recognize()
        lines, metrics = [], []
        it = api.GetIterator()
        level = tesserocr.RIL.TEXTLINE
        if it:
            while True:
                line = (it.GetUTF8Text(level) or '').strip()
                if line:
                    lines.append(line)
                    metrics.append(round(it.Confidence(level)))
                if not it.Next(level):
                    break
        return '\n'.join(lines), 'OCR', metrics


def read(data):
    if not data.startswith(b'%PDF-'):
        with Image.open(io.BytesIO(data), formats=['JPEG','PNG']) as im:
            if im.width*im.height > Image.MAX_IMAGE_PIXELS or getattr(im,'is_animated',False):
                raise ValueError()
            yield scan(ImageOps.exif_transpose(im))
        return
    with pdfium.PdfDocument(data) as pdf:
        if not 1 <= len(pdf) <= 8:
            raise ValueError()
        for i in range(len(pdf)):
            page = pdf[i]
            text = page.get_textpage().get_text_bounded()
            if len(text.strip()) >= 45:
                yield text, 'PDF', []
            else:
                w,h = page.get_size()
                if min(w,h) <= 0:
                    raise ValueError()
                bitmap = page.render(scale=min(3,2400/max(w,h)))
                yield scan(bitmap.to_pil())
            page.close()


if __name__ == '__main__':
    payload = sys.stdin.buffer.read(5*1024*1024+1)
    if len(payload) > 5*1024*1024:
        raise ValueError()
    pages = list(read(payload))
    if any(len(t)>30000 for t,_,_ in pages):
        raise ValueError()
    print(json.dumps(pages))
