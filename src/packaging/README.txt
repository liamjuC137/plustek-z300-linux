Plustek ePhoto Z300 - Linux-Treiber (SANE-Backend "z300")
==========================================================

Unterstuetzt: Plustek ePhoto Z300, USB-ID 07b3:143d ("Photo Scanner(M21)")
Aufloesungen: 300 und 600 dpi, Farbe oder Graustufen, automatischer Zuschnitt.

Benutzung
---------
* Programm "Z300 Foto-Scanner" (Startmenue -> Grafik, oder Befehl z300-photo):
  "Foto scannen" klicken, Foto oben einstecken, fertig. Bilder landen in Bilder/Scans.
  "Mehrere Fotos nacheinander" scannt jedes eingesteckte Foto bis "Stopp".
* Skanlite / simple-scan / GIMP: Scanner "Plustek ePhoto Z300" auswaehlen,
  auf "Scannen" klicken und dann das Foto oben in den Scanner stecken.
  Der Scanner wartet bis zu 60 Sekunden auf ein Blatt.
* Kommandozeile:
      scanimage -d z300 --resolution 300 --format=png -o foto.png
      z300-scan -r 600 -o foto.pnm          (eigenes Tool, -c 5 = 5 Blaetter)

Optionen des Backends (scanimage -d z300 --help):
  --mode Color|Gray   --resolution 300|600   --autocrop yes|no
  --paper-timeout SEC (-1 = unbegrenzt warten)

Hinweise
--------
* Die Kalibrierdaten stammen von genau diesem Scanner (aus dem Windows-Treiber
  mitgeschnitten). Bei einem anderen Z300-Geraet koennen Farben/Helligkeit leicht
  abweichen.
* Fehlersuche: Z300_DEBUG=1 scanimage -d z300 ... zeigt das USB-Protokoll.
* Farbversatz anpassen (normal nicht noetig): Z300_SHIFT_R / Z300_SHIFT_B
  (Standard +6/-6 bei 300 dpi, +12/-12 bei 600 dpi).
