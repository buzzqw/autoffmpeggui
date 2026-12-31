# Translations

`autoffmpeg/ui.py` loads Qt translation catalogues (`*.qm`) from this folder
using `QTranslator` and the active `QLocale` (with an English fallback).
Source strings use `self.tr()` / `QCoreApplication.translate()`; behavioural
logic relies on item data rather than translated display text.

To add a language, create a `.ts` catalogue (e.g. with `pylupdate6` or Qt
Linguist), translate it, compile it with `lrelease`, and place the resulting
`autoffmpeg_<locale>.qm` file here.
