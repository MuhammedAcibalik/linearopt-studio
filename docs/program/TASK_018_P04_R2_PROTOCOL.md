# TASK 018-P04-R2 dondurulmuş satın alma protokolü

Başlangıç SHA da93e34e1b28ae56621304bec650eeb3ac4e66e2 ve Git tree 957cd7cf8597940a8a4222cabab9f6766b8ad23c. P04-R kanıt paketi SHA-256 f870a92ccc77e963472e31347b3269383f1fa0d6b0eec4ce5656aef80e34fc0c. Bağımsız denetimde 1.228 ZIP girdisi ve 1.227 dosya hash'i eşleşti.

Yeni sentetik matris, kaynak ayarları ve yeni aday ölçümlerinden önce donduruldu. SHA-256 c32e3f38477e590f8f09006b12db75944263dc7575e46ce0829ddff901891c5e. Tohumlar, dört kaynak kolu, dönüşümlü sıralama, kontrol aileleri ve kabul kuralları `backend/scripts/benchmark_p04r2.py` ile üretilir. Gerçek yerel ürün makbuzu ve müşteri kabulü ayrı kapsamlardır.

İlk kaynak çifti P03 ve P04, P04-R protokolündeki üst orta medyanı, kötü gözlem zarfını ve eşlenmiş kayıp oranını belirler. P04-R ayrı kayıp karşılaştırmasıdır. Aynı geçerli önek altında bağımsız sınır ve önek bütün kollara karşı korunur. Önceki 12 vaka tarihsel regresyon olarak çalıştırılır. Yeni 12 vaka ayarlamada kullanılmaz.

Held-cost-1800 geliştirmesi on D/E eşleşmesini kullanır. Beş ayrı C/E kabul eşleşmesinin her birinde tam vektör ve alt sınır korunur. E medyan yürütme süresi taze C gözlemlerinin maksimumuyla karşılaştırılır. 30 saniye bütçesi korunur. Erken ilk plan, Hub ve izole Worker kapsamları ayrı kaydedilir.

İzole karşılaştırmalar 4 vCPU, 9 GiB cgroup v2 ve sıfır swap altında, aynı sabit Python ve solver sürümleriyle seri çalışır. Deneysel tanısal izler kabul sürelerine alınmaz. Eksik, başarısız veya gerileyen ölçümler saklanır.
