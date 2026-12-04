# Eventify

Eventify ek beginner-friendly Flask Event Management System hai. Homepage par upcoming events browse aur search karein, ya apna event create karein.

## Run the app

1. Install the packages: `pip install -r requirements.txt`
2. Start the server: `python run.py`
3. Open `http://127.0.0.1:5000` in your browser.

## Homepage features

- Events ko name, description, ya venue se search kar sakte hain.
- Naya event banate waqt optional image URL aur ticket price de sakte hain.
- Event details kholne ke liye event card par click karein; wahan se name, email aur phone ke saath booking kar sakte hain.
- Har event ke liye ek email se ek hi booking allowed hai.
- Image URL na dene par Eventify apni local event illustrations dikhata hai.
- Purane SQLite databases automatically naye optional event columns add kar lete hain; purane events ka default time `12:00` hai.

Contact form submissions are saved in the SQLite `contact_messages` table. Visit `/contact` to send a message.

Successful bookings generate a signed, one-time QR e-ticket. The ticket page has a PDF download, and organizers can scan the QR code and sign in to verify and redeem it. Keep `EVENTIFY_SECRET_KEY` stable across app restarts/deployments so previously issued ticket signatures remain valid.

Customers can register and log in using `/register` and `/login`; passwords are stored as Werkzeug password hashes. `/my-bookings` is customer-only. New bookings made while signed in are linked to that account, while guest bookings remain available. Existing bookings are preserved during the nullable `customer_id` database migration.

## Admin dashboard setup

Admin login credentials source code mein hard-code nahi hote. Flask server ko rok kar PowerShell mein project folder se ye setup commands chalayein. Password hash generate karne ke liye wahi `python` use hota hai jo Flask app start karega:

```powershell
Set-Location "C:\Users\HP\OneDrive\Desktop\Eventify"

$secretKey = [Environment]::GetEnvironmentVariable("EVENTIFY_SECRET_KEY", "User")
if (-not $secretKey) {
    $secretKey = (python -c "import secrets; print(secrets.token_hex(32))").Trim()
    if ($LASTEXITCODE -ne 0 -or -not $secretKey) {
        throw "EVENTIFY_SECRET_KEY generate nahi hui."
    }
    [Environment]::SetEnvironmentVariable("EVENTIFY_SECRET_KEY", $secretKey, "User")
}
$env:EVENTIFY_SECRET_KEY = $secretKey
$adminUsername = "admin"
[Environment]::SetEnvironmentVariable("EVENTIFY_ADMIN_USERNAME", $adminUsername, "User")
$env:EVENTIFY_ADMIN_USERNAME = $adminUsername

$hashOutput = python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass('Admin password: ')))"
if ($LASTEXITCODE -ne 0) {
    throw "Password hash generate nahi hua. Project ke Python environment ko check karein."
}
$passwordHash = ($hashOutput -join "").Trim()
if ([string]::IsNullOrWhiteSpace($passwordHash)) {
    throw "Password hash empty hai."
}
[Environment]::SetEnvironmentVariable("EVENTIFY_ADMIN_PASSWORD_HASH", $passwordHash, "User")
$env:EVENTIFY_ADMIN_PASSWORD_HASH = $passwordHash

Remove-Variable passwordHash, hashOutput
python -c "import os; print('Username configured:', bool(os.environ.get('EVENTIFY_ADMIN_USERNAME'))); print('Password hash configured:', bool(os.environ.get('EVENTIFY_ADMIN_PASSWORD_HASH')))"
python run.py
```

Password prompt par apna admin password enter karein; password terminal mein display nahi hoga aur hash print nahi hota. Server isi PowerShell window se start karein, kyunki Flask app startup par environment values read karti hai. Phir `http://127.0.0.1:5000/admin/login` par sign in karein. Password hash, secret key, aur environment settings ko public na karein. Password badalne par hash-generation steps dobara chalayein. Production mein HTTPS ke saath `EVENTIFY_COOKIE_SECURE=true` set karein. Local development ke liye agar `EVENTIFY_SECRET_KEY` set nahi hai, app ek random temporary key banata hai; restart par admin session aur purane ticket signatures invalid ho jayenge.

Admin login ka URL `/admin/login` hai. Dashboard `/admin/dashboard` aur `/admin/` dono par khulta hai; bina admin login ke dono protected hain. Dashboard mein total events, bookings, registered users, contact messages aur ticket revenue, plus recent six months ki booking activity ka chart dikhai deta hai. Admin events add/edit/delete kar sakta hai, bookings search/view/delete kar sakta hai, aur contact-message inbox padh sakta hai. Booking delete karna uska e-ticket bhi invalidate karta hai; event delete karne par us event ki bookings bhi delete hoti hain. Admin ka password plaintext mein store nahi hota: `EVENTIFY_ADMIN_PASSWORD_HASH` mein Werkzeug password hash configure karein. Admin forms CSRF-protected hain aur koi public admin registration nahi hai. Naye bookings ka ticket price booking ke waqt save hota hai; migration ke dauran purani bookings ke liye event ka current price use hota hai.
