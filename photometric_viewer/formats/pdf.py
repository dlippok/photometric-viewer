import io
from dataclasses import dataclass
from typing import BinaryIO

import cairo

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfPageSize, PdfReportOptions
from photometric_viewer.model.units import LengthUnits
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


def extract_report_data(luminaire: Luminaire) -> PdfReportData:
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
    geometry = _extract_geometry(luminaire)
    direct_ratios = tuple(
        (f"{index:g}", _percentage(ratio))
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


def _extract_geometry(luminaire: Luminaire) -> tuple[PdfProperty, ...]:
    properties = []
    unit = LENGTH_UNIT_LABELS[luminaire.metadata.file_units]
    if geometry := luminaire.geometry:
        properties.extend((
            ("Luminaire shape", geometry.shape.name.replace("_", " ").title()),
            ("Luminaire width", _number_with_unit(geometry.width, f" {unit}")),
            ("Luminaire length", _number_with_unit(geometry.length, f" {unit}")),
            ("Luminaire height", _number_with_unit(geometry.height, f" {unit}")),
        ))

    if opening := luminaire.luminous_opening_geometry:
        properties.extend((
            ("Luminous opening shape", opening.shape.name.replace("_", " ").title() if opening.shape else None),
            ("Luminous opening width", _number_with_unit(opening.width, f" {unit}")),
            ("Luminous opening length", _number_with_unit(opening.length, f" {unit}")),
            ("Luminous opening height", _number_with_unit(opening.height, f" {unit}")),
            ("Luminous opening height C90", _number_with_unit(opening.height_c90, f" {unit}")),
            ("Luminous opening height C180", _number_with_unit(opening.height_c180, f" {unit}")),
            ("Luminous opening height C270", _number_with_unit(opening.height_c270, f" {unit}")),
        ))

    return _properties(properties)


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

    report = extract_report_data(luminaire)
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
    if options.sections & {PdfReportSection.GEOMETRY}:
        _draw_properties(paginator, "Geometry", report.geometry)
    if options.sections & {PdfReportSection.DIRECT_RATIOS}:
        _draw_properties(
            paginator,
            "Direct ratios for room indices",
            tuple(
                PdfProperty(f"Room index {index}", ratio)
                for index, ratio in report.direct_ratios
            ),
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
