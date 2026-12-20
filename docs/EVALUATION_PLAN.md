# Akademik değerlendirme yöntemi

18 geliştirme sorusunda V1, V2 ve V3 Standard ile V3 RAG karşılaştırıldı. 12 bağımsız sorunun her biri için V1 Standard, V3 Standard, V3 RAG ve ek V4 R1 RAG koşulları kullanıldı. Toplam 120 ana kayıt bulunur. V4 ve R1 ara geliştirme koşuları ile pilot denemeler ayrı tutulmuştur.

Standart yöntem modelin kendi bilgisine dayanabilir. RAG kolunda atıf yapılan belge kimliği ve kapsam ayrıca denetlenir. Başarısız çağrılar teknik hata olarak raporlanır. Kaynak kapsamı, model çıktısının şemaya uygunluğu, işlem süresi ve token tüketimi kayıt üzerinden incelenir. Olgusal doğruluk, eksiksizlik ve çekimserlik etiketleri insan değerlendirmesi bekleyen ön incelemelerdir.

Ayrıntılı ölçüm tanımları [raporun](PROJECT_REPORT.md) dördüncü bölümünde, toplu ölçümler [sonuçlarda](EVALUATION_RESULTS.md) yer alır. Orijinal soru ve deney dosyaları yerel arşivdedir.
