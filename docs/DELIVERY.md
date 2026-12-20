# Akademik rapor ve deney sonuçları

[PDF raporu](PROJECT_REPORT.pdf) · [Word](PROJECT_REPORT.docx) · [LaTeX](report/main.tex) · [Deney sonuçları](EVALUATION_RESULTS.md) · [İstemler](../prompts/README.md)

## Teslim kontrol listesi

- [x] Kaynak kodu, sürümlü istemler ve 72 geliştirme ile 48 bağımsız deneyin toplu sonuçları
- [x] GitHub Pages için TypeScript denetimi ve statik derleme
- [x] Yerel model ayrımı ve uzak etiket reddi için sentetik test
- [ ] Yeni bilgisayarda özel kaynaklarla tam kurulum ve alternatif modelle gerçek yanıt doğrulaması
- [x] Teslim kopyasının 158 kaynak dosyasının GitHub commit'iyle karşılaştırılması
- [x] Yeni depo bağlantılarının, yerel belge bağlantılarının ve rapor görsellerinin dosya düzeyinde denetimi
- [x] Yeni demo derlemesinin ve ESLint kontrolünün mevcut bağımlılıklarla ayrı klasörde çalıştırılması
- [x] PDF ve Word dosyalarının açılması, kaynak sürümle birebir eşleşmesi ve gizli dosya/anahtar kalıplarının taranması
- [ ] Yeni GitHub deposunun oluşturulması, yüklenmesi ve planlanan Pages adresinin oturumsuz erişim kontrolü

## Yayın mimarisi

Bu teslim deposu için GitHub Actions üzerinden Pages yayını hazırlanmıştır. İş akışı, onaydan sonra ana daldan elle çalıştırılabilir. [Demo](https://esr1903.github.io/semsiye-academy-delivery/) tarayıcıda katalog araması, planlama ve kayıtlı ölçümlerin karşılaştırmasını sağlar. Yenilemede frontend dizininde npm.cmd run build:demo çalıştırılır. Yalnız frontend/demo/dist dizini Pages artefaktı olarak yayımlanır. Yeni yayın henüz etkinleştirilmemiştir. Ayarlar ve çalıştırma adımları [aşağıda](#pages-yayın-planı) açıklanmıştır.

[Yerel uygulamada](LOCAL.md) React, FastAPI üzerinden SQLite ve izinli E5/FAISS aramasına erişir. Danışman model seçimi yalnız sunucu ortamında yapılır. Ollama bağlantısı 127.0.0.1 ile sınırlıdır. Akademik deneyler sabit Qwen3 kimliğini kullanır. Harici sağlayıcıya aktarım etkinleştirilmemiştir.

## Teslimin kaynağı

Bu bağımsız Git deposu, Şemsiye Academy'nin doğrulanmış geliştirme sürümünün akademik teslim için hazırlanmış anlık kopyasıdır. Özgün geliştirme geçmişi mevcut depoda yer almaktadır. Akademik rapordaki geliştirme zaman çizelgesi ve ölçülmüş deneyler özgün proje aşamalarını anlatır.

- Kaynak commit — [b89d6869ca2afa9ecfb14c8146f6833bf98283b8](https://github.com/Esr1903/semsiye-academy/commit/b89d6869ca2afa9ecfb14c8146f6833bf98283b8)
- Kaynak kopyası — GitHub ZIP içindeki 158 dosyanın tamamı bu commit'in Git nesne özetleriyle eşleşti. Kaynak deponun .git dizini aktarılmadı.
- Teslim deposu adresi — [Esr1903/semsiye-academy-delivery](https://github.com/Esr1903/semsiye-academy-delivery) (oluşturulacak).
- PDF, Word ve LaTeX raporları, paylaşılabilir ölçüm tabloları ve deney istemleri kaynak commit içeriğiyle aynıdır.

Paylaşılabilir kapsamda kaynak kodu, test kodları, 120 ana deneyin toplu ölçümleri, V4 ve R1 ara geliştirme sonuçları, açık ROR kataloğu, rapor görselleri ve kullanım koşulları yer alır. Özel veritabanı, gerçek CV, izin kararları, ham deney ve değerlendirme dosyaları, model ağırlıkları, indeks ve kişisel kimlik bilgisi dosyaları teslim kopyasında bulunmaz. Akademik raporun öğrencinin daha önce paylaşımı onaylanan kapak bilgileri mevcuttur. Tam sistemin bu özel dosyalara bağlı işlevleri [yerel kurulum rehberinde](LOCAL.md) açıklanmıştır.

## Pages yayın planı

[Pages iş akışı](../.github/workflows/pages.yml) GitHub'ın resmi Actions bileşenleri ile npm ci ve npm run build:demo komutlarını çalıştırır. Sadece statik derleme çıktısını yayımlar. Göreli Vite yolları teslim deposunun alt dizinini destekler. Model çalıştırılması gerekmez. Canlı LLM cevabı alınabilmesi için yerel uygulama ve izinli akademik kaynakların kurulması gerekir.

Yayın onayından sonra şu işlemler yapılacaktır.

1. Yeni depo oluşturulur ve bağımsız ana dal yüklenir.
2. Yeni deponun Settings → Pages bölümünde GitHub Actions yayın kaynağı seçilir.
3. Actions bölümünde **Akademik demo Pages yayını** iş akışı ana daldan elle çalıştırılır.
4. [Planlanan HTTPS adresi](https://esr1903.github.io/semsiye-academy-delivery/) oturumsuz açılır ve demo akışları kontrol edilir.

[GitHub Pages özel iş akışı belgeleri](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) yapılandırmanın teknik dayanağıdır.

## Yerel hazırlığın doğrulama sonuçları

| Kontrol | Sonuç |
| --- | --- |
| Kaynak arşivi | 158/158 dosya Git nesne özetiyle eşleşti. |
| Akademik belgeler | 49 sayfalık PDF, Word, LaTeX kaynakları ve 27 rapor görseli kaynak sürümle aynı. |
| Akademik deney | 120 ana deneyin yayımlanabilir ölçümleri ve raporlanan geliştirme sonuçları korundu. 14 istem dosyası ve 22 backend test modülü mevcut. |
| ROR kataloğu | 7.374 benzersiz kurum, 9 ülke, 21 öncelikli kurum ve manifest SHA-256 doğrulandı. |
| Demo derlemesi | TypeScript, Vite statik üretim derlemesi ve ESLint başarılı. Mevcut paketler ayrı doğrulama klasöründe kullanıldı. |
| Demo eşdeğerliği | Özgün yayın çıktısının katalog, stil, görsel ve lisans dosyaları birebir aynı. JavaScript yalnız kurulum rehberinin yeni adresiyle değişti. |
| Yerel bağlantılar ve görseller | Bozuk dosya bağlantısı veya eksik LaTeX görseli bulunmadı. |
| Gizlilik kontrolü | Özel veritabanı, model, indeks, CV ve ham deney dosyası yolu bulunmadı. Yaygın anahtar ve kimlik bilgisi kalıplarında eşleşme bulunmadı. |

Tarama bilinen gizli bilgi kalıplarını ve dosya yollarını kapsar. Akademik raporun paylaşımı daha önce onaylanan kapağı korunmuştur. LaTeX yeniden derleme, bağımsız bilgisayarda tam kurulum ve yeni Pages adresinde tarayıcı doğrulaması bu aşamada yapılmadı. Yeni model çağrısı veya akademik deney gerçekleştirilmedi.
