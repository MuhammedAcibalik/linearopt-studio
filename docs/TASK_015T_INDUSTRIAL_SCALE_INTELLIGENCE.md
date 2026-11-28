# TASK 015T — Endüstriyel ölçekte seyrek plan ve bağımsız satın alma sınırı

Dondurulmuş kaynak TASK 015S `bef04284af88828fd73ef066f7cea8c97b8e4bb2`. Yeni üretici yalnız yerel `LINEAROPT_EXACT_RESEARCH_MODE=k-t-v1` ile etkin. Varsayılan Exact ve K/Q/R/S karşılaştırma kolları doğrulanabilir durumda. Üretim NO-GO.

## Ölçüm ve kök neden

Açık 015S vakası `34e3216683c0f5112c2560f371c3d940b48d93241a143bf1acdc7cf86b3a8097` iki malzemede üç fiziksel sınıf ve `[stock_count, total_stock_length]` amaçları içeriyor. Tarihsel 014 vakası `6f2967bba271ae40dd7c0bfa676e99d0f9c5ce6f8c4ffc6af7409a0df942fcbf` üç malzemede 219 sınıf, farklı stok kotaları ve `[material_cost, total_stock_length, stock_count]` amaçları içeriyor. Her ikisi 1.800 tip / 200.000 parça. 014 ölçümü doğrudan Hub portfolio yolunu kullandı. Açık S vakasında eski kod geri yüklemesi aynı kolon planında 3.360 desen ve 160.532 segment tahmini üretti. Hub'ın sınırı 100.000. Eşlenmiş prototipte dengeli geri yükleme 114 desen, 4.794 segment ve bağımsız doğrulanmış `[10967, 6799498000]` verdi. S indeksli yapıcı kendi iş üst sınırına ulaştı. Diğer solver denemeleri ve tamamlanmış tarihsel makbuzlar saklanır.

## ADR 015T-01 — Fiziksel sınıf ve seyrek geri açılım

Bir fiziksel sınıfın anahtarı malzeme ve dolgu genişliğidir. Kanonik kerf tüm stoklar için sabittir, dolayısıyla aynı dolgu genişliği aynı kesim uzunluğunu gösterir. Toplama yalnız özel yapıcı/CG alt probleminde uygulanır. Stok kimliği, sonlu arz, maksimum desen adedi, kerf, trim ve artık kuralları değiştirilmez. Her barın sınıf başına adedi, stok kimliği ve tekrar sayısı geri açılımda korunur. Malzeme maliyeti, çubuk adedi, toplam uzunluk, fire ve kullanılabilir artık her barın bu bilgileriyle belirlenir. Farklı parça kodlarına bağlı desen sayısı bu eşdeğerliğin dışında, bu hedefi içeren işler T'nin yeni gruplama yoluna girmez.

Geri açılım, en fazla kalan talebi olan özgün kodları öncelikli seçer. Aynı barın bir sınıfında kodları olabildiğince birer adet kullanır. Bir kodun katsayısı `a_i` ise tekrar sınırı `floor(remaining_i / a_i)`. Tüm katsayılar güncellenmeden satır yazılmaz. İş üst sınırı, mutlak süre, stok adedi ve mevcut satır, dense-cell ve geometri kabul sınırları korunur. Küçük grupta oluşturulan aday seyrek olarak Hub'a geçer. CG için ilk çözüm yine seyrek aktarılır ve indirgenmiş kolon koordinatlarına dönüştürülür. HiGHS kullanılmayan dense seed'in kopyasını almaz. Exact ve CP-SAT mevcut dense uyumluluk yolunu kullanır. Dönüşümden sonra mevcut bağımsız fiziksel doğrulayıcı ve kalıcılık replay'i çalışır. Gruplanmış CG solver bayrağı, LP fiyatlandırması veya sınırlı kolon havuzu ürün optimalitesi yetkisi vermez.

## ADR 015T-02 — Bağımsız affine satın alma replay'i

Bir malzeme için stok dolgu kapasitesi `C_j`, parasal birim fiyat `c_j`, stok sayısı `N`, maliyet `P` ve toplam gereken dolgu genişliği `D` olsun. Bağımsız checker, her kullanılabilir stokta pozitif tamsayı katsayılarla `q C_j = a + b c_j` bağıntısını doğrular. Her plan `a N + b P ≥ q D` ve `P ≥ cheapest(N)` koşullarını sağlar. Sınırlı arz korunarak `cheapest(N)` fiyat sırasındaki en ucuz `N` çubuğun maliyetidir. Her stok sırası diliminde bu fonksiyon artan doğrusal, kapasite alt sınırı azalan doğrusaldır. Kesişimin iki bitişik tamsayısı dilime sıkıştırılarak minimum bulunur. Bar sayısı her bar en az bir parça içerdiği için toplam talep adedini aşamaz. Malzemeler arası toplama, stok ikamesi bulunmadığından güvenlidir.

Üretici yalnız ilişkileri verir. Bağımsız denetleyici kanonik hash'i ve her bir stok eşitliğini doğrular, tamsayı minimumunu yeniden hesaplar. Diğer sertifikalar ve tam leksikografik konumlar aynı kurallarla doğrulanır. `stocks200cost` için `C = 357000 + 997 c` ve en küçük 7.288 çubuklu maliyet 990.736. Daha az çubukla kapasite eşitsizliği, daha çok çubukla en ucuz satın alma maliyeti 990.736'yı aşar. Bu sınır, bağımsız geçerli 990.736 planıyla birleşince ilk amaç kapanır. Kalan amaçlar için `GLOBAL_OPTIMAL` yetkisi vermez.

Devredilmiş cgroup v2, canlı Clerk ve korumalı gözlemlenebilirlik [ayrı staging kapılarında](STAGING_RELEASE_GATES.md) kalır.
