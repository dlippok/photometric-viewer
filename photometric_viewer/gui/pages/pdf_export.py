import logging

from gi.repository import Adw, Gio, Gtk
from gi.repository.Adw import ComboRow, EntryRow, PreferencesGroup, SwitchRow

from photometric_viewer.config.appearance import CLAMP_MAX_WIDTH
from photometric_viewer.formats.pdf import export_photometry
from photometric_viewer.gui.dialogs.file_chooser import ExportFileChooser
from photometric_viewer.gui.pages.base import BasePage
from photometric_viewer.gui.widgets.ldc_export.file_properties import LdcExportFilePropertiesBox
from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfPageSize, PdfReportOptions
from photometric_viewer.utils.gi.GSettings import SettingsManager
from photometric_viewer.utils.gi.gio import write_bytes


class PdfExportPage(BasePage):
    def __init__(self, on_exported, transient_for: Gtk.Window, **kwargs):
        super().__init__(_("Export PDF"), **kwargs)
        self.on_exported = on_exported
        self.transient_for = transient_for
        self.luminaire: Luminaire | None = None
        self.options = PdfReportOptions()
        self.settings_manager = SettingsManager()
        self.current_name = "photometry.pdf"

        box = Gtk.Box(
            orientation=Gtk.Orientation.VERTICAL,
            spacing=16,
            margin_top=16,
            margin_bottom=16,
            margin_start=16,
            margin_end=16,
        )
        clamp = Adw.Clamp(maximum_size=CLAMP_MAX_WIDTH)

        page_setup_group = PreferencesGroup(title=_("Page setup and metadata"))
        self.page_size_row = ComboRow(
            title=_("Page size"),
            model=Gtk.StringList.new([page_size.value for page_size in PdfPageSize]),
        )
        page_setup_group.add(self.page_size_row)

        self.title_row = EntryRow(title=_("Title"))
        page_setup_group.add(self.title_row)
        self.author_row = EntryRow(title=_("Author"))
        page_setup_group.add(self.author_row)
        box.append(page_setup_group)

        ldc_group = PreferencesGroup(title=_("Light distribution curve"))
        self.ldc_properties_box = LdcExportFilePropertiesBox(
            on_properties_changed=self.on_ldc_properties_changed,
            include_file_options=False,
        )
        ldc_group.add(self.ldc_properties_box)
        box.append(ldc_group)

        content_group = PreferencesGroup(title=_("Custom content"))
        self.custom_description_row = EntryRow(title=_("Custom description"))
        content_group.add(self.custom_description_row)
        self.copyright_and_creator_row = EntryRow(
            title=_("Copyright and creator information")
        )
        content_group.add(self.copyright_and_creator_row)
        self.custom_header_row = EntryRow(title=_("Custom header"))
        content_group.add(self.custom_header_row)
        self.custom_footer_row = EntryRow(title=_("Custom footer"))
        content_group.add(self.custom_footer_row)

        self.include_export_details_row = SwitchRow(
            title=_("Include export tool details page"),
            subtitle=_("Add the application name, version, author, license, and links"),
            active=self.options.include_export_details_page,
        )
        content_group.add(self.include_export_details_row)
        box.append(content_group)

        clamp.set_child(box)
        scrolled_window = Gtk.ScrolledWindow()
        scrolled_window.set_child(clamp)
        scrolled_window.set_vexpand(True)
        scrolled_window.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)

        content = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
        content.append(scrolled_window)
        self.export_button = Gtk.Button(
            label=_("Export"),
            css_classes=["pill", "suggested-action"],
            halign=Gtk.Align.CENTER,
            margin_top=24,
            margin_bottom=24,
        )
        self.export_button.connect("clicked", self.on_export_clicked)
        content.append(self.export_button)
        self.set_content(content)

    def set_photometry(self, luminaire: Luminaire):
        self.luminaire = luminaire
        self.options = PdfReportOptions.for_luminaire(luminaire)
        self.ldc_properties_box.update()
        self.options.author = self.settings_manager.settings.pdf_author
        self.options.custom_description = (
            self.settings_manager.settings.pdf_custom_description
        )
        self.options.copyright_and_creator = (
            self.settings_manager.settings.pdf_copyright_and_creator
        )
        self.options.custom_header = self.settings_manager.settings.pdf_custom_header
        self.options.custom_footer = self.settings_manager.settings.pdf_custom_footer
        self.options.page_size = PdfPageSize(
            self.settings_manager.settings.pdf_page_size
        )
        self.options.include_export_details_page = (
            self.settings_manager.settings.pdf_include_export_details_page
        )
        self.title_row.set_text(self.options.title)
        self.author_row.set_text(self.options.author)
        self.custom_description_row.set_text(self.options.custom_description)
        self.copyright_and_creator_row.set_text(self.options.copyright_and_creator)
        self.custom_header_row.set_text(self.options.custom_header)
        self.custom_footer_row.set_text(self.options.custom_footer)
        self.page_size_row.set_selected(tuple(PdfPageSize).index(self.options.page_size))
        self.include_export_details_row.set_active(self.options.include_export_details_page)

    def set_current_name(self, name: str):
        self.current_name = name

    def on_ldc_properties_changed(self, properties):
        self.options.ldc_settings = properties.plotter_settings

    def on_export_clicked(self, *args):
        if not self.luminaire:
            return

        self.file_chooser = ExportFileChooser.for_pdf(transient_for=self.transient_for)
        self.file_chooser.set_current_name(self.current_name)
        self.file_chooser.connect("response", self.on_export_response)
        self.file_chooser.show()

    def on_export_response(self, dialog, response):
        if response != Gtk.ResponseType.ACCEPT:
            return
        if not self.luminaire:
            return

        try:
            file: Gio.File = dialog.get_file()
            self.options.title = self.title_row.get_text()
            self.options.author = self.author_row.get_text()
            self.options.custom_description = self.custom_description_row.get_text()
            self.options.copyright_and_creator = (
                self.copyright_and_creator_row.get_text()
            )
            self.options.custom_header = self.custom_header_row.get_text()
            self.options.custom_footer = self.custom_footer_row.get_text()
            self.options.page_size = tuple(PdfPageSize)[
                self.page_size_row.get_selected()
            ]
            self.options.include_export_details_page = (
                self.include_export_details_row.get_active()
            )

            self.settings_manager.settings.pdf_author = self.options.author
            self.settings_manager.settings.pdf_custom_description = (
                self.options.custom_description
            )
            self.settings_manager.settings.pdf_copyright_and_creator = (
                self.options.copyright_and_creator
            )
            self.settings_manager.settings.pdf_custom_header = (
                self.options.custom_header
            )
            self.settings_manager.settings.pdf_custom_footer = (
                self.options.custom_footer
            )
            self.settings_manager.settings.pdf_page_size = self.options.page_size.value
            self.settings_manager.settings.pdf_include_export_details_page = (
                self.options.include_export_details_page
            )
            self.settings_manager.save()
            write_bytes(file, export_photometry(self.luminaire, self.options))
            self.on_exported(file.get_basename())
        except Exception as error:
            logging.exception("Could not export PDF")
            self.transient_for.show_banner(_("Could not export PDF"), str(error))
