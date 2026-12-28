import unittest
from unittest.mock import Mock

from photometric_viewer.utils.gi.GSettings import SettingsManager


class SettingsManagerTest(unittest.TestCase):
    def setUp(self):
        self.manager = SettingsManager()
        self.original_gsettings = self.manager._gsettings
        self.original_settings = self.manager.settings
        self.original_callbacks = self.manager._callbacks
        self.gsettings = Mock()
        self.manager._gsettings = self.gsettings
        self.manager._callbacks = []
        self.addCleanup(self.restore_manager)

    def restore_manager(self):
        self.manager._gsettings = self.original_gsettings
        self.manager.settings = self.original_settings
        self.manager._callbacks = self.original_callbacks

    def test_pdf_export_text_settings_are_loaded_and_saved(self):
        expected = {
            "pdf-author": "Jane Doe",
            "pdf-custom-description": "Report description",
            "pdf-copyright-and-creator": "Copyright holder",
            "pdf-custom-header": "Header",
            "pdf-custom-footer": "Footer",
            "pdf-page-size": "Legal",
        }
        self.gsettings.get_boolean.side_effect = (
            lambda key: key == "pdf-include-export-details-page"
        )
        self.gsettings.get_double.return_value = 0.25
        self.gsettings.get_enum.return_value = 1
        self.gsettings.get_string.side_effect = (
            lambda key: expected.get(key, "Adwaita")
        )

        self.manager.load()

        self.assertEqual("Jane Doe", self.manager.settings.pdf_author)
        self.assertEqual(
            "Report description",
            self.manager.settings.pdf_custom_description,
        )
        self.assertEqual(
            "Copyright holder",
            self.manager.settings.pdf_copyright_and_creator,
        )
        self.assertEqual("Header", self.manager.settings.pdf_custom_header)
        self.assertEqual("Footer", self.manager.settings.pdf_custom_footer)
        self.assertEqual("Legal", self.manager.settings.pdf_page_size)
        self.assertTrue(
            self.manager.settings.pdf_include_export_details_page
        )

        self.manager.save()

        for key, value in expected.items():
            self.gsettings.set_string.assert_any_call(key, value)
        self.gsettings.set_boolean.assert_any_call(
            "pdf-include-export-details-page",
            True,
        )


if __name__ == "__main__":
    unittest.main()
