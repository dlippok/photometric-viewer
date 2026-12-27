import io
import re
from dataclasses import dataclass
from typing import BinaryIO

import cairo

from photometric_viewer.model.luminaire import (
    Lamps,
    Luminaire,
    LuminousOpeningShape,
    Shape,
)
from photometric_viewer.model.pdf import PdfPageSize, PdfReportOptions
from photometric_viewer.model.units import LengthUnits, length_factor
from photometric_viewer.utils import calc
from photometric_viewer.utils.project import PROJECT


PDF_PAGE_SIZES = {
    PdfPageSize.A5: (148 * 72 / 25.4, 210 * 72 / 25.4),
    PdfPageSize.A4: (595.275590551, 841.88976378),
    PdfPageSize.LETTER: (612.0, 792.0),
    PdfPageSize.LEGAL: (8.5 * 72, 14 * 72),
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
class PdfLampSet:
    title: str
    properties: tuple[PdfProperty, ...]


@dataclass(frozen=True)
class PdfBallastInformation:
    title: str
    properties: tuple[PdfProperty, ...]


@dataclass(frozen=True)
class PdfReportData:
    header: tuple[PdfProperty, ...]
    photometric_properties: tuple[PdfProperty, ...]
    lamp_sets: tuple[PdfLampSet, ...]
    ballast_information: tuple[PdfBallastInformation, ...]
    other: str | None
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
        (_("Luminaire"), metadata.luminaire),
        (_("Catalog number"), metadata.catalog_number),
        (_("Manufacturer"), metadata.manufacturer),
        (_("Measurement"), metadata.measurement),
        (_("Date and user"), metadata.date_and_user),
        (_("File"), metadata.filename),
    ))

    calculated_photometry = calc.PhotometricPropertiesCalculator().calculate(luminaire)
    photometric_properties = _properties((
        (_("Luminous flux"), _number_with_unit(calculated_photometry.luminous_flux.value, " lm")),
        (_("Efficacy"), _number_with_unit(calculated_photometry.efficacy.value, " lm/W")),
        (_("Light output ratio"), _percentage(calculated_photometry.lor.value)),
        (_("Downward flux fraction"), _percentage(calculated_photometry.dff.value)),
    ))

    lamp_sets = tuple(
        _extract_lamp_set(lamp, luminaire.photometry.is_absolute)
        for lamp in luminaire.lamps
        if _has_lamp_information(lamp)
    )
    ballast_information = tuple(dict.fromkeys(
        _extract_ballast_information(lamp)
        for lamp in luminaire.lamps
        if _has_ballast_information(lamp)
    ))

    other_properties = tuple(
        value
        for name, value in metadata.additional_properties.items()
        if name.strip().upper() in {"OTHER", "[OTHER]"}
    )
    other = next(
        (
            value
            for value in (metadata.description, *other_properties)
            if value is not None and value != ""
        ),
        None,
    )
    additional_properties = _properties(
        (name.title().replace("_", " ").strip(), value)
        for name, value in metadata.additional_properties.items()
        if name.strip().upper() not in {"OTHER", "[OTHER]"}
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
        lamp_sets=lamp_sets,
        ballast_information=ballast_information,
        other=other,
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
    return _(
        "Exported with {name} version {version}, developed by {developer} "
        "and licensed under the {license} license."
    ).format(
        name=PROJECT.name,
        version=PROJECT.version,
        developer=PROJECT.developer_name,
        license=PROJECT.license,
    )


def get_export_tool_links() -> tuple[tuple[str, str], ...]:
    return tuple(
        (property.name, property.value)
        for property in _properties((
            (_("Website"), PROJECT.urls.homepage),
            (_("Issue tracker"), PROJECT.urls.bug_tracker),
            (_("Support"), PROJECT.urls.support),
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


def _extract_lamp_set(lamp: Lamps, is_absolute: bool) -> PdfLampSet:
    properties = [
        (_("Lamp catalog no."), lamp.catalog_number),
        (_("Color Rendering Index (CRI)"), lamp.cri),
    ]
    if not is_absolute and lamp.lumens_per_lamp:
        properties.append(
            (_("Initial rating per lamp"), f"{lamp.lumens_per_lamp:.0f} lm")
        )
        if lamp.wattage:
            efficacy = round(
                lamp.lumens_per_lamp * (lamp.number_of_lamps or 1) / lamp.wattage
            )
            properties.append((_("Efficacy"), f"{efficacy} lm/W"))
    properties.append((_("Lamp position"), lamp.position))
    if lamp.color:
        properties.append(_format_lamp_color(lamp.color))
    if lamp.wattage:
        properties.append((_("Wattage"), f"{lamp.wattage:.0f} W"))

    return PdfLampSet(
        title=f"{lamp.number_of_lamps or 1} x {lamp.description or _('Lamp')}",
        properties=_properties(properties),
    )


def _extract_ballast_information(lamp: Lamps) -> PdfBallastInformation:
    return PdfBallastInformation(
        title=lamp.ballast_description or _("Ballast"),
        properties=_properties((
            (_("Ballast catalog no."), lamp.ballast_catalog_number),
        )),
    )


def _has_lamp_information(lamp: Lamps) -> bool:
    return any(value is not None and value != "" for value in (
        lamp.number_of_lamps,
        lamp.description,
        lamp.catalog_number,
        lamp.position,
        lamp.lumens_per_lamp,
        lamp.wattage,
        lamp.color,
        lamp.cri,
    ))


def _has_ballast_information(lamp: Lamps) -> bool:
    return bool(lamp.ballast_description or lamp.ballast_catalog_number)


def _format_lamp_color(color: str) -> tuple[str, str]:
    if match := re.fullmatch(r"(\d{4,5})\s*K?", color):
        return _("Color temperature"), f"{int(match.group(1))} K"
    if match := re.fullmatch(r"(\d)(\d{2})", color):
        return _("Color temperature"), f"{int(match.group(2)) * 100} K"
    return _("Color"), color


def _geometry_shape_label(shape: Shape | LuminousOpeningShape) -> str:
    return {
        Shape.RECTANGULAR: _("Rectangular"),
        Shape.ROUND: _("Round"),
        LuminousOpeningShape.RECTANGULAR: _("Rectangular"),
        LuminousOpeningShape.ROUND: _("Round"),
        LuminousOpeningShape.POINT: _("Point"),
        LuminousOpeningShape.SPHERE: _("Sphere"),
        LuminousOpeningShape.HORIZONTAL_CYLINDER_ALONG_WIDTH: _(
            "Horizontal cylinder oriented along luminaire width"
        ),
        LuminousOpeningShape.HORIZONTAL_CYLINDER_ALONG_LENGTH: _(
            "Horizontal cylinder oriented along luminaire length"
        ),
        LuminousOpeningShape.ELLIPSE_ALONG_WIDTH: _(
            "Ellipse oriented along luminaire width"
        ),
        LuminousOpeningShape.ELLIPSE_ALONG_LENGTH: _(
            "Ellipse oriented along luminaire length"
        ),
        LuminousOpeningShape.ELLIPSOID_ALONG_WIDTH: _(
            "Ellipsoid oriented along luminaire width"
        ),
        LuminousOpeningShape.ELLIPSOID_ALONG_LENGTH: _(
            "Ellipsoid oriented along luminaire length"
        ),
    }[shape]


def _extract_geometry(
    luminaire: Luminaire,
    length_units: LengthUnits,
) -> tuple[PdfProperty, ...]:
    properties = []
    if geometry := luminaire.geometry:
        properties.extend((
            (
                _("Luminaire geometry"),
                _format_geometry(
                    _geometry_shape_label(geometry.shape),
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
                _("Luminous opening geometry"),
                _format_geometry(
                    _geometry_shape_label(opening.shape) if opening.shape else None,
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

    options = options or PdfReportOptions.for_luminaire(luminaire)
    metadata_title = options.get_optional_text(options.title) or _("Photometric report")
    cover_title = luminaire.metadata.luminaire or _("Photometric report")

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
    surface.set_metadata(cairo.PDF_METADATA_TITLE, metadata_title)
    surface.set_metadata(
        cairo.PDF_METADATA_CREATOR,
        f"{PROJECT.name} {PROJECT.version} ({PROJECT.urls.homepage})",
    )
    if author := options.get_optional_text(options.author):
        surface.set_metadata(cairo.PDF_METADATA_AUTHOR, author)
    context = cairo.Context(surface)
    paginator = PdfPaginator(
        context,
        options.page_size,
        app_name=luminaire.metadata.luminaire or _("Photometric Viewer"),
        custom_header=(
            options.get_optional_text(options.custom_header)
            or luminaire.metadata.catalog_number
            or ""
        ),
        custom_footer=options.get_optional_text(options.custom_footer) or "",
        show_chrome_on_first_page=False,
    )

    header_attributes = tuple(
        (property.name, property.value)
        for property in report.header
        if property.name not in {_("Luminaire"), _("Catalog number")}
    )
    catalog_number = next(
        (
            property.value
            for property in report.header
            if property.name == _("Catalog number")
        ),
        "",
    )
    header_attributes += tuple(
        (property.name, property.value)
        for property in report.additional_properties
    )
    header_attributes += tuple(
        (property.name, property.value)
        for property in report.geometry
    )
    paginator.draw_cover(
        cover_title,
        catalog_number,
        header_attributes,
        luminaire,
        options.ldc_settings,
        custom_description=options.get_optional_text(options.custom_description) or "",
        other=report.other or "",
    )
    paginator.new_page()

    if report.photometric_properties:
        paginator.draw_text(
            _("Photometric properties"),
            bold=True,
            spacing_after=4,
            keep_with_next=8,
        )
        paginator.draw_property_table(
            _("Photometric properties"),
            tuple(
                (property.name, property.value)
                for property in report.photometric_properties
            )
        )
    if report.lamp_sets or report.ballast_information:
        paginator.draw_text(
            _("Lamps and ballasts"),
            bold=True,
            spacing_after=8,
            keep_with_next=8,
        )
        for lamp_set in report.lamp_sets:
            paginator.draw_property_table(
                lamp_set.title,
                tuple((property.name, property.value) for property in lamp_set.properties),
            )
        for ballast in report.ballast_information:
            paginator.draw_property_table(
                ballast.title,
                tuple(
                    (property.name, property.value)
                    for property in ballast.properties
                )
            )
    if report.direct_ratios:
        paginator.draw_text(
            _("Direct ratios for room indices"),
            bold=True,
            spacing_after=8,
            keep_with_next=8,
        )
        paginator.draw_table(
            (_("Room index"),) + tuple(index for index, _ in report.direct_ratios),
            ((_("Direct ratio"),) + tuple(
                ratio
                for _, ratio in report.direct_ratios
            ),),
            first_column_ratio=3,
        )
    if report.intensity_values:
        paginator.draw_text(
            _("Intensity values"),
            bold=True,
            spacing_after=8,
            keep_with_next=20,
        )
        headers, rows = build_intensity_table(report.intensity_values)
        paginator.draw_table(headers, rows)
        paginator.draw_rule()
    copyright_and_creator = options.get_optional_text(
        options.copyright_and_creator
    )
    if options.include_export_details_page or copyright_and_creator:
        if copyright_and_creator:
            paginator.draw_text(
                copyright_and_creator,
                color=(0.45, 0.45, 0.45),
                spacing_after=12,
            )
        if options.include_export_details_page:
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
