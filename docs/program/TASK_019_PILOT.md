# TASK 019 · Endüstriyel yerel pilot ve ticari sınırlar

## Yerel doğrulama

Pilot, sentetik endüstriyel verilerle Clerk Development, gerçek API, Worker ve izole MongoDB replica set üzerinden çalışır. 46 iş akışı, 85 tarayıcı kontrolü, 54 bağımsız replay, 36 P02 karşılaştırması ve F12-1'in 50.000 fiziksel parçasını korur. İlk yönlendirme, stok, üretim, sipariş, sayaç ve sonucu aynı iş kimliğinde bağlar. Kilitli motorun yerel seçimi ayrı bir konfigürasyondur. Pilot bittiğinde geçici Clerk kimlikleri, veritabanı ve job cgroup süreçleri doğrulanarak kapatılır.

| Rol | Yetkili işlem | Olumsuz kontrol |
|---|---|---|
| Sahip | Organizasyon ve rol yönetimi | Yabancı tenant reddi |
| Planlama yöneticisi | Proje, optimizasyon, stok ve maliyet görünümü | Takım rolü atama yetkisi yok |
| Planlamacı | Proje ve optimizasyon | Maliyet ve stok değişikliği kapalı |
| Envanter yöneticisi | Lot ve stok, üretim için mevcut malzeme yetkileri | Finans ve yeni iş gönderimi kapalı |
| Operatör | Yetkili iş ve planı okuyabilir | Mevcut rol için stok mutasyonu kapalı |
| Finansal kullanıcı | Maliyet ve ölçülen kullanım | Proje ve stok mutasyonu kapalı |
| Görüntüleyici | Yetkili içerik | Finans ve yazma kapalı. Üyelik iptali sonraki istekte uygulanır. |

Ölçülen kullanım, Worker süpervizyonuna ait ayrılan GiB-zaman, örneklenmiş gerçek bellek, CPU ve mantıksal depolama verisini ayırır. Dönem kapanışı mevcut muhasebe tanımıyla hesaplanır. Eksik değerler eksik olarak gösterilir. Yerel ödemesiz olay günlüğü bir finansal işlem ya da plan tahsisi yapmaz.

## Ticari işletim

- Onboarding için çalışma alanı sahibi, izinli kullanıcı listesi, sentetik örnek önceleme, sınırlı rol ataması ve plan kotası teyidi. Veri aktarımı öncesinde örnek şema, maskeleme, birim/para birimi, lot ve sipariş revizyonu kontrolü.
- Pilot operatörü aynı girdide ilk doğrulanmış plan, işin terminal süresi, stok farkı, kesim doğruluğu, dosya revizyonu ve kısmi üretim sürecini kaydeder. Sentetik kazanç, müşteri tasarrufu veya fatura olarak gösterilmez.
- Destek triage iş kimliği ve ortamı alır. Gerçek girdi ve kimlik bilgileri paylaşılmadan servis durumu incelenir. Veri doğruluğu, izolasyon veya sızıntı işareti geçişi durdurur. Etkilenen iş idempotent olarak tekrar değerlendirilir.
- Taslak hedefler, ≤30 saniye bütçeli sentetik işlerde kuyruk dahil p95 ≤60 saniye, RPO ≤1 saat ve RTO ≤30 dakika. Gerçek hacim, yetkili harici receiver ve denetlenmiş tatbikat SLA için önkoşuldur.
- Kapsam 1D düz kesim, en fazla 2.000 parça satırı, lot/kota, malzeme, kerf/trim, fire ve kullanılabilir artık. 2D, açılı kesim ve dış ERP entegrasyonu yok.
- Tenant dışa aktarımı veya silme talebi, sahip doğrulaması ve veri saklama gereksinimleriyle manuel teyit edilir. Önce kapsam ve yetki, ardından güvenli teslim ya da imzalı silme prosedürü. Otomatik tüm-tenant silme ucu yok.
- Müşteri UAT için ortam sahibi amaç ve veri kapsamını onaylar. Operatör iş akışını, bağımsız inceleyen fiziksel replay ve finansal görünürlüğü, ürün sahibi destek ve geri dönüşü onaylar.
