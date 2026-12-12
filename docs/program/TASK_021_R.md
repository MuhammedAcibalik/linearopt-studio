# TASK 021-R · Matematiksel stabilizasyon

Başlangıç 1540fed, N motoru eb38c56. Yeni sürüm yalnız yerel operatörün `LINEAROPT_EXACT_RESEARCH_MODE=k-021-r-v1` seçimiyle açılır. Adapter `lo-exact-k-adapter/0.15.0-021r-research`. Managed ve canlı kimlik koruması devam eder. Önceki varsayılan A değişmedi. Üretim NO-GO, TASK 020 ertelendi. İnsan onayı ayrı bir karardır.

## Kararlar

- Seyrek planın temsili Q1’i durduramaz. Q1 mevcut boyut tavanlarından sonra en çok 500.000 hücreyi dönüştürür. Genel seçici her tam adayı bağımsız doğrular ve tüm amaç vektörünü karşılaştırır.
- Kısa çok malzemeli satın almada uygun sonlu kotaları fiyatlamaya kat, tam fiyatlanan birincil turları ve sıralı havuzu izle, ayrık malzemeler için toplam 128 düğümü paylaştır. Her bileşeni ve son birleşimi denetle. LP, kısıtlı ana problem ve yerel değişimler tek başına kanıt sağlamaz.
- Tam dolumda talep sınıfı alt kümelerini tamamlayıcı yüklerle birleştir. Her kodu tam bir kez atayan sınıflar kullanılabilir. Kısmi iş yalnız özel çalışma durumunda kalır. İptal ve iş tavanı çözümsüzlük belirtmez.
- Hub nominal arama bitişini süreç başlatma ve çalışma aşamalarına aktarır. İzinli kapanışta yeni arama başlatılmaz. Execution oluşturulma zamanı + istek + 12 saniye dış gözetim, bundan bir saniye önce Hub ve Hub bitiminden 650 ms önce kanıt kapanışı korunur. Monoton saatler ortak eksendedir. Worker kalıcı yazma ve son gözlem ayrı ölçülür. İç içe süreler toplanmaz.
- [Koşullu kanıt](TASK_021_R_MATH.md) okuyucusu aynı sürümde eski modlarla da çalışır. Eski binary yeni biçimi doğrulayamaz. Önce okuyucu dağıtımı gerekir. Geri dönüşte yeni yazıcı kapanır ve uyumlu okuyucu tutulur. Tanınmayan kayıt reddedilir, kanıt silinmez.

## Kanıt dizini

[Ön kayıt ve eşikler](TASK_021_R_PROTOCOL.md) ile dondurulan matris değiştirilemez. Yeterlilik SHA ve tree bilgisi bağımsız kaynak makbuzunda tutulur. Harici `LinearOpt_TASK021_R_Evidence.zip` paketinin `deliver` dizinindeki kabul defteri ve karar belgesi ölçüm sonucunu, `qual` ham karşılaştırmaları, `dev` kontrollü denemeleri, `analysis` tekrar hesaplamalarını içerir. Kaynak dondurma tek başına geçiş sağlamaz. TASK 021 olumsuz kararları ve eksik uzak backend çalışması tarihsel olarak korunur.
