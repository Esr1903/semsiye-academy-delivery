# Şemsiye Academy · Deney sonuçları

72 optimizasyon, 36 ana ve 12 ek bağımsız kayıt. Ara V4 ve R1 geliştirme satırları bu 120 kaydın dışındadır.

## 9.1 · Ölçümlerin okunması

![Şekil 9 · İki kolun ürettiği metin   /   Proje tasarımı](report/figures/f09.png)

### Tablolar için okuma anahtarı

S = Standard, R = RAG, R1 = V4 R1. G geliştirme kümesini, B bağımsız kümeyi gösterir. G içinde V4 ve R1 ara koşulardır. Tire uygulanmayan veya kayıtlı olmayan ölçümdür. Süreler medyan milisaniye, tokenlar koşu toplamıdır. JSON sütunu şema geçerliliğini sayar.

İlk üç, gereken tüm kaynakların filtre öncesinde getirildiği gerçek arama sorularıdır. Bağlam ve atıf sütunları yanıt beklenen tüm sorularda tam kapsamı sayar. Bağımsız aşamada yedi gerçek arama ile üç sentetik yanıt senaryosu farklı paydalara yol açar.

### İnsan onayı bekleyen ölçüler

Doğru ve tam sütunları yanıt beklenen, teknik olarak tamamlanan denemeleri kapsar. Tamlık gereken unsurların karşılanmasıdır. Doğruluk ayrıca olgu ve kapsam hatalarına duyarlıdır. Destek, tam kanıtlı iddia / incelenen iddia oranıdır. Risk, desteksiz veya çelişen iddia sayısıdır. Kısmi destek ayrı kaldığından iki değer birbirinin tümleyeni değildir.

Talimat uyumu tamamlanan denemelerden, yerinde ret yalnız ret beklenenlerden hesaplanır. Gereksiz ret yanıt beklenirken çekimser kalınan vaka sayısıdır. Kayıtlı AI etiketleri insan puanı veya genel model başarı oranı değildir.

## 10 · Geliştirme sonuçları

**Tablo 7 · Kaydedilen teknik ölçümler · Geliştirme sonuçları**

| Kol | N | JSON | Hata | Token | ms | Ret |
| --- | --- | --- | --- | --- | --- | --- |
| V1 S | 18 | 17 | 1 | 9039 | 2192.5 | 7/17 |
| V2 S | 18 | 18 | 0 | 10450 | 2416.31 | 8/18 |
| V3 S | 18 | 18 | 0 | 13278 | 2046.84 | 8/18 |
| V3 R | 18 | 18 | 0 | 26877 | 1345.6 | 5/18 |
| V4 R | 18 | 18 | 0 | 16219 | 1230.22 | 5/18 |
| R1 R | 18 | 18 | 0 | 16220 | 1289.43 | 5/18 |

**Tablo 8 · Zorunlu kaynakların tam kapsamı**

| Kol | İlk üç | Bağlam | Son atıf |
| --- | --- | --- | --- |
| V3 R | 13/13 | 13/13 | 11/13 |
| V4 R | 13/13 | 13/13 | 13/13 |
| R1 R | 13/13 | 13/13 | 13/13 |

**Tablo 9 · AI ön değerlendirmesi · insan kararı bekliyor**

| Kol | Doğru | Tam | Destek | Risk | Talimat | Yerinde ret | Gereksiz ret |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V1 S | 0/12 | 0/12 | 10/37 | 19 | 3/17 | 1/5 | 4 |
| V2 S | 0/13 | 0/13 | 11/46 | 28 | 3/18 | 2/5 | 5 |
| V3 S | 0/13 | 0/13 | 12/45 | 26 | 3/18 | 0/5 | 5 |
| V3 R | 7/13 | 8/13 | 44/49 | 5 | 7/18 | 3/5 | 2 |
| V4 R | 13/13 | 13/13 | 48/48 | 0 | — | 5/5 | 0 |
| R1 R | 13/13 | 13/13 | 48/48 | 0 | — | 5/5 | 0 |

Geliştirme tablosunda ilk dört satır ana, son iki satır ara koşudur. Ana V3 RAG için ilk arşiv etiketleri kullanıldı. Sonraki düzeltilmiş iddia incelemesinde destek 41/42 oldu. İki kodlama birleştirilmedi.

## 10.1 · Bağımsız sonuçlar

**Tablo 10 · Kaydedilen teknik ölçümler · Bağımsız sonuçlar**

| Kol | N | JSON | Hata | Token | ms | Ret |
| --- | --- | --- | --- | --- | --- | --- |
| V1 S | 12 | 12 | 0 | 5836 | 1974.26 | 6/12 |
| V3 S | 12 | 12 | 0 | 8978 | 2022.17 | 6/12 |
| V3 R | 12 | 12 | 0 | 16963 | 1148.68 | 10/12 |
| R1 R | 12 | 12 | 0 | 10490 | 1134.38 | 8/12 |

**Tablo 11 · Zorunlu kaynakların tam kapsamı**

| Kol | İlk üç | Bağlam | Son atıf |
| --- | --- | --- | --- |
| V3 R | 7/7 | 9/10 | 2/10 |
| R1 R | 7/7 | 7/10 | 4/10 |

**Tablo 12 · AI ön değerlendirmesi · insan kararı bekliyor**

| Kol | Doğru | Tam | Destek | Risk | Talimat | Yerinde ret | Gereksiz ret |
| --- | --- | --- | --- | --- | --- | --- | --- |
| V1 S | 0/10 | 0/10 | 4/15 | 10 | 4/12 | 0/2 | 6 |
| V3 S | 0/10 | 0/10 | 1/13 | 8 | 3/12 | 0/2 | 6 |
| V3 R | 1/10 | 1/10 | 8/8 | 0 | 1/12 | 2/2 | 8 |
| R1 R | 2/10 | 2/10 | 10/10 | 0 | 7/12 | 2/2 | 6 |

Bağımsız kümede V4 R1 iki doğru ve eksiksiz yanıt verdi. Dört soruda kaynak kapsamı tamdı. Tam atıf ile tam yanıt farklı ölçülerdir. On destekli iddia tüm soruların yanıtlandığı anlamına gelmez.

## 10.2 · Destek ve doğruluk

![Şekil 10 · Tam destekli iddialar   /   AI ön incelemesi](report/figures/f10.png)

Geliştirmede ilk V3 etiketleri kullanıldı. Bağımsız RAG yanıtlarında incelenen iddiaların tamamı destekli olsa da çoğu soru yanıtsız kalmıştır.

![Şekil 11 · Yanıt beklenen sorularda tam doğru   /   AI ön incelemesi](report/figures/f11.png)

G = geliştirme, B = bağımsız. R1 için 13/13 ile 2/10 arasındaki fark, geliştirme sorularında bulunan çözümün yeni sorulara aynı ölçüde taşınmadığını gösterir. Küçük örneklemle evrensel bir oran çıkarılamaz.

## 10.3 · İşlem maliyeti

![Şekil 12 · Girdi ve çıktı token toplamı   /   Model sayaçları](report/figures/f12.png)

![Şekil 13 · Medyan yanıt süresi   /   Uçtan uca kayıt](report/figures/f13.png)

Geliştirmede V3 RAG → V4 geçişinde toplam token tüketimi yaklaşık %39,7 düştü. Bağımsız karşılaştırmada V3 RAG → R1 farkı 6.473 token ve medyanda yaklaşık 14,3 ms oldu. Token azalması gecikmeye aynı oranda yansımadı. Grupların soru sayıları farklıdır. Toplamları yalnız aynı küme içinde karşılaştırın.

## 13 · Yazılım testleri ve kalite

![Şekil 27 · Regresyon paketi • geçen test sayıları   /   Görev kayıtları](report/figures/f27.png)

Ara aşamalar test sayısındaki değişimi gösterir. Sonuçlar model doğruluğunu ölçmez.

**Tablo 14 · Teslim kontrol kanıtları**

| Denetim | Sonuç |
| --- | --- |
| Pytest | 396 passed, 3 warnings in 26.35s. SWIG türlerinde üç kullanımdan kaldırma uyarısı. |
| İstemci | tsc --noEmit, ESLint ve Vite üretim derlemesi geçti. Son JS 298,08 kB, gzip 93,85 kB. |
| Playwright | 1440, 768 ve 360 px. Seçimi örten tıklama alanı düzeltildi. Önceki bütünleşik akışlar son metin eklerinden önce sınandı. |
| SQLite | 156 satır, integrity_check ok, foreign_key_check sıfır ihlal. Profil testinde ayrı dosya. |
| E5 ve FAISS | Dosya özetleri ve etkin derlem eşleşti. Eski 18 parçalık indeks, 16 parçaya geçişte yedeklendi. |
| Hata yönetimi | Geçersiz PDF, farklı oturumda silme, kapsam dışı derece ve eksik bağımlılık kontrolleri mevcut. |

Boş geçici Python ortamında 11 doğrudan paket eksikliği saptandı. Bu, temiz bilgisayarda tüm kurulumun başarıyla tamamlandığını göstermez.

## GitHub Pages için statik demo doğrulaması

Paylaşım kopyası mevcut bağımlılıklarla derlendi. TypeScript ve ESLint geçti. Derleme çıktısı yalnızca statik dosyalar içerir. Yerel Chromium tarayıcısında proje alt dizini üzerinden aşağıdaki kontroller yapıldı.

| Kontrol | 1440 px | 768 px | 360 px |
| --- | --- | --- | --- |
| Kurum sayısı, sayfalama, bölge ve şehir filtreleri | Geçti | Geçti | Geçti |
| ODTÜ ve TUM alternatif ad araması, boş sonuç ve sıfırlama | Geçti | Geçti | Geçti |
| Kurum ayrıntısından görev oluşturma ve tamamlama | Geçti | Geçti | Geçti |
| AI Lab bağımsız deney grubuna geçiş | Geçti | Geçti | Geçti |
| Demo yolu dışında ağ isteği | 0 | 0 | 0 |

Bu kontroller yerel statik sunucuda yapıldı. Daha önceki 396 test, izinli yerel verilerin bulunduğu tam sürümün sonucudur.
