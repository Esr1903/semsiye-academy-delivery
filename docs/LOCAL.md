# Windows üzerinde yerel çalıştırma

**Kapsam** · Yayın tamamlandığında herkes [statik demoyu](https://esr1903.github.io/semsiye-academy-delivery/) kullanabilir. Depo kod ve açık katalog içerir. Tam danışman ve arşiv için ayrıca yetkili veri erişimi gerekir. Yalnız demoyu deneyecekseniz model indirmeyin.

## 1. Python ve React

GitHub ZIP’ini açın. Python 3.11 x64 ve Node.js 22.12+ ile proje kökünde PowerShell kullanın.

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
npm.cmd --prefix frontend ci
.\.venv\Scripts\python.exe -m backend.app.database init
.\.venv\Scripts\python.exe -m backend.app.database status
.\local.ps1 check
```

İlk kurulum boş SQLite şemasını oluşturur. Mevcut veritabanınızı önce yedekleyin. Kontrol salt okunurdur. Çıktıdaki her eksikliği ayrı değerlendirin. Sıfır çıkış kodu bütün servislerin hazır olduğunu kanıtlamaz.

## 2. Yerel model

[Ollama Windows](https://ollama.com/download/windows) kurun. Yeni terminalde proje kökünden `.\local.ps1 model` çalıştırın. Betik önce taşınabilir sürümü, ardından PATH üzerindeki ollama.exe dosyasını arar. Model deposu proje içindeki model-cache/ollama-models dizinidir. Başka bir terminalde aynı sunucuya bağlanın.

```powershell
$env:OLLAMA_HOST='127.0.0.1:11435'
ollama list
# Yalnız eksikse
ollama pull qwen3:4b-instruct
(Invoke-RestMethod http://127.0.0.1:11435/api/tags).models | Select-Object name,digest
```

Varsayılan etiket ve özet [ollama.py](../backend/app/ollama.py) ile aynı olmalıdır. Yeni sürüm farklıysa akademik modeli değiştirmeyin. Yalnız danışman için aşağıdaki seçimi kullanın.

### Alternatif model

RAM ve VRAM kapasitenize uygun, Türkçe, JSON şeması ve 4096 bağlam destekleyen yerel modeli seçin. Daha küçük modellerin doğruluğu ölçülmedi. Lisansını ve kaynağını kontrol edin. API’yi başlatacağınız terminalde aşağıdaki komutları çalıştırın.

```powershell
$env:OLLAMA_HOST='127.0.0.1:11435'
$name=Read-Host 'Yerel model etiketi (model:surum)'
# Eksikse ve indirmek istiyorsanız önce ollama pull $name çalıştırın
$m=(Invoke-RestMethod http://127.0.0.1:11435/api/tags).models | Where-Object name -eq $name
if (!$m -or $m.remote_host -or $m.remote_model) { throw 'Yerel model gerekli' }
$m | Select-Object name,digest
# Özeti güvendiğiniz sürümle karşılaştırdıktan sonra
$env:SEMSIYE_MODEL=$m.name
$env:SEMSIYE_DIGEST=$m.digest
```

Yeni bir PowerShell oturumu varsayılana döner. Bulut etiketleri desteklenmez. Harici API anahtarı girmeyin. Bu hizmetler ayrıca ücretli olabilir ve belgelerin gönderim izni kapalıdır.

## 3. Kaynaklar ve indeks

- data/opportunities/v1.json ile data/guides altındaki drafts.v1.json ve academic.v1.json dosyalarını yalnız hak sahibi tarafından paylaşımı onaylanmış sürümden edinin. Erişim yoksa fırsatlar ve ilgili rehberler eksik kalır. Farklı metinlerin özetleri eşleşmez.
- data/local içindeki guide-batch-v1.json ve academic-batch-v1.json yerel inceleme kayıtlarıdır. Başkasının onayını kopyalamayın. Yetkili inceleyen [toplu planı](../backend/app/guide_batch.py) değerlendirip geçerli yerel indeksleme ve RAG izinlerini ayrı doğrulamalıdır. Süresi geçen kapsamı yenilenmiş saymayın. Yetki yoksa burada durun.
- Pilot kurum kayıtları boş şemada bulunmaz. Yalnız yetkili, kişisel veri içermeyen doğrulanmış bir yedek veya onaylı pilot aktarımı kullanın. runs içindeki özgün deney dosyaları yayımlanmaz. Yetkili arşiv olmadan [ölçüm tablolarını](EVALUATION_RESULTS.md) kullanın. Yeni koşu eski arşivi oluşturmaz.

Yetkili veri hazırsa ilk komut sabit E5 dosyalarını indirir. Mevcut indeksi yedekleyin. Sonraki komut geçerli izinlere göre yerel FAISS indeksini oluşturur.

```powershell
.\.venv\Scripts\python.exe -m backend.app.e5
.\.venv\Scripts\python.exe -m backend.app.retrieval build
.\local.ps1 check
```

## 4. Başlatma

Model terminalini açık tutun. İkinci terminalde seçtiğiniz ayarlarla `.\local.ps1 api`, üçüncüde `.\local.ps1 web` çalıştırın. [React](http://127.0.0.1:5173/) ve [API](http://127.0.0.1:8000/docs) sayfalarını açın. Ctrl+C ile durdurun. Yalnız tek kullanıcı ve yerel kullanım hedeflenir. Portları dışarı açmayın. Gerçek CV veya hassas veri kullanmayın.
