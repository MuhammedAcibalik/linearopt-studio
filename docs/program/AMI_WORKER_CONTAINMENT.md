# Worker bellek yalıtımı ve kanıt dizini

23 Aralık 2026. **Yerel uygulama kontrolü PASS. Üretim NO-GO.** Geliştirme dalı `codex/mathematical-intelligence-1`. Nihai backend ağacı `0c2e86a6fe64cf5f6c164bd808ece3f8cd2dc0f0`.

## Karar

Önceki 54 ürün işinde işletim sistemi sınırı uygulanmadı. Yerel ortamda yazılabilir bir alt ağaç devredilmemişti. Önceki `auto` kararı, açıkça `cgroup` seçilmedikçe yerel Worker için bu eksikliği engel saymıyordu. İlk kontrol, eski kodun uygun yetki devri ve açık `cgroup` ayarıyla özgün altı senaryoyu geçebildiğini gösterdi.

Artık bağımsız uygulama Worker’ı ve API içindeki Worker, çekirdek sınaması başarısız olduğunda başlamaz. Geliştirme amaçlı süreç testlerinde açıkça seçilebilen `supervised` uygulama girişlerinde reddedilir. Yönetilen rol, canlı kimlik ayarı, kök dizin veya bellek sınırı yapılandırması varsa test kipine geçiş de reddedilir. API ayrı çalışıyorsa `WORKER_ENABLED=false` kullanılır.

Her iş için ayrı UUID ve inode kullanılır. Worker, süreci bağlar ve üyeliği doğrular. Bellek üst sınırı, sıfır swap, grup halinde OOM sonlandırması, işlem sayısı ve CPU kotası çekirdekten geri okunur. İş girdisi ve çözücüler bu kontrolden sonra yüklenir. Son ölçüm dahil herhangi bir zorunlu ölçüm geçersizse veya temizlik doğrulanamazsa çözücü sonucu yayımlanmaz. Eski kuşağın yazma yetkisi yoktur.

## Yerel doğrulama

Yalnız geçici, dış ağa kapalı bir Docker ortamı kullanıldı. Hizmet yöneticisinin ayırdığı alt ağaçta 4 vCPU, 9 GiB, sıfır swap ve tek iş parçacıklı sayısal kütüphaneler kullanıldı. Kontrol süreci UID 19027 ile ve etkin Linux yeteneği olmadan çalıştı. Ana cgroup hiyerarşisi salt okunurdu. Ayrı MongoDB 8.0.34 yalnız geri döngü adresinden erişilebilirdi. FastAPI imza sınaması geçici yerel RSA kimlikleri kullandı. Canlı sağlayıcı işlemi yapılmadı.

| Kapsam | Gözlenen sonuç |
|---|---|
| Normal API ve `python -m worker` | Gözlem kancası ve özel limit olmadan 1.792 MiB rezervasyonun tamamı sınır oldu. 92,97 MiB tepe ölçüldü. Küçük işin `GLOBAL_OPTIMAL` kanıtı MongoDB’den yeniden doğrulandı. Yerel hazır olma yanıtında `production_ready=false` kaldı. |
| Altı zorunlu senaryo | Bağımsız sağlıklı iş, gerçek çekirdek OOM, API iptali, zaman aşımı, sınırlı yeniden deneme ve supervisor ölümü sonrası eski kuşağın reddi geçti. 384 MiB’deki OOM yalnız ilgili iş grubunu sonlandırdı. API sağlıklı kaldı. Açık rezervasyon ve kabul kaydı kalmadı. |
| Çalışma sırasında sınır değişikliği | Yalnız ek sentetik işin limiti 384 MiB’den 320 MiB’ye indirildi. Worker `hard_isolation_unavailable` ile işi durdurdu. Kalıcı kayıtta yalnız hata durumu ve tanı kodu kaldı. |
| AMI ve geri dönüş | Sekiz motor kipinde HTTP, MongoDB, çözücü, bağımsız kanıt, okuyucu ve dışa aktarma denetimleri geçti. Tüm işlerde sınır etkindi. |
| İki ve dört çözücü | Her grupta sekiz iş geçti. 2.816 MiB ve 5.376 MiB limitlerinde görülen en yüksek kullanım sırasıyla 139,65 ve 259,07 MiB oldu. On altı işin altısında küresel optimum kanıtlandı. Diğer onunda geçerli çözüm bulundu. OOM veya artık süreç görülmedi. |

İlk ek sınır değişikliği kontrolü hata kaydının boş olmasını beklediği için başarısız oldu. `JobStore.fail` bir hata nesnesi saklar. Kontrol artık bu nesnenin tamamını, boşta kalan süreç sayısını ve başarısız yalıtım ölçümünü doğruluyor. Özgün altı senaryo aynı koşullarla korundu.

## Eşzamanlı temizlik

Ara sürümde dört çözücülü bir iş `orphan_cleanup_incomplete` ile durdu. Süreç ve çözücü kayıtlarında iki artık süreç sayacı da sıfırdı. Çıkış kodu sıfırdı ve çekirdek OOM kaydetmemişti. Rezervasyonun silindiği doğrulanamadığı için yayın engellenmişti. Kayıt, eşzamanlı iki yazmadan hangisinin önce bittiğini göstermiyor.

Gerçek MongoDB’de aynı kayıt okunduktan sonra iki ayrı sıra tekrarlandı. Başka bir temizleyici tamamlanmış işi pasif hale getirdiğinde veya aynı rezervasyon zaten kaldırıldığında eski kayıtla koşullu silme başarısız oluyordu. İki durum da düzeltme öncesi testte üretildi. Yeni koşul yalnız aynı kaydı ve onun tanımlı pasif biçimini kabul eder. Daha önce silinmiş bir iş için aynı kaynak alanında yokluk doğrulanır. Sahip, PID, başlangıç, ad alanı veya cgroup kimliği değişmişse işlem reddedilir. Kaynak alanı bütünüyle kayıpsa yayın engellenir. Etkin işin ilk temizliğini kendi gözetmeni tamamlar. Artık süreç ile doğrulanamayan rezervasyon ayrı hata kodları taşır.

## Kanıtlar ve sınırlar

- Aynı 285 backend dosyası üzerinde kısa test grubunda 163 test ve 7 alt test, AMI geri dönüşünde 1 test, iki portföy tipinde 2 test geçti. Toplam 166 test geçti, başarısız veya atlanan test yok. Gerçek çekirdek sınaması bu sayının dışındadır. Starlette test istemcisi kullanım dışı kalacak bir bağımlılık için uyarı verdi.
- [Çekirdek ve uygulama makbuzu](../profiles/ami-worker-containment.json) ve [işletim adımları](../OPERATIONS_RUNBOOK.md#supported-hard-isolation-runtime). Yetki devredilen ortamda `python backend/scripts/staging_containment.py --output /tmp/application-containment.json` çalıştırılır. Özel çıktılar depo dışında tutulur.
- [Özgün yeterlilik](AMI_QUALIFICATION_RECHECK.md) `d9e5711aec1e4a722f5854dc049720258284e7ca` sürümüne aittir. Bağımsız doğrulayıcı 104.645 dosyanın arşivle eşitliğini, seri yürütmeyi ve 38/38 PASS sonucunu doğruladı. Optimizasyon ağacı her iki sürümde de `98a615ad57a44a15140ced7302dbf5f07f2c9dcf`. Kabul defteri SHA-256 değeri `24c8fbe91f66efa44c69b39fa8905885de1142d164eb5a003d8f19bff56b21ba`.
- Ayrı Masaüstü eki `LinearOpt_AMI_Worker_Yalitimi_20261223` komutları, ham makbuzları, önceki denemeleri ve doğrulayıcıyı içerir. Bu değişiklik için uzun matematik serisi, Clerk tarayıcı serisi ve bir saatlik yük deneyi çalıştırılmadı. Eski 54 kaydın yalıtım durumu değiştirilmedi.
- [Korunan staging](../STAGING_RELEASE_GATES.md), hedef altyapıda yetki devri, uzun yük deneyi ve üretim incelemesi bekliyor. A varsayılan, R3 referans, Exact Support OPEN ve TASK 020 ertelenmiş durumda.
