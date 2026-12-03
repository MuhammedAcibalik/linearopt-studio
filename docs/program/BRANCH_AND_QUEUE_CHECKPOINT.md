# Araştırma ağacı ve Development kuyruk kabulü

## 016A/C — Dala özgü fiyatlandırma

Aynı stok kimliği için görülen desenler bir trie’de ayrı tutulur. Orijinal parça sayımlarının öneki görülen desenlerden ayrıldığında, durum aynı katman, yük ve gerekliyse parça adedinde birleşir. Hiçbir aktif desen eksik kolon fiyatına katılmaz. Tamsayı işaretli değerler, sonlu talep ve kardinalite korunur. Kesilen fiyatlandırma açık düğüm bırakır.

Dallanma tek bir orijinal desenin tamsayı tekrar aralığını (x \le t) ve (x \ge t+1) olarak böler. Kısıtlı master her dalın alt ve üst tekrar sınırlarını uygular. Eksik kolonlar her düğümde yeniden fiyatlanır. Çözüm, doğrulanmış en iyi adayı ve açık düğüm sayısını verir. Native LP infeasibility veya kaynak sınırı tek başına kapatma nedeni olmaz. Çevrimdışı araştırma 24 parça türü, 12 stok türü, 32 düğüm ve var olan kolon/iş sınırları içinde çalışır.

Her dal yüzünde tek native HiGHS master kurulur. Talep ve sonlu arz satırları korunurken yalnız yeni sütunlar eklenir. Karşılanmamış talep sıfıra inince yapay sütunlar sıfıra sabitlenir ve satın alma hedefi çözülür. Kardeş dallar yeni sınırlar ile ayrı master kurar. Native sonuçların kanıt değeri değişmez. Sütun fiyatlandırması ile bağımsız ağaç tekrar yürütme yükü endüstriyel kabul kapsamındadır.

Yerel `k-unified-v1` artık araması, aynı satın alma yüzündeki iki çubuğun tek parça takasını genişliğe göre arar. Toplam boşluk sabittir. Tek kullanılabilir artığın kalabildiği bölgelerde kazanım uç genişlikte en büyüktür. İki artığın eşiği geçtiği bölgede kerf çıkarıldıktan sonraki toplam sabittir. İki uç ve varsa bu aralıktan bir genişlik, seçilen sol parça için bütün sağ genişliklerin en iyi değerini temsil eder. Tek yönlü aktarma için parça sayısı sınırı ayrıca uygulanır. Seçilen plan Hub’da bağımsız fiziksel kontrolden ve aynı kanıt önekinden geçer.

## 016D — Bağımsız birincil amaç tanığı

`branch-price-primary/v1` kanonik hash, birinci amaç ve tam bölünme ağacını taşır. Ağaçta bağlayıcı bir solver alt sınırı yoktur. Bağımsız okuyucu üreticinin trie’sini kullanmadan bütün kabul edilen orijinal desenleri sayar ve dal aralıklarını tekrar kurar.

Her stok için z ≥ 0 sonlu arz cezası, y parça katsayısı ve q pozitif ölçek olsun. Desenin tam azaltılmış maliyeti r = q·c + z − y·a. Sabit talep eşitliğini toplayınca q·maliyet = y·D − z·kullanılan_stok + Σ r·x. Sonlu stok cezasında kapasiteyi kullanmak ve her aralığa r işaretine uygun uçtan değer vermek güvenli bir alt sınırdır. Yapısal yaprak ancak zorunlu alt tekrarların talep veya stok sınırını aştığı bağımsız hesapla kapanır. Diğer yaprakların en küçük tamsayı alt sınırı tüm ağacı kapsar. Döngü, eksik/kopya düğüm, geçersiz desen, çakışan bölünme, sahte yapısal çelişki ve çalışma sınırı doğrulanır.

Ağaç yalnız birinci satın alma hedefi için kanıt üretir. Okuyucu sürümlüdür. Çevrimdışı yazıcı yalnız frontier kapanırsa tanık önerir. Ürün akışı için otomatik ağaç yazımı ve endüstriyel ölçek kabulü açıktır. Rollback, yazıcıyı kapatırken yayımlanan biçimleri okuyabilen doğrulayıcıyı korumalıdır.

## 017A — Aday sıralaması

Mevcut sınırlı bekleme penceresinde bir kiracının sıraya eklenen her adayı sonraki sıralamada geçici yüküne sayılır. Öncelik ve sunucu kuyruğuna dayanan teslim sırası korunur. Bu sıralama sahiplik veya kaynak rezervasyonu vermez. JobStore’un tenant/generation/UUID CAS koşulları ve finansal alanları taşımayan projeksiyon yürürlükte kalır. Gerçek MongoDB testinde iki farklı kiracının 100 claim yarışında tek kazanan, temiz kotanın iadesi ve eski yazının reddi doğrulandı. Tüm kuyruk üzerinde aç kalmama, sağlayıcı kapasite makbuzu ve korumalı yük kabulü açık.

Kaynak rezervasyonunda tekrar yalnız aynı bekleyen kaynak niyetini onaylar. Süreç kimliği ve PID ad alanı sınırı hem bağlama hem kaldırmada doğrulanır. İlk kök süreç kimliği, emekliye ayrılmış ya da farklı bir rezervasyonla değiştirilemez. Ölü sahip temizliği ve aktif sahibin kapasitesinin iadesi okunan rezervasyonun tam CAS eşleşmesini gerektirir. Bu yerel güvence sağlayıcı seviyesinde global rezervasyon veya korumalı kapasite makbuzu sağlamaz.

## 017 — Geniş maliyet öncelikli modellerde CG

Genişliği fiziksel sınıf eşlemesinden sonra korunan maliyet öncelikli modeller, birleşik araştırma kipinde tamamlanmış fiyatlandırma turlarıyla ilerler. Tur sayısı, süreç açılış gecikmesinden önceki iş bütçesinden hesaplanır. Her fiyatlama mevcut tamsayı çekirdeğinin iş sınırını ve duvar süresini kullanır. HiGHS simplex iterasyon sınırı ve kısıtlı master düğüm sınırı gerçek zaman sınırına eklenir. Son üç tamamlanmış LP çözümünden yuvarlama ve stok düzeltmesi denenir. Fiziksel olarak denetlenen tam leksikografik anahtar, en iyi planı korur. Hub yayımlanmadan önce özgün parça kodları ve geometri üzerinde bağımsız doğrulamayı yürütür. LP değerleri tanı bilgisi olarak kalır ve mevcut bağımsız sertifika okuyucuları kanıt kararını verir.

Arc-flow tekrar oynatımı tükenen çıkış aralıklarını bir kez geçer. Branch fiyatlandırması değişmez ortak yol öneklerini saklar ve native master yalnız eklenen kolonların sınırlarını yeniden kurar. Aynı düğüm, kapasite ve kaynak üst sınırları geçerlidir. Endüstriyel frontier, geniş kanıt ağacı tekrar oynatımı ve korumalı kabul ayrı kapılardır.

## 017 — Ortak master, kesin pricing ve sıkıştırılmış kanıt

Branch-and-price araştırması 24 parça türü, 12 stok türü, 32 düğüm ve mevcut kolon, pricing ve master tur sınırlarında çalışır. Her dalın değişen tekrar aralıkları ortak HiGHS modeline uygulanır. Bir dalın aralığı sonraki dala taşınmadan önce geri alınır. Fiyatlandırma özgün kodları, ölçeklenmiş kapasiteyi, bağlayıcı parça sayısını ve eşdeğer dışlama soneklerini kullanır. Bir stok için en iyi eksik kolonun yanında aynı tam fiyatlandırmadan aday olan birkaç sütun eklenebilir. Tamamlanmamış fiyatlandırma dalı kapatamaz. Kısıtlı tamsayı çözümü yalnız bağımsız fiziksel kontrolden sonra aday defterine girer. Native master, havuzda yer alan doğrulanmış başlangıç tekrarlarıyla beslenebilir. Büyük fiziksel çokluklarda düğüm sınırı altında ayrılan toparlama süresi mevcut duvar bütçesinden gelir.

`branch-price-primary/v2` yaprağında ölçekli tamsayı dual, sonlu arz cezaları ve negatif indirgenmiş maliyet istisnaları bulunur. Okuyucu üreticinin trie’sinden bağımsız bir sonek üst sınırı ile bütün diğer negatif kolon olasılıklarını eler. Dal aralıklarını ve istisnaları özgün kanonik kodlardan doğrular. Alt sınır uygun satın alma bedellerinin ortak bölenine yukarı yuvarlanır. Ağaç yalnız birinci satın alma amacını kapsar. Tam fiyatlanmış kök, alt dallar açıkken tek yapraklı bağımsız alt sınır tanığı verebilir. `v1` okuyucusu kendi arama ve hesaplama sözleşmesini sürdürür.

`support-count-prefix/v1`, önceden kanıtlanan çubuk sayısından desen sayısına koşullu bir alt sınır üretir. Bir desenin tekrar sayısı stok kotası ve görünebilen kodların talebiyle sınırlıdır. Düşük talepli kodları kapsayan desenler, genel tekrar bütçesinde ek kısıt oluşturur. Okuyucu koşullu sınırı ancak kanıtlı amaç önekiyle kabul eder. Yeni araştırma yolları saha portföyü sıralamasını değiştirmez.
