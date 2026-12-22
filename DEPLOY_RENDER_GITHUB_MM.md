# AURUM X — GitHub / Render လမ်းညွှန်

1. ZIP ကို Extract လုပ်ပါ။ အတွင်းရှိ project ဖိုင်များ (`app.py`, `templates`, `static`, `requirements.txt`, `render.yaml`) ကို GitHub repository root သို့ upload လုပ်ပါ။
2. `.venv`, `.env`, `data/`, `*.sqlite3`, KYC upload များကို မတင်ပါနှင့်။
3. Render → New → Blueprint → GitHub repository ကိုရွေးပြီး deploy လုပ်ပါ။
4. Deploy ပြီး `https://YOUR-SERVICE.onrender.com/healthz` ကို ဖွင့်၍ `{"status":"ok"}` ပြန်လာကြောင်း စစ်ပါ။
5. Admin ဖန်တီးရန် service shell ရရှိပါက `python -c "from app import create_admin; create_admin()"` ကို run ပါ။ Shell မရပါက local မှာ admin ထည့်ပြီး SQLite database ကို Render သို့ ကူးတင်ခြင်းကို မကြိုးစားပါနှင့် — Render Free filesystem သည် ယာယီဖြစ်သည်။

**သတိ:** Render Free သည် idle ဖြစ်လျှင် sleep ဖြစ်နိုင်ပြီး ပထမ request နောက်ကျနိုင်သည်။ Free instance local storage သည် persistent မဟုတ်ပါ။ ဒီ package ကို paper-trading demo အဖြစ်သာ အသုံးပြုပါ။ Public customer service မတိုင်မီ persistent PostgreSQL နှင့် security/privacy review ကို မဖြစ်မနေ ပြင်ဆင်ပါ။
