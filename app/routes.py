"""Application routes."""

import calendar as month_calendar
from datetime import date, time, timedelta
import base64
from functools import wraps
from html import escape
import hmac
from io import BytesIO
import math
import re
import secrets
import sqlite3
from urllib.parse import urlsplit

from flask import (
    Blueprint,
    abort,
    current_app,
    flash,
    make_response,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from werkzeug.security import check_password_hash, generate_password_hash
from itsdangerous import BadData
import qrcode
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import Image as PdfImage
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .models import (
    booking_exists,
    create_booking,
    create_contact_message,
    create_customer,
    create_event,
    delete_booking,
    delete_event,
    get_customer_bookings,
    get_customer_by_email,
    get_customer_by_id,
    get_customer_ticket,
    get_ticket_by_booking,
    get_ticket_by_hash,
    get_admin_bookings,
    get_admin_booking,
    get_admin_contact_messages,
    get_admin_events,
    get_dashboard_stats,
    get_event,
    get_events,
    get_monthly_booking_analytics,
    get_weekly_booking_analytics,
    redeem_ticket,
    update_event,
)
from .tickets import create_ticket_code, decode_ticket_code, hash_ticket_code


main = Blueprint("main", __name__)
admin = Blueprint("admin", __name__, url_prefix="/admin")


@main.app_context_processor
def provide_main_csrf_token():
    """Make the CSRF token available to the existing event form."""
    return {"csrf_token": _get_csrf_token}


@admin.app_context_processor
def provide_csrf_token():
    """Make the current admin CSRF token available to admin templates."""
    return {"csrf_token": _get_csrf_token}


@admin.before_request
def protect_admin_routes():
    """Require a signed-in admin and validate every admin form submission."""
    if request.endpoint != "admin.login" and not session.get("admin_authenticated"):
        if request.endpoint == "admin.verify_ticket":
            next_path = request.full_path if request.query_string else request.path
            return redirect(url_for("admin.login", next=next_path))
        return redirect(url_for("admin.login"))
    if request.method == "POST":
        _validate_csrf_token()
    return None


def _get_csrf_token():
    """Return a session-bound token for protecting admin form submissions."""
    if "csrf_token" not in session:
        session["csrf_token"] = secrets.token_urlsafe(32)
    return session["csrf_token"]


def _validate_csrf_token():
    expected = session.get("csrf_token", "")
    supplied = request.form.get("csrf_token", "")
    if not expected or not hmac.compare_digest(expected, supplied):
        abort(400, description="Invalid or missing form security token.")


def customer_required(view):
    """Redirect unauthenticated visitors away from customer-only pages."""
    @wraps(view)
    def wrapped(*args, **kwargs):
        if not session.get("customer_id"):
            return redirect(
                url_for("main.customer_login", next=url_for("main.my_bookings"))
            )
        return view(*args, **kwargs)

    return wrapped


def _find_ticket(ticket_code):
    """Return a ticket when its signed code identifies an existing ticket."""
    try:
        payload = decode_ticket_code(ticket_code)
    except BadData:
        return None

    ticket = get_ticket_by_hash(hash_ticket_code(ticket_code))
    if ticket is None and payload.get("reissued") is True:
        ticket = get_ticket_by_booking(payload["booking_id"], payload["event_id"])
    if (
        ticket is None
        or ticket["booking_id"] != payload["booking_id"]
        or ticket["event_id"] != payload["event_id"]
    ):
        return None
    return ticket


def _ticket_qr_png(ticket_code):
    """Build a QR image linking to the organizer's protected verification page."""
    verification_url = url_for(
        "admin.verify_ticket",
        ticket_code=ticket_code,
        _external=True,
    )
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=7,
        border=4,
    )
    qr.add_data(verification_url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="#292622", back_color="#FFFFFF")
    image_data = BytesIO()
    image.save(image_data, format="PNG")
    return image_data.getvalue()


def _render_digital_ticket(ticket_code, ticket):
    qr_data = base64.b64encode(_ticket_qr_png(ticket_code)).decode("ascii")
    return render_template(
        "digital_ticket.html",
        ticket=ticket,
        ticket_code=ticket_code,
        qr_data=qr_data,
    )


def _validate_event_form():
    """Return validated event fields and an error for an invalid admin form."""
    data = {
        "title": request.form.get("title", "").strip(),
        "description": request.form.get("description", "").strip(),
        "event_date": request.form.get("event_date", "").strip(),
        "event_time": request.form.get("event_time", "").strip(),
        "location": request.form.get("location", "").strip(),
        "image_url": request.form.get("image_url", "").strip(),
        "price": request.form.get("price", "").strip(),
    }

    required_fields = ("title", "description", "event_date", "event_time", "location")
    if not all(data[key] for key in required_fields):
        return data, "Please fill in all required fields."
    if len(data["title"]) > 150 or len(data["location"]) > 200:
        return data, "Event title or venue is too long."
    if len(data["description"]) > 5000 or len(data["image_url"]) > 2000:
        return data, "Event description or image URL is too long."

    try:
        date.fromisoformat(data["event_date"])
    except ValueError:
        return data, "Please enter a valid event date."
    try:
        time.fromisoformat(data["event_time"])
    except ValueError:
        return data, "Please enter a valid event time."
    try:
        price = float(data["price"] or "0")
    except ValueError:
        return data, "Please enter a valid ticket price."
    if not math.isfinite(price) or price < 0:
        return data, "Ticket price must be a non-negative number."

    if data["image_url"]:
        try:
            parsed_image_url = urlsplit(data["image_url"])
        except ValueError:
            return data, "Please enter a valid image URL."
        if parsed_image_url.scheme not in ("http", "https") or not parsed_image_url.netloc:
            return data, "Image URL must start with http:// or https://."

    data["price"] = price
    return data, None


def _event_form_values(event):
    if event is None:
        return None
    return {
        "title": event["title"],
        "description": event["description"],
        "event_date": event["event_date"],
        "event_time": event["event_time"],
        "location": event["location"],
        "image_url": event["image_url"],
        "price": event["price"],
    }


def _validate_contact_form():
    """Return validated contact fields and an error for an invalid submission."""
    data = {
        "full_name": request.form.get("full_name", "").strip(),
        "email": request.form.get("email", "").strip().lower(),
        "subject": request.form.get("subject", "").strip(),
        "message": request.form.get("message", "").strip(),
    }

    if not all(data.values()):
        return data, "Please fill in every field."
    if len(data["full_name"]) > 100 or sum(
        character.isalpha() for character in data["full_name"]
    ) < 2:
        return data, "Please enter a valid name (at least 2 letters, up to 100 characters)."
    if (
        len(data["email"]) > 254
        or len(data["email"].split("@")[0]) > 64
        or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", data["email"]) is None
    ):
        return data, "Please enter a valid email address."
    if len(data["subject"]) > 150:
        return data, "Please keep the subject under 150 characters."
    if len(data["message"]) > 5000:
        return data, "Please keep your message under 5,000 characters."
    return data, None


@main.route("/")
def home():
    """Display the Eventify homepage."""
    return render_template(
        "index.html",
        events=get_events(),
        today=date.today().isoformat(),
    )


@main.route("/about")
def about():
    """Display information about Eventify."""
    return render_template("about.html")


@main.route("/register", methods=["GET", "POST"])
def register():
    """Register a customer account and sign the customer in."""
    if session.get("customer_id"):
        return redirect(url_for("main.my_bookings"))

    form_data = {"name": "", "email": ""}
    error = None
    if request.method == "POST":
        _validate_csrf_token()
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        password_confirmation = request.form.get("password_confirmation", "")
        form_data = {"name": name, "email": email}

        if not name or not email or not password or not password_confirmation:
            error = "Please fill in every field."
        elif len(name) > 100 or sum(character.isalpha() for character in name) < 2:
            error = "Please enter a valid name (at least 2 letters, up to 100 characters)."
        elif (
            len(email) > 254
            or len(email.split("@")[0]) > 64
            or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is None
        ):
            error = "Please enter a valid email address."
        elif len(password) < 12 or len(password) > 128:
            error = "Password must be between 12 and 128 characters."
        elif password != password_confirmation:
            error = "Passwords do not match."
        elif get_customer_by_email(email) is not None:
            error = "An account with this email already exists."
        else:
            try:
                customer_id = create_customer(
                    name,
                    email,
                    generate_password_hash(password),
                )
            except sqlite3.IntegrityError:
                if get_customer_by_email(email) is None:
                    raise
                error = "An account with this email already exists."
            else:
                session.clear()
                session["customer_id"] = customer_id
                session.permanent = True
                return redirect(url_for("main.my_bookings"))

    return render_template(
        "customer_register.html",
        form_data=form_data,
        error=error,
    )


@main.route("/login", methods=["GET", "POST"])
def customer_login():
    """Authenticate a customer using their email and password."""
    if session.get("customer_id"):
        return redirect(url_for("main.my_bookings"))

    error = None
    email = ""
    if request.method == "POST":
        _validate_csrf_token()
        email = request.form.get("email", "").strip().lower()
        password = request.form.get("password", "")
        customer = get_customer_by_email(email) if len(email) <= 254 else None
        if (
            customer is None
            or len(password) > 128
            or not check_password_hash(customer["password_hash"], password)
        ):
            error = "Email or password is incorrect."
        else:
            session.clear()
            session["customer_id"] = customer["id"]
            session.permanent = True
            next_path = request.args.get("next", "")
            parsed_next_path = urlsplit(next_path)
            if (
                parsed_next_path.path == url_for("main.my_bookings")
                and not parsed_next_path.scheme
                and not parsed_next_path.netloc
                and "\\" not in next_path
            ):
                return redirect(next_path)
            return redirect(url_for("main.home"))

    return render_template("customer_login.html", email=email, error=error)


@main.route("/logout", methods=["POST"])
@customer_required
def customer_logout():
    """Log the current customer out after validating the form token."""
    _validate_csrf_token()
    session.clear()
    return redirect(url_for("main.home"))


@main.route("/my-bookings")
@customer_required
def my_bookings():
    """Show bookings associated with the signed-in customer account."""
    customer = get_customer_by_id(session.get("customer_id"))
    if customer is None:
        session.clear()
        return redirect(url_for("main.customer_login"))
    return render_template(
        "customer_bookings.html",
        customer=customer,
        bookings=get_customer_bookings(customer["id"]),
    )


@main.route("/my-bookings/<int:booking_id>/ticket")
@customer_required
def customer_booking_ticket(booking_id):
    """Show an authenticated customer's ticket and QR code again."""
    customer = get_customer_by_id(session.get("customer_id"))
    if customer is None:
        session.clear()
        return redirect(url_for("main.customer_login"))

    ticket = get_customer_ticket(customer["id"], booking_id)
    if ticket is None:
        abort(404)

    ticket_code, _ = create_ticket_code(
        ticket["booking_id"],
        ticket["event_id"],
        reissued=True,
    )
    return _render_digital_ticket(ticket_code, ticket)


@main.route("/contact", methods=["GET", "POST"])
def contact():
    """Show the contact form and save valid messages."""
    form_data = {"full_name": "", "email": "", "subject": "", "message": ""}
    error = None

    if request.method == "POST":
        _validate_csrf_token()
        form_data, error = _validate_contact_form()
        if error is None:
            create_contact_message(
                form_data["full_name"],
                form_data["email"],
                form_data["subject"],
                form_data["message"],
            )
            flash("Thanks for reaching out. Your message is on its way to our team.", "success")
            return redirect(url_for("main.contact"))

    return render_template("contact.html", form_data=form_data, error=error)


@main.route("/tickets/<ticket_code>")
def digital_ticket(ticket_code):
    """Display a digital ticket after validating its signed code."""
    ticket = _find_ticket(ticket_code)
    if ticket is None:
        return "Ticket not found.", 404
    return _render_digital_ticket(ticket_code, ticket)


@main.route("/tickets/<ticket_code>/download")
def download_ticket_pdf(ticket_code):
    """Generate a downloadable PDF copy of a valid digital ticket."""
    ticket = _find_ticket(ticket_code)
    if ticket is None:
        return "Ticket not found.", 404

    styles = getSampleStyleSheet()
    title_style = ParagraphStyle(
        "EventifyTicketTitle",
        parent=styles["Title"],
        textColor=colors.HexColor("#dd6381"),
        fontSize=25,
        spaceAfter=5,
    )
    subtitle_style = ParagraphStyle(
        "EventifyTicketSubtitle",
        parent=styles["Normal"],
        textColor=colors.HexColor("#766b63"),
        fontSize=11,
        spaceAfter=18,
    )
    label_style = ParagraphStyle(
        "EventifyTicketLabel",
        parent=styles["Normal"],
        textColor=colors.HexColor("#8e786c"),
        fontSize=9,
    )
    value_style = ParagraphStyle(
        "EventifyTicketValue",
        parent=styles["Normal"],
        textColor=colors.HexColor("#292622"),
        fontSize=11,
    )

    detail_rows = [
        [
            Paragraph(label, label_style),
            Paragraph(escape(str(value)), value_style),
        ]
        for label, value in (
            ("Booking ID", f"#{ticket['booking_id']}"),
            ("Event", ticket["event_name"]),
            ("Customer", ticket["name"]),
            ("Date and time", f"{ticket['event_date']} at {ticket['event_time']}"),
            ("Venue", ticket["location"]),
            (
                "Ticket price",
                "Free"
                if float(ticket["ticket_price"]) == 0
                else f"INR {float(ticket['ticket_price']):.2f}",
            ),
        )
    ]
    details_table = Table(detail_rows, colWidths=[38 * mm, 120 * mm], hAlign="LEFT")
    details_table.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#fffaf7")),
                ("BOX", (0, 0), (-1, -1), 0.7, colors.HexColor("#f0e5df")),
                ("INNERGRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#f0e5df")),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("LEFTPADDING", (0, 0), (-1, -1), 11),
                ("RIGHTPADDING", (0, 0), (-1, -1), 11),
                ("TOPPADDING", (0, 0), (-1, -1), 10),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
            ]
        )
    )
    story = [
        Paragraph("Eventify", title_style),
        Paragraph("Your digital event ticket", subtitle_style),
        details_table,
        Spacer(1, 16),
        PdfImage(BytesIO(_ticket_qr_png(ticket_code)), width=48 * mm, height=48 * mm),
        Paragraph("Show this QR code to an event organizer at check-in.", subtitle_style),
    ]
    pdf_data = BytesIO()
    SimpleDocTemplate(
        pdf_data,
        pagesize=A4,
        title=f"Eventify E-ticket #{ticket['booking_id']}",
    ).build(story)

    response = make_response(pdf_data.getvalue())
    response.headers["Content-Type"] = "application/pdf"
    response.headers["Content-Disposition"] = (
        f"attachment; filename=\"eventify-ticket-{ticket['booking_id']}.pdf\""
    )
    return response


@main.route("/events/create", methods=["GET", "POST"])
def create_event_page():
    """Display the event form to admins and save validated submissions."""
    if not session.get("admin_authenticated"):
        return redirect(url_for("admin.login"))
    if request.method == "POST":
        _validate_csrf_token()
        form_data, error = _validate_event_form()
        if error is None:
            create_event_record(form_data)
            return redirect(url_for("main.home"))
    else:
        error = None
        form_data = None

    return render_template(
        "create_event.html",
        error=error,
        form_data=form_data,
    )


@main.route("/events/<int:event_id>")
def event_details(event_id):
    """Display the details page for one event."""
    event = get_event(event_id)
    if event is None:
        return "Event not found.", 404

    return render_template("event_details.html", event=event)


@main.route("/events/<int:event_id>/book", methods=["GET", "POST"])
def book_event(event_id):
    """Validate and save a booking for an event."""
    event = get_event(event_id)
    if event is None:
        return "Event not found.", 404

    customer = get_customer_by_id(session.get("customer_id"))
    form_data = {
        "name": customer["name"] if customer else "",
        "email": customer["email"] if customer else "",
        "phone": "",
    }
    error = None

    if request.method == "POST":
        name = (
            customer["name"]
            if customer
            else request.form.get("name", "").strip()
        )
        email = (
            customer["email"]
            if customer
            else request.form.get("email", "").strip().lower()
        )
        phone = request.form.get("phone", "").strip()
        form_data = {"name": name, "email": email, "phone": phone}

        if not name or not email or not phone:
            error = "Please fill in all fields."
        elif len(name) > 100 or sum(character.isalpha() for character in name) < 2:
            error = "Please enter a valid name (at least 2 letters, up to 100 characters)."
        elif (
            len(email) > 254
            or len(email.split("@")[0]) > 64
            or re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", email) is None
        ):
            error = "Please enter a valid email address."
        else:
            phone_digits = re.sub(r"\D", "", phone)
            if (
                re.fullmatch(r"\+?[\d\s().-]+", phone) is None
                or not 7 <= len(phone_digits) <= 15
            ):
                error = "Please enter a valid phone number."
            elif booking_exists(event_id, email):
                error = "This email already has a booking for this event."
            else:
                try:
                    booking_id, ticket_code = create_booking(
                        event_id,
                        name,
                        email,
                        phone,
                        customer_id=customer["id"] if customer else None,
                    )
                except sqlite3.IntegrityError:
                    if not booking_exists(event_id, email):
                        raise
                    error = "This email already has a booking for this event."
                else:
                    return _render_digital_ticket(
                        ticket_code,
                        _find_ticket(ticket_code),
                    )

        return (
            render_template(
                "booking.html",
                event=event,
                customer=customer,
                form_data=form_data,
                error=error,
            ),
            409 if error == "This email already has a booking for this event." else 200,
        )

    return render_template(
        "booking.html",
        event=event,
        customer=customer,
        form_data=form_data,
        error=None,
    )


@admin.route("/login", methods=["GET", "POST"])
def login():
    """Authenticate an administrator using environment-configured credentials."""
    error = None
    password_hash = current_app.config.get("ADMIN_PASSWORD_HASH")

    if request.method == "POST":
        username = request.form.get("username", "").strip()
        password = request.form.get("password", "")
        configured_username = current_app.config.get("ADMIN_USERNAME", "")
        if not password_hash or not configured_username:
            error = (
                "Admin login is not configured. Set "
                "EVENTIFY_ADMIN_USERNAME and EVENTIFY_ADMIN_PASSWORD_HASH."
            )
            return render_template("admin_login.html", error=error)

        if (
            len(username) > 100
            or len(password) > 1024
            or not hmac.compare_digest(username, configured_username)
        ):
            error = "Admin login is not configured or the credentials are incorrect."
            return render_template("admin_login.html", error=error)

        try:
            password_matches = check_password_hash(password_hash, password)
        except (TypeError, ValueError):
            current_app.logger.exception(
                "EVENTIFY_ADMIN_PASSWORD_HASH is not a valid Werkzeug password hash."
            )
            error = "Admin password configuration is invalid. Generate a new password hash."
            return render_template("admin_login.html", error=error)

        if not password_matches:
            error = "Admin login is not configured or the credentials are incorrect."
        else:
            session.clear()
            session["admin_authenticated"] = True
            session.permanent = True
            next_path = request.args.get("next", "")
            parsed_next_path = urlsplit(next_path)
            if (
                parsed_next_path.path.startswith("/admin/")
                and not parsed_next_path.scheme
                and not parsed_next_path.netloc
                and "\\" not in next_path
            ):
                return redirect(next_path)
            return redirect(url_for("admin.dashboard"))

    return render_template("admin_login.html", error=error)


@admin.route("/logout", methods=["POST"])
def logout():
    """End the current admin session."""
    session.clear()
    return redirect(url_for("admin.login"))


@admin.route("/")
def dashboard():
    """Show database statistics and all current events."""
    today = date.today()
    week_start = today - timedelta(days=today.weekday())
    week_days = [week_start + timedelta(days=offset) for offset in range(7)]
    events = get_admin_events()
    week_dates = {day.isoformat() for day in week_days}
    return render_template(
        "admin_dashboard.html",
        stats=get_dashboard_stats(),
        events=events,
        weekly_events=[event for event in events if event["event_date"] in week_dates],
        monthly_bookings=get_monthly_booking_analytics(),
        weekly_bookings=get_weekly_booking_analytics(),
        calendar_month=today.strftime("%B %Y"),
        calendar_weeks=month_calendar.monthcalendar(today.year, today.month),
        today_day=today.day,
        today_iso=today.isoformat(),
        week_days=week_days,
        week_label=(
            f"{week_days[0].strftime('%b')} {week_days[0].day} - "
            f"{week_days[-1].strftime('%b')} {week_days[-1].day}"
        ),
    )


@admin.route("/dashboard")
def dashboard_page():
    """Expose the explicit dashboard URL while preserving /admin/."""
    return dashboard()


@admin.route("/events/new", methods=["GET", "POST"])
def add_event():
    """Create an event after validating administrator input."""
    error = None
    form_data = {
        "title": "",
        "description": "",
        "event_date": "",
        "event_time": "12:00",
        "location": "",
        "image_url": "",
        "price": "0",
    }

    if request.method == "POST":
        form_data, error = _validate_event_form()
        if error is None:
            event_id = create_event_record(form_data)
            return redirect(url_for("admin.dashboard", created=event_id))

    return render_template(
        "admin_event_form.html",
        page_title="Add event",
        form_data=form_data,
        error=error,
    )


def create_event_record(form_data):
    """Save a validated admin event form using the existing event model."""
    return create_event(
        form_data["title"],
        form_data["description"],
        form_data["event_date"],
        form_data["location"],
        form_data["image_url"],
        form_data["price"],
        form_data["event_time"],
    )


@admin.route("/events/<int:event_id>/edit", methods=["GET", "POST"])
def edit_event(event_id):
    """Edit an existing event after validating administrator input."""
    event = get_event(event_id)
    if event is None:
        return "Event not found.", 404

    error = None
    form_data = _event_form_values(event)
    if request.method == "POST":
        form_data, error = _validate_event_form()
        if error is None:
            update_event(
                event_id,
                form_data["title"],
                form_data["description"],
                form_data["event_date"],
                form_data["location"],
                form_data["image_url"],
                form_data["price"],
                form_data["event_time"],
            )
            return redirect(url_for("admin.dashboard", updated=event_id))

    return render_template(
        "admin_event_form.html",
        page_title="Edit event",
        form_data=form_data,
        error=error,
    )


@admin.route("/events/<int:event_id>/delete", methods=["POST"])
def remove_event(event_id):
    """Delete an event and its associated bookings."""
    if get_event(event_id) is None:
        return "Event not found.", 404
    delete_event(event_id)
    return redirect(url_for("admin.dashboard", deleted=event_id))


@admin.route("/bookings")
def bookings():
    """Show bookings, optionally filtered by customer or event name."""
    search = request.args.get("q", "").strip()[:100]
    return render_template(
        "admin_bookings.html",
        bookings=get_admin_bookings(search),
        search=search,
    )


@admin.route("/bookings/<int:booking_id>/delete", methods=["POST"])
def remove_booking(booking_id):
    """Delete one booking after the admin CSRF check."""
    if get_admin_booking(booking_id) is None:
        return "Booking not found.", 404
    delete_booking(booking_id)
    return redirect(url_for("admin.bookings", deleted=booking_id))


@admin.route("/bookings/<int:booking_id>")
def booking_details(booking_id):
    """Show one booking and the event details connected to it."""
    booking = get_admin_booking(booking_id)
    if booking is None:
        return "Booking not found.", 404
    return render_template("admin_booking_detail.html", booking=booking)


@admin.route("/messages")
def contact_messages():
    """Show contact form messages for the signed-in administrator."""
    return render_template(
        "admin_messages.html",
        messages=get_admin_contact_messages(),
    )


@admin.route("/tickets/verify/<ticket_code>", methods=["GET", "POST"])
def verify_ticket(ticket_code):
    """Verify a signed ticket and atomically redeem it for event entry."""
    ticket = _find_ticket(ticket_code)
    if ticket is None:
        status = "invalid"
    elif request.method == "POST":
        if ticket["redeemed_at"]:
            status = "used"
        elif redeem_ticket(hash_ticket_code(ticket_code)):
            ticket = _find_ticket(ticket_code)
            status = "redeemed"
        else:
            ticket = _find_ticket(ticket_code)
            status = "used" if ticket and ticket["redeemed_at"] else "invalid"
    else:
        status = "used" if ticket["redeemed_at"] else "ready"

    return render_template(
        "admin_ticket_verify.html",
        ticket=ticket,
        ticket_code=ticket_code,
        status=status,
    )
