# Rapor kaynağı

Bu dizinde XeLaTeX ile üç geçiş yapın. Kurulu sistemde Times New Roman veya TeX Gyre Termes gerekir.

```powershell
xelatex -halt-on-error main.tex
xelatex -halt-on-error main.tex
xelatex -halt-on-error main.tex
```

Metin, kaynakça ve tablolar chapters/rapor.tex dosyasında, grafikler ve demo ekranları figures dizinindedir. Dağıtılan PDF aynı içerik kaynağından ReportLab ile üretildi. XeLaTeX derlemesi bu ortamda doğrulanmadı.
