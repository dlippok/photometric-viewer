import logging

from gi.repository import Adw, Gio, Gtk
from gi.repository.Adw import SwitchRow

from photometric_viewer.config.appearance import CLAMP_MAX_WIDTH
from photometric_viewer.formats.pdf import export_photometry
from photometric_viewer.gui.dialogs.file_chooser import ExportFileChooser
from photometric_viewer.gui.pages.base import BasePage
from photometric_viewer.gui.widgets.ldc_export.file_properties import LdcExportFilePropertiesBox
from photometric_viewer.model.luminaire import Luminaire
from photometric_viewer.model.pdf import PdfReportOptions
from photometric_viewer.utils.gi.gio import write_bytes


class PdfExportPage(BasePage):
    def __init__(self, on_exported, transient_for: Gtk.Window, **kwargs):
        super().__init__(_("Export PDF"), **kwargs)
        self.on_exported = on_exported
        self.transient_for = transient_for
        self.luminaire: Luminaire | None = None
        self.options = PdfReportOptions()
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
        clamp.set_child(box)

        self.ldc_properties_box = LdcExportFilePropertiesBox(
            on_properties_changed=self.on_ldc_properties_changed,
            include_file_options=False,
        )
        box.append(self.ldc_properties_box)

        self.copyright_and_creator_row = Adw.EntryRow(
            title=_("Copyright and creator information"),
        )
        self.copyright_and_creator_row.connect(
            "notify::text",
            self.on_copyright_and_creator_changed,
        )
        box.append(self.copyright_and_creator_row)

        self.include_export_details_row = SwitchRow(
            title=_("Include export tool details page"),
            subtitle=_("Add the application name, version, author, license, and links"),
            active=self.options.include_export_details_page,
        )
        self.include_export_details_row.connect(
            "notify::active",
            self.on_include_export_details_changed,
        )
        box.append(self.include_export_details_row)

        self.export_button = Gtk.Button(
            label=_("Export"),
            css_classes=["pill", "suggested-action"],
            halign=Gtk.Align.CENTER,
            margin_top=24,
            margin_bottom=24,
        )
        self.export_button.connect("clicked", self.on_export_clicked)
        box.append(self.export_button)
        self.set_content(clamp)

    def set_photometry(self, luminaire: Luminaire):
        self.luminaire = luminaire
        self.options = PdfReportOptions.for_luminaire(luminaire)
        self.ldc_properties_box.update()
        self.copyright_and_creator_row.set_text(self.options.copyright_and_creator)
        self.include_export_details_row.set_active(self.options.include_export_details_page)

    def set_current_name(self, name: str):
        self.current_name = name

    def on_include_export_details_changed(self, *args):
        self.options.include_export_details_page = self.include_export_details_row.get_active()

    def on_copyright_and_creator_changed(self, *args):
        self.options.copyright_and_creator = self.copyright_and_creator_row.get_text()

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
            write_bytes(file, export_photometry(self.luminaire, self.options))
            self.on_exported(file.get_basename())
        except Exception as error:
            logging.exception("Could not export PDF")
            self.transient_for.show_banner(_("Could not export PDF"), str(error))
