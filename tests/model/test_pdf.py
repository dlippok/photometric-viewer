import unittest

from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import (
    PdfPageSize,
    PdfReportOptions,
)
from tests.fixtures.photometry import (
    ABSOLUTE_PHOTOMETRY_LUMINAIRE,
    MINIMAL_LUMINAIRE,
)


class PdfReportOptionsTest(unittest.TestCase):
    def test_default_page_size_is_a4(self):
        options = PdfReportOptions()

        self.assertEqual(PdfPageSize.A4, options.page_size)

    def test_for_luminaire_sets_title(self):
        options = PdfReportOptions.for_luminaire(ABSOLUTE_PHOTOMETRY_LUMINAIRE)

        self.assertEqual("Test Luminaire", options.title)
        self.assertTrue(options.validate())

    def test_empty_luminaire_title_is_invalid(self):
        luminaire = Luminaire(
            photometry=MINIMAL_LUMINAIRE.photometry,
        )

        options = PdfReportOptions.for_luminaire(luminaire)

        self.assertFalse(options.validate())

    def test_optional_text_is_trimmed_and_empty_values_are_none(self):
        options = PdfReportOptions(
            custom_description="  Example description  ",
            custom_header=" ",
        )

        self.assertEqual(
            "Example description",
            options.get_optional_text(options.custom_description),
        )
        self.assertIsNone(options.get_optional_text(options.custom_header))

if __name__ == "__main__":
    unittest.main()
