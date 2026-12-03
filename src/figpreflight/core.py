from contextlib import closing
from dataclasses import dataclass
from math import ceil, hypot, isfinite
from pathlib import Path

import pypdfium2 as pdfium
from pypdfium2 import raw


@dataclass(frozen=True)
class Placement:
    page: int
    index: int
    pixels: tuple[int, int]
    inches: tuple[float, float]
    corners: tuple[tuple[float, float], ...]

    @property
    def ppi(self) -> tuple[float, float]:
        return self.pixels[0] / self.inches[0], self.pixels[1] / self.inches[1]

    def needed_pixels(self, threshold: float) -> tuple[int, int]:
        return tuple(ceil(round(edge * threshold, 6)) for edge in self.inches)


@dataclass(frozen=True)
class Report:
    pages: int
    threshold: float
    images: tuple[Placement, ...]

    @property
    def warnings(self) -> tuple[Placement, ...]:
        return tuple(image for image in self.images if min(image.ppi) < self.threshold)


def parse_threshold(value: str) -> float:
    threshold = float(value)
    if not isfinite(threshold) or threshold <= 0:
        raise ValueError("PPI threshold must be a positive finite number.")
    return threshold


def _placement(page, image, page_number, index):
    # Image matrices map the unit square; ancestor forms map it into page space.
    matrix = image.get_matrix()
    parent = image.container
    while parent is not None:
        matrix = matrix.multiply(parent.get_matrix())
        parent = parent.container

    edges = hypot(matrix.a, matrix.b) / 72, hypot(matrix.c, matrix.d) / 72
    if not all(isfinite(edge) and edge > 0 for edge in edges):
        return None
    if matrix.a * matrix.d == matrix.b * matrix.c:
        return None

    corners = tuple(matrix.on_point(x, y) for x, y in ((0, 0), (1, 0), (1, 1), (0, 1)))
    xs, ys = zip(*corners)
    left, bottom, right, top = page.get_bbox()
    if max(xs) <= left or min(xs) >= right or max(ys) <= bottom or min(ys) >= top:
        return None

    pixels = image.get_px_size()
    if min(pixels) <= 0:
        return None
    return Placement(page_number, index, pixels, edges, corners)


def inspect_pdf(path: Path, threshold: float = 300) -> Report:
    threshold = parse_threshold(str(threshold))
    images = []
    with pdfium.PdfDocument(path) as document:
        pages = len(document)
        for page_index in range(pages):
            with closing(document[page_index]) as page:
                index = 1
                for obj in page.get_objects(filter=[raw.FPDF_PAGEOBJ_IMAGE]):
                    image = _placement(page, obj, page_index + 1, index)
                    if image is not None:
                        images.append(image)
                        index += 1
    return Report(pages, threshold, tuple(images))


def render_preview(path: Path, image: Placement, max_size=(480, 320)):
    with pdfium.PdfDocument(path) as document, closing(document[image.page - 1]) as page:
        scale = min(2.0, 1800 / max(page.get_size()))
        with closing(page.render(scale=scale)) as bitmap:
            positions = bitmap.get_posconv(page)
            xs, ys = zip(*(positions.to_bitmap(x, y) for x, y in image.corners))
            box = (
                max(0, min(xs)),
                max(0, min(ys)),
                min(bitmap.width, max(xs)),
                min(bitmap.height, max(ys)),
            )
            if box[0] >= box[2] or box[1] >= box[3]:
                raise ValueError("Image is too small to preview.")
            preview = bitmap.to_pil().crop(box)
    preview.thumbnail(max_size)
    return preview
