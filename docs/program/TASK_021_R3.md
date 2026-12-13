# TASK 021-R3 · Birleşik arama ve kanıt koruma

## Karar

S kaynağı `2d4bea5e3b84f7532639df7c54c79a2d0b0badf3`. T yalnızca yönetilmeyen yerel ortamda `LINEAROPT_EXACT_RESEARCH_MODE=k-021-r3-v1` ile seçilir. A varsayılan kalır. Üretim NO-GO, TASK 020 ertelendi. [Ön kayıt](TASK_021_R3_PROTOCOL.md) uyarınca geliştirme iki Q2 turu ile sınırlandı. Matris SHA-256 `54a8fd8cde5beeff51adcad71c6296fe65dfbd702ea14f394ca3f64144e9d552`. Sonuçlar açılınca bu adayın kodu, iş tavanları ve eşikler sabit kalır.

## İş başına kurallar

* Tam dolumda sınıfın boyutu ve kardinalitesi, yarım toplam araması ile erişilebilirlik tablosu arasındaki seçimi belirler. Yakın dolum sıralı adaylar üzerinden çalışır. Sınıf bazında kalan iş paylaştırılır. Kısmi satırlar özgün kod adetleri ve stok kotalarından düşülür. Geri alma yalnızca bu işlem içindedir. Alt problemin başarısızlığı veya alt sınırı ana probleme taşınmaz.
* Kısa satın alma politikası istenen süreden hesaplanır. Kalan süre yerel sert tavanı belirler. Tam fiyatlanmış tur ile geçerli kolonlar ayrı tutulur. Fiyatlama ve kısıtlı tamsayı modeli kendi başına küresel kanıt vermez. Tüm bileşenler birleşip fiziksel denetimden geçince tam anahtar karşılaştırılır. Atomik ara kayıt yalnızca bu aşamaya ulaşan planları korur. Yerel çözücü içinde kesilen iş ve henüz yazılmamış aday kapsam dışıdır. Hub kurtarmada planı tekrar doğrular. İptal ve sahiplik denetimleri geçerlidir.
* Doğrulanan tam anahtar ancak iyileşir. Kanıtlanmış optimum öneki çürüten plan çıktığında kabul durur. Koşullu tanık aynı problem, amaç ve doğrulanmış önek için yeniden denetlenir. 16 sertifika kapısında son işlem için bir yer ayrılır. Q3 nominal arama içinde kalır. Destek değişimleri önceki düzeyleri korumalıdır.
* `linux-mm/v2` ölçümünde `peak_rss_bytes` geçerli adres alanının VmHWM değeridir. Çekirdeğin ru_maxrss değeri, VmRSS, başlatan sürecin değerleri ve PID başlangıç anı ayrı tutulur. Elde edilemeyen değer bilinmez. Dış örnekleme anlık süreç ağacını eksik gözleyebilir. Cgroup zirvesi konteyner ömrüne aittir. 256 MiB kapısı değişmedi.

## Kanıt dizini

Masaüstündeki `LinearOpt_TASK021_R3_` önekli teslimde `Frozen_Qualification_Matrix.json` giriş taahhüdünü, `Causal_Analysis.json` ve `Ablation_Results.json` geliştirme deneylerini, `Support_Qualification.json` desen aralıklarını, `Acceptance_Ledger.json` ölçülen kapıları içerir. `FINAL_Report.tr.md`, `Engineering_Report.tr.md` ve `Engine_Decision.tr.md` karar ve kısıtları özetler. `Evidence.zip` ve `Evidence.sha256` kaynak kimliği, ham koşular, bağımsız denetim, test ve bütünlük kayıtlarını bağlar. Bu dizin dondurma anındaki kapsamı tanımlar. Sonuçların yetkili kaydı kabul defteridir.
