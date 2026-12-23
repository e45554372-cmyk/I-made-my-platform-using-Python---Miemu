# -*- coding: utf-8 -*-
# Miemu v6 — облачное хранилище + черновики
# Сделано для Маги. Русский по умолчанию, язык меняется в настройках.

import os, io, json, time, uuid, hashlib, secrets, html, threading, tempfile
import urllib.request, urllib.error
from flask import Flask, request, redirect, Response, send_file

APP_VERSION = "6.0"

# ---------- Настройки облачного хранилища (Supabase) ----------
# Чтобы видео и аккаунты жили вечно, задай на Render переменные окружения:
#   SUPABASE_URL = https://xxxx.supabase.co
#   SUPABASE_KEY = eyJ... (anon public key)
SUPABASE_URL = os.environ.get("SUPABASE_URL", "").rstrip("/")
SUPABASE_KEY = os.environ.get("SUPABASE_KEY", "")
SB_BUCKET = os.environ.get("SUPABASE_BUCKET", "miemu")
USE_CLOUD = bool(SUPABASE_URL and SUPABASE_KEY)

MEDIA_DIR = os.path.join(tempfile.gettempdir(), "miemu_media")
os.makedirs(MEDIA_DIR, exist_ok=True)

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 80 * 1024 * 1024

LOCK = threading.RLock()
USERS = {}      # ник -> {pass, country, avatar, header, joined}
POSTS = {}      # id -> {...}
DRAFTS = {}     # id -> {...}
FOLLOWS = set() # (кто, на кого)
SESSIONS = {}   # token -> ник
LAST_SEEN = {}  # ник -> время

# ---------- Нецензурные слова ----------
BAD_WORDS = ["дурак", "идиот", "тупой", "лох", "сука", "блять", "бля", "хуй",
             "пизд", "ебла", "мудак", "гандон", "дебил", "fuck", "shit", "bitch", "asshole", "damn"]

def has_bad_words(text):
    t = (text or "").lower().replace(",", " ").replace(".", " ")
    for w in BAD_WORDS:
        if w in t:
            return True
    return False

# ---------- Языки ----------
LANG_NAMES = [
    ("ru", "Русский"), ("en", "English"), ("uk", "Українська"), ("be", "Беларуская"),
    ("tr", "Türkçe"), ("az", "Azərbaycan"), ("es", "Español"), ("fr", "Français"),
    ("de", "Deutsch"), ("ar", "العربية"), ("pt", "Português"), ("it", "Italiano"),
    ("kk", "Қазақша"), ("uz", "Oʻzbek"), ("ky", "Кыргызча"), ("tg", "Тоҷикӣ"),
    ("hy", "Հայերեն"), ("ka", "ქართული"), ("pl", "Polski"), ("cs", "Čeština"),
    ("sv", "Svenska"), ("nl", "Nederlands"), ("ro", "Română"), ("el", "Ελληνικά"),
    ("he", "עברית"), ("fa", "فارسی"), ("ur", "اردو"), ("hi", "हिन्दी"),
    ("bn", "বাংলা"), ("id", "Bahasa Indonesia"), ("ms", "Bahasa Melayu"), ("vi", "Tiếng Việt"),
    ("th", "ไทย"), ("ja", "日本語"), ("ko", "한국어"), ("zh", "中文"),
    ("sw", "Kiswahili"), ("am", "አማርኛ"), ("hu", "Magyar"), ("fi", "Suomi"),
]
LANG_FULL = {"ru", "en", "uk", "be", "tr", "az", "es", "fr", "de", "ar"}
RTL_LANGS = {"ar", "he", "fa", "ur"}

T = {}

T["ru"] = {
 "home":"Главная","shorts":"9:16 видео","create":"Создать","people":"Люди","profile":"Профиль",
 "login":"Войти","register":"Регистрация","logout":"Выйти","nickname":"Псевдоним","password":"Пароль",
 "country":"Страна","optional":"необязательно","new_post":"Пост","new_video":"Видео","new_short":"Видео 9:16",
 "choose_file":"Выберите фото или видео","description":"Описание","pseudo":"Псевдоним автора",
 "q_kids":"Подходит для детей?","q_danger":"Есть травмоопасные действия?","visibility":"Кто видит",
 "vis_you":"Только ты","vis_all":"Все","vis_subs":"Подписчики",
 "publish":"Опубликовать","save_draft":"В черновики","drafts":"Черновики","no_drafts":"Черновиков пока нет",
 "publish_draft":"Опубликовать","delete_draft":"Удалить","draft_saved":"Черновик сохранён",
 "like":"нравится","views":"просмотров","watching_now":"Смотрят сейчас","empty":"Пока пусто",
 "followers":"Подписчики","following":"Подписки","follow":"Подписаться","unfollow":"Отписаться",
 "settings":"Настройки","language":"Язык","theme":"Тема","dark":"Тёмная","light":"Светлая",
 "save":"Сохранить","saved":"Сохранено!","started_at":"Вход выполнен","version":"Версия",
 "wrong_pass":"Неверный ник или пароль","taken":"Такой ник уже занят","blocked":"Нецензурные слова запрещены",
 "uploaded":"Опубликовано!","posts_count":"Публикации","cover":"Шапка (обложка)",
 "yes":"Да","no":"Нет","storage_cloud":"Хранилище: облачное — всё сохраняется навсегда",
 "storage_local":"Хранилище: временное — при перезапуске сервера стирается",
}

T["en"] = {
 "home":"Home","shorts":"9:16 videos","create":"Create","people":"People","profile":"Profile",
 "login":"Log in","register":"Sign up","logout":"Log out","nickname":"Nickname","password":"Password",
 "country":"Country","optional":"optional","new_post":"Post","new_video":"Video","new_short":"9:16 video",
 "choose_file":"Choose photo or video","description":"Description","pseudo":"Author nickname",
 "q_kids":"Kid-friendly?","q_danger":"Dangerous actions?","visibility":"Who can see",
 "vis_you":"Only you","vis_all":"Everyone","vis_subs":"Subscribers",
 "publish":"Publish","save_draft":"Save draft","drafts":"Drafts","no_drafts":"No drafts yet",
 "publish_draft":"Publish","delete_draft":"Delete","draft_saved":"Draft saved",
 "like":"likes","views":"views","watching_now":"Watching now","empty":"Nothing here yet",
 "followers":"Followers","following":"Following","follow":"Follow","unfollow":"Unfollow",
 "settings":"Settings","language":"Language","theme":"Theme","dark":"Dark","light":"Light",
 "save":"Save","saved":"Saved!","started_at":"Signed in at","version":"Version",
 "wrong_pass":"Wrong nickname or password","taken":"This nickname is taken","blocked":"Bad words are not allowed",
 "uploaded":"Published!","posts_count":"Posts","cover":"Profile cover",
 "yes":"Yes","no":"No","storage_cloud":"Storage: cloud — everything is saved forever",
 "storage_local":"Storage: temporary — cleared on server restart",
}

# Остальные полностью переведённые языки добавляются ниже
def merge(code, extra):
    d = dict(T["en"]); d.update(extra); T[code] = d

# Полные переводы остальных языков
merge("uk", {
 "home":"Головна","shorts":"9:16 відео","create":"Створити","people":"Люди","profile":"Профіль",
 "login":"Увійти","register":"Реєстрація","logout":"Вийти","nickname":"Псевдонім","password":"Пароль",
 "country":"Країна","optional":"необов'язково","new_post":"Пост","new_video":"Відео","new_short":"Відео 9:16",
 "choose_file":"Виберіть фото або відео","description":"Опис","pseudo":"Псевдонім автора",
 "q_kids":"Підходить для дітей?","q_danger":"Є травмонебезпечні дії?","visibility":"Хто бачить",
 "vis_you":"Тільки ти","vis_all":"Усі","vis_subs":"Підписники",
 "publish":"Опублікувати","save_draft":"У чернетки","drafts":"Чернетки","no_drafts":"Чернеток поки немає",
 "publish_draft":"Опублікувати","delete_draft":"Видалити","draft_saved":"Чернетку збережено",
 "like":"подобається","views":"переглядів","watching_now":"Дивляться зараз","empty":"Поки порожньо",
 "followers":"Підписники","following":"Підписки","follow":"Підписатися","unfollow":"Відписатися",
 "settings":"Налаштування","language":"Мова","theme":"Тема","dark":"Темна","light":"Світла",
 "save":"Зберегти","saved":"Збережено!","started_at":"Вхід виконано","version":"Версія",
 "wrong_pass":"Невірний нік або пароль","taken":"Такий нік уже зайнятий","blocked":"Нецензурні слова заборонені",
 "uploaded":"Опубліковано!","posts_count":"Публікації","cover":"Шапка (обкладинка)",
 "yes":"Так","no":"Ні","storage_cloud":"Сховище: хмарне — усе зберігається назавжди",
 "storage_local":"Сховище: тимчасове — стирається при перезапуску",
})
merge("be", {
 "home":"Галоўная","shorts":"9:16 відэа","create":"Стварыць","people":"Людзі","profile":"Профіль",
 "login":"Увайсці","register":"Рэгістрацыя","logout":"Выйсці","nickname":"Псеўданім","password":"Пароль",
 "country":"Краіна","optional":"неабавязкова","new_post":"Пост","new_video":"Відэа","new_short":"Відэа 9:16",
 "choose_file":"Выберыце фота або відэа","description":"Апісанне","pseudo":"Псеўданім аўтара",
 "q_kids":"Падыходзіць для дзяцей?","q_danger":"Ёсць траманебяспечныя дзеянні?","visibility":"Хто бачыць",
 "vis_you":"Толькі ты","vis_all":"Усе","vis_subs":"Падпісчыкі",
 "publish":"Апублікаваць","save_draft":"У чарнавікі","drafts":"Чарнавікі","no_drafts":"Чарнавікоў пакуль няма",
 "publish_draft":"Апублікаваць","delete_draft":"Выдаліць","draft_saved":"Чарнавік захаваны",
 "like":"падабаецца","views":"праглядаў","watching_now":"Глядзяць зараз","empty":"Пакуль пуста",
 "followers":"Падпісчыкі","following":"Падпіскі","follow":"Падпісацца","unfollow":"Адпісацца",
 "settings":"Налады","language":"Мова","theme":"Тэма","dark":"Цёмная","light":"Светлая",
 "save":"Захаваць","saved":"Захавана!","started_at":"Уваход выкананы","version":"Версія",
 "wrong_pass":"Няправільны нік або пароль","taken":"Такі нік ужо заняты","blocked":"Нецэнзурныя словы забаронены",
 "uploaded":"Апублікавана!","posts_count":"Публікацыі","cover":"Шапка (абкладка)",
 "yes":"Так","no":"Не","storage_cloud":"Сховішча: воблачнае — усё захоўваецца назаўсёды",
 "storage_local":"Сховішча: часовае — сціраецца пры перазапуску",
})
merge("tr", {
 "home":"Ana Sayfa","shorts":"9:16 Videolar","create":"Oluştur","people":"Kişiler","profile":"Profil",
 "login":"Giriş","register":"Kayıt","logout":"Çıkış","nickname":"Takma ad","password":"Şifre",
 "country":"Ülke","optional":"isteğe bağlı","new_post":"Gönderi","new_video":"Video","new_short":"9:16 Video",
 "choose_file":"Fotoğraf veya video seç","description":"Açıklama","pseudo":"Yazar takma adı",
 "q_kids":"Çocuklara uygun mu?","q_danger":"Tehlikeli hareketler var mı?","visibility":"Kim görebilir",
 "vis_you":"Sadece sen","vis_all":"Herkes","vis_subs":"Aboneler",
 "publish":"Yayınla","save_draft":"Taslak kaydet","drafts":"Taslaklar","no_drafts":"Henüz taslak yok",
 "publish_draft":"Yayınla","delete_draft":"Sil","draft_saved":"Taslak kaydedildi",
 "like":"beğeni","views":"görüntülenme","watching_now":"Şimdi izliyorlar","empty":"Henüz boş",
 "followers":"Takipçiler","following":"Takipler","follow":"Takip et","unfollow":"Takibi bırak",
 "settings":"Ayarlar","language":"Dil","theme":"Tema","dark":"Koyu","light":"Açık",
 "save":"Kaydet","saved":"Kaydedildi!","started_at":"Giriş zamanı","version":"Sürüm",
 "wrong_pass":"Takma ad veya şifre yanlış","taken":"Bu takma ad alınmış","blocked":"Küfürler yasak",
 "uploaded":"Yayınlandı!","posts_count":"Gönderiler","cover":"Profil başlığı",
 "yes":"Evet","no":"Hayır","storage_cloud":"Depolama: bulut — her şey sonsuza kadar saklanır",
 "storage_local":"Depolama: geçici — yeniden başlatmada silinir",
})
merge("az", {
 "home":"Ana səhifə","shorts":"9:16 videolar","create":"Yarat","people":"İnsanlar","profile":"Profil",
 "login":"Daxil ol","register":"Qeydiyyat","logout":"Çıxış","nickname":"Ləqəb","password":"Şifrə",
 "country":"Ölkə","optional":"məcburi deyil","new_post":"Post","new_video":"Video","new_short":"9:16 Video",
 "choose_file":"Şəkil və ya video seç","description":"Təsvir","pseudo":"Müəllif ləqəbi",
 "q_kids":"Uşaqlara uyğundurmu?","q_danger":"Təhlükəli hərəkətlər varmı?","visibility":"Kim görə bilər",
 "vis_you":"Yalnız sən","vis_all":"Hamı","vis_subs":"Abunəçilər",
 "publish":"Dərc et","save_draft":"Layihəyə saxla","drafts":"Layihələr","no_drafts":"Layihə yoxdur",
 "publish_draft":"Dərc et","delete_draft":"Sil","draft_saved":"Layihə saxlanıldı",
 "like":"bəyənirəm","views":"baxış","watching_now":"İndi baxırlar","empty":"Hələ boşdur",
 "followers":"Abunəçilər","following":"Abunəliklər","follow":"Abunə ol","unfollow":"Abunəliyi ləğv et",
 "settings":"Parametrlər","language":"Dil","theme":"Tema","dark":"Tünd","light":"Ağ",
 "save":"Saxla","saved":"Saxlandı!","started_at":"Giriş vaxtı","version":"Versiya",
 "wrong_pass":"Ləqəb və ya şifrə səhvdir","taken":"Bu ləqəb artıq var","blocked":"Kobud sözlər qadağandır",
 "uploaded":"Dərc olundu!","posts_count":"Postlar","cover":"Profil başlığı",
 "yes":"Bəli","no":"Xeyr","storage_cloud":"Yaddaş: bulud — hər şey əbədi saxlanılır",
 "storage_local":"Yaddaş: müvəqqəti — yenidən başlatmada silinir",
})
merge("es", {
 "home":"Inicio","shorts":"Vídeos 9:16","create":"Crear","people":"Personas","profile":"Perfil",
 "login":"Entrar","register":"Registro","logout":"Salir","nickname":"Apodo","password":"Contraseña",
 "country":"País","optional":"opcional","new_post":"Publicación","new_video":"Vídeo","new_short":"Vídeo 9:16",
 "choose_file":"Elige foto o vídeo","description":"Descripción","pseudo":"Apodo del autor",
 "q_kids":"¿Apto para niños?","q_danger":"¿Acciones peligrosas?","visibility":"Quién lo ve",
 "vis_you":"Solo tú","vis_all":"Todos","vis_subs":"Suscriptores",
 "publish":"Publicar","save_draft":"Guardar borrador","drafts":"Borradores","no_drafts":"Aún no hay borradores",
 "publish_draft":"Publicar","delete_draft":"Borrar","draft_saved":"Borrador guardado",
 "like":"me gusta","views":"visualizaciones","watching_now":"Viendo ahora","empty":"Aún vacío",
 "followers":"Seguidores","following":"Siguiendo","follow":"Seguir","unfollow":"Dejar de seguir",
 "settings":"Ajustes","language":"Idioma","theme":"Tema","dark":"Oscuro","light":"Claro",
 "save":"Guardar","saved":"¡Guardado!","started_at":"Conectado a las","version":"Versión",
 "wrong_pass":"Apodo o contraseña incorrectos","taken":"Ese apodo ya existe","blocked":"Palabras groseras no permitidas",
 "uploaded":"¡Publicado!","posts_count":"Publicaciones","cover":"Portada del perfil",
 "yes":"Sí","no":"No","storage_cloud":"Almacenamiento: nube — todo se guarda para siempre",
 "storage_local":"Almacenamiento: temporal — se borra al reiniciar",
})
merge("fr", {
 "home":"Accueil","shorts":"Vidéos 9:16","create":"Créer","people":"Personnes","profile":"Profil",
 "login":"Connexion","register":"S'inscrire","logout":"Se déconnecter","nickname":"Pseudonyme","password":"Mot de passe",
 "country":"Pays","optional":"facultatif","new_post":"Publication","new_video":"Vidéo","new_short":"Vidéo 9:16",
 "choose_file":"Choisis une photo ou une vidéo","description":"Description","pseudo":"Pseudonyme de l'auteur",
 "q_kids":"Convient aux enfants ?","q_danger":"Actions dangereuses ?","visibility":"Qui peut voir",
 "vis_you":"Toi seulement","vis_all":"Tout le monde","vis_subs":"Abonnés",
 "publish":"Publier","save_draft":"Enregistrer le brouillon","drafts":"Brouillons","no_drafts":"Pas encore de brouillons",
 "publish_draft":"Publier","delete_draft":"Supprimer","draft_saved":"Brouillon enregistré",
 "like":"j'aime","views":"vues","watching_now":"En train de regarder","empty":"Encore vide",
 "followers":"Abonnés","following":"Abonnements","follow":"Suivre","unfollow":"Ne plus suivre",
 "settings":"Réglages","language":"Langue","theme":"Thème","dark":"Sombre","light":"Clair",
 "save":"Enregistrer","saved":"Enregistré !","started_at":"Connecté à","version":"Version",
 "wrong_pass":"Pseudonyme ou mot de passe incorrect","taken":"Ce pseudonyme existe déjà","blocked":"Gros mots interdits",
 "uploaded":"Publié !","posts_count":"Publications","cover":"Bannière du profil",
 "yes":"Oui","no":"Non","storage_cloud":"Stockage : cloud — tout est gardé pour toujours",
 "storage_local":"Stockage : temporaire — effacé au redémarrage",
})
merge("de", {
 "home":"Start","shorts":"9:16-Videos","create":"Erstellen","people":"Leute","profile":"Profil",
 "login":"Anmelden","register":"Registrieren","logout":"Abmelden","nickname":"Spitzname","password":"Passwort",
 "country":"Land","optional":"optional","new_post":"Beitrag","new_video":"Video","new_short":"9:16-Video",
 "choose_file":"Foto oder Video wählen","description":"Beschreibung","pseudo":"Autorenname",
 "q_kids":"Kindergeeignet?","q_danger":"Gefährliche Aktionen?","visibility":"Wer sieht es",
 "vis_you":"Nur du","vis_all":"Alle","vis_subs":"Abonnenten",
 "publish":"Veröffentlichen","save_draft":"Entwurf speichern","drafts":"Entwürfe","no_drafts":"Noch keine Entwürfe",
 "publish_draft":"Veröffentlichen","delete_draft":"Löschen","draft_saved":"Entwurf gespeichert",
 "like":"Gefällt mir","views":"Aufrufe","watching_now":"Schauen gerade","empty":"Noch leer",
 "followers":"Follower","following":"Folgt","follow":"Folgen","unfollow":"Entfolgen",
 "settings":"Einstellungen","language":"Sprache","theme":"Thema","dark":"Dunkel","light":"Hell",
 "save":"Speichern","saved":"Gespeichert!","started_at":"Angemeldet um","version":"Version",
 "wrong_pass":"Falscher Spitzname oder Passwort","taken":"Dieser Name ist vergeben","blocked":"Unhöfliche Wörter verboten",
 "uploaded":"Veröffentlicht!","posts_count":"Beiträge","cover":"Profilbanner",
 "yes":"Ja","no":"Nein","storage_cloud":"Speicher: Cloud — alles bleibt für immer",
 "storage_local":"Speicher: temporär — wird beim Neustart gelöscht",
})
merge("ar", {
 "home":"الرئيسية","shorts":"فيديوهات 9:16","create":"إنشاء","people":"الأشخاص","profile":"الملف",
 "login":"تسجيل الدخول","register":"إنشاء حساب","logout":"تسجيل الخروج","nickname":"الاسم المستعار","password":"كلمة السر",
 "country":"البلد","optional":"اختياري","new_post":"منشور","new_video":"فيديو","new_short":"فيديو 9:16",
 "choose_file":"اختر صورة أو فيديو","description":"الوصف","pseudo":"اسم المؤلف",
 "q_kids":"مناسب للأطفال؟","q_danger":"أفعال خطرة؟","visibility":"من يرى",
 "vis_you":"أنت فقط","vis_all":"الجميع","vis_subs":"المشتركون",
 "publish":"نشر","save_draft":"حفظ كمسودة","drafts":"المسودات","no_drafts":"لا مسودات بعد",
 "publish_draft":"نشر","delete_draft":"حذف","draft_saved":"تم حفظ المسودة",
 "like":"إعجاب","views":"مشاهدات","watching_now":"يشاهدون الآن","empty":"فارغ حتى الآن",
 "followers":"المتابعون","following":"يتابع","follow":"متابعة","unfollow":"إلغاء المتابعة",
 "settings":"الإعدادات","language":"اللغة","theme":"السمة","dark":"داكنة","light":"فاتحة",
 "save":"حفظ","saved":"تم الحفظ!","started_at":"وقت الدخول","version":"الإصدار",
 "wrong_pass":"الاسم أو كلمة السر خاطئة","taken":"هذا الاسم محجوز","blocked":"الكلمات النابئة ممنوعة",
 "uploaded":"تم النشر!","posts_count":"المنشورات","cover":"غلاف الملف",
 "yes":"نعم","no":"لا","storage_cloud":"التخزين: سحابي — كل شيء يُحفظ للأبد",
 "storage_local":"التخزين: مؤقت — يُمسح عند إعادة التشغيل",
})

# ---------- Облако: helpers ----------
def sb_rest(path, method="GET", data=None):
    url = SUPABASE_URL + path
    body = json.dumps(data).encode("utf-8") if data is not None else None
    req = urllib.request.Request(url, data=body, method=method)
    req.add_header("apikey", SUPABASE_KEY)
    req.add_header("Authorization", "Bearer " + SUPABASE_KEY)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, timeout=20) as r:
        raw = r.read()
    return json.loads(raw) if raw else None

def sb_upload(path, data, ctype):
    url = "%s/storage/v1/object/%s/%s" % (SUPABASE_URL, SB_BUCKET, path)
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("apikey", SUPABASE_KEY)
    req.add_header("Authorization", "Bearer " + SUPABASE_KEY)
    req.add_header("Content-Type", ctype)
    req.add_header("x-upsert", "true")
    with urllib.request.urlopen(req, timeout=120) as r:
        r.read()
    return "%s/storage/v1/object/public/%s/%s" % (SUPABASE_URL, SB_BUCKET, path)

def sb_delete_row(table, col, val):
    try:
        sb_rest("/rest/v1/%s?%s=eq.%s" % (table, col, val), method="DELETE")
    except Exception:
        pass

def row_user(u):
    return {"nickname": u, "pass": USERS[u]["pass"], "country": USERS[u]["country"],
            "avatar": USERS[u]["avatar"], "header": USERS[u]["header"], "joined": USERS[u]["joined"]}
def row_post(pid, p):
    return {"id": pid, "author": p["author"], "kind": p["kind"], "desc": p["desc"],
            "media": p["media"], "mtype": p["mtype"], "kids": p["kids"], "danger": p["danger"],
            "vis": p["vis"], "likes": p["likes"], "views": p["views"], "created": p["created"]}
def row_draft(pid, p):
    return {"id": pid, "author": p["author"], "kind": p["kind"], "desc": p["desc"],
            "media": p["media"], "mtype": p["mtype"], "kids": p["kids"], "danger": p["danger"],
            "vis": p["vis"], "created": p["created"]}

def push_user(nick):
    if USE_CLOUD:
        try: sb_rest("/rest/v1/users?on_conflict=nickname", method="POST", data=row_user(nick))
        except Exception: pass

def push_post(pid):
    if USE_CLOUD:
        try: sb_rest("/rest/v1/posts?on_conflict=id", method="POST", data=row_post(pid, POSTS[pid]))
        except Exception: pass

def push_draft(pid):
    if USE_CLOUD:
        try: sb_rest("/rest/v1/drafts?on_conflict=id", method="POST", data=row_draft(pid, DRAFTS[pid]))
        except Exception: pass

def delete_draft_cloud(pid):
    if USE_CLOUD:
        sb_delete_row("drafts", "id", pid)

def push_follow(a, b):
    if USE_CLOUD:
        try: sb_rest("/rest/v1/follows", method="POST", data={"follower": a, "target": b})
        except Exception: pass

def delete_follow(a, b):
    if USE_CLOUD:
        try: sb_rest("/rest/v1/follows?follower=eq.%s&target=eq.%s" % (a, b), method="DELETE")
        except Exception: pass

def load_cloud():
    global USERS, POSTS, DRAFTS, FOLLOWS
    if not USE_CLOUD:
        return
    try:
        rows = sb_rest("/rest/v1/users?select=*")
        for r in rows or []:
            USERS[r["nickname"]] = {"pass": r.get("pass", ""), "country": r.get("country", ""),
                                    "avatar": r.get("avatar", ""), "header": r.get("header", ""),
                                    "joined": r.get("joined", "")}
        rows = sb_rest("/rest/v1/posts?select=*")
        for r in rows or []:
            POSTS[r["id"]] = {"author": r["author"], "kind": r["kind"], "desc": r.get("desc", ""),
                              "media": r["media"], "mtype": r.get("mtype", ""), "kids": bool(r.get("kids")),
                              "danger": bool(r.get("danger")), "vis": r.get("vis", "all"),
                              "likes": r.get("likes") or [], "views": int(r.get("views") or 0),
                              "created": r.get("created", "")}
        rows = sb_rest("/rest/v1/drafts?select=*")
        for r in rows or []:
            DRAFTS[r["id"]] = {"author": r["author"], "kind": r["kind"], "desc": r.get("desc", ""),
                               "media": r["media"], "mtype": r.get("mtype", ""), "kids": bool(r.get("kids")),
                               "danger": bool(r.get("danger")), "vis": r.get("vis", "all"),
                               "created": r.get("created", "")}
        rows = sb_rest("/rest/v1/follows?select=*")
        for r in rows or []:
            FOLLOWS.add((r["follower"], r["target"]))
    except Exception:
        pass

def save_media(filename, data, ctype):
    ext = (os.path.splitext(filename or "")[1] or ".bin").lower()
    if ctype.startswith("video"): ext = ext or ".mp4"
    name = uuid.uuid4().hex + ext
    if USE_CLOUD:
        return sb_upload("media/" + name, data, ctype or "application/octet-stream")
    with open(os.path.join(MEDIA_DIR, name), "wb") as f:
        f.write(data)
    return "local:" + name

def media_src(path):
    if not path: return ""
    if path.startswith("local:"):
        return "/media/" + path[6:]
    return path

# ---------- Шаблоны ----------
LOGO_SVG = """<svg class="logo" viewBox="0 0 40 40"><defs><linearGradient id="lg" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#7c4dff"/><stop offset="1" stop-color="#00b8d4"/></linearGradient></defs><rect width="40" height="40" rx="10" fill="url(#lg)"/><text x="13" y="28" font-size="18" font-weight="800" fill="#fff" text-anchor="middle" font-family="Arial">M</text><circle cx="29" cy="21" r="7" fill="#fff"/><path d="M26.5 17.5l6 3.5-6 3.5z" fill="#7c4dff"/></svg>"""

TPL_BASE = """<!doctype html>
<html lang="{{LANG}}" dir="{{DIR}}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{TITLE}} — Miemu</title>
<style>
:root{--bg:#ffffff;--fg:#14142a;--card:#f3f3fa;--accent:#7c4dff;--muted:#63677a;--line:#e2e2f0}
body.dark{--bg:#12121f;--fg:#f1f1fa;--card:#1e1e32;--muted:#9d9db6;--line:#2c2c48}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font-family:Arial,Helvetica,sans-serif;padding-bottom:78px}
header{display:flex;align-items:center;gap:10px;padding:10px 14px;position:sticky;top:0;background:var(--bg);z-index:5}
.logo{width:36px;height:36px;flex:0 0 auto}
.appname{font-weight:800;font-size:20px;letter-spacing:.5px}
.spacer{flex:1}
.avatar-mini{width:36px;height:36px;border-radius:50%;object-fit:cover;background:var(--card)}
main{max-width:540px;margin:0 auto;padding:0 12px}
.carousel{display:flex;gap:14px;overflow-x:auto;padding:10px 2px;scrollbar-width:none}
.carousel::-webkit-scrollbar{display:none}
.carousel .who{display:flex;flex-direction:column;align-items:center;min-width:58px;font-size:12px;color:var(--muted);text-decoration:none}
.carousel img,.carousel .ph{width:52px;height:52px;border-radius:50%;object-fit:cover;border:2px solid var(--accent)}
.ph{display:flex;align-items:center;justify-content:center;background:var(--card);color:var(--muted);font-weight:700}
.card{background:var(--card);border-radius:14px;margin:12px 0;overflow:hidden}
.card video,.card img.media{width:100%;max-height:70vh;object-fit:cover;display:block;background:#000}
.card .bar{padding:10px 12px}
.row{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
.grow{flex:1}
.small{color:var(--muted);font-size:13px}
a{color:var(--fg)}
button,.btn{background:var(--accent);color:#fff;border:0;border-radius:10px;padding:10px 16px;font-size:15px;font-weight:700;text-decoration:none;display:inline-block;cursor:pointer}
.ghost{background:transparent;color:var(--fg);border:1px solid var(--line)}
.mini{padding:7px 12px;font-size:13px;border-radius:8px}
.danger{background:#e05555}
input,select,textarea{width:100%;padding:11px;border-radius:10px;border:1px solid var(--line);background:var(--bg);color:var(--fg);font-size:15px;margin:4px 0 10px;font-family:inherit}
nav.bottom{position:fixed;bottom:0;left:0;right:0;display:flex;background:var(--bg);border-top:1px solid var(--line);z-index:9;direction:ltr}
nav.bottom a{flex:1;text-align:center;padding:7px 0 9px;text-decoration:none;color:var(--muted);font-size:11px}
nav.bottom a .ic{display:block;font-size:21px}
nav.bottom a.on{color:var(--accent);font-weight:700}
.center{text-align:center}
.msg{padding:10px 14px;border-radius:10px;margin:10px 0;background:var(--card)}
.ok{color:#2e9e5b;font-weight:700}.err{color:#e05555;font-weight:700}
.badge{background:var(--accent);color:#fff;border-radius:8px;padding:2px 8px;font-size:12px}
h2{margin:16px 0 8px}
.grid2{display:grid;grid-template-columns:1fr 1fr;gap:10px}
.grid2 .card{margin:0}
.grid2 video,.grid2 img.media{max-height:200px}
.formlabel{font-size:13px;color:var(--muted);margin:10px 0 2px}
.check{display:flex;align-items:center;gap:8px;margin:6px 0;font-size:14px}
.check input{width:auto;margin:0}
.radio-line{display:flex;gap:14px;align-items:center;margin:2px 0 8px;font-size:14px}
.radio-line input{width:auto;margin:0}
.prof-head{height:110px;border-radius:14px;background:linear-gradient(120deg,#7c4dff,#00b8d4);background-size:cover;background-position:center;margin-top:8px}
.prof-row{display:flex;align-items:center;gap:12px;margin-top:-34px;padding:0 12px}
.prof-row img{width:72px;height:72px;border-radius:50%;object-fit:cover;border:3px solid var(--bg);background:var(--card)}
.counts{display:flex;gap:16px;margin:10px 0}
.counts div span{display:block;font-weight:800;font-size:17px}
.counts div{font-size:12px;color:var(--muted)}
.tabs{display:flex;gap:8px;margin:8px 0}
.tabs a{padding:8px 14px;border-radius:10px;text-decoration:none;background:var(--card);color:var(--muted);font-weight:600;font-size:14px}
.tabs a.on{background:var(--accent);color:#fff}
.empty-box{padding:26px 12px;text-align:center;color:var(--muted)}
iframe,embed{max-width:100%}
@media(min-width:800px){main{max-width:760px}.grid2{grid-template-columns:1fr 1fr 1fr}}
</style>
</head>
<body class="{{THEME}}">
<header>
{{LOGO}}
<div class="appname">Miemu</div>
<div class="spacer"></div>
{{HEADER_RIGHT}}
</header>
<main>{{BODY}}</main>
<nav class="bottom">{{NAV}}</nav>
</body>
</html>"""

def build_nav(active, L):
    items = [("home", "&#127968;", "/"), ("shorts", "&#9889;", "/shorts"),
             ("create", "&#10133;", "/create"), ("people", "&#128101;", "/people"),
             ("profile", "&#128100;", "/profile")]
    out = []
    for key, icon, href in items:
        cls = ' class="on"' if key == active else ""
        out.append('<a href="%s"%s><span class="ic">%s</span>%s</a>' % (href, cls, icon, esc(L[key])))
    return "".join(out)

def page(title, body, L, lang_code, active="", user=None):
    theme = request.cookies.get("miemu_theme", "dark")
    dir_ = "rtl" if lang_code in RTL_LANGS else "ltr"
    if user:
        right = '<a href="/profile"><img class="avatar-mini" src="%s" alt=""></a>' % (media_src(USERS[user].get("avatar")) or "")
    else:
        right = '<a class="btn mini" href="/login">%s</a>' % esc(L["login"])
    out = TPL_BASE
    out = out.replace("{{LANG}}", lang_code).replace("{{DIR}}", dir_)
    out = out.replace("{{THEME}}", "dark" if theme == "dark" else "")
    out = out.replace("{{TITLE}}", esc(title))
    out = out.replace("{{LOGO}}", LOGO_SVG)
    out = out.replace("{{HEADER_RIGHT}}", right)
    out = out.replace("{{BODY}}", body)
    out = out.replace("{{NAV}}", build_nav(active, L))
    return out

def set_cookie(resp, name, val):
    resp.set_cookie(name, val, max_age=31536000, httponly=True, samesite="Lax")
    return resp

def pick_lang():
    c = request.cookies.get("miemu_lang")
    if c in T:
        return c
    al = request.headers.get("Accept-Language", "")
    for part in al.split(","):
        code = part.split(";")[0].strip().split("-")[0].lower()
        if code in LANG_FULL:
            return code
    return "ru"

def L_for(code):
    t = T.get(code)
    if t:
        return t
    return T["ru"] if code == "ru" else T["en"]

def cur_user():
    tok = request.cookies.get("miemu_sess")
    with LOCK:
        return SESSIONS.get(tok or "")

def touch(nick):
    with LOCK:
        LAST_SEEN[nick] = time.time()

def now_iso():
    return datetime.datetime.utcnow().strftime("%Y-%m-%d %H:%M")

import datetime

def esc(s):
    return html.escape(str(s or ""))

def visible_post(p, nick):
    if p["vis"] == "all": return True
    if not nick: return False
    if p["vis"] == "you": return p["author"] == nick
    if p["vis"] == "subs": return p["author"] == nick or (nick, p["author"]) in FOLLOWS
    return False

def card_html(pid, p, L, nick, small=False):
    src = media_src(p["media"])
    inner = '<video class="media" src="%s" controls playsinline></video>' % esc(src) if p["mtype"].startswith("video") \
        else '<img class="media" src="%s" alt="">' % esc(src)
    liked = nick in p["likes"] if nick else False
    like_word = esc(L["like"])
    kind_badge = {"short": '<span class="badge">9:16</span>'}.get(p["kind"], "")
    vis_note = "" if p["vis"] == "all" else ' <span class="small">(%s)</span>' % esc(L["vis_" + p["vis"]] if p["vis"] in ("you", "subs") else "")
    bar = ('<div class="bar">'
           '<div class="row"><a href="/u/%s"><b>%s</b></a> %s<span class="small">%s</span></div>'
           '<div>%s</div>'
           '<div class="row" style="margin-top:8px">'
           '<form method="post" action="/like/%s" class="grow" style="flex:0">'
           '<button class="mini ghost" %s>&#9829; %s</button></form>'
           '<span class="small">&#128065; %s %s</span></div></div>'
           ) % (esc(p["author"]), esc(p["author"]), kind_badge, esc(p["created"]),
                esc(p["desc"]), pid, "disabled" if not nick else ("style='color:#e05555'" if liked else ""),
                like_word, p["views"], esc(L["views"]))
    return '<div class="card">%s%s</div>' % (inner, bar)

def online_users():
    cut = time.time() - 300
    with LOCK:
        return [n for n, t in LAST_SEEN.items() if t > cut]

# ---------- Сессии (перепределяем с проверкой) ----------
def cur_user():
    tok = request.cookies.get("miemu_sess")
    if not tok or tok not in SESSIONS:
        return ""
    nick = SESSIONS[tok][0]
    return nick if nick in USERS else ""

def new_session(nick):
    tok = secrets.token_hex(16)
    with LOCK:
        SESSIONS[tok] = (nick, time.time())
    return tok

# ---------- Страницы ----------
@app.route("/")
def home():
    lang = pick_lang(); L = L_for(lang)
    nick = cur_user()
    if nick: touch(nick)
    with LOCK:
        items = [(pid, p) for pid, p in POSTS.items() if visible_post(p, nick)]
        items.sort(key=lambda x: x[1]["created"], reverse=True)
        on = online_users()[:12]
    car = ""
    if on:
        cells = []
        for n in on:
            av = media_src(USERS[n].get("avatar"))
            img = ('<img src="%s" alt="">' % esc(av)) if av else ('<span class="ph">%s</span>' % esc(n[:1].upper()))
            cells.append('<a class="who" href="/u/%s">%s<span>%s</span></a>' % (esc(n), img, esc(n)))
        car = ('<h2>%s</h2><div class="carousel">%s</div>'
               ) % (esc(L["watching_now"]), "".join(cells))
    cards = "".join(card_html(pid, p, L, nick) for pid, p in items) or \
        '<div class="empty-box">%s</div>' % esc(L["empty"])
    ok_msg = '<div class="msg ok">%s</div>' % esc(L["uploaded"]) if request.args.get("ok") else ""
    return page(L["home"], ok_msg + car + cards, L, lang, "home", nick)

@app.route("/shorts")
def shorts():
    lang = pick_lang(); L = L_for(lang)
    nick = cur_user()
    if nick: touch(nick)
    with LOCK:
        items = [(pid, p) for pid, p in POSTS.items() if p["kind"] == "short" and visible_post(p, nick)]
        items.sort(key=lambda x: x[1]["created"], reverse=True)
    cards = '<div class="grid2">' + "".join(card_html(pid, p, L, nick, small=True) for pid, p in items) + "</div>" \
        if items else '<div class="empty-box">%s</div>' % esc(L["empty"])
    return page(L["shorts"], cards, L, lang, "shorts", nick)

@app.route("/people")
def people():
    lang = pick_lang(); L = L_for(lang)
    nick = cur_user()
    if nick: touch(nick)
    with LOCK:
        names = sorted(USERS.keys(), key=str.lower)
    rows = []
    for n in names:
        av = media_src(USERS[n].get("avatar"))
        img = ('<img src="%s" alt="" style="width:46px;height:46px;border-radius:50%%;object-fit:cover">' % esc(av)) \
            if av else ('<span class="ph" style="width:46px;height:46px;border-radius:50%%;font-size:18px">%s</span>' % esc(n[:1].upper()))
        cnt = sum(1 for a, b in FOLLOWS if b == n)
        btn = ""
        if nick and nick != n:
            following = (nick, n) in FOLLOWS
            btn = ('<form method="post" action="/follow/%s"><button class="mini %s">%s</button></form>'
                   ) % (esc(n), "ghost" if following else "", esc(L["unfollow"] if following else L["follow"]))
        rows.append('<div class="card"><div class="bar"><div class="row">%s<a href="/u/%s"><b>%s</b></a>'
                    '<span class="grow"></span>%s</div><div class="small">%s %d</div></div></div>'
                    ) % (img, esc(n), esc(n), btn, esc(L["followers"]), cnt)
    body = "".join(rows) or '<div class="empty-box">%s</div>' % esc(L["empty"])
    return page(L["people"], body, L, lang, "people", nick)

@app.route("/profile")
@app.route("/u/<name>")
def profile(name=None):
    lang = pick_lang(); L = L_for(lang)
    me = cur_user()
    if name is None:
        if not me:
            return redirect("/login")
        name = me
    if name not in USERS:
        return page(L["empty"], '<div class="empty-box">%s</div>' % esc(L["empty"]), L, lang, "", me)
    touch(me) if me else None
    u = USERS[name]
    with LOCK:
        my_posts = [(pid, p) for pid, p in POSTS.items()
                    if p["author"] == name and (me == name or visible_post(p, me))]
        my_posts.sort(key=lambda x: x[1]["created"], reverse=True)
        drafts = [(pid, d) for pid, d in DRAFTS.items() if d["author"] == name] if me == name else []
        fols = sum(1 for a, b in FOLLOWS if b == name)
        folg = sum(1 for a, b in FOLLOWS if a == name)
    head = media_src(u.get("header"))
    style = ' style="background-image:url(%s)"' % esc(head) if head else ""
    av = media_src(u.get("avatar"))
    img = ('<img src="%s" alt="">' % esc(av)) if av else ('<span class="ph" style="width:72px;height:72px;font-size:26px">%s</span>' % esc(name[:1].upper()))
    follow_btn = ""
    if me and me != name:
        following = (me, name) in FOLLOWS
        follow_btn = ('<form method="post" action="/follow/%s" style="margin-top:8px">'
                      '<button class="mini %s">%s</button></form>'
                      ) % (esc(name), "ghost" if following else "", esc(L["unfollow"] if following else L["follow"]))
    top = ('<div class="prof-head"%s></div><div class="prof-row">%s<div><b style="font-size:18px">%s</b>'
           '<div class="small">%s</div>%s</div></div>'
           '<div class="counts"><div><span>%d</span>%s</div><div><span>%d</span>%s</div>'
           '<div><span>%d</span>%s</div></div>'
           ) % (style, img, esc(name), esc(u.get("country", "")) if u.get("country") else "", follow_btn,
                len(my_posts), esc(L["posts_count"]), fols, esc(L["followers"]), folg, esc(L["following"]))
    cards = '<div class="grid2">' + "".join(card_html(pid, p, L, me) for pid, p in my_posts) + "</div>" \
        if my_posts else '<div class="empty-box">%s</div>' % esc(L["empty"])
    draft_html = ""
    if drafts:
        cells = []
        for pid, d in drafts:
            src = media_src(d["media"])
            inner = '<video class="media" src="%s" controls playsinline></video>' % esc(src) if d["mtype"].startswith("video") \
                else '<img class="media" src="%s" alt="">' % esc(src)
            cells.append('<div class="card">%s<div class="bar"><div class="row">'
                         '<form method="post" action="/draft_publish/%s"><button class="mini">%s</button></form>'
                         '<form method="post" action="/draft_delete/%s"><button class="mini danger ghost">%s</button></form>'
                         '</div></div></div>'
                         ) % (inner, pid, esc(L["publish_draft"]), pid, esc(L["delete_draft"]))
        draft_html = ('<h2>%s</h2><div class="grid2">%s</div>'
                      ) % (esc(L["drafts"]), "".join(cells)) if cells else \
                     '<h2>%s</h2><div class="empty-box">%s</div>' % (esc(L["drafts"]), esc(L["no_drafts"]))
    return page(L["profile"], top + draft_html + "<h2>%s</h2>" % esc(L["posts_count"]) + cards, L, lang, "profile", me)

@app.route("/register", methods=["GET", "POST"])
def register():
    lang = pick_lang(); L = L_for(lang)
    if request.method == "GET":
        form = ('<div class="card"><div class="bar"><form method="post" enctype="multipart/form-data">'
                '<div class="formlabel">%s</div><input name="nickname" required>'
                '<div class="formlabel">%s</div><input name="password" type="password" required>'
                '<div class="formlabel">%s <span class="small">(%s)</span></div><input name="country">'
                '<div class="formlabel">%s</div><input name="avatar" type="file" accept="image/*">'
                '<div class="formlabel">%s</div><input name="header" type="file" accept="image/*">'
                '<button>%s</button></form>'
                '<div class="small center" style="margin-top:8px"><a href="/login">%s</a></div></div></div>'
                ) % (esc(L["nickname"]), esc(L["password"]), esc(L["country"]), esc(L["optional"]),
                     esc(L["profile"]), esc(L["cover"]), esc(L["register"]), esc(L["login"]))
        return page(L["register"], form, L, lang, "", None)
    nick = (request.form.get("nickname") or "").strip()[:24]
    pw = request.form.get("password") or ""
    if not nick or not pw or has_bad_words(nick):
        return redirect("/register")
    with LOCK:
        if nick in USERS:
            return page(L["register"], '<div class="msg err">%s</div><a class="btn" href="/register">%s</a>'
                        % (esc(L["taken"]), esc(L["register"])), L, lang, "", None)
        USERS[nick] = {"pass": hash_pass(pw), "country": (request.form.get("country") or "").strip()[:30],
                       "avatar": "", "header": "", "joined": now_iso()}
    for field, key in (("avatar", "avatar"), ("header", "header")):
        f = request.files.get(field)
        if f and f.filename:
            data = f.read()
            if len(data) <= 8 * 1024 * 1024:
                USERS[nick][key] = save_media(f.filename, data, f.mimetype or "image/jpeg")
    push_user(nick)
    tok = new_session(nick)
    resp = make_response(redirect("/"))
    resp.set_cookie("miemu_sess", tok, max_age=31536000, httponly=True, samesite="Lax")
    return resp

from flask import make_response

def hash_pass(pw):
    salt = secrets.token_hex(8)
    return salt + "$" + hashlib.sha256((salt + pw).encode("utf-8")).hexdigest()

def check_pass(pw, stored):
    try:
        salt, h = stored.split("$", 1)
    except ValueError:
        return False
    return hashlib.sha256((salt + pw).encode("utf-8")).hexdigest() == h

@app.route("/login", methods=["GET", "POST"])
def login():
    lang = pick_lang(); L = L_for(lang)
    if request.method == "GET":
        form = ('<div class="card"><div class="bar"><form method="post">'
                '<div class="formlabel">%s</div><input name="nickname" required>'
                '<div class="formlabel">%s</div><input name="password" type="password" required>'
                '<button>%s</button></form>'
                '<div class="small center" style="margin-top:8px"><a href="/register">%s</a></div></div></div>'
                ) % (esc(L["nickname"]), esc(L["password"]), esc(L["login"]), esc(L["register"]))
        return page(L["login"], form, L, lang, "", None)
    nick = (request.form.get("nickname") or "").strip()[:24]
    with LOCK:
        u = USERS.get(nick)
        if not u or not check_pass(request.form.get("password") or "", u["pass"]):
            return page(L["login"], '<div class="msg err">%s</div><a class="btn" href="/login">%s</a>'
                        % (esc(L["wrong_pass"]), esc(L["login"])), L, lang, "", None)
    tok = new_session(nick)
    resp = make_response(redirect("/"))
    resp.set_cookie("miemu_sess", tok, max_age=31536000, httponly=True, samesite="Lax")
    return resp

@app.route("/logout")
def logout():
    tok = request.cookies.get("miemu_sess")
    with LOCK:
        SESSIONS.pop(tok, None)
    return redirect("/")

MIME_BY_EXT = {".mp4": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm", ".m4v": "video/mp4",
               ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png", ".gif": "image/gif",
               ".webp": "image/webp", ".heic": "image/heic"}

@app.route("/create", methods=["GET", "POST"])
def create():
    lang = pick_lang(); L = L_for(lang)
    me = cur_user()
    if not me:
        return redirect("/login")
    touch(me)
    if request.method == "GET":
        form = ('<div class="card"><div class="bar"><form method="post" enctype="multipart/form-data">'
                '<div class="formlabel">%s</div>'
                '<div class="radio-line"><label><input type="radio" name="kind" value="post" checked> %s</label>'
                '<label><input type="radio" name="kind" value="video"> %s</label>'
                '<label><input type="radio" name="kind" value="short"> %s</label></div>'
                '<div class="formlabel">%s</div><input name="media" type="file" accept="video/*,image/*" required>'
                '<div class="formlabel">%s</div><textarea name="desc" rows="3"></textarea>'
                '<div class="formlabel">%s</div><input name="pseudo" value="%s">'
                '<div class="formlabel">%s</div>'
                '<div class="radio-line"><label><input type="radio" name="kids" value="1"> %s</label>'
                '<label><input type="radio" name="kids" value="0" checked> %s</label></div>'
                '<div class="formlabel">%s</div>'
                '<div class="radio-line"><label><input type="radio" name="danger" value="0" checked> %s</label>'
                '<label><input type="radio" name="danger" value="1"> %s</label></div>'
                '<div class="formlabel">%s</div>'
                '<select name="vis"><option value="all">%s</option><option value="subs">%s</option>'
                '<option value="you">%s</option></select>'
                '<div class="row">'
                '<button name="action" value="publish">%s</button>'
                '<button name="action" value="draft" class="ghost">%s</button></div>'
                '</form></div></div>'
                ) % (esc(L["create"]), esc(L["new_post"]), esc(L["new_video"]), esc(L["new_short"]),
                     esc(L["choose_file"]), esc(L["description"]), esc(L["pseudo"]), esc(me),
                     esc(L["q_kids"]), esc(L["yes"]), esc(L["no"]),
                     esc(L["q_danger"]), esc(L["no"]), esc(L["yes"]),
                     esc(L["visibility"]), esc(L["vis_all"]), esc(L["vis_subs"]), esc(L["vis_you"]),
                     esc(L["publish"]), esc(L["save_draft"]))
        return page(L["create"], form, L, lang, "create", me)
    f = request.files.get("media")
    kind = request.form.get("kind", "post")
    desc = (request.form.get("desc") or "").strip()[:500]
    pseudo = (request.form.get("pseudo") or "").strip()[:24] or me
    kids = request.form.get("kids") == "1"
    danger = request.form.get("danger") == "1"
    vis = request.form.get("vis", "all")
    if vis not in ("all", "subs", "you"):
        vis = "all"
    if has_bad_words(desc) or has_bad_words(pseudo):
        msg = '<div class="msg err">%s</div><a class="btn" href="/create">%s</a>' % (esc(L["blocked"]), esc(L["create"]))
        return page(L["create"], msg, L, lang, "create", me)
    if not f or not f.filename:
        return redirect("/create")
    data = f.read()
    if len(data) > 75 * 1024 * 1024:
        return redirect("/create")
    ctype = f.mimetype or MIME_BY_EXT.get(os.path.splitext(f.filename)[1].lower(), "application/octet-stream")
    media = save_media(f.filename, data, ctype)
    pid = uuid.uuid4().hex
    item = {"author": me, "kind": kind, "desc": desc, "media": media, "mtype": ctype,
            "kids": kids, "danger": danger, "vis": vis, "created": now_iso()}
    action = request.form.get("action", "publish")
    if action == "draft":
        item["likes"] = []; item["views"] = 0
        with LOCK:
            DRAFTS[pid] = item
        push_draft(pid)
        return redirect("/profile?draft=1")
    item["likes"] = []; item["views"] = 0
    with LOCK:
        POSTS[pid] = item
    push_post(pid)
    return redirect("/?ok=1")

@app.route("/drafts")
def drafts_page():
    lang = pick_lang(); L = L_for(lang)
    me = cur_user()
    if not me:
        return redirect("/login")
    with LOCK:
        items = [(pid, d) for pid, d in DRAFTS.items() if d["author"] == me]
    cells = []
    for pid, d in items:
        src = media_src(d["media"])
        inner = '<video class="media" src="%s" controls playsinline></video>' % esc(src) if d["mtype"].startswith("video") \
            else '<img class="media" src="%s" alt="">' % esc(src)
        cells.append('<div class="card">%s<div class="bar"><div class="row">'
                     '<form method="post" action="/draft_publish/%s"><button class="mini">%s</button></form>'
                     '<form method="post" action="/draft_delete/%s"><button class="mini danger ghost">%s</button></form>'
                     '</div></div></div>'
                     ) % (inner, pid, esc(L["publish_draft"]), pid, esc(L["delete_draft"]))
    body = ('<h2>%s</h2>' % esc(L["drafts"])) + \
        ('<div class="grid2">%s</div>' % "".join(cells) if cells else '<div class="empty-box">%s</div>' % esc(L["no_drafts"]))
    return page(L["drafts"], body, L, lang, "profile", me)

@app.route("/draft_publish/<pid>", methods=["POST"])
def draft_publish(pid):
    me = cur_user()
    if not me:
        return redirect("/login")
    with LOCK:
        d = DRAFTS.get(pid)
        if not d or d["author"] != me:
            return redirect("/profile")
        new_id = uuid.uuid4().hex
        POSTS[new_id] = dict(d, likes=[], views=0)
        del DRAFTS[pid]
    delete_draft_cloud(pid)
    push_post(new_id)
    return redirect("/?ok=1")

@app.route("/draft_delete/<pid>", methods=["POST"])
def draft_delete(pid):
    me = cur_user()
    if not me:
        return redirect("/login")
    with LOCK:
        d = DRAFTS.get(pid)
        if d and d["author"] == me:
            del DRAFTS[pid]
    delete_draft_cloud(pid)
    return redirect("/profile")

@app.route("/post/<pid>")
def post_page(pid):
    lang = pick_lang(); L = L_for(lang)
    me = cur_user()
    with LOCK:
        p = POSTS.get(pid)
        if not p or not visible_post(p, me):
            return page(L["empty"], '<div class="empty-box">%s</div>' % esc(L["empty"]), L, lang, "", me)
        p["views"] += 1
        p2 = dict(p)
    push_post(pid)
    if me: touch(me)
    body = card_html(pid, p2, L, me)
    return page(esc(p["desc"])[:40] or "Miemu", body, L, lang, "", me)

@app.route("/like/<pid>", methods=["POST"])
def like(pid):
    me = cur_user()
    if not me:
        return redirect("/login")
    with LOCK:
        p = POSTS.get(pid)
        if p and visible_post(p, me):
            if me in p["likes"]:
                p["likes"].remove(me)
            else:
                p["likes"].append(me)
    push_post(pid)
    ref = request.headers.get("Referer") or "/"
    return redirect(ref)

@app.route("/follow/<name>", methods=["POST"])
def follow(name):
    me = cur_user()
    if not me or name not in USERS or me == name:
        return redirect("/")
    with LOCK:
        if (me, name) in FOLLOWS:
            FOLLOWS.discard((me, name))
            delete_follow(me, name)
        else:
            FOLLOWS.add((me, name))
            push_follow(me, name)
    ref = request.headers.get("Referer") or "/"
    return redirect(ref)

@app.route("/settings", methods=["GET", "POST"])
def settings():
    lang = pick_lang(); L = L_for(lang)
    me = cur_user()
    if request.method == "POST":
        new_lang = request.form.get("lang", "ru")
        new_theme = request.form.get("theme", "dark")
        resp = make_response(redirect("/settings"))
        if new_lang in T:
            resp.set_cookie("miemu_lang", new_lang, max_age=31536000, samesite="Lax")
        resp.set_cookie("miemu_theme", "dark" if new_theme == "dark" else "light", max_age=31536000, samesite="Lax")
        return resp
    tok = request.cookies.get("miemu_sess")
    started = ""
    if tok and tok in SESSIONS:
        started = SESSIONS[tok][1]
    opts = "".join('<option value="%s"%s>%s</option>' % (c, " selected" if c == lang else "", esc(n))
                   for c, n in LANG_NAMES)
    form = ('<div class="card"><div class="bar">'
            '<form method="post"><div class="formlabel">%s</div>'
            '<select name="lang">%s</select>'
            '<div class="formlabel">%s</div>'
            '<div class="radio-line"><label><input type="radio" name="theme" value="dark"%s> %s</label>'
            '<label><input type="radio" name="theme" value="light"%s> %s</label></div>'
            '<button>%s</button></form></div></div>'
            '<div class="msg"><div class="small">%s</div></div>'
            '<div class="msg"><div class="small">%s: %s &middot; %s: %s</div></div>'
            '<div class="center" style="margin:14px 0"><a class="btn danger" href="/logout">%s</a></div>'
            ) % (esc(L["language"]), opts, esc(L["theme"]),
                 " checked" if request.cookies.get("miemu_theme", "dark") == "dark" else "", esc(L["dark"]),
                 " checked" if request.cookies.get("miemu_theme", "dark") == "light" else "", esc(L["light"]),
                 esc(L["save"]),
                 esc(L["storage_cloud"]) if USE_CLOUD else esc(L["storage_local"]),
                 esc(L["version"]), APP_VERSION,
                 esc(L["started_at"]), time.strftime("%H:%M", time.gmtime(started)) if started else "--",
                 esc(L["logout"]))
    return page(L["settings"], form, L, lang, "", me)

@app.route("/media/<name>")
def media(name):
    safe = os.path.basename(name)
    path = os.path.join(MEDIA_DIR, safe)
    if not os.path.isfile(path):
        return "Not found", 404
    return send_file(path)

with LOCK:
    load_cloud()

if __name__ == "__main__":
    app.run(host="0.0.0.0", port=int(os.environ.get("PORT", 5000)), debug=False)
