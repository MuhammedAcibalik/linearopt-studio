# AMI bütünleşik motor kararı ve kanıt dizini

23 Aralık 2026. **Teknik kabul GO, 38/38 PASS. Üretim NO-GO.** Araştırma yalnız yönetilmeyen yerel ortamda açıkça seçilen `k-ami-closure` ile kullanılabilir. A varsayılan, R3 teknik referans, TASK 020 ertelenmiştir. Bu karar AMI v2 tarihsel NO-GO kaydını değiştirmez.

## Sabit kimlikler

| Nesne | Kimlik |
|---|---|
| Ölçülen motor | `d9e5711aec1e4a722f5854dc049720258284e7ca` |
| Kaynak ağacı | `8a8c841cbc34e9dae14d49025f3e667c37068814` |
| Backend ağacı | `83c8247d39c71fbd5b6519364af50919a1977184` |
| Ana matris SHA-256 | `715406f163f1edf3f53604313fb77cc9439e64766f9ac8ba97f54539c8dc239b` |
| Kabul defteri SHA-256 | `24c8fbe91f66efa44c69b39fa8905885de1142d164eb5a003d8f19bff56b21ba` |
| R3 ve AMI v2 | `c2763c3c5f1e61b76f8840a97bed01ecf90432aa` ve `95ae99bc0b45462e5e47f9e3d016c25e4c1d06ec` |

## Mühendislik kararı

Bir fiziksel doğrulayıcı ve tüm amaçları kapsayan tek sıralama kullanılır. Q1 doğrulanmış satın almayı koruyarak eş talepleri gruplar. İki parçalık kotada iki tek talebin ortak kısmını birlikte, çift kalanını aynı kodla karşılar. Stok sayısı öncelikli küçük problemler için parça kotası ve son kesim kaybını gözetir. Q2 modelin birikimli native saatine göre fiyatlama süresini sınırlar. Fiyatlama ve kolon havuzunun aynı öneğe ait olması gerekir. Terminal satın alma onarımı az yüklü çubukları birleştirebilir. Q3 aynı stokta aynı boy çoklukları bulunan gruplarda, kod miktarlarını aralıklarla yeniden dağıtır. Sadece tamamlanan ve doğrulanan iyileşmeler tutulur. Bu adımlar yeni kanıt üretme yetkisi vermez. Sıralı optimum, marjinal alt sınır ve sabit önekteki koşullu sınır farklı doğrulamalara tabidir.

[Kaynak düzeltmeleri](AMI_CORRECTIONS.md), [ilk CI incelemesi](AMI_HOSTED_CI.md) ve [önceki olumsuz karar](AMI_CLOSURE.md) tarihsel kayıtlardır. Docker istemcisinin süre aşımı belgelendi. O eski olayın iç adımı eksik telemetriden dolayı kesin belirlenemedi. Yeni imaj kontrolü kap yaşam döngüsünü günlük aktarımından ayırır ve aynı dış süreyi korur.

## Kabul ve sınırlar

- Özgün 3.498 R3 kaydının tamamı 5.221 taze çağrıda yeniden çalıştı. Worker ve ek gruplarla 6.795 çağrı aynı makinede seri yürüdü. Kesilen önceki 684 matris sonucu ayrı saklandı. Tekil sonuç aktarılmadı. Sekiz kritik ve altı kalite ailesi geçti. Eşlenmiş kalite ile karşılaştırılabilir kanıt kaybı sıfır.
- Adayın ana seride 173/473 ve ek 80 problemde 58/80 tam kanıtı var. İki skew-batch-q20-0 bloğu 37, üç p06r-ho-cost-support-5s bloğu 205 desen verdi. short-near-price üç kez 63.128.400 maliyete, fresh-29 ise 65 desene ulaştı. F10-1 sıralı optimumu [5, 40900, 4], ayrı minimumlar [5, 34300, 2].
- 46 ürün vakası, 91 tarayıcı kontrolü, 54 kalıcı kayıt ve 15 rota geçti. Araştırma kapalı güncel okuyucu korunmalıdır. T okuyucu 54 yeni ürün kaydının 12’sini beklenen biçimde reddetti. T ikilisine doğrudan dönüş desteklenmez.
- Büyük desen optimumları OPEN. 250K için 533–645, stocks200cost için 97–196 geçerlidir. Ürünün aynı yüzdeki alt sınırları 521 ve 91’dir. 38 açık maliyet örneğinde alt ve üst sınır buluşmadı. Üretimde iş başına zorunlu bellek yalıtımı gösterilemedi. 54 ürün sonucunda da kapalıydı.
- [CI](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/51140206489), [tam portföy](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/51142561196) ve [ayrı ön yüz işi](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/51145183136) aynı motor SHA’sını kullandı. [Push ön yüz işi](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/51140206715) dosya filtresi yüzünden testleri atladı. Tam portföyde 8.859 matematik, 14.598 backend testi geçti, 5.943 backend testi atlandı. Önceki kapsama göre yeni atlama yok.

## Kanıt dizini

Masaüstündeki `LinearOpt_AMI_Teknik_Kabul_20261223` tesliminde `Kabul_Defteri.json` 38 kararın makbuzlarını, `Kanit_Indeksi.tr.md` dosya haritasını, `results/source.json` kaynak ve uzak dal denetimini, `history/` eski denemeleri, `research/` bağımsız desen sınırlarını içerir. ZIP ve SHA-256 dosyası aynı ada sahiptir. Ayrı standart kütüphane doğrulayıcısı `python -B LinearOpt_AMI_Teknik_Kabul_20261223_Dogrula.py LinearOpt_AMI_Teknik_Kabul_20261223.zip` ile çalışır.
