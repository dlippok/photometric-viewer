from dataclasses import dataclass
from typing import BinaryIO

import cairo

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfPageSize
from photometric_viewer.model.units import LengthUnits
from photometric_viewer.utils import calc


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

    additional_properties = _properties(metadata.additional_properties.items())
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
