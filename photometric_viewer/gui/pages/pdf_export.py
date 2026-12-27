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
        self.text_option_rows: dict[str, EntryRow] = {}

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

        for option_name, title in (
            ("title", _("Title")),
            ("author", _("Author")),
        ):
            row = EntryRow(title=title)
            self.text_option_rows[option_name] = row
            page_setup_group.add(row)
        box.append(page_setup_group)

        ldc_group = PreferencesGroup(title=_("Light distribution curve"))
        self.ldc_properties_box = LdcExportFilePropertiesBox(
            on_properties_changed=self.on_ldc_properties_changed,
            include_file_options=False,
        )
        ldc_group.add(self.ldc_properties_box)
        box.append(ldc_group)

        content_group = PreferencesGroup(title=_("Custom content"))
        for option_name, title in (
            ("custom_description", _("Custom description")),
            ("copyright_and_creator", _("Copyright and creator information")),
            ("custom_header", _("Custom header")),
            ("custom_footer", _("Custom footer")),
        ):
            row = EntryRow(title=title)
            self.text_option_rows[option_name] = row
            content_group.add(row)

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
        for option_name, row in self.text_option_rows.items():
            row.set_text(getattr(self.options, option_name))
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
            self.options.title = self.text_option_rows["title"].get_text()
            self.options.author = self.text_option_rows["author"].get_text()
            self.options.custom_description = self.text_option_rows[
                "custom_description"
            ].get_text()
            self.options.copyright_and_creator = self.text_option_rows[
                "copyright_and_creator"
            ].get_text()
            self.options.custom_header = self.text_option_rows[
                "custom_header"
            ].get_text()
            self.options.custom_footer = self.text_option_rows[
                "custom_footer"
            ].get_text()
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
            self.settings_manager.save()
            write_bytes(file, export_photometry(self.luminaire, self.options))
            self.on_exported(file.get_basename())
        except Exception as error:
            logging.exception("Could not export PDF")
            self.transient_for.show_banner(_("Could not export PDF"), str(error))
