from dataclasses import dataclass

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

from photometric_viewer.model.pdf import PdfPageSize
from photometric_viewer.formats.pdf import PDF_PAGE_SIZES


PAGE_MARGIN = 40
HEADER_FONT_SIZE = 8
BODY_FONT_SIZE = 10
FOOTER_FONT_SIZE = 8
HEADER_PADDING = 8
FOOTER_PADDING = 8


@dataclass(frozen=True)
class _TextLine:
    text: str
    height: float


def wrap_text(
    context: cairo.Context,
    text: str,
    width: float,
    font_size: float = BODY_FONT_SIZE,
    bold: bool = False,
) -> tuple[_TextLine, ...]:
    if width <= 0:
        raise ValueError("Text width must be greater than zero")

    layout = _create_layout(context, font_size, bold)
    layout.set_width(round(width * Pango.SCALE))
    layout.set_wrap(Pango.WrapMode.WORD_CHAR)
    layout.set_text(text, -1)

    encoded_text = layout.get_text().encode("utf-8")
    lines = []
    for index in range(layout.get_line_count()):
        line = layout.get_line_readonly(index)
        start = line.get_start_index()
        end = start + line.get_length()
        line_text = encoded_text[start:end].decode("utf-8")

        line_layout = _create_layout(context, font_size, bold)
        line_layout.set_text(line_text, -1)
        _, line_height = line_layout.get_pixel_size()
        lines.append(_TextLine(line_text, max(line_height, font_size * 1.2)))

    return tuple(lines)


class PdfPaginator:
    def __init__(
        self,
        context: cairo.Context,
        page_size: PdfPageSize,
        app_name: str = "Photometric Viewer",
        custom_header: str = "",
        custom_footer: str = "",
        margin: float = PAGE_MARGIN,
    ):
        self.context = context
        self.width, self.height = PDF_PAGE_SIZES[page_size]
        self.margin = margin
        self.content_left = margin
        self.content_width = self.width - margin * 2
        self.page_number = 0

        if self.content_width <= 0:
            raise ValueError("Page margins leave no content width")

        header_column_width = self.content_width / 2
        self.header_lines_left = wrap_text(
            context, app_name, header_column_width, HEADER_FONT_SIZE
        )
        self.header_lines_right = wrap_text(
            context, custom_header, header_column_width, HEADER_FONT_SIZE
        ) if custom_header else ()
        header_height = max(
            _total_height(self.header_lines_left),
            _total_height(self.header_lines_right),
        )
        self.content_top = margin + HEADER_PADDING + header_height + HEADER_PADDING

        footer_column_width = self.content_width / 2
        self.footer_lines_left = wrap_text(
            context, custom_footer, footer_column_width, FOOTER_FONT_SIZE
        ) if custom_footer else ()
        self.footer_height = max(
            _total_height(self.footer_lines_left),
            _single_line_height(context, "Page 9999", FOOTER_FONT_SIZE),
        )
        self.content_bottom = self.height - margin - FOOTER_PADDING - self.footer_height - FOOTER_PADDING

        if self.content_top >= self.content_bottom:
            raise ValueError("Page header and footer leave no content area")

        self.y = self.content_top
        self._begin_page()

    @property
    def content_height(self) -> float:
        return self.content_bottom - self.content_top

    def draw_text(
        self,
        text: str,
        font_size: float = BODY_FONT_SIZE,
        bold: bool = False,
        color: tuple[float, float, float] = (0, 0, 0),
        spacing_after: float = 0,
        keep_with_next: float = 0,
    ):
        starting_page = self.page_number
        paragraphs = text.splitlines() or [""]
        lines = []
        for paragraph in paragraphs:
            paragraph_lines = wrap_text(
                self.context, paragraph, self.content_width, font_size, bold
            )
            lines.extend(paragraph_lines or (_TextLine("", font_size * 1.2),))

        for index, line in enumerate(lines):
            following_space = keep_with_next if index == 0 else 0
            self._ensure_space(line.height + following_space)
            self._show_text(line.text, self.content_left, self.y, font_size, bold, color)
            self.y += line.height

        self.y += spacing_after
        return self.page_number - starting_page

    def draw_rule(self, spacing_before: float = 4, spacing_after: float = 8):
        self._ensure_space(spacing_before + spacing_after + 1)
        self.y += spacing_before
        self.context.save()
        self.context.set_source_rgb(0.75, 0.75, 0.75)
        self.context.set_line_width(0.5)
        self.context.move_to(self.content_left, self.y)
        self.context.line_to(self.content_left + self.content_width, self.y)
        self.context.stroke()
        self.context.restore()
        self.y += spacing_after

    def draw_frame_with_text(self, text: str, height: float = 240):
        self._ensure_space(height)
        self.context.save()
        self.context.set_source_rgb(0.82, 0.82, 0.82)
        self.context.set_line_width(1)
        self.context.rectangle(
            self.content_left,
            self.y,
            self.content_width,
            height,
        )
        self.context.stroke()

        layout = _create_layout(self.context, BODY_FONT_SIZE)
        layout.set_width(round((self.content_width - 24) * Pango.SCALE))
        layout.set_alignment(Pango.Alignment.CENTER)
        layout.set_text(text, -1)
        _, text_height = layout.get_pixel_size()
        self.context.move_to(
            self.content_left + 12,
            self.y + (height - text_height) / 2,
        )
        PangoCairo.show_layout(self.context, layout)
        self.context.restore()
        self.y += height + 12

    def _ensure_space(self, height: float):
        if height > self.content_height:
            raise ValueError("A text line exceeds the available page content height")
        if self.y + height > self.content_bottom:
            self._begin_page()

    def _begin_page(self):
        if self.page_number:
            self.context.show_page()
        self.page_number += 1
        self.y = self.content_top
        self._draw_page_chrome()

    def _draw_page_chrome(self):
        right_column_x = self.content_left + self.content_width / 2
        y = self.margin + HEADER_PADDING
        self._show_lines(
            self.header_lines_left,
            self.content_left,
            y,
            HEADER_FONT_SIZE,
        )
        self._show_lines(
            self.header_lines_right,
            right_column_x,
            y,
            HEADER_FONT_SIZE,
            alignment=Pango.Alignment.RIGHT,
        )
        header_height = max(
            _total_height(self.header_lines_left),
            _total_height(self.header_lines_right),
        )
        y += header_height + HEADER_PADDING / 2
        self._draw_horizontal_rule(y)

        footer_y = self.content_bottom + FOOTER_PADDING
        self._show_lines(
            self.footer_lines_left,
            self.content_left,
            footer_y,
            FOOTER_FONT_SIZE,
        )
        page_lines = wrap_text(
            self.context, f"Page {self.page_number}", self.content_width / 2,
            FOOTER_FONT_SIZE,
        )
        self._show_lines(
            page_lines,
            right_column_x,
            footer_y,
            FOOTER_FONT_SIZE,
            alignment=Pango.Alignment.RIGHT,
        )
        self._draw_horizontal_rule(self.content_bottom + FOOTER_PADDING / 2)

    def _draw_horizontal_rule(self, y: float):
        self.context.save()
        self.context.set_source_rgb(0.75, 0.75, 0.75)
        self.context.set_line_width(0.5)
        self.context.move_to(self.content_left, y)
        self.context.line_to(self.content_left + self.content_width, y)
        self.context.stroke()
        self.context.restore()

    def _show_lines(
        self,
        lines: tuple[_TextLine, ...],
        x: float,
        y: float,
        font_size: float,
        alignment: Pango.Alignment = Pango.Alignment.LEFT,
    ):
        for line in lines:
            self._show_text(
                line.text,
                x,
                y,
                font_size,
                alignment=alignment,
                width=self.content_width / 2,
            )
            y += line.height

    def _show_text(
        self,
        text: str,
        x: float,
        y: float,
        font_size: float,
        bold: bool = False,
        color: tuple[float, float, float] = (0, 0, 0),
        alignment: Pango.Alignment = Pango.Alignment.LEFT,
        width: float | None = None,
    ):
        layout = _create_layout(self.context, font_size, bold)
        layout.set_text(text, -1)
        if width is not None:
            layout.set_width(round(width * Pango.SCALE))
            layout.set_alignment(alignment)
        self.context.save()
        self.context.set_source_rgb(*color)
        self.context.move_to(x, y)
        PangoCairo.show_layout(self.context, layout)
        self.context.restore()


def _create_layout(context: cairo.Context, font_size: float, bold: bool = False):
    layout = PangoCairo.create_layout(context)
    description = Pango.FontDescription()
    description.set_family("Sans")
    description.set_absolute_size(font_size * Pango.SCALE)
    if bold:
        description.set_weight(Pango.Weight.BOLD)
    layout.set_font_description(description)
    return layout


def _single_line_height(context: cairo.Context, text: str, font_size: float) -> float:
    layout = _create_layout(context, font_size)
    layout.set_text(text, -1)
    return layout.get_pixel_size()[1]


def _total_height(lines: tuple[_TextLine, ...]) -> float:
    return sum(line.height for line in lines)
