# TASK 018-P04-R dondurulmuş kalite protokolü

P04 başlangıç SHA fe413c0ac61497f5def431d3690699768c59a81b, Git tree 2976efc00b2a53e6be0ec0f290fe1995e2055f8e. P04-R held-out girdi ve protokol SHA-256 9fa0ac5aef95733888693801ea8cad56e5108d6a7566fb33c1754c7e806cc3fb. Üretim ve kabul protokolü benchmark_p04r.py içindedir. Dondurma kaynak ayarları ve yeni held-out çalıştırmalarından önce yapıldı. On iki sentetik vaka müşteri kabulü veya bağımsız insan incelemesi yerine geçmez.

Eski dört vaka tarihsel regresyon geliştirme kümesindedir. İlk iki B/C bloğu ve eski negatif makbuzlar korunur. Kritik iki vakada B, C, D için önceden sıralanmış on bağımsız tekrar yapılır. B/B ve C/C kaynak içi farklılık oranı her kolun sırasız gözlem çiftleri üzerinden hesaplanır.

Minimizasyon yönüne çevrilmiş tam amaç vektörleri sıralanır. Medyan, gerçekten gözlenen üst orta vektördür. D medyanı iki referans medyanının iyisini, D en kötü vektörü iki referansın en kötüsünü aşamaz. Aynı bloktaki en iyi referanstan gerileyen D oranı en büyük kaynak içi farklılık oranını aşamaz. Her gerileme referans dağılımında gözlenen aralıkta kalmalıdır.

Fiziksel veya bağımsız replay hatası, yanlış durum, kayıp plan, kanıtlı önek kaybı ve aynı geçerli önekte sertifikalı sınır gerilemesi ayrı açık kapılardır. Performans eşikleri ve eski kaynak testleri korunur. İkincil amaçların fiziksel ölçüsü, koşullu kanıt kapsamı ve CPU/RSS zaman sınırları ayrı raporlanır.
