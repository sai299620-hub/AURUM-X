AURUM X — Chat and image upload update

Files to replace in your Flask project:
- app.py
- templates/base.html
- templates/dashboard.html
- templates/admin.html
- templates/wallet.html
- static/style.css

Important:
1. Back up your current project and database before replacing files.
2. Keep existing ui_icons.html and other project files; they were not supplied and are still referenced.
3. The Flask app accepts request bodies up to 10 MB, while each chat image is still limited to 5 MB.
4. Nginx: add `client_max_body_size 10m;` inside the correct `server {}` block for this site, then run `sudo nginx -t` and `sudo systemctl reload nginx`.
5. Restart the Flask/Gunicorn service after deploying app.py and templates.
6. Test with one small JPG first, then PNG/WEBP. Both admin and customer must be logged in.

The AJAX chat polls every 3 seconds. This is near-real-time polling, not a persistent WebSocket connection.
