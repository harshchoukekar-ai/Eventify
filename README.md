# Eventify
Eventify is a beginner-friendly Flask Event Management System. Browse and search upcoming events on the homepage, or create your own event.
Run the app
1. Install the packages: pip install -r requirements.txt
2. Start the server: python run.py
3. Open http://127.0.0.1:5000 in your browser.
Homepage features
- Search events by name, description, or venue.
- Provide an optional image URL and ticket price when creating a new event.
- Click on an event card to open its details; from there, you can book tickets using your name, email, and phone number.
- Only one booking per email is allowed for each event.
- If no image URL is provided, Eventify displays its own local event illustrations.
- Existing SQLite databases automatically receive new optional event columns; older events have a default time of 12:00.
Contact form submissions are saved in the SQLite contact_messages table. Visit /contact to send a message.

Successful bookings generate a signed, one-time QR e-ticket. The ticket page includes a PDF download option, and organizers can scan the QR code, sign in, and verify and redeem tickets.

Keep EVENTIFY_SECRET_KEY stable across app restarts and deployments so previously issued ticket signatures remain valid.

Customers can register and log in using /register and /login. Passwords are stored as Werkzeug password hashes. The /my-bookings page is accessible only to customers. New bookings made while signed in are linked to that account, while guest bookings are also supported. Existing bookings are preserved during the nullable customer_id database migration.
Admin dashboard setup
Admin login credentials are not hard-coded in the source code. Stop the Flask server and run the following setup commands in PowerShell from the project folder. The same python executable used to start the Flask app is used to generate the password hash:
Set-Location "C:\Users\HP\OneDrive\Desktop\Eventify"

$secretKey = [Environment]::GetEnvironmentVariable("EVENTIFY_SECRET_KEY", "User")

if (-not $secretKey) {
    $secretKey = (python -c "import secrets; print(secrets.token_hex(32))").Trim()

    if ($LASTEXITCODE -ne 0 -or -not $secretKey) {
        throw "EVENTIFY_SECRET_KEY could not be generated."
    }

    [Environment]::SetEnvironmentVariable("EVENTIFY_SECRET_KEY", $secretKey, "User")
}

$env:EVENTIFY_SECRET_KEY = $secretKey

$adminUsername = "admin"

[Environment]::SetEnvironmentVariable("EVENTIFY_ADMIN_USERNAME", $adminUsername, "User")
$env:EVENTIFY_ADMIN_USERNAME = $adminUsername

$hashOutput = python -c "from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass('Admin password: ')))"

if ($LASTEXITCODE -ne 0) {
    throw "Password hash generation failed. Check the project's Python environment."
}

$passwordHash = ($hashOutput -join "").Trim()

if ([string]::IsNullOrWhiteSpace($passwordHash)) {
    throw "Password hash is empty."
}

[Environment]::SetEnvironmentVariable("EVENTIFY_ADMIN_PASSWORD_HASH", $passwordHash, "User")
$env:EVENTIFY_ADMIN_PASSWORD_HASH = $passwordHash

Remove-Variable passwordHash, hashOutput

python -c "import os; print('Username configured:', bool(os.environ.get('EVENTIFY_ADMIN_USERNAME'))); print('Password hash configured:', bool(os.environ.get('EVENTIFY_ADMIN_PASSWORD_HASH')))"

python run.py
Enter your admin password when prompted. The password will not be displayed in the terminal, and the hash will not be printed.

Start the server from the same PowerShell window because the Flask app reads these environment variables during startup.

Then sign in at:

http://127.0.0.1:5000/admin/login

Do not make your password hash, secret key, or environment settings public.

If you change your password, repeat the password hash generation steps.

For production, enable HTTPS and set EVENTIFY_COOKIE_SECURE=true.

For local development, if EVENTIFY_SECRET_KEY is not configured, the app generates a random temporary key. On restart, admin sessions and previously issued ticket signatures will become invalid.
Admin dashboard features
The admin login URL is /admin/login.

Both /admin/dashboard and /admin/ open the dashboard. Both routes are protected and require admin authentication.

The dashboard displays:
- Total events
- Total bookings
- Registered users
- Contact messages
- Ticket revenue
- A chart showing booking activity over the last six months
Admins can:
- Add, edit, and delete events.
- Search, view, and delete bookings.
- Read messages in the contact inbox.
Deleting a booking also invalidates its e-ticket. Deleting an event also deletes all bookings associated with that event.

The admin password is never stored in plaintext. Configure a Werkzeug password hash using EVENTIFY_ADMIN_PASSWORD_HASH.

Admin forms are CSRF-protected, and public admin registration is not available.

For new bookings, the ticket price is saved at the time of booking. During the migration, older bookings use the event's current ticket price as their default.
gunicorn