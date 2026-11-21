# TASK 007 — Aylık kapasite ve maliyet modeli

21 Kasım 2026 · USD · 730 saat · Vergi, indirim ve taahhüt hariç. Örnek liste fiyatı bazları Cloud Run Tier 1, ABD Doğu Fargate, Vercel iad1. Uygulama ve Atlas bölgesi için kullanıcı onayı gerekli. Aşağıdaki tutarlar yayımlanmış fiyatlardan hesaplanan **kısmi bütçe**, bölgesel teklif ve canlı ölçüm açık. Worker maliyetleri yalnızca aday izolasyon mimarisini karşılaştırır.

## Ölçülen iş profilleri

| Makbuz ve sentetik iş | Duvar (sn) | CPU (sn) | Sonuç ve kaynak gözlemi |
| --- | ---: | ---: | --- |
| 006B, 600×100.000, 120 sn Hub | 15,365 | 17,73 solver toplamı | Aynı ailede Exact/HiGHS/CG CPU ≈3,55/0,65/13,54 sn. CG ≈121,7 MiB RSS. Bu sürüm daha kısa fakat farklı, daha zayıf incumbent. 768 MiB direct Exact genişlemesini bounded state ile düzeltmişti. |
| 006C, 600×100.000, 120 sn | 64,782 | 67,35 solver toplamı | CG ≈63,09 CPU sn ve 397,9 MiB RSS. 35.147 incumbent ve 34.941 ilk hedef sertifikalı alt sınır. |
| 006C, sonlu 600×100.000, 5 sn | 4,918 | solver süreçleri çalıştı | 49.760 stok kanıtlı; 006D ikinci hedefi de kapattı. |
| 006D, sonlu 600×100.000, 5 sn | 0,850 | 0,699 | İki hedef kanıtlı, solver child açılmadı. Ağaç RSS 66,3 MiB. |
| 006D, 600×100.000, 5 sn | 5,253 | 8,934 | Görece kısa, yalnız fizibilite; ağaç RSS 394,2 MiB. |
| 006D, 300×50.000, 30 sn, medyan | 31,278 | 55,358 | Ağaç RSS 322,4 MiB; CG RSS 143,0 MiB. |
| 006D, 600×100.000, 120 sn | 58,883 | 64,157 | Ağaç RSS 474,6 MiB; CG ≈56,73 CPU sn ve 393,1 MiB. 35.147 / 34.941, %0,5861 açık. |

006B/006C CPU toplamı solver kapsamındadır. 006D kapalı iş profili cgroup CPU’sunu içerir. Maliyet karışımı yalnızca son dört 006D ölçümünü kullanır. 006B→006D iş kalitesi ve kaynak farkı, 15 saniyelik eski ölçümün güncel kapasite modeli olarak kullanılamayacağını gösterir. Dört solver için mevcut admission üst rezervasyonu 5.376 MiB/4 CPU, üç solver için 3.840 MiB/3 CPU. Host/supervisor ve RAM-backed tmpfs payı ile 4 vCPU/8 GiB başlangıç test boyutu. 1.800×200.000 karma malzeme kıyası açık ölçüm maddesi. [006B ölçümleri](profiles/task006b-exact-engine.json) · [006C ölçümleri](profiles/task006c-certified-gap.json) · [006D ölçümleri](profiles/task006d-conditional-certification.json)

## Üç talep senaryosu

| Aylık girdi / kapasite | Küçük ticari açılış | Orta büyüme | Yüksek eşzamanlılık |
| --- | ---: | ---: | ---: |
| İş ve ortalama deneme varsayımı | 1.000 × 1 | 10.000 × 1 | 60.000 × 1 |
| Karışım, 006D satır sırası | %60 / 25 / 10 / 5 | %40 / 30 / 20 / 10 | %20 / 30 / 30 / 20 |
| İş CPU-sn ortalaması / ay CPU-saat | 11,40 / 3,17 | 20,45 / 56,80 | 32,26 / 537,65 |
| İş duvar sn ortalaması / fatura sn | 7,90 / 60,45 | 14,06 / 60,90 | 22,91 / 61,80 |
| Bütün tenant’lar için eşzamanlı task hedefi | 2 | 8 | 40 |
| Worker bölgesel vCPU / GiB RAM tepe | 8 / 16 | 32 / 64 | 160 / 320 |
| API taban instance, her biri 1 vCPU / 1 GiB | 1 | 2 | 4 |
| CDN istek / transfer | 1 M / 100 GB | 8 M / 750 GB | 25 M / 3.000 GB |
| API internet egress / log ingest | 10 / 2 GiB | 120 / 20 GiB | 600 / 80 GiB |
| Prometheus örnek / Clerk MRU | 5 M / 1.000 | 50 M / 10.000 | 200 M / 60.000 |
| Atlas aktif disk / tutulan snapshot+PITR varsayımı | 10 / 20 GiB | 30 / 75 GiB | 120 / 300 GiB |
| Bağımsız şifreli offsite arşiv varsayımı | 10 GiB | 30 GiB | 120 GiB |

Peak task kotaları kapasite hedefidir. Ölçülen ortalama duvar ve 10 sn image pull/startup/cleanup ile ay ortalaması yaklaşık 0,007 / 0,092 / 0,751 concurrent task. Gerçek kotaları yoğun saatler, tenant burst, queue wait ve revizyon örtüşmesi belirler. Cloud Run Direct VPC, task bittikten sonra IP’yi yaklaşık 7 dk tutar. 10 iş/dk burst varsayımında, aktif task ve yaklaşık 70 bekleyen IP’ye ek olarak API ve revision payı gerekir. Kotaları ve subnet’i staging ölçümleriyle boyutlandır. [Direct VPC IP tahsisi](https://docs.cloud.google.com/run/docs/configuring/vpc-direct-vpc) · [Cloud Run kotaları](https://docs.cloud.google.com/run/quotas)

## Hesap

| USD/ay | Küçük | Orta | Yüksek |
| --- | ---: | ---: | ---: |
| Vercel Pro platform, 1 deploy seat | 20,00 | 20,00 | 20,00 |
| Vercel Flat Rate CDN seçilen aylık ek kademe | 0,00 | 20,00 | 100,00 |
| Clerk Pro, aylık ödeme ve MFA | 25,00 | 25,00 | 25,00 |
| Atlas Dedicated yayımlanan başlangıç compute | 58,40 | 58,40 | 58,40 |
| Cloud Run API taban compute | 52,56 | 105,12 | 210,24 |
| **Hesaplanabilen sabit ara toplam** | **155,96** | **228,52** | **413,64** |
| Cloud Run Jobs | 5,32 | 53,59 | 326,30 |
| Clerk 50.000 üzeri MRU | 0,00 | 0,00 | 200,00 |
| API örnek internet egress | 1,08 | 14,28 | 71,88 |
| Cloud Logging, ilk 50 GiB sonrası | 0,00 | 0,00 | 15,00 |
| Managed Prometheus | 0,30 | 3,00 | 12,00 |
| **Hesaplanabilen değişken ara toplam** | **6,70** | **70,87** | **625,18** |
| **Toplam hesaplanabilen kısım** | **162,66** | **299,39** | **1.038,82** |

1. **Vercel.** Yeni Pro takımlarda Flat Rate CDN varsayılan. Pro $20/ay ve $20 kullanım kredisi. 1 M/1 TB dâhil, 10 M/50 TB +$20, 50 M/50 TB +$100. Model krediyi sabit ücretten düşmez. Flex seçilirse CDN istek ve transfer ayrı ölçülür. iad1 marjinal $2/M ve $0,15/GB; ilgili takımın dâhil kota ve kredi uygulaması hesabında doğrulanmalı. Clerk relay gerçek DNS ve transferi CDN varsayımına sayılır; büyük iş sonuçları doğrudan API trafiği. [Pro plan](https://vercel.com/docs/plans/pro-plan) · [Flat Rate GA ve kademeler](https://vercel.com/changelog/flat-rate-cdn-is-now-ga-for-pro-teams) · [iad1 kullanım birimleri](https://vercel.com/docs/pricing/regional-pricing/iad1)
2. **Cloud Run.** Instance-based Tier 1 $0,000018/vCPU-sn ve $0,000002/GiB-sn. Çalışır API instance için `2.628.000 × (0,000018 + 0,000002) = $52,56`; taban üzerindeki ölçeklenme ayrı sayaç. Jobs 60 sn minimum ve ayrılan kaynağı faturalandırır. Varsayım `s = max(60, ceil(006D_duvar + 10))`, dört sınıfta 60, 60, 60, 69 sn. `s × (4 × 0,000018 + 8 × 0,000002)` iş başına $0,00528–$0,006072. Ölçülen CPU saniyesi kapasiteyi gösterir, provider faturasını ayrılan CPU ve bellek süresi belirler. Google compute ücretsiz kota ve kredileri düşülmedi. [Cloud Run fiyatı](https://cloud.google.com/run/pricing)
3. **Cold start, retry ve kapasite duyarlılığı.** 10 sn ek sürenin 30 sn’ye çıkmasıyla 30 sn iş ve uzun iş minimumu geçer. Ek aylık maliyet küçük/orta/yüksek için yaklaşık $0,11 / $2,11 / $24,29. Her %1 tam faturalı retry yaklaşık $0,05 / $0,54 / $3,26 ekler. İş kurtarma kararını Mongo JobStore verir. Bir iş 120 sn tam duvar + 10 sn overhead tüketirse yaklaşık $0,01144. Sıra, launch, image pull, import/JIT, verify ve cleanup P95/P99 ayrı kaydedilir.
4. **Karşılaştırılabilir Worker birim fiyatı.** Fargate Linux x86, ABD Doğu $0,000011244/vCPU-sn ve $0,000001235/GB-sn, 60 sn minimum; aynı fatura süresi varsayımıyla $0,00329–$0,00379/iş, ayda $3,32/$33,41/$203,41. Egress, private ağ, Batch/lease operasyonu ve şirketin istenen bölgesi bu kıyasa ek. Azure bölgesel vCPU-sn, GiB-sn ve workload profile listesiyle `çalışma_süresi × (4 × vCPU_fiyatı + 8 × GiB_fiyatı)`; profile, bölge, minimum ve take-or-pay koşulu onaylanmadan sayı varsayılmadı. [Fargate](https://aws.amazon.com/fargate/pricing/) · [Azure](https://azure.microsoft.com/en-us/pricing/details/container-apps/)
5. **Vercel Daemons karşı örneği.** iad1 $0,128/aktif CPU-saat ve $0,0106/GB-saat. 8 GiB instance başına aylık yaklaşık $61,90 bellek, üstüne iş başına `ölçülen CPU-sn × 0,128 / 3.600`. 2/4/10 sabit instance ile $123,81/$247,62/$619,04 bellek, CPU $0,41/$7,27/$68,82, kredi ve polling hariç. 4 instance Pro takım varsayılanını doldurur. 10 için kota gerekir ve orta/yüksek senaryonun 8/40 peak hedefini bu örnek karşılamaz. 8/40 sabit slot yalnız bellek için yaklaşık $495/$2.476, kota ve izolasyon hâlâ açık. [Daemon faturalama](https://vercel.com/docs/daemons/limits) · [Fluid iad1](https://vercel.com/docs/functions/usage-and-pricing)
6. **Clerk, telemetri ve transfer.** Aylık Pro $25, 50K MRU dâhil, sonraki 50K $0,02/MRU, MFA dâhil. Mongo kiracı roster modeli için Clerk B2B/SMS/add-on varsayılmadı. Log ilk 50 GiB/proje/ay, sonrası $0,50/GiB; uzun saklama $0,01/GiB-ay. İlk 50 milyar Prometheus örneği $0,06/M. Model API public egress’i ilk 1 GiB sonrasında $0,12/GiB ile hesaplar; onaylı hedef ve ağ tier’ına göre faturayı tekrar hesapla. [Clerk](https://clerk.com/pricing) · [Observability](https://cloud.google.com/products/observability/pricing) · [Ağ](https://cloud.google.com/vpc/network-pricing)

## Bölgesel teklif ve ölçüme bağlı ek tutarlar

- Atlas Dedicated başlangıç $0,08/saat × 730 = $58,40. Yüksek yazım, disk/IOPS ve bölgesel replica fiyatı için seçilen SKU’nun teklifini kullan. `ek aktif disk × disk fiyatı + tutulan incremental snapshot/oplog GiB × saklama fiyatı + offsite GiB × arşiv fiyatı + restore/export/egress` kalemleri açık. Veri tablo hacimleri boyutlandırma girdisi, Atlas fiyatı teklif. Staging’de ayrı cluster ve en az bir API taban instance, aynı liste başlangıçlarıyla **$110,96/ay** ek taban. Clerk/Vercel staging ve backup ayrı planlanır. [Atlas fiyatı](https://www.mongodb.com/pricing) · [Atlas backup](https://www.mongodb.com/docs/atlas/backup-restore-cluster/)
- Private endpoint/VPC, ingress/LB, NAT gerekirse sabit IP, origin relay transferi, registry, Secret Manager/KMS, bağımsız backup, DNS, harici uyarı ve uzun log retention ölçülüp eklenir. API minimumu recovery sürekliliğinin sabit bedeli; min’i düşürme kararı ancak onarım gecikmesi ve failover ölçümüyle alınabilir.
- Staging’de gerçek cold start, topology pool, p95/p99 job süresi, üst uç yanıt boyutu, retry oranı, IP ve provider quota, bölgesel faturalama ve egress kırılımı kaydedilir. Gerçek harcama, bütçe ve quota talepleri ayrı onay kapısında.
