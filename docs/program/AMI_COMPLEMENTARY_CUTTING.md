# Yüksek adetli kesimlerde çubuk sayısı ve fire kanıtı

26 Aralık 2026. Başlangıç kaynağı `09d1f9a47d841c654262e82343034e31b1bfe6ee`. Varsayılan motor A, R3 teknik referans, araştırma seçicisi isteğe bağlı, Exact Support OPEN, TASK 020 ertelenmiş, üretim NO-GO.

## Karar

Önceki kurucu, 250 kodu veya 30.000 parçayı aşan işlerde tek tek çubukları boşaltan komşuluk aramasını atlıyordu. Yüksek adetli bir işte aynı kodu bir desende tekrar etmek fiziksel olarak geçerli kalabiliyor, ancak tamamlayıcı uzunluklar birlikte aranmadığı için çok fazla çubuk açılıyordu. Kısıtlı ana modelde fiyatlama düğüm sınırına ulaştığında eksik desen havuzu da bu çözümü düzeltemeyebiliyordu.

- `exact_balanced_fill.complementary` aynı malzeme ve adet içindeki kodları, kesim payını içeren ortalama desen yükünde eşleştirir. Kalan talep, aynı kodun birden çok kez kullanılmasına izin veren sıkıştırılmış desenlerle tamamlanır.
- `band_fill` tek kullanılabilir stokta aralarındaki uzunluk farkı belirgin olan grupları arar. Küçük bir tam sayı ağırlıklandırmasıyla aday desenleri belirler. Grup adet denklemlerini rasyonel sayılarla çözer. Özgün kodları, diğer parçaların toplam yükü en az olan çubuklara uzun parçaları vererek yerleştirir. Grup ortalamaları hiçbir fiziksel eşitsizliğin yerine geçmez.
- Her iki yöntem de süre ve iş sınırları içinde aday üretir. Hub aynı özgün girdiyle fiziksel denetimi geçen ve amaç sırasına göre kesin iyileşme sağlayan adayı tutar. Kısıtlı ana model eksik fiyatlamada tek bir ek sütun araması yapabilir. Arama ve LP tek başına kanıt üretmez.
- `stock-units/v1` ve `stock-units-prefix/v1` için [bağımsız tam sayı denetimi](../CANONICAL_OPTIMIZATION_MODEL.md#high-multiplicity-count-objectives) kod başına özgün boyları kullanır. Önce çubuk sayısını, sonra sabitlenen yüz üzerindeki fireyi denetler. Tüm hedefler kanıtlanmadan `GLOBAL_OPTIMAL` yayımlanamaz.
- Opt-in Q3 taraması, birleştirmeler yeni desenler veya tekrar sayıları oluşturduğunda aynı bütçeyi kullanarak yeniden indeksler. Her yeni geçişten önce farklı desen sayısı kesin azalmalıdır.
- Sayısal XLSX uzunluk hücrelerinde aynı binary64 değerinin 16 veya 17 anlamlı basamakla yeniden yazımı hücre metnini birebir üretmeli ve kısa gösterim doğrudan 0,01 mm ızgarasında olmalıdır. Tolerans eklenmedi. CSV, metin, miktar ve kanonik ondalık kuralları korunur. Arayüz, doğrulanmış hedef sırasına bağlı daha güçlü sınır varsa aynı hedefin zayıf koşulsuz sınırından yapay bir açıklık göstermez.

## Gerçek Worker kanıtı

İki farklı sentetik çalışma kitabı Chrome üzerinden ayrı işlere aktarıldı. Her birinde 2.000 kod ve 250.000 parça var. Önceki işin kanonik girdisi, stok ve hedef sırası, 60 saniyelik kesin mod bütçesi aynıdır. Stok uzunluğu 6.000 mm, testere payı 4 mm, uç kırpması sıfır, asgari kullanılabilir artık 500 mm. Önce çubuk sayısı, ardından geri kazanılamaz fire en aza indirilir.

| Ölçüm | Eş adetli gruplar | Değişken adetli gruplar |
|---|---:|---:|
| Önceki çubuk sayısı | 72.906 | 79.993 |
| Önceki verim | %85,50 | %85,11 |
| Yeni çubuk sayısı ve kanıtlı alt sınır | 62.500 | 68.250 |
| Doğrulanan verim | %99,733333 | %99,755800 |
| Doğrulanan fire ve koşullu alt sınır | 1.000.000 mm | 1.000.000 mm |
| Kullanılabilir artık | 0 mm | 0 mm |
| Desen sayısı | 500 | 3.542 |
| İlk uygun plan | 2,0655 sn | 1,9275 sn |
| Son planın bulunması | 2,3664 sn | 2,4142 sn |
| Hub toplamı, tam kanıt dahil | 2,3984 sn | 2,5229 sn |
| Worker süresi | 3,0172 sn | 3,3277 sn |
| cgroup v2 bellek tepe değeri | 107.065.344 bayt | 119.873.536 bayt |
| Bağımsız hedef kanıtı | 2/2 | 2/2 |

Yerel UI, API ve Worker kimliği `0b567e25d19c`. İş başına 4.026.531.840 bayt zorunlu bellek sınırı. İki işte de sıfır OOM, sıfır sahipsiz süreç, 10 fizik kontrolü, iki hedefte sıfır fark. Veritabanındaki sonuçlar `recovery_integrity.verify_stored_result` ile yeniden doğrulandı. Ayrı bir tam sayı sayımı her Excel kodu için uzunluğu ve adedi, çubuk kapasitesini, kesim kaybını ve malzeme dengesini denetledi. Girdiler, kullanıcı ve iş kimlikleri bu kayda alınmadı.

Bağımsız ek sayımda ilk ailede 625.000 birim talep ve çubuk başına en fazla 10 birim, ikinci ailede 1.638.000 birim talep ve en fazla 24 birim bulundu. Bir birim daha taşıyabilecek en kısa yükler sırasıyla 6.140,16 ve 6.018,11 mm olup her ikisi de 6.004 mm kapasiteyi aşar. Her çubuk tam birim yükünü taşırken kalan boy en fazla 239,72 ve 167,34 mm'dir. 500 mm eşiğine ulaşılamaz. İkinci işteki 36.290,59 mm eşik altı parça sonu ile 963.709,41 mm testere kaybı bu nedenle aynı fire toplamına girer.

## Doğrulama ve kapsam

- İlk 75 karşılaştırmada 69 eşit, 4 daha iyi ve 2 daha kötü vektör görüldü. İki kayıpta aynı maliyet ve aynı sayıda çubukla 205 yerine 206 desen üretildi. Önceki sonuçlar saklandı. Q3 değişikliği sonrasında üç tekrarın her biri 170 desen verdi.
- Genişletilmiş karşılaştırma 159 özgün X kaydını ayrı Python süreçlerinde sırayla çalıştırdı. Aynı kanonik girdiler, hedefler, modlar ve süreler kullanıldı. İlk 75 koşuya sayım sınırını baştan tutanlar ve kayıtlarda birleştirme veya hizalama hareketi bulunan Q3 vakaları eklendi. 37 daha iyi, 122 aynı, 0 daha kötü amaç vektörü, 0 kanıtlı hedef veya karşılaştırılabilir alt sınır kaybı. 68 tam kanıt, 91 doğrulanmış ve tüm hedefleri kanıtlanmamış plan. Bu ek karşılaştırmanın makbuz SHA-256 değeri `22fb52deecf8fffd5e3dbc5e7980d1bfc40c7846b6b12d15ca74fc95fdb25f40`. Ardından art arda gelen uzunluk çiftlerinin aynı sırayla okunması için `pairwise` kullanıldı.
- [23 Aralık özgün kabulü](AMI_QUALIFICATION_RECHECK.md) için arşiv doğrulayıcısı, 104.645 girdi ve tam seri kaydı doğrulandı. 38/38 PASS ölçülen `d9e5711` sürümünündür. Güncel okuyucuyla 1.230 X planı ve kanıtı yeniden denetlendi. 599 tam kanıt, 527 uygun plan ve 104 kanıtlı çözümsüzlük kabul edildi. 6.795 çağrılık tüm yeterlilik serisi bu yeni kaynağa karşı yeniden yürütülmedi.
- Yerel Docker, Python 3.11.17, ağdan yalıtılmış geçici MongoDB ve `python -B -m pytest --tb=short -q -p no:cacheprovider --disable-warnings` ile ilgili 29 test dosyasında 14.044 geçti, 5.942 uyumsuz adaptör vakası atlandı, 0 hata. Ayrı `RUN_FULL_EXACT_PORTFOLIO=1` Worker ve gerçek çözücü portföyü testinde 1 geçti. `tests/test_stock_units.py` 160 küçük problemin her birinde 20 ölçeği bağımsız tam sayımla sınar. Önceki bir geliştirme turunda iptal deneyi, zamanından önce biten otomatik Exact aramasını ortaya çıkardı. Atlamaya yalnızca alt sınıra ulaşılmış ve yaprağa erişilemeyen durumda izin verildi. Yeni kesinti deneyinde ilk tam değiş tokuştan önce teklif bekleyen yanlış varsayım düzeltildi. İlk çözümü koruma ve ara aşamada kesilme ayrı sınandı.
- Yerel arayüzde TypeScript, değişen dosyalarda ESLint, 61 Vitest testi ve Vite derlemesi geçti. İlk derlemede hedef adresi eksikti. Tekrarda CI'nın örnek HTTPS adresi kullanıldı. Chrome ile gerçek yerel işlerde iki içe aktarma önizlemesi de 2.000 geçerli ve sıfır hatalı satır bildirdi. İlk yüklemede reddedilen 40 sayısal hücre hücre türünü dikkate alan Excel okuyucusuyla aynı değerleri verdi.

Genel arama sınırlı süre ve bellekte çalışır. Sekiz grubu veya sekiz parça yuvasını aşan sorunlar, farklı stok alım seçenekleri ve diğer amaç sıraları var olan portföye de başvurur. Bu iki kanıt her yeni girdide aynı sürede optimum bulunmasını garanti etmez. Eşikler, dondurulmuş kaynaklar, geçmiş kabul kayıtları ve üretim engelleri korunur.
