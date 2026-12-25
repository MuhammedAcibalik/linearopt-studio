# Yerel LinearOpt Studio kurulumu ve doğrulama kaydı

25 Aralık 2026. Windows üzerinde Docker Desktop, WSL 2 ve mevcut Clerk Development oturumu kullanıldı. **Üretim NO-GO.** Varsayılan motor A, R3 referans ve araştırma seçimi değişmedi.

## Başlatma

`ami1` çalışma ağacında çalıştırın.

```powershell
powershell.exe -NonInteractive -File .\ops\local\Start-LinearOpt.ps1
```

`-CheckOnly` uygulama servislerini değiştirmeden aynı kaynak denetimini yapar. Adres [yerel çalışma alanı](http://127.0.0.1:3000/app/jobs). Port 3000 yalnız bu çalışma ağacının Vite sürecine aitse yeniden başlatılır. Dinleyicinin kaynağı doğrulanamazsa işlem durur.

Başlatıcı mevcut Windows geliştirme kurulumu için tasarlandı. Docker Desktop'ın Linux motoru, WSL dağıtımı `docker-desktop`, cgroup v2 ve cgroupfs sürücüsü gerekir. Kurulu Node 24.22.1, pnpm kilidiyle kurulmuş frontend bağımlılıkları, `linearoptstudio-dev-python:3.11.17` imajı, yerel Mongo konteyneri ve Development yapılandırma aracı kullanılır. Başlatıcı kimlik oluşturmaz. Kimlik bilgilerinin sağlanması mevcut `Configure-ClerkDev.ps1 -ApplyStored` aracına aittir. Worker'a Clerk anahtarı verilmez.

`%LOCALAPPDATA%\LinearOptStudio\runtime` altında ilk Compose dosyası `compose.pre-ami1.yml` olarak korunur. Yeni Compose dosyası aynı Mongo birimine bağlanır. Aktif iş varsa servisler geçirilmez. Docker Desktop yeniden başladıktan sonra komutu yeniden çalıştırmak devredilen kaynak grubunu hazırlar. Eski başlangıç komutu `start-frontend.ps1` de bu kuruluma yönlendirildi. Özgün giriş `start-frontend.pre-ami1.ps1` olarak saklandı.

## Teknik karar

Önceki düzende arayüz `0c6b282`, API ve Worker `2836c20` ağacından çalışıyordu. Eski API, doğrulanan bir sonuç için bile `result_revision` göndermiyordu. Bağımsız çözücü denemeleri görünürken plan gizleniyor ve arayüz matematiksel durumu belirsiz gösteriyordu.

- [Başlatıcı](../../ops/local/Start-LinearOpt.ps1) arayüz girdilerini, API ve Worker Python dosyalarını ve bağımlılık kayıtlarını birlikte tanımlar. API ve Worker aynı salt okunur backend kaynağına bağlanır. [Yerel sürüm kontrolü](../../backend/local_runtime.py) her süreçte kimliği hesaplar. Son 30 saniyede bildirim veren uyumsuz veya yalıtılmamış Worker varsa yerel hazır olma ve yeni iş kabulü durur. Önceki Worker kapandığında son bildiriminin süresi beklenir.
- Arayüz ilk açılışta yerel sürümle `/api/ready` yanıtını karşılaştırır. Sonuç sürümü eksik veya bozuksa ayrı uyarı gösterilir. İstemci sürüm uydurmaz. Desen ve çıktı erişimi, doğrulama, iş kimliği, girdi özeti ve revizyon kontrolleri korunur.
- [Kaynak grubu](../../ops/local/delegate.sh) toplam 4 CPU, 9 GiB, 512 süreç ve sıfır takasla sınırlıdır. Ana hiyerarşi salt okunur. Yalnız ayrılan alt ağaç yazılabilir. Worker UID 19027, etkin Linux yeteneği olmadan çalışır. İş başına gerçek sınır rezervasyonla eşleşmelidir. [Yalıtım kuralları](AMI_WORKER_CONTAINMENT.md) geçerlidir.

## Kanıt indeksi

| Denetim | Gözlenen sonuç |
|---|---|
| Kayıtlı büyük iş | Geçiş öncesi ve sonrasında BSON içeriği aynı. Deneme ve yürütme kuşağı 1. Yeniden çözüm yapılmadı. 10 fiziksel kontrol geçti. |
| Gerçek Chrome oturumu | Doğrulanmış 250.000 parça, 61.515 çubuk ve 2.561 desen. İkinci desen sayfası, geri dönüş ve yenileme doğrulandı. Sonuç `FEASIBLE_NOT_PROVEN`. |
| Tarayıcıdan indirilen çıktılar | CSV, XLSX ve 171 sayfalık PDF içinde aynı 6.649 kesim satırı. Dokuz fiziksel sütun kaydedilen planla aynı. |
| Yeni yerel iş | Gerçek arayüz → API → Mongo → Worker → arayüz. 40 parça, 5 çubuk, 3 desen. İlk amaç kanıtlı, ikinci amaç açık. 10 bağımsız fiziksel kontrol geçti. |
| Yeni işin çekirdek kaydı | Sınır ve rezervasyon 4.026.531.840 bayt, tepe 187.490.304 bayt. OOM ve artık süreç sıfır. Eski büyük işin tarihsel yalıtım kaydı değiştirilmedi. |
| Ayrı, dış ağa kapalı test veritabanı | `python scripts/staging_containment.py --output /tmp/ami1-kernel.json` ile uygulama Worker'ı, 6 senaryo ve sınır değişimi testi geçti. Rezervasyon veya iş kabulü sızıntısı yok. |
| Hedefli Python testleri | `python -m pytest -q -p no:cacheprovider --tb=short tests/test_operational_security.py tests/test_worker_containment.py tests/test_large_job_http.py tests/test_task021_worker.py tests/test_inventory.py` ile 81 geçti, 0 başarısız, 0 atlandı. Starlette istemci kullanımdan kaldırma uyarısı verdi. |
| Arayüz | `pnpm run test` 60 geçti. `pnpm run typecheck`, `pnpm run lint`, OpenAPI doğrulamaları ve `pnpm run build` başarılı. `node e2e/release-preflight.mjs` ile Chromium ve Firefox başına 14 sentetik senaryo geçti. |
| Gerileme önlemi | [Yeniden açma denetimi](../../frontend/e2e/verified-result.cjs) hem izole tarayıcı kontrolüne hem gerçek sağlayıcı testine bağlıdır. Yeni hesaplama tetiklemeden aynı revizyonla desen ve durum okunduğu denetlenir. Tam sağlayıcı serisi bu görevde tekrarlanmadı. |

Python dosyalarının Ruff karşılaştırmasında eşit Linux izinleriyle önce 79, sonrasında 66 bulgu var. Yeni bulgu yok. Mevcut bulgular açık. Tam matematiksel seri tekrarlanmadı. [Özgün 38/38 kabulünün](AMI_QUALIFICATION_RECHECK.md) defter özeti `24c8fbe91f66efa44c69b39fa8905885de1142d164eb5a003d8f19bff56b21ba` ve optimizasyon ağacı `98a615ad57a44a15140ced7302dbf5f07f2c9dcf` ile eşleşti. Bu yerel doğrulama üretim izni sağlamaz.
