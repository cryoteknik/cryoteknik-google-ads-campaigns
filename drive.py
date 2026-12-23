#!/usr/bin/env python3
"""Google Drive komut satırı aracı: listele, yükle, indir.

Kurulum ve kullanım için README.md dosyasına bakın.
"""
import argparse
import json
import mimetypes
import os
import re
import sys
from pathlib import Path

from google.auth.exceptions import GoogleAuthError, RefreshError
from google.auth.transport.requests import Request
from google.oauth2 import service_account
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload

SCOPES = ["https://www.googleapis.com/auth/drive"]
RETRIES = 5
CHUNK = 10 * 1024 * 1024
GOOGLE_PREFIX = "application/vnd.google-apps."
FOLDER = GOOGLE_PREFIX + "folder"
OFFICE = "application/vnd.openxmlformats-officedocument."
# Google biçimindeki dosyalar doğrudan inmez, Office biçimine dönüştürülür.
EXPORTS = {
    GOOGLE_PREFIX + "document": (OFFICE + "wordprocessingml.document", ".docx"),
    GOOGLE_PREFIX + "spreadsheet": (OFFICE + "spreadsheetml.sheet", ".xlsx"),
    GOOGLE_PREFIX + "presentation": (OFFICE + "presentationml.presentation", ".pptx"),
    GOOGLE_PREFIX + "drawing": ("application/pdf", ".pdf"),
}


class DriveError(Exception):
    """Kullanıcıya gösterilecek hata."""


def get_credentials(cred_path, token_path):
    """Anahtar dosyasının türüne göre servis hesabı veya OAuth ile giriş yapar."""
    if not cred_path.is_file():
        raise DriveError(f"Kimlik dosyası yok: {cred_path} (README.md, 1. adım)")
    try:
        info = json.loads(cred_path.read_text(encoding="utf-8"))
    except ValueError as e:
        raise DriveError(f"Kimlik dosyası geçerli JSON değil: {cred_path}") from e

    if info.get("type") == "service_account":
        return service_account.Credentials.from_service_account_info(info, scopes=SCOPES)
    if "installed" not in info:
        raise DriveError("Kimlik dosyası 'Desktop app' OAuth istemcisi veya servis hesabı olmalı.")

    creds = None
    if token_path.is_file():
        creds = Credentials.from_authorized_user_file(str(token_path), SCOPES)
    if creds and creds.valid:
        return creds
    if creds and creds.refresh_token:
        try:
            creds.refresh(Request())
        except RefreshError:
            creds = None  # izin iptal edilmiş veya süresi dolmuş
    else:
        creds = None
    if creds is None:
        if not sys.stdin.isatty():
            raise DriveError("Oturum yok veya süresi dolmuş. Terminalde bir kez elle çalıştırın.")
        from google_auth_oauthlib.flow import InstalledAppFlow

        creds = InstalledAppFlow.from_client_config(info, SCOPES).run_local_server(port=0)
    fd = os.open(token_path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(creds.to_json())
    return creds


def file_id(value):
    """Drive bağlantısından ID'yi çıkarır; düz ID'yi olduğu gibi döndürür."""
    m = re.search(r"/(?:d|folders)/([\w-]+)|[?&]id=([\w-]+)", value)
    if m:
        return m.group(1) or m.group(2)
    if re.fullmatch(r"[\w-]+", value):
        return value
    raise DriveError(f"Geçersiz Drive ID veya bağlantısı: {value}")


def find(service, query):
    """Sorguya uyan tüm dosyaları (sayfalamayla) döndürür."""
    files, token = [], None
    while True:
        r = service.files().list(
            q=query, pageToken=token, pageSize=1000, orderBy="folder,name",
            fields="nextPageToken,files(id,name,mimeType,size,modifiedTime)",
            corpora="allDrives", supportsAllDrives=True, includeItemsFromAllDrives=True,
        ).execute(num_retries=RETRIES)
        files += r.get("files", [])
        token = r.get("nextPageToken")
        if not token:
            return files


def quote(text):
    return text.replace("\\", "\\\\").replace("'", "\\'")


def upload(service, path, folder):
    """Dosyayı yükler. Klasörde aynı adlı dosya varsa yeni sürümünü oluşturur."""
    if not path.is_file():
        raise DriveError(f"Dosya bulunamadı: {path}")
    same = find(service, f"'{folder}' in parents and name = '{quote(path.name)}' and trashed = false")
    same = [f for f in same if not f["mimeType"].startswith(GOOGLE_PREFIX)]
    if len(same) > 1:
        raise DriveError(f"Klasörde {len(same)} adet '{path.name}' var; hangisi güncellenecek belirsiz.")

    mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
    # Boş dosyada parçalı yükleme çalışmaz.
    media = MediaFileUpload(str(path), mimetype=mime, chunksize=CHUNK, resumable=path.stat().st_size > 0)
    common = {"media_body": media, "fields": "id,name,webViewLink", "supportsAllDrives": True}
    if same:
        req = service.files().update(fileId=same[0]["id"], **common)
    else:
        req = service.files().create(body={"name": path.name, "parents": [folder]}, **common)
    return req.execute(num_retries=RETRIES), bool(same)


def download(service, fid, out_dir, force=False):
    """Dosyayı indirir. Yarım kalan indirme hedef dosyayı bozmaz."""
    meta = service.files().get(
        fileId=fid, fields="id,name,mimeType", supportsAllDrives=True
    ).execute(num_retries=RETRIES)
    mime = meta["mimeType"]
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", meta["name"]).strip(" .") or meta["id"]
    if mime in EXPORTS:
        export_mime, ext = EXPORTS[mime]
        name = name if name.lower().endswith(ext) else name + ext
        req = service.files().export_media(fileId=fid, mimeType=export_mime)
    elif mime.startswith(GOOGLE_PREFIX):
        raise DriveError(f"Bu tür indirilemez: {meta['name']} ({mime})")
    else:
        req = service.files().get_media(fileId=fid, supportsAllDrives=True)

    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / name
    if target.exists() and not force:
        raise DriveError(f"Dosya zaten var: {target} (üzerine yazmak için --uzerine-yaz)")
    part = target.with_name(target.name + ".part")
    try:
        with part.open("wb") as f:
            dl, done = MediaIoBaseDownload(f, req, chunksize=CHUNK), False
            while not done:
                _, done = dl.next_chunk(num_retries=RETRIES)
        part.replace(target)
    finally:
        part.unlink(missing_ok=True)
    return target


def parse_args(argv):
    here = Path(__file__).resolve().parent
    p = argparse.ArgumentParser(description="Google Drive: listele, yükle, indir")
    p.add_argument("--kimlik", type=Path, default=here / "credentials.json", help="Google JSON anahtarı")
    p.add_argument("--token", type=Path, default=here / "token.json", help="OAuth oturum dosyası")
    sub = p.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("listele", help="Klasör içeriğini listele")
    s.add_argument("klasor", nargs="?", default="root", help="Klasör ID/bağlantısı (varsayılan: Drive'ım)")
    s = sub.add_parser("yukle", help="Dosya yükle; aynı ad varsa yeni sürüm oluşturur")
    s.add_argument("dosya", nargs="+", type=Path)
    s.add_argument("--klasor", default="root", help="Hedef klasör ID/bağlantısı")
    s = sub.add_parser("indir", help="Dosya indir")
    s.add_argument("dosya", nargs="+", help="Dosya ID/bağlantısı")
    s.add_argument("--hedef", type=Path, default=Path("."), help="Yerel klasör")
    s.add_argument("--uzerine-yaz", action="store_true")
    return p.parse_args(argv)


def run(service, args):
    if args.cmd == "listele":
        for f in find(service, f"'{file_id(args.klasor)}' in parents and trashed = false"):
            size = "KLASÖR" if f["mimeType"] == FOLDER else f"{int(f.get('size', 0)) / 1e6:.2f} MB"
            print(f"{f['modifiedTime'][:10]}  {size:>12}  {f['id']}  {f['name']}")
    elif args.cmd == "yukle":
        for path in args.dosya:
            r, updated = upload(service, path, file_id(args.klasor))
            print(f"{'Güncellendi' if updated else 'Yüklendi'}: {r['name']}  {r.get('webViewLink', r['id'])}")
    else:
        for ref in args.dosya:
            print(f"İndirildi: {download(service, file_id(ref), args.hedef, args.uzerine_yaz)}")


def main(argv=None):
    args = parse_args(argv)
    try:
        creds = get_credentials(args.kimlik, args.token)
        run(build("drive", "v3", credentials=creds, cache_discovery=False), args)
    except HttpError as e:
        print(f"HATA: Drive API {e.resp.status}: {e.reason}", file=sys.stderr)
        return 1
    except (DriveError, GoogleAuthError, OSError, ValueError) as e:
        print(f"HATA: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
