# ESI IP New Registration Form

Flask + Supabase version of the bilingual ESI IP registration portal.

## Included changes in this version
- Added Passport Size Photo / ಪಾಸ್‌ಪೋರ್ಟ್ ಗಾತ್ರದ ಫೋಟೋ upload below Gender.
- Added Bank Passbook / ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್ upload below Gender.
- Changed the Father/Spouse Kannada label to: `ತಂದೆಯ ಹೆಸರು ಅಥವಾ ನಿಮ್ಮ ಪತಿ/ಪತ್ನಿಯ (ಗಂಡ ಅಥವಾ ಹೆಂಡತಿ) ಹೆಸರು.`
- Family Member 3 and Family Member 4 are optional.
- If Member 3 or 4 details are entered, the corresponding document is required; if the member is left blank, its document is optional.
- Date of Birth cannot be selected as a future date in the form.
- Submission time is stored in India Standard Time (IST) and also keeps a UTC timestamp for audit/debugging.
- Date of Birth is validated server-side as well as in the browser.
- Supabase initialization is lazy so the public form and admin login do less work during a Render cold start.
- While a user is actively filling the form, the browser sends a lightweight health request every 5 minutes to keep the service awake during that session.
- Admin can delete an entire registration and all its documents.
- Admin can View and Download each uploaded document.
- Added a lightweight `/health` endpoint for service diagnostics.
- Added protection against accidental double submission while the server is saving documents.

## Render environment variables
- `SUPABASE_URL`
- `SUPABASE_SERVICE_ROLE_KEY`
- `SUPABASE_BUCKET` (optional; defaults to `esi-ip-documents`)
- `SECRET_KEY`
- `ADMIN_USERNAME`
- `ADMIN_PASSWORD`

Keep all Supabase secret keys and admin credentials only in Render Environment Variables. Do not put them in browser code or GitHub.

## Important Render Free-plan note
Render Free web services can sleep after inactivity and may take time to wake up. This is a Render platform limitation, not a Flask/Supabase bug. The app now lazy-loads Supabase and keeps the service awake while an active user is filling the form. A permanently always-on paid service is the only reliable way to eliminate the first-request cold-start delay for every visitor.

## Optional Free-plan loading page
This project also includes `docs/index.html`, a small GitHub Pages welcome page. It checks the `/health` endpoint first, so users can see a friendly “starting the registration form” message while the Render Free service wakes up. After the service is ready, it opens the form automatically.

To use it, publish the repository's `/docs` folder from the `main` branch in GitHub Pages. GitHub's official documentation supports publishing a branch's `/docs` folder as a Pages source.

After publishing, share the GitHub Pages URL instead of the Render URL. The Render backend remains unchanged and continues to store private registrations in Supabase.
