# AMI v2 teknik yeterlilik kararı ve kanıt dizini

15 Aralık 2026

## Karar

Tam teknik yeterlilik **NO-GO**. Araştırma kazanımları geçerli. Teknik referans R3, varsayılan A, Exact Support OPEN, TASK 020 ertelenmiş, üretim NO-GO. Bu karar bir etkinleştirme, geçiş veya dağıtım izni vermez.

Ölçülen kaynaklar `k-ami-v2` 0.19.1 için W `95ae99bc0b45462e5e47f9e3d016c25e4c1d06ec` ve `k-021-r3-v1` için T `c2763c3c5f1e61b76f8840a97bed01ecf90432aa`. [Önceki çalışma](AMI_STUDY.md) U ve V deneylerini ayrı tutar. Bu karar kaydı motor kimliğini değiştirmez.

## Kararı belirleyen bulgular

- Altmış kalite çiftinin hepsinde fizibil çözüm elde edildi. W beş çiftte daha pahalı, dört çiftte daha ucuz çıktı. İki ailede kayıp var. `separated-short` için dört, `short-multimaterial-lots` için bir. Altı kalite tavanı ve sekiz kritik süre eşiği karşılandı. Tekil kayıp yasağı bağımsız bir koşuldur.
- Beş maliyet kaybında ortak fiyatlandırma turları eşleşti. Tamamlanan tur sayısı ve son sütun kümesi değişti. Aynı HiGHS nesnesi üzerinde birikmiş süre, erken LP duruşlarına katkı yaptı. Süre hesabını değiştirmenin tek başına bütün maliyet kayıplarını önlediği gösterilemedi. Ek olarak `fresh-29` için taze T ve W 109 desen verdi. Daha önce doğrulanan 108 desen korunamadı.
- Önceden dondurulan 60 sentetik ve 20 kamu girdisinde W 58, T 32 global optimum kanıtladı. İkisi de yedi kanıtlı çözümsüzlük ve 73 eşit fizibil vektör verdi. Yeni kamu girdisi `u250_08` için 105 çubukluk harici tanık bulundu. Her iki motorun ölçülen sonucu 106 kaldı.
- `stocks200cost` için beş tekrarda ilk dört amaç ve 196 desen korundu. 250 bin parçada ilk iki amaç ve 645 desen korundu. Bağımsız son amaç aralıkları sırasıyla 97–196 ve 533–645. Ürünün aynı önekteki alt sınırları 91 ve 521. Desen optimumları açık.
- 54 ürün kaydının tamamı W okuyucusuyla araştırma kapalıyken okunabildi. T okuyucusu yeni biçim taşıyan 12 kaydı reddetti. Motor seçimi geri alınırken güncel doğrulayıcı korunmalı. Eski ikiliye dönüşten önce kalıcı kayıtların tüm biçimleriyle uyum kanıtlanmalı. Kanıt alanı silinmez, doğrulama atlanmaz.
- Yerel ürün koşusunda sert bellek uygulaması etkin değildi. Yalıtılmış Linux deneylerindeki cgroup denetimleri bu üretim gereksinimini karşılamaz.

## Tekrar kabul koşulları

Maliyet ve desen kayıplarını ayrı izle. Aynı koşullar altında tekrarlanabilir iş bütçesini, doğrulanmış ara planların korunmasını ve arama sonundaki plan seçimini ayrı müdahalelerle karşılaştır. Tüm karşılaştırmalar özgün kimlikleri, kota ve fizik koşullarını, amaç sırasını ve kaynak sınırlarını korumalı. Herhangi bir düzeltmeyi ayrı kaynakla ve yeni görülmemiş seriyle değerlendir. Tam kabul için 38 P0 kapısının tümü geçmelidir.

## Kanıt dizini

- [W üzerindeki yeniden doğrulama](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49600344593) tam portföy seçeneğini içerir. [Önceki backend](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49374346897) ve [frontend](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/49374346851) aynı W kimliğindedir.
- Depo dışındaki `LinearOpt_AMIQ_Evidence.zip` içinde `protocol.md`, `raw/confirm-snapshot.json` ve `raw/extra-snapshot.json` deney sırasını, girdi özetlerini ve kaynakları sabitler. Matris SHA-256 değerleri `c7ca9334a1a7c01d3a237e51b86c0df54d8bdefcc34692bbdda81113425ab235` ve `2da01e1e1a2ef8c5fd886b674487f913d93970795af249089d1734baa034e5b5`.
- `qual/` ve `extra/` ham kayıtları içerir. `results/comparisons.json`, `results/causal-traces.json`, `results/reader-summary.json` ve `results/affine.json` eşleştirme, maliyet, uyumluluk ve matematik kontrollerini verir. Yeterlilik kararının tüm sayıları ve olumsuz sonuçları `deliver/LinearOpt_AMIQ_Kabul_Defteri.json` içinde tutulur.
