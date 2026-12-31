# PDF report font

RadarReportSans-Regular.ttf is a local, renamed derivative of Noto Sans CJK KR.
It covers Vietnamese and the Japanese, Korean and Chinese game names supplied by
the upstream font. The PDF exporter embeds only the glyphs used in each document.
No font is downloaded while generating a report, and Windows system fonts are
not required. Unsupported characters are printed as [U+...] with a note.

The source commit, download URL, transformation and SHA-256 values are recorded in
manifest.json. The font is distributed under the SIL Open Font License 1.1 in
OFL.txt. The derivative family was renamed to Radar Report Sans.

The source variable TrueType font was instantiated at wght=400 with FontTools
4.69.1, then subset to every encoded Unicode character with optional OpenType
layout features removed. It retains the source's full encoded character coverage;
this is not a subset limited to the current database's game names.
