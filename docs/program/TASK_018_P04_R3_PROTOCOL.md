# TASK 018-P04-R3 dondurulmuş stabilizasyon protokolü

R2 tabanı b213915ba0f2a39121b59496e8a845103046396a, Git tree 21287c87119ae6297b2f6523631e408b584d70d3. Yeni sentetik matris SHA-256 92ec0bdf9d5a0650fbc2fa2bcc01c633455ff9aac1c53eece06461882f49b40b. Kaynak üreticisi backend/scripts/benchmark_p04r3.py. Özgün altı matris kendi SHA-256 değerleriyle denetlenir. Yeni matris 12 vaka içerir. Son aday sabitlenince ilk kez çalıştırılır.

İzole koşular aynı Linux VM’de 4 vCPU, 9 GiB cgroup v2, sıfır swap ve sabit Python, HiGHS ve OR-Tools ile çalışır. Her ölçüm için yeni süreç açılır. Gerçek 12 GiB VM pilotu ayrı kapsamdır. B P03, C P04, D P04-R, E P04-R2, F P04-R3.

## Deney sırası

- finite-assembly ve separated-short için B/C/D/E/F ile on dengeli blok. İki önceki açık maliyet vakası için D/E/F ile on blok. Her blok 5 saniye bütçeli.
- Sekiz performans vakasının her birinde beş blok. held-cost-1800 için C/E/F, diğerlerinde E/F. Taze C Worker sürelerinin maksimumu held-cost-1800 tavanıdır. Her R3 vektörü R2’nin 15/15 referansını korur veya iyileştirir.
- On iki yeni sentetik vakada B/C/D/E/F ile üç önceden sıralanmış blok. Önceki iki held-out matrisinde taze E/F tek bloklu regresyon kontrolü.
- Separated-short, iki önceki açık maliyet vakası ve finite-assembly üzerinde iki tekrar. Warm start, adaptif pay, model yeniden kullanımı, desen azaltma ve birleşik aday ayrı. Model yeniden kullanımı güvenli uygulama bulamazsa aynı havuzda tanısal ölçümle raporlanır. Tanı süreleri performans kabulüne katılmaz.
- Bağımsız fiziksel kontrol, tam leksikografik vektör, geçerli kanıt öneki ve aynı önekte bağımsız sınır her kabulden önce kontrol edilir. Warm start API kabulü ve aramada kullanıldığına dair yerel kanıt ayrı alanlardır.

## Karar kuralları

- R2’nin B/C üst orta medyanı, ortak en kötü zarfı ve eşlenmiş kayıp/A/A koşulu korunur. Her zaman kanıt koruması B/C/D/E çiftlerinde değerlendirilir. Finite-assembly ve separated-short için tam dondurulmuş R2 vektör sınırları da geçerlidir.
- Önceki iki açık maliyet vakasında ve yeni hold-out setinde F üst orta medyanı ve en kötü vektörü taze D ve E’ye karşı korunur. İki önceki vakada daha sıkı olduğunda arşivdeki D üst orta medyanı ve en kötü vektörü ayrıca geçerlidir. Çözümsüzlük için yalnız bağımsız replay kabul edilir.
- Aynı zaman bütçesinde daha iyi fiziksel plan ve geçerli kanıt ayrı izlenir. Hatalı veya eksik makbuz OPEN kalır. Son aday ve matris ölçümden sonra değiştirilmeden ölçülmüş karar ve güvenli P05 kapsamı teslim edilir.
