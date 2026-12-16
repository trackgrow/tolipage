# Deploy se pehle
1. Database ka backup lein. Free Render Postgres 30 din mein expire hota hai.
2. Env vars: BREVO_API_KEY aur MAIL_DEFAULT_SENDER (Brevo mein verified email). SECRET_KEY, DATABASE_URL, TOKEN_ENCRYPTION_KEY na badlein.
3. Optional: MAX_PAGES (default 3).
4. Ab Meta events sirf Accept karne wale visitors ke liye jate hain.
5. Test Telegram channel aur Meta Test Events se jaanch karein.
