AURUM X — MOBILE PERFORMANCE PATCH

ပါဝင်သောပြင်ဆင်ချက်များ
- app.py: Customer/Admin Chat ကို AJAX ဖြင့်ပို့နိုင်အောင် ပြင်ထားသည်။ Chat image တစ်ပုံချင်းစီ 5 MB limit အတိုင်းထားပြီး Flask request cap ကို 10 MB သို့ညှိထားသည်။
- templates/base.html: Market ticker request များကို parallel လုပ်ထားပြီး chat ကို page reload မလုပ်ဘဲ ပို့နိုင်သည်။ Ticker API များကို တစ်ပြိုင်နက်ခေါ်၍ request စောင့်ချိန်ကို လျှော့ထားသည်။
- templates/wallet.html နှင့် admin.html: Chat ပုံများကို lazy load နှင့် async decode သုံးထားသည်။
- static/style.css: Mobile layout တည်ငြိမ်ရေး၊ header sticky ဖယ်ရှားခြင်း၊ warm gold palette ပြန်ထားခြင်း၊ လေးလံသော animation များလျှော့ခြင်း။

ထည့်သွင်းရန်
1. လက်ရှိ project folder နှင့် database ကို အရင် backup လုပ်ပါ။
2. app.py ကို project root ထဲ အစားထိုးပါ။
3. templates ထဲက HTML ဖိုင်များကို ရှိပြီးသား templates/ ထဲ ထည့်ပါ။
4. static/style.css ကို ရှိပြီးသား static/ ထဲ အစားထိုးပါ။
5. ui_icons.html, glass-ui.css, theme-mode.js, crystal-motion.js, service-worker.js,
   icons နှင့် အခြား static assets များကို မဖျက်ပါနှင့်။
6. Nginx client_max_body_size သည် 10M အနည်းဆုံးဖြစ်ကြောင်းစစ်ပါ။
7. python -m py_compile app.py
   sudo nginx -t
   sudo systemctl reload nginx
   ပြီးလျှင် လက်ရှိ Gunicorn/App service ကို restart လုပ်ပါ။
8. Android/iPhone နှစ်မျိုးလုံးတွင် login, home, trade, wallet, admin,
   customer-admin စာနှင့် JPG/PNG/WEBP ပုံပို့ခြင်းတို့ကို စမ်းသပ်ပါ။

Trading calculation, wallet balance, KYC rules နှင့် authentication ကို မပြောင်းထားပါ။
