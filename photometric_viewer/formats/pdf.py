import io
from dataclasses import dataclass
from typing import BinaryIO

import cairo

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfPageSize, PdfReportOptions
from photometric_viewer.model.units import LengthUnits, length_factor
from photometric_viewer.utils import calc
from photometric_viewer.utils.project import PROJECT


PDF_PAGE_SIZES = {
    PdfPageSize.A4: (595.275590551, 841.88976378),
    PdfPageSize.LETTER: (612.0, 792.0),
}
LENGTH_UNIT_LABELS = {
    LengthUnits.METERS: "m",
    LengthUnits.CENTIMETERS: "cm",
    LengthUnits.MILLIMETERS: "mm",
    LengthUnits.FEET: "ft",
    LengthUnits.INCHES: "in",
}
MAX_GAMMA_ANGLES = 16


@dataclass(frozen=True)
class PdfProperty:
    name: str
    value: str


@dataclass(frozen=True)
class PdfReportData:
    header: tuple[PdfProperty, ...]
    photometric_properties: tuple[PdfProperty, ...]
    lamps_and_ballasts: tuple[tuple[PdfProperty, ...], ...]
    additional_properties: tuple[PdfProperty, ...]
    geometry: tuple[PdfProperty, ...]
    direct_ratios: tuple[tuple[str, str], ...]
    intensity_values: tuple[tuple[str, str, str], ...]


def create_pdf_surface(output: BinaryIO, page_size: PdfPageSize) -> cairo.PDFSurface:
    width, height = PDF_PAGE_SIZES[page_size]
    return cairo.PDFSurface(output, width, height)


def extract_report_data(
    luminaire: Luminaire,
    length_units: LengthUnits | None = None,
) -> PdfReportData:
    metadata = luminaire.metadata
    header = _properties((
        ("Luminaire", metadata.luminaire),
        ("Catalog number", metadata.catalog_number),
        ("Manufacturer", metadata.manufacturer),
        ("Measurement", metadata.measurement),
        ("Date and user", metadata.date_and_user),
        ("File", metadata.filename),
    ))

    calculated_photometry = calc.PhotometricPropertiesCalculator().calculate(luminaire)
    photometric_properties = _properties((
        ("Luminous flux", _number_with_unit(calculated_photometry.luminous_flux.value, " lm")),
        ("Efficacy", _number_with_unit(calculated_photometry.efficacy.value, " lm/W")),
        ("Light output ratio", _percentage(calculated_photometry.lor.value)),
        ("Downward flux fraction", _percentage(calculated_photometry.dff.value)),
    ))

    lamps_and_ballasts = tuple(
        _properties((
            ("Description", lamp.description),
            ("Catalog number", lamp.catalog_number),
            ("Number of lamps", lamp.number_of_lamps),
            ("Position", lamp.position),
            ("Lumens per lamp", _number_with_unit(lamp.lumens_per_lamp, " lm")),
            ("Wattage", _number_with_unit(lamp.wattage, " W")),
            ("Color", lamp.color),
            ("CRI", lamp.cri),
            ("Ballast", lamp.ballast_description),
            ("Ballast catalog number", lamp.ballast_catalog_number),
        ))
        for lamp in luminaire.lamps
    )

    additional_properties = _properties(
        (name.title().replace("_", " ").strip(), value)
        for name, value in metadata.additional_properties.items()
    )
    geometry = _extract_geometry(
        luminaire,
        length_units if length_units is not None else metadata.file_units,
    )
    direct_ratios = tuple(
        (f"{index:g}", f"{ratio:.3g}")
        for index, ratio in sorted(metadata.direct_ratios_for_room_indices.items())
    )
    intensity_values = tuple(
        (f"{c_angle:g}", f"{gamma_angle:g}", f"{intensity:g}")
        for (c_angle, gamma_angle), intensity in sorted(luminaire.intensity_values.items())
    )

    return PdfReportData(
        header=header,
        photometric_properties=photometric_properties,
        lamps_and_ballasts=lamps_and_ballasts,
        additional_properties=additional_properties,
        geometry=geometry,
        direct_ratios=direct_ratios,
        intensity_values=intensity_values,
    )


def build_intensity_table(
    intensity_values: tuple[tuple[str, str, str], ...],
) -> tuple[tuple[str, ...], tuple[tuple[str, ...], ...]]:
    c_angles = sorted({c_angle for c_angle, _, _ in intensity_values}, key=float)
    all_gamma_angles = sorted({gamma for _, gamma, _ in intensity_values}, key=float)
    if len(all_gamma_angles) > MAX_GAMMA_ANGLES:
        last_index = len(all_gamma_angles) - 1
        indices = {
            round(index * last_index / (MAX_GAMMA_ANGLES - 1))
            for index in range(MAX_GAMMA_ANGLES)
        }
        gamma_angles = [all_gamma_angles[index] for index in sorted(indices)]
    else:
        gamma_angles = all_gamma_angles
    values = {
        (c_angle, gamma): str(int(round(float(intensity))))
        for c_angle, gamma, intensity in intensity_values
    }

    headers = ("",) + tuple(f"{gamma}°" for gamma in gamma_angles)
    rows = tuple(
        (f"C{c_angle}",) + tuple(values.get((c_angle, gamma), "") for gamma in gamma_angles)
        for c_angle in c_angles
    )
    return headers, rows


def get_export_tool_attribution() -> str:
    return (
        f"Exported with {PROJECT.name} version {PROJECT.version}, "
        f"developed by {PROJECT.developer_name} and licensed under the "
        f"{PROJECT.license} license."
    )


def get_export_tool_links() -> tuple[tuple[str, str], ...]:
    return tuple(
        (property.name, property.value)
        for property in _properties((
            ("Website", PROJECT.urls.homepage),
            ("Issue tracker", PROJECT.urls.bug_tracker),
            ("Support", PROJECT.urls.support),
        ))
    )


def _properties(items) -> tuple[PdfProperty, ...]:
    return tuple(
        PdfProperty(str(name), str(value))
        for name, value in items
        if value is not None and value != ""
    )


def _number_with_unit(value, unit: str) -> str | None:
    if value is None:
        return None
    return f"{value:g}{unit}"


def _percentage(value) -> str | None:
    if value is None:
        return None
    return f"{value * 100:g}%"


def _extract_geometry(
    luminaire: Luminaire,
    length_units: LengthUnits,
) -> tuple[PdfProperty, ...]:
    properties = []
    if geometry := luminaire.geometry:
        properties.extend((
            (
                "Luminaire geometry",
                _format_geometry(
                    geometry.shape.name.replace("_", " ").title(),
                    " x ".join((
                        _dimension(geometry.width, length_units),
                        _dimension(geometry.length, length_units),
                        _dimension(geometry.height, length_units),
                    )),
                ),
            ),
        ))

    if opening := luminaire.luminous_opening_geometry:
        dimensions = " x ".join((
            _dimension(opening.width, length_units),
            _dimension(opening.length, length_units),
        ))
        if opening.height_c90 is None:
            if opening.height not in (None, 0):
                dimensions += f" x {_dimension(opening.height, length_units)}"
        else:
            heights_by_angle = (
                ("C0", opening.height),
                ("C90", opening.height_c90),
                ("C180", opening.height_c180),
                ("C270", opening.height_c270),
            )
            if any(height not in (None, 0) for _, height in heights_by_angle):
                heights = ", ".join(
                    _dimension(height, length_units, angle)
                    for angle, height in heights_by_angle
                    if height is not None
                )
                dimensions += f" x {heights}"
        properties.extend((
            (
                "Luminous opening geometry",
                _format_geometry(
                    opening.shape.name.replace("_", " ").title() if opening.shape else None,
                    dimensions,
                ),
            ),
        ))

    return _properties(properties)


def _dimension(
    value: float | None,
    units: LengthUnits,
    plane: str | None = None,
) -> str:
    if value is None:
        return "-"
    precision = {
        LengthUnits.METERS: 2,
        LengthUnits.CENTIMETERS: 1,
        LengthUnits.MILLIMETERS: 0,
        LengthUnits.FEET: 2,
        LengthUnits.INCHES: 2,
    }[units]
    converted_value = value * length_factor(units)
    plane_label = f"({plane})" if plane else ""
    return f"{converted_value:.{precision}f}{plane_label} {LENGTH_UNIT_LABELS[units]}"


def _format_geometry(shape: str | None, dimensions: str) -> str:
    return f"{shape}\n{dimensions}" if shape else dimensions


def export_photometry(
    luminaire: Luminaire,
    options: PdfReportOptions | None = None,
) -> bytes:
    from photometric_viewer.formats.pdf_layout import PdfPaginator
    from photometric_viewer.model.pdf import PdfReportSection

    options = options or PdfReportOptions.for_luminaire(luminaire)
    if not options.title:
        options.title = "Photometric report"
    options.author = "Example Lighting Ltd."
    options.description = "Luminaire specification and photometric data."
    options.additional_free_text = "Additional information goes here."

    from photometric_viewer.utils.gi.GSettings import SettingsManager

    settings = SettingsManager().settings
    length_units = (
        luminaire.metadata.file_units
        if settings.length_units_from_file
        else settings.length_units
    )
    if length_units is None:
        raise ValueError("A preferred length unit must be selected for PDF export")
    report = extract_report_data(luminaire, length_units)
    output = io.BytesIO()
    surface = create_pdf_surface(output, options.page_size)
    surface.set_metadata(cairo.PDF_METADATA_TITLE, options.title)
    context = cairo.Context(surface)
    paginator = PdfPaginator(
        context,
        options.page_size,
        show_chrome_on_first_page=False,
    )

    header_attributes = tuple(
        (property.name, property.value)
        for property in report.header
        if property.name not in {"Luminaire", "Catalog number"}
    )
    catalog_number = next(
        (property.value for property in report.header if property.name == "Catalog number"),
        "",
    )
    if PdfReportSection.ADDITIONAL_PROPERTIES in options.sections:
        header_attributes += tuple(
            (property.name, property.value)
            for property in report.additional_properties
        )
    if PdfReportSection.GEOMETRY in options.sections:
        header_attributes += tuple(
            (property.name, property.value)
            for property in report.geometry
        )
    paginator.draw_cover(
        options.title,
        catalog_number,
        header_attributes,
        (
            luminaire
            if PdfReportSection.LIGHT_DISTRIBUTION_DIAGRAM in options.sections
            else None
        ),
        options.ldc_settings,
        created_by=options.author,
        description=options.description,
        additional_free_text=options.additional_free_text,
    )
    paginator.new_page()

    if options.sections & {PdfReportSection.PHOTOMETRIC_PROPERTIES}:
        _draw_properties(paginator, "Photometric properties", report.photometric_properties)
    if options.sections & {PdfReportSection.LAMPS_AND_BALLASTS}:
        for index, properties in enumerate(report.lamps_and_ballasts, start=1):
            _draw_properties(paginator, f"Lamp and ballast {index}", properties)
    if options.sections & {PdfReportSection.DIRECT_RATIOS}:
        if report.direct_ratios:
            paginator.draw_text(
                "Direct ratios for room indices",
                bold=True,
                spacing_after=8,
                keep_with_next=8,
            )
            paginator.draw_table(
                ("Room index",) + tuple(index for index, _ in report.direct_ratios),
                (("Direct ratio",) + tuple(
                    ratio
                    for _, ratio in report.direct_ratios
                ),),
                first_column_ratio=3,
            )
    if options.sections & {PdfReportSection.INTENSITY_VALUES}:
        if report.intensity_values:
            paginator.new_page()
            paginator.draw_text("Intensity values", bold=True, spacing_after=8)
            headers, rows = build_intensity_table(report.intensity_values)
            paginator.draw_table(headers, rows)
            paginator.draw_rule()
    if options.include_export_details_page:
        paginator.new_page()
        paginator.draw_text(
            get_export_tool_attribution(),
            color=(0.45, 0.45, 0.45),
            spacing_after=12,
        )
        for label, url in get_export_tool_links():
            paginator.draw_text(
                f"{label}: {url}",
                color=(0.45, 0.45, 0.45),
                spacing_after=4,
            )
    surface.finish()
    return output.getvalue()


def _draw_properties(paginator, heading: str, properties: tuple[PdfProperty, ...]):
    if not properties:
        return
    paginator.draw_text(heading, bold=True, spacing_after=4, keep_with_next=8)
    paginator.draw_key_value_table(tuple(
        (property.name, property.value)
        for property in properties
    ))
