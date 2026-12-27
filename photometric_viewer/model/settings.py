from dataclasses import dataclass
from enum import Enum

from photometric_viewer.model.units import LengthUnits

class DiagramStyle(Enum):
    SIMPLE = 1
    DETAILED = 2


class SnapValueAnglesTo(Enum):
    MAX_VALUE = 1
    ROUND_NUMBER = 2


class DisplayHalfSpaces(Enum):
    BOTH = 1
    ONLY_RELEVANT = 2


@dataclass
class Settings:
    length_units_from_file: bool = False
    length_units: LengthUnits | None = LengthUnits.METERS
    electricity_price_per_kwh: float = 0.25
    diagram_style: DiagramStyle = DiagramStyle.SIMPLE
    snap_value_angles_to: SnapValueAnglesTo = SnapValueAnglesTo.MAX_VALUE
    display_half_spaces: DisplayHalfSpaces = DisplayHalfSpaces.ONLY_RELEVANT
    diagram_theme: str | None = None
    autosave: bool = False
    editor_word_warp: bool = True
    editor_grid: bool = False
    editor_highlight_current_line: bool = True
    editor_show_line_numbers: bool = True
    pdf_author: str = ""
    pdf_custom_description: str = ""
    pdf_copyright_and_creator: str = ""
    pdf_custom_header: str = ""
    pdf_custom_footer: str = ""
    pdf_page_size: str = "A4"
    pdf_include_export_details_page: bool = True
