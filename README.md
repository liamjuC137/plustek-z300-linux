# plustek-z300-linux

Linux driver (SANE backend) for the **Plustek ePhoto Z300** sheet-fed photo scanner
(USB `07b3:143d`, reports itself as *"Photo Scanner(M21)"*).

Plustek only ships drivers for Windows and macOS, and neither SANE nor VueScan support this
model on Linux. This project makes it work on Ubuntu / Kubuntu / Debian with
Skanlite, simple-scan, GIMP, `scanimage` – or the included `z300-scan` tool.

*Deutsch: siehe [unten](#deutsch).*

## Status

| Feature | State |
|---|---|
| 300 dpi colour / gray | ✅ tested |
| 600 dpi colour / gray | ✅ tested |
| automatic crop to the sheet | ✅ |
| waits for a sheet, starts automatically when one is inserted | ✅ |
| front-panel button, card-scan mode, re-calibration | ❌ not implemented |

## Install (Ubuntu / Kubuntu / Debian, amd64)

Download the `.deb` from the [Releases](../../releases) page and run:

```sh
sudo apt install ./z300-sane_1.1.0_amd64.deb
```

Then unplug and replug the scanner.

### Photo app: Z300 Foto-Scanner

The package includes a simple photo scanning app (start menu → *Grafik* → **Z300 Foto-Scanner**,
or `z300-photo`):

* **Foto scannen** – click, insert the photo, done. It is saved automatically (JPG/PNG/TIFF)
  into `~/Pictures/Scans` (configurable) with a date/time file name.
* **Mehrere Fotos nacheinander** – keeps scanning every photo you insert until *Stopp*.
* 300/600 dpi, colour or gray, auto-crop, gallery with rotate / open / delete (to trash).

The scanner also works in Skanlite / simple-scan as **Plustek ePhoto Z300**: click *Scan*, then
insert the photo at the top of the scanner (don't use *Preview* – it feeds the photo through).

Command line:

```sh
scanimage -L                                   # -> device `z300:usb'
scanimage -d z300:usb --resolution 600 --format=png -o photo.png
z300-scan -r 300 -c 5 -o photo.pnm            # 5 sheets in a row
```

Backend options: `--mode Color|Gray`, `--resolution 300|600`, `--autocrop yes|no`,
`--paper-timeout SECONDS` (-1 = wait forever).

Other distributions / architectures: build from source with
`sudo src/packaging/install_from_source.sh` (needs `libusb-1.0-0-dev`, `libsane-dev`).

### Fedora

```sh
sudo src/packaging/install_fedora.sh
```

Installs the build dependencies with `dnf`, builds as your normal user, installs the backend into
`/usr/lib64/sane`, the photo app with start-menu entry, and restores the SELinux contexts.
Then unplug and replug the scanner.

## How it works

The scanner contains a Genesys Logic GL84x-family ASIC (same register protocol as the
GL846/GL847 used elsewhere in SANE's `genesys` backend). The protocol was reconstructed by
capturing the USB traffic of the official Windows driver (USBPcap) while scanning:

* `src/tools/` – capture decoders and the table generator (`gen_tables.py`), which extracts
  the init / scan-start / scan-end sequences (register writes, motor slope tables, gamma
  and shading data) into `src/driver/z300_tables.h`. Runs of status polls are turned into
  "wait until register == value" steps.
* `src/driver/z300.c` – libusb driver core: replays the sequences, waits for the paper
  sensor (reg `0x101` bit 3), reads image data in 34-line chunks (bulk header
  `0x82` → buffer `0x10000000`) until the sheet-end flag (reg `0x100` bits `0xc0`) plus the
  fixed tail, then stops the motor.
* `src/driver/z300_image.c` – raw format: 8-bit RGB pixel-interleaved, mirrored
  horizontally, R/B captured ±6 lines (300 dpi) / ±12 lines (600 dpi) from G. Aligns the
  channels, mirrors, crops to the sheet, optional gray conversion.
* `src/driver/sane_z300.c` – SANE backend `z300`.
* `src/gui/z300_photo.py` – the photo app (PyQt5); drives `z300-scan --progress`, which prints
  `WAITING` / `SCANNING <lines>` / `EJECTING` / `SAVED <file> <w> <h>` events.

### Limitations

* The shading (calibration) data was captured from one specific scanner. Other Z300 units
  should work, but colours/brightness may differ slightly. The Windows driver keeps per-unit
  shading in the scanner's flash; reading it from there is a possible improvement.
* Only the two resolutions the Windows driver uses (300/600 dpi) are available.

### Regenerating the tables

```sh
python3 src/tools/gen_tables.py src/driver/z300_tables.h CAP300.pcap 1 CAP600.pcap 3
```

Use USBPcap with `-s 262144` or larger: 600 dpi chunks are 520200 bytes.

---

## Deutsch

Linux-Treiber für den **Plustek ePhoto Z300** Fotoscanner (USB-ID `07b3:143d`).

**Installation unter Kubuntu:** Die `.deb`-Datei von der [Releases](../../releases)-Seite
herunterladen, im Dateimanager per Doppelklick installieren oder im Terminal:

```sh
sudo apt install ./z300-sane_1.1.0_amd64.deb
```

Danach den Scanner einmal aus- und wieder einstecken und im Startmenü unter *Grafik* das
Programm **Z300 Foto-Scanner** starten:

1. Auf **„Foto scannen“** klicken und das Foto oben in den Scanner stecken – er zieht es nach
   ca. 1 Sekunde ein.
2. Das Foto wird automatisch im Ordner **Bilder/Scans** gespeichert und rechts angezeigt.
3. Für viele Fotos: **„Mehrere Fotos nacheinander“** – einfach ein Foto nach dem anderen
   einstecken, am Ende **„Stopp“**.

Auflösung (300 dpi für normale Fotos, 600 dpi für hohe Qualität), Farbe/Schwarz-Weiß,
Dateiformat und Speicherort stellt man links ein; das Programm merkt sich die Einstellungen.
Alternativ geht auch Skanlite (dort nicht auf *Vorschau* klicken, sondern direkt *Scannen*).

## License

GPL-2.0-or-later, see [LICENSE](LICENSE). Not affiliated with Plustek Inc.
