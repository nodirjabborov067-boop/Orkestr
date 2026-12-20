# orkestr

> Bir terminal. Bir nechta AI provayderi. Aqlli yo'naltirish, zaxira va tekshiruv.

**orkestr** — Python standart kutubxonasida yozilgan, terminaldan ishlaydigan ko'p provayderli AI vositasi. Oson vazifalarni arzonroq modelga yo'naltiring, xato bo'lsa zaxira provayderdan foydalaning, kerak bo'lsa natijani boshqa modelga tekshirtiring.

![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)
![Dependencies](https://img.shields.io/badge/dependencies-none-2ea44f)
![License](https://img.shields.io/badge/license-MIT-blue)

**Loyiha hali ommaviy chiqarishga tayyorligi mustaqil tekshiruvdan o'tmagan.** GitHub'ga qo'yishdan oldin quyidagi sinovlarni o'zingizda bajaring.

Oson ishlarni **bepul/arzon AI'lar** bajaradi, qiyin ishlarni **kuchliroq model**, natijani esa
**tekshiruvchi AI** (yoki siz Claude'ga yuklab) tekshiradi. Hammasi terminaldan. Faqat Python 3.8+,
qo'shimcha paket o'rnatish shart emas. Versiya: 0.2.1

## Imkoniyatlar

- Bir nechta AI'ni bitta buyruq ostida birlashtiradi: Gemini, Groq, OpenRouter, DeepSeek, OpenAI,
  Anthropic (Claude), Ollama (lokal), hamda istalgan OpenAI-mos server.
- **Yo'naltirish:** vazifa oson bo'lsa arzon/bepul modelga, qiyin bo'lsa kuchliroqqa ketadi.
- **Zaxira (fallback):** provayder xato bersa yoki limit tugasa, avtomatik keyingisiga o'tadi.
  Limit (429) bo'lgan provayder 60 soniya dam oladi.
- **Parallel ishlash:** bir vaqtda bir nechta vazifa.
- **Tekshiruv:** `--review` bilan har natijani boshqa AI tekshiradi (`VERDICT: OK/FIX`).
- **Claude'ga topshirish:** `hisobot.md` faylini Claude chatiga yuklasangiz, u faqat tekshiradi
  va yakuniy variantni beradi. Shunda Claude tokenlari tejaladi.
- **Kalitlar xavfsiz:** muhit o'zgaruvchisi, macOS Keychain yoki `~/.orkestr/keys.env` (faqat siz
  o'qiy olasiz); chatlarda ko'rinmaydi, xato xabarlaridan yashiriladi.
- **Fayl konteksti:** `orkestr ask "xatoni top" --file main.py` yoki vazifada `@main.py`.
  Maxfiy fayllar (`.env`, `*.pem`, `keys.env` ...) hech qachon yuborilmaydi.
- **Token va narx hisobi:** `orkestr usage`; `--max-tokens` va kunlik chegara bilan xarajatni cheklash.
- **Reja:** `orkestr plan "katta maqsad"` kuchli model yordamida `tasks.txt` tuzadi.
- **Oqim (streaming), qayta urinish, kesh:** javob yozilayotganda ko'rinadi; vaqtinchalik xatoda
  avtomatik qayta uriniladi; `--cache` bilan bir xil so'rovga pul sarflanmaydi.

## O'rnatish (macOS va Linux)

Terminalda shu papkada:

```bash
bash install.sh
```

U `orkestr` buyrug'ini `~/.local/bin` ga qo'yadi va kerak bo'lsa `~/.zshrc` ga PATH qo'shadi
(keyin yangi terminal oching). O'rnatmasdan ham ishlaydi: `python3 orkestr.py ...`

Python bormi? `python3 --version`. Yo'q bo'lsa, macOS o'zi o'rnatishni taklif qiladi.

## Tez boshlash

```bash
orkestr init                    # sozlash fayllari + namuna tasks.txt
orkestr run tasks.txt --demo    # kalitsiz sinov: hammasi ishlayaptimi?
orkestr keys set gemini         # kalitni kiriting (ekranda ko'rinmaydi)
orkestr providers               # qaysi AI tayyor?
orkestr ping                    # haqiqiy so'rov bilan sinash
orkestr ask "Salom, qalaysan?"  # bitta savol
orkestr chat                    # suhbat rejimi
orkestr run tasks.txt --review  # ko'p vazifa + avtomatik tekshiruv -> hisobot.md
orkestr models gemini           # provayderdagi haqiqiy model nomlari (nom eskirganda)
orkestr plan "Telegram bot yasash" --n 6   # maqsad -> vazifalar fayli
orkestr usage                   # token va narx hisobi
```

### pipx bilan o'rnatish (ixtiyoriy)

```bash
brew install pipx && pipx ensurepath   # bir marta
pipx install .                         # shu papkada
```

## Vazifalar fayli (`tasks.txt`)

Har qatorga bitta vazifa. `#` bilan boshlangan qator o'tkazib yuboriladi.

| Belgi | Ma'nosi |
|---|---|
| `!matn` | qiyin deb belgilash (kuchli modeldan boshlanadi) |
| `~matn` | oson deb belgilash (arzon/bepul modeldan boshlanadi) |
| `gemini: matn` | aynan shu provayderga yuborish |
| `---` qatori | ko'p qatorli vazifalar uchun bloklarni ajratadi |

Belgisiz vazifa avtomatik tasniflanadi: uzun matn (280+ belgi) yoki "tahlil", "debug",
"arxitektura", "xavfsizlik", "optimizatsiya" kabi so'zlar bo'lsa qiyin hisoblanadi.

## Buyruqlar

| Buyruq | Vazifasi |
|---|---|
| `init` | `~/.orkestr` va `tasks.txt` yaratadi |
| `keys set/list/remove <nom>` | kalitlarni boshqarish (`gemini`, `groq`, `openai` ...) |
| `keys set <nom> --keychain` | kalitni macOS Keychain'ga saqlash (macOS o'zi so'raydi) |
| `providers` | holat jadvali va har daraja tartibi |
| `ping [nom]` | haqiqiy so'rov yuborib sinash (xatoda nima qilish kerakligini ham aytadi) |
| `models <nom> [--filter so'z]` | provayderdagi mavjud modellar ro'yxati |
| `ask "savol" [--hard] [--provider nom] [--file f]... [--cache] [--no-stream]` | bitta savol (`-` bo'lsa stdin'dan o'qiydi) |
| `chat [--hard] [--provider nom]` | suhbat: `/hard /easy /use nom /clear /quit`, qatorda `@fayl` |
| `run fayl [--review] [--jobs N] [--out fayl] [--demo] [--max-tokens N] [--cache] [--smart]` | vazifalarni bajarish va hisobot |
| `plan "maqsad" [--n 8] [--out fayl] [--force] [--run] [--review]` | maqsadni vazifalarga bo'lish |
| `runs` | oxirgi 10 ishga tushirish va tokenlar |
| `usage` | oxirgi 7 kun: provayder bo'yicha token va narx |
| `cache info/clear` | natija keshi |

## Kalitlarni olish va ishlatish

| Provayder | Havola | Izoh |
|---|---|---|
| Gemini | aistudio.google.com/apikey | bepul tarif bor |
| Groq | console.groq.com/keys | bepul tarif bor |
| OpenRouter | openrouter.ai/keys | `:free` modellar, kuniga 50 so'rov |
| DeepSeek | platform.deepseek.com/api_keys | arzon, balans to'ldiriladi |
| OpenAI | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | API hisobi va ChatGPT obunasi alohida hisoblanadi |
| Anthropic | platform.claude.com | pullik; Claude obunasi API emas |
| Ollama | ollama.com | kalit kerak emas, lokal |

Bepul tarif limitlari va shartlari o'zgarib turadi. Provayderga yuborgan so'rovingiz uning serveriga
boradi; provayderning maxfiylik va foydalanish shartlarini tekshiring. API kalitlari va maxfiy
ma'lumotlarni so'rovga qo'shmang.

## Sozlash

`~/.orkestr/config.json` da provayder qo'shish, tartibni o'zgartirish mumkin. Masalan, LM Studio:

```json
{
  "providers": {
    "lmstudio": {"kind": "openai", "base_url": "http://localhost:1234/v1", "key_env": null, "model": "model-nomi"}
  },
  "tiers": {"easy": ["lmstudio", "groq", "gemini"]}
}
```

Model nomini tez almashtirish: `export ORKESTR_MODEL_GEMINI="boshqa-model"`.
Model nomlari tez eskiradi: "model topilmadi" (404) chiqsa, `orkestr models gemini` bilan
haqiqiy nomlarni ko'rib, almashtiring.

Qo'shimcha sozlamalar (`config.json`):

```json
{
  "retries": 2, "retry_delay": 1.0,
  "daily_token_limit": 200000,
  "max_file_kb": 200,
  "prices": {"gemini": [0.10, 0.40]}
}
```

`prices` = [kirish, chiqish] USD/1 million token. Narxlarni provayder saytidan o'zingiz
tekshirib yozing (vosita taxmin qilmaydi). Narx yozilmasa, faqat tokenlar hisoblanadi.

## Xavfsizlik

- Kalitlarni chatga, GitHub'ga yoki skrinshotga tushirmang. `keys.env` ni hech kimga bermang.
- Provayder tanlagan modelga yuborgan matningiz shu kompaniya serveriga boradi. `--file` va `@fayl`
  yuborilayotgan fayllar nomini ekranda ko'rsatadi; maxfiy fayl nomlari va `~/.orkestr` bloklanadi.
- Bu vosita faqat matn yuboradi va qabul qiladi; faqat siz ko'rsatgan fayllarni o'qiydi va buyruq bajarmaydi.
- Kesh (`~/.orkestr/cache`) javoblarni diskda saqlaydi (faqat siz o'qiy olasiz). Maxfiy
  ma'lumot bilan ishlasangiz, `--cache` ishlatmang yoki `orkestr cache clear` qiling.
- Keychain: kalit buyruq satriga yozilmaydi (macOS o'zi so'raydi). macOS'da sinalmagan, qarang HOLAT.

## Ma'lum cheklovlar

Haqiqiy provayderlar, haqiqiy SSE oqimlari va macOS Keychain bu ish maydonida tekshirilmagan.
HTTP testlari mahalliy server ochishga ruxsat berilgan muhitda ishlaydi. Windows qo'llab-quvvatlashi
va MCP server rejimi hozircha taqdim etilmaydi. Model nomlari hamda provayder shartlari o'zgarishi
mumkin.

## Testlar

```bash
python3 -m unittest discover -s tests
```

Sinovlar yo'naltirish, zaxira, limit, kalit xavfsizligi, hisobot, fayl konteksti, byudjet, kesh,
qayta urinish, reja, oqim va modellar ro'yxatini qamrab oladi. Mahalliy HTTP server testlari uchun
loopback port ochishga ruxsat kerak. Haqiqiy provayderlar bilan sinov `orkestr ping` orqali alohida
bajariladi va API sarfiga olib kelishi mumkin.

## GitHub'ga joylash

1. GitHub'da yangi, bo'sh repository yarating va manzilini oling.
2. Loyiha papkasida `git init`, `git add` va `git commit` bajaring.
3. Repository manzilini `origin` remote qilib qo'shing va `main` branch'ni yuboring.
4. GitHub'da Issues, Discussions va Actions'ni yoqing; kalitlarni hech qachon repository'ga qo'shmang.
5. README'dagi da'volar, o'rnatish va testlarni toza muhitda tekshirib, keyin release chiqaring.

README'da badge uchun litsenziya ko'rsatilgan bo'lsa ham, loyiha papkasida hozircha litsenziya fayli
yo'q. Tarqatishdan oldin o'zingiz mos litsenziyani tanlab `LICENSE` qo'shing.
