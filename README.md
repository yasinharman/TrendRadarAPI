# TrendRadar Desktop

Ürün isimleri için Google Trends'ten **en çok aranan (top)** ve **yükselişteki (rising)** ilişkili aramaları toplayan,
yerel bir veritabanında saklayan ve bu sonuçlar üzerinde filtreleme, karşılaştırma ve grafiklerle analiz sunan bir
**Tkinter masaüstü uygulaması**.

Visual Programming dersi için, daha önce geliştirdiğim [TrendRadar](https://github.com/yasinharman/TrendRadar)
(FastAPI + web arayüzü) projesinin masaüstüne uyarlanmış halidir. İş mantığı (tarama kuyruğu, Google Trends client'ları,
veri modeli ve analiz sorguları) korunmuş; REST API ve web arayüzünün yerini aynı süreçte çalışan bir Tkinter arayüzü
almıştır. Ek olarak sonuçlar Matplotlib grafikleriyle görselleştirilir.

## Ne yapar?

1. **Scans** sekmesinde ürün adlarını (her satıra bir tane) yazar, ülke ve zaman aralığı seçip taramayı başlatırsınız.
2. Tarama arka planda yürür; pencere donmaz. İlerleme çubuğu o an taranan ürünü ve geçen süreyi gösterir.
3. Tarama bitince ürün özeti, filtrelenebilir sonuç tablosu ve çubuk grafik görünür; sonuçlar CSV olarak kaydedilebilir.
4. Aynı ürün farklı zamanlarda tekrar taranırsa **Compare** sekmesinde iki tarama arasındaki farkı, **History**
   sekmesinde ürünün geçmişini ve sorgularının zaman içindeki değişimini (çizgi grafik) görürsünüz.
5. **Breakouts** sekmesi tüm taramalardaki patlama yapan (breakout) aramaları listeler.

| Sekme | İçerik |
|---|---|
| **Scans** | Yeni tarama formu, tarama listesi (durum, ilerleme, kuyruk sırası), silme. Seçilen taramanın ilerleme göstergesi, ürün özeti, sonuç tablosu (tür, ürün, en düşük değer, arama, yalnızca breakout filtreleri), CSV dışa aktarma ve çubuk grafik |
| **Breakouts** | Breakout aramaları ürüne ve tarihe göre süzer; satıra çift tıklayınca taramasını açar |
| **Compare** | İki taramayı seçip her ürün için listeye giren, çıkan ve değeri/sırası değişen aramaları ağaç görünümünde gösterir |
| **History** | Bir ürünün tüm başarılı taramalarını listeler; en önemli 5 sorgunun taramalar boyunca değerini çizgi grafikte gösterir |

Üst şeritte çalışma modu (mock/live) ve kuyruk durumu görünür.

## Kurulum ve çalıştırma

Gereksinim: **Python 3.12 veya üzeri** (3.14 ile test edildi) ve Tkinter. Tkinter Windows ve macOS'taki Python
kurulumlarıyla birlikte gelir; bazı Linux dağıtımlarında ayrıca kurulması gerekir:
`sudo apt install python3-tk`.

```bash
cd TrendRadar-Desktop                # proje klasörü

python -m venv .venv
source .venv/bin/activate            # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python main.py
```

Hiçbir ayar yapmadan **mock modda** ve proje klasöründe oluşturulan bir SQLite dosyasıyla (`trendradar.db`) açılır.
Ayarları değiştirmek için `.env.example` dosyasını `.env` adıyla kopyalayıp düzenleyin.

## Çalışma modları

| Mod | `TRENDS_MODE` | Veri kaynağı | Cookie |
|---|---|---|---|
| Mock (varsayılan) | `mock` | Ürün adından türetilen, tutarlı sahte veri | Gerekmez |
| Live | `live` | Gerçek Google Trends | Gerekir |

**Mock mod** ağ isteği atmaz. Aynı ürün adı her zaman aynı temel sonucu üretir; uygulama açıkken ürün **tekrar**
taranırsa değerler ±%20 oynar ve listeye birkaç arama girip çıkar. Böylece karşılaştırma ve geçmiş gerçek veri olmadan
da anlamlı sonuç gösterir. Ürün adında `fail` veya `empty` geçerse o ürün başarısız olur (hata senaryolarını
denemek için). Bir taramada hem başarılı hem başarısız ürün varsa tarama `Partial`, hiç başarılı ürün yoksa `Failed`
olur.

**Live mod** için Google Trends'in oturum cookie'si gerekir:

1. Tarayıcıda Google hesabınızla `trends.google.com` adresini açın.
2. Cookie'leri bir eklentiyle (Cookie-Editor, EditThisCookie) JSON olarak dışa aktarın ve proje köküne
   `cookies.json` adıyla kaydedin.
3. `.env` dosyasında `TRENDS_MODE=live` yapın ve uygulamayı başlatın.

Cookie dosyası yoksa veya geçersizse uygulama açıklayıcı bir hata penceresiyle kapanır. Live modda her ürün yaklaşık
10–25 saniye sürer (Google'ın hız sınırına takılmamak için istekler arasında rastgele beklenir); `429` yanıtında
beklenip tekrar denenir.

> **Güvenlik uyarısı.** `cookies.json` Google hesabınızın oturumunu içerir. Bu dosyayı **asla paylaşmayın veya
> commit etmeyin**; `.gitignore` içindedir.

## Mimari

```
Tkinter arayüzü (ana thread)                     Worker thread
  │  "Start scan" → create_job()  ──► SQLite ◄── process_queue() → TrendsClient.fetch_keyword()
  │  her 1 sn: veritabanını oku (polling)            (Mock veya Live client)
  └─ tabloları, ilerleme çubuğunu ve grafikleri günceller
```

- **Arayüz donmaz.** Tarama dakikalar sürebildiği için ayrı bir thread'de yürür. Tkinter thread-safe olmadığından
  worker arayüze dokunmaz, yalnızca veritabanına yazar; arayüz `after()` ile her saniye veritabanını okuyup ekranı
  günceller.
- **Tek worker'lı kuyruk.** Google aynı oturumdan gelen paralel isteklere `429` döndüğü için aynı anda tek tarama
  çalışır; diğerleri `Pending` olarak sırasını bekler (kilit: `threading.Lock`).
- **Değiştirilebilir trends client.** Kuyruk yalnızca `TrendsClient` arayüzünü bilir; mock ve live client aynı
  arayüzü uygular.
- **Kendini toparlama.** Uygulama bir tarama sırasında kapatılırsa (önce onay sorulur), sonraki açılışta yarım kalan
  tarama `Failed` olarak işaretlenir ve bekleyen taramalar kaldığı yerden sürer.

## Kullanılan teknolojiler

| Konu | Nerede |
|---|---|
| **Tkinter / ttk** | `app/gui/`: `Notebook` sekmeleri, `Treeview` tabloları ve ağaç görünümleri, `Combobox`, `Spinbox`, `Checkbutton`, `Radiobutton`, `Progressbar`, `Text`; `messagebox` ve `filedialog` pencereleri; `after()` ile periyodik yenileme; `ttk.Style` ile tema |
| **Matplotlib** | `app/gui/charts.py`: `FigureCanvasTkAgg` ile pencereye gömülü yatay çubuk grafik (Scans → Chart) ve çizgi grafik (History) |
| **Dosya I/O** | `app/services/jobs.py` → `export_csv`: `csv` modülüyle BOM'lu UTF-8 (Excel uyumlu) CSV yazma; `.env` ayar dosyası; live modda `cookies.json` okuma |
| **Regex** | Ülke kodu doğrulaması (`GEO_PATTERN`, `re.fullmatch`) ve açılır liste metninden kod çıkarma (`app/gui/countries.py`) |
| **Web istekleri / JSON** | `app/services/trends/live_client.py`: `requests` ile Google Trends'in arka uç uçlarına istek, JSON yanıtların ayrıştırılması, `429` için üstel geri çekilme |
| **Veritabanı** | SQLite + SQLModel (SQLAlchemy): `ScrapeJob → JobKeyword → QueryResult` ilişkisel modeli, filtreleme ve gruplama sorguları |
| **Thread'ler** | `threading.Thread` ile arka plan taraması, `threading.Lock` ile tek worker garantisi |
| **OOP / dataclass / Protocol** | Sekmeler `ttk.Frame` alt sınıfları; `TrendsClient` Protocol'ü ve iki uygulaması; `dataclass` veri tipleri |
| **pytest** | `tests/`: servis katmanı, kuyruk, analiz, client'lar ve arayüz smoke testi |

## Proje yapısı

```
main.py                      # Giriş noktası: python main.py
app/
├── bootstrap.py             # Ayarlar, veritabanı, trends client ve kuyruk kurtarma (Backend)
├── core/config.py           # Settings (pydantic-settings, .env)
├── db/
│   ├── models.py            # ScrapeJob → JobKeyword → QueryResult
│   └── session.py           # Engine oluşturma, tabloların hazırlanması
├── schemas/insights.py      # Geçmiş, breakout ve karşılaştırma sonuç tipleri
├── services/
│   ├── jobs.py              # Tarama oluşturma/doğrulama, listeleme, silme, sonuç filtreleri, CSV
│   ├── job_runner.py        # Kuyruk ve tarama yürütme (worker thread)
│   ├── insights.py          # Karşılaştırma, breakout ve geçmiş sorguları
│   └── trends/              # TrendsClient arayüzü, live ve mock client
└── gui/
    ├── main_window.py       # Ana pencere, üst şerit, sekmeler, polling, kapatma onayı
    ├── scans_tab.py         # Scans sekmesi
    ├── breakouts_tab.py     # Breakouts sekmesi
    ├── compare_tab.py       # Compare sekmesi
    ├── history_tab.py       # History sekmesi
    ├── charts.py            # Matplotlib grafik paneli
    ├── widgets.py           # Tablo yardımcıları, etiketler, biçimlendirme
    └── countries.py         # Ülke listesi
tests/                       # pytest testleri ve örnek Google yanıtları
```

## Testler

```bash
pip install -r requirements-dev.txt
pytest
```

Testler **asla gerçek Google'a istek atmaz**: mock client ve geçici SQLite kullanılır; live client'ın ayrıştırma ve
yeniden deneme mantığı elle hazırlanmış örnek yanıtlar (`tests/fixtures/`) ile sınanır. `tests/test_gui.py` gerçek
pencereyi açıp bir taramayı uçtan uca çalıştırır; ekran yoksa atlanır.

## Bilinen sınırlar

- **Taramalar yalnızca elle başlatılır.** Zamanlanmış (periyodik) tarama yoktur.
- **Kapatma süren taramayı yarıda keser.** Onay verilirse tarama `Failed` olarak işaretlenir; bekleyen taramalar bir
  sonraki açılışta sürer.
- **Mock veride oynama oturuma bağlıdır.** Uygulama yeniden açıldığında bir ürünün ilk taraması yine temel sonucu verir.
- **Live mod otomatik testlerle doğrulanamaz.** Google'ın arka uç uçları belgelenmemiştir ve haber vermeden değişebilir.

## Lisans

[MIT](LICENSE)
