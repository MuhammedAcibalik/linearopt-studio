# TASK 006A — Modern yığın doğrulaması

## Uygulama

- `frontend/vite.config.ts` istemciye yalnızca doğrulanmış `VITE_BACKEND_URL` değerini verir. Yerel Vite Development varsayılanı `http://127.0.0.1:8000` olarak devam eder. Build ve preview, açıkça girilmiş HTTP(S) backend origin’i gerektirir. Yapılandırmada literal ve URL ayrıştırıcısının normalleştirdiği loopback adresleri reddedilir.
- `backend/scripts/export_openapi.py` kilitli Python ortamında, izole değişkenlerle, FastAPI uygulamasının lifespan’ını başlatmadan şemayı çıkarır. `backend/openapi.json` ve `frontend/src/types/openapi.d.ts` iki ayrı CI denetimine tabidir. `frontend/src/types/api.ts` operasyon yanıtlarını ve optimizasyon istek gövdesini üretilen sözleşmelerden alır. Yetkilendirme ve finansal redaksiyonun mevcut testleri, dönen yanıtların şemaya uyumunu da kontrol eder.
- `frontend/src/pages/Optimize.tsx` 50 satırlık sayfalar gösterir. Hatalı yapıştırma, orijinal satır numaralarıyla bildirilir ve editör verisini değiştirmez. Geçerli satırlar ile adetlerin tamamı gönderilir. Hatalı elde girilmiş parça veya stok adedi gönderimi durdurur.
- `frontend/src/lib/schemas.ts`, Clerk profili ad içermediğinde `/api/me` yanıtındaki `name: null` değerini kabul eder. Bu durum gerçek Vite tarayıcı koşusunda çalışma alanı başlatılırken ortaya çıktı.

## TypeScript sürüm kararı

TypeScript 6.0.3 kilidi korundu. İzole 7.0.2 kurulumunda React 19.3.1 ve React Router 8.5.1 ile sıkı tip kontrolü, Vitest 40/40, Vite 8.3.8 üretim derlemesi ve Playwright 1.65.1 Chromium duman testi geçti. Duman testi korumalı rotadan Clerk giriş formuna yönlendirmeyi sınadı.

`typescript-eslint@8.72.2` yalnızca `>=4.8.4 <6.1.0` destekliyor ve 7.0.2 ile lint çalışırken hata veriyor. `openapi-typescript@7.13.0` aynı denemede `ts.factory.createKeywordTypeNode` çağrısında durdu. 6.0.3 ile üretim ve drift denetimi geçti. Üreticinin mevcut TypeScript peer bildirimi `^5.x`; bu sürüm farkı çalıştırılan kontrollerle takip ediliyor. [TypeScript 7.0.2 sürümü](https://github.com/microsoft/TypeScript/releases/tag/v7.0.2) · [typescript-eslint destek aralığı](https://typescript-eslint.io/users/dependency-versions/)

## Yerel doğrulama

- Yeni Vite ve TypeScript arayüzünde gerçek Clerk Development ile 17/17 mevcut senaryo, 1/1 tarayıcı kaydı ve 4/4 geri yükleme sonrası tarayıcı senaryosu geçti. Beş sentetik hesap oluşturuldu ve silindi. İzole veritabanları ve tarayıcı süreçleri temizlendi.
- AES-256-GCM yedek ve kimliği doğrulanan arşiv geri yüklemesi geçti. Geri yükleme denetimi, BSON `Int64` değerlerini kanıt denetleyicisine kesin Python tamsayısı olarak verir. Regresyon, aynı değerin float olarak saklandığı makbuzu reddeder. Optimizasyon ve bağımsız kanıt kuralları aynıdır.
- Etkin Docker Development API, Python 3.11.17 ve kilitli 46/46 bağımlılıkla eşleşti. `pip check` geçti. Kalıcı MongoDB volume’ü ve Clerk Development DPAPI yapılandırması korundu.
- Temiz Windows kaynak ağacında `pnpm install --frozen-lockfile --offline` ve iki OpenAPI drift denetimi geçti. Vitest 40/40, TypeScript 6.0.3, ESLint ve üretim derlemesi geçti. Derlenen varlıklarda eski Emergent/PostHog entegrasyonları veya taranan Clerk secret/MongoDB URI belirteçleri saptanmadı.

## Büyük girdi ölçümleri

Sandbox etkin Chromium 156, Docker Desktop üzerinde 4 vCPU ve 9 GiB RAM. Ayrıştırmada beş sıcak örneğin en yavaşı, etkileşimlerde iki çizim karesine kadar geçen süre ölçüldü. Heap farkı Chromium renderer’ın JS heap ölçümüdür; negatif fark GC etkisini içerebilir. Editör aynı anda en fazla 50 satır gösterdi.

| Farklı satır | Toplam adet | Ayrıştırma | Uygulama | Düzenleme | Sayfa | Kaydırma | JS heap Δ | Terminal |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 300 | 50.000 | 0,2 ms | 58,0 ms | 35,5 ms | 35,2 ms | 31,0 ms | -2,2 MiB | 5,92 s |
| 300 | 100.000 | 0,2 ms | 63,7 ms | 33,4 ms | 38,5 ms | 28,0 ms | 11,6 MiB | 5,91 s |
| 600 | 50.000 | 0,5 ms | 56,2 ms | 30,0 ms | 33,8 ms | 29,8 ms | -0,1 MiB | 6,14 s |
| 600 | 100.000 | 0,4 ms | 57,2 ms | 31,6 ms | 46,3 ms | 33,0 ms | -15,9 MiB | 2,87 s |

Eşikler ayrıştırma 50 ms, uygulama 300 ms, düzenleme 200 ms, sayfalama 250 ms, kaydırma 200 ms ve JS heap artışı 30 MiB idi. Dört örnek de eşikleri geçti. HTTP 201 yanıtlarının her birinde satır ve adetler gönderilen verilerle birebir eşleşti. Bozuk satırlar kullanıcıya gösterildi. Adetlerdeki belirsiz binlik ayırıcılar ayrıca reddedilir. Backend 2.001 satır ve satır başına 10¹² üzeri miktarı 422, 2 MiB üzeri gövdeyi 413 ile reddetti.

Tamamlanan üç doğal koşuda ilk uygulanabilir sonuç 0,043–0,163 saniyede bulundu. Üçünde de bağımsız uygulama doğrulaması geçti ve durum `FEASIBLE_NOT_PROVEN` olarak kaldı. Birincil hedef için raporlanan kanıt farkı %5,99–%6,46 idi. Exact alt süreci üçünde de çöktü ve CG uygulanabilir sonuç üretti. En büyük matris örneğinin iptali `CANCELLED` olarak kaydedildi. Ayrı kontrollü 1 saniye bütçeli solver duraklaması 11,20 saniyede `timeout` girişimi ve doğrulanmış `FEASIBLE_NOT_PROVEN` sonuçla tamamlandı. [Ölçüm ve senaryo makbuzu](profiles/task006a-local-e2e.json)

## Doğrulamada bulunan hatalar

İlk GitHub koşusunda temizlik testinin yeni komut seçeneklerini vermediği görüldü. Regresyon şimdi typecheck hatasına ulaştığını ve dört hesabın da silindiğini doğruluyor. Yerel geri yükleme denemesi dört BSON kaynaklı kesin tamsayı uyuşmazlığını ortaya çıkardı. Ayrıca Clerk’in doğrulama hazırlığına karşı bir kayıt yarışı düzeltildi. Son yerel makbuz tüm tarayıcı ve geri yükleme kapılarını içeriyor. [İlk GitHub koşusu](https://github.com/MuhammedAcibalik/linearopt-studio/actions/runs/44358082821)

## Açık kapılar

Korunan hosted staging koşusu ayrı yetki ve Linux cgroup v2 delegasyonu gerektirir. Etkin Development API `hard_job_isolation_unavailable` bildiriyor. Harici uyarı teslimatı kapsam dışı kaldı. Üretim açılışı blokeli. Sonraki mühendislik işi Exact alt süreci çöküşünün süreç belleği ve çıkış koduyla profillenmesidir. [Staging koşulları](STAGING_RELEASE_GATES.md)

## Tekrarlama

```bash
python backend/scripts/export_openapi.py --check
pnpm --dir frontend install --frozen-lockfile
pnpm --dir frontend run generate:openapi --check
pnpm --dir frontend run typecheck
pnpm --dir frontend run lint
pnpm --dir frontend test
VITE_BACKEND_URL=https://backend.example.com pnpm --dir frontend run build
python backend/scripts/staging_e2e.py --signup --large-input --output /private/task-006a.json
```

Tarayıcı koşusu için Development Clerk, sandbox etkin Chromium, geçici MongoDB 27018 ve boş geri yükleme MongoDB 27019 kullanılır. Kayıt senaryosu, Clerk’in kısa ömürlü Development Testing Token’ını yalnızca kayıt isteğine ekler. E-posta doğrulamasını ve oturum açmayı Clerk tamamlar. [Clerk kayıt testi](https://clerk.com/docs/guides/development/testing/playwright/test-sign-up-flows)
