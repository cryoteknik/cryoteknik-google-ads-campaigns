# cryoteknik-google-ads-campaigns
Cryoteknik - Google Ads kampanyaları (8 ülke, her ülke için LNG/LPG/ISO tank hedeflemesi)


## Google Drive aracı (`drive.py`)

Drive'daki dosyaları listeler, yükler ve indirir. Python 3.9+ gerekir.

### 1. Kimlik dosyası (bir kez)

1. [Google Cloud Console](https://console.cloud.google.com/)'da proje oluşturun ve
   [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com)'yi etkinleştirin.
2. Aşağıdaki iki yöntemden birini seçin; script dosyanın türünü kendisi tanır.
   - **OAuth (kendi Drive'ınız için önerilen):** Google Auth Platform'da uygulamayı tanımlayın.
     Google Workspace kullanıyorsanız kullanıcı türünü **Internal** seçin. **Clients** altında
     **Desktop app** türünde istemci oluşturup JSON'u indirin. (External + Testing modunda
     oturum 7 günde bir sona erer.)
   - **Servis hesabı (sunucu için):** Servis hesabı oluşturup JSON anahtarını indirin ve hesabın
     e-postasını bir **Ortak Drive**'a üye yapın. Kendi depolama kotası olmadığından
     "Drive'ım" klasörlerine yeni dosya yükleyemez.
3. Dosyayı `credentials.json` adıyla bu klasöre koyun.

`credentials.json` ve `token.json` parola gibidir; `.gitignore` ile depo dışında tutulur.

### 2. Kurulum

```bash
python3 -m pip install -r requirements.txt
```

### 3. Kullanım

OAuth ile ilk çalıştırmada izin için tarayıcı açılır; sonraki çalıştırmalar otomatiktir.
Klasör ve dosya için ID veya Drive bağlantısı verilebilir (bağlantıyı tırnak içine alın).

```bash
python3 drive.py listele
python3 drive.py listele "KLASOR_BAGLANTISI"
python3 drive.py yukle rapor.csv --klasor "KLASOR_BAGLANTISI"
python3 drive.py indir "DOSYA_BAGLANTISI" --hedef indirilenler
```

- **Yükleme:** Klasörde aynı adlı dosya varsa kopya değil, o dosyanın yeni sürümü oluşur.
- **İndirme:** Google Docs/Sheets/Slides dosyaları docx/xlsx/pptx olarak iner. Var olan yerel
  dosyanın üzerine yalnızca `--uzerine-yaz` ile yazılır.
- Hata olursa çıkış kodu `1` olur; zamanlanmış görevlerde kontrol edilebilir.

### Test

```bash
python3 -m unittest
```
