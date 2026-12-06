# TASK 018-P04-R kanıt faydası ve primal kalite

Operatör P04-R'yi yerel araştırmada LINEAROPT_EXACT_RESEARCH_MODE=k-p04-r-v1 ile seçebilir. Varsayılan motor, P03, P04 ve açık solver seçimi mevcut çalışma sözleşmelerine bağlıdır. Yönetilen runtime ve canlı Clerk yapılandırmaları registry denetiminden geçer.

- Bağımsız stok kafesi ilk planla eşleştiğinde mevcut tam kanıt yolu çalışır. Portföy içinde hazır solver yanıtları doğrulanır ve en iyi leksikografik plana göre tek bir kanıt kararı alınır.
- LP tahmini yalnız çalışma önceliği verir. Doğrulanmış üst sınıra yaklaşan uygun tanık ve kalan arama süresi varsa sınırlı kanıt denemesi yapılır. Kısa süre, açık boşluk veya kaynak rekabeti pahalı denemeyi terminal aşamasına bırakır.
- İş genelindeki erken prova payı mevcut çözüm süresinin %6'sı ve 1,6 s ile sınırlıdır. Tek pahalı çağrı 1,4 s sınırında, ucuz doğrulamalar daha kısa payda çalışır. Terminal fiziksel doğrulama ve sertifika replay rezervi korunur.
- İş kapsamındaki bellek, aynı kanonik özet ve amaç önceliği içinde bağımsız olarak kontrol edilmiş sertifikaları yeniden kullanır. Koşullu bağ yalnız eşleşen amaç önekinde aktarılır. Yeniden kullanılan birleşik sertifika seti terminalde doğrulanır.
- Eşit amaç vektörlerinde istikrarlı solver sırası ve plan özeti kullanılır. Kod duyarlı desen hedefinde mevcut iki desen birleştirme yolu sınırlı bütçe alabilir. Yeni adayın talebi, kerf ve trim'i, sonlu stokları ve önceki amaç değerleri bağımsız doğrulanır.
- Kısa, çok malzemeli ve sonlu stoklu maliyet önceliğinde birincil tamsayılı master ikincil fiyatlandırma diliminden sınırlı pay alır. Toplam solver süresi ve ikincil fiyatlandırma bitiş sınırı aynı kalır.

Kanıt etkinliği kararı matematiksel optimalite etiketi üretmez. Global optimum için bütün amaçların geçerli güncel plana bağlı bağımsız kanıtı gerekir. Uygulama mevcut cgroup, IPC, idempotency ve tenant sözleşmesini kullanır. Kabul protokolü ve matris özeti TASK_018_P04_R_PROTOCOL.md dosyasındadır.
