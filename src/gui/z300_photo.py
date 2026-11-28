#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Z300 Foto-Scanner - simple photo scanning app for the Plustek ePhoto Z300.

Talks to the scanner through the `z300-scan` command line tool (--progress mode),
saves every scanned photo as JPG/PNG into a folder and shows them in a gallery.
"""
import os
import shutil
import signal
import sys
import tempfile
import time

from PyQt5.QtCore import (QProcess, QSettings, QSize, Qt, QTimer, QUrl, QStandardPaths)
from PyQt5.QtGui import QDesktopServices, QIcon, QImage, QPixmap, QTransform
from PyQt5.QtWidgets import (
    QAbstractItemView, QApplication, QCheckBox, QComboBox, QFileDialog, QFormLayout,
    QGroupBox, QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QProgressBar, QPushButton, QSizePolicy, QSlider, QToolButton, QVBoxLayout,
    QWidget)

APP_NAME = "Z300 Foto-Scanner"
VERSION = "1.1.0"
VID, PID = "07b3", "143d"
THUMB = 220


def find_scan_tool():
    env = os.environ.get("Z300_SCAN_BIN")
    if env:
        return env
    here = os.path.dirname(os.path.abspath(__file__))
    dev = os.path.join(here, "..", "driver", "z300-scan")
    if os.path.exists(dev):
        return os.path.abspath(dev)
    return shutil.which("z300-scan") or "z300-scan"


def scanner_connected():
    """Check sysfs for the scanner (no USB access needed, works while another program uses it)."""
    base = "/sys/bus/usb/devices"
    try:
        for d in os.listdir(base):
            try:
                with open(os.path.join(base, d, "idVendor")) as f:
                    if f.read().strip() != VID:
                        continue
                with open(os.path.join(base, d, "idProduct")) as f:
                    if f.read().strip() == PID:
                        return True
            except OSError:
                continue
    except OSError:
        return None   # no sysfs (unknown)
    return False


def default_folder():
    pics = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) or os.path.expanduser("~")
    return os.path.join(pics, "Scans")


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(QIcon.fromTheme("z300-photo", QIcon.fromTheme("scanner")))
        self.settings = QSettings("z300", "z300-photo")
        self.proc = None
        self.continuous = False
        self.stopping = False
        self.tmpdir = tempfile.mkdtemp(prefix="z300-photo-")
        self.scan_count = 0
        self._build_ui()
        self._load_settings()
        self.timer = QTimer(self, interval=2000, timeout=self._update_device_state)
        self.timer.start()
        self._update_device_state()
        self._set_idle("Bereit. Klicke auf „Foto scannen“ und stecke dann das Foto oben in den Scanner.")
        self.resize(1000, 720)

    # ---------------- UI ----------------
    def _build_ui(self):
        central = QWidget()
        root = QVBoxLayout(central)

        # header: device status
        top = QHBoxLayout()
        self.dev_label = QLabel()
        self.dev_label.setTextFormat(Qt.RichText)
        top.addWidget(self.dev_label)
        top.addStretch(1)
        self.open_folder_btn = QPushButton(QIcon.fromTheme("folder-open"), "Ordner öffnen")
        self.open_folder_btn.clicked.connect(self._open_folder)
        top.addWidget(self.open_folder_btn)
        root.addLayout(top)

        body = QHBoxLayout()
        root.addLayout(body, 1)

        # left: actions + settings
        left = QVBoxLayout()
        body.addLayout(left, 0)

        self.scan_btn = QPushButton(QIcon.fromTheme("scanner"), "  Foto scannen")
        self.scan_btn.setMinimumHeight(56)
        self.scan_btn.setStyleSheet("font-size: 16px; font-weight: bold;")
        self.scan_btn.clicked.connect(lambda: self._start(False))
        left.addWidget(self.scan_btn)

        self.multi_btn = QPushButton(QIcon.fromTheme("view-list-icons"), "  Mehrere Fotos nacheinander")
        self.multi_btn.setMinimumHeight(44)
        self.multi_btn.clicked.connect(lambda: self._start(True))
        left.addWidget(self.multi_btn)

        self.stop_btn = QPushButton(QIcon.fromTheme("process-stop"), "  Stopp")
        self.stop_btn.setMinimumHeight(44)
        self.stop_btn.clicked.connect(self._stop)
        left.addWidget(self.stop_btn)

        box = QGroupBox("Einstellungen")
        form = QFormLayout(box)
        self.res = QComboBox()
        self.res.addItem("300 dpi – normale Fotos", 300)
        self.res.addItem("600 dpi – hohe Qualität / Vergrößern", 600)
        form.addRow("Auflösung:", self.res)
        self.mode = QComboBox()
        self.mode.addItem("Farbe", False)
        self.mode.addItem("Schwarz-Weiß (Graustufen)", True)
        form.addRow("Farbe:", self.mode)
        self.fmt = QComboBox()
        self.fmt.addItem("JPG (kleine Dateien)", "jpg")
        self.fmt.addItem("PNG (verlustfrei, groß)", "png")
        self.fmt.addItem("TIFF (Archiv)", "tif")
        self.fmt.currentIndexChanged.connect(self._fmt_changed)
        form.addRow("Dateiformat:", self.fmt)
        self.quality = QSlider(Qt.Horizontal)
        self.quality.setRange(60, 100)
        self.quality_label = QLabel()
        self.quality.valueChanged.connect(lambda v: self.quality_label.setText(f"{v} %"))
        qrow = QHBoxLayout()
        qrow.addWidget(self.quality, 1)
        qrow.addWidget(self.quality_label)
        form.addRow("JPG-Qualität:", qrow)
        self.crop = QCheckBox("Automatisch zuschneiden (Ränder entfernen)")
        form.addRow(self.crop)
        frow = QHBoxLayout()
        self.folder = QLineEdit()
        browse = QToolButton(text="…")
        browse.clicked.connect(self._choose_folder)
        frow.addWidget(self.folder, 1)
        frow.addWidget(browse)
        form.addRow("Speichern in:", frow)
        self.prefix = QLineEdit()
        self.prefix.setPlaceholderText("Foto")
        form.addRow("Dateiname:", self.prefix)
        left.addWidget(box)

        hint = QLabel("Tipp: Foto mit der Bildseite nach vorne oben einstecken. "
                      "Der Scanner zieht es nach ca. 1 Sekunde ein.")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: gray;")
        left.addWidget(hint)
        left.addStretch(1)

        # right: gallery
        right = QVBoxLayout()
        body.addLayout(right, 1)
        right.addWidget(QLabel("<b>Gescannte Fotos</b> (Doppelklick = öffnen)"))
        self.gallery = QListWidget()
        self.gallery.setViewMode(QListWidget.IconMode)
        self.gallery.setIconSize(QSize(THUMB, THUMB))
        self.gallery.setResizeMode(QListWidget.Adjust)
        self.gallery.setMovement(QListWidget.Static)
        self.gallery.setSpacing(8)
        self.gallery.setWordWrap(True)
        self.gallery.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.gallery.itemDoubleClicked.connect(self._open_item)
        right.addWidget(self.gallery, 1)
        tools = QHBoxLayout()
        for icon, text, fn in (("object-rotate-left", "Links drehen", lambda: self._rotate(-90)),
                               ("object-rotate-right", "Rechts drehen", lambda: self._rotate(90)),
                               ("document-open", "Öffnen", self._open_selected),
                               ("edit-delete", "Löschen", self._delete)):
            b = QPushButton(QIcon.fromTheme(icon), text)
            b.clicked.connect(fn)
            tools.addWidget(b)
        tools.addStretch(1)
        right.addLayout(tools)

        # bottom: status
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setStyleSheet("font-size: 14px; padding: 6px;")
        root.addWidget(self.status)
        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setMaximumHeight(10)
        root.addWidget(self.progress)

        self.setCentralWidget(central)

    def _load_settings(self):
        s = self.settings
        self.res.setCurrentIndex(max(0, self.res.findData(int(s.value("dpi", 300)))))
        self.mode.setCurrentIndex(1 if s.value("gray", "false") == "true" else 0)
        self.fmt.setCurrentIndex(max(0, self.fmt.findData(s.value("format", "jpg"))))
        self.quality.setValue(int(s.value("quality", 92)))
        self.crop.setChecked(s.value("autocrop", "true") == "true")
        self.folder.setText(s.value("folder", default_folder()))
        self.prefix.setText(s.value("prefix", "Foto"))
        self._fmt_changed()

    def _save_settings(self):
        s = self.settings
        s.setValue("dpi", self.res.currentData())
        s.setValue("gray", "true" if self.mode.currentData() else "false")
        s.setValue("format", self.fmt.currentData())
        s.setValue("quality", self.quality.value())
        s.setValue("autocrop", "true" if self.crop.isChecked() else "false")
        s.setValue("folder", self.folder.text())
        s.setValue("prefix", self.prefix.text())

    def _fmt_changed(self):
        self.quality.setEnabled(self.fmt.currentData() == "jpg")

    def _choose_folder(self):
        d = QFileDialog.getExistingDirectory(self, "Ordner für die Scans wählen", self.folder.text())
        if d:
            self.folder.setText(d)

    def _open_folder(self):
        os.makedirs(self.folder.text(), exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(self.folder.text()))

    def _update_device_state(self):
        c = scanner_connected()
        if c is None:
            self.dev_label.setText("Scanner: <i>Status unbekannt</i>")
        elif c:
            self.dev_label.setText("<span style='color:#2a2'>●</span> <b>Plustek ePhoto Z300 verbunden</b>")
        else:
            self.dev_label.setText("<span style='color:#c22'>●</span> <b>Scanner nicht gefunden</b> – "
                                   "bitte per USB anschließen")
        if not self.proc:
            self.scan_btn.setEnabled(c is not False)
            self.multi_btn.setEnabled(c is not False)

    # ---------------- scanning ----------------
    def _set_busy(self, text):
        self.status.setText(text)
        self.scan_btn.setEnabled(False)
        self.multi_btn.setEnabled(False)
        self.stop_btn.setEnabled(True)
        for w in (self.res, self.mode, self.crop):
            w.setEnabled(False)
        self._shot()

    def _set_idle(self, text):
        self.status.setText(text)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        self.stop_btn.setEnabled(False)
        for w in (self.res, self.mode, self.crop):
            w.setEnabled(True)
        self._update_device_state()
        self._shot()

    def _start(self, continuous):
        if self.proc:
            return
        folder = self.folder.text().strip() or default_folder()
        try:
            os.makedirs(folder, exist_ok=True)
        except OSError as e:
            QMessageBox.warning(self, APP_NAME, f"Der Ordner kann nicht angelegt werden:\n{folder}\n\n{e}")
            return
        self._save_settings()
        self.continuous = continuous
        self.stopping = False
        args = ["--progress", "-r", str(self.res.currentData()),
                "-t", "-1" if continuous else "90",
                "-c", "0" if continuous else "1",
                "-o", os.path.join(self.tmpdir, "scan.pnm")]
        if self.mode.currentData():
            args.append("-g")
        if not self.crop.isChecked():
            args.append("-n")
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.SeparateChannels)
        self.proc.readyReadStandardOutput.connect(self._on_output)
        self.proc.finished.connect(self._on_finished)
        self.proc.errorOccurred.connect(self._on_proc_error)
        self.stderr_buf = ""
        self.proc.readyReadStandardError.connect(self._on_stderr)
        self.progress.setRange(0, 0)
        self._set_busy("Verbinde mit dem Scanner …")
        self.proc.start(find_scan_tool(), args)

    def _stop(self):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            self.stopping = True
            self.status.setText("Wird beendet …")
            os.kill(int(self.proc.processId()), signal.SIGINT)

    def _on_stderr(self):
        self.stderr_buf += bytes(self.proc.readAllStandardError()).decode(errors="replace")

    def _on_output(self):
        while self.proc and self.proc.canReadLine():
            line = bytes(self.proc.readLine()).decode(errors="replace").strip()
            self._handle(line)

    def _handle(self, line):
        dpi = self.res.currentData()
        if line == "READY":
            self.status.setText("Scanner bereit.")
        elif line == "WAITING":
            self.progress.setRange(0, 0)
            if self.continuous:
                self._set_busy(f"<b>Bitte Foto Nr. {self._session_n + 1} oben einstecken</b> "
                               f"– oder auf „Stopp“ klicken, wenn du fertig bist.")
            else:
                self._set_busy("<b>Bitte jetzt das Foto oben in den Scanner stecken.</b>")
        elif line.startswith("SCANNING"):
            lines = int(line.split()[1]) if len(line.split()) > 1 else 0
            cm = lines / dpi * 2.54
            self.progress.setRange(0, 0)
            self._set_busy(f"Scanne … {cm:.1f} cm eingelesen" if lines else "Foto wird eingezogen …")
        elif line == "EJECTING":
            self._set_busy("Foto wird ausgegeben und gespeichert …")
        elif line.startswith("SAVED "):
            rest = line[6:]
            path = rest.rsplit(" ", 2)[0]
            self._store(path)
        elif line == "NOPAPER":
            self.status.setText("Kein Foto eingelegt.")
        elif line.startswith("ERROR"):
            self.stderr_buf += line[6:] + "\n"

    def _next_name(self, ext):
        folder = self.folder.text().strip() or default_folder()
        prefix = (self.prefix.text().strip() or "Foto").replace("/", "_")
        stamp = time.strftime("%Y-%m-%d_%H-%M-%S")
        base = os.path.join(folder, f"{prefix}_{stamp}")
        path = f"{base}.{ext}"
        i = 2
        while os.path.exists(path):
            path = f"{base}_{i}.{ext}"
            i += 1
        return path

    def _store(self, pnm):
        img = QImage(pnm)
        try:
            os.remove(pnm)
        except OSError:
            pass
        if img.isNull():
            self.status.setText("Fehler: das gescannte Bild konnte nicht gelesen werden.")
            return
        dpi = self.res.currentData()
        dpm = int(round(dpi / 0.0254))
        img.setDotsPerMeterX(dpm)
        img.setDotsPerMeterY(dpm)
        ext = self.fmt.currentData()
        path = self._next_name(ext)
        q = self.quality.value() if ext == "jpg" else -1
        if not img.save(path, None, q):
            QMessageBox.warning(self, APP_NAME, f"Speichern fehlgeschlagen:\n{path}")
            return
        self.scan_count += 1
        self._session_n += 1
        self._add_thumb(path, img)
        self.status.setText(f"Gespeichert: {os.path.basename(path)}")

    def _add_thumb(self, path, img=None):
        if img is None:
            img = QImage(path)
        thumb = QPixmap.fromImage(img.scaled(THUMB, THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        it = QListWidgetItem(QIcon(thumb), os.path.basename(path))
        it.setData(Qt.UserRole, path)
        it.setToolTip(path)
        self.gallery.insertItem(0, it)
        self.gallery.setCurrentItem(it)

    def _on_proc_error(self, err):
        if err == QProcess.FailedToStart:
            self.proc = None
            self._set_idle("")
            QMessageBox.critical(self, APP_NAME, "Das Scan-Programm „z300-scan“ wurde nicht gefunden.\n"
                                 "Ist das Paket z300-sane installiert?")

    def _on_finished(self, code, status):
        proc, self.proc = self.proc, None
        if proc is None:
            return
        err = self.stderr_buf.strip()
        if self.stopping or code == 0:
            n = self._session_n
            msg = "Fertig." if not self.continuous else f"Fertig – {n} Foto(s) gescannt."
            if self.status.text() == "Kein Foto eingelegt.":
                msg = "Kein Foto eingelegt – zum Scannen nochmal auf „Foto scannen“ klicken."
            self._set_idle(msg)
        else:
            self._set_idle("Fehler beim Scannen.")
            hint = ""
            if "not found" in err or "not accessible" in err:
                hint = ("\n\nIst der Scanner eingeschaltet und angeschlossen? Falls ein anderes "
                        "Scan-Programm (z.B. Skanlite) offen ist, bitte schließen.")
            QMessageBox.warning(self, APP_NAME, f"Der Scan hat nicht geklappt.\n\n{err or 'Unbekannter Fehler'}{hint}")
        self._session_n = 0

    _session_n = 0

    # ---------------- gallery actions ----------------
    def _selected_paths(self):
        return [it.data(Qt.UserRole) for it in self.gallery.selectedItems()]

    def _open_item(self, it):
        QDesktopServices.openUrl(QUrl.fromLocalFile(it.data(Qt.UserRole)))

    def _open_selected(self):
        for p in self._selected_paths():
            QDesktopServices.openUrl(QUrl.fromLocalFile(p))

    def _rotate(self, angle):
        for it in self.gallery.selectedItems():
            p = it.data(Qt.UserRole)
            img = QImage(p)
            if img.isNull():
                continue
            dx, dy = img.dotsPerMeterX(), img.dotsPerMeterY()
            img = img.transformed(QTransform().rotate(angle))
            img.setDotsPerMeterX(dx)
            img.setDotsPerMeterY(dy)
            q = self.quality.value() if p.lower().endswith(".jpg") else -1
            if img.save(p, None, q):
                thumb = QPixmap.fromImage(img.scaled(THUMB, THUMB, Qt.KeepAspectRatio, Qt.SmoothTransformation))
                it.setIcon(QIcon(thumb))

    def _delete(self):
        items = self.gallery.selectedItems()
        if not items:
            return
        if QMessageBox.question(self, APP_NAME, f"{len(items)} Foto(s) in den Papierkorb verschieben?") \
                != QMessageBox.Yes:
            return
        from PyQt5.QtCore import QFile
        for it in items:
            p = it.data(Qt.UserRole)
            ok = QFile.moveToTrash(p) if hasattr(QFile, "moveToTrash") else False
            if not ok and os.path.exists(p):
                QMessageBox.warning(self, APP_NAME, f"Konnte nicht in den Papierkorb verschieben:\n{p}")
                continue
            self.gallery.takeItem(self.gallery.row(it))

    # ---------------- misc ----------------
    def _shot(self):
        """Debug/test aid: Z300_PHOTO_SHOT_DIR=/path saves a window screenshot on every state change."""
        d = os.environ.get("Z300_PHOTO_SHOT_DIR")
        if d:
            QApplication.processEvents()
            os.makedirs(d, exist_ok=True)
            self.grab().save(os.path.join(d, time.strftime("%H%M%S") + f"_{int(time.time()*1000)%1000:03d}.png"))

    def closeEvent(self, ev):
        if self.proc and self.proc.state() != QProcess.NotRunning:
            if QMessageBox.question(self, APP_NAME, "Es läuft gerade ein Scan. Trotzdem beenden?") \
                    != QMessageBox.Yes:
                ev.ignore()
                return
            self.stopping = True
            os.kill(int(self.proc.processId()), signal.SIGINT)
            self.proc.waitForFinished(30000)
        self._save_settings()
        shutil.rmtree(self.tmpdir, ignore_errors=True)
        ev.accept()


def main():
    if "--version" in sys.argv:
        print(f"z300-photo {VERSION}")
        return 0
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setApplicationName("z300-photo")
    app.setApplicationDisplayName(APP_NAME)
    app.setDesktopFileName("z300-photo")
    w = MainWindow()
    w.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(main())
