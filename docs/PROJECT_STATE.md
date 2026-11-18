# LinearOpt Studio — Proje Durumu

TASK 006A, `feat/task-006-modern-stack` dalında yürütüldü. Yerel Vite doğrulamasında mevcut 17 Clerk senaryosu, gerçek kayıt, büyük girdi matrisi ve şifreli geri yükleme sonrası dört senaryo geçti. [TASK 006A doğrulama raporu](TASK_006A_VERIFICATION.md)

TypeScript 6.0.3, ESLint ve OpenAPI araç uyumluluğu nedeniyle korunuyor. FastAPI şeması ve bu şemadan üretilen istemci türleri GitHub Actions tarafından karşılaştırılıyor. Yerel Development yapılandırması Vite, gerçek Clerk Development ve kalıcı MongoDB volume’ü kullanıyor. Mevcut DPAPI yapılandırması korundu.

Üretim açılışı blokeli. Yerel Docker çalıştırıcısında yetki devredilmiş cgroup v2 iş izolasyonu bulunmuyor. Korunan staging koşusu ve harici uyarı teslimatı ayrı doğrulama gerektiriyor. [Staging kabul koşulları](STAGING_RELEASE_GATES.md)
