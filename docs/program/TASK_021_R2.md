# TASK 021-R2 · Mühendislik kararı ve kanıt dizini

Taban de41b80. [Ön kayıt](TASK_021_R2_PROTOCOL.md) ile bağlı aday yalnız yerel operatörün `LINEAROPT_EXACT_RESEARCH_MODE=k-021-r2-v1` seçimiyle çalışır. Değişkeni kaldırmak varsayılan davranışı geri getirir. Yönetilen roller ve canlı kimlik ayarları araştırma seçimini reddeder. Yeni bağımlılık, dağıtım veya veri göçü yok. TASK 020 ertelendi ve üretim NO-GO.

## Karar

- Tek stokta sınıfın asgari satır sayısı ve gerçek tekrar tüketimi ile diğer sınıfların kotası ayrılır. Tam yükte son ek bit dizisi, yakın yükte sınıfa kalan toplam boşluk, sınırlı tam örtünün adaylarını eler. Başarısızlıkta Hub diğer yapıcılarla devam eder. Doğrulanmamış kısmi durum yayımlanamaz.
- Q1 maliyet ve yeniden kullanılabilir artıkta birim fiyatlı BFD akışını öne alır. Q2 kısa, sonlu, çok malzemeli işlerde birincil satın alma ve bileşen kurtarmasını 10 saniyelik isteklerde de kullanabilir. Kısa tek stok sayımında iki parçalı en iyi tamamlamalar aynı LP turunda farklı kolonlar sunar. Sonlu kota, bağlayıcı tekil talep veya eşdeğer olmayan amaçta bu kestirme kullanılmaz.
- Q3 etkinse ve destek öncesinde bir amaç varsa Hub son seçilmiş geçerli plan üzerinde nominal süre içinde arar. Amaç öneki aynı kalır. Nihai sertifika ve tekrar denetimi seçilen yeni vektörü kullanır. Adayın satır ve hücre sayısı çözücü rezervine yön verir. Küçük havuzlarda çözücüden sabit pay kesilmez. İlk uygun çözüm, erken deneme, terminal sertifikasyon, tekrar, süreç temizliği ve kalıcı yazma ayrı ölçülür.
- [Türetimler](TASK_021_R2_MATH.md) dış araştırmayı ve ürün okuyucusunu ayırır. Koşullu desteğin eşitlikle kapanmadığı her durumda EXACT_SUPPORT OPEN kalır.

## Kanıt dizini

`tests/test_task021_r2.py` küçük bağımsız oracle, kaynak, sıralama, kota, iptal ve negatif kabul testlerini içerir. `tests/test_task021_worker.py` gerçek API ve Mongo üzerinden S → R → N → H geri dönüşünü ve sonuç revizyonlarını sınar.

Masaüstündeki `LinearOpt_TASK021_R2_` dizisi kaynak kimliğini, deney zamanlarını ve sonucu bağlar. Frozen_Qualification_Matrix ön kayıttır. Evidence içindeki snapshot, source, dev, qual, store-workers, results, ci, analysis ve analysis-results dosyaları incelenebilir. Acceptance_Ledger ile FINAL_Report doğrulama sonrasındaki karar kaydıdır. Bu kaynak kaydı henüz tamamlanmamış bir kapıya kabul vermez.
