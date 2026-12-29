# Bab 4 — Tinjauan Pustaka dan Kebaruan Penelitian

## 4.1 Theory of Planned Behavior (TPB)

*Theory of Planned Behavior* (TPB) yang dikembangkan oleh **Ajzen (1991)** merupakan kerangka psikologi sosial yang menjelaskan bahwa perilaku manusia dipengaruhi oleh **niat (*intention*)** yang dibentuk dari tiga pilar utama:
1. **Attitude (Sikap):** Evaluasi positif atau negatif individu terhadap suatu perilaku (dalam proyek ini, kesadaran lingkungan rumah tangga untuk membuang sampah pada tempatnya).
2. **Subjective Norm (Norma Subjektif):** Tekanan sosial yang dirasakan dari lingkungan sekitar—mencakup norma deskriptif (apa yang diamati dilakukan tetangga) dan norma injungtif (apa yang diharapkan lingkungan).
3. **Perceived Behavioral Control / PBC (Persepsi Kontrol Perilaku):** Persepsi kemudahan atau kesulitan untuk melakukan perilaku tersebut berdasarkan ketersediaan fasilitas, jarak, waktu, dan hambatan fisik.

Pada konteks pengelolaan sampah rumah tangga, PBC tidak hanya merepresentasikan jarak datar ke fasilitas pembuangan, tetapi juga **hambatan fisik dan kapasitas infrastruktur**, seperti tanjakan jalan serta ketersediaan daya tampung TPS.

---

## 4.2 Agent-Based Modeling (ABM) pada Pengelolaan Sampah

Penelitian oleh **Scalco, Ceschi, Dickert, dan kolega** (seperti *Ceschi et al., 2021* di *Journal of Environmental Management*) menunjukkan bahwa pengintegrasian TPB ke dalam *Agent-Based Model* (ABM) memungkinkan pengujian kebijakan berbasis norma sosial (*nudge*) secara *in silico*. Dalam kerangka tersebut, agen rumah tangga berinteraksi dengan tetangga dan lingkungan lokalnya, sementara **frekuensi pembaruan norma sosial (*update frequency*)** berperan penting agar pembelajaran sosial tidak terlalu berosilasi akibat *noise* perilaku harian.

Di konteks Indonesia, pendekatan ABM juga telah digunakan untuk mengkaji perilaku pembuangan sampah di bantaran sungai perkotaan (seperti studi Sungai Cikapundung, Bandung oleh Bandung Fe Institute) serta analisis spasial yang mengidentifikasi bahwa mayoritas pembuangan sampah ilegal terjadi pada jarak kritis dekat permukiman (radius $0\text{–}136\text{ m}$).

---

## 4.3 Perbedaan dan Kebaruan dari Penelitian Sebelumnya

Tabel berikut merangkum posisi dan perbedaan utama proyek ini dibandingkan penelitian TPB-ABM pengelolaan sampah sebelumnya:

| Aspek | Penelitian Sebelumnya (Umum) | Proyek Ini (Model `v2.3`) |
| :--- | :--- | :--- |
| **Representasi Jarak** | Umumnya memakai jarak Euclidean (garis lurus) atau jarak jaringan 2D datar. | Memakai **jarak jaringan jalan kaki berbobot tanjakan (*slope-weighted network distance*)** dari `DEMNAS` dengan penalti asimetris ($\beta = 5{,}0$) pada `G.reverse()`. |
| **Pilihan Jalur Pembuangan** | Umumnya biner (daur ulang vs tidak, atau TPS vs sungai). | Model `v2.3` mendukung **multi-jalur (*nested softmax*)**: TPS, sungai, selokan/drainase, dan pembakaran sesuai profil zona (`dense` vs `residential`). |
| **Faktor Hidrologi Ringan** | Jarang memasukkan limpasan hujan. | Menyertakan **dinamika hujan (*washoff*)** yang membawa sampah tertahan di selokan ke sungai serta efisiensi **penghalang sampah (*trash rack*)** (`S5`–`S7`). |
| **Umpan Balik Infrastruktur** | Kapasitas tempat sampah sering dianggap tak terbatas. | Memodelkan **kapasitas TPS dinamis (`1.0 / 0.2 / 0.0`)**, penalti kepercayaan saat *overflow*, dan jadwal pengangkutan berkala oleh `SanitationAgent`. |
| **Analisis *Bottleneck* Sungai** | Jarang menghubungkan keluaran ABM langsung ke profil elevasi sungai. | Mengorientasikan segmen sungai **hulu→hilir** per `(river_id, part_id)`, mengakumulasi beban sampah kumulatif, dan menormalisasi **skala risiko global lintas skenario (`S0`–`S7`)**. |
| **Reproduksibilitas & Aplikabilitas** | Sering kali terikat 1 lokasi studi kasus dan tidak dilengkapi antarmuka visual. | Arsitektur **generik (*location-agnostic*)** dengan kontrak data otomatis, Monte Carlo *paired seeds* (`n = 30`), ekspor QGIS (`EPSG:4326` + *isochrone*), dan dashboard Streamlit interaktif. |

---

## 4.4 Daftar Referensi Utama

1. Ajzen, I. (1991). The theory of planned behavior. *Organizational Behavior and Human Decision Processes*, 50(2), 179–211.
2. Ceschi, A., Sartori, R., Dickert, S., Scalco, A., Tur, E. M., Tommasi, F., & Delfini, K. (2021). Testing a norm-based policy for waste management: An agent-based modeling simulation on nudging recycling behavior. *Journal of Environmental Management*, 294, 112938.
3. Scalco, A., Ceschi, A., Shulman, I., Sartori, R., & Frayret, J. M. (2017). An agent-based model to simulate household waste recycling behavior based on the Theory of Planned Behavior (lihat juga review lanjutan pada PRD v1.5).
4. Bandung Fe Institute — Studi simulasi *Agent-Based Modeling* perilaku pembuangan sampah di bantaran Sungai Cikapundung, Bandung (acuan konteks lokal pada PRD v1.5).
5. Studi analisis spasial pembuangan sampah plastik ilegal di Indonesia (radius kritis $0\text{–}136\text{ m}$ dari permukiman, acuan pada PRD v1.5).
