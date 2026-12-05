# TASK 018-P03 dondurulmuş profil

P02-R kaynak ağacı `f9eafd3118fe06c80cf1321bf65c3e156255a34f` üzerinde dört vCPU, 9 GiB cgroup v2 ve sıfır swap ile ölçüldü. İki ölçüm aynı sabit problem, mod ve süreyi kullandı. Bir tanısal geçişte ayrıca Python allocation ve çağrı profili alındı. Birleştirilmiş 49 vakalık matrisin SHA-256 değeri `59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414`.

| Vaka | Bütçe | Doğrulanmış stok / alt sınır | Hub A1 / A2 (s) | İlk plan A1 / A2 (ms) | Hub ve çocuk CPU A1 / A2 (s) | Hub ve en büyük çocuk RSS A1 (MiB) |
| --- | ---: | --- | --- | --- | --- | --- |
| F12-1 | 8 s | 13.889 / 13.845 | 8,457 / 8,412 | 20,2 / 20,2 | 9,646 / 9,600 | 70,36 / 125,80 |
| F12-2 | 10 s | 21.819 / 21.732 | 2,143 / 2,163 | 59,1 / 61,5 | 3,463 / 3,483 | 78,12 / 140,31 |
| F12-3 | 15 s | 17.106 / 16.981 | 2,619 / 2,682 | 192,7 / 200,4 | 4,514 / 4,516 | 102,71 / 173,79 |

Üç vakada da gerçek Column Generation 4/5/4 fiziksel satıra indi. Tek LP ve tek fiyatlandırma çağrısıyla 13/17/15 kolon oluştu. Tamsayılı master 4,8/6,1/3,2 ms sürdü. OR-Tools ve HiGHS genel adaptörü kod düzeyinde uyumluluk sınırına takıldı. Exact, F12-1'de 294.608 düğümün ardından süre sınırına ulaştı. 6,16 saniye desen üretimine gitti. F12-2 ve F12-3 arama durumu/derinlik bütçesine ulaştı. Aday doğrulaması, yayımlanabilir geometri ve kanıt makbuzu ayrı aşamalardır.

Ayrı tanısal koşuda Python tepe tahsisi 28,1/35,3/58,9 MiB idi. En geniş vakada yoğun desenin yayımlanması ve adayın fiziksel kontrolü tanısal profilde belirginleşti. Bu araçların ek yükü nedeniyle tanısal süreler hız karşılaştırmasında kullanılmaz. Kapsayıcı servis tepe belleği 342,8 MiB ve swap 0 bayt ölçüldü. Bu değer süreç RSS sütunundan farklı bir ölçümdür.

F12 vakalarının ham parça uzunluğu sırasıyla 600/500/300 mm'nin katlarıdır. Kerf ve trim ile birlikte mümkün olan tek çubuk ham yükünü üstten sınırlamak araştırmanın ilk hipotezidir. Matematiksel tanık ile fiziksel plan karşılaştırması sonraki aşamada ayrı doğrulanacaktır.
