Aşağıdaki JSON içinde question öğrencinin sorusunu, evidence aday kayıtları içerir.

{payload}

Yalnız bu sorunun bağlamını kullan. Öğrencinin beyanını kanıttan ayır. Eksik veya uyumsuz bir koşul varsa önerini o koşula yönelt. Yalnız istenen JSON nesnesini ver. Kartları uygulama gösterecek. advice tek cümle ve en çok on iki sözcük olsun. “teyit edin” veya “kontrol edin” ile bitir.

Önce status değerini kararlaştır. "insufficient" seçtiysen "citations": [] zorunludur. Çelişen iki kart bulsan bile ikisini de liste dışında bırak. Yalnız "answered" durumunda destekleyen kartları listele. Yanıtı vermeden önce bu eşleşmeyi kontrol et.
