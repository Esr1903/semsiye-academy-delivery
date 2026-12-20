# Şemsiye Academy

- [Planlanan web demosunu aç](https://esr1903.github.io/semsiye-academy-delivery/)
- [Tam uygulamayı kendi bilgisayarında çalıştır](docs/LOCAL.md)
- [Akademik raporu ve deney sonuçlarını incele](docs/DELIVERY.md)

Bu depo, akademik değerlendirme için hazırlanan bağımsız teslim kopyasıdır. Yeni demo adresi yayın onayından sonra etkinleşecektir. Kaynak sürüm ve kontrol durumu [teslim belgesinde](docs/DELIVERY.md) kayıtlıdır.

Demo kurulum istemez. Canlı danışman için bilgisayarınıza Ollama ve Qwen3 4B Instruct veya donanımınıza uygun bir yerel model kurmanız gerekir. Özel kaynak izinleri ve arşivler ZIP’e dahil değildir. Harici API desteği kapalıdır. Harici hizmetler ayrıca ücretli olabilir.

## Promptların iyileştirilmesi ve sonuçların karşılaştırılması

[İstem tasarımı ve teknik savunma](prompts/README.md) · [V5 sistem mesajı](prompts/experiment/v5/system.md) · [V5 kullanıcı mesajı](prompts/experiment/v5/user.md) · [Deney tabloları](docs/EVALUATION_RESULTS.md)

V3 RAG ile V4 R1 karşılaştırmasında doğru yanıt ön etiketi geliştirmede 7/13’ten 13/13’e, bağımsız sorularda 1/10’dan 2/10’a çıktı. Bunlar insan onayı bekleyen ön değerlendirmelerdir. Raporun 5. bölümü istem, kanıt seçimi ve cevap derleme değişikliklerini birlikte inceler. V5 ayrı bir tasarım adayıdır. Üretimde V1 korunur.

**Prompt Engineering · Eğitim danışmanlığı dönem projesi**

Üniversite adayları farklı sitelerdeki program, burs ve başvuru bilgilerini karşılaştırırken doğru dönem ve aday grubunu belirlemek zorunda kalır. Şemsiye Academy bu araştırmayı kurum keşfi, kaynak destekli danışman ve kişisel başvuru planıyla ilişkilendirir.

[Word raporu](docs/PROJECT_REPORT.docx) · [PDF raporu](docs/PROJECT_REPORT.pdf) · [Raporu tarayıcıda oku](docs/PROJECT_REPORT.md) · [LaTeX](docs/report/main.tex) · [Test ve deney sonuçları](docs/EVALUATION_RESULTS.md) · [İstemler](prompts/)

![Üniversite dizininde Ankara ve ODTÜ seçimi](docs/report/figures/1440-filter.png)

## Teslim dosyalarını indirme

GitHub üzerinde **Code → Download ZIP** seçeneğiyle tüm teslim dosyalarını birlikte indirebilirsiniz. [Ana dalı ZIP olarak indir](https://github.com/Esr1903/semsiye-academy-delivery/archive/refs/heads/main.zip).

| İnceleme sırası | Teslim kanıtı |
| --- | --- |
| 1. Projenin amacı | [Problem ve çözüm](docs/PROBLEM_COZUM.txt) |
| 2. Teknik rapor | [PDF](docs/PROJECT_REPORT.pdf), [Word](docs/PROJECT_REPORT.docx), [LaTeX kaynağı](docs/report/main.tex) |
| 3. Uygulama | [React](frontend/src/), [FastAPI](backend/app/), [statik demo](frontend/src/demo/) |
| 4. Gerçek istemler | [Danışman](prompts/advisor/), [Standard ve V4](prompts/experiment/) |
| 5. Deney ve test kanıtları | [Sonuç tabloları](docs/EVALUATION_RESULTS.md), [yöntem](docs/EVALUATION_PLAN.md), [test kodu](backend/tests/) |

PDF ve Word içindekiler, şekiller ve tablolar listelerinden ilgili bölümlere bağlantı verir. Paylaşım sürümü, yeniden dağıtım izni kısıtlı kayıtların yerine tarayıcı demosunun ekranlarını kullanır.

## Etkileşimli demo

Node.js ve npm ile proje kökünden çalıştırın. Bağımlılık sürümleri frontend/package-lock.json içinde sabittir.

```powershell
Set-Location frontend
npm.cmd ci
npm.cmd run build:demo
npm.cmd exec -- vite preview --config demo.config.mjs --host 127.0.0.1 --port 4173
```

[Yerel demoyu açın](http://127.0.0.1:4173/). Üniversite Keşfi'nde “odtu” arayın, Ankara’yı seçin ve kurum kartını açın. Bir başvuru görevi oluşturun, tarih seçin ve görevi tamamlayın. AI Lab’de bağımsız değerlendirmeye geçerek V3 RAG ve V4 R1 sonuçlarını karşılaştırın.

| İşlev | Statik demo | Yerel araştırma uygulaması |
| --- | --- | --- |
| Keşif | 9 ülkede 7.374 ROR eğitim kurumu, konum, arama, sayfalama ve kurum bağlantıları | Dizin ve izinli pilot alanları |
| Başvuru planı | Sekme belleğinde görev, kişisel tarih, tamamla, yeniden aç, sil. Yenilemede sıfırlanır. | SQLite üzerinden kalıcı kayıt |
| AI Lab | 72 + 48 kaydın toplu ölçümleri | İzin denetimli arşiv, yöntem ve yanıt incelemesi, yerel canlı karşılaştırma |
| Danışman | Yanıt üretimi kapalı | Qwen3 4B Instruct, E5, FAISS ve kaynak doğrulaması |
| Kişiselleştirme | Dosya veya profil girişi kapalı | PDF önizleme, profil, program ve fırsat inceleme |

GitHub Pages için yalnızca `frontend/demo/dist` içeriği kullanılır. Göreli yollar proje alt dizinini destekler. Derleme öncesinde katalog sürümü ve özeti [manifestten](data/catalog/manifest.json) denetlenir. Demo herhangi bir öğrenci sorusunu, profilini veya belgeyi sunucuya göndermez.

## Akademik inceleme

| Ölçüt | Ağırlık | Raporda ve kodda inceleme |
| --- | ---: | --- |
| Problem tanımı ve özgünlük | 10 | Bölüm 1, [kurum keşfi](frontend/src/Catalog.tsx) |
| Prompt tasarımı | 20 | Bölüm 2, [V1 sistem istemi](prompts/advisor/v1/system.md) ve [kullanıcı iletisi](prompts/advisor/v1/user.md) |
| Prompt Engineering tekniklerinin uygulanması | 20 | Bölüm 3, [Standard](prompts/experiment/standard/) ve [kaynak destekli istemler](prompts/advisor/v3/) |
| Test ve çıktı değerlendirme | 15 | Bölüm 4, [testler](backend/tests/), [karşılaştırma sonuçları](docs/EVALUATION_RESULTS.md) |
| Prompt optimizasyonu | 15 | Bölüm 5, [V4 istemi](prompts/experiment/v4/system.md) ve [R1 kuralları](backend/app/rag_v4r1.py) |
| Uygulamanın işlevselliği ve kullanıcı arayüzü | 20 | Bölüm 6, [React](frontend/src/App.tsx), [FastAPI](backend/app/main.py) ve [demo](frontend/src/demo/) |

Geliştirme sorularında V4 R1 için tam doğruluk ön incelemesi 13/13, bağımsız sorularda 2/10 olarak kaydedildi. Bu oranlar yanıt beklenen soruları kapsar. Kalite etiketleri insan onayı bekler. Kayıtlı süreler ve token sayıları doğrudan koşulardan alınmıştır.

## Yeniden üretim sınırları

Tam sistem Python 3.11, [backend bağımlılıkları](backend/requirements.txt), yerel SQLite, yetkilendirilmiş kaynak kayıtları, onaylı rehberler, E5 dosyaları, FAISS ve Ollama gerektirir. Paylaşım sürümünde özel izinler, özgün koşular, fırsat metinleri ve kullanıcı verileri dışarıda tutulur. Yerel açıklamalar için ayrılan SUPPLEMENTS sözlüğü boştur. 396 testin geçtiği kayıt tam yerel ortamdan gelir. Özel dosya gerektiren kontroller bu kopyada eksik veri bildirebilir.

İstemler ve uygulama kaynakları incelemeye açıktır. Statik demoyu çalıştırmak için yerel model gerekmez. [Kaynak ve lisans bilgileri](docs/SOURCES.md) · [Değerlendirme yöntemi](docs/EVALUATION_PLAN.md) · [Rapor derleme](docs/report/README.md)
