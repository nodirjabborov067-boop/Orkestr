# GitHub'ga joylash va e'lon qilish

## Repository tavsifi

**Short description:** Multi-provider AI orchestration CLI in Python. Route tasks, fall back on errors, review outputs, and track token usage.

**About topics:** `python`, `cli`, `llm`, `ai`, `multi-provider`, `openai-compatible`, `gemini`, `ollama`, `automation`

## Birinchi marta GitHub'ga yuborish

`GITHUB_USERNAME` va `REPO_NAME` o'rniga o'zingiznikini yozing. Kalitlar, `.env`, `keys.env`,
`hisobot.md` va shaxsiy vazifalarni commit qilmang.

```bash
cd "/Users/macbookair/Documents/Codex/2026-12-20/sen-mening-tajribali-dasturchi-hamkorimsan-menga/orkestr"
```

```bash
git init
git branch -M main
git add .
git status --short
```

`git status` ro'yxatida maxfiy fayl yo'qligini tekshirib, commit qiling:

```bash
git commit -m "Prepare orkestr 0.2.1 for public review"
```

GitHub'da bo'sh repository yarating (README va license'ni avtomatik qo'shmang), so'ng:

```bash
git remote add origin https://github.com/GITHUB_USERNAME/REPO_NAME.git
git push -u origin main
```

## GitHub sahifasida

1. Repository description va topics'ni yuqoridagi matn bilan to'ldiring.
2. Settings → Features bo'limida Issues va Discussions'ni yoqing.
3. Actions sahifasida test workflow natijasini tekshiring.
4. Kalit tasodifan yuborilsa, provayder kabinetida darhol bekor qiling.
5. Tarqatishdan avval mos litsenziya tanlab `LICENSE` qo'shing. Tanlamaguningizcha MIT deb e'lon qilmang.

## Chiqarishdan oldingi tekshiruv

- [ ] O'rnatish yangi macOS/Linux muhitida sinaldi.
- [ ] Testlar Python 3.8 va zamonaviy Python'da o'tdi.
- [ ] Mahalliy HTTP adapter testlari CI'da o'tdi.
- [ ] Provayder/model nomlari rasmiy hujjatdan tekshirildi.
- [ ] Git tarixiga token, kalit, hisobot yoki maxfiy fayl kirmadi.
- [ ] README'dagi imkoniyatlar kod bilan mos.

## E'lon matni namunasi

```text
orkestr — Python standart kutubxonasida yozilgan ko'p provayderli AI terminal vositasi.

Vazifalarni model darajalariga yo'naltiradi, provayder xatosida zaxira zanjiridan foydalanadi,
parallel vazifalarni bajaradi va ixtiyoriy natija tekshiruvini qo'llab-quvvatlaydi. API kalitlari
foydalanuvchi qurilmasida saqlanadi; narxlarni foydalanuvchi o'zi belgilaydi.

Loyiha dastlabki ommaviy ko'rik uchun. Xato va takliflarni GitHub Issues orqali yuboring.
```
