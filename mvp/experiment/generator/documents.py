"""Free-text and scanned-document generation (decision D-Q3, option 2).

Text documents are written as .txt. "Scanned" documents are genuinely rendered to an image and
then degraded the way a real desk scanner or phone photo degrades paper: skew, uneven lighting,
speckle, blur and JPEG-style loss. Every scan also ships an OCR transcript carrying realistic
character-confusion errors, so a consumer that "reads the scan" gets imperfect text rather than
the clean original. The clean original is never published outside the sealed reference.
"""

from __future__ import annotations

import hashlib
import json
import random
import textwrap
from dataclasses import dataclass, field
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageEnhance, ImageFilter, ImageFont

from .noise import _TYPO_CONFUSIONS

_FONT_CANDIDATES = (
    r"C:\Windows\Fonts\consola.ttf",
    r"C:\Windows\Fonts\arial.ttf",
    r"C:\Windows\Fonts\calibri.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
    "/System/Library/Fonts/Menlo.ttc",
)

PAGE_WIDTH = 1240  # ~A4 at 150 dpi
PAGE_HEIGHT = 1754
MARGIN = 90
LINE_HEIGHT = 30
WRAP_COLUMNS = 88


def _load_font(size: int = 21) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in _FONT_CANDIDATES:
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


@dataclass(slots=True)
class Document:
    """One generated document: its text, where it lives, and what it is evidence for."""

    document_id: str
    kind: str
    title: str
    body: str
    form: str  # "text" | "scan"
    subject_resource_id: str
    object_key: str = ""
    excerpt: str = ""
    ocr_text: str = ""
    evidence_for: list[str] = field(default_factory=list)


class DocumentBuilder:
    """Writes documents to out/<dataset>/documents/ and returns MinIO object keys."""

    def __init__(self, root: Path, dataset: str, rng: random.Random) -> None:
        self.root = root
        self.dataset = dataset
        self.rng = rng
        self._text_dir = root / "documents" / "text"
        self._scan_dir = root / "documents" / "scan"
        self._text_dir.mkdir(parents=True, exist_ok=True)
        self._scan_dir.mkdir(parents=True, exist_ok=True)
        self._font = _load_font()
        self._documents: list[Document] = []

    # -- public API ---------------------------------------------------------------------------

    def add(
        self,
        document_id: str,
        kind: str,
        title: str,
        body: str,
        subject_resource_id: str,
        *,
        scanned: bool,
        evidence_for: list[str] | None = None,
    ) -> Document:
        form = "scan" if scanned else "text"
        document = Document(
            document_id=document_id,
            kind=kind,
            title=title,
            body=body,
            form=form,
            subject_resource_id=subject_resource_id,
            evidence_for=evidence_for or [],
        )
        if scanned:
            self._write_scan(document)
        else:
            self._write_text(document)
        document.excerpt = self._excerpt(document)
        self._documents.append(document)
        return document

    def write_index(self) -> int:
        path = self.root / "documents" / "index.jsonl"
        with path.open("w", encoding="utf-8", newline="\n") as handle:
            for document in self._documents:
                handle.write(
                    json.dumps(
                        {
                            "document_id": document.document_id,
                            "kind": document.kind,
                            "title": document.title,
                            "form": document.form,
                            "object_key": document.object_key,
                            "subject_resource_id": document.subject_resource_id,
                            "excerpt": document.excerpt,
                        },
                        ensure_ascii=False,
                    )
                    + "\n"
                )
        return len(self._documents)

    @property
    def documents(self) -> list[Document]:
        return self._documents

    # -- writers ------------------------------------------------------------------------------

    def _write_text(self, document: Document) -> None:
        key = f"{self.dataset}/documents/text/{document.document_id}.txt"
        target = self._text_dir / f"{document.document_id}.txt"
        content = f"{document.title}\n{'=' * len(document.title)}\n\n{document.body}\n"
        target.write_text(content, encoding="utf-8")
        document.object_key = key

    def _write_scan(self, document: Document) -> None:
        key = f"{self.dataset}/documents/scan/{document.document_id}.png"
        target = self._scan_dir / f"{document.document_id}.png"
        image = self._render_page(document)
        image = self._degrade(image)
        image.save(target, format="PNG", optimize=True)
        document.object_key = key
        document.ocr_text = self._ocr_transcript(document)
        (self._scan_dir / f"{document.document_id}.ocr.txt").write_text(
            document.ocr_text, encoding="utf-8"
        )

    # -- rendering ----------------------------------------------------------------------------

    def _render_page(self, document: Document) -> Image.Image:
        image = Image.new("L", (PAGE_WIDTH, PAGE_HEIGHT), color=244)
        draw = ImageDraw.Draw(image)
        y = MARGIN
        draw.text((MARGIN, y), document.title.upper(), font=self._font, fill=25)
        y += LINE_HEIGHT
        draw.line((MARGIN, y + 6, PAGE_WIDTH - MARGIN, y + 6), fill=90, width=2)
        y += LINE_HEIGHT

        for paragraph in document.body.splitlines():
            if not paragraph.strip():
                y += LINE_HEIGHT // 2
                continue
            for line in textwrap.wrap(paragraph, WRAP_COLUMNS) or [""]:
                if y > PAGE_HEIGHT - MARGIN:
                    return image
                # per-line jitter: real paper is never perfectly aligned
                x = MARGIN + self.rng.randint(-2, 2)
                draw.text((x, y), line, font=self._font, fill=self.rng.randint(20, 55))
                y += LINE_HEIGHT
        return image

    def _degrade(self, image: Image.Image) -> Image.Image:
        """Skew, uneven lighting, speckle, blur — what a scanner or phone camera does to paper."""

        # 1. page skew — the sheet is never square on the glass
        angle = self.rng.uniform(-2.4, 2.4)
        image = image.rotate(angle, resample=Image.BICUBIC, fillcolor=236, expand=False)

        # 2. uneven lighting: a soft gradient multiplied over the page, so one edge falls into
        #    shadow the way a lid that does not close flat or a phone camera leaves it
        gradient = Image.linear_gradient("L").resize(image.size)
        if self.rng.random() < 0.5:
            gradient = gradient.transpose(Image.FLIP_TOP_BOTTOM)
        if self.rng.random() < 0.5:
            gradient = gradient.transpose(Image.ROTATE_90).resize(image.size)
        # compress the gradient into a plausible illumination range before multiplying
        shade = gradient.point(lambda v: int(198 + v * 0.22))
        image = ImageChops.multiply(image, shade).point(lambda v: min(255, int(v * 1.18)))

        # 3. sensor grain
        noise = Image.effect_noise(image.size, self.rng.uniform(14, 26))
        image = Image.blend(image, noise, self.rng.uniform(0.16, 0.24))

        # 4. optical softness
        image = image.filter(ImageFilter.GaussianBlur(radius=self.rng.uniform(0.5, 1.1)))

        # 5. contrast and brightness loss typical of a cheap scan
        image = ImageEnhance.Contrast(image).enhance(self.rng.uniform(0.72, 0.95))
        image = ImageEnhance.Brightness(image).enhance(self.rng.uniform(0.90, 1.04))

        # 6. dust and toner specks
        draw = ImageDraw.Draw(image)
        for _ in range(self.rng.randint(12, 60)):
            x = self.rng.randrange(image.width)
            y = self.rng.randrange(image.height)
            radius = self.rng.randint(1, 3)
            draw.ellipse((x, y, x + radius, y + radius), fill=self.rng.randint(60, 150))

        # 7. an occasional fold or scanner streak
        if self.rng.random() < 0.25:
            x = self.rng.randrange(image.width // 4, 3 * image.width // 4)
            draw.line((x, 0, x + self.rng.randint(-8, 8), image.height), fill=210, width=2)
        return image

    # -- OCR simulation -----------------------------------------------------------------------

    def _ocr_transcript(self, document: Document) -> str:
        """What an OCR engine would have produced from the degraded scan."""

        rng = random.Random(
            int.from_bytes(hashlib.sha256(document.document_id.encode()).digest()[:8], "big")
        )
        lines = []
        for line in f"{document.title}\n\n{document.body}".splitlines():
            lines.append(self._ocr_line(rng, line))
        return "\n".join(lines) + "\n"

    @staticmethod
    def _ocr_line(rng: random.Random, line: str) -> str:
        if not line.strip():
            return line
        characters = list(line)
        for index, character in enumerate(characters):
            roll = rng.random()
            if roll < 0.012 and character in _TYPO_CONFUSIONS:
                characters[index] = _TYPO_CONFUSIONS[character]
            elif roll < 0.017:
                characters[index] = rng.choice((".", ",", " ", "'", "|"))
            elif roll < 0.020:
                characters[index] = character + character
        rendered = "".join(characters)
        if rng.random() < 0.05:  # OCR loses word spacing
            rendered = rendered.replace(" ", "", 1)
        return rendered

    # -- helpers ------------------------------------------------------------------------------

    @staticmethod
    def _excerpt(document: Document, limit: int = 240) -> str:
        source = document.ocr_text if document.form == "scan" else document.body
        flat = " ".join(source.split())
        return flat[:limit]
