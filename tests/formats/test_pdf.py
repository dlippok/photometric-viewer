import io
import unittest

from photometric_viewer.formats.pdf import (
    PDF_PAGE_SIZES,
    create_pdf_surface,
    extract_report_data,
)
from photometric_viewer.model.pdf import PdfPageSize
from tests.fixtures.photometry import ABSOLUTE_PHOTOMETRY_LUMINAIRE, MINIMAL_LUMINAIRE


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
        self.assertIn("lm", photometry["Luminous flux"])
        self.assertIn("%", photometry["Light output ratio"])
        self.assertEqual("0.4 m", next(
            property.value
            for property in report.geometry
            if property.name == "Luminaire width"
        ))
        self.assertEqual(("0", "0", "300"), report.intensity_values[0])

    def test_extract_report_data_handles_missing_values(self):
        report = extract_report_data(MINIMAL_LUMINAIRE)

        self.assertEqual((), report.photometric_properties)
        self.assertEqual((), report.direct_ratios)
        self.assertEqual((), report.intensity_values)


if __name__ == "__main__":
    unittest.main()
