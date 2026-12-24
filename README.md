# AURUM X — Paper Trading Platform

**ရှိပြီးသား Project ကို Update လုပ်ရန်:** Server ကို Ctrl+C ဖြင့်ရပ်ပြီး Project folder နှင့် `data` folder ကို backup ယူပါ။ ZIP ထဲက `app.py`, `templates/`, `static/`, `README.md`, `UPDATE_MM.txt` ကို မူလ Project ထဲသို့ copy/replace လုပ်ပါ။ မူလ `data/`, `.env`, `.venv` ကို မဖျက်ပါနှင့်။ Database schema အသစ်ကို app စတင်ချိန်တွင် အလိုအလျောက် migrate လုပ်မည်ဖြစ်ပြီး ရှိပြီးသား Admin/Member အကောင့်များကို ထိန်းသိမ်းထားမည်။ Browser တွင် Ctrl+F5 နှိပ်ပါ။

ဤ Project သည် **virtual balance / simulated paper trading** အတွက်သာ ဖြစ်သည်။ တကယ့် exchange order များ၊ အမှန်တကယ် ငွေသွင်း/ငွေထုတ်များ မလုပ်ဆောင်ပါ။ Market outcome ကို Admin က Customer တစ်ဦးချင်းအလိုက် ကြိုတင်သတ်မှတ်၍ မရပါ။

## 1. Windows / VS Code တွင် စတင်ရန်

ZIP ကို Extract လုပ်ပြီး `app.py` ရှိသော `COMEX_GOLD_READY` folder ကို VS Code ဖြင့်ဖွင့်ပါ။ Terminal မှာ အောက်ပါ command များကို တစ်ကြောင်းစီ run ပါ။

```powershell
py -m venv .venv
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.\.venv\Scripts\Activate.ps1
py -m pip install -r requirements.txt
```

ပထမဆုံး Admin account အသစ်ဖန်တီးရန်:

```powershell
$env:CREATE_ADMIN="1"
py app.py
```

Admin username နှင့် ၆ လုံး PIN ကို prompt တွင် ထည့်ပါ။ Admin ဖန်တီးပြီးပါက server စတင်ရန်:

```powershell
Remove-Item Env:CREATE_ADMIN
py app.py
```

Browser: `http://127.0.0.1:5004`

## 2. Render Free ဖြင့် စမ်းသပ် Deploy လုပ်ရန်

1. GitHub repository အသစ်တစ်ခု ဖန်တီးပါ။
2. ဤ folder ထဲက `app.py`, `templates/`, `static/`, `requirements.txt`, `.gitignore`, `render.yaml` နှင့် README ကို repository **root** သို့ တင်ပါ။
3. Render Dashboard → New → Blueprint → GitHub repository ကို ရွေးပြီး deploy လုပ်ပါ။
4. Render ပေးသော `onrender.com` URL ကို ဖွင့်ပါ။ `/healthz` endpoint ကို health check အဖြစ် သုံးထားသည်။

### Render Free ၏ အရေးကြီးသော ကန့်သတ်ချက်

`render.yaml` တွင် `DATA_DIR=/tmp/comex_gold_data` ဖြစ်သည်။ Render Free instance ၏ local filesystem သည် persistent မဟုတ်သောကြောင့် service restart/replacement ဖြစ်လျှင် SQLite database, accounts, virtual balances နှင့် uploads များ ပျောက်ဆုံးနိုင်သည်။ Free hosting link ရရန် demo/test အဖြစ်သာ သုံးပါ။ Customer အများပြည်သူအသုံးပြုမည့် service အဖြစ် မကြေညာမီ persistent PostgreSQL database, backups, monitoring နှင့် security review ကို ထည့်သွင်းရပါမည်။

## 3. လုပ်ဆောင်ချက်များ

- Customer register/login နှင့် profile PIN ပြောင်းခြင်း
- KYC review workflow
- Paper trade timer: 30s / 60s / 90s / 120s / 180s
- Illustrative paper payout: 15% / 20% / 25% / 30% / 50%
- Admin Market Open / Close — ပိတ်ထားစဉ် trade အသစ်များကိုသာ တားဆီးသည်။ ဖွင့်ပြီးသား trade များသည် expiry အချိန်တွင် settle ဖြစ်သည်။
- Demo Market Simulator — Rising / Sideways / Falling ကို Demo/Test အဖြစ် Admin သတ်မှတ်ထားသော account များအတွက်သာ အသုံးပြုနိုင်သည်။
- ပုံမှန် Member account များ၏ baseline paper feed နှင့် trade settlement ကို Demo/Test simulator မှ သီးခြားခွဲထားသည်။
- Customer accounts စာရင်းမှ account တစ်ခုကို Member သို့မဟုတ် Demo/Test အဖြစ် သတ်မှတ်နိုင်သည်။
- Virtual wallet request, transaction ledger နှင့် customer support chat
- Mobile-responsive web interface

## 4. Market data / trading သတိပြုရန်

ဤ build တွင် Trade execution နှင့် settlement သည် synthetic paper price feed ကို သုံးသည်။ Member account များသည် baseline simulated feed ကိုသာ သုံးပြီး Admin ၏ Demo/Test Rising / Sideways / Falling control များက မသက်ရောက်ပါ။ Demo/Test account များတွင်သာ scenario ကို စမ်းသပ်နိုင်သည်။ TradingView embed သည် သီးခြား display chart သာဖြစ်ပြီး trade settlement အတွက် မသုံးပါ။ မည်သည့် feed ကိုမျှ live exchange execution price ဟု မဖော်ပြပါနှင့်။ Deposit/withdrawal များသည် request workflow သာဖြစ်ပြီး ငွေပေးချေမှု မလုပ်ပါ။

## 5. Security

- `.env`, API keys, database, customer data နှင့် KYC files များကို GitHub သို့ မတင်ပါနှင့်။
- Banking PIN / password ကို ဒီ demo platform တွင် ပြန်မသုံးပါနှင့်။
- Public launch မတိုင်မီ PostgreSQL, data retention, privacy notice, abuse controls, secure admin provisioning နှင့် independent security review လိုအပ်သည်။


## 6. Install AURUM X on phones and computers (PWA)

This package includes a Progressive Web App manifest, the supplied AURUM X icon in
192/512/180 pixel sizes, and a service worker that caches only static presentation
assets. It deliberately does **not** cache login pages, member data, wallet actions,
chat, or trading/API responses.

- Deploy the site over HTTPS (required for service workers outside localhost).
- iPhone/iPad: open the site in Safari → Share → Add to Home Screen.
- Android: open in Chrome → Install app / Add to Home screen.
- Desktop Chrome/Edge: open the site → use the Install icon in the address bar or
  browser menu → Install AURUM X.

The installed icon uses `static/aurum-x-icon.png`, the same AURUM X AX logo supplied
with this project. Browser menus and wording vary by device and OS version.



### PWA install button update

The login/register screen now displays a phone-aware install helper:
- Android browsers use the native install prompt when the browser provides it; otherwise the helper explains the browser-menu install path.
- iPhone/iPad displays Safari's Share → Add to Home Screen instructions.
- When the app is already installed, the install helper is hidden.
The service-worker static cache version is bumped so browsers refresh the updated assets.
