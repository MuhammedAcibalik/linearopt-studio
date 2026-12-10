# TASK 019 · Kurumsal ve ticari yeterlilik

Taban **bea8a84703bdde1b2eeb95dc9dcac6b36e334290**, Git tree **c9953c411ab62a358166360894244c747fcd19fc**. Matematiksel aday **7142471d5cbe0d201e6404fcccdb589efdb610f5**, aday tree **4cee669b0f153fbdd8e82451301d95a7fc67221a**. TASK 017'nin özgün 23 PASS / 15 BLOCKED durumu, P06-R arşiv kimlikleri ve test tavanları [kabul tabanında](TASK_019_ACCEPTANCE_BASE.json) sabittir. Bu kayıt bir TASK 019 geçiş makbuzu değildir.

| Alan | Otorite ve işlem sınırı | Başlangıç durumu |
|---|---|---|
| Kimlik ve tenant | Clerk imzalı oturum, uygulama profili, `access.organization` ve `core.Repo`. Üyelik kararı MongoDB organizasyon CAS, davet görünümü tekrar oynatılabilir. | Yerel geçmiş kanıtı var. Gerçek MFA, aktif sağlayıcı iptali ve bağımsız inceleme ayrı. |
| Organizasyon ve üyelik | `organization_store`, yetki revizyonu ve organizasyon roster'ı. Davet kabulü plan üye sayısını yeniden denetler. | Mevcut. Limit ve rol değişikliği yarışları yeni aday için yeniden doğrulanır. |
| Proje ve malzeme | `project_store` işlem niyeti ve kota, malzeme sürümü ve maliyet sunum izin listesi. | Mevcut. Geçmiş projelerin veya fiyatların silinmesi kapsam dışı. |
| Sipariş, stok ve üretim | `inventory`, bölümlü stok günlüğü, sipariş revizyonu ve işin doğrulanmış sonuç revizyonu. Durum değişikliği idempotency anahtarı ve stok revizyonu ile. | Mevcut. Handoff, tüketim ve üretim aynı fiziksel planı kullanır. |
| İş, admission ve Worker | `job_store` niyet ve tenant kotası. `worker_resources` kaynak alanı CAS. Lease, generation ve execution id yayın için zorunlu. | Mevcut. Yerel yarış makbuzu, korumalı fiziksel kapasite kanıtından ayrı. |
| Kullanım ve ticari yetki | `policy.PLANS`, fenced job attempt makbuzları, `usage_accounting` dönem kapanışı, `billing_sandbox` imzalı yerel olay günlüğü. | Plan otoritesi mevcut. Sağlayıcı sandbox ve satış fiyatı yetki bekliyor. |
| Çıktı ve audit | `presentation`, yetkili desen sayfası, CSV/XLSX/PDF, audit olayları. | Mevcut P05 sözleşmesi. Audit ve izleme olayları müşteri içeriği taşımaz. |
| Dayanıklılık ve kurtarma | `disaster_recovery`, `recovery_integrity`, Prometheus ve stage harness. | Yerel protokol mevcut. Harici receiver, KMS ve offsite kabulü ayrı. |

## Sabit sınırlar

- P06-R yerel seçimi `k-p06-r-v1`; aday uygunluğu varsayılan aktivasyon izni değildir. Başlangıç, varsayılan mod ve managed/live korumaları sabit.
- Sonuç iş durumu, fiziksel doğrulama ve bağımsız kanıtı ayrı gösterir. ProofWork, kanonik anlam ve kaynak eşikleri sabit.
- TASK 017/018 makbuzları kendi SHA'larında kalır. A–G aşamalarının sonuçları ayrı bir TASK 019 defterinde nihai SHA ile bağlanır.
- Üretim, staging tetikleme, harici receiver/KMS, gerçek ödeme ve 3.600 s dayanıklılık kapsamı yetkili kabul bekler.

