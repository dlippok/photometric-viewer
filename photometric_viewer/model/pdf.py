from dataclasses import dataclass, field
from enum import Enum

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.utils.plotters import LightDistributionPlotterSettings


class PdfPageSize(Enum):
    A5 = "A5"
    A4 = "A4"
    LETTER = "Letter"
    LEGAL = "Legal"


@dataclass
class PdfReportOptions:
    title: str = ""
    author: str = ""
    custom_description: str = ""
    custom_header: str = ""
    custom_footer: str = ""
    copyright_and_creator: str = ""
    page_size: PdfPageSize = PdfPageSize.A4
    include_export_details_page: bool = True
    ldc_settings: LightDistributionPlotterSettings = field(
        default_factory=LightDistributionPlotterSettings
    )

    @classmethod
    def for_luminaire(cls, luminaire: Luminaire):
        return cls(title=(luminaire.metadata.luminaire or "").strip())

    def validate(self) -> bool:
        return bool(self.title.strip())

    def get_optional_text(self, value: str) -> str | None:
        value = value.strip()
        return value or None
