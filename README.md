# ESI IP New Registration Form

A Google-Forms-style bilingual (English/Kannada) Flask registration portal with:
- Responsive mobile-friendly form
- English + Kannada labels
- Camera capture and file/gallery selection
- Image compression targeting approximately 50–100 KB
- User-specific folders
- Registration details JSON stored inside the same user folder
- Admin login and dashboard
- Admin can open a user's folder and view/download uploaded documents

## Run

1. Install Python 3.10+.
2. Open a terminal in this folder.
3. Create/activate a virtual environment (recommended).
4. Install dependencies:

   pip install -r requirements.txt

5. Run:

   python app.py

6. Open http://127.0.0.1:5000

## Admin

Open `/admin/login`.

Demo:
- Username: admin
- Password: admin123

For real deployment set:
- SECRET_KEY
- ADMIN_USERNAME
- ADMIN_PASSWORD

Example on Windows PowerShell:
$env:ADMIN_USERNAME="your-admin"
$env:ADMIN_PASSWORD="a-strong-password"
$env:SECRET_KEY="a-long-random-secret"
python app.py

## Storage

Every submission creates:

registrations/
  User Entered Name/
    Registration_Details.json
    ESI_IP_Identity_Document.jpg
    Family_Member_1_Document.jpg
    Family_Member_2_Document.jpg
    Family_Member_3_Document.jpg
    Family_Member_4_Document.jpg

If two users enter the same name, the second folder gets `(2)` to avoid merging two people's data.

## Important upload note

Camera/gallery image uploads are compressed automatically. PDFs are retained as PDFs so a multi-page document is not silently reduced to one page. If you require every PDF itself to be below 100 KB, a server-side PDF optimization pipeline should be added and its readability checked.

## New optional fields
- UAN Number / ಯುಎಎನ್ ಸಂಖ್ಯೆ — optional; can be left blank.
- Date of Joining / ಸೇರ್ಪಡೆಯ ದಿನಾಂಕ — optional; can be left blank.

## Device support
The registration form is responsive for phones, tablets, laptops and desktop computers.
The app binds to `0.0.0.0:5000` with debug disabled by default.

## Mobile upload behavior
The form uses one **Upload File / ಫೈಲ್ ಅಪ್ಲೋಡ್ ಮಾಡಿ** button for each document. Tapping it opens a choice for **Camera** or **Media Picker**. The selected document is uploaded immediately to a temporary server location before the form is submitted. This avoids the common Android/iPhone camera-return problem where the browser loses the form fields or selected file.
