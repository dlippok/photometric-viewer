import copy
import io
import unittest
from unittest.mock import Mock, patch

import cairo

from photometric_viewer.formats.pdf import (
    MAX_GAMMA_ANGLES,
    PDF_PAGE_SIZES,
    build_intensity_table,
    create_pdf_surface,
    export_photometry,
    extract_report_data,
    get_export_tool_attribution,
    get_export_tool_links,
)
from photometric_viewer.formats.pdf_layout import PdfPaginator, wrap_text
from photometric_viewer.model.pdf import (
    PdfPageSize,
    PdfReportOptions,
    PdfReportSection,
)
from photometric_viewer.model.units import LengthUnits
from photometric_viewer.utils.project import PROJECT
from photometric_viewer.utils.plotters import LightDistributionPlotterSettings
from tests.fixtures.photometry import ABSOLUTE_PHOTOMETRY_LUMINAIRE, MINIMAL_LUMINAIRE


def create_context(width=612, height=792):
    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, width, height)
    return surface, cairo.Context(surface)


class PdfFormatTest(unittest.TestCase):
    def test_page_sizes_are_portrait(self):
        a4_width, a4_height = PDF_PAGE_SIZES[PdfPageSize.A4]
        letter_width, letter_height = PDF_PAGE_SIZES[PdfPageSize.LETTER]

        self.assertAlmostEqual(210 * 72 / 25.4, a4_width)
        self.assertAlmostEqual(297 * 72 / 25.4, a4_height)
        self.assertAlmostEqual(8.5 * 72, letter_width)
        self.assertAlmostEqual(11 * 72, letter_height)
        self.assertLess(a4_width, a4_height)
        self.assertLess(letter_width, letter_height)

    def test_pdf_surface_creates_a_valid_empty_pdf(self):
        output = io.BytesIO()
        surface = create_pdf_surface(output, PdfPageSize.LETTER)
        surface.finish()

        self.assertTrue(output.getvalue().startswith(b"%PDF-"))

    def test_extract_report_data_formats_luminaire_properties(self):
        report = extract_report_data(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        header = {property.name: property.value for property in report.header}
        photometry = {
            property.name: property.value
            for property in report.photometric_properties
        }

        self.assertEqual("Test Luminaire", header["Luminaire"])
        self.assertEqual("LM600", header["Catalog number"])
        self.assertIn("Manufacturer", header)
        self.assertIn("Measurement", header)
        self.assertIn("Date and user", header)
        self.assertIn("File", header)
        self.assertIn("lm", photometry["Luminous flux"])
        self.assertIn("%", photometry["Light output ratio"])
        self.assertEqual(
            (("Additional", "PROPERTY"),),
            tuple((property.name, property.value) for property in report.additional_properties),
        )
        self.assertEqual(
            (
                ("Luminaire geometry", "Rectangular\n0.40 m x 1.20 m x 0.15 m"),
                (
                    "Luminous opening geometry",
                    "Round\n0.30 m x 0.50 m x 0.70(C0) m, 0.80(C90) m, "
                    "0.90(C180) m, 1.00(C270) m",
                ),
            ),
            tuple((property.name, property.value) for property in report.geometry),
        )
        lamp_set = report.lamp_sets[0]
        self.assertEqual("1 x Test lamp", lamp_set.title)
        self.assertEqual(
            (
                ("Lamp catalog no.", "LP1220"),
                ("Color Rendering Index (CRI)", "95"),
                ("Lamp position", "center"),
                ("Color temperature", "6000 K"),
                ("Wattage", "80 W"),
            ),
            tuple((property.name, property.value) for property in lamp_set.properties),
        )
        self.assertEqual(
            (("Ballast catalog no.", "BL2500"),),
            tuple(
                (property.name, property.value)
                for property in report.ballast_information[0].properties
            ),
        )
        self.assertEqual("Test Ballast", report.ballast_information[0].title)
        self.assertEqual(("0", "0", "300"), report.intensity_values[0])

    def test_extract_report_data_formats_additional_property_names_like_the_ui(self):
        luminaire = copy.deepcopy(MINIMAL_LUMINAIRE)
        luminaire.metadata.additional_properties = {
            "  LED_OUTPUT_LEVEL  ": "nominal",
        }

        report = extract_report_data(luminaire)

        self.assertEqual(
            (("Led Output Level", "nominal"),),
            tuple((property.name, property.value) for property in report.additional_properties),
        )

    def test_extract_report_data_separates_other_from_additional_properties(self):
        luminaire = copy.deepcopy(MINIMAL_LUMINAIRE)
        luminaire.metadata.description = None
        luminaire.metadata.additional_properties = {
            "[OTHER]": "Other metadata",
            "EXTRA_FIELD": "Additional value",
        }

        report = extract_report_data(luminaire)

        self.assertEqual("Other metadata", report.other)
        self.assertEqual(
            (("Extra Field", "Additional value"),),
            tuple((property.name, property.value) for property in report.additional_properties),
        )
        options = PdfReportOptions.for_luminaire(luminaire)
        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(luminaire, options)
        self.assertEqual(
            "Other metadata",
            paginator_type.return_value.draw_cover.call_args.kwargs["other"],
        )

    def test_extract_report_data_formats_direct_ratios_as_unscaled_significant_numbers(self):
        luminaire = copy.deepcopy(MINIMAL_LUMINAIRE)
        luminaire.metadata.direct_ratios_for_room_indices = {
            0.6: 0.123456,
            1.25: 1.2345,
        }

        report = extract_report_data(luminaire)

        self.assertEqual(
            (("0.6", "0.123"), ("1.25", "1.23")),
            report.direct_ratios,
        )

    def test_extract_report_data_formats_single_luminous_opening_height(self):
        luminaire = copy.deepcopy(MINIMAL_LUMINAIRE)
        luminaire.luminous_opening_geometry.height_c90 = None

        report = extract_report_data(luminaire)

        self.assertEqual(
            "Round\n0.30 m x 0.50 m x 0.70 m",
            report.geometry[-1].value,
        )

    def test_extract_report_data_omits_luminous_opening_heights_when_all_zero(self):
        luminaire = copy.deepcopy(MINIMAL_LUMINAIRE)
        opening = luminaire.luminous_opening_geometry
        opening.height = 0
        opening.height_c90 = 0
        opening.height_c180 = 0
        opening.height_c270 = 0

        report = extract_report_data(luminaire)

        self.assertEqual(
            "Round\n0.30 m x 0.50 m",
            report.geometry[-1].value,
        )

    def test_extract_report_data_handles_missing_values(self):
        report = extract_report_data(MINIMAL_LUMINAIRE)

        self.assertEqual((), report.photometric_properties)
        self.assertEqual((), report.direct_ratios)
        self.assertEqual((), report.intensity_values)

    def test_build_intensity_table_pivots_gamma_columns_and_c_angle_rows(self):
        headers, rows = build_intensity_table((
            ("90", "45", "150"),
            ("0", "90", "20"),
            ("0", "0", "300"),
        ))

        self.assertEqual(("", "0°", "45°", "90°"), headers)
        self.assertEqual(
            (
                ("C0", "300", "", "20"),
                ("C90", "", "150", ""),
            ),
            rows,
        )

    def test_build_intensity_table_limits_evenly_spaced_gamma_angles(self):
        intensity_values = tuple(
            ("0", str(gamma), str(gamma + 0.6))
            for gamma in range(0, 181, 5)
        )

        headers, rows = build_intensity_table(intensity_values)
        shown_angles = [float(header[:-1]) for header in headers[1:]]

        self.assertEqual(MAX_GAMMA_ANGLES + 1, len(headers))
        self.assertEqual(0, shown_angles[0])
        self.assertEqual(180, shown_angles[-1])
        self.assertEqual(sorted(shown_angles), shown_angles)
        self.assertEqual(
            tuple(str(round(angle + 0.6)) for angle in shown_angles),
            rows[0][1:],
        )

    def test_export_photometry_creates_a_pdf(self):
        output = export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE)

        self.assertTrue(output.startswith(b"%PDF-"))
        self.assertGreater(len(output), 1000)
        self.assertNotIn(b"LDC goes here", output)

    def test_export_uses_luminaire_name_in_page_header(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        self.assertEqual(
            "Test Luminaire",
            paginator_type.call_args.kwargs["app_name"],
        )
        self.assertEqual(
            "LM600",
            paginator_type.call_args.kwargs["custom_header"],
        )

    def test_export_places_copyright_and_creator_before_export_credits(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = set()
        options.copyright_and_creator = "© Example Ltd. | Created by Jane Doe"

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        calls = paginator_type.return_value.draw_text.call_args_list
        self.assertEqual(
            unittest.mock.call(
                "© Example Ltd. | Created by Jane Doe",
                color=(0.45, 0.45, 0.45),
                spacing_after=12,
            ),
            calls[0],
        )
        self.assertEqual(
            unittest.mock.call(
                get_export_tool_attribution(),
                color=(0.45, 0.45, 0.45),
                spacing_after=12,
            ),
            calls[1],
        )

    def test_export_draws_photometric_properties_with_paragraph_and_table_header(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.PHOTOMETRIC_PROPERTIES}
        report = extract_report_data(ABSOLUTE_PHOTOMETRY_LUMINAIRE)

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        paginator.draw_text.assert_any_call(
            "Photometric properties",
            bold=True,
            spacing_after=4,
            keep_with_next=8,
        )
        paginator.draw_property_table.assert_called_once_with(
            "Photometric properties",
            tuple(
                (property.name, property.value)
                for property in report.photometric_properties
            ),
        )
        paginator.draw_key_value_table.assert_not_called()

    def test_export_includes_copyright_even_when_export_details_are_disabled(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = set()
        options.include_export_details_page = False
        options.copyright_and_creator = "Copyright Owner"

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        self.assertEqual(
            [
                unittest.mock.call(
                    "Copyright Owner",
                    color=(0.45, 0.45, 0.45),
                    spacing_after=12,
                ),
            ],
            paginator.draw_text.call_args_list,
        )
        self.assertEqual(1, paginator.new_page.call_count)

    def test_export_does_not_force_page_breaks_before_intensity_or_credits(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.INTENSITY_VALUES}

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        paginator.new_page.assert_called_once_with()
        paginator.draw_table.assert_called_once()
        self.assertIn(
            get_export_tool_attribution(),
            tuple(call.args[0] for call in paginator.draw_text.call_args_list if call.args),
        )

    def test_export_draws_separate_titled_lamp_and_ballast_tables(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.LAMPS_AND_BALLASTS}

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        self.assertIn(
            unittest.mock.call(
                "Lamps and ballasts",
                bold=True,
                spacing_after=8,
                keep_with_next=8,
            ),
            paginator.draw_text.call_args_list,
        )
        self.assertEqual(
            [
                unittest.mock.call(
                    "1 x Test lamp",
                    (
                        ("Lamp catalog no.", "LP1220"),
                        ("Color Rendering Index (CRI)", "95"),
                        ("Lamp position", "center"),
                        ("Color temperature", "6000 K"),
                        ("Wattage", "80 W"),
                    ),
                ),
                unittest.mock.call(
                    "Test Ballast",
                    (("Ballast catalog no.", "BL2500"),),
                ),
            ],
            paginator.draw_property_table.call_args_list,
        )

    def test_export_omits_empty_lamps_and_ballasts_section(self):
        luminaire = copy.deepcopy(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        luminaire.lamps = []
        options = PdfReportOptions.for_luminaire(luminaire)
        options.sections = {PdfReportSection.LAMPS_AND_BALLASTS}
        options.include_export_details_page = False

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(luminaire, options)

        paginator = paginator_type.return_value
        self.assertNotIn(
            "Lamps and ballasts",
            tuple(call.args[0] for call in paginator.draw_text.call_args_list if call.args),
        )
        paginator.draw_property_table.assert_not_called()

    def test_export_omits_ballast_table_without_ballast_information(self):
        luminaire = copy.deepcopy(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        luminaire.lamps[0].ballast_description = None
        luminaire.lamps[0].ballast_catalog_number = None
        options = PdfReportOptions.for_luminaire(luminaire)
        options.sections = {PdfReportSection.LAMPS_AND_BALLASTS}
        options.include_export_details_page = False

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(luminaire, options)

        paginator = paginator_type.return_value
        self.assertEqual(
            ["1 x Test lamp"],
            [call.args[0] for call in paginator.draw_property_table.call_args_list],
        )

    def test_export_displays_ballast_without_lamp_information(self):
        luminaire = copy.deepcopy(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        lamp = luminaire.lamps[0]
        lamp.number_of_lamps = None
        lamp.description = None
        lamp.catalog_number = None
        lamp.position = None
        lamp.lumens_per_lamp = None
        lamp.wattage = None
        lamp.color = None
        lamp.cri = None
        options = PdfReportOptions.for_luminaire(luminaire)
        options.sections = {PdfReportSection.LAMPS_AND_BALLASTS}
        options.include_export_details_page = False

        report = extract_report_data(luminaire)
        self.assertEqual((), report.lamp_sets)
        self.assertEqual(1, len(report.ballast_information))

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(luminaire, options)

        paginator = paginator_type.return_value
        self.assertEqual(
            [
                unittest.mock.call(
                    "Test Ballast",
                    (("Ballast catalog no.", "BL2500"),),
                ),
            ],
            paginator.draw_property_table.call_args_list,
        )

    def test_export_places_selected_additional_properties_on_cover(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.ADDITIONAL_PROPERTIES}

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        attributes = paginator.draw_cover.call_args.args[2]
        self.assertEqual(("Additional", "PROPERTY"), attributes[-1])
        self.assertFalse(any(
            call.args and call.args[0] == "Additional properties"
            for call in paginator.draw_text.call_args_list
        ))

    def test_export_omits_additional_properties_when_section_is_disabled(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = set()

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        attributes = paginator_type.return_value.draw_cover.call_args.args[2]
        self.assertNotIn(("Additional", "PROPERTY"), attributes)
        self.assertNotIn("Luminaire geometry", tuple(name for name, _ in attributes))

    def test_export_places_selected_geometry_on_cover(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.GEOMETRY}

        with (
            patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type,
            patch("photometric_viewer.utils.gi.GSettings.SettingsManager") as settings_manager_type,
        ):
            settings_manager_type.return_value.settings.length_units_from_file = False
            settings_manager_type.return_value.settings.length_units = LengthUnits.METERS
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        paginator = paginator_type.return_value
        attributes = paginator.draw_cover.call_args.args[2]
        self.assertEqual(
            (
                "Luminaire geometry",
                "Rectangular\n0.40 m x 1.20 m x 0.15 m",
            ),
            attributes[-2],
        )
        self.assertEqual(
            (
                "Luminous opening geometry",
                "Round\n0.30 m x 0.50 m x 0.70(C0) m, 0.80(C90) m, "
                "0.90(C180) m, 1.00(C270) m",
            ),
            attributes[-1],
        )
        self.assertFalse(any(
            call.args and call.args[0] == "Geometry"
            for call in paginator.draw_text.call_args_list
        ))

    def test_export_draws_direct_ratios_as_one_row_table(self):
        luminaire = copy.deepcopy(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        luminaire.metadata.direct_ratios_for_room_indices = {
            0.6: 0.123456,
            1.25: 1.2345,
        }
        options = PdfReportOptions.for_luminaire(luminaire)
        options.sections = {PdfReportSection.DIRECT_RATIOS}

        with patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type:
            export_photometry(luminaire, options)

        paginator = paginator_type.return_value
        paginator.draw_table.assert_called_once_with(
            ("Room index", "0.6", "1.25"),
            (("Direct ratio", "0.123", "1.23"),),
            first_column_ratio=3,
        )

    def test_export_uses_selected_length_unit(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        options.sections = {PdfReportSection.GEOMETRY}

        with (
            patch("photometric_viewer.formats.pdf_layout.PdfPaginator") as paginator_type,
            patch("photometric_viewer.utils.gi.GSettings.SettingsManager") as settings_manager_type,
        ):
            settings_manager_type.return_value.settings.length_units_from_file = False
            settings_manager_type.return_value.settings.length_units = LengthUnits.CENTIMETERS
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        attributes = paginator_type.return_value.draw_cover.call_args.args[2]
        self.assertEqual(
            ("Luminaire geometry", "Rectangular\n40.0 cm x 120.0 cm x 15.0 cm"),
            attributes[-2],
        )

    def test_export_photometry_uses_selected_ldc_settings(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)
        settings = LightDistributionPlotterSettings()
        options.ldc_settings = settings

        with patch("photometric_viewer.formats.pdf_layout.LightDistributionPlotter") as plotter:
            export_photometry(ABSOLUTE_PHOTOMETRY_LUMINAIRE, options)

        plotter.assert_called_once_with(settings=settings)
        plotter.return_value.draw.assert_called_once()

    def test_export_tool_attribution_uses_project_metadata(self):
        attribution = get_export_tool_attribution()

        self.assertIn(PROJECT.name, attribution)
        self.assertIn(PROJECT.version, attribution)
        self.assertIn(PROJECT.developer_name, attribution)
        self.assertIn(PROJECT.license, attribution)

    def test_export_tool_links_are_separate_from_attribution(self):
        links = dict(get_export_tool_links())

        self.assertEqual(PROJECT.urls.homepage, links["Website"])
        self.assertEqual(PROJECT.urls.bug_tracker, links["Issue tracker"])
        self.assertEqual(PROJECT.urls.support, links["Support"])

    def test_export_details_page_is_enabled_by_default(self):
        self.assertTrue(PdfReportOptions().include_export_details_page)

    def test_pdf_options_have_independent_ldc_settings(self):
        first = PdfReportOptions()
        second = PdfReportOptions()

        self.assertIsNot(first.ldc_settings, second.ldc_settings)

    def test_wrap_text_preserves_unicode_text(self):
        _, context = create_context()
        text = "München 東京 — photometry"

        lines = wrap_text(context, text, width=60, font_size=10)

        self.assertGreater(len(lines), 1)
        self.assertEqual(text, "".join(line.text for line in lines))

    def test_paginator_wraps_unicode_and_adds_pages_with_repeated_chrome(self):
        output = io.BytesIO()
        surface = create_pdf_surface(output, PdfPageSize.LETTER)
        context = cairo.Context(surface)
        paginator = PdfPaginator(
            context,
            PdfPageSize.LETTER,
            custom_header="測定レポート",
            custom_footer="© Example GmbH",
        )

        paginator.draw_text("東京 München\n" * 250)
        self.assertGreater(paginator.page_number, 1)
        self.assertLessEqual(paginator.y, paginator.content_bottom)

        surface.finish()
        self.assertTrue(output.getvalue().startswith(b"%PDF-"))

    def test_paginator_draws_intensity_table_across_pages(self):
        output = io.BytesIO()
        surface = create_pdf_surface(output, PdfPageSize.A4)
        paginator = PdfPaginator(cairo.Context(surface), PdfPageSize.A4)

        paginator.draw_table(
            ("C angle",) + tuple(f"γ {index}°" for index in range(0, 181, 5)),
            tuple(
                (str(c_angle),) + tuple(str(c_angle + gamma) for gamma in range(0, 181, 5))
                for c_angle in range(0, 360, 10)
            ),
        )

        self.assertGreater(paginator.page_number, 1)
        self.assertLessEqual(paginator.y, paginator.content_bottom)
        surface.finish()
        self.assertTrue(output.getvalue().startswith(b"%PDF-"))

    def test_paginator_fits_capped_gamma_table_on_one_page(self):
        _, context = create_context()
        paginator = PdfPaginator(context, PdfPageSize.A4)
        headers = ("C angle",) + tuple(f"γ {index * 12}°" for index in range(MAX_GAMMA_ANGLES))
        rows = tuple(
            (str(c_angle),) + tuple(str(c_angle + index) for index in range(MAX_GAMMA_ANGLES))
            for c_angle in range(0, 360, 10)
        )

        paginator.draw_text("Intensity values", bold=True, spacing_after=8)
        paginator.draw_table(headers, rows)

        self.assertEqual(1, paginator.page_number)

    def test_paginator_draws_key_value_table_and_paginates_rows(self):
        _, context = create_context()
        paginator = PdfPaginator(context, PdfPageSize.A4)
        height = paginator.draw_key_value_table((
            ("Manufacturer", "Example"),
            ("Catalog number", "LM-123"),
        ))

        self.assertGreater(height, 0)
        self.assertGreater(paginator.y, paginator.content_top)

        paginator.draw_key_value_table(tuple(
            (f"Property {index}", "Value")
            for index in range(100)
        ))

        self.assertGreater(paginator.page_number, 1)
        self.assertLessEqual(paginator.y, paginator.content_bottom)

    def test_paginator_can_start_a_new_page(self):
        _, context = create_context()
        paginator = PdfPaginator(context, PdfPageSize.A4)
        initial_page = paginator.page_number

        paginator.new_page()

        self.assertEqual(initial_page + 1, paginator.page_number)

    def test_paginator_can_omit_chrome_on_cover_page_only(self):
        _, context = create_context()
        paginator = PdfPaginator(
            context,
            PdfPageSize.A4,
            show_chrome_on_first_page=False,
        )
        draw_chrome = Mock(wraps=paginator._draw_page_chrome)
        paginator._draw_page_chrome = draw_chrome

        paginator.new_page()

        self.assertEqual(1, draw_chrome.call_count)
        self.assertEqual(2, paginator.page_number)

    def test_paginator_draws_cover_with_two_column_layout(self):
        _, context = create_context()
        paginator = PdfPaginator(context, PdfPageSize.A4)
        top = paginator.y
        draw_diagram = Mock(wraps=paginator._draw_light_distribution_diagram)
        paginator._draw_light_distribution_diagram = draw_diagram
        draw_text = Mock(wraps=paginator.draw_text)
        paginator.draw_text = draw_text

        paginator.draw_cover(
            "Test Luminaire",
            "LM600",
            (("Manufacturer", "Test"), ("Measurement", "MS123")),
            ABSOLUTE_PHOTOMETRY_LUMINAIRE,
            LightDistributionPlotterSettings(),
            created_by="Example Lighting Ltd.",
            description="Luminaire specification.",
            additional_free_text="Additional details.",
            other="IES description.",
        )

        self.assertEqual(1, paginator.page_number)
        self.assertGreater(paginator.y, top)
        self.assertLessEqual(paginator.y, paginator.content_bottom)
        self.assertGreater(draw_diagram.call_args.args[2], 0)
        draw_diagram.assert_called_once()
        texts = [call.args[0] for call in draw_text.call_args_list]
        self.assertLess(
            texts.index("IES description."),
            texts.index("Created by: Example Lighting Ltd."),
        )
        self.assertLess(
            texts.index("Created by: Example Lighting Ltd."),
            texts.index("Luminaire specification."),
        )


if __name__ == "__main__":
    unittest.main()
