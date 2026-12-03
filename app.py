import os
import sys
import smtplib
import calendar
import subprocess
from flask import Flask, render_template, request, redirect, url_for, jsonify, flash, make_response, send_file, \
    after_this_request, has_request_context, abort, session
import json
import re
import html
import base64
import hashlib
import io
import secrets
from decimal import Decimal
from datetime import datetime, date, timedelta
from types import SimpleNamespace
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from email.mime.application import MIMEApplication
from werkzeug.utils import secure_filename
from sqlalchemy import text, inspect, func
from sqlalchemy.exc import IntegrityError
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from flask_bcrypt import Bcrypt

from models import db, User, EmailVerification, SCI, BienImmobilier, Appartement, Locataire, Paiement, AppelLoyer, Quittance, \
    ProgrammationAppel, ConfigEmail, DocumentLocataire, EtatDesLieux, PhotoEtatLieux, PrefillPdfHistorique, \
    StatutPaiement, StatutLocataire, TypeEtatLieux, Garant

VERSION = "4.0.8"
def get_user_data_dir():
    data_dir = os.environ.get('BAYBAY_DATA_DIR')
    if data_dir:
        return data_dir
    if sys.platform == 'win32':
        appdata = os.environ.get('APPDATA', os.path.expanduser('~'))
        data_dir = os.path.join(appdata, 'BayBay')
    else:
        data_dir = os.path.join(os.path.expanduser('~'), '.baybay')
    return data_dir


if getattr(sys, 'frozen', False):
    INTERNAL_DIR = getattr(sys, '_MEIPASS', os.path.dirname(sys.executable))
else:
    INTERNAL_DIR = os.path.dirname(os.path.abspath(__file__))

USER_DATA_DIR = get_user_data_dir()
os.makedirs(USER_DATA_DIR, exist_ok=True)

TEMPLATE_FOLDER = os.path.join(INTERNAL_DIR, 'templates')
STATIC_FOLDER = os.path.join(INTERNAL_DIR, 'static')
UPLOAD_FOLDER = os.path.join(USER_DATA_DIR, 'uploads')
DATABASE_PATH = os.path.join(USER_DATA_DIR, 'baybay.db')

from dotenv import load_dotenv

# Charger les variables d'environnement
# 1. Depuis le dossier du projet/exécutable
load_dotenv(os.path.join(INTERNAL_DIR, '.env'))
# 2. Depuis le dossier de données de l'utilisateur (%APPDATA%/BayBay/.env)
load_dotenv(os.path.join(USER_DATA_DIR, '.env'))

app = Flask(__name__, template_folder=TEMPLATE_FOLDER, static_folder=STATIC_FOLDER)
from werkzeug.middleware.proxy_fix import ProxyFix
app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_port=1, x_prefix=1)

@app.after_request
def add_header(response):
    if request.path.startswith('/static/'):
        response.headers["Cache-Control"] = "public, max-age=604800"
    else:
        response.headers["Cache-Control"] = "no-cache, no-store, must-revalidate"
        response.headers["Pragma"] = "no-cache"
        response.headers["Expires"] = "0"
    return response

def _is_desktop():
    if not has_request_context():
        return False
    ua = request.headers.get('User-Agent', '')
    hdr = request.headers.get('X-BayBay-Desktop', '')
    return bool('BayBayDesktop' in ua or 'Electron' in ua or hdr == '1' or getattr(sys, 'frozen', False) or os.environ.get('BAYBAY_DESKTOP') == '1')

@app.context_processor
def inject_globals():
    is_desktop_app = _is_desktop()
    banner_dismissed = bool(request.cookies.get('baybay_hide_download_banner') == '1') if has_request_context() else False
    return dict(app_version=VERSION, is_desktop_app=is_desktop_app, banner_dismissed=banner_dismissed)

_env_secret_key = os.environ.get('SECRET_KEY', '').strip()
if not _env_secret_key:
    _env_secret_key = secrets.token_hex(32)
    print("[SECURITY WARNING] SECRET_KEY non definie dans .env - cle ephemere generee.")
app.config['SECRET_KEY'] = _env_secret_key
app.config['SQLALCHEMY_DATABASE_URI'] = os.environ.get('DATABASE_URL', f'sqlite:///{DATABASE_PATH}')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
app.config['MAX_CONTENT_LENGTH'] = 16 * 1024 * 1024
_secure_cookies = os.environ.get('SESSION_COOKIE_SECURE', '').strip().lower() in ('1', 'true', 'yes')
app.config['SESSION_COOKIE_HTTPONLY'] = True
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
app.config['SESSION_COOKIE_SECURE'] = _secure_cookies
app.config['REMEMBER_COOKIE_DURATION'] = timedelta(days=30)
app.config['REMEMBER_COOKIE_HTTPONLY'] = True
app.config['REMEMBER_COOKIE_SAMESITE'] = 'Lax'
app.config['REMEMBER_COOKIE_SECURE'] = _secure_cookies

os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'assurances'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'photos'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'photos'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'quittances'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'appels_loyer'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'drafts'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'generated'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'uploaded'), exist_ok=True)
os.makedirs(os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'attached'), exist_ok=True)

db.init_app(app)
bcrypt = Bcrypt(app)
login_manager = LoginManager(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Veuillez vous connecter pour accéder à cette page.'
login_manager.login_message_category = 'warning'


@login_manager.user_loader
def load_user(user_id):
    try:
        user_id_int = int(user_id)
    except (TypeError, ValueError):
        return None
    return db.session.get(User, user_id_int)


def _generate_quittance_public_ref():
    return f"Q{secrets.token_hex(6).upper()}"


def _ensure_quittance_public_ref_schema():
    inspector = inspect(db.engine)
    if not inspector.has_table('quittance'):
        return
    columns = inspector.get_columns('quittance')
    column_names = {col['name'] for col in columns}
    if 'public_ref' not in column_names:
        db.session.execute(text('ALTER TABLE quittance ADD COLUMN public_ref VARCHAR(24)'))

    indexes = inspector.get_indexes('quittance')
    index_names = {idx['name'] for idx in indexes}
    if 'idx_quittance_public_ref' not in index_names:
        db.session.execute(text('CREATE UNIQUE INDEX idx_quittance_public_ref ON quittance(public_ref)'))
    db.session.commit()


def _backfill_quittance_public_refs():
    existing_refs = {ref for (ref,) in
                     db.session.query(Quittance.public_ref).filter(Quittance.public_ref.isnot(None)).all()}
    pending = Quittance.query.filter((Quittance.public_ref.is_(None)) | (Quittance.public_ref == '')).all()
    if not pending:
        return

    for quittance in pending:
        ref = _generate_quittance_public_ref()
        while ref in existing_refs:
            ref = _generate_quittance_public_ref()
        quittance.public_ref = ref
        existing_refs.add(ref)

    db.session.commit()


def _ensure_programmation_schema():
    inspector = inspect(db.engine)
    if not inspector.has_table('programmation_appel'):
        return
    columns = inspector.get_columns('programmation_appel')
    column_names = {col['name'] for col in columns}
    if 'sujet' not in column_names:
        db.session.execute(text('ALTER TABLE programmation_appel ADD COLUMN sujet TEXT'))
        db.session.commit()


def _ensure_sci_and_bien_schema():
    inspector = inspect(db.engine)

    if inspector.has_table('sci'):
        sci_columns = inspector.get_columns('sci')
        sci_column_names = {col['name'] for col in sci_columns}
        if 'type_sci' not in sci_column_names:
            db.session.execute(text("ALTER TABLE sci ADD COLUMN type_sci VARCHAR(20) NOT NULL DEFAULT 'Immeuble'"))
            db.session.commit()

    if inspector.has_table('bien_immobilier'):
        bien_columns = inspector.get_columns('bien_immobilier')
        bien_column_names = {col['name'] for col in bien_columns}
        if 'charges_json' not in bien_column_names:
            db.session.execute(text('ALTER TABLE bien_immobilier ADD COLUMN charges_json TEXT'))
            db.session.commit()


def _ensure_appartement_schema():
    inspector = inspect(db.engine)
    if not inspector.has_table('appartement'):
        return
    columns = inspector.get_columns('appartement')
    column_names = {col['name'] for col in columns}
    if 'nom_entreprise' not in column_names:
        db.session.execute(text('ALTER TABLE appartement ADD COLUMN nom_entreprise VARCHAR(200)'))
        db.session.commit()
    if 'charges_json' not in column_names:
        db.session.execute(text('ALTER TABLE appartement ADD COLUMN charges_json TEXT'))
        db.session.commit()


def _ensure_proprietaire_schema():
    inspector = inspect(db.engine)
    if inspector.has_table('user'):
        columns = inspector.get_columns('user')
        col_names = {c['name'] for c in columns}
        for col, defn in [
            ('nom_proprietaire', 'VARCHAR(100)'),
            ('prenom_proprietaire', 'VARCHAR(100)'),
            ('adresse_proprietaire', 'VARCHAR(300)'),
            ('code_postal_proprietaire', 'VARCHAR(10)'),
            ('ville_proprietaire', 'VARCHAR(100)'),
        ]:
            if col not in col_names:
                db.session.execute(text(f'ALTER TABLE `user` ADD COLUMN {col} {defn}'))
        db.session.commit()
    if inspector.has_table('bien_immobilier'):
        columns = inspector.get_columns('bien_immobilier')
        col_names = {c['name'] for c in columns}
        if 'user_id' not in col_names:
            db.session.execute(text('ALTER TABLE bien_immobilier ADD COLUMN user_id INTEGER'))
            db.session.commit()
        # Rendre sci_id nullable dans MySQL
        if 'sci_id' in col_names:
            try:
                db.session.execute(text('ALTER TABLE bien_immobilier MODIFY COLUMN sci_id INTEGER NULL'))
                db.session.commit()
            except Exception:
                pass


def _is_valid_email(value):
    return bool(value and re.match(r'^[^@\s]+@[^@\s]+\.[^@\s]+$', value))


def _ensure_user_email_schema():
    inspector = inspect(db.engine)
    if not inspector.has_table('user'):
        return

    columns = inspector.get_columns('user')
    column_names = {col['name'] for col in columns}
    if 'email' not in column_names:
        db.session.execute(text('ALTER TABLE `user` ADD COLUMN email VARCHAR(200)'))
        db.session.commit()

    users = User.query.order_by(User.id.asc()).all()
    used_emails = set()

    for user in users:
        candidate = (user.email or '').strip().lower()
        if not _is_valid_email(candidate):
            pseudo_candidate = (user.pseudo or '').strip().lower()
            if _is_valid_email(pseudo_candidate):
                candidate = pseudo_candidate
            else:
                candidate = f'user{user.id}@baybay.local'

        base_candidate = candidate
        suffix = 1
        while candidate in used_emails:
            local, domain = base_candidate.split('@', 1)
            candidate = f'{local}+{suffix}@{domain}'
            suffix += 1

        user.email = candidate
        used_emails.add(candidate)

    db.session.commit()

    indexes = inspector.get_indexes('user')
    index_names = {idx['name'] for idx in indexes}
    if 'idx_user_email' not in index_names:
        db.session.execute(text('CREATE UNIQUE INDEX idx_user_email ON `user`(email)'))
        db.session.commit()


def _ensure_config_email_schema():
    inspector = inspect(db.engine)
    if not inspector.has_table('config_email'):
        return

    columns = inspector.get_columns('config_email')
    column_names = {col['name'] for col in columns}

    if 'user_id' not in column_names:
        db.session.execute(text('ALTER TABLE config_email ADD COLUMN user_id INTEGER'))
        db.session.commit()

    if 'signature_data' not in column_names:
        db.session.execute(text('ALTER TABLE config_email ADD COLUMN signature_data TEXT'))
        db.session.commit()

    first_user = User.query.order_by(User.id.asc()).first()
    if first_user:
        db.session.execute(text('UPDATE config_email SET user_id = :uid WHERE user_id IS NULL'), {'uid': first_user.id})
        db.session.commit()


def _ensure_garant_schema():
    try:
        from sqlalchemy import inspect
        inspector = inspect(db.engine)
        tables = inspector.get_table_names()
        if 'garant' not in tables:
            db.create_all()
            print("[SCHEMA] Table 'garant' créée avec succès.")
    except Exception as e:
        print(f"[SCHEMA] Erreur création schéma garant: {e}")


with app.app_context():
    db.create_all()
    _ensure_proprietaire_schema()
    _ensure_user_email_schema()
    _ensure_config_email_schema()
    _ensure_quittance_public_ref_schema()
    _backfill_quittance_public_refs()
    _ensure_programmation_schema()
    _ensure_sci_and_bien_schema()
    _ensure_appartement_schema()
    _ensure_garant_schema()


def _get_bailleur_info(bien):
    """Retourne les infos du bailleur: depuis la SCI si elle existe, sinon depuis le propriétaire direct."""
    if bien and bien.sci_id and bien.sci:
        sci = bien.sci
        return {
            'nom': sci.nom or '',
            'adresse': sci.adresse or '',
            'code_postal': sci.code_postal or '',
            'ville': sci.ville or '',
            'siret': sci.siret or '',
            'is_sci': True,
        }
    if bien and bien.user_id:
        owner = db.session.get(User, bien.user_id)
        if owner:
            nom_parts = [p for p in [owner.prenom_proprietaire, owner.nom_proprietaire] if p]
            nom = ' '.join(nom_parts) if nom_parts else (owner.pseudo or owner.email or '')
            return {
                'nom': nom,
                'adresse': owner.adresse_proprietaire or '',
                'code_postal': owner.code_postal_proprietaire or '',
                'ville': owner.ville_proprietaire or '',
                'siret': '',
                'is_sci': False,
            }
    return {'nom': '', 'adresse': '', 'code_postal': '', 'ville': '', 'siret': '', 'is_sci': False}


def format_currency(value):
    if value is None:
        return "0,00 €"
    return f"{float(value):,.2f} €".replace(",", " ").replace(".", ",")


def format_date(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return value.strftime('%d/%m/%Y')


def format_datetime(value):
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return value.strftime('%d/%m/%Y à %H:%M')


app.jinja_env.filters['currency'] = format_currency
app.jinja_env.filters['date_fr'] = format_date
app.jinja_env.filters['datetime_fr'] = format_datetime

MOIS_FR = {
    1: 'Janvier', 2: 'Février', 3: 'Mars', 4: 'Avril',
    5: 'Mai', 6: 'Juin', 7: 'Juillet', 8: 'Août',
    9: 'Septembre', 10: 'Octobre', 11: 'Novembre', 12: 'Décembre'
}
app.jinja_env.globals['MOIS_FR'] = MOIS_FR

SCI_TYPES_ALLOWED = {'Immeuble', 'Entrepot'}
BIEN_TYPES_ALLOWED = {'Immeuble', 'Entrepot'}
APPART_TYPES_ALLOWED = {'Appartement', 'Box', 'Local Commerciale', 'Entrepot'}


def _postprocess_pdf_rounded_borders(pdf_path):
    try:
        import fitz
        GREEN = (5 / 255, 150 / 255, 105 / 255)

        doc = fitz.open(pdf_path)
        for page in doc:
            drawings = page.get_drawings()
            green_all = []
            for d in drawings:
                c = d.get("color")
                if c and len(c) >= 3 and c[1] > 0.5 and c[0] < 0.1 and c[2] > 0.3:
                    green_all.append(d["rect"])

            has_vertical = any(abs(r.x1 - r.x0) < 1 for r in green_all)
            if not has_vertical:
                continue

            vertical = [r for r in green_all if abs(r.x1 - r.x0) < 1]
            vy_min = min(min(r.y0, r.y1) for r in vertical)
            vy_max = max(max(r.y0, r.y1) for r in vertical)
            green_rects = []
            for r in green_all:
                is_vertical = abs(r.x1 - r.x0) < 1
                is_in_rect_zone = (min(r.y0, r.y1) >= vy_min - 2) and (max(r.y0, r.y1) <= vy_max + 2)
                if is_vertical or is_in_rect_zone:
                    green_rects.append(r)

            if not green_rects:
                continue

            x0 = min(r.x0 for r in green_rects)
            y0 = min(r.y0 for r in green_rects)
            x1 = max(r.x1 for r in green_rects)
            y1 = max(r.y1 for r in green_rects)
            bbox = fitz.Rect(x0, y0, x1, y1)

            radius = 8
            shape = page.new_shape()
            for gr in green_rects:
                erase = gr + (-1, -1, 1, 1)
                shape.draw_rect(erase)
                shape.finish(color=(1, 1, 1), fill=(1, 1, 1), width=0)
            shape.commit()

            shape = page.new_shape()
            radius = 8
            r = bbox
            shape.draw_line(fitz.Point(r.x0 + radius, r.y0), fitz.Point(r.x1 - radius, r.y0))
            shape.draw_curve(fitz.Point(r.x1 - radius, r.y0), fitz.Point(r.x1, r.y0), fitz.Point(r.x1, r.y0 + radius))
            shape.draw_line(fitz.Point(r.x1, r.y0 + radius), fitz.Point(r.x1, r.y1 - radius))
            shape.draw_curve(fitz.Point(r.x1, r.y1 - radius), fitz.Point(r.x1, r.y1), fitz.Point(r.x1 - radius, r.y1))
            shape.draw_line(fitz.Point(r.x1 - radius, r.y1), fitz.Point(r.x0 + radius, r.y1))
            shape.draw_curve(fitz.Point(r.x0 + radius, r.y1), fitz.Point(r.x0, r.y1), fitz.Point(r.x0, r.y1 - radius))
            shape.draw_line(fitz.Point(r.x0, r.y1 - radius), fitz.Point(r.x0, r.y0 + radius))
            shape.draw_curve(fitz.Point(r.x0, r.y0 + radius), fitz.Point(r.x0, r.y0), fitz.Point(r.x0 + radius, r.y0))
            shape.finish(color=GREEN, width=1)
            shape.commit()

        doc.save(pdf_path, incremental=True, encryption=0)
        doc.close()
    except Exception as e:
        print(f"[WARN] Post-traitement PDF (rounded borders) echoue: {e}")


def html_to_pdf(html_content, output_path):
    xhtml2pdf_error = pdfkit_error = weasy_error = 'non tenté'

    def _extract_text_lines(source_html):
        text = re.sub(r'(?is)<(script|style).*?>.*?</\1>', ' ', source_html)
        text = re.sub(r'(?i)<br\s*/?>', '\n', text)
        text = re.sub(r'(?i)</(p|div|h1|h2|h3|h4|h5|h6|li|tr|table|section)>', '\n', text)
        text = re.sub(r'<[^>]+>', ' ', text)
        text = html.unescape(text)
        lines = [re.sub(r'\s+', ' ', line).strip() for line in text.splitlines()]
        return [line for line in lines if line]

    def _write_basic_pdf(lines, path):
        safe_lines = lines[:52] if lines else ["Document"]

        def _pdf_escape(s):
            return s.replace('\\', '\\\\').replace('(', '\\(').replace(')', '\\)')

        content_ops = ["BT", "/F1 11 Tf", "50 800 Td"]
        for line in safe_lines:
            clean = _pdf_escape(line[:120])
            content_ops.append(f"({clean}) Tj")
            content_ops.append("0 -14 Td")
        content_ops.append("ET")

        content_stream = "\n".join(content_ops).encode('latin-1', errors='replace')

        objects = [
            b"<< /Type /Catalog /Pages 2 0 R >>",
            b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Resources << /Font << /F1 5 0 R >> >> /Contents 4 0 R >>",
            b"<< /Length " + str(len(content_stream)).encode(
                'ascii') + b" >>\nstream\n" + content_stream + b"\nendstream",
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>"
        ]

        pdf_data = bytearray(b"%PDF-1.4\n%\xe2\xe3\xcf\xd3\n")
        offsets = [0]

        for index, obj in enumerate(objects, start=1):
            offsets.append(len(pdf_data))
            pdf_data.extend(f"{index} 0 obj\n".encode('ascii'))
            pdf_data.extend(obj)
            pdf_data.extend(b"\nendobj\n")

        xref_pos = len(pdf_data)
        pdf_data.extend(f"xref\n0 {len(objects) + 1}\n".encode('ascii'))
        pdf_data.extend(b"0000000000 65535 f \n")
        for off in offsets[1:]:
            pdf_data.extend(f"{off:010d} 00000 n \n".encode('ascii'))

        pdf_data.extend(f"trailer\n<< /Size {len(objects) + 1} /Root 1 0 R >>\n".encode('ascii'))
        pdf_data.extend(f"startxref\n{xref_pos}\n%%EOF\n".encode('ascii'))

        with open(path, 'wb') as pdf_file:
            pdf_file.write(pdf_data)

    try:
        from weasyprint import HTML
        HTML(string=html_content).write_pdf(output_path)
        print("[PDF] weasyprint: succès")
        return True, None
    except Exception as e:
        weasy_error = str(e)
        print(f"[PDF] weasyprint échoué: {weasy_error}")

    try:
        import pdfkit
        options = {
            'page-size': 'A4',
            'margin-top': '0.6in',
            'margin-right': '0.6in',
            'margin-bottom': '0.6in',
            'margin-left': '0.6in',
            'encoding': 'UTF-8',
            'quiet': ''
        }
        pdfkit.from_string(html_content, output_path, options=options)
        print("[PDF] pdfkit: succès")
        return True, None
    except Exception as e:
        pdfkit_error = str(e)
        print(f"[PDF] pdfkit échoué: {pdfkit_error}")

    try:
        from xhtml2pdf import pisa
        with open(output_path, "wb") as pdf_file:
            pisa_status = pisa.CreatePDF(
                html_content.encode('utf-8') if isinstance(html_content, str) else html_content,
                dest=pdf_file,
                encoding='utf-8'
            )
            if not pisa_status.err:
                print("[PDF] xhtml2pdf: succès")
                return True, None
            xhtml2pdf_error = f"xhtml2pdf error code: {pisa_status.err}"
            print(f"[PDF] xhtml2pdf échoué: {xhtml2pdf_error}")
    except Exception as e:
        xhtml2pdf_error = str(e)
        print(f"[PDF] xhtml2pdf exception: {xhtml2pdf_error}")

    try:
        fallback_lines = _extract_text_lines(html_content)
        _write_basic_pdf(fallback_lines, output_path)
        print("[PDF] fallback texte: succès")
        return True, None
    except Exception as fallback_error:
        return False, f"weasyprint: {weasy_error}; pdfkit: {pdfkit_error}; xhtml2pdf: {xhtml2pdf_error}; Fallback: {fallback_error}"


def _preprocess_css_vars(html_content):
    """Remplace les variables CSS par leurs valeurs littérales (compatibilité xhtml2pdf/pdfkit)."""
    css_vars = {}
    for match in re.finditer(r'--([a-zA-Z0-9-]+)\s*:\s*([^;}\n]+)', html_content):
        css_vars[match.group(1).strip()] = match.group(2).strip()

    def replace_var(m):
        var_name = m.group(1).strip()
        default = (m.group(2) or '').strip()
        return css_vars.get(var_name, default or 'inherit')

    result = re.sub(r'var\(--([a-zA-Z0-9-]+)(?:\s*,\s*([^)]+))?\)', replace_var, html_content)
    # Supprimer les imports Google Fonts (non récupérables en mode PDF offline)
    result = re.sub(
        r"@import\s+url\(['\"]?https://fonts\.googleapis\.com[^'\")\n]*['\"]?\)\s*;?",
        '', result
    )
    return result


def _get_chrome_paths():
    """Retourne la liste des chemins Chrome/Edge possibles selon la plateforme/utilisateur."""
    paths = [
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    # Chemin utilisateur courant (LOCALAPPDATA) - fonctionne sur toutes les machines
    local_app = os.environ.get('LOCALAPPDATA', '')
    if local_app:
        paths.append(os.path.join(local_app, 'Google', 'Chrome', 'Application', 'chrome.exe'))
    # Microsoft Edge (Chromium) - intégré à Windows 10/11, toujours disponible
    paths += [
        r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
        r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    ]
    if local_app:
        paths.append(os.path.join(local_app, 'Microsoft', 'Edge', 'Application', 'msedge.exe'))
    # Linux / macOS
    paths += [
        '/usr/bin/google-chrome',
        '/usr/bin/google-chrome-stable',
        '/usr/bin/chromium-browser',
        '/usr/bin/chromium',
        '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome',
    ]
    return paths


def _find_chrome():
    for p in _get_chrome_paths():
        if p and os.path.isfile(p):
            return p
    return None


def _inject_a4_page(html_content):
    """Injecte @page A4 et supprime Google Fonts pour le rendu Chrome/PDF."""
    a4_style = (
        '<style>'
        '@page { size: A4; margin: 10mm 12mm; }'
        'body { -webkit-print-color-adjust: exact; print-color-adjust: exact; }'
        '</style>'
    )
    # Supprimer les imports Google Fonts (inutiles en headless offline)
    html = re.sub(
        r"@import\s+url\(['\"]?https://fonts\.googleapis\.com[^'\")\n]*['\"]?\)\s*;?",
        '', html_content
    )
    # Injecter juste avant </head> ou au début
    if '</head>' in html:
        html = html.replace('</head>', a4_style + '</head>', 1)
    else:
        html = a4_style + html
    return html


def _html_to_pdf_chrome(html_content, output_path):
    """Génère un PDF via Chrome headless - rendu fidèle au template HTML."""
    chrome = _find_chrome()
    if not chrome:
        return False, "Chrome introuvable"

    import tempfile
    prepared = _inject_a4_page(html_content)
    with tempfile.NamedTemporaryFile(mode='w', suffix='.html', encoding='utf-8',
                                     delete=False) as tmp:
        tmp.write(prepared)
        tmp_path = tmp.name

    abs_out = os.path.abspath(output_path)
    file_url = 'file:///' + tmp_path.replace(os.sep, '/')

    def _run(headless_flag):
        kwargs = dict(capture_output=True, text=True, timeout=30)
        if sys.platform == 'win32':
            kwargs['creationflags'] = subprocess.CREATE_NO_WINDOW
        return subprocess.run(
            [
                chrome,
                headless_flag,
                '--disable-gpu',
                '--no-sandbox',
                '--disable-dev-shm-usage',
                '--run-all-compositor-stages-before-draw',
                f'--print-to-pdf={abs_out}',
                '--print-to-pdf-no-header',
                file_url,
            ],
            **kwargs,
        )

    try:
        # Chrome 112+ utilise --headless=new ; anciennes versions utilisent --headless
        result = _run('--headless=new')
        if not (os.path.isfile(abs_out) and os.path.getsize(abs_out) > 1000):
            result = _run('--headless')
        if os.path.isfile(abs_out) and os.path.getsize(abs_out) > 1000:
            print("[PDF][EDL] Chrome headless: succes")
            return True, None
        return False, f"Chrome n'a pas produit de PDF (exit={result.returncode})"
    except Exception as e:
        return False, f"Chrome erreur: {e}"
    finally:
        try:
            os.unlink(tmp_path)
        except OSError:
            pass


def html_to_pdf_strict_weasy(html_content_rich, html_content_simple, output_path):
    """Génère le PDF EDL en essayant les moteurs du meilleur au moins bon.

    html_content_rich  : rendu du template HTML interactif (CSS complet)
    html_content_simple: rendu du template PDF simplifié (compatible xhtml2pdf)
    """
    # 1) WeasyPrint - rendu parfait si GTK disponible
    try:
        from weasyprint import HTML
        HTML(string=html_content_rich).write_pdf(output_path)
        print("[PDF][EDL] weasyprint: succes")
        return True, None
    except Exception as e:
        print(f"[PDF][EDL] weasyprint échoué: {e}")

    # 2) Chrome headless - rendu fidèle au template, sans dépendances natives
    ok, err = _html_to_pdf_chrome(html_content_rich, output_path)
    if ok:
        return True, None
    print(f"[PDF][EDL] Chrome échoué: {err}")

    # 3) pdfkit / wkhtmltopdf
    try:
        import pdfkit
        pdfkit.from_string(html_content_rich, output_path, options={
            'page-size': 'A4', 'encoding': 'UTF-8', 'quiet': '',
            'margin-top': '10mm', 'margin-bottom': '10mm',
            'margin-left': '10mm', 'margin-right': '10mm',
        })
        if os.path.isfile(output_path) and os.path.getsize(output_path) > 1000:
            print("[PDF][EDL] pdfkit: succes")
            return True, None
    except Exception as e:
        print(f"[PDF][EDL] pdfkit échoué: {e}")

    # 4) xhtml2pdf avec le template simplifié (fallback de dernier recours)
    try:
        from xhtml2pdf import pisa
        with open(output_path, "wb") as f:
            status = pisa.CreatePDF(
                html_content_simple.encode('utf-8')
                if isinstance(html_content_simple, str) else html_content_simple,
                dest=f, encoding='utf-8'
            )
        if not status.err:
            print("[PDF][EDL] xhtml2pdf: succes")
            return True, None
        return False, f"xhtml2pdf erreur: {status.err}"
    except Exception as e:
        return False, f"Tous les moteurs ont échoué. Dernière erreur: {e}"


def remplir_etat_des_lieux_modele(pdf_modele_path, pdf_sortie_path, donnees):
    try:
        import fitz
    except Exception as e:
        return False, f"PyMuPDF indisponible: {e}"

    def _find_anchor_rect(page, labels, occurrence=0):
        for label in labels:
            matches = page.search_for(label)
            if len(matches) > occurrence:
                return matches[occurrence]
        return None

    def _insert_near_anchor(page, labels, texte, x_offset=2, y_offset=-1, fontsize=10.5, occurrence=0):
        value = str(texte or "").strip()
        if not value:
            return False
        rect = _find_anchor_rect(page, labels, occurrence)
        if not rect:
            return False
        page.insert_text(
            (rect.x1 + x_offset, rect.y1 + y_offset),
            value,
            fontsize=fontsize,
            fontname="helv",
            color=(0, 0, 0)
        )
        return True

    def _insert_checkbox(page, labels, x_offset=-12, y_offset=-1, fontsize=12):
        rect = _find_anchor_rect(page, labels, 0)
        if not rect:
            return False
        page.insert_text(
            (rect.x0 + x_offset, rect.y1 + y_offset),
            "X",
            fontsize=fontsize,
            fontname="helv",
            color=(0, 0, 0)
        )
        return True

    try:
        doc = fitz.open(pdf_modele_path)

        for page_key, champs in donnees.get("page_coords", {}).items():
            if not page_key.startswith("page_"):
                continue

            try:
                page_index = int(page_key.split("_")[1]) - 1
            except Exception:
                continue

            if page_index < 0 or page_index >= len(doc):
                continue

            page = doc[page_index]
            for champ in champs:
                texte = str(champ.get("texte", "") or "").strip()
                if not texte:
                    continue
                page.insert_text(
                    (float(champ.get("x", 0)), float(champ.get("y", 0))),
                    texte,
                    fontsize=float(champ.get("fontsize", 11)),
                    fontname=champ.get("fontname", "helv"),
                    color=champ.get("color", (0, 0, 0))
                )

        page = doc[0]
        anchors = donnees.get("anchors", {})

        _insert_near_anchor(page, ["Adresse du logement :"], anchors.get("adresse_logement"), x_offset=1, y_offset=-2)
        _insert_near_anchor(page, ["Nom (ou denomination) :", "Nom (ou dénomination) :"], anchors.get("bailleur_nom"),
                            x_offset=1, y_offset=-2)
        _insert_near_anchor(page, ["Domicile (ou siege social) :", "Domicile (ou siège social) :"],
                            anchors.get("bailleur_adresse"), x_offset=1, y_offset=-2)
        _insert_near_anchor(page, ["Date d’entree :", "Date d’entrée :"], anchors.get("date_entree"), x_offset=1,
                            y_offset=-2)
        _insert_near_anchor(page, ["Sortie :"], anchors.get("date_sortie"), x_offset=1, y_offset=-2)
        _insert_near_anchor(page, ["Le locataire :"], anchors.get("locataire_nom"), x_offset=1, y_offset=-2)
        _insert_near_anchor(page, ["Observations ou reserves :", "Observations ou réserves :"],
                            anchors.get("observations"), x_offset=0, y_offset=12)

        if anchors.get("is_entree"):
            _insert_checkbox(page, ["ENTREE", "ENTRÉE", "Entree", "Entrée"])
        else:
            _insert_checkbox(page, ["SORTIE", "Sortie"])

        doc.save(pdf_sortie_path)
        doc.close()
        return True, None
    except Exception as e:
        return False, str(e)


def validate_password_strength(password):
    """
    Vérifie la robustesse du mot de passe selon les règles :
    - Au moins 8 caractères
    - Au moins 1 majuscule (A-Z)
    - Au moins 1 minuscule (a-z)
    - Au moins 1 chiffre (0-9)
    - Au moins 1 caractère spécial
    """
    if not password or len(password) < 8:
        return False, "Le mot de passe doit contenir au moins 8 caractères."
    if not re.search(r'[A-Z]', password):
        return False, "Le mot de passe doit contenir au moins une lettre majuscule (A-Z)."
    if not re.search(r'[a-z]', password):
        return False, "Le mot de passe doit contenir au moins une lettre minuscule (a-z)."
    if not re.search(r'[0-9]', password):
        return False, "Le mot de passe doit contenir au moins un chiffre (0-9)."
    if not re.search(r'[^A-Za-z0-9]', password):
        return False, "Le mot de passe doit contenir au moins un caractère spécial (ex: @, #, $, %, !, ?, *, &)."
    return True, ""


def _mask_email(email):
    """Masque partiellement l'email pour l'affichage public (ex: m***k@gmail.com)."""
    if not email or '@' not in email:
        return email
    try:
        user_part, domain = email.split('@', 1)
        if len(user_part) <= 2:
            masked_user = user_part[0] + '*'
        else:
            masked_user = user_part[0] + '***' + user_part[-1]
        return f"{masked_user}@{domain}"
    except Exception:
        return email


def send_system_email(destinataire, sujet, html_corps, text_corps=None):
    """
    Envoie un email système (code de vérification, réinitialisation de mot de passe)
    via les paramètres SMTP sécurisés configurés dans l'environnement (.env).
    """
    smtp_host = os.environ.get('SMTP_HOST', 'smtp-relay.brevo.com').strip()
    try:
        smtp_port = int(os.environ.get('SMTP_PORT', 587))
    except (ValueError, TypeError):
        smtp_port = 587

    smtp_user = os.environ.get('SMTP_USER', '').strip()
    smtp_pass = os.environ.get('SMTP_PASSWORD', '').strip()
    smtp_from = os.environ.get('SMTP_FROM', 'verification@mb-site.com').strip()
    smtp_from_name = os.environ.get('SMTP_FROM_NAME', 'BayBay').strip()

    smtp_login_id = smtp_user if smtp_user else smtp_from

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = sujet
        msg['From'] = f"{smtp_from_name} <{smtp_from}>" if smtp_from_name else smtp_from
        msg['To'] = destinataire

        if text_corps:
            msg.attach(MIMEText(text_corps, 'plain', 'utf-8'))
        msg.attach(MIMEText(html_corps, 'html', 'utf-8'))

        if smtp_port == 465:
            server = smtplib.SMTP_SSL(smtp_host, smtp_port, timeout=15)
        else:
            server = smtplib.SMTP(smtp_host, smtp_port, timeout=15)
            server.starttls()

        if smtp_pass:
            server.login(smtp_login_id, smtp_pass)

        server.send_message(msg)
        server.quit()
        return True, "Email envoyé avec succès"
    except Exception as e:
        error_msg = str(e)
        print(f"[SMTP System Email Error] Destinataire: {destinataire} - Erreur: {error_msg}")
        return False, error_msg


def _build_verification_email_html(code):
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<style>
body {{ margin:0; padding:0; background-color:#070b12; font-family:-apple-system,BlinkMacSystemFont,'SF Pro Display','Inter','Segoe UI',sans-serif; color:#f8fafc; }}
.wrapper {{ width:100%; background:radial-gradient(circle at 50% 0%, #1e293b 0%, #0f172a 50%, #070b12 100%); padding:40px 15px; }}
.card {{ max-width:520px; margin:0 auto; background:rgba(24,24,27,0.75); border:1px solid rgba(255,255,255,0.18); border-radius:24px; padding:36px 30px; text-align:center; box-shadow:0 25px 50px -12px rgba(0,0,0,0.6); }}
.badge {{ display:inline-block; padding:5px 14px; background:rgba(59,130,246,0.15); border:1px solid rgba(59,130,246,0.3); border-radius:999px; color:#93c5fd; font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:1px; margin-bottom:16px; }}
.title {{ font-size:22px; font-weight:800; color:#ffffff; margin-top:0; margin-bottom:10px; }}
.desc {{ font-size:14px; color:#94a3b8; line-height:1.6; margin-bottom:24px; }}
.code-box {{ background:rgba(59,130,246,0.08); border:2px dashed #3b82f6; border-radius:18px; padding:18px; font-size:36px; font-weight:900; letter-spacing:10px; color:#60a5fa; margin:20px 0; font-family:monospace; }}
.info {{ font-size:13px; color:#cbd5e1; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); border-radius:12px; padding:14px; margin-top:24px; text-align:left; line-height:1.5; }}
.footer {{ margin-top:30px; padding-top:20px; border-top:1px solid rgba(255,255,255,0.1); font-size:11px; color:#64748b; }}
</style>
</head>
<body>
<div class="wrapper">
    <div class="card">
        <div style="margin-bottom:20px; text-align:center;">
            <table align="center" border="0" cellpadding="0" cellspacing="0" style="margin:0 auto;">
                <tr>
                    <td style="vertical-align:middle; padding-right:10px;">
                        <img src="https://baybay.mb-site.com/static/images/door_logo.png" alt="BayBay Logo" width="38" height="38" style="width:38px; height:38px; display:block; border:0; outline:none;" />
                    </td>
                    <td style="vertical-align:middle;">
                        <span style="font-size:24px; font-weight:900; color:#ffffff; letter-spacing:-0.5px; line-height:1; display:block;">Bay<span style="color:#3b82f6;">Bay</span></span>
                    </td>
                </tr>
            </table>
        </div>
        <div class="badge">Vérification de sécurité</div>
        <h1 class="title">Votre code de confirmation</h1>
        <p class="desc">Merci pour votre inscription sur <strong>BayBay</strong>. Pour finaliser la création de votre compte, veuillez saisir le code à 6 chiffres suivant :</p>
        <div class="code-box">{code}</div>
        <p style="font-size:13px; color:#94a3b8; margin:0;">Ce code de sécurité est valable pendant <strong>15 minutes</strong>.</p>
        <div class="info">
            🔒 <strong>Sécurité de votre compte :</strong> Ne partagez jamais ce code. Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet email en toute sérénité.
        </div>
        <div class="footer">
            © 2026 BayBay - Gestion Locative Sécurisée • mb-site.com
        </div>
    </div>
</div>
</body>
</html>"""


def _build_reset_password_email_html(code):
    return f"""<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<style>
body {{ margin:0; padding:0; background-color:#070b12; font-family:-apple-system,BlinkMacSystemFont,'SF Pro Display','Inter','Segoe UI',sans-serif; color:#f8fafc; }}
.wrapper {{ width:100%; background:radial-gradient(circle at 50% 0%, #1e293b 0%, #0f172a 50%, #070b12 100%); padding:40px 15px; }}
.card {{ max-width:520px; margin:0 auto; background:rgba(24,24,27,0.75); border:1px solid rgba(255,255,255,0.18); border-radius:24px; padding:36px 30px; text-align:center; box-shadow:0 25px 50px -12px rgba(0,0,0,0.6); }}
.badge {{ display:inline-block; padding:5px 14px; background:rgba(239,68,68,0.15); border:1px solid rgba(239,68,68,0.3); border-radius:999px; color:#fca5a5; font-size:12px; font-weight:700; text-transform:uppercase; letter-spacing:1px; margin-bottom:16px; }}
.title {{ font-size:22px; font-weight:800; color:#ffffff; margin-top:0; margin-bottom:10px; }}
.desc {{ font-size:14px; color:#94a3b8; line-height:1.6; margin-bottom:24px; }}
.code-box {{ background:rgba(59,130,246,0.08); border:2px dashed #3b82f6; border-radius:18px; padding:18px; font-size:36px; font-weight:900; letter-spacing:10px; color:#60a5fa; margin:20px 0; font-family:monospace; }}
.info {{ font-size:13px; color:#cbd5e1; background:rgba(255,255,255,0.04); border:1px solid rgba(255,255,255,0.08); border-radius:12px; padding:14px; margin-top:24px; text-align:left; line-height:1.5; }}
.footer {{ margin-top:30px; padding-top:20px; border-top:1px solid rgba(255,255,255,0.1); font-size:11px; color:#64748b; }}
</style>
</head>
<body>
<div class="wrapper">
    <div class="card">
        <div style="margin-bottom:20px; text-align:center;">
            <table align="center" border="0" cellpadding="0" cellspacing="0" style="margin:0 auto;">
                <tr>
                    <td style="vertical-align:middle; padding-right:10px;">
                        <img src="https://baybay.mb-site.com/static/images/door_logo.png" alt="BayBay Logo" width="38" height="38" style="width:38px; height:38px; display:block; border:0; outline:none;" />
                    </td>
                    <td style="vertical-align:middle;">
                        <span style="font-size:24px; font-weight:900; color:#ffffff; letter-spacing:-0.5px; line-height:1; display:block;">Bay<span style="color:#3b82f6;">Bay</span></span>
                    </td>
                </tr>
            </table>
        </div>
        <div class="badge">Réinitialisation de mot de passe</div>
        <h1 class="title">Votre code de sécurité</h1>
        <p class="desc">Vous avez demandé la réinitialisation de votre mot de passe <strong>BayBay</strong>. Saisissez le code suivant sur la page de réinitialisation :</p>
        <div class="code-box">{code}</div>
        <p style="font-size:13px; color:#94a3b8; margin:0;">Ce code de sécurité expire dans <strong>15 minutes</strong>.</p>
        <div class="info">
            🔒 <strong>Important :</strong> Si vous n'êtes pas à l'origine de cette demande, vous pouvez ignorer cet email en toute sécurité. Votre mot de passe actuel reste inchangé.
        </div>
        <div class="footer">
            © 2026 BayBay - Gestion Locative Sécurisée • mb-site.com
        </div>
    </div>
</div>
</body>
</html>"""


def _sanitize_header_value(val):
    return str(val or '').replace('\r', '').replace('\n', '').strip()


def _is_safe_smtp_host(host):
    """Bloque les adresses internes/loopback/metadata pour prevenir le SSRF via SMTP."""
    import socket
    import ipaddress
    host_clean = (host or '').strip().lower()
    if not host_clean or host_clean in ('localhost', '127.0.0.1', '::1', '0.0.0.0'):
        return False
    try:
        infos = socket.getaddrinfo(host_clean, None)
    except Exception:
        return False
    for info in infos:
        ip_str = info[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
            if (ip_obj.is_private or ip_obj.is_loopback or ip_obj.is_link_local
                    or ip_obj.is_multicast or ip_obj.is_reserved or ip_obj.is_unspecified):
                return False
        except ValueError:
            return False
    return True


def envoyer_email(expediteur, mot_de_passe, destinataire, sujet, corps, piece_jointe=None, serveur='smtp.gmail.com',
                  port=587, use_tls=True):
    try:
        port_int = int(port)
        if port_int < 1 or port_int > 65535:
            return False, "Port SMTP invalide."
        if not _is_safe_smtp_host(serveur):
            return False, "Serveur SMTP non autorise ou inaccessible."

        msg = MIMEMultipart()
        msg['From'] = _sanitize_header_value(expediteur)
        msg['To'] = _sanitize_header_value(destinataire)
        msg['Subject'] = _sanitize_header_value(sujet)

        msg.attach(MIMEText(corps, 'html'))

        if piece_jointe:
            safe_name = secure_filename(os.path.basename(piece_jointe)) or 'document.pdf'
            with open(piece_jointe, 'rb') as f:
                part = MIMEApplication(f.read(), _subtype='pdf', Name=safe_name)
                part['Content-Disposition'] = f'attachment; filename="{safe_name}"'
                msg.attach(part)

        if port_int == 465:
            server = smtplib.SMTP_SSL(serveur, port_int, timeout=15)
        elif use_tls:
            server = smtplib.SMTP(serveur, port_int, timeout=15)
            server.starttls()
        else:
            server = smtplib.SMTP(serveur, port_int, timeout=15)

        plain_pass = decrypt_smtp_password(mot_de_passe)
        server.login(expediteur, plain_pass)
        server.send_message(msg)
        server.quit()
        return True, "Email envoyé avec succès"
    except smtplib.SMTPAuthenticationError:
        return False, "Echec d'authentification SMTP. Verifiez votre email et mot de passe d'application."
    except smtplib.SMTPConnectError:
        return False, "Impossible de se connecter au serveur SMTP."
    except smtplib.SMTPServerDisconnected:
        return False, "Connexion au serveur SMTP interrompue."
    except Exception as e:
        print(f"[SMTP Error] {e}")
        return False, "Erreur lors de l'envoi de l'email."


def _build_email_quittance(locataire, quittance, sci=None, modele_email='standard'):
    periode = f"{MOIS_FR[quittance.mois]} {quittance.annee}"
    nom_sci = sci.nom if sci else "Votre bailleur"
    prenom = locataire.prenom or locataire.nom

    if modele_email == 'court':
        sujet = "Quittance - {{periode}}"
        corps = f"""
        <html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\">
            <p>Bonjour {{locataire_prenom}},</p>
            <p>Veuillez trouver votre quittance de loyer (<strong>{{periode}}</strong>) en pièce jointe.</p>
            <p>Cordialement,<br><strong>{{sci_nom}}</strong></p>
        </body></html>
        """
        return sujet, corps

    sujet = "Quittance de loyer - {{periode}}"
    corps = f"""
    <html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\">
        <p>Bonjour {{locataire_prenom}} {{locataire_nom}},</p>
        <p>Veuillez trouver ci-joint votre quittance de loyer pour <strong>{{periode}}</strong>.</p>
        <p><strong>Montant payé :</strong> {{montant_paye}}</p>
        <p>Cordialement,<br><strong>{{sci_nom}}</strong></p>
    </body></html>
    """
    return sujet, corps


def _build_email_appel(locataire, appel, sci=None, modele_email='standard'):
    periode = f"{MOIS_FR[appel.mois]} {appel.annee}"
    nom_sci = sci.nom if sci else "Votre bailleur"
    prenom = locataire.prenom or locataire.nom
    total = format_currency(appel.total_avec_arrieres if (appel.arrieres and appel.arrieres > 0) else appel.total)
    echeance = format_date(appel.date_echeance) if appel.date_echeance else "Non définie"

    if modele_email == 'rappel':
        sujet = "Rappel - Appel de loyer {{periode}}"
        corps = f"""
        <html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\">
            <p>Bonjour {{locataire_prenom}},</p>
            <p>Rappel de votre appel de loyer pour <strong>{{periode}}</strong>.</p>
            <p><strong>Total à régler :</strong> {{total_avec_arrieres}}</p>
            <p><strong>Date d'échéance :</strong> {{date_echeance}}</p>
            <p>Le détail est joint en PDF.</p>
            <p>Cordialement,<br><strong>{{sci_nom}}</strong></p>
        </body></html>
        """
        return sujet, corps

    sujet = "Appel de loyer - {{periode}}"
    corps = f"""
    <html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\">
        <p>Bonjour {{locataire_prenom}} {{locataire_nom}},</p>
        <p>Veuillez trouver ci-joint votre appel de loyer pour <strong>{{periode}}</strong>.</p>
        <p><strong>Total à payer :</strong> {{total_avec_arrieres}}</p>
        <p><strong>Date d'échéance :</strong> {{date_echeance}}</p>
        <p>Cordialement,<br><strong>{{sci_nom}}</strong></p>
    </body></html>
    """
    return sujet, corps


def _normalize_modele_email(modele_email, default='standard'):
    modele = (modele_email or default)
    if not isinstance(modele, str):
        return default
    modele = modele.strip().lower()
    return modele if modele in ('standard', 'court', 'rappel') else default


def _safe_text(value, default=''):
    if value is None:
        return default
    if isinstance(value, Decimal):
        return format_currency(value)
    if isinstance(value, datetime):
        return format_datetime(value)
    if isinstance(value, date):
        return format_date(value)
    return str(value)


def _build_email_variable_context(locataire=None, appel=None, quittance=None, sci=None, config=None):
    appartement = locataire.appartement if locataire and locataire.appartement else None
    bien = appartement.bien if appartement and getattr(appartement, 'bien', None) else None

    if not sci and bien:
        sci = bien.sci if getattr(bien, 'sci', None) else None

    periode = ''
    mois = ''
    annee = ''
    total = Decimal('0.00')
    total_avec_arrieres = Decimal('0.00')
    arrieres = Decimal('0.00')
    date_echeance = None
    date_paiement = None
    date_emission = None
    montant_paye = Decimal('0.00')

    if appel:
        mois = appel.mois
        annee = appel.annee
        periode = f"{MOIS_FR.get(appel.mois, appel.mois)} {appel.annee}"
        total = Decimal(str(appel.total or 0))
        total_avec_arrieres = Decimal(str(appel.total_avec_arrieres or 0))
        arrieres = Decimal(str(appel.arrieres or 0))
        date_echeance = appel.date_echeance
        date_emission = appel.date_emission

    if quittance:
        mois = quittance.mois
        annee = quittance.annee
        periode = f"{MOIS_FR.get(quittance.mois, quittance.mois)} {quittance.annee}"
        total = Decimal(str(quittance.total or 0))
        montant_paye = Decimal(str(quittance.montant_paye or 0))
        date_paiement = quittance.date_paiement
        date_emission = quittance.date_emission

    return {
        'locataire_prenom': getattr(locataire, 'prenom', '') or '',
        'locataire_nom': getattr(locataire, 'nom', '') or '',
        'locataire_nom_complet': getattr(locataire, 'nom_complet', '') or '',
        'locataire_email': getattr(locataire, 'email', '') or '',
        'locataire_telephone': getattr(locataire, 'telephone', '') or '',
        'locataire_adresse_precedente': getattr(locataire, 'adresse_precedente', '') or '',
        'locataire_total_mensuel': _safe_text(getattr(locataire, 'total_mensuel', None)),
        'locataire_loyer_actuel': _safe_text(getattr(locataire, 'loyer_actuel', None)),
        'locataire_charges_actuelles': _safe_text(getattr(locataire, 'charges_actuelles', None)),
        'locataire_date_debut_bail': _safe_text(getattr(locataire, 'date_debut_bail', None)),
        'locataire_date_fin_bail': _safe_text(getattr(locataire, 'date_fin_bail', None)),
        'appartement_numero_porte': getattr(appartement, 'numero_porte', '') or '',
        'appartement_type': getattr(appartement, 'type_appartement', '') or '',
        'appartement_surface': _safe_text(getattr(appartement, 'surface', None)),
        'appartement_loyer_mensuel': _safe_text(getattr(appartement, 'loyer_mensuel', None)),
        'appartement_charges': _safe_text(getattr(appartement, 'charges', None)),
        'appartement_etage': getattr(appartement, 'etage', '') or '',
        'bien_adresse': getattr(bien, 'adresse', '') or '',
        'bien_code_postal': getattr(bien, 'code_postal', '') or '',
        'bien_ville': getattr(bien, 'ville', '') or '',
        'bien_type_bien': getattr(bien, 'type_bien', '') or '',
        'sci_nom': getattr(sci, 'nom', '') or '',
        'sci_adresse': getattr(sci, 'adresse', '') or '',
        'sci_code_postal': getattr(sci, 'code_postal', '') or '',
        'sci_ville': getattr(sci, 'ville', '') or '',
        'sci_email': getattr(sci, 'email', '') or '',
        'periode': periode,
        'mois': mois,
        'annee': annee,
        'total': _safe_text(total),
        'total_avec_arrieres': _safe_text(total_avec_arrieres),
        'arrieres': _safe_text(arrieres),
        'date_echeance': _safe_text(date_echeance),
        'date_paiement': _safe_text(date_paiement),
        'date_emission': _safe_text(date_emission),
        'montant_paye': _safe_text(montant_paye),
        'email_expediteur': getattr(config, 'email_expediteur', '') if config else '',
    }


def _render_email_template(template_text, context):
    if not template_text:
        return ''

    pattern = re.compile(r'\{\{\s*([a-zA-Z0-9_]+)\s*\}\}')

    def replace(match):
        key = match.group(1)
        return html.escape(str(context.get(key, '')))

    return pattern.sub(replace, template_text)


def _build_email_test(modele_email='standard'):
    modele_email = _normalize_modele_email(modele_email)

    if modele_email == 'court':
        sujet = "Test email - version courte"
        corps = "<html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\"><p>Bonjour,</p><p>Test de configuration email en mode court pour <strong>{{email_expediteur}}</strong>.</p><p>Cordialement.</p></body></html>"
    elif modele_email == 'rappel':
        sujet = "Test email - rappel"
        corps = "<html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\"><p>Bonjour,</p><p>Test de configuration email en mode rappel depuis <strong>{{email_expediteur}}</strong>.</p><p>Ce message vérifie simplement l'envoi SMTP.</p><p>Cordialement.</p></body></html>"
    else:
        sujet = "Test de configuration email - BayBay"
        corps = "<html><body style=\"font-family:Arial,sans-serif;line-height:1.6;color:#111827;\"><p>Bonjour,</p><p>Test réussi !</p><p>Votre configuration email fonctionne correctement pour <strong>{{email_expediteur}}</strong>.</p></body></html>"

    return sujet, corps


def _render_email_preview_payload(sujet, corps, context):
    return {
        'success': True,
        'subject': _render_email_template(sujet, context),
        'body': _render_email_template(corps, context)
    }


def _as_bool(value, default=True):
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in ('1', 'true', 'yes', 'on')
    return bool(value)


def _compute_next_month_schedule(current_date_envoi, current_mois, current_annee):
    next_mois = current_mois + 1
    next_annee = current_annee
    if next_mois > 12:
        next_mois = 1
        next_annee += 1

    target_day = current_date_envoi.day if current_date_envoi else 1
    last_day = calendar.monthrange(next_annee, next_mois)[1]
    safe_day = min(target_day, last_day)

    next_date_envoi = datetime(
        next_annee,
        next_mois,
        safe_day,
        current_date_envoi.hour if current_date_envoi else 9,
        current_date_envoi.minute if current_date_envoi else 0,
        current_date_envoi.second if current_date_envoi else 0,
    )
    return next_mois, next_annee, next_date_envoi


def _quittance_signature_path(quittance_id):
    signatures_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'quittances', 'signatures')
    os.makedirs(signatures_dir, exist_ok=True)
    return os.path.join(signatures_dir, f'quittance_signature_{quittance_id}.png')


def _save_quittance_signature_data(quittance_id, signature_data_url):
    if not signature_data_url:
        return False, None

    if not isinstance(signature_data_url, str) or not signature_data_url.startswith('data:image/png;base64,'):
        return False, 'Format de signature invalide (PNG base64 attendu).'

    encoded = signature_data_url.split(',', 1)[1]
    try:
        image_bytes = base64.b64decode(encoded)
    except Exception:
        return False, 'Signature non décodable.'

    path = _quittance_signature_path(quittance_id)
    with open(path, 'wb') as output:
        output.write(image_bytes)
    return True, None


def _load_quittance_signature_data(quittance_id):
    path = _quittance_signature_path(quittance_id)
    if not os.path.exists(path):
        return None, None

    with open(path, 'rb') as image_file:
        image_bytes = image_file.read()

    encoded = base64.b64encode(image_bytes).decode('ascii')
    return f'data:image/png;base64,{encoded}', hashlib.sha256(image_bytes).hexdigest()


def _get_smtp_cipher():
    """Génère un moteur Fernet à partir de SECRET_KEY pour le chiffrement des mots de passe SMTP."""
    from cryptography.fernet import Fernet
    raw_key = app.config['SECRET_KEY']
    derived_key = base64.urlsafe_b64encode(hashlib.sha256(raw_key.encode('utf-8')).digest())
    return Fernet(derived_key)


def encrypt_smtp_password(plain_password):
    """Chiffre le mot de passe SMTP avec Fernet (AES-128-CBC + HMAC)."""
    if not plain_password:
        return ''
    cipher = _get_smtp_cipher()
    encrypted_bytes = cipher.encrypt(plain_password.strip().encode('utf-8'))
    return f"enc:{encrypted_bytes.decode('ascii')}"


def decrypt_smtp_password(stored_password):
    """Déchiffre le mot de passe SMTP chiffré, ou retourne le mot de passe s'il était en clair."""
    if not stored_password:
        return ''
    if not stored_password.startswith('enc:'):
        return stored_password
    try:
        cipher = _get_smtp_cipher()
        raw_encrypted = stored_password[4:].encode('ascii')
        return cipher.decrypt(raw_encrypted).decode('utf-8')
    except Exception as e:
        print(f"[SMTP Decryption Error] {e}")
        return stored_password


def validate_and_scan_pdf(file_storage, max_size_mb=10):
    """
    Valide strictement un fichier téléversé :
    1. Vérification de la taille maximale (par défaut 10 Mo)
    2. Vérification des Magic Bytes réels (%PDF-)
    3. Parsing et intégrité de structure PDF
    4. Analyse antivirus (ClamAV daemon ou scanner heuristique anti-malware/JS malveillant)
    Retourne (is_valid: bool, error_message: str or None, file_bytes: bytes or None)
    """
    if not file_storage or not file_storage.filename:
        return False, "Aucun fichier fourni.", None

    filename = file_storage.filename.lower()
    if not filename.endswith('.pdf'):
        return False, "Format non supporté. Seuls les fichiers PDF (.pdf) sont autorisés.", None

    # 1. Lecture en mémoire et contrôle de la taille maximale (10 Mo)
    max_bytes = max_size_mb * 1024 * 1024
    content = file_storage.read()
    file_storage.seek(0)

    if len(content) == 0:
        return False, "Le fichier téléversé est vide.", None

    if len(content) > max_bytes:
        return False, f"Fichier trop volumineux ({len(content) / (1024*1024):.1f} Mo). La taille maximale autorisée est de {max_size_mb} Mo.", None

    # 2. Vérification stricte des Magic Bytes binaires
    if not content.startswith(b'%PDF-'):
        return False, "Fichier invalide. L'en-tête binaire ne correspond pas à un document PDF authentique.", None

    # 3. Vérification de l'intégrité de la structure PDF
    try:
        import pypdf
        reader = pypdf.PdfReader(io.BytesIO(content))
        if len(reader.pages) == 0:
            return False, "Document PDF corrompu ou ne contenant aucune page.", None
    except Exception:
        try:
            import fitz
            doc = fitz.open(stream=content, filetype="pdf")
            if doc.page_count == 0:
                return False, "Document PDF invalide ou illisible.", None
            doc.close()
        except Exception as parse_err:
            return False, f"Structure de fichier PDF non conforme ou corrompue : {parse_err}", None

    # 4. Analyse Antivirus en temps réel (ClamAV daemon via socket Unix ou scanner heuristique)
    scan_ok, scan_err = _scan_file_antivirus(content)
    if not scan_ok:
        return False, f"Alerte de sécurité antivirus : {scan_err}", None

    return True, None, content


def _scan_file_antivirus(file_bytes):
    """
    Scanne les octets du fichier avec ClamAV (socket / clamd) s'il est actif,
    ou applique une analyse heuristique stricte des signatures et exploits PDF.
    """
    # 1. Tentative d'analyse avec ClamAV Daemon via socket Unix standard
    clamd_socket = '/var/run/clamav/clamd.ctl'
    if os.path.exists(clamd_socket):
        try:
            import socket
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as sock:
                sock.settimeout(5)
                sock.connect(clamd_socket)
                sock.sendall(b'zINSTREAM\0')
                chunk_size = 65536
                for offset in range(0, len(file_bytes), chunk_size):
                    chunk = file_bytes[offset:offset + chunk_size]
                    sock.sendall(len(chunk).to_bytes(4, byteorder='big') + chunk)
                sock.sendall(b'\0\0\0\0')  # Fin du stream
                response = sock.recv(1024).decode('utf-8', errors='ignore')
            if 'FOUND' in response:
                virus_name = response.replace('stream:', '').replace('FOUND', '').strip()
                return False, f"Menace détectée par l'antivirus ClamAV ({virus_name}). Téléversement bloqué."
        except Exception as clam_err:
            print(f"[ClamAV Socket Warning] {clam_err}")

    # 2. Analyse heuristique approfondie anti-malware sur le flux binaire PDF
    malicious_patterns = [
        (b'/JavaScript', 'Script JavaScript actif non autorisé dans le document PDF.'),
        (b'/JS', 'Script exécutable interne non autorisé dans le document PDF.'),
        (b'/Launch', 'Action de lancement système non autorisée dans le document PDF.'),
        (b'/EmbeddedFile', 'Fichier exécutable encapsulé suspect dans le document PDF.'),
        (b'This program cannot be run in DOS mode', 'Binaire exécutable Windows (PE/EXE) camouflé détecté.'),
        (b'MZ\x90\x00', 'En-tête exécutable MZ camouflé détecté.'),
        (b'eval(base64_decode', 'Script PHP obfusqué malveillant détecté.'),
        (b'<script', 'Balise script malveillante détectée dans le flux.'),
    ]

    for pattern, desc in malicious_patterns:
        if pattern in file_bytes:
            return False, f"Signature de sécurité malveillante détectée : {desc}"

    return True, None


def _save_decorative_signature_data(config_email, signature_data_url):
    if not signature_data_url:
        return False, None

    if not isinstance(signature_data_url, str) or not signature_data_url.startswith('data:image/png;base64,'):
        return False, 'Format de signature décorative invalide (PNG base64 attendu).'

    encoded = signature_data_url.split(',', 1)[1].strip()
    if len(encoded) > 700_000:
        return False, 'Signature décorative trop volumineuse (500 Ko max).'
    try:
        raw_png = base64.b64decode(encoded, validate=True)
    except Exception:
        return False, 'Signature décorative non décodable.'

    if not raw_png.startswith(b'\x89PNG\r\n\x1a\n'):
        return False, 'Signature décorative invalide (en-tête PNG requis).'

    if not config_email:
        return False, 'Configuration email introuvable.'

    clean_b64 = base64.b64encode(raw_png).decode('ascii')
    config_email.signature_data = f'data:image/png;base64,{clean_b64}'
    return True, None


def _load_decorative_signature_data(config_email=None):
    if not config_email:
        return None
    return config_email.signature_data or None


def _clear_decorative_signature_data(config_email):
    if config_email:
        config_email.signature_data = None


def _quittance_integrity_payload(quittance, signature_hash=''):
    date_paiement = quittance.date_paiement.strftime('%Y-%m-%d') if quittance.date_paiement else ''
    date_emission = quittance.date_emission.strftime('%Y-%m-%d') if quittance.date_emission else ''
    public_ref = (quittance.public_ref or '').strip()
    canonical = '|'.join([
        str(quittance.id),
        public_ref,
        str(quittance.locataire_id),
        str(quittance.mois),
        str(quittance.annee),
        str(quittance.loyer_hc),
        str(quittance.charges),
        str(quittance.montant_paye),
        date_paiement,
        date_emission,
        signature_hash or ''
    ])
    digest = hashlib.sha256(canonical.encode('utf-8')).hexdigest()
    verification_id = f'{public_ref or "Q-UNKNOWN"}-{digest[:8].upper()}'
    return verification_id, digest


def _build_qr_data_url(text):
    if not text:
        return None
    try:
        import qrcode
    except Exception:
        return None

    qr = qrcode.QRCode(version=1, box_size=5, border=2)
    qr.add_data(text)
    qr.make(fit=True)
    image = qr.make_image(fill_color='black', back_color='white')
    buffer = io.BytesIO()
    image.save(buffer, format='PNG')
    encoded = base64.b64encode(buffer.getvalue()).decode('ascii')
    return f'data:image/png;base64,{encoded}'


def _build_quittance_pdf_context(quittance):
    locataire = quittance.locataire
    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    bailleur = _get_bailleur_info(bien)
    # Pour la config email, chercher via sci ou direct_owner
    if sci:
        config_email = ConfigEmail.query.filter_by(user_id=sci.user_id).first()
    elif bien and bien.user_id:
        config_email = ConfigEmail.query.filter_by(user_id=bien.user_id).first()
    else:
        config_email = None
    signature_data_url, signature_hash = _load_quittance_signature_data(quittance.id)
    decorative_signature_data_url = _load_decorative_signature_data(config_email)
    displayed_signature_data_url = signature_data_url or decorative_signature_data_url
    verification_id, integrity_hash = _quittance_integrity_payload(quittance, signature_hash=signature_hash or '')

    if has_request_context():
        verification_url = f"{request.url_root.rstrip('/')}/quittance/verification/{quittance.public_ref}"
    else:
        verification_url = f"/quittance/verification/{quittance.public_ref}"

    qr_data_url = _build_qr_data_url(verification_url)

    return {
        'quittance': quittance,
        'locataire': locataire,
        'appartement': appartement,
        'bien': bien,
        'sci': sci,
        'bailleur_nom': bailleur['nom'],
        'bailleur_adresse': bailleur['adresse'],
        'bailleur_code_postal': bailleur['code_postal'],
        'bailleur_ville': bailleur['ville'],
        'bailleur_siret': bailleur['siret'],
        'mois_fr': MOIS_FR,
        'signature_data_url': displayed_signature_data_url,
        'has_approval_signature': bool(signature_data_url),
        'document_reference': quittance.public_ref,
        'verification_id': verification_id,
        'integrity_hash': integrity_hash,
        'verification_url': verification_url,
        'verification_generated_at': datetime.now().strftime('%d/%m/%Y %H:%M'),
        'qr_data_url': qr_data_url,
    }


def _generate_quittance_pdf_file(quittance, force_regenerate=False):
    locataire = quittance.locataire
    html_content = render_template('pdf/quittance.html', **_build_quittance_pdf_context(quittance))

    periode = f"{quittance.annee}_{quittance.mois:02d}"
    raw_name = f"quittance_{quittance.id}_{locataire.nom}_{locataire.prenom}_{periode}.pdf"
    pdf_filename = secure_filename(raw_name)
    pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'quittances', pdf_filename)
    os.makedirs(os.path.dirname(pdf_path), exist_ok=True)

    if os.path.exists(pdf_path) and not force_regenerate:
        return pdf_path, None

    ok, error = html_to_pdf(html_content, pdf_path)
    if not ok:
        return None, error

    _postprocess_pdf_rounded_borders(pdf_path)
    return pdf_path, None


def _generate_appel_pdf_file(appel, force_regenerate=False):
    locataire = appel.locataire
    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    bailleur = _get_bailleur_info(bien)

    html_content = render_template(
        'pdf/appel_loyer.html',
        appel=appel,
        locataire=locataire,
        appartement=appartement,
        bien=bien,
        sci=sci,
        bailleur_nom=bailleur['nom'],
        bailleur_adresse=bailleur['adresse'],
        bailleur_code_postal=bailleur['code_postal'],
        bailleur_ville=bailleur['ville'],
        bailleur_siret=bailleur['siret'],
        mois_fr=MOIS_FR
    )

    periode = f"{appel.annee}_{appel.mois:02d}"
    raw_name = f"appel_loyer_{appel.id}_{locataire.nom}_{locataire.prenom}_{periode}.pdf"
    pdf_filename = secure_filename(raw_name)
    pdf_path = os.path.join(app.config['UPLOAD_FOLDER'], 'appels_loyer', pdf_filename)
    os.makedirs(os.path.dirname(pdf_path), exist_ok=True)

    if os.path.exists(pdf_path) and not force_regenerate:
        return pdf_path, None

    ok, error = html_to_pdf(html_content, pdf_path)
    if not ok:
        return None, error

    return pdf_path, None


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        password = (request.form.get('password') or '').strip()
        confirm_password = (request.form.get('confirm_password') or '').strip()

        if not email or '@' not in email or '.' not in email or not _is_valid_email(email):
            flash('Veuillez entrer une adresse email valide avec un @ et un point (ex: nom@domaine.com)', 'error')
            return render_template('register.html')

        if not request.form.get('accept_cgu_rgpd'):
            flash("Veuillez accepter les Conditions Générales d'Utilisation (CGU) et la Politique de Confidentialité pour continuer.", 'error')
            return render_template('register.html')

        if password != confirm_password:
            flash('Les deux mots de passe saisis ne sont pas identiques.', 'error')
            return render_template('register.html')

        is_valid_pw, pw_error = validate_password_strength(password)
        if not is_valid_pw:
            flash(pw_error, 'error')
            return render_template('register.html')

        if User.query.filter((func.lower(User.email) == email) | (func.lower(User.pseudo) == email)).first():
            flash('Cette adresse email est déjà associée à un compte BayBay. Veuillez vous connecter.', 'error')
            return redirect(url_for('login'))

        # Nettoyage : supprimer les codes expirés et les anciens codes pour cet email
        EmailVerification.query.filter(EmailVerification.expires_at < datetime.utcnow()).delete()
        EmailVerification.query.filter_by(email=email, purpose='register').delete()
        db.session.commit()

        # Génération du code à 6 chiffres
        code = f"{secrets.randbelow(900000) + 100000}"
        token = secrets.token_urlsafe(32)
        hashed_pw = bcrypt.generate_password_hash(password).decode('utf-8')
        expires_at = datetime.utcnow() + timedelta(minutes=15)

        verification = EmailVerification(
            email=email,
            code=code,
            token=token,
            password_hash=hashed_pw,
            purpose='register',
            created_at=datetime.utcnow(),
            expires_at=expires_at,
            attempts=0
        )
        db.session.add(verification)
        db.session.commit()

        # Envoi du code à 6 chiffres par email
        email_sent, email_err = send_system_email(
            email,
            "Votre code de confirmation - BayBay",
            _build_verification_email_html(code),
            f"Votre code de confirmation BayBay est : {code} (valable 15 minutes)."
        )

        session['pending_verification_token'] = token
        session['pending_verification_email'] = email
        if not email_sent:
            flash(f"Code généré avec succès. Note d'envoi : {email_err}", 'error')
        else:
            flash(f"Un code de validation à 6 chiffres a été envoyé à {email}.", 'success')

        return redirect(url_for('verify_email', token=token))

    return render_template('register.html')


@app.route('/verify-email', methods=['GET', 'POST'])
def verify_email():
    token = request.args.get('token') or request.form.get('token') or session.get('pending_verification_token')
    email = request.args.get('email') or request.form.get('email') or session.get('pending_verification_email')

    verification = None
    if token:
        verification = EmailVerification.query.filter_by(token=token, purpose='register').first()
    if not verification and email:
        verification = EmailVerification.query.filter_by(email=email, purpose='register').order_by(EmailVerification.id.desc()).first()

    if not verification:
        flash("Aucune demande d'inscription en cours ou code expiré. Veuillez vous inscrire.", 'error')
        return redirect(url_for('register'))

    now = datetime.utcnow()
    if now > verification.expires_at:
        db.session.delete(verification)
        db.session.commit()
        flash("Ce code de validation a expiré (délai de 15 minutes dépassé). Veuillez vous réinscrire.", 'error')
        return redirect(url_for('register'))

    elapsed = int((now - verification.created_at).total_seconds()) if verification.created_at else 60
    cooldown = max(0, 60 - elapsed)

    if request.method == 'POST':
        code = (request.form.get('code') or '').strip().replace(' ', '')

        if not code:
            flash("Veuillez saisir le code à 6 chiffres reçu par email.", 'error')
            return render_template('verify_email.html', token=verification.token, email_preview=_mask_email(verification.email), cooldown=cooldown)

        if verification.attempts >= 5:
            db.session.delete(verification)
            db.session.commit()
            flash("Trop de tentatives infructueuses. Veuillez recommencer votre inscription.", 'error')
            return redirect(url_for('register'))

        if verification.code != code:
            verification.attempts += 1
            db.session.commit()
            restantes = max(0, 5 - verification.attempts)
            flash(f"Code de vérification incorrect ({restantes} tentative(s) restante(s)). Vérifiez vos emails et réessayez.", 'error')
            return render_template('verify_email.html', token=verification.token, email_preview=_mask_email(verification.email), cooldown=cooldown)

        # Code valide : Vérifier si l'utilisateur existe déjà
        existing_user = User.query.filter((func.lower(User.email) == verification.email.lower()) | (func.lower(User.pseudo) == verification.email.lower())).first()
        if existing_user:
            db.session.delete(verification)
            db.session.commit()
            session.pop('pending_verification_token', None)
            session.pop('pending_verification_email', None)
            login_user(existing_user, remember=True, duration=timedelta(days=30))
            flash("Votre compte est validé ! Bienvenue sur BayBay.", 'success')
            return redirect(url_for('dashboard'))

        # Création du nouvel utilisateur
        new_user = User(
            pseudo=verification.email,
            email=verification.email,
            password=verification.password_hash
        )
        db.session.add(new_user)
        # Suppression du code temporaire de la base de données
        db.session.delete(verification)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            existing_user = User.query.filter_by(email=verification.email).first()
            if existing_user:
                login_user(existing_user, remember=True, duration=timedelta(days=30))
                flash("Votre compte est activé ! Bienvenue sur BayBay.", 'success')
                return redirect(url_for('dashboard'))
            flash("Erreur lors de la création du compte.", 'error')
            return redirect(url_for('login'))

        session.pop('pending_verification_token', None)
        session.pop('pending_verification_email', None)
        login_user(new_user, remember=True, duration=timedelta(days=30))
        flash("Votre adresse email a été vérifiée avec succès ! Bienvenue sur BayBay.", 'success')
        return redirect(url_for('dashboard'))

    return render_template('verify_email.html', token=verification.token, email_preview=_mask_email(verification.email), cooldown=cooldown)


@app.route('/resend-verification-code', methods=['POST'])
def resend_verification_code():
    token = request.form.get('token') or session.get('pending_verification_token')
    email = session.get('pending_verification_email')

    verification = None
    if token:
        verification = EmailVerification.query.filter_by(token=token, purpose='register').first()
    if not verification and email:
        verification = EmailVerification.query.filter_by(email=email, purpose='register').order_by(EmailVerification.id.desc()).first()

    if not verification:
        flash("Demande de vérification introuvable. Veuillez vous réinscrire.", 'error')
        return redirect(url_for('register'))

    now = datetime.utcnow()
    if verification.created_at and (now - verification.created_at).total_seconds() < 60:
        remaining = int(60 - (now - verification.created_at).total_seconds())
        flash(f"Veuillez patienter encore {remaining} seconde(s) avant de demander un nouveau code.", 'error')
        return redirect(url_for('verify_email', token=verification.token))

    # Générer un nouveau code
    new_code = f"{secrets.randbelow(900000) + 100000}"
    verification.code = new_code
    verification.created_at = datetime.utcnow()
    verification.expires_at = datetime.utcnow() + timedelta(minutes=15)
    verification.attempts = 0
    db.session.commit()

    sent, err = send_system_email(
        verification.email,
        "Votre nouveau code de confirmation - BayBay",
        _build_verification_email_html(new_code),
        f"Votre nouveau code BayBay est : {new_code}"
    )

    if sent:
        flash(f"Un nouveau code a été envoyé à {verification.email}.", 'success')
    else:
        flash(f"Code renouvelé. Diagnostic d'envoi : {err}", 'error')

    return redirect(url_for('verify_email', token=verification.token))


@app.route('/forgot-password', methods=['GET', 'POST'])
def forgot_password():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()

        if not email or '@' not in email or '.' not in email or not _is_valid_email(email):
            flash('Veuillez entrer une adresse email valide.', 'error')
            return render_template('forgot_password.html')

        user = User.query.filter((func.lower(User.email) == email) | (func.lower(User.pseudo) == email)).first()
        if not user:
            flash(f"Aucun compte BayBay n'est associé à l'adresse '{email}'.", 'error')
            return render_template('forgot_password.html')

        # Supprimer les codes expirés et anciens codes pour cet email
        EmailVerification.query.filter(EmailVerification.expires_at < datetime.utcnow()).delete()
        EmailVerification.query.filter_by(email=user.email, purpose='reset_password').delete()
        db.session.commit()

        code = f"{secrets.randbelow(900000) + 100000}"
        token = secrets.token_urlsafe(32)
        now = datetime.utcnow()
        expires_at = now + timedelta(minutes=15)

        reset_entry = EmailVerification(
            email=user.email,
            code=code,
            token=token,
            purpose='reset_password',
            created_at=now,
            expires_at=expires_at,
            attempts=0
        )
        db.session.add(reset_entry)
        db.session.commit()

        # Envoi de l'email contenant UNIQUEMENT le code à 6 chiffres (aucun lien)
        sent, err = send_system_email(
            user.email,
            "Votre code de réinitialisation - BayBay",
            _build_reset_password_email_html(code),
            f"Votre code de sécurité BayBay est : {code} (valable 15 minutes)."
        )

        session['reset_email'] = user.email
        session.modified = True
        if not sent:
            flash(f"Erreur lors de l'envoi de l'email : {err}", 'error')
            return render_template('forgot_password.html')

        flash(f"Code envoyé à {user.email}. Saisissez-le ci-dessous avec votre nouveau mot de passe.", 'success')
        return redirect(url_for('reset_password', email=user.email))

    return render_template('forgot_password.html')


@app.route('/verify-reset-code', methods=['GET', 'POST'])
def verify_reset_code():
    email = request.args.get('email') or request.form.get('email') or session.get('reset_email')
    return redirect(url_for('reset_password', email=email) if email else url_for('forgot_password'))


@app.route('/reset-password', methods=['GET', 'POST'])
def reset_password():
    email = (request.args.get('email') or request.form.get('email') or session.get('reset_email') or '').strip().lower()

    record = EmailVerification.query.filter_by(
        email=email,
        purpose='reset_password'
    ).order_by(EmailVerification.id.desc()).first() if email else None

    cooldown = 0
    if record and record.created_at:
        elapsed = int((datetime.utcnow() - record.created_at).total_seconds())
        cooldown = max(0, 60 - elapsed)

    if request.method == 'POST':
        code = (request.form.get('code') or '').strip().replace(' ', '')
        password = (request.form.get('password') or '').strip()
        confirm_password = (request.form.get('confirm_password') or '').strip()

        if not email or not code:
            flash("Veuillez saisir votre adresse email et le code reçu.", 'error')
            return render_template('reset_password.html', email=email, code=code, cooldown=cooldown)

        if password != confirm_password:
            flash("Les deux mots de passe saisis ne sont pas identiques.", 'error')
            return render_template('reset_password.html', email=email, code=code, cooldown=cooldown)

        is_valid_pw, pw_error = validate_password_strength(password)
        if not is_valid_pw:
            flash(pw_error, 'error')
            return render_template('reset_password.html', email=email, code=code, cooldown=cooldown)

        if not record or datetime.utcnow() > record.expires_at:
            if record:
                db.session.delete(record)
                db.session.commit()
            flash("Ce code de réinitialisation a expiré ou est introuvable. Veuillez faire une nouvelle demande.", 'error')
            return redirect(url_for('forgot_password'))

        if record.attempts >= 5:
            db.session.delete(record)
            db.session.commit()
            flash("Trop de tentatives infructueuses. Veuillez refaire une demande de réinitialisation.", 'error')
            return redirect(url_for('forgot_password'))

        if record.code != code:
            record.attempts += 1
            db.session.commit()
            restantes = max(0, 5 - record.attempts)
            flash(f"Code de sécurité incorrect ({restantes} tentative(s) restante(s)).", 'error')
            return render_template('reset_password.html', email=email, code=code, cooldown=cooldown)

        # Code valide : mise à jour du mot de passe
        user = User.query.filter((func.lower(User.email) == email) | (func.lower(User.pseudo) == email)).first()
        if not user:
            flash("Compte utilisateur introuvable.", 'error')
            return redirect(url_for('login'))

        user.password = bcrypt.generate_password_hash(password).decode('utf-8')
        # Suppression définitive du code temporaire utilisé
        db.session.delete(record)
        db.session.commit()
        session.pop('reset_email', None)

        flash("Votre mot de passe a été modifié avec succès ! Vous pouvez maintenant vous connecter.", 'success')
        return redirect(url_for('login'))

    return render_template('reset_password.html', email=email, cooldown=cooldown)


def _verify_turnstile(response_token, remote_ip=None):
    secret_key = os.environ.get('TURNSTILE_SECRET_KEY', '').strip()
    if not secret_key or not response_token:
        return False
    try:
        import urllib.request
        import urllib.parse
        payload = urllib.parse.urlencode({
            'secret': secret_key,
            'response': response_token,
            'remoteip': remote_ip or ''
        }).encode('utf-8')
        req = urllib.request.Request(
            'https://challenges.cloudflare.com/turnstile/v0/siteverify',
            data=payload,
            headers={'Content-Type': 'application/x-www-form-urlencoded'}
        )
        with urllib.request.urlopen(req, timeout=6) as resp:
            data = json.loads(resp.read().decode('utf-8'))
            return bool(data.get('success'))
    except Exception as e:
        print(f"[Turnstile Verification Error] {e}")
        return False


# Dictionnaire en mémoire pour le rate-limiting des tentatives de connexion (IP + Email)
_login_attempts = {}

def _check_login_rate_limit(key, max_attempts=5, lock_minutes=15):
    """Vérifie si une IP/Email a dépassé la limite de tentatives de connexion."""
    now = datetime.utcnow()
    record = _login_attempts.get(key)
    if not record:
        return True, 0, 0
    
    count, lock_until = record
    if lock_until and now < lock_until:
        remaining_seconds = int((lock_until - now).total_seconds())
        remaining_minutes = max(1, (remaining_seconds + 59) // 60)
        return False, count, remaining_minutes
    
    if lock_until and now >= lock_until:
        # Période de blocage écoulée, on réinitialise
        _login_attempts.pop(key, None)
        return True, 0, 0
        
    return True, count, 0

def _record_login_failure(key, max_attempts=5, lock_minutes=15):
    """Enregistre un échec de connexion et bloque après max_attempts échecs consécutifs."""
    now = datetime.utcnow()
    # Purger les entrees expirees si le dictionnaire grossit (anti fuite memoire)
    if len(_login_attempts) > 2000:
        expired = [k for k, (_, lu) in _login_attempts.items() if lu and now >= lu]
        for k in expired:
            _login_attempts.pop(k, None)
        if len(_login_attempts) > 2000:
            _login_attempts.clear()

    record = _login_attempts.get(key)
    count = (record[0] + 1) if record else 1
    
    if count >= max_attempts:
        lock_until = now + timedelta(minutes=lock_minutes)
        _login_attempts[key] = (count, lock_until)
        return True, count, lock_minutes
    else:
        _login_attempts[key] = (count, None)
        return False, count, 0

def _clear_login_failures(key):
    """Efface les échecs après une connexion réussie."""
    _login_attempts.pop(key, None)


# --- Protection CSRF native transparente (Formulaires + Headers AJAX) ---
def generate_csrf_token():
    if '_csrf_token' not in session:
        session['_csrf_token'] = secrets.token_hex(32)
    return session['_csrf_token']

app.jinja_env.globals['csrf_token'] = generate_csrf_token

@app.before_request
def csrf_protect():
    if request.method in ('POST', 'PUT', 'PATCH', 'DELETE'):
        # Exemptions : uniquement les routes publiques d'authentification sans session prealable
        exempt_routes = {'login', 'register', 'forgot_password', 'verify_email', 'reset_password', 'resend_verification_code'}
        if request.endpoint in exempt_routes:
            return
        
        # Vérification du jeton CSRF (provenant d'un formulaire POST ou d'un en-tête X-CSRFToken / X-CSRF-Token)
        token = request.form.get('csrf_token') or request.headers.get('X-CSRFToken') or request.headers.get('X-CSRF-Token')
        session_token = session.get('_csrf_token')
        
        if not session_token or not token or not secrets.compare_digest(token, session_token):
            if request.path.startswith('/api/') or request.is_json:
                return jsonify({'success': False, 'error': 'Jeton de sécurité CSRF invalide ou expiré.'}), 403
            flash('Session de formulaire expirée. Veuillez recharger la page et réessayer.', 'error')
            return redirect(url_for('dashboard'))


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = (request.form.get('email') or '').strip().lower()
        password = (request.form.get('password') or '').strip()
        turnstile_token = request.form.get('cf-turnstile-response', '').strip()

        client_ip = request.headers.get('CF-Connecting-IP') or request.headers.get('X-Forwarded-For') or request.remote_addr or '127.0.0.1'
        rate_key = f"{client_ip}:{email}"

        # 1. Vérification du Rate Limiting (5 échecs = blocage 15 minutes)
        allowed, fail_count, remaining_mins = _check_login_rate_limit(rate_key, max_attempts=5, lock_minutes=15)
        if not allowed:
            flash(f"Trop de tentatives infructueuses. Par mesure de sécurité, la connexion est bloquée pendant encore {remaining_mins} minute(s).", 'error')
            return render_template('login.html', email=email)

        # 2. Le Captcha est STRICTEMENT OBLIGATOIRE sur la version Web (non requis sur Desktop)
        if not _is_desktop():
            if not turnstile_token:
                flash('Veuillez valider la vérification de sécurité (Captcha) pour vous connecter.', 'error')
                return render_template('login.html', email=email)

            if not _verify_turnstile(turnstile_token, client_ip):
                flash('Échec de la validation de sécurité (Captcha). Veuillez réessayer.', 'error')
                return render_template('login.html', email=email)

        if not email or '@' not in email or '.' not in email or not _is_valid_email(email):
            flash('Veuillez entrer une adresse email valide avec un @ et un point (ex: nom@domaine.com)', 'error')
            return redirect(url_for('login'))

        user = User.query.filter((func.lower(User.email) == email) | (func.lower(User.pseudo) == email)).first()
        if user and bcrypt.check_password_hash(user.password, password):
            # Succès : Réinitialisation du compteur d'échecs
            _clear_login_failures(rate_key)
            login_user(user, remember=True, duration=timedelta(days=30))
            return redirect(url_for('dashboard'))

        # Échec : Enregistrement de la tentative ratée
        is_locked, new_count, lock_mins = _record_login_failure(rate_key, max_attempts=5, lock_minutes=15)
        if is_locked:
            flash(f"Trop d'échecs consécutifs (5/5). Votre accès est temporairement suspendu pour {lock_mins} minutes.", 'error')
        else:
            tentatives_restantes = 5 - new_count
            flash(f"Identifiants incorrects (email ou mot de passe). {tentatives_restantes} tentative(s) restante(s).", 'error')

    return render_template('login.html')


@app.route('/logout')
@login_required
def logout():
    logout_user()
    return redirect(url_for('login'))


@app.route('/switch-account')
@login_required
def switch_account():
    logout_user()
    flash('Connectez-vous avec un autre compte')
    return redirect(url_for('login'))


def get_consolidated_context(nb_mois=6):
    from decimal import Decimal
    from datetime import date, datetime
    from sqlalchemy import or_
    
    # 1. SCIs & Biens
    scis = SCI.query.filter_by(user_id=current_user.id).all()
    biens_via_sci = BienImmobilier.query.join(SCI).filter(SCI.user_id == current_user.id).all()
    biens_directs = BienImmobilier.query.filter_by(user_id=current_user.id).all()
    
    # 2. Appartements
    apparts_sci = Appartement.query.join(BienImmobilier).join(SCI).filter(SCI.user_id == current_user.id).all()
    apparts_direct = Appartement.query.join(BienImmobilier).filter(BienImmobilier.user_id == current_user.id).all()
    appartements = list({a.id: a for a in apparts_sci + apparts_direct}.values())
    
    # 3. Locataires
    locs_sci = Locataire.query.join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id).all()
    locs_direct = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id).all()
    all_locataires = list({loc.id: loc for loc in locs_sci + locs_direct}.values())
    all_locataires.sort(key=lambda x: x.nom)
    
    locataires_actifs = [l for l in all_locataires if l.statut == StatutLocataire.ACTIF]
    
    # 4. Email Config
    config_email = ConfigEmail.query.filter_by(user_id=current_user.id).first()
    email_config_missing = not (
        config_email
        and (config_email.email_expediteur or '').strip()
        and (config_email.mot_de_passe or '').strip()
        and (config_email.serveur_smtp or '').strip()
        and config_email.port_smtp
    )
    decorative_signature_data_url = _load_decorative_signature_data(config_email)
    
    # 5. Dashboard computations
    mois_actuel, annee_actuelle = date.today().month, date.today().year
    total_attendu, total_encaisse = Decimal('0.00'), Decimal('0.00')

    for loc in locataires_actifs:
        if loc.appartement:
            total_attendu += loc.total_mensuel
            p = loc.get_paiement_mois(mois_actuel, annee_actuelle)
            if p: total_encaisse += Decimal(str(p.montant_paye))

    impayes = []
    for loc in locataires_actifs:
        if loc.appartement:
            p = loc.get_paiement_mois(mois_actuel, annee_actuelle)
            paye = Decimal(str(p.montant_paye)) if p else Decimal('0.00')
            reste = loc.total_mensuel - paye
            if reste > 0:
                sci_nom = loc.appartement.bien.sci.nom if loc.appartement.bien and loc.appartement.bien.sci else 'Direct'
                impayes.append({
                    'sci': sci_nom,
                    'bien': loc.appartement.bien.adresse if loc.appartement.bien else '',
                    'appartement': loc.appartement.numero_porte,
                    'locataire': loc.nom_complet,
                    'locataire_id': loc.id,
                    'reste': float(reste),
                    'statut': "Partiel" if paye > 0 else "Impayé"
                })

    impayes.sort(key=lambda x: x['reste'], reverse=True)
    
    # 6. Appels & Quittances
    appels_sci = AppelLoyer.query.join(Locataire).join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id).all()
    appels_direct = AppelLoyer.query.join(Locataire).join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id).all()
    appels = list({a.id: a for a in appels_sci + appels_direct}.values())
    appels.sort(key=lambda a: (a.annee, a.mois), reverse=True)
    
    quitt_sci = Quittance.query.join(Locataire).join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id).all()
    quitt_direct = Quittance.query.join(Locataire).join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id).all()
    quittances_list = list({q.id: q for q in quitt_sci + quitt_direct}.values())
    quittances_list.sort(key=lambda q: (q.annee, q.mois), reverse=True)
    
    # 7. Resume Loyers (6 months)
    mois_liste = []
    mois_courant = date.today().month
    annee_courante = date.today().year

    for i in range(nb_mois):
        mois_liste.append({'mois': mois_courant, 'annee': annee_courante})
        mois_courant -= 1
        if mois_courant < 1:
            mois_courant = 12
            annee_courante -= 1

    donnees_par_mois = []
    total_global_attendu = Decimal('0.00')
    total_global_encaisse = Decimal('0.00')

    for periode in mois_liste:
        m, a = periode['mois'], periode['annee']
        locataires_mois = []
        total_attendu_mois = Decimal('0.00')
        total_encaisse_mois = Decimal('0.00')
        nb_paye = 0
        nb_partiel = 0
        nb_impaye = 0

        for loc in locataires_actifs:
            if loc.appartement and loc.date_debut_bail:
                if (loc.date_debut_bail.year, loc.date_debut_bail.month) > (a, m):
                    continue

                if loc.date_fin_bail and (loc.date_fin_bail.year, loc.date_fin_bail.month) < (a, m):
                    continue

                paiement = loc.get_paiement_mois(m, a)
                montant_paye = Decimal(str(paiement.montant_paye)) if paiement else Decimal('0.00')
                date_paiement = paiement.date_paiement if paiement else None
                reste = loc.total_mensuel - montant_paye

                if montant_paye >= loc.total_mensuel:
                    statut = 'Payé'
                    nb_paye += 1
                elif montant_paye > 0:
                    statut = 'Partiel'
                    nb_partiel += 1
                else:
                    statut = 'Impayé'
                    nb_impaye += 1

                locataires_mois.append({
                    'locataire': loc,
                    'loyer': loc.loyer_actuel,
                    'charges': loc.charges_actuelles,
                    'total': loc.total_mensuel,
                    'paye': montant_paye,
                    'reste': reste,
                    'date_paiement': date_paiement,
                    'statut': statut
                })

                total_attendu_mois += loc.total_mensuel
                total_encaisse_mois += montant_paye

        donnees_par_mois.append({
            'mois': m,
            'annee': a,
            'locataires': locataires_mois,
            'total_attendu': total_attendu_mois,
            'total_encaisse': total_encaisse_mois,
            'reste': total_attendu_mois - total_encaisse_mois,
            'nb_paye': nb_paye,
            'nb_partiel': nb_partiel,
            'nb_impaye': nb_impaye
        })

        total_global_attendu += total_attendu_mois
        total_global_encaisse += total_encaisse_mois
        
    # 8. Comptes Locatifs
    donnees_comptes = []
    for loc in locataires_actifs:
        if loc.appartement:
            paiement = loc.get_paiement_mois(mois_actuel, annee_actuelle)
            montant_paye = Decimal(str(paiement.montant_paye)) if paiement else Decimal('0.00')
            date_paiement = paiement.date_paiement if paiement else None

            donnees_comptes.append({
                'locataire': loc,
                'loyer': loc.loyer_actuel,
                'charges': loc.charges_actuelles,
                'total': loc.total_mensuel,
                'paye': montant_paye,
                'impaye': loc.total_mensuel - montant_paye,
                'date_paiement': date_paiement
            })

    return {
        'scis': scis,
        'biens': biens_via_sci,
        'biens_directs': biens_directs,
        'config_email': config_email,
        'email_config_missing': email_config_missing,
        'total_attendu': total_attendu,
        'total_encaisse': total_encaisse,
        'reste_global': total_attendu - total_encaisse,
        'impayes': impayes[:10],
        'mois_actuel': MOIS_FR[mois_actuel],
        'annee_actuelle': annee_actuelle,
        'locataires': all_locataires,
        'appartements': appartements,
        'appels': appels,
        'quittances': quittances_list,
        'donnees_par_mois': donnees_par_mois,
        'total_global_attendu': total_global_attendu,
        'total_global_encaisse': total_global_encaisse,
        'nb_mois': nb_mois,
        'donnees': donnees_comptes,
        'mois': mois_actuel,
        'annee': annee_actuelle,
        'decorative_signature_data_url': decorative_signature_data_url
    }


def render_app_consolidated(active_tab):
    nb_mois = request.args.get('nb_mois', 6, type=int)
    context = get_consolidated_context(nb_mois=nb_mois)
    return render_template('app.html', active_tab=active_tab, is_consolidated_app=True, **context)


@app.route('/')
def index():
    ua = request.headers.get('User-Agent', '') if has_request_context() else ''
    hdr = request.headers.get('X-BayBay-Desktop', '') if has_request_context() else ''
    is_desktop = bool('BayBayDesktop' in ua or 'Electron' in ua or hdr == '1' or getattr(sys, 'frozen', False) or os.environ.get('BAYBAY_DESKTOP') == '1')
    
    if is_desktop:
        if current_user.is_authenticated:
            return redirect(url_for('dashboard'))
        return redirect(url_for('login'))
        
    return render_template('landing.html', app_version=VERSION)


@app.route('/app')
@app.route('/dashboard')
@login_required
def dashboard():
    return render_app_consolidated('dashboard')


@app.route('/presentation')
@app.route('/landing')
def presentation():
    return render_template('landing.html', app_version=VERSION)


@app.route('/a-propos')
@app.route('/about')
def a_propos():
    return render_template('a_propos.html', app_version=VERSION)


@app.route('/mentions-legales')
@app.route('/mentions_legales')
@app.route('/legal')
def mentions_legales():
    return render_template('mentions_legales.html', app_version=VERSION)


@app.route('/politique-de-confidentialite')
@app.route('/confidentialite')
@app.route('/privacy')
def politique_confidentialite():
    return render_template('politique_confidentialite.html', app_version=VERSION)


@app.route('/cgu')
@app.route('/conditions-generales-utilisation')
def cgu():
    return render_template('cgu.html', app_version=VERSION)


@app.route('/cgv')
@app.route('/conditions-generales-vente')
def cgv():
    return render_template('cgv.html', app_version=VERSION)


@app.route('/sitemap.xml')
def sitemap_xml():
    return send_file(os.path.join(app.static_folder, 'sitemap.xml'), mimetype='application/xml')


@app.route('/robots.txt')
def robots_txt():
    return send_file(os.path.join(app.static_folder, 'robots.txt'), mimetype='text/plain')


@app.route('/sci/<int:sci_id>')
@login_required
def vue_sci(sci_id):
    sci = SCI.query.filter_by(id=sci_id, user_id=current_user.id).first_or_404()
    return render_template('sci_detail.html', sci=sci)


@app.route('/biens')
@login_required
def liste_biens():
    return render_app_consolidated('biens')


@app.route('/bien/<int:bien_id>')
@login_required
def vue_bien(bien_id):
    user_scis = [s.id for s in SCI.query.filter_by(user_id=current_user.id).all()]
    if user_scis:
        bien = BienImmobilier.query.filter(
            BienImmobilier.id == bien_id,
            (BienImmobilier.user_id == current_user.id) | (BienImmobilier.sci_id.in_(user_scis))
        ).first_or_404()
    else:
        bien = BienImmobilier.query.filter_by(id=bien_id, user_id=current_user.id).first_or_404()
    return render_template('bien_detail.html', bien=bien)


@app.route('/locataires')
@login_required
def liste_locataires():
    return render_app_consolidated('locataires')


@app.route('/locataire/<int:locataire_id>/resume')
@login_required
def vue_locataire(locataire_id):
    return redirect(url_for('locataire_detail', id=locataire_id))


@app.route('/appels-loyer')
@login_required
def appels_loyer():
    return render_app_consolidated('appels')


@app.route('/quittances')
@login_required
def quittances():
    return render_app_consolidated('quittances')


@app.route('/resume-loyers')
@login_required
def resume_loyers():
    return render_app_consolidated('resume')


@app.route('/compte-locatif/<int:locataire_id>')
@login_required
def compte_locatif(locataire_id):
    from sqlalchemy import or_
    locataire = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        Locataire.id == locataire_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()
    historique = locataire.get_historique_complet()
    total_du = sum(h['total'] for h in historique)
    total_paye = sum(h['paye'] for h in historique)
    solde_global = sum(h['reste'] for h in historique)

    return render_template('compte_locatif.html', locataire=locataire, historique=historique, total_du=total_du,
                           total_paye=total_paye, solde_global=solde_global)


@app.route('/comptes-locatifs')
@login_required
def comptes_locatifs():
    return render_app_consolidated('comptes')


@app.route('/locataire/<int:id>')
@login_required
def locataire_detail(id):
    locataire = _get_locataire_for_user(id, current_user.id)
    if not locataire:
        abort(403)

    etats_lieux = EtatDesLieux.query.filter_by(locataire_id=id).order_by(EtatDesLieux.date_etat.desc()).all()
    assurance = DocumentLocataire.query.filter_by(locataire_id=id, type_document='assurance').first()
    baux = DocumentLocataire.query.filter_by(locataire_id=id, type_document='bail').order_by(DocumentLocataire.created_at.desc()).all()
    bail = baux[0] if baux else None
    try:
        garants = Garant.query.filter_by(locataire_id=id).order_by(Garant.created_at.desc()).all()
    except Exception:
        db.session.rollback()
        _ensure_garant_schema()
        garants = Garant.query.filter_by(locataire_id=id).order_by(Garant.created_at.desc()).all()
    photo = DocumentLocataire.query.filter_by(locataire_id=id, type_document='photo').order_by(
        DocumentLocataire.created_at.desc()).first()
    photo_token = int(photo.created_at.timestamp()) if photo and photo.created_at else int(datetime.now().timestamp())

    return render_template('locataire_detail.html', locataire=locataire, etats_lieux=etats_lieux, assurance=assurance,
                           bail=bail, baux=baux, garants=garants, photo=photo, photo_token=photo_token, now=datetime.now())


@app.route('/programmation')
@login_required
def programmation():
    programmations = ProgrammationAppel.query.filter_by(user_id=current_user.id).order_by(ProgrammationAppel.date_envoi.desc()).all()
    user_scis = [s.id for s in SCI.query.filter_by(user_id=current_user.id).all()]
    user_biens = [b.id for b in BienImmobilier.query.filter((BienImmobilier.user_id == current_user.id) | (BienImmobilier.sci_id.in_(user_scis))).all()]
    user_apparts = [a.id for a in Appartement.query.filter(Appartement.bien_id.in_(user_biens)).all()]
    locataires = Locataire.query.filter(
        Locataire.appartement_id.in_(user_apparts),
        Locataire.statut == StatutLocataire.ACTIF
    ).all() if user_apparts else []
    config_email = ConfigEmail.query.filter_by(user_id=current_user.id).first()
    return render_template('programmation.html', programmations=programmations, locataires=locataires,
                           config_email=config_email)


@app.route('/documents')
@login_required
def documents():
    locs_sci = Locataire.query.join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id).all()
    locs_direct = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id).all()
    locataires = list({loc.id: loc for loc in locs_sci + locs_direct}.values())

    locataires_ids = [loc.id for loc in locataires]

    total_etats_lieux = EtatDesLieux.query.filter(
        EtatDesLieux.locataire_id.in_(locataires_ids)).count() if locataires_ids else 0
    etats_avec_pdf = EtatDesLieux.query.filter(EtatDesLieux.locataire_id.in_(locataires_ids),
                                               EtatDesLieux.chemin_fichier.isnot(None)).count() if locataires_ids else 0
    total_assurances = DocumentLocataire.query.filter(DocumentLocataire.locataire_id.in_(locataires_ids),
                                                      DocumentLocataire.type_document == 'assurance').count() if locataires_ids else 0
    total_photos = DocumentLocataire.query.filter(DocumentLocataire.locataire_id.in_(locataires_ids),
                                                  DocumentLocataire.type_document == 'photo').count() if locataires_ids else 0

    etats_recents = EtatDesLieux.query.filter(EtatDesLieux.locataire_id.in_(locataires_ids)).order_by(
        EtatDesLieux.created_at.desc()).limit(10).all() if locataires_ids else []
    assurances_recentes = DocumentLocataire.query.filter(DocumentLocataire.locataire_id.in_(locataires_ids),
                                                         DocumentLocataire.type_document == 'assurance').order_by(
        DocumentLocataire.created_at.desc()).limit(10).all() if locataires_ids else []
    photos_recentes = DocumentLocataire.query.filter(DocumentLocataire.locataire_id.in_(locataires_ids),
                                                     DocumentLocataire.type_document == 'photo').order_by(
        DocumentLocataire.created_at.desc()).limit(10).all() if locataires_ids else []

    return render_template('documents.html', locataires=locataires, total_etats_lieux=total_etats_lieux,
                           etats_avec_pdf=etats_avec_pdf, total_assurances=total_assurances, total_photos=total_photos,
                           etats_recents=etats_recents, assurances_recentes=assurances_recentes,
                           photos_recentes=photos_recentes)


@app.route('/etats-lieux')
@login_required
def etats_lieux():
    locs_sci = Locataire.query.join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locs_direct = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locataires = list({loc.id: loc for loc in locs_sci + locs_direct}.values())
    locataires.sort(key=lambda x: x.nom)
    locataires_ids = [loc.id for loc in locataires]

    all_etats = EtatDesLieux.query.filter(EtatDesLieux.locataire_id.in_(locataires_ids)).order_by(
        EtatDesLieux.date_etat.desc()).all() if locataires_ids else []

    stats = {
        'total': len(all_etats),
        'entrees': sum(1 for e in all_etats if e.type_etat == TypeEtatLieux.ENTREE),
        'sorties': sum(1 for e in all_etats if e.type_etat == TypeEtatLieux.SORTIE),
        'avec_pdf': sum(1 for e in all_etats if e.chemin_fichier)
    }

    prefill_history = PrefillPdfHistorique.query.filter(PrefillPdfHistorique.locataire_id.in_(locataires_ids)).order_by(
        PrefillPdfHistorique.created_at.desc()).limit(10).all() if locataires_ids else []

    return render_template('etats_lieux.html', etats_lieux=all_etats, locataires=locataires, stats=stats,
                           prefill_history=prefill_history)


@app.route('/parametres')
@login_required
def parametres():
    return render_app_consolidated('parametres')


@app.route('/api/sci', methods=['POST'])
@login_required
def create_sci():
    data = request.json
    sci_type = (data.get('type_sci') or 'Immeuble').strip()
    if sci_type not in SCI_TYPES_ALLOWED:
        return jsonify({'error': 'Type de SCI invalide'}), 400

    sci = SCI(
        nom=data['nom'],
        type_sci=sci_type,
        ville=data['ville'],
        user_id=current_user.id,
        siret=data.get('siret'),
        adresse=data.get('adresse'),
        code_postal=data.get('code_postal'),
        email=data.get('email')
    )
    db.session.add(sci)
    db.session.commit()
    return jsonify({'success': True, 'id': sci.id})


@app.route('/api/sci/<int:sci_id>', methods=['GET'])
@login_required
def get_sci(sci_id):
    sci = SCI.query.filter_by(id=sci_id, user_id=current_user.id).first_or_404()
    return jsonify({
        'id': sci.id,
        'nom': sci.nom,
        'type_sci': sci.type_sci,
        'ville': sci.ville,
        'siret': sci.siret,
        'adresse': sci.adresse,
        'code_postal': sci.code_postal,
        'email': sci.email
    })


@app.route('/api/sci/<int:sci_id>', methods=['PUT'])
@login_required
def update_sci(sci_id):
    sci = SCI.query.filter_by(id=sci_id, user_id=current_user.id).first_or_404()
    data = request.json
    if 'nom' in data:
        sci.nom = data['nom']
    if 'type_sci' in data:
        sci_type = (data['type_sci'] or '').strip()
        if sci_type not in SCI_TYPES_ALLOWED:
            return jsonify({'error': 'Type de SCI invalide'}), 400
        sci.type_sci = sci_type
    if 'ville' in data:
        sci.ville = data['ville']
    if 'siret' in data:
        sci.siret = data['siret']
    if 'adresse' in data:
        sci.adresse = data['adresse']
    if 'code_postal' in data:
        sci.code_postal = data['code_postal']
    if 'email' in data:
        sci.email = data['email']
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/sci/<int:sci_id>', methods=['DELETE'])
@login_required
def delete_sci(sci_id):
    sci = SCI.query.filter_by(id=sci_id, user_id=current_user.id).first_or_404()
    db.session.delete(sci)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/proprietaire', methods=['GET'])
@login_required
def get_proprietaire():
    return jsonify({
        'nom': current_user.nom_proprietaire or '',
        'prenom': current_user.prenom_proprietaire or '',
        'adresse': current_user.adresse_proprietaire or '',
        'code_postal': current_user.code_postal_proprietaire or '',
        'ville': current_user.ville_proprietaire or '',
    })


@app.route('/api/proprietaire', methods=['PUT'])
@login_required
def update_proprietaire():
    data = request.json or {}
    if 'nom' in data: current_user.nom_proprietaire = data['nom'] or None
    if 'prenom' in data: current_user.prenom_proprietaire = data['prenom'] or None
    if 'adresse' in data: current_user.adresse_proprietaire = data['adresse'] or None
    if 'code_postal' in data: current_user.code_postal_proprietaire = data['code_postal'] or None
    if 'ville' in data: current_user.ville_proprietaire = data['ville'] or None
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/bien', methods=['POST'])
@login_required
def create_bien():
    data = request.json or {}
    sci_id = data.get('sci_id') or None
    if sci_id:
        sci_id = int(sci_id)
        sci = SCI.query.filter_by(id=sci_id, user_id=current_user.id).first_or_404()
    else:
        sci = None

    type_bien = (data.get('type_bien') or '').strip()
    if type_bien not in BIEN_TYPES_ALLOWED:
        return jsonify({'error': 'Type de bien invalide'}), 400

    if sci and sci.type_sci == 'Entrepot' and type_bien != 'Entrepot':
        return jsonify({'error': 'Cette SCI est de type Entrepot: seul le type Entrepot est autorise'}), 400

    charges = []
    for item in (data.get('charges') or []):
        if not isinstance(item, dict):
            continue
        libelle = str(item.get('libelle') or '').strip()
        try:
            montant = Decimal(str(item.get('montant') or 0))
        except Exception:
            montant = Decimal('0')
        if libelle and montant >= 0:
            charges.append({'libelle': libelle, 'montant': f"{montant.quantize(Decimal('0.01'))}"})

    bien = BienImmobilier(
        adresse=(data.get('adresse') or type_bien).strip(),
        code_postal=data.get('code_postal') or None,
        ville=data.get('ville') or None,
        type_bien=type_bien,
        charges_json=json.dumps(charges, ensure_ascii=False) if charges else None,
        sci_id=sci_id,
        user_id=current_user.id if not sci_id else None
    )
    if bien.sci_id:
        bien.user_id = None
    elif not bien.user_id:
        bien.user_id = current_user.id
    db.session.add(bien)
    db.session.commit()
    return jsonify({'success': True, 'id': bien.id})


@app.route('/api/bien/<int:bien_id>', methods=['PUT'])
@login_required
def update_bien(bien_id):
    from sqlalchemy import or_
    bien = BienImmobilier.query.filter(
        BienImmobilier.id == bien_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(
                db.session.query(SCI.id).filter(SCI.user_id == current_user.id)
            )
        )
    ).first_or_404()
    data = request.json or {}
    if 'adresse' in data:
        bien.adresse = data['adresse']
    if 'code_postal' in data:
        bien.code_postal = data['code_postal']
    if 'ville' in data:
        bien.ville = data['ville']
    if 'type_bien' in data:
        type_bien = (data['type_bien'] or '').strip()
        if type_bien not in BIEN_TYPES_ALLOWED:
            return jsonify({'error': 'Type de bien invalide'}), 400
        if bien.sci and bien.sci.type_sci == 'Entrepot' and type_bien != 'Entrepot':
            return jsonify({'error': 'Cette SCI est de type Entrepot: seul le type Entrepot est autorise'}), 400
        bien.type_bien = type_bien

    if 'charges' in data and isinstance(data['charges'], list):
        charges = []
        for item in data['charges']:
            if not isinstance(item, dict):
                continue
            libelle = str(item.get('libelle') or '').strip()
            try:
                montant = Decimal(str(item.get('montant') or 0))
            except Exception:
                montant = Decimal('0')
            if libelle and montant >= 0:
                charges.append({'libelle': libelle, 'montant': f"{montant.quantize(Decimal('0.01'))}"})
        bien.charges_json = json.dumps(charges, ensure_ascii=False) if charges else None

    # Un bien est soit rattaché à une SCI, soit au propriétaire direct, jamais les deux.
    if bien.sci_id:
        bien.user_id = None
    elif not bien.user_id:
        bien.user_id = current_user.id

    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/bien/<int:bien_id>', methods=['DELETE'])
@login_required
def delete_bien(bien_id):
    try:
        from sqlalchemy import or_
        bien = BienImmobilier.query.filter(
            BienImmobilier.id == bien_id,
            or_(
                BienImmobilier.user_id == current_user.id,
                BienImmobilier.sci_id.in_(
                    db.session.query(SCI.id).filter(SCI.user_id == current_user.id)
                )
            )
        ).first_or_404()
        db.session.delete(bien)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


def _get_locataire_for_user(locataire_id, user_id):
    """Retourne un locataire appartenant strictement à l'utilisateur (via SCI ou bien direct), ou None."""
    locataire = Locataire.query.get(locataire_id)
    if not locataire or not locataire.appartement or not locataire.appartement.bien:
        return None
    bien = locataire.appartement.bien
    if bien.user_id == user_id:
        return locataire
    if bien.sci_id and SCI.query.filter_by(id=bien.sci_id, user_id=user_id).first():
        return locataire
    return None


def _parse_appart_charges(charges_data):
    items = []
    for item in (charges_data or []):
        if not isinstance(item, dict):
            continue
        libelle = str(item.get('libelle') or '').strip()
        try:
            montant = Decimal(str(item.get('montant') or 0))
        except Exception:
            montant = Decimal('0')
        if libelle and montant >= 0:
            items.append({'libelle': libelle, 'montant': f"{montant.quantize(Decimal('0.01'))}"})
    return items


@app.route('/api/appartement', methods=['POST'])
@login_required
def create_appartement():
    from sqlalchemy import or_
    data = request.json
    BienImmobilier.query.filter(
        BienImmobilier.id == data['bien_id'],
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()

    type_appartement = (data.get('type_appartement') or '').strip()
    if type_appartement not in APPART_TYPES_ALLOWED:
        return jsonify({'error': 'Type invalide'}), 400

    numero_porte = (data.get('numero_porte') or '').strip()
    numero_box = (data.get('numero_box') or '').strip()
    etage = (data.get('etage') or '').strip()
    nom_entreprise = None
    charges_json_val = None
    charges_total = None

    if type_appartement == 'Appartement':
        if not numero_porte:
            return jsonify({'error': 'Numero de porte requis pour un appartement'}), 400
        charges_items = _parse_appart_charges(data.get('charges_json'))
        charges_json_val = json.dumps(charges_items, ensure_ascii=False) if charges_items else None
        charges_total = sum(Decimal(c['montant']) for c in charges_items) if charges_items else Decimal('0')
    elif type_appartement == 'Box':
        if not numero_box:
            return jsonify({'error': 'Numero de box requis'}), 400
        numero_porte = numero_box
        etage = ''
    elif type_appartement == 'Local Commerciale':
        nom_entreprise = (data.get('nom_entreprise') or '').strip() or None
        numero_porte = type_appartement
        etage = ''
        charges_items = _parse_appart_charges(data.get('charges_json'))
        charges_json_val = json.dumps(charges_items, ensure_ascii=False) if charges_items else None
        charges_total = sum(Decimal(c['montant']) for c in charges_items) if charges_items else Decimal('0')
    else:
        numero_porte = type_appartement
        etage = ''

    appart = Appartement(
        numero_porte=numero_porte,
        type_appartement=type_appartement,
        surface=Decimal(str(data.get('surface', 0))) if data.get('surface') else None,
        loyer_mensuel=Decimal(str(data.get('loyer_mensuel', 0))) if data.get('loyer_mensuel') else None,
        charges=charges_total if charges_total is not None else (Decimal(str(data.get('charges', 0))) if data.get('charges') else None),
        nb_pieces=int(data.get('nb_pieces')) if data.get('nb_pieces') else None,
        etage=etage or None,
        bien_id=data['bien_id'],
        nom_entreprise=nom_entreprise,
        charges_json=charges_json_val
    )
    db.session.add(appart)
    db.session.commit()
    return jsonify({'success': True, 'id': appart.id})


@app.route('/api/appartement/<int:appart_id>', methods=['PUT'])
@login_required
def update_appartement(appart_id):
    from sqlalchemy import or_
    appart = Appartement.query.join(BienImmobilier).filter(
        Appartement.id == appart_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()
    data = request.json

    if 'type_appartement' in data:
        next_type = (data['type_appartement'] or '').strip()
        if next_type not in APPART_TYPES_ALLOWED:
            return jsonify({'error': 'Type invalide'}), 400
        appart.type_appartement = next_type

    type_effectif = appart.type_appartement
    numero_porte_input = (data.get('numero_porte') or '').strip() if 'numero_porte' in data else (appart.numero_porte or '')
    numero_box_input = (data.get('numero_box') or '').strip()

    if type_effectif == 'Appartement':
        if 'numero_porte' in data:
            if not numero_porte_input:
                return jsonify({'error': 'Numero de porte requis pour un appartement'}), 400
            appart.numero_porte = numero_porte_input
        if 'etage' in data:
            appart.etage = data['etage'] or None
        appart.nom_entreprise = None
        if 'charges_json' in data:
            charges_items = _parse_appart_charges(data['charges_json'])
            appart.charges_json = json.dumps(charges_items, ensure_ascii=False) if charges_items else None
            appart.charges = sum(Decimal(c['montant']) for c in charges_items) if charges_items else Decimal('0')
    elif type_effectif == 'Box':
        if numero_box_input:
            appart.numero_porte = numero_box_input
        elif 'numero_porte' in data and numero_porte_input:
            appart.numero_porte = numero_porte_input
        elif not appart.numero_porte:
            return jsonify({'error': 'Numero de box requis'}), 400
        appart.etage = None
        appart.nom_entreprise = None
        appart.charges_json = None
        if 'charges' in data:
            appart.charges = Decimal(str(data['charges'])) if data['charges'] else Decimal('0')
    elif type_effectif == 'Local Commerciale':
        appart.numero_porte = type_effectif
        appart.etage = None
        if 'nom_entreprise' in data:
            appart.nom_entreprise = (data['nom_entreprise'] or '').strip() or None
        if 'charges_json' in data:
            charges_items = _parse_appart_charges(data['charges_json'])
            appart.charges_json = json.dumps(charges_items, ensure_ascii=False) if charges_items else None
            appart.charges = sum(Decimal(c['montant']) for c in charges_items) if charges_items else Decimal('0')
    else:
        appart.numero_porte = type_effectif
        appart.etage = None
        appart.nom_entreprise = None
        appart.charges_json = None
        if 'charges' in data:
            appart.charges = Decimal(str(data['charges'])) if data['charges'] else Decimal('0')

    if 'surface' in data:
        appart.surface = Decimal(str(data['surface'])) if data['surface'] else None
    if 'loyer_mensuel' in data:
        appart.loyer_mensuel = Decimal(str(data['loyer_mensuel'])) if data['loyer_mensuel'] else None
    if 'nb_pieces' in data:
        appart.nb_pieces = int(data['nb_pieces']) if data['nb_pieces'] else None

    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/appartement/<int:appart_id>', methods=['DELETE'])
@login_required
def delete_appartement(appart_id):
    try:
        from sqlalchemy import or_
        appart = Appartement.query.join(BienImmobilier).filter(
            Appartement.id == appart_id,
            or_(
                BienImmobilier.user_id == current_user.id,
                BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
            )
        ).first_or_404()
        db.session.delete(appart)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/locataire', methods=['POST'])
@login_required
def create_locataire():
    from sqlalchemy import or_
    data = request.json
    if data.get('appartement_id'):
        Appartement.query.join(BienImmobilier).filter(
            Appartement.id == data['appartement_id'],
            or_(
                BienImmobilier.user_id == current_user.id,
                BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
            )
        ).first_or_404()

    locataire = Locataire(
        nom=data['nom'],
        prenom=data['prenom'],
        email=data.get('email'),
        telephone=data.get('telephone'),
        adresse_precedente=data.get('adresse_precedente'),
        depot_garantie=Decimal(str(data.get('depot_garantie', 0))) if data.get('depot_garantie') else None,
        date_debut_bail=datetime.strptime(data['date_debut_bail'], '%Y-%m-%d').date() if data.get(
            'date_debut_bail') else None,
        date_fin_bail=datetime.strptime(data['date_fin_bail'], '%Y-%m-%d').date() if data.get(
            'date_fin_bail') else None,
        statut=StatutLocataire.ACTIF if data.get('statut', 'Actif') == 'Actif' else StatutLocataire.INACTIF,
        appartement_id=data.get('appartement_id')
    )
    db.session.add(locataire)
    db.session.commit()
    return jsonify({'success': True, 'id': locataire.id})


@app.route('/api/locataire/<int:locataire_id>', methods=['PUT'])
@login_required
def update_locataire(locataire_id):
    from sqlalchemy import or_
    locataire = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        Locataire.id == locataire_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()
    data = request.json
    if 'nom' in data:
        locataire.nom = data['nom']
    if 'prenom' in data:
        locataire.prenom = data['prenom']
    if 'email' in data:
        locataire.email = data['email']
    if 'telephone' in data:
        locataire.telephone = data['telephone']
    if 'adresse_precedente' in data:
        locataire.adresse_precedente = data['adresse_precedente']
    if 'depot_garantie' in data:
        locataire.depot_garantie = Decimal(str(data['depot_garantie'])) if data['depot_garantie'] else None
    if 'date_debut_bail' in data:
        locataire.date_debut_bail = datetime.strptime(data['date_debut_bail'], '%Y-%m-%d').date() if data[
            'date_debut_bail'] else None
    if 'date_fin_bail' in data:
        locataire.date_fin_bail = datetime.strptime(data['date_fin_bail'], '%Y-%m-%d').date() if data[
            'date_fin_bail'] else None
    if 'statut' in data:
        locataire.statut = StatutLocataire.ACTIF if data['statut'] == 'Actif' else StatutLocataire.INACTIF
    if 'appartement_id' in data:
        if data['appartement_id']:
            from sqlalchemy import or_
            Appartement.query.join(BienImmobilier).filter(
                Appartement.id == data['appartement_id'],
                or_(
                    BienImmobilier.user_id == current_user.id,
                    BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
                )
            ).first_or_404()
        locataire.appartement_id = data['appartement_id'] if data['appartement_id'] else None
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/locataire/<int:locataire_id>', methods=['DELETE'])
@login_required
def delete_locataire(locataire_id):
    try:
        from sqlalchemy import or_
        locataire = Locataire.query.join(Appartement).join(BienImmobilier).filter(
            Locataire.id == locataire_id,
            or_(
                BienImmobilier.user_id == current_user.id,
                BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
            )
        ).first_or_404()
        db.session.delete(locataire)
        db.session.commit()
        return jsonify({'success': True})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/locataire/<int:locataire_id>/assurance', methods=['POST'])
@login_required
def upload_assurance(locataire_id):
    from sqlalchemy import or_
    locataire = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        Locataire.id == locataire_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    is_valid, err_msg, file_bytes = validate_and_scan_pdf(file, max_size_mb=10)
    if not is_valid:
        return jsonify({'success': False, 'error': err_msg}), 400

    filename = secure_filename(f"assurance_{locataire_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf")
    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'assurances')
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, 'wb') as f_out:
        f_out.write(file_bytes)

    old_doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='assurance').first()
    if old_doc:
        if os.path.exists(old_doc.chemin_fichier):
            try:
                os.remove(old_doc.chemin_fichier)
            except OSError:
                pass
        db.session.delete(old_doc)

    doc = DocumentLocataire(
        locataire_id=locataire_id,
        type_document='assurance',
        nom_fichier=filename,
        chemin_fichier=filepath,
        date_validite=datetime.strptime(request.form.get('date_validite'), '%Y-%m-%d').date() if request.form.get(
            'date_validite') else None
    )
    db.session.add(doc)
    db.session.commit()

    return jsonify({'success': True, 'id': doc.id})


@app.route('/api/locataire/<int:locataire_id>/assurance', methods=['GET'])
@login_required
def get_assurance(locataire_id):
    from sqlalchemy import or_
    Locataire.query.join(Appartement).join(BienImmobilier).filter(
        Locataire.id == locataire_id,
        or_(
            BienImmobilier.user_id == current_user.id,
            BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
        )
    ).first_or_404()
    doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='assurance').first()
    if doc and os.path.exists(doc.chemin_fichier):
        return send_file(doc.chemin_fichier, as_attachment=True, download_name=doc.nom_fichier)
    return jsonify({'success': False, 'error': 'Document non trouvé'}), 404


@app.route('/api/locataire/<int:locataire_id>/assurance', methods=['DELETE'])
@login_required
def delete_assurance(locataire_id):
    try:
        from sqlalchemy import or_
        Locataire.query.join(Appartement).join(BienImmobilier).filter(
            Locataire.id == locataire_id,
            or_(
                BienImmobilier.user_id == current_user.id,
                BienImmobilier.sci_id.in_(db.session.query(SCI.id).filter(SCI.user_id == current_user.id))
            )
        ).first_or_404()
        doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='assurance').first()
        if doc:
            if os.path.exists(doc.chemin_fichier):
                os.remove(doc.chemin_fichier)
            db.session.delete(doc)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Assurance supprimée'})
        return jsonify({'success': False, 'error': 'Aucune assurance trouvée'}), 404
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/locataire/<int:locataire_id>/bail', methods=['POST'])
@login_required
def upload_bail(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    is_valid, err_msg, file_bytes = validate_and_scan_pdf(file, max_size_mb=10)
    if not is_valid:
        return jsonify({'success': False, 'error': err_msg}), 400

    original_name = file.filename
    filename = secure_filename(f"bail_{locataire_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.pdf")
    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'assurances')
    os.makedirs(upload_dir, exist_ok=True)
    filepath = os.path.join(upload_dir, filename)

    with open(filepath, 'wb') as f_out:
        f_out.write(file_bytes)

    doc = DocumentLocataire(
        locataire_id=locataire_id,
        type_document='bail',
        nom_fichier=original_name,
        chemin_fichier=filepath
    )
    db.session.add(doc)
    db.session.commit()

    return jsonify({'success': True, 'id': doc.id, 'nom_fichier': original_name})


@app.route('/api/locataire/<int:locataire_id>/bail', methods=['GET'])
@login_required
def get_bail(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='bail').order_by(DocumentLocataire.created_at.desc()).first()
    if doc and os.path.exists(doc.chemin_fichier):
        return send_file(doc.chemin_fichier, as_attachment=True, download_name=doc.nom_fichier)
    return jsonify({'success': False, 'error': 'Bail non trouvé'}), 404


@app.route('/api/bail/<int:bail_id>', methods=['GET'])
@login_required
def get_bail_by_id(bail_id):
    doc = DocumentLocataire.query.get_or_404(bail_id)
    _get_locataire_for_user(doc.locataire_id, current_user.id) or abort(404)
    if doc and os.path.exists(doc.chemin_fichier):
        return send_file(doc.chemin_fichier, as_attachment=True, download_name=doc.nom_fichier)
    return jsonify({'success': False, 'error': 'Bail non trouvé'}), 404


@app.route('/api/bail/<int:bail_id>', methods=['DELETE'])
@login_required
def delete_bail_by_id(bail_id):
    try:
        doc = DocumentLocataire.query.get_or_404(bail_id)
        _get_locataire_for_user(doc.locataire_id, current_user.id) or abort(404)
        if os.path.exists(doc.chemin_fichier):
            try:
                os.remove(doc.chemin_fichier)
            except Exception:
                pass
        db.session.delete(doc)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Bail supprimé'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/locataire/<int:locataire_id>/bail', methods=['DELETE'])
@login_required
def delete_bail(locataire_id):
    try:
        _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
        doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='bail').order_by(DocumentLocataire.created_at.desc()).first()
        if doc:
            if os.path.exists(doc.chemin_fichier):
                try:
                    os.remove(doc.chemin_fichier)
                except Exception:
                    pass
            db.session.delete(doc)
            db.session.commit()
            return jsonify({'success': True, 'message': 'Bail supprimé'})
        return jsonify({'success': False, 'error': 'Aucun bail trouvé'}), 404
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


# GARANTS ROUTES
@app.route('/api/locataire/<int:locataire_id>/garant', methods=['POST'])
@login_required
def add_garant(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    data = request.json or {}

    nom = (data.get('nom') or '').strip()
    if not nom:
        return jsonify({'success': False, 'error': 'Le nom / dénomination est obligatoire'}), 400

    type_garant = (data.get('type_garant') or 'Particulier').strip()
    if type_garant not in ('Particulier', 'Assurance', 'État'):
        type_garant = 'Particulier'

    try:
        garant = Garant(
            locataire_id=locataire_id,
            type_garant=type_garant,
            nom=nom,
            prenom=(data.get('prenom') or '').strip() or None,
            email=(data.get('email') or '').strip() or None,
            telephone=(data.get('telephone') or '').strip() or None,
            adresse=(data.get('adresse') or '').strip() or None,
            numero_contrat=(data.get('numero_contrat') or '').strip() or None,
            notes=(data.get('notes') or '').strip() or None
        )
        db.session.add(garant)
        db.session.commit()
        return jsonify({'success': True, 'id': garant.id})
    except Exception as e:
        db.session.rollback()
        try:
            _ensure_garant_schema()
            garant = Garant(
                locataire_id=locataire_id,
                type_garant=type_garant,
                nom=nom,
                prenom=(data.get('prenom') or '').strip() or None,
                email=(data.get('email') or '').strip() or None,
                telephone=(data.get('telephone') or '').strip() or None,
                adresse=(data.get('adresse') or '').strip() or None,
                numero_contrat=(data.get('numero_contrat') or '').strip() or None,
                notes=(data.get('notes') or '').strip() or None
            )
            db.session.add(garant)
            db.session.commit()
            return jsonify({'success': True, 'id': garant.id})
        except Exception as retry_err:
            db.session.rollback()
            return jsonify({'success': False, 'error': f"Erreur base de données: {retry_err}"}), 500


@app.route('/api/garant/<int:garant_id>', methods=['DELETE'])
@login_required
def delete_garant(garant_id):
    try:
        garant = Garant.query.get_or_404(garant_id)
        _get_locataire_for_user(garant.locataire_id, current_user.id) or abort(404)
        db.session.delete(garant)
        db.session.commit()
        return jsonify({'success': True, 'message': 'Garant supprimé'})
    except Exception as e:
        db.session.rollback()
        return jsonify({'success': False, 'error': str(e)}), 500


@app.route('/api/locataire/<int:locataire_id>/photo', methods=['POST'])
@login_required
def upload_photo(locataire_id):
    locataire = _get_locataire_for_user(locataire_id, current_user.id) or abort(404)

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    allowed_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
    if file and any(file.filename.lower().endswith(ext) for ext in allowed_extensions):
        filename = secure_filename(
            f"photo_{locataire_id}_{datetime.now().strftime('%Y%m%d%H%M%S')}.{file.filename.rsplit('.', 1)[1].lower()}")

        upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'photos')
        os.makedirs(upload_dir, exist_ok=True)

        filepath = os.path.join(upload_dir, filename)
        file.save(filepath)

        old_doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='photo').first()
        if old_doc:
            if os.path.exists(old_doc.chemin_fichier):
                os.remove(old_doc.chemin_fichier)
            db.session.delete(old_doc)

        doc = DocumentLocataire(
            locataire_id=locataire_id,
            type_document='photo',
            nom_fichier=filename,
            chemin_fichier=filepath
        )
        db.session.add(doc)
        db.session.commit()

        return jsonify({'success': True, 'id': doc.id})

    return jsonify({'success': False, 'error': 'Format non supporté (images uniquement)'}), 400


@app.route('/api/locataire/<int:locataire_id>/photo', methods=['GET'])
@login_required
def get_photo(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    doc = DocumentLocataire.query.filter_by(locataire_id=locataire_id, type_document='photo').first()
    if doc and os.path.exists(doc.chemin_fichier):
        return send_file(doc.chemin_fichier, as_attachment=False)
    return jsonify({'success': False, 'error': 'Photo non trouvée'}), 404


def _get_edl_context(locataire, type_etat, date_etat, bailleur_nom='', bailleur_adresse='', locataire_nom='',
                     releve_electricite='', releve_gaz='', releve_eau_froide='', releve_eau_chaude='', observations=''):
    """Construit le contexte commun pour les templates état des lieux (web et PDF)."""
    appartement = locataire.appartement
    bien = appartement.bien if appartement and appartement.bien else None

    type_str = str(type_etat or '').strip().lower()
    type_norm = 'sortie' if 'sort' in type_str else 'entree'
    date_formatee = date_etat.strftime('%d/%m/%Y') if isinstance(date_etat, (date, datetime)) else ''

    # Adresse du logement
    adresse_logement = ''
    if bien:
        adresse_logement = getattr(bien, 'adresse_complete', None) or getattr(bien, 'adresse', '') or ''

    # Bailleur depuis la source unique (SCI sinon propriétaire direct)
    bailleur = _get_bailleur_info(bien)
    if not bailleur_nom:
        bailleur_nom = bailleur.get('nom', '')
    if not bailleur_adresse:
        parts = [bailleur.get('adresse', ''), bailleur.get('code_postal', ''), bailleur.get('ville', '')]
        bailleur_adresse = ', '.join([p for p in parts if p])

    # Nom locataire depuis le modèle si non fourni
    if not locataire_nom:
        locataire_nom = locataire.nom_complet

    # Préremplissage strict: seule la date correspondant au type est renseignée.
    date_entree_val = ''
    date_sortie_val = ''
    if type_norm == 'entree':
        date_entree_val = date_formatee
    else:
        date_sortie_val = date_formatee

    return dict(
        type_etat=type_norm,
        type_entree_checked=(type_norm == 'entree'),
        type_sortie_checked=(type_norm == 'sortie'),
        date_entree=date_entree_val,
        date_sortie=date_sortie_val,
        adresse_logement=adresse_logement.strip(),
        bailleur_nom=bailleur_nom.strip(),
        bailleur_adresse=bailleur_adresse.strip(),
        locataire_nom=locataire_nom.strip(),
        locataire_nouvelle_adresse='',
        releve_electricite=releve_electricite or '',
        releve_gaz=releve_gaz or '',
        releve_eau_froide=releve_eau_froide or '',
        releve_eau_chaude=releve_eau_chaude or '',
        observations=observations or '',
        signature_date=''
    )


def _render_etat_des_lieux_template_html(locataire, type_etat, date_etat, **kwargs):
    ctx = _get_edl_context(locataire, type_etat, date_etat, **kwargs)
    return render_template('modals/etat_des_lieux_template.html', **ctx)


def _render_etat_des_lieux_pdf_html(locataire, type_etat, date_etat, **kwargs):
    """Rendu avec le template PDF dédié (compatible xhtml2pdf, pas de CSS modernes)."""
    ctx = _get_edl_context(locataire, type_etat, date_etat, **kwargs)
    return render_template('pdf/etat_des_lieux.html', **ctx)


@app.route('/api/locataire/<int:locataire_id>/etat-lieux', methods=['POST'])
@login_required
def create_etat_lieux(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    data = request.get_json(silent=True) or {}

    if not data.get('date_etat'):
        return jsonify({'success': False, 'error': 'Date de l\'état des lieux requise'}), 400

    raw_type = (data.get('type_etat') or '').strip().lower()
    if raw_type in ('entree', 'entrée'):
        type_etat = TypeEtatLieux.ENTREE
    elif raw_type in ('sortie',):
        type_etat = TypeEtatLieux.SORTIE
    else:
        return jsonify({'success': False, 'error': 'Type d\'état des lieux invalide'}), 400

    try:
        parsed_date = datetime.strptime(data['date_etat'], '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'success': False, 'error': 'Format de date invalide'}), 400

    etat = EtatDesLieux(
        locataire_id=locataire_id,
        type_etat=type_etat,
        date_etat=parsed_date,
        releve_electricite=data.get('releve_electricite'),
        releve_gaz=data.get('releve_gaz'),
        releve_eau_froide=data.get('releve_eau_froide'),
        releve_eau_chaude=data.get('releve_eau_chaude'),
        observations=data.get('observations')
    )
    db.session.add(etat)
    db.session.commit()
    return jsonify({'success': True, 'id': etat.id, 'pdf_generated': False})


@app.route('/api/locataire/<int:locataire_id>/etat-lieux/prefill-pdf', methods=['POST'])
@login_required
def prefill_etat_lieux_pdf(locataire_id):
    locataire = _get_locataire_for_user(locataire_id, current_user.id) or abort(404)

    data = request.get_json(silent=True) or {}
    raw_type = (data.get('type_etat') or 'entree').strip().lower()
    type_etat = 'entree' if raw_type in ('entree', 'entrée') else 'sortie'

    raw_date = data.get('date_etat')
    try:
        date_etat = datetime.strptime(raw_date, '%Y-%m-%d').date() if raw_date else date.today()
    except ValueError:
        return jsonify({'success': False, 'error': 'Format de date invalide'}), 400

    bailleur_nom = (data.get('bailleur_nom') or '').strip()
    bailleur_adresse = (data.get('bailleur_adresse') or '').strip()
    locataire_nom = (data.get('locataire_nom') or '').strip()

    drafts_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'drafts')
    os.makedirs(drafts_dir, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    filename = secure_filename(f"prefill_etat_lieux_{type_etat}_{locataire_id}_{timestamp}.pdf")
    filepath = os.path.join(drafts_dir, filename)

    kwargs = dict(locataire=locataire, type_etat=type_etat, date_etat=date_etat,
                  bailleur_nom=bailleur_nom, bailleur_adresse=bailleur_adresse,
                  locataire_nom=locataire_nom)
    html_rich = _render_etat_des_lieux_template_html(**kwargs)
    html_simple = _render_etat_des_lieux_pdf_html(**kwargs)
    success, error = html_to_pdf_strict_weasy(html_rich, html_simple, filepath)

    if not success:
        return jsonify({
            'success': False,
            'code': 'pdf_engine_unavailable',
            'retryable': True,
            'error': "Impossible de générer le PDF prérempli depuis le modèle.",
            'details': error
        }), 503

    historique = PrefillPdfHistorique(
        locataire_id=locataire.id,
        type_etat=type_etat,
        date_etat=date_etat,
        nom_fichier=filename,
        chemin_fichier=filepath
    )
    db.session.add(historique)
    db.session.commit()

    return jsonify({
        'success': True,
        'id': historique.id,
        'download_url': f'/api/etat-lieux/prefill/{historique.id}/download?inline=1',
        'filename': filename
    })


@app.route('/api/etat-lieux/prefill/<int:prefill_id>/download', methods=['GET'])
@login_required
def download_prefill_pdf(prefill_id):
    prefill = PrefillPdfHistorique.query.get_or_404(prefill_id)
    _get_locataire_for_user(prefill.locataire_id, current_user.id) or abort(404)

    if not prefill.chemin_fichier or not os.path.exists(prefill.chemin_fichier):
        return jsonify({'success': False, 'error': 'Fichier introuvable, regénérez le PDF'}), 404

    is_inline = request.args.get('inline') == '1'
    return send_file(prefill.chemin_fichier, mimetype='application/pdf' if is_inline else None, as_attachment=not is_inline, download_name=prefill.nom_fichier)


@app.route('/api/etat-lieux/prefill/<int:prefill_id>', methods=['DELETE'])
@login_required
def delete_prefill_pdf(prefill_id):
    prefill = PrefillPdfHistorique.query.get_or_404(prefill_id)
    _get_locataire_for_user(prefill.locataire_id, current_user.id) or abort(404)

    if prefill.chemin_fichier and os.path.exists(prefill.chemin_fichier):
        try:
            os.remove(prefill.chemin_fichier)
        except OSError:
            pass

    db.session.delete(prefill)
    db.session.commit()
    return jsonify({'success': True, 'message': 'PDF généré supprimé'})


@app.route('/api/locataire/<int:locataire_id>/etat-lieux/generate', methods=['POST'])
@login_required
def generate_etat_lieux_avance(locataire_id):
    locataire = _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    data = request.json

    etat = EtatDesLieux(
        locataire_id=locataire_id,
        type_etat=TypeEtatLieux.ENTREE if data['type_etat'] == 'Entrée' else TypeEtatLieux.SORTIE,
        date_etat=datetime.strptime(data['date_etat'], '%Y-%m-%d').date(),
        releve_electricite=data.get('releve_electricite'),
        releve_gaz=data.get('releve_gaz'),
        releve_eau_froide=data.get('releve_eau_froide'),
        releve_eau_chaude=data.get('releve_eau_chaude'),
        observations=data.get('observations')
    )
    db.session.add(etat)
    db.session.flush()

    try:
        kwargs = dict(
            locataire=locataire,
            type_etat=etat.type_etat.value,
            date_etat=etat.date_etat,
            bailleur_nom=(data.get('bailleur_nom') or ''),
            bailleur_adresse=(data.get('bailleur_adresse') or ''),
            locataire_nom=(data.get('locataire_nom') or '')
        )
        html_rich = _render_etat_des_lieux_template_html(**kwargs)
        html_simple = _render_etat_des_lieux_pdf_html(**kwargs)

        generated_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'generated')
        os.makedirs(generated_dir, exist_ok=True)

        type_str = secure_filename(etat.type_etat.value.lower()) or 'etat'
        timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
        safe_nom = secure_filename(f"{locataire.nom}_{locataire.prenom}") or f"loc_{locataire.id}"
        filename = f"etat_lieux_{type_str}_{safe_nom}_{timestamp}.pdf"
        filepath = os.path.join(generated_dir, filename)

        success, error = html_to_pdf_strict_weasy(html_rich, html_simple, filepath)

        if success:
            etat.chemin_fichier = filepath
            db.session.commit()
            return jsonify({
                'success': True,
                'id': etat.id,
                'pdf_generated': True,
                'download_url': f'/api/etat-lieux/{etat.id}/download?inline=1',
                'filename': filename
            })
        else:
            db.session.commit()
            return jsonify({'success': True, 'id': etat.id, 'pdf_generated': False, 'pdf_error': error})

    except Exception as e:
        db.session.commit()
        return jsonify({'success': True, 'id': etat.id, 'pdf_generated': False, 'pdf_error': str(e)})


@app.route('/api/locataire/<int:locataire_id>/etat-lieux/preview', methods=['GET'])
@login_required
def preview_etat_lieux(locataire_id):
    locataire = _get_locataire_for_user(locataire_id, current_user.id) or abort(404)

    return _render_etat_des_lieux_template_html(
        locataire=locataire,
        type_etat='entree',
        date_etat=date.today(),
        bailleur_nom='',
        bailleur_adresse='',
        locataire_nom=''
    )


@app.route('/api/locataire/<int:locataire_id>/etat-lieux/upload', methods=['POST'])
@login_required
def upload_etat_lieux(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    file = request.files['file']
    if file.filename == '':
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    type_etat = (request.form.get('type_etat', 'entree') or 'entree').strip().lower()
    date_etat = request.form.get('date_etat')

    if not date_etat:
        return jsonify({'success': False, 'error': 'Date requise'}), 400

    if type_etat not in ('entree', 'entrée', 'sortie'):
        return jsonify({'success': False, 'error': 'Type d\'état des lieux invalide'}), 400

    try:
        parsed_date = datetime.strptime(date_etat, '%Y-%m-%d').date()
    except ValueError:
        return jsonify({'success': False, 'error': 'Format de date invalide'}), 400

    is_valid, err_msg, file_bytes = validate_and_scan_pdf(file, max_size_mb=10)
    if not is_valid:
        return jsonify({'success': False, 'error': err_msg}), 400

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    filename = secure_filename(f"etat_lieux_{type_etat}_{locataire_id}_{timestamp}.pdf")

    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'uploaded')
    os.makedirs(upload_dir, exist_ok=True)

    filepath = os.path.join(upload_dir, filename)
    with open(filepath, 'wb') as f_out:
        f_out.write(file_bytes)

    etat = EtatDesLieux(
        locataire_id=locataire_id,
        type_etat=TypeEtatLieux.ENTREE if type_etat in ('entree', 'entrée') else TypeEtatLieux.SORTIE,
        date_etat=parsed_date,
        chemin_fichier=filepath
    )
    db.session.add(etat)
    db.session.commit()

    return jsonify({'success': True, 'id': etat.id, 'message': 'État des lieux uploadé avec succès'})


@app.route('/api/etat-lieux/<int:etat_id>/attach-pdf', methods=['POST'])
@login_required
def attach_pdf_to_etat(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    file = request.files['file']
    if not file or file.filename == '':
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    is_valid, err_msg, file_bytes = validate_and_scan_pdf(file, max_size_mb=10)
    if not is_valid:
        return jsonify({'success': False, 'error': err_msg}), 400

    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'attached')
    os.makedirs(upload_dir, exist_ok=True)

    timestamp = datetime.now().strftime('%Y%m%d%H%M%S')
    filename = secure_filename(f"etat_lieux_attache_{etat_id}_{timestamp}.pdf")
    filepath = os.path.join(upload_dir, filename)
    with open(filepath, 'wb') as f_out:
        f_out.write(file_bytes)

    if etat.chemin_fichier and os.path.exists(etat.chemin_fichier):
        try:
            os.remove(etat.chemin_fichier)
        except OSError:
            pass

    etat.chemin_fichier = filepath
    db.session.commit()

    return jsonify({'success': True, 'id': etat.id, 'message': 'PDF rattaché avec succès'})


@app.route('/api/locataire/<int:locataire_id>/etats-lieux', methods=['GET'])
@login_required
def get_etats_lieux(locataire_id):
    _get_locataire_for_user(locataire_id, current_user.id) or abort(404)
    etats = EtatDesLieux.query.filter_by(locataire_id=locataire_id).order_by(EtatDesLieux.created_at.desc()).all()

    result = []
    for etat in etats:
        result.append({
            'id': etat.id,
            'type_etat': etat.type_etat.value,
            'date_etat': etat.date_etat.strftime('%Y-%m-%d'),
            'has_file': etat.chemin_fichier is not None,
            'created_at': etat.created_at.strftime('%d/%m/%Y à %H:%M'),
            'source': 'generated' if etat.chemin_fichier and 'generated' in etat.chemin_fichier else 'uploaded'
        })

    return jsonify(result)


@app.route('/api/etat-lieux/<int:etat_id>/download', methods=['GET'])
@login_required
def download_etat_lieux(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if not etat.chemin_fichier or not os.path.exists(etat.chemin_fichier):
        return jsonify({'success': False, 'error': 'Fichier non trouvé'}), 404

    type_str = etat.type_etat.value.lower()
    date_str = etat.date_etat.strftime('%Y%m%d')
    locataire = etat.locataire
    nom_fichier = f"etat_lieux_{type_str}_{locataire.nom}_{date_str}.pdf"

    is_inline = request.args.get('inline') == '1'
    return send_file(etat.chemin_fichier, mimetype='application/pdf' if is_inline else None, as_attachment=not is_inline, download_name=nom_fichier)


@app.route('/api/etat-lieux/<int:etat_id>', methods=['DELETE'])
@login_required
def delete_etat_lieux(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if etat.chemin_fichier and os.path.exists(etat.chemin_fichier):
        try:
            os.remove(etat.chemin_fichier)
        except OSError:
            pass

    db.session.delete(etat)
    db.session.commit()

    return jsonify({'success': True, 'message': 'État des lieux supprimé'})


@app.route('/api/etat-lieux/<int:etat_id>/pdf')
@login_required
def pdf_etat_lieux(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    locataire = etat.locataire
    return _render_etat_des_lieux_template_html(
        locataire=locataire,
        type_etat=etat.type_etat.value,
        date_etat=etat.date_etat,
        releve_electricite=etat.releve_electricite,
        releve_gaz=etat.releve_gaz,
        releve_eau_froide=etat.releve_eau_froide,
        releve_eau_chaude=etat.releve_eau_chaude,
        observations=etat.observations
    )


@app.route('/api/etat-lieux/<int:etat_id>/photos', methods=['POST'])
@login_required
def upload_photos_etat_lieux(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if 'files' not in request.files and 'file' not in request.files:
        return jsonify({'success': False, 'error': 'Aucun fichier'}), 400

    files = request.files.getlist('files') or [request.files.get('file')]
    files = [f for f in files if f and f.filename]

    if not files:
        return jsonify({'success': False, 'error': 'Aucun fichier sélectionné'}), 400

    allowed_extensions = {'.jpg', '.jpeg', '.png', '.gif', '.webp'}
    uploaded = []
    errors = []

    upload_dir = os.path.join(app.config['UPLOAD_FOLDER'], 'etats_lieux', 'photos', str(etat_id))
    os.makedirs(upload_dir, exist_ok=True)

    descriptions = request.form.getlist('descriptions') or []

    for i, file in enumerate(files):
        if not any(file.filename.lower().endswith(ext) for ext in allowed_extensions):
            errors.append(f"Format non supporté: {file.filename}")
            continue

        timestamp = datetime.now().strftime('%Y%m%d%H%M%S%f')
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = secure_filename(f"photo_{etat_id}_{timestamp}.{ext}")
        filepath = os.path.join(upload_dir, filename)

        file.save(filepath)

        description = descriptions[i] if i < len(descriptions) else None
        photo = PhotoEtatLieux(
            etat_lieux_id=etat_id,
            nom_fichier=filename,
            chemin_fichier=filepath,
            description=description
        )
        db.session.add(photo)
        uploaded.append({'filename': filename, 'description': description})

    db.session.commit()

    return jsonify({
        'success': len(uploaded) > 0,
        'uploaded': uploaded,
        'errors': errors,
        'count': len(uploaded)
    })


@app.route('/api/etat-lieux/<int:etat_id>/photos', methods=['GET'])
@login_required
def get_photos_etat_lieux(etat_id):
    etat = EtatDesLieux.query.get_or_404(etat_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    photos = PhotoEtatLieux.query.filter_by(etat_lieux_id=etat_id).order_by(PhotoEtatLieux.created_at.asc()).all()

    result = []
    for photo in photos:
        result.append({
            'id': photo.id,
            'nom_fichier': photo.nom_fichier,
            'description': photo.description,
            'url': f'/api/etat-lieux/photo/{photo.id}',
            'created_at': photo.created_at.strftime('%d/%m/%Y à %H:%M')
        })

    return jsonify(result)


@app.route('/api/etat-lieux/photo/<int:photo_id>', methods=['GET'])
@login_required
def get_photo_etat_lieux(photo_id):
    photo = PhotoEtatLieux.query.get_or_404(photo_id)
    etat = EtatDesLieux.query.get_or_404(photo.etat_lieux_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if not os.path.exists(photo.chemin_fichier):
        return jsonify({'success': False, 'error': 'Fichier non trouvé'}), 404

    return send_file(photo.chemin_fichier, as_attachment=False)


@app.route('/api/etat-lieux/photo/<int:photo_id>', methods=['DELETE'])
@login_required
def delete_photo_etat_lieux(photo_id):
    photo = PhotoEtatLieux.query.get_or_404(photo_id)
    etat = EtatDesLieux.query.get_or_404(photo.etat_lieux_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    if os.path.exists(photo.chemin_fichier):
        try:
            os.remove(photo.chemin_fichier)
        except OSError:
            pass

    db.session.delete(photo)
    db.session.commit()

    return jsonify({'success': True, 'message': 'Photo supprimée'})


@app.route('/api/etat-lieux/photo/<int:photo_id>', methods=['PUT'])
@login_required
def update_photo_etat_lieux(photo_id):
    photo = PhotoEtatLieux.query.get_or_404(photo_id)
    etat = EtatDesLieux.query.get_or_404(photo.etat_lieux_id)
    _get_locataire_for_user(etat.locataire_id, current_user.id) or abort(404)

    data = request.json

    if 'description' in data:
        photo.description = data['description']

    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/paiement', methods=['POST'])
@login_required
def create_paiement():
    data = request.json
    _get_locataire_for_user(data['locataire_id'], current_user.id) or abort(404)

    paiement = Paiement.query.filter_by(
        locataire_id=data['locataire_id'],
        mois=data['mois'],
        annee=data['annee']
    ).first()

    nouveau_montant = Decimal(str(data['montant_paye']))
    add_to_existing = data.get('add_to_existing', False)

    if paiement:
        if add_to_existing:
            paiement.montant_paye = Decimal(str(paiement.montant_paye or 0)) + nouveau_montant
        else:
            paiement.montant_paye = nouveau_montant
        paiement.date_paiement = datetime.strptime(data['date_paiement'], '%Y-%m-%d').date() if data.get(
            'date_paiement') else paiement.date_paiement
        paiement.mode_paiement = data.get('mode_paiement') or paiement.mode_paiement
    else:
        paiement = Paiement(
            locataire_id=data['locataire_id'],
            mois=data['mois'],
            annee=data['annee'],
            montant_paye=nouveau_montant,
            date_paiement=datetime.strptime(data['date_paiement'], '%Y-%m-%d').date() if data.get(
                'date_paiement') else None,
            mode_paiement=data.get('mode_paiement'),
            notes="Paiement créé via quittance"
        )
        db.session.add(paiement)

    db.session.commit()
    return jsonify({
        'success': True,
        'id': paiement.id,
        'montant_total': float(paiement.montant_paye),
        'reste_a_payer': float(paiement.reste_a_payer)
    })


@app.route('/api/paiement/<int:paiement_id>', methods=['DELETE'])
@login_required
def delete_paiement(paiement_id):
    paiement = Paiement.query.get_or_404(paiement_id)
    _get_locataire_for_user(paiement.locataire_id, current_user.id) or abort(404)
    db.session.delete(paiement)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/appel-loyer', methods=['POST'])
@login_required
def create_appel_loyer():
    data = request.json
    locataire = _get_locataire_for_user(data['locataire_id'], current_user.id) or abort(404)

    mois = int(data['mois'])
    annee = int(data['annee'])

    arrieres = locataire.get_arrieres(mois, annee)

    appel = AppelLoyer(
        locataire_id=data['locataire_id'],
        mois=mois,
        annee=annee,
        loyer_hc=Decimal(str(data.get('loyer_hc', locataire.loyer_actuel or 0))),
        charges=Decimal(str(data.get('charges', locataire.charges_actuelles or 0))),
        arrieres=arrieres,
        date_echeance=datetime.strptime(data['date_echeance'], '%Y-%m-%d').date() if data.get('date_echeance') else None
    )
    db.session.add(appel)
    db.session.commit()

    _generate_appel_pdf_file(appel, force_regenerate=True)

    return jsonify({'success': True, 'id': appel.id, 'arrieres': float(arrieres)})


@app.route('/api/appel-loyer/<int:appel_id>/pdf')
@login_required
def pdf_appel_loyer(appel_id):
    appel = AppelLoyer.query.get_or_404(appel_id)
    _get_locataire_for_user(appel.locataire_id, current_user.id) or abort(404)

    pdf_path, pdf_error = _generate_appel_pdf_file(appel, force_regenerate=True)
    if pdf_path and os.path.exists(pdf_path):
        return send_file(pdf_path, mimetype='application/pdf')

    locataire = appel.locataire
    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    bailleur = _get_bailleur_info(bien)

    return render_template('pdf/appel_loyer.html',
                           appel=appel,
                           locataire=locataire,
                           appartement=appartement,
                           bien=bien,
                           sci=sci,
                           bailleur_nom=bailleur['nom'],
                           bailleur_adresse=bailleur['adresse'],
                           bailleur_code_postal=bailleur['code_postal'],
                           bailleur_ville=bailleur['ville'],
                           bailleur_siret=bailleur['siret'],
                           mois_fr=MOIS_FR)


@app.route('/api/appel-loyer/<int:appel_id>', methods=['DELETE'])
@login_required
def delete_appel_loyer(appel_id):
    appel = AppelLoyer.query.get_or_404(appel_id)
    _get_locataire_for_user(appel.locataire_id, current_user.id) or abort(404)

    db.session.delete(appel)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/quittance', methods=['POST'])
@login_required
def create_quittance():
    data = request.json
    locataire = _get_locataire_for_user(data['locataire_id'], current_user.id) or abort(404)

    mois = int(data['mois'])
    annee = int(data['annee'])

    montant_paye = Decimal(str(data['montant_paye']))
    loyer_hc = Decimal(str(data.get('loyer_hc', locataire.loyer_actuel or 0)))
    charges = Decimal(str(data.get('charges', locataire.charges_actuelles or 0)))
    total_attendu = loyer_hc + charges
    date_paiement = datetime.strptime(data['date_paiement'], '%Y-%m-%d').date() if data.get(
        'date_paiement') else date.today()

    if montant_paye < total_attendu:
        return jsonify({
            'success': False,
            'error': f"Impossible de générer la quittance : le montant payé ({float(montant_paye):.2f} €) est inférieur au loyer dû ({float(total_attendu):.2f} €)"
        }), 400

    existing_quittance = Quittance.query.filter_by(
        locataire_id=data['locataire_id'],
        mois=mois,
        annee=annee
    ).first()

    if existing_quittance:
        return jsonify({
            'success': False,
            'error': f"Une quittance existe déjà pour {MOIS_FR[mois]} {annee}"
        }), 400

    paiement = Paiement.query.filter_by(
        locataire_id=data['locataire_id'],
        mois=mois,
        annee=annee
    ).first()

    if paiement:
        paiement.montant_paye = montant_paye
        paiement.date_paiement = date_paiement
        paiement.mode_paiement = data.get('mode_paiement', paiement.mode_paiement)
    else:
        paiement = Paiement(
            locataire_id=data['locataire_id'],
            mois=mois,
            annee=annee,
            montant_paye=montant_paye,
            date_paiement=date_paiement,
            mode_paiement=data.get('mode_paiement'),
            notes="Paiement créé via quittance"
        )
        db.session.add(paiement)

    quittance = Quittance(
        locataire_id=data['locataire_id'],
        mois=mois,
        annee=annee,
        loyer_hc=loyer_hc,
        charges=charges,
        montant_paye=montant_paye,
        public_ref=_generate_quittance_public_ref(),
        date_paiement=date_paiement
    )

    while Quittance.query.filter_by(public_ref=quittance.public_ref).first() is not None:
        quittance.public_ref = _generate_quittance_public_ref()

    db.session.add(quittance)
    db.session.commit()


    _generate_quittance_pdf_file(quittance, force_regenerate=True)

    return jsonify({
        'success': True,
        'id': quittance.id,
        'paiement_id': paiement.id,
        'message': 'Quittance créée et paiement enregistré dans le compte locatif'
    })


@app.route('/api/quittance/<int:quittance_id>/pdf')
@login_required
def pdf_quittance(quittance_id):
    quittance = Quittance.query.get_or_404(quittance_id)
    _get_locataire_for_user(quittance.locataire_id, current_user.id) or abort(404)

    pdf_path, pdf_error = _generate_quittance_pdf_file(quittance, force_regenerate=True)
    if pdf_path and os.path.exists(pdf_path):
        return send_file(pdf_path, mimetype='application/pdf')

    return render_template('pdf/quittance.html', **_build_quittance_pdf_context(quittance))


@app.route('/quittance/document/<string:public_ref>/pdf')
def pdf_quittance_public(public_ref):
    quittance = Quittance.query.filter_by(public_ref=public_ref).first_or_404()
    pdf_path, pdf_error = _generate_quittance_pdf_file(quittance, force_regenerate=False)
    if pdf_path and os.path.exists(pdf_path):
        return send_file(pdf_path, mimetype='application/pdf')

    return render_template('pdf/quittance.html', **_build_quittance_pdf_context(quittance))


@app.route('/api/quittance/<int:quittance_id>/verify', methods=['GET'])
@login_required
def verify_quittance_integrity(quittance_id):
    quittance = Quittance.query.get_or_404(quittance_id)
    _get_locataire_for_user(quittance.locataire_id, current_user.id) or abort(404)

    return redirect(url_for('verify_quittance_page', public_ref=quittance.public_ref))


@app.route('/quittance/verification/<string:public_ref>', methods=['GET'])
def verify_quittance_page(public_ref):
    quittance = Quittance.query.filter_by(public_ref=public_ref).first_or_404()
    signature_data_url, signature_hash = _load_quittance_signature_data(quittance.id)
    verification_id, integrity_hash = _quittance_integrity_payload(quittance, signature_hash=signature_hash or '')
    locataire = quittance.locataire
    appartement = locataire.appartement if locataire else None
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    generated_at = datetime.now().strftime('%d/%m/%Y à %H:%M')

    return render_template(
        'quittance_verification.html',
        quittance=quittance,
        locataire=locataire,
        appartement=appartement,
        bien=bien,
        sci=sci,
        verification_id=verification_id,
        integrity_hash=integrity_hash,
        signature_present=bool(signature_data_url),
        generated_at=generated_at,
        logiciel='BAYBAY',
        statut_validation='VALIDEE'
    )


@app.route('/api/quittance/<int:quittance_id>', methods=['DELETE'])
@login_required
def delete_quittance(quittance_id):
    quittance = Quittance.query.get_or_404(quittance_id)
    _get_locataire_for_user(quittance.locataire_id, current_user.id) or abort(404)

    db.session.delete(quittance)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/quittance/<int:quittance_id>/envoyer', methods=['POST'])
@login_required
def envoyer_quittance_email(quittance_id):
    data = request.get_json(silent=True) or {}
    quittance = Quittance.query.get_or_404(quittance_id)
    _get_locataire_for_user(quittance.locataire_id, current_user.id) or abort(404)

    locataire = quittance.locataire
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    if not config:
        return jsonify({'success': False, 'message': 'Configuration email non définie'}), 400

    if not locataire.email:
        return jsonify({'success': False, 'message': 'Le locataire n\'a pas d\'adresse email'}), 400

    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None

    include_pdf = _as_bool(data.get('include_pdf'), default=True)
    pdf_path = None
    if include_pdf:
        pdf_path, pdf_error = _generate_quittance_pdf_file(quittance, force_regenerate=True)
        if not pdf_path:
            return jsonify({'success': False, 'error': f'Erreur génération PDF: {pdf_error}'}), 500

    modele_email = (data.get('modele_email') or 'standard').strip().lower()
    sujet, corps = _build_email_quittance(locataire, quittance, sci=sci, modele_email=modele_email)
    if (data.get('sujet') or '').strip():
        sujet = data.get('sujet').strip()
    if (data.get('corps') or '').strip():
        corps = data.get('corps').strip()

    email_context = _build_email_variable_context(locataire=locataire, quittance=quittance, sci=sci, config=config)
    sujet = _render_email_template(sujet, email_context)
    corps = _render_email_template(corps, email_context)

    success, message = envoyer_email(
        config.email_expediteur,
        config.mot_de_passe,
        locataire.email,
        sujet,
        corps,
        piece_jointe=pdf_path if include_pdf else None,
        serveur=config.serveur_smtp,
        port=config.port_smtp,
        use_tls=bool(config.use_tls)
    )

    if success:
        message = 'Quittance envoyée par email'
        if include_pdf:
            message += ' avec PDF joint'
        return jsonify({'success': True, 'message': message})
    return jsonify({'success': False, 'error': message}), 500


@app.route('/api/quittance/<int:quittance_id>/preview-email', methods=['POST'])
@login_required
def preview_quittance_email(quittance_id):
    data = request.get_json(silent=True) or {}
    quittance = Quittance.query.get_or_404(quittance_id)
    locataire = _get_locataire_for_user(quittance.locataire_id, current_user.id) or abort(404)
    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    modele_email = _normalize_modele_email(data.get('modele_email'))
    sujet, corps = _build_email_quittance(locataire, quittance, sci=sci, modele_email=modele_email)
    if (data.get('sujet') or '').strip():
        sujet = data.get('sujet').strip()
    if (data.get('corps') or '').strip():
        corps = data.get('corps').strip()

    email_context = _build_email_variable_context(locataire=locataire, quittance=quittance, sci=sci, config=config)
    return jsonify(_render_email_preview_payload(sujet, corps, email_context))


@app.route('/api/config-email', methods=['POST'])
@login_required
def save_config_email():
    data = request.json
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    email_expediteur = data.get('email_expediteur') or data.get('email_address')
    mot_de_passe = data.get('mot_de_passe') or data.get('email_password')
    serveur_smtp = data.get('serveur_smtp') or data.get('smtp_server') or 'smtp.gmail.com'
    port_smtp = int(data.get('port_smtp') or data.get('smtp_port') or 587)

    if not email_expediteur or not mot_de_passe:
        return jsonify({'success': False, 'message': 'Email expéditeur et mot de passe obligatoires'}), 400

    clear_signature = _as_bool(data.get('clear_signature'), default=False)
    signature_data = (data.get('signature_data') or '').strip()

    if config:
        config.email_expediteur = email_expediteur
        config.mot_de_passe = encrypt_smtp_password(mot_de_passe)
        config.serveur_smtp = serveur_smtp
        config.port_smtp = port_smtp
        config.use_tls = data.get('use_tls', True)
    else:
        config = ConfigEmail(
            user_id=current_user.id,
            email_expediteur=email_expediteur,
            mot_de_passe=encrypt_smtp_password(mot_de_passe),
            serveur_smtp=serveur_smtp,
            port_smtp=port_smtp,
            use_tls=data.get('use_tls', True)
        )
        db.session.add(config)

    if clear_signature:
        _clear_decorative_signature_data(config)
    elif signature_data:
        saved, signature_error = _save_decorative_signature_data(config, signature_data)
        if not saved:
            return jsonify({'success': False, 'message': signature_error or 'Signature décorative invalide'}), 400

    db.session.commit()

    return jsonify({'success': True})


@app.route('/api/test-email', methods=['POST'])
@login_required
def test_email():
    try:
        data = request.get_json(silent=True) or {}

        email_expediteur = data.get('email_expediteur') or data.get('email_address')
        mot_de_passe = data.get('mot_de_passe') or data.get('email_password')
        serveur_smtp = data.get('serveur_smtp') or data.get('smtp_server') or 'smtp.gmail.com'
        email_test = data.get('email_test') or email_expediteur
        modele_email = _normalize_modele_email(data.get('modele_email'))

        port_value = data.get('port_smtp') or data.get('smtp_port') or 587
        try:
            port_smtp = int(port_value)
        except (TypeError, ValueError):
            return jsonify({'success': False, 'message': f'Port SMTP invalide: {port_value}'}), 400

        use_tls_raw = data.get('use_tls', True)
        if isinstance(use_tls_raw, str):
            use_tls = use_tls_raw.strip().lower() in ('1', 'true', 'yes', 'on')
        else:
            use_tls = bool(use_tls_raw)

        if not email_expediteur or not mot_de_passe:
            return jsonify({'success': False, 'message': 'Email expéditeur et mot de passe obligatoires'}), 400

        sujet, corps = _build_email_test(modele_email)
        if (data.get('sujet') or '').strip():
            sujet = data.get('sujet').strip()
        if (data.get('corps') or '').strip():
            corps = data.get('corps').strip()

        config_context = SimpleNamespace(email_expediteur=email_expediteur)
        email_context = _build_email_variable_context(config=config_context)
        sujet = _render_email_template(sujet, email_context)
        corps = _render_email_template(corps, email_context)

        success, message = envoyer_email(
            email_expediteur,
            mot_de_passe,
            email_test,
            sujet,
            corps,
            serveur=serveur_smtp,
            port=port_smtp,
            use_tls=use_tls
        )

        if success:
            return jsonify({'success': True, 'message': message}), 200
        return jsonify({'success': False, 'message': message}), 400
    except Exception as e:
        return jsonify({'success': False, 'message': f'Erreur interne test email: {str(e)}'}), 500


@app.route('/api/programmation-appel', methods=['POST'])
@login_required
def create_programmation_appel():
    data = request.get_json(silent=True) or {}

    locataires_ids = data.get('locataires_ids', [])
    loc_id = data.get('locataire_id')
    if loc_id and not locataires_ids:
        locataires_ids = [int(loc_id)]

    if isinstance(locataires_ids, list):
        validated_ids = []
        for raw_lid in locataires_ids:
            try:
                lid = int(raw_lid)
            except (TypeError, ValueError):
                continue
            if _get_locataire_for_user(lid, current_user.id):
                validated_ids.append(lid)
        locataires_ids_json = json.dumps(validated_ids)
    else:
        locataires_ids_json = json.dumps([])

    date_envoi_str = data.get('date_envoi')
    heure_envoi = data.get('heure_envoi', '09:00')
    if not date_envoi_str:
        tomorrow = datetime.now() + timedelta(days=1)
        date_envoi_str = tomorrow.strftime('%Y-%m-%d')

    date_envoi = datetime.strptime(f"{date_envoi_str} {heure_envoi}", '%Y-%m-%d %H:%M')

    prog = ProgrammationAppel(
        user_id=current_user.id,
        mois=int(data.get('mois', datetime.now().month)),
        annee=int(data.get('annee', datetime.now().year)),
        date_envoi=date_envoi,
        tous_locataires=bool(data.get('tous_locataires', False)),
        locataires_ids=locataires_ids_json,
        recurrent=bool(data.get('recurrent', False)),
        email_expediteur=data.get('email_expediteur') or None,
        sujet=data.get('sujet') or None,
        statut='en_attente'
    )
    db.session.add(prog)
    db.session.commit()
    return jsonify({'success': True, 'id': prog.id})


@app.route('/api/programmation-appel/<int:prog_id>', methods=['DELETE'])
@login_required
def delete_programmation_appel(prog_id):
    prog = ProgrammationAppel.query.filter_by(id=prog_id, user_id=current_user.id).first_or_404()
    db.session.delete(prog)
    db.session.commit()
    return jsonify({'success': True})


@app.route('/api/programmation-appel/<int:prog_id>/send', methods=['POST'])
@login_required
def send_programmation_now(prog_id):
    prog = ProgrammationAppel.query.filter_by(id=prog_id, user_id=current_user.id).first_or_404()
    data = request.get_json(silent=True) or {}
    locataires = prog.get_locataires()
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    if not config:
        return jsonify({'success': False, 'message': 'Configuration email non définie'}), 400

    if not locataires:
        return jsonify({'success': False, 'message': 'Aucun locataire trouvé pour cette programmation'}), 400

    mois = prog.mois
    annee = prog.annee
    include_pdf = _as_bool(data.get('include_pdf'), default=True)

    resultats = []
    echecs = []

    for locataire in locataires:
        loc_validation = _get_locataire_for_user(locataire.id, current_user.id)
        if not loc_validation:
            continue

        if not locataire.email:
            echecs.append(f"Pas d'email pour {locataire.nom_complet}")
            continue

        if not locataire.appartement:
            echecs.append(f"Pas d'appartement pour {locataire.nom_complet}")
            continue

        appel = AppelLoyer.query.filter_by(
            locataire_id=locataire.id,
            mois=mois,
            annee=annee
        ).first()

        if not appel:
            arrieres = locataire.get_arrieres(mois, annee)
            appel = AppelLoyer(
                locataire_id=locataire.id,
                mois=mois,
                annee=annee,
                loyer_hc=locataire.loyer_actuel or Decimal('0.00'),
                charges=locataire.charges_actuelles or Decimal('0.00'),
                arrieres=arrieres,
                date_echeance=date(annee, mois, 5)
            )
            db.session.add(appel)
            db.session.commit()

        pdf_path = None
        if include_pdf:
            pdf_path, pdf_error = _generate_appel_pdf_file(appel, force_regenerate=True)
            if not pdf_path:
                echecs.append(f"Erreur PDF pour {locataire.nom_complet}: {pdf_error}")
                continue

        appartement = locataire.appartement
        bien = appartement.bien if appartement else None
        sci = bien.sci if bien else None

        modele_email = _normalize_modele_email(data.get('modele_email'))
        sujet, corps = _build_email_appel(locataire, appel, sci=sci, modele_email=modele_email)
        if (data.get('sujet') or '').strip():
            sujet = data.get('sujet').strip()
        elif (prog.sujet or '').strip():
            sujet = prog.sujet.strip()
        if (data.get('corps') or '').strip():
            corps = data.get('corps').strip()

        email_context = _build_email_variable_context(locataire=locataire, appel=appel, sci=sci, config=config)
        sujet = _render_email_template(sujet, email_context)
        corps = _render_email_template(corps, email_context)

        success, message = envoyer_email(
            prog.email_expediteur or config.email_expediteur,
            config.mot_de_passe,
            locataire.email,
            sujet,
            corps,
            piece_jointe=pdf_path if include_pdf else None,
            serveur=config.serveur_smtp,
            port=config.port_smtp,
            use_tls=bool(config.use_tls)
        )

        if success:
            resultats.append(f"Email envoyé à {locataire.nom_complet}")
        else:
            echecs.append(f"Erreur pour {locataire.nom_complet}: {message}")

    if echecs and not resultats:
        prog.statut = 'erreur'
        message_final = f"Tous les envois ont échoué: {'; '.join(echecs)}"
    elif echecs:
        prog.statut = 'partiel'
        message_final = f"Envois partiels. Succès: {len(resultats)}, Échecs: {len(echecs)}"
    else:
        prog.statut = 'envoye'
        message_final = f"Tous les emails envoyés avec succès ({len(resultats)} destinataires)"

    recurrence_created = False
    if prog.recurrent and len(resultats) > 0:
        next_mois, next_annee, next_date_envoi = _compute_next_month_schedule(prog.date_envoi, mois, annee)

        existing_next = ProgrammationAppel.query.filter_by(
            user_id=prog.user_id,
            mois=next_mois,
            annee=next_annee,
            tous_locataires=prog.tous_locataires,
            locataires_ids=prog.locataires_ids,
            recurrent=True,
            statut='en_attente'
        ).first()

        if not existing_next:
            next_prog = ProgrammationAppel(
                user_id=prog.user_id,
                mois=next_mois,
                annee=next_annee,
                date_envoi=next_date_envoi,
                tous_locataires=prog.tous_locataires,
                locataires_ids=prog.locataires_ids,
                recurrent=True,
                email_expediteur=prog.email_expediteur,
                sujet=prog.sujet,
                statut='en_attente'
            )
            db.session.add(next_prog)
            recurrence_created = True

    prog.date_envoi = datetime.now()
    db.session.commit()

    if recurrence_created:
        message_final += " | Récurrence mensuelle reprogrammée pour le mois suivant"

    return jsonify({
        'success': len(resultats) > 0,
        'message': message_final,
        'details': {
            'succes': resultats,
            'echecs': echecs
        }
    })


@app.route('/api/programmation-appel/<int:prog_id>/preview-email', methods=['POST'])
@login_required
def preview_programmation_email(prog_id):
    data = request.get_json(silent=True) or {}
    prog = ProgrammationAppel.query.filter_by(id=prog_id, user_id=current_user.id).first_or_404()
    locataires = [l for l in prog.get_locataires() if _get_locataire_for_user(l.id, current_user.id)]

    if not locataires:
        return jsonify({'success': False, 'message': 'Aucun locataire trouvé pour cette programmation'}), 400

    locataire = locataires[0]
    if not locataire.appartement:
        return jsonify({'success': False, 'message': 'Le locataire sélectionné n\'a pas d\'appartement'}), 400

    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    mois = prog.mois
    annee = prog.annee
    appel = AppelLoyer.query.filter_by(locataire_id=locataire.id, mois=mois, annee=annee).first()

    if not appel:
        # Apercu sans mutation en base de donnees
        arrieres = locataire.get_arrieres(mois, annee)
        appel = AppelLoyer(
            locataire_id=locataire.id,
            mois=mois,
            annee=annee,
            loyer_hc=locataire.loyer_actuel or Decimal('0.00'),
            charges=locataire.charges_actuelles or Decimal('0.00'),
            arrieres=arrieres,
            date_echeance=date(annee, mois, 5)
        )

    modele_email = _normalize_modele_email(data.get('modele_email'))
    sujet, corps = _build_email_appel(locataire, appel, sci=sci, modele_email=modele_email)
    if (data.get('sujet') or '').strip():
        sujet = data.get('sujet').strip()
    if (data.get('corps') or '').strip():
        corps = data.get('corps').strip()

    email_context = _build_email_variable_context(locataire=locataire, appel=appel, sci=sci, config=config)
    return jsonify(_render_email_preview_payload(sujet, corps, email_context))


@app.route('/api/programmation-appel/<int:prog_id>/linked-pdf', methods=['GET'])
@login_required
def linked_programmation_pdf(prog_id):
    prog = ProgrammationAppel.query.filter_by(id=prog_id, user_id=current_user.id).first_or_404()
    locataires = [l for l in prog.get_locataires() if _get_locataire_for_user(l.id, current_user.id)]

    if not locataires:
        return jsonify({'success': False, 'message': 'Aucun locataire trouvé pour cette programmation'}), 400

    locataire = locataires[0]
    appel = AppelLoyer.query.filter_by(
        locataire_id=locataire.id,
        mois=prog.mois,
        annee=prog.annee
    ).first()

    if not appel:
        arrieres = locataire.get_arrieres(prog.mois, prog.annee)
        appel = AppelLoyer(
            locataire_id=locataire.id,
            mois=prog.mois,
            annee=prog.annee,
            loyer_hc=locataire.loyer_actuel or Decimal('0.00'),
            charges=locataire.charges_actuelles or Decimal('0.00'),
            arrieres=arrieres,
            date_echeance=date(prog.annee, prog.mois, 5)
        )
        db.session.add(appel)
        db.session.commit()

    return jsonify({'success': True, 'pdf_url': f'/api/appel-loyer/{appel.id}/pdf'})


@app.route('/api/appel-loyer/<int:appel_id>/envoyer', methods=['POST'])
@login_required
def envoyer_appel_email(appel_id):
    data = request.get_json(silent=True) or {}
    appel = AppelLoyer.query.get_or_404(appel_id)
    _get_locataire_for_user(appel.locataire_id, current_user.id) or abort(404)

    locataire = appel.locataire
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    if not config:
        return jsonify({'success': False, 'error': 'Configuration email non définie'}), 400

    if not locataire.email:
        return jsonify({'success': False, 'error': 'Le locataire n\'a pas d\'adresse email'}), 400

    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None

    include_pdf = _as_bool(data.get('include_pdf'), default=True)
    pdf_path = None
    if include_pdf:
        pdf_path, pdf_error = _generate_appel_pdf_file(appel, force_regenerate=True)
        if not pdf_path:
            return jsonify({'success': False, 'error': f'Erreur génération PDF: {pdf_error}'}), 500

    modele_email = (data.get('modele_email') or 'standard').strip().lower()
    sujet, corps = _build_email_appel(locataire, appel, sci=sci, modele_email=modele_email)
    if (data.get('sujet') or '').strip():
        sujet = data.get('sujet').strip()
    if (data.get('corps') or '').strip():
        corps = data.get('corps').strip()

    email_context = _build_email_variable_context(locataire=locataire, appel=appel, sci=sci, config=config)
    sujet = _render_email_template(sujet, email_context)
    corps = _render_email_template(corps, email_context)

    success, message = envoyer_email(
        config.email_expediteur,
        config.mot_de_passe,
        locataire.email,
        sujet,
        corps,
        piece_jointe=pdf_path if include_pdf else None,
        serveur=config.serveur_smtp,
        port=config.port_smtp,
        use_tls=bool(config.use_tls)
    )

    if success:
        message = 'Appel de loyer envoyé par email'
        if include_pdf:
            message += ' avec PDF joint'
        return jsonify({'success': True, 'message': message})
    return jsonify({'success': False, 'error': message}), 500


@app.route('/api/appel-loyer/<int:appel_id>/preview-email', methods=['POST'])
@login_required
def preview_appel_email(appel_id):
    data = request.get_json(silent=True) or {}
    appel = AppelLoyer.query.get_or_404(appel_id)
    locataire = _get_locataire_for_user(appel.locataire_id, current_user.id) or abort(404)
    appartement = locataire.appartement
    bien = appartement.bien if appartement else None
    sci = bien.sci if bien else None
    config = ConfigEmail.query.filter_by(user_id=current_user.id).first()

    modele_email = _normalize_modele_email(data.get('modele_email'))
    sujet, corps = _build_email_appel(locataire, appel, sci=sci, modele_email=modele_email)
    if (data.get('sujet') or '').strip():
        sujet = data.get('sujet').strip()
    if (data.get('corps') or '').strip():
        corps = data.get('corps').strip()

    email_context = _build_email_variable_context(locataire=locataire, appel=appel, sci=sci, config=config)
    return jsonify(_render_email_preview_payload(sujet, corps, email_context))


@app.route('/api/generate-all-appels', methods=['POST'])
@login_required
def generate_all_appels():
    locs_sci = Locataire.query.join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locs_direct = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locataires = list({loc.id: loc for loc in locs_sci + locs_direct}.values())
    mois = date.today().month
    annee = date.today().year
    count = 0
    created_appels = []

    for loc in locataires:
        if loc.appartement:
            existing = AppelLoyer.query.filter_by(
                locataire_id=loc.id,
                mois=mois,
                annee=annee
            ).first()

            if not existing:
                arrieres = loc.get_arrieres(mois, annee)

                appel = AppelLoyer(
                    locataire_id=loc.id,
                    mois=mois,
                    annee=annee,
                    loyer_hc=loc.loyer_actuel or Decimal('0.00'),
                    charges=loc.charges_actuelles or Decimal('0.00'),
                    arrieres=arrieres,
                    date_echeance=date(annee, mois, 5)
                )
                db.session.add(appel)
                created_appels.append(appel)
                count += 1

    db.session.commit()

    for appel in created_appels:
        _generate_appel_pdf_file(appel, force_regenerate=True)

    return jsonify({'success': True, 'count': count})


@app.route('/api/generate-all-quittances', methods=['POST'])
@login_required
def generate_all_quittances():
    locs_sci = Locataire.query.join(Appartement).join(BienImmobilier).join(SCI).filter(
        SCI.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locs_direct = Locataire.query.join(Appartement).join(BienImmobilier).filter(
        BienImmobilier.user_id == current_user.id, Locataire.statut == StatutLocataire.ACTIF).all()
    locataires = list({loc.id: loc for loc in locs_sci + locs_direct}.values())
    mois = date.today().month
    annee = date.today().year
    count = 0
    created_quittances = []

    for loc in locataires:
        if loc.appartement:
            paiement = loc.get_paiement_mois(mois, annee)
            if paiement and Decimal(str(paiement.montant_paye)) >= loc.total_mensuel:
                existing = Quittance.query.filter_by(
                    locataire_id=loc.id,
                    mois=mois,
                    annee=annee
                ).first()

                if not existing:
                    quittance = Quittance(
                        public_ref=_generate_quittance_public_ref(),
                        locataire_id=loc.id,
                        mois=mois,
                        annee=annee,
                        loyer_hc=loc.loyer_actuel or Decimal('0.00'),
                        charges=loc.charges_actuelles or Decimal('0.00'),
                        montant_paye=paiement.montant_paye,
                        date_paiement=paiement.date_paiement
                    )
                    db.session.add(quittance)
                    created_quittances.append(quittance)
                    count += 1

    db.session.commit()

    for quittance in created_quittances:
        _generate_quittance_pdf_file(quittance, force_regenerate=True)

    return jsonify({'success': True, 'count': count})


@app.route('/api/stats')
@login_required
def get_stats():
    scis = SCI.query.filter_by(user_id=current_user.id).all()
    stats = []
    for sci in scis:
        stats.append({
            'id': sci.id,
            'nom': sci.nom,
            'total_attendu': float(sci.total_attendu),
            'total_encaisse': float(sci.total_encaisse),
            'taux': float(sci.taux_encaissement)
        })
    return jsonify(stats)


@app.route('/download/desktop')
def download_desktop_app():
    """Permet de télécharger directement le binaire d'installation de l'application Bureau."""
    setup_filename = f"Bay.Bay.Setup.{VERSION}.exe"
    local_setup_path = os.path.join(app.root_path, setup_filename)
    if os.path.exists(local_setup_path):
        return send_file(local_setup_path, as_attachment=True, download_name=setup_filename)
    return redirect(f"https://github.com/mlk0622/BayBay/releases/download/v{VERSION}/{setup_filename}")


if __name__ == '__main__':
    app.run(debug=os.environ.get('FLASK_DEBUG') == '1', port=5000)

