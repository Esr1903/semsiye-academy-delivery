# Şemsiye Academy · Prompt tasarımı ve teknik savunma

[Ölçüm tabloları](../docs/EVALUATION_RESULTS.md) · [Rapor, bölüm 5](../docs/PROJECT_REPORT.md#part27) · [V5 sistem](experiment/v5/system.md) · [V5 kullanıcı](experiment/v5/user.md)

## Bir sorunun uygulamadaki yolu

Öğrenci iki programın başvuru belgelerini karşılaştırmak istiyor. Standard kolu yalnız modelin öğrendiği bilgiyi kullanır. RAG kolu, soruyu E5 ile vektöre çevirir. Normalleştirilmiş vektörler üzerinde FAISS iç çarpımı kosinüs benzerliğine karşılık gelir. İlk üç sonuç aynı programa aitse ikinci program için kanıt hâlâ eksiktir. Benzerlik puanı bir kabul olasılığı vermez.

Yerel Qwen3 4B Instruct, Türkçe talimatı ve verilen bağlamı işler. Deney yapılandırmasında temperature 0, seed 42, bağlam 4096 ve en fazla 512 çıktı tokenı kullanılır. Aynı ayarlar karşılaştırmayı kolaylaştırır. Donanım ve çalıştırıcı farklılıkları birebir tekrarı etkileyebilir. Sistem ve kullanıcı mesajları da bağlam bütçesinden harcar.

## Mesajları birlikte okuyun

| Sürüm | Tasarım kararı | Sınanacak davranış |
| --- | --- | --- |
| [V1](advisor/v1/) | Zero-shot ile örneksiz başlangıç | Model biçimi yalnız talimatla kurabiliyor mu? |
| [V2](experiment/standard/v2.md) | Role prompting ile danışmanın yetkisi, hedef ve dönem | Geçmiş bir koşulu bugüne taşıyor mu? |
| [V3](experiment/standard/v3.md) | Few-shot ile kurgusal örnekler ve yapılandırılmış çıktı | Karar ve atıf listesi uyumlu mu? |
| [V3 RAG](advisor/v3/) | Contextual prompting ile soruya ait kartlar | Doğru kaynak son cevaba ulaşıyor mu? |
| [V4](experiment/v4/) ve [R1](../backend/app/rag_v4r1.py) | Kısa seçim ve uygulamada cevap derleme. R1 aynı şablonlarla kapsamı denetler | İlgisiz program eleniyor mu? |
| [V5 adayı](experiment/v5/) | Karar sırası, açık istisnalar, karşıt örnekler ve son denetim | Bir taraf eksikse karşılaştırmayı reddediyor mu? Bu davranış henüz modelle ölçülmedi. |

V4 kullanıcı dosyasındaki `{payload}` çalışma anında doldurulur. Sabit görev ve sınırlar **system**, o anki öğrenci talebi ve kaynak kartları **user**, üretilen JSON **assistant** mesajına aittir. V5 için [mesaj oluşturucu](../backend/app/prompt_v5.py) izin ve kapsam kontrolünden geçmiş girdileri bekler. Araç çağrısı veya ikinci bir model çağrısı yapılmaz.

### Doldurulmuş veri örneği

Aşağıdaki kurgusal veri, V5 kullanıcı mesajının değişken kısmıdır. Öğrencinin beyanı resmî kanıt sayılmaz.

```json
{"question":"Atölyeye bu dönem hangi gün başvurmalıyım?","attachments":{"profile":"Cuma olduğunu duydum."},"evidence":[],"conflict":false}
```

Beklenen sözleşme örneği, kaydedilmiş model çıktısı değildir.

```json
{"status":"insufficient","citations":[],"advice":"Dönemi teyit edin."}
```

Şema doğru olsa bile bir model gerçekte verilmeyen bir kaynak kimliği yazabilir. Bu nedenle kaynak eşlemesi uygulamada denetlenir. Ham yanıtta atıf olup nihai metinde bulunmuyorsa model ve uygulama çıktıları ayrı incelenir.

## Promptların iyileştirilmesi ve sonuçların karşılaştırılması

| Küme ve koşul | Geçerli JSON | Tam atıf | Doğru ön etiketi | Toplam token | Medyan ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| Geliştirme V3 RAG | 18/18 | 11/13 | 7/13 | 26.877 | 1.345,60 |
| Geliştirme V4 RAG | 18/18 | 13/13 | 13/13 | 16.219 | 1.230,22 |
| Geliştirme V4 R1 | 18/18 | 13/13 | 13/13 | 16.220 | 1.289,43 |
| Bağımsız V3 RAG | 12/12 | 2/10 | 1/10 | 16.963 | 1.148,68 |
| Bağımsız V4 R1 | 12/12 | 4/10 | 2/10 | 10.490 | 1.134,38 |

72 geliştirme ve 48 bağımsız kayıt ana arşivi oluşturur. V4 ve R1 geliştirme koşuları ayrı ara çalışmalardır. Doğruluk sütunu insan onayı bekleyen yapay zekâ ön incelemesidir. Atıf ve doğruluk yalnız cevap beklenen sorularda hesaplanır.

## Sözlü savunmada sonuçları nasıl açıklarım?

**İlk üç kaynak bulunduysa neden cevap yanlış olabilir?** Arama, bağlama alma ve atıf üç ayrı basamaktır. V3 RAG geliştirmede ilk üç kapsamı 13/13 iken tam atıf 11/13 ve doğru ön etiketi 7/13 oldu. İlgili kartın bulunması, doğru yorumlandığını göstermez.

**V4 iyileşmesi yalnız prompttan mı geldi?** Şema ve son cevabı kuran kod da değişti. Tek başına istem etkisini ölçmek için aynı kartlar, model, parametreler ve cevap doğrulayıcıyla yalnız mesaj metninin değiştiği bir karşılaştırma gerekir.

**Her çekimserlik hata mı?** Bağımsız kümede iki koşul da gereken iki reddi verdi. Yanıt beklenen on soruda ise V3 RAG sekiz, R1 altı kez gereksiz çekimser kaldı. Güvenlik ile yararlılık ayrı izlenir.

**Neden daha uzun bir istem otomatik olarak daha iyi sayılmıyor?** Ek kurallar bilgi kaybını azaltabilir, ancak bağlamı tüketebilir ve gereksiz retleri artırabilir. V5 için yalnız [dört mesaj ve şema testi](../backend/tests/test_prompt_v5.py) geçti. Üretimde V1 korunuyor.

**Uygulamayı nasıl gösteririm?** Önce katalogdan kurumu bulun. Danışmanda tek bir program koşulunu sorun ve kaynakla dönem uyarısını inceleyin. AI Lab arşivinde aynı soru için Standard ve RAG yanıtlarını açın. Ham JSON, seçilen kaynaklar ve ekrandaki metin arasındaki farkı gösterin. Kısıtlı kayıtlarda görünmeyen metinler için çıkarım yapmayın.

Tasarım dayanakları arasında [Phoenix ve Taylor’ın kitabı](https://www.oreilly.com/library/view/prompt-engineering-for/9781098153427/) ve [Ollama yapılandırılmış çıktı belgesi](https://docs.ollama.com/capabilities/structured-outputs) bulunur.
