# TASK 018-P04 deney protokolü

P03 kaynak SHA `9e94304062efda9cff85574527474c850739ec87` ve ağaç `5e3848f66456964d887251a7190c97c9f50d40e3`. Mevcut P02 ve P03 vaka dosyalarının SHA-256 değerleri sırasıyla `158d184fab2f2ee30cab2426e772666e9e5fc45b7634f32c4dafb28c80ab73f9` ve `59a5a8dda7897ca9b1b39dfbd4125e3d88c0e01864a2e7dcdf0fa4f800499414`. Yeni üç geliştirme ve dört held-out vaka dosyası `fb3babad4e01d68381f3202b8aec86c4f1a4bdfc19909befa0d30a4ec5feccbc`. Matrisler algoritma ayarlamasından önce sabitlendi.

A dondurulmuş P02-R, B dondurulmuş P03, C P04, U yalnız birleşik Exact kontrolüdür. Beş tekrar, değişen A/B ve B/A sırası, 8/10/15 F12 ve 30/120 ölçek bütçeleri kullanılır. stocks200cost referansında P02-R üzerindeki önceki birleşik Exact opt-in kullanılır. Ek ablation kolları ilk plan, bağımsız erken kanıt, yönlendirme ve seyrek taşımanın katkılarını ayırır. Profiler sonuçları tanısal değerlendirilir.

Aynı Linux VM, 4 vCPU, 9 GiB cgroup v2 ve sıfır swap. Her ölçüm yeni Python sürecindedir. Worker duvar süresi, Hub duvar süresi ve gerçek HTTP terminali ayrı tutulur. Turnuva sırası, ham başarısızlıklar, kanonik hash, tam amaç vektörü, kanıt öneki ve kaynak sayaçları saklanır. Farklı vektör ya da kapsamda hız karşılaştırması kabul sayılmaz.

Arşivde P03 mill adayının Hub'a ulaşması 4,802 s, kararlı Exact beklemesinin bitmesi 29,514 s idi. 50 ms'lik çalışan kanıt probu mevcut ilk tanıkları kontrol ediyordu. Sonlandırma sırasında kullanılan Farley ve koşullu satın alma tanıkları bu probun kapsamı dışındaydı. stocks200cost ilk planının 29,474 s ölçümünde Exact mailbox aktarımı yaklaşık 51 ms idi. İlk adayın neden oluşmadığı taze kurucu iziyle incelenecektir.

Araştırma hedefi kaçırılırsa ölçülen sonuç korunur. Varsayılan Exact, P03, 2.000 satırlık ürün sözleşmesi ve mevcut kaynak eşikleri programın koruma kapılarıdır.
