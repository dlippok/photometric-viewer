import unittest

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import (
    PdfPageSize,
    PdfReportOptions,
    PdfReportSection,
    available_sections,
)
from tests.fixtures.photometry import (
    ABSOLUTE_PHOTOMETRY_LUMINAIRE,
    MINIMAL_LUMINAIRE,
)


class PdfReportOptionsTest(unittest.TestCase):
    def test_default_page_size_is_a4(self):
        options = PdfReportOptions()

        self.assertEqual(PdfPageSize.A4, options.page_size)

    def test_defaults_include_all_sections(self):
        options = PdfReportOptions()

        self.assertEqual(set(PdfReportSection), options.sections)

    def test_for_luminaire_sets_title_and_available_sections(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)

        self.assertEqual("Test Luminaire", options.title)
        self.assertTrue(options.validate())
        self.assertIn(PdfReportSection.PHOTOMETRIC_PROPERTIES, options.sections)
        self.assertIn(PdfReportSection.LAMPS_AND_BALLASTS, options.sections)
        self.assertIn(PdfReportSection.ADDITIONAL_PROPERTIES, options.sections)
        self.assertIn(PdfReportSection.GEOMETRY, options.sections)
        self.assertIn(PdfReportSection.INTENSITY_VALUES, options.sections)
        self.assertIn(PdfReportSection.LIGHT_DISTRIBUTION_DIAGRAM, options.sections)

    def test_empty_luminaire_title_is_invalid(self):
        luminaire = Luminaire(
            photometry=MINIMAL_LUMINAIRE.photometry,
        )

        options = PdfReportOptions.for_luminaire(luminaire)

        self.assertFalse(options.validate())

    def test_optional_text_is_trimmed_and_empty_values_are_none(self):
        options = PdfReportOptions(
            created_by="  Example GmbH  ",
            custom_header=" ",
        )

        self.assertEqual("Example GmbH", options.get_optional_text(options.created_by))
        self.assertIsNone(options.get_optional_text(options.custom_header))

    def test_available_sections_omit_missing_data(self):
        luminaire = Luminaire(
            photometry=MINIMAL_LUMINAIRE.photometry,
        )

        sections = available_sections(luminaire)

        self.assertEqual({PdfReportSection.HEADER}, sections)


if __name__ == "__main__":
    unittest.main()
