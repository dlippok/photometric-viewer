from dataclasses import dataclass

import cairo
import gi

gi.require_version("Pango", "1.0")
gi.require_version("PangoCairo", "1.0")
from gi.repository import Pango, PangoCairo

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfPageSize
from photometric_viewer.formats.pdf import PDF_PAGE_SIZES
from photometric_viewer.utils.plotters import (
    LightDistributionPlotter,
    LightDistributionPlotterSettings,
)


PAGE_MARGIN = 40
HEADER_FONT_SIZE = 8
BODY_FONT_SIZE = 10
FOOTER_FONT_SIZE = 8
TABLE_FONT_SIZE = 6
TABLE_MIN_COLUMN_WIDTH = 25
TABLE_CELL_PADDING = 2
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
        show_chrome_on_first_page: bool = True,
    ):
        self.context = context
        self.width, self.height = PDF_PAGE_SIZES[page_size]
        self.margin = margin
        self.content_left = margin
        self.content_width = self.width - margin * 2
        self.page_number = 0
        self.show_chrome_on_first_page = show_chrome_on_first_page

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

    def draw_cover(
        self,
        title: str,
        subtitle: str,
        attributes: tuple[tuple[str, str], ...],
        luminaire: Luminaire | None,
        ldc_settings: LightDistributionPlotterSettings,
        created_by: str = "",
        description: str = "",
        additional_free_text: str = "",
        other: str = "",
    ):
        self.draw_text(title, font_size=24, bold=True, spacing_after=4)
        if subtitle:
            self.draw_text(subtitle, font_size=14, spacing_after=20)
        else:
            self.y += 20

        gap = 12
        columns_width = self.content_width - gap
        ldc_width = columns_width / 3
        attributes_width = columns_width - ldc_width
        top = self.y
        ldc_height = ldc_width
        if top + ldc_height > self.content_bottom:
            self._begin_page()
            top = self.y

        if luminaire is not None and luminaire.intensity_values:
            self._draw_light_distribution_diagram(
                self.content_left,
                top,
                ldc_width,
                luminaire,
                ldc_settings,
            )
        attributes_x = self.content_left + ldc_width + gap
        table_height = self.draw_key_value_table(
            attributes,
            attributes_x,
            attributes_width,
        )
        self.y = max(top + ldc_height, top + table_height) + 12

        if other:
            self.draw_text(other, spacing_after=8)
        if created_by:
            self.draw_text(f"Created by: {created_by}", spacing_after=8)
        if description:
            self.draw_text(description, spacing_after=8)
        if additional_free_text:
            self.draw_text(additional_free_text)

    def _draw_light_distribution_diagram(
        self,
        x: float,
        y: float,
        size: float,
        luminaire: Luminaire,
        settings: LightDistributionPlotterSettings,
    ):
        plotter = LightDistributionPlotter(settings=settings)
        plotter.size = 300
        self.context.save()
        self.context.rectangle(x, y, size, size)
        self.context.clip()
        self.context.translate(x, y)
        self.context.scale(size / plotter.size, size / plotter.size)
        plotter.draw(self.context, luminaire)
        self.context.restore()
        self.context.save()
        self.context.set_source_rgb(0.75, 0.75, 0.75)
        self.context.set_line_width(0.5)
        self.context.rectangle(x, y, size, size)
        self.context.stroke()
        self.context.restore()

    def draw_key_value_table(
        self,
        rows: tuple[tuple[str, str], ...],
        x: float | None = None,
        width: float | None = None,
        label_fraction: float = 0.38,
        font_size: float = 9,
        cell_padding: float = 5,
    ) -> float:
        if not rows:
            return 0

        x = self.content_left if x is None else x
        width = self.content_width if width is None else width
        start_page = self.page_number
        start_y = self.y
        label_width = width * label_fraction
        value_width = width - label_width

        for label, value in rows:
            label_lines = wrap_text(
                self.context, label, label_width - cell_padding * 2, font_size
            )
            value_lines = wrap_text(
                self.context, value, value_width - cell_padding * 2, font_size
            )
            row_height = max(
                _total_height(label_lines),
                _total_height(value_lines),
                font_size * 1.2,
            ) + cell_padding * 2
            if row_height > self.content_height:
                raise ValueError("A key-value row exceeds the available page content height")
            if self.y + row_height > self.content_bottom:
                self._begin_page()

            text_y = self.y + cell_padding
            for line in label_lines:
                self._show_text(
                    line.text,
                    x + cell_padding,
                    text_y,
                    font_size,
                    bold=True,
                )
                text_y += line.height
            text_y = self.y + cell_padding
            for line in value_lines:
                self._show_text(
                    line.text,
                    x + label_width + cell_padding,
                    text_y,
                    font_size,
                )
                text_y += line.height
            self.y += row_height

        if self.page_number == start_page:
            return self.y - start_y
        return self.y - self.content_top

    def draw_table(
        self,
        headers: tuple[str, ...],
        rows: tuple[tuple[str, ...], ...],
        min_column_width: float = TABLE_MIN_COLUMN_WIDTH,
        first_column_ratio: float | None = None,
    ):
        if not headers or not rows:
            return
        if any(len(row) != len(headers) for row in rows):
            raise ValueError("Every table row must have the same number of cells as its header")

        first_column_width = max(min_column_width, min(50, self.content_width * 0.15))
        data_column_width = self.content_width - first_column_width
        if data_column_width < min_column_width:
            raise ValueError("Page width is too small to render the table")
        columns_per_band = max(1, int(data_column_width // min_column_width))

        for start in range(1, len(headers), columns_per_band):
            end = min(start + columns_per_band, len(headers))
            band_headers = (headers[0],) + headers[start:end]
            band_rows = tuple((row[0],) + row[start:end] for row in rows)
            if start > 1:
                self._begin_page()
            self._draw_table_band(
                band_headers,
                band_rows,
                first_column_width,
                TABLE_FONT_SIZE,
                first_column_ratio,
            )

    def draw_property_table(
        self,
        title: str,
        rows: tuple[tuple[str, str], ...],
        label_fraction: float = 0.38,
        font_size: float = TABLE_FONT_SIZE,
        cell_padding: float = TABLE_CELL_PADDING,
    ):
        width = self.content_width
        label_width = width * label_fraction

        def lines_and_height(text: str, column_width: float, bold: bool = False):
            lines = wrap_text(
                self.context,
                text,
                column_width - cell_padding * 2,
                font_size,
                bold,
            )
            height = max(_total_height(lines), font_size * 1.2) + cell_padding * 2
            return lines, height

        title_lines, title_height = lines_and_height(title, width, bold=True)
        if title_height > self.content_height:
            raise ValueError("A property table title exceeds the available page content height")

        def draw_cell(
            x: float,
            cell_width: float,
            height: float,
            text_lines: tuple[_TextLine, ...],
            bold: bool = False,
            background: tuple[float, float, float] | None = None,
        ):
            if background:
                self.context.save()
                self.context.set_source_rgb(*background)
                self.context.rectangle(x, self.y, cell_width, height)
                self.context.fill()
                self.context.restore()

            self.context.save()
            self.context.set_source_rgb(0.75, 0.75, 0.75)
            self.context.set_line_width(0.4)
            self.context.rectangle(x, self.y, cell_width, height)
            self.context.stroke()
            self.context.restore()

            text_y = self.y + cell_padding
            for line in text_lines:
                self._show_text(
                    line.text,
                    x + cell_padding,
                    text_y,
                    font_size,
                    bold,
                )
                text_y += line.height

        first_row_height = 0
        if rows:
            _, first_label_height = lines_and_height(
                rows[0][0], label_width, bold=True
            )
            _, first_value_height = lines_and_height(rows[0][1], width - label_width)
            first_row_height = max(first_label_height, first_value_height)
            if title_height + first_row_height > self.content_height:
                raise ValueError("A property table row exceeds the available page content height")

        if self.y + title_height + first_row_height > self.content_bottom:
            self._begin_page()
        draw_cell(
            self.content_left,
            width,
            title_height,
            title_lines,
            bold=True,
            background=(0.92, 0.92, 0.92),
        )
        self.y += title_height

        for label, value in rows:
            label_lines, label_height = lines_and_height(label, label_width, bold=True)
            value_lines, value_height = lines_and_height(value, width - label_width)
            row_height = max(label_height, value_height)
            if row_height > self.content_height:
                raise ValueError("A property table row exceeds the available page content height")
            if self.y + row_height > self.content_bottom:
                self._begin_page()
            draw_cell(self.content_left, label_width, row_height, label_lines, bold=True)
            draw_cell(
                self.content_left + label_width,
                width - label_width,
                row_height,
                value_lines,
            )
            self.y += row_height
        if self.y + 8 <= self.content_bottom:
            self.y += 8

    def _draw_table_band(
        self,
        headers: tuple[str, ...],
        rows: tuple[tuple[str, ...], ...],
        first_column_width: float,
        font_size: float,
        first_column_ratio: float | None = None,
    ):
        if first_column_ratio is None:
            data_column_width = (self.content_width - first_column_width) / (len(headers) - 1)
            column_widths = (first_column_width,) + (data_column_width,) * (len(headers) - 1)
        else:
            unit_width = self.content_width / (
                first_column_ratio + len(headers) - 1
            )
            column_widths = (
                first_column_ratio * unit_width,
            ) + (unit_width,) * (len(headers) - 1)

        def measure_row(cells, bold=False):
            return max(
                (
                    sum(line.height for line in wrap_text(
                        self.context,
                        cell,
                        width - TABLE_CELL_PADDING * 2,
                        font_size,
                        bold,
                    ))
                    for cell, width in zip(cells, column_widths)
                ),
                default=font_size * 1.2,
            ) + TABLE_CELL_PADDING * 2

        header_height = measure_row(headers, bold=True)
        if header_height + TABLE_CELL_PADDING * 2 > self.content_height:
            raise ValueError("Table headers exceed the available page content height")

        def draw_row(cells, height, bold=False, row_header=False, background=None):
            x = self.content_left
            for index, (cell, width) in enumerate(zip(cells, column_widths)):
                if background:
                    self.context.save()
                    self.context.set_source_rgb(*background)
                    self.context.rectangle(x, self.y, width, height)
                    self.context.fill()
                    self.context.restore()

                self.context.save()
                self.context.set_source_rgb(0.75, 0.75, 0.75)
                self.context.set_line_width(0.4)
                self.context.rectangle(x, self.y, width, height)
                self.context.stroke()
                self.context.restore()

                lines = wrap_text(
                    self.context,
                    cell,
                    width - TABLE_CELL_PADDING * 2,
                    font_size,
                    bold,
                )
                text_y = self.y + TABLE_CELL_PADDING
                for line in lines:
                    self._show_text(
                        line.text,
                        x + TABLE_CELL_PADDING,
                        text_y,
                        font_size,
                        bold or (row_header and index == 0),
                    )
                    text_y += line.height
                x += width
            self.y += height

        def draw_header():
            draw_row(headers, header_height, bold=True, background=(0.92, 0.92, 0.92))

        if self.y + header_height > self.content_bottom:
            self._begin_page()
        draw_header()

        for row in rows:
            row_height = measure_row(row)
            if row_height + header_height > self.content_height:
                raise ValueError("A table row exceeds the available page content height")
            if self.y + row_height > self.content_bottom:
                self._begin_page()
                draw_header()
            draw_row(row, row_height, row_header=True)

        if self.y + 8 <= self.content_bottom:
            self.y += 8

    def new_page(self):
        self._begin_page()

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
        if self.page_number > 1 or self.show_chrome_on_first_page:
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
