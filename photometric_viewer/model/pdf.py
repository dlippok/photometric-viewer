from dataclasses import dataclass, field
from enum import Enum
from typing import Set

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.utils.plotters import LightDistributionPlotterSettings


class PdfPageSize(Enum):
    A4 = "A4"
    LETTER = "Letter"


class PdfReportSection(Enum):
    HEADER = "header"
    PHOTOMETRIC_PROPERTIES = "photometric_properties"
    LAMPS_AND_BALLASTS = "lamps_and_ballasts"
    ADDITIONAL_PROPERTIES = "additional_properties"
    GEOMETRY = "geometry"
    DIRECT_RATIOS = "direct_ratios"
    INTENSITY_VALUES = "intensity_values"
    LIGHT_DISTRIBUTION_DIAGRAM = "light_distribution_diagram"
    ADDITIONAL_FREE_TEXT = "additional_free_text"


@dataclass
class PdfReportOptions:
    title: str = ""
    author: str = ""
    description: str = ""
    created_by: str = ""
    custom_header: str = ""
    custom_footer: str = ""
    additional_free_text: str = ""
    copyright_and_creator: str = ""
    page_size: PdfPageSize = PdfPageSize.A4
    include_export_details_page: bool = True
    ldc_settings: LightDistributionPlotterSettings = field(
        default_factory=LightDistributionPlotterSettings
    )
    sections: Set[PdfReportSection] = field(
        default_factory=lambda: set(PdfReportSection)
    )

    @classmethod
    def for_luminaire(cls, luminaire: Luminaire):
        return cls(
            title=(luminaire.metadata.luminaire or "").strip(),
            sections=available_sections(luminaire),
        )

    def validate(self) -> bool:
        return bool(self.title.strip())

    def get_optional_text(self, value: str) -> str | None:
        value = value.strip()
        return value or None


def available_sections(luminaire: Luminaire) -> Set[PdfReportSection]:
    sections = {PdfReportSection.HEADER}

    photometry = luminaire.photometry
    if any((
        photometry.luminous_flux.value is not None,
        photometry.efficacy.value is not None,
        photometry.lor.value is not None,
        photometry.dff.value is not None,
    )):
        sections.add(PdfReportSection.PHOTOMETRIC_PROPERTIES)

    if luminaire.lamps:
        sections.add(PdfReportSection.LAMPS_AND_BALLASTS)

    if luminaire.metadata.additional_properties:
        sections.add(PdfReportSection.ADDITIONAL_PROPERTIES)

    if luminaire.geometry or luminaire.luminous_opening_geometry:
        sections.add(PdfReportSection.GEOMETRY)

    if luminaire.metadata.direct_ratios_for_room_indices:
        sections.add(PdfReportSection.DIRECT_RATIOS)

    if luminaire.intensity_values:
        sections.add(PdfReportSection.INTENSITY_VALUES)
        sections.add(PdfReportSection.LIGHT_DISTRIBUTION_DIAGRAM)

    return sections
