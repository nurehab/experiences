from flask import Flask, render_template, request, redirect, url_for, session, flash, abort
from urllib.parse import urlparse, parse_qs
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime
import sqlite3
import secrets
import hmac
import uuid
import os
import re

BASE_DIR = os.path.dirname(os.path.abspath(__file__))

app = Flask(__name__)

# The secret key signs the session cookie, so it must come from the environment.
# Running `python app.py` (local development only) falls back to a dev key.
SECRET_KEY = os.environ.get('SECRET_KEY')
if not SECRET_KEY:
    if __name__ == '__main__':
        SECRET_KEY = 'dev-only-secret-key'
        print('WARNING: SECRET_KEY is not set. Using a development key; do not use this in production.')
    else:
        raise RuntimeError('SECRET_KEY environment variable is not set. Set it before starting the app.')
app.secret_key = SECRET_KEY
app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'

# DATABASE_PATH lets tests point the app at a copy of the database.
DATABASE = os.environ.get('DATABASE_PATH', os.path.join(BASE_DIR, 'database.db'))
# Image paths are stored in the database as "static/uploads/<filename>".
UPLOAD_FOLDER = 'static/uploads'
app.config['UPLOAD_FOLDER'] = os.path.join(BASE_DIR, UPLOAD_FOLDER)

# بيانات المشرف
ADMIN_EMAIL = 'admin@gmail.com'
ADMIN_PASSWORD = '123456'

PASSWORD_HASH_PREFIXES = ('scrypt:', 'pbkdf2:')

# مجالات الخبرة: key -> (Arabic name, Font Awesome icon)
FIELDS = {
    'tech': ('تقنية وبرمجة', 'fa-code'),
    'design': ('تصميم وإبداع', 'fa-pen-nib'),
    'marketing': ('تسويق ومبيعات', 'fa-bullhorn'),
    'business': ('ريادة أعمال وإدارة', 'fa-briefcase'),
    'finance': ('مالية ومحاسبة', 'fa-coins'),
    'engineering': ('هندسة', 'fa-drafting-compass'),
    'education': ('تعليم وتدريب', 'fa-chalkboard-teacher'),
    'health': ('صحة ولياقة', 'fa-heartbeat'),
    'languages': ('لغات وترجمة', 'fa-language'),
    'career': ('تطوير مهني', 'fa-route'),
}
REQUEST_STATUSES = ('pending', 'approved', 'rejected')
MAX_NAME_LENGTH = 80
MAX_HEADLINE_LENGTH = 120
MAX_BIO_LENGTH = 1500
MAX_TOPICS_LENGTH = 500
MAX_REJECTION_REASON_LENGTH = 500
MAX_YEARS = 60
MAX_IMAGE_BYTES = 5 * 1024 * 1024  # 5 MB
ALLOWED_IMAGE_EXTENSIONS = {'png', 'jpg', 'jpeg', 'gif', 'webp'}
MAX_VIDEO_BYTES = 50 * 1024 * 1024  # 50 MB
ALLOWED_VIDEO_EXTENSIONS = {'mp4', 'm4v', 'mov', 'webm', 'ogg', 'ogv'}
MAX_VIDEO_LINK_LENGTH = 500
# The whole form (picture + video + text) may not be bigger than this.
app.config['MAX_CONTENT_LENGTH'] = MAX_VIDEO_BYTES + MAX_IMAGE_BYTES + 1024 * 1024

# Member profile limits
MAX_CITY_LENGTH = 60
MAX_PROFILE_BIO_LENGTH = 600
MAX_SKILLS_LENGTH = 400


# ---------------------------------------------------------------------------
# Database
# ---------------------------------------------------------------------------

def get_db():
    """Open a database connection with foreign-key enforcement turned on."""
    conn = sqlite3.connect(DATABASE)
    conn.execute('PRAGMA foreign_keys = ON')
    return conn


def init_db():
    """Create the tables if they do not exist yet (safe to run on every start)."""
    with get_db() as conn:
        conn.execute('''CREATE TABLE IF NOT EXISTS users (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE NOT NULL,
            phone TEXT NOT NULL,
            password TEXT NOT NULL
        )''')

        # طلبات الانضمام كخبير. user_id becomes NULL if the account is deleted;
        # applicant_name/email keep who sent the request.
        conn.execute('''CREATE TABLE IF NOT EXISTS expert_requests (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
            applicant_name TEXT NOT NULL,
            applicant_email TEXT NOT NULL,
            display_name TEXT NOT NULL,
            headline TEXT NOT NULL,
            field TEXT NOT NULL,
            years_experience INTEGER NOT NULL CHECK (years_experience BETWEEN 0 AND 60),
            bio TEXT NOT NULL,
            topics TEXT NOT NULL,
            contact_link TEXT,
            image_path TEXT,
            status TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'approved', 'rejected')),
            rejection_reason TEXT,
            created_at TEXT NOT NULL,
            reviewed_at TEXT,
            reviewed_by TEXT
        )''')
        conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_user ON expert_requests(user_id)")
        conn.execute("CREATE INDEX IF NOT EXISTS idx_requests_status ON expert_requests(status)")

        # الخبراء المنشورون (من طلب مقبول أو أضافهم المشرف مباشرة)
        conn.execute('''CREATE TABLE IF NOT EXISTS experts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            display_name TEXT NOT NULL,
            headline TEXT NOT NULL,
            field TEXT NOT NULL,
            years_experience INTEGER NOT NULL,
            bio TEXT NOT NULL,
            topics TEXT NOT NULL,
            contact_link TEXT,
            image_path TEXT,
            request_id INTEGER REFERENCES expert_requests(id) ON DELETE SET NULL,
            created_at TEXT NOT NULL
        )''')
        # One request can be published at most once.
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_experts_request ON experts(request_id)")

        # وقت حذف المشرف للخبير: الطلب بيختفي من عند المشرف ويظهر لصاحبه إنه اتحذف.
        add_missing_columns(conn, 'expert_requests', {'deleted_at': 'TEXT'})

        # الملف الشخصي للعضو (المستخدمين بيشوفوا ملفات بعض علشان يتواصلوا ويتبادلوا المهارات)
        add_missing_columns(conn, 'users', {
            'city': 'TEXT', 'bio': 'TEXT', 'skills_offered': 'TEXT', 'skills_wanted': 'TEXT',
            'avatar_path': 'TEXT', 'video_url': 'TEXT', 'video_path': 'TEXT',
            'show_phone': 'INTEGER NOT NULL DEFAULT 1', 'created_at': 'TEXT',
        })
        # فيديو تعريفي للخبير: رابط أو ملف مرفوع من الجهاز
        add_missing_columns(conn, 'expert_requests', {'video_url': 'TEXT', 'video_path': 'TEXT'})
        add_missing_columns(conn, 'experts', {'video_url': 'TEXT', 'video_path': 'TEXT'})

    os.makedirs(app.config['UPLOAD_FOLDER'], exist_ok=True)


def add_missing_columns(conn, table, columns):
    """Add the columns an older database does not have yet (data already there is kept)."""
    existing = [row[1] for row in conn.execute(f"PRAGMA table_info({table})")]
    for name, definition in columns.items():
        if name not in existing:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {definition}")


def now_text():
    return datetime.now().strftime('%Y-%m-%d %H:%M:%S')


# ---------------------------------------------------------------------------
# Passwords
# ---------------------------------------------------------------------------

def is_password_hash(value):
    return value.startswith(PASSWORD_HASH_PREFIXES)


def password_matches(stored_password, password):
    """Check a password against a stored hash, or against an old plain-text password."""
    if is_password_hash(stored_password):
        return check_password_hash(stored_password, password)
    return stored_password == password


# ---------------------------------------------------------------------------
# CSRF protection: every POST form carries a token that must match the session.
# ---------------------------------------------------------------------------

def get_csrf_token():
    if 'csrf_token' not in session:
        session['csrf_token'] = secrets.token_hex(32)
    return session['csrf_token']


app.jinja_env.globals['csrf_token'] = get_csrf_token


@app.before_request
def check_csrf_token():
    if request.method == 'POST':
        sent_token = request.form.get('csrf_token', '')
        expected_token = session.get('csrf_token', '')
        if not expected_token or not hmac.compare_digest(sent_token, expected_token):
            abort(400, description='انتهت صلاحية النموذج أو أنه غير صالح. أعد تحميل الصفحة وحاول مرة أخرى.')


# ---------------------------------------------------------------------------
# Images
# ---------------------------------------------------------------------------

def detect_image_type(data):
    """Return the real image type from the file's first bytes, or None."""
    if data.startswith(b'\x89PNG\r\n\x1a\n'):
        return 'png'
    if data.startswith(b'\xff\xd8\xff'):
        return 'jpg'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    return None


def save_image(file, required=False, prefix='expert'):
    """Validate an uploaded image and save it under a new unique name.

    Returns the stored path ("static/uploads/<name>") or None when no file was
    chosen and the image is optional. Raises ValueError with a user message.
    """
    if not file or not file.filename:
        if required:
            raise ValueError('يرجى اختيار صورة.')
        return None

    extension = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if extension not in ALLOWED_IMAGE_EXTENSIONS:
        raise ValueError('نوع الصورة غير مدعوم. الأنواع المسموح بها: PNG, JPG, GIF, WEBP.')

    data = file.read(MAX_IMAGE_BYTES + 1)
    if len(data) > MAX_IMAGE_BYTES:
        raise ValueError('حجم الصورة يجب ألا يتجاوز 5 ميجابايت.')

    real_type = detect_image_type(data)
    if real_type is None or real_type != ('jpg' if extension == 'jpeg' else extension):
        raise ValueError('الملف المرفوع ليس صورة صالحة أو أن امتداده لا يطابق محتواه.')

    # A random name, opened in "x" mode, can never overwrite an existing file.
    filename = f'{prefix}_{uuid.uuid4().hex}.{real_type}'
    with open(os.path.join(app.config['UPLOAD_FOLDER'], filename), 'xb') as output:
        output.write(data)
    return f'{UPLOAD_FOLDER}/{filename}'


def delete_uploaded_file(image_path):
    if not image_path:
        return
    try:
        os.remove(os.path.join(app.config['UPLOAD_FOLDER'], os.path.basename(image_path)))
    except OSError:
        pass


@app.template_filter('image_url')
def image_url(image_path):
    """Turn a stored path like "static/uploads/a.jpg" into a URL served by Flask."""
    if image_path.startswith('static/'):
        image_path = image_path[len('static/'):]
    return url_for('static', filename=image_path)


# ---------------------------------------------------------------------------
# Videos: a link (YouTube, Vimeo or any page) or a file uploaded from the device
# ---------------------------------------------------------------------------

def detect_video_type(head):
    """Check the first bytes of a video file: MP4/MOV, WebM or Ogg."""
    if head[4:8] == b'ftyp':
        return 'mp4'
    if head.startswith(b'\x1a\x45\xdf\xa3'):
        return 'webm'
    if head.startswith(b'OggS'):
        return 'ogg'
    return None


def save_video(file, prefix):
    """Validate an uploaded video and save it in chunks. Returns the stored path. Raises ValueError."""
    extension = file.filename.rsplit('.', 1)[-1].lower() if '.' in file.filename else ''
    if extension not in ALLOWED_VIDEO_EXTENSIONS:
        raise ValueError('نوع الفيديو غير مدعوم. الأنواع المسموح بها: MP4, MOV, WEBM, OGG.')
    head = file.stream.read(16)
    if detect_video_type(head) is None:
        raise ValueError('الملف المرفوع ليس فيديو صالحًا.')

    filename = f'{prefix}_video_{uuid.uuid4().hex}.{extension}'
    path = os.path.join(app.config['UPLOAD_FOLDER'], filename)
    size = len(head)
    with open(path, 'xb') as output:
        output.write(head)
        while True:
            chunk = file.stream.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            if size > MAX_VIDEO_BYTES:
                break
            output.write(chunk)
    if size > MAX_VIDEO_BYTES:
        os.remove(path)
        raise ValueError('حجم الفيديو يجب ألا يتجاوز 50 ميجابايت.')
    return f'{UPLOAD_FOLDER}/{filename}'


def read_video_input(prefix, current_url=None, current_path=None):
    """Read the video part of a form («video_mode»: keep / none / link / file).

    Returns (video_url, video_path, new_file_path, old_file_to_delete). Raises ValueError.
    The caller deletes old_file_to_delete only after the database was saved.
    """
    mode = request.form.get('video_mode', 'keep' if (current_url or current_path) else 'none')
    if mode == 'keep':
        return current_url, current_path, None, None
    if mode == 'link':
        link = request.form.get('video_url', '').strip()
        if not link.startswith(('http://', 'https://')) or len(link) > MAX_VIDEO_LINK_LENGTH:
            raise ValueError('رابط الفيديو لازم يبدأ بـ https:// (مثلاً رابط يوتيوب).')
        return link, None, None, current_path
    if mode == 'file':
        file = request.files.get('video_file')
        if not file or not file.filename:
            if current_path:      # nothing new chosen: keep the uploaded video
                return None, current_path, None, None
            raise ValueError('اختار ملف الفيديو من جهازك.')
        new_path = save_video(file, prefix)
        return None, new_path, new_path, current_path
    return None, None, None, current_path      # 'none': no video


@app.template_filter('video_embed')
def video_embed(url):
    """YouTube / Vimeo link → embeddable player URL, or None for other links."""
    try:
        parts = urlparse(url or '')
    except ValueError:
        return None
    host = parts.netloc.lower().removeprefix('www.').removeprefix('m.')
    video_id = None
    if host == 'youtu.be':
        video_id = parts.path.strip('/').split('/')[0]
    elif host in ('youtube.com', 'youtube-nocookie.com'):
        if parts.path == '/watch':
            video_id = parse_qs(parts.query).get('v', [''])[0]
        elif parts.path.startswith(('/shorts/', '/embed/', '/live/')):
            video_id = parts.path.split('/')[2]
    elif host in ('vimeo.com', 'player.vimeo.com'):
        number = parts.path.strip('/').split('/')[-1]
        if number.isdigit():
            return f'https://player.vimeo.com/video/{number}'
    if video_id and re.fullmatch(r'[A-Za-z0-9_-]{6,20}', video_id):
        return f'https://www.youtube-nocookie.com/embed/{video_id}'
    return None


@app.template_filter('initials')
def initials(name):
    """First letters of the first two words, for avatar placeholders."""
    parts = (name or '').split()
    return ''.join(part[0] for part in parts[:2]) or '؟'


@app.template_filter('topic_list')
def topic_list(text):
    """Topics are stored one per line (commas are accepted too)."""
    return [t.strip() for t in (text or '').replace('،', '\n').replace(',', '\n').splitlines() if t.strip()]


@app.context_processor
def inject_template_values():
    values = {'fields': FIELDS}
    if session.get('is_admin'):
        with get_db() as conn:
            values['pending_requests_count'] = conn.execute(
                "SELECT COUNT(*) FROM expert_requests WHERE status = 'pending'").fetchone()[0]
    return values


# ---------------------------------------------------------------------------
# Expert form (shared by members' requests and the admin's direct add)
# ---------------------------------------------------------------------------

EMPTY_EXPERT_FORM = {'display_name': '', 'headline': '', 'field': '', 'years_experience': '',
                     'bio': '', 'topics': '', 'contact_link': '', 'video_url': ''}


def read_expert_form():
    """Read and validate the expert fields. Returns (form, cleaned years, errors)."""
    form = {key: request.form.get(key, '').strip() for key in EMPTY_EXPERT_FORM}
    errors = []
    years = None

    if not form['display_name'] or len(form['display_name']) > MAX_NAME_LENGTH:
        errors.append(f'الاسم الظاهر مطلوب، وبحد أقصى {MAX_NAME_LENGTH} حرفًا.')
    if not form['headline'] or len(form['headline']) > MAX_HEADLINE_LENGTH:
        errors.append(f'المسمى المهني مطلوب، وبحد أقصى {MAX_HEADLINE_LENGTH} حرفًا.')
    if form['field'] not in FIELDS:
        errors.append('اختر مجال الخبرة.')
    try:
        years = int(form['years_experience'])
        if not 0 <= years <= MAX_YEARS:
            raise ValueError
    except ValueError:
        errors.append(f'سنوات الخبرة يجب أن تكون رقمًا من 0 إلى {MAX_YEARS}.')
    if not form['bio'] or len(form['bio']) > MAX_BIO_LENGTH:
        errors.append(f'النبذة مطلوبة، وبحد أقصى {MAX_BIO_LENGTH} حرف.')
    if not topic_list(form['topics']) or len(form['topics']) > MAX_TOPICS_LENGTH:
        errors.append('اكتب موضوعًا واحدًا على الأقل يمكنك المساعدة فيه.')
    if form['contact_link'] and not form['contact_link'].startswith(('http://', 'https://', 'mailto:')):
        errors.append('رابط التواصل يجب أن يبدأ بـ https:// أو mailto:')

    return form, years, errors


# ---------------------------------------------------------------------------
# Routes: accounts
# ---------------------------------------------------------------------------

@app.route('/')
def home():
    return redirect(url_for('login'))


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'POST':
        name = request.form['name'].strip()
        email = request.form['email'].strip()
        phone = request.form['phone'].strip()
        password = generate_password_hash(request.form['password'])

        with get_db() as conn:
            try:
                conn.execute(
                    "INSERT INTO users (name, email, phone, password, created_at) VALUES (?, ?, ?, ?, ?)",
                    (name, email, phone, password, now_text())
                )
                flash('تم إنشاء حسابك بنجاح، سجّل دخولك الآن.', 'success')
                return redirect(url_for('login'))
            except sqlite3.IntegrityError:
                flash('هذا البريد مسجّل بالفعل. جرّب بريدًا آخر.', 'error')

    return render_template('register/register.html')


@app.route('/login', methods=['GET', 'POST'])
def login():
    if request.method == 'POST':
        email = request.form['email'].strip()
        password = request.form['password']

        if email == ADMIN_EMAIL and password == ADMIN_PASSWORD:
            session['user_id'] = 1
            session['user_name'] = 'Admin'
            session['is_admin'] = True
            flash('أهلاً بك في لوحة الإدارة.', 'success')
            return redirect(url_for('admin_dashboard'))

        with get_db() as conn:
            user = conn.execute("SELECT id, name, password FROM users WHERE email = ?", (email,)).fetchone()
            if user and password_matches(user[2], password):
                if not is_password_hash(user[2]):
                    conn.execute("UPDATE users SET password = ? WHERE id = ?",
                                 (generate_password_hash(password), user[0]))
                session['user_id'] = user[0]
                session['user_name'] = user[1]
                session['is_admin'] = False
                flash(f'أهلاً {user[1]}، سعداء بعودتك.', 'success')
                return redirect(url_for('index'))

        flash('البريد الإلكتروني أو كلمة المرور غير صحيحة.', 'error')

    return render_template('login/login.html')


@app.route('/logout')
def logout():
    session.clear()
    flash('تم تسجيل خروجك.', 'success')
    return redirect(url_for('login'))


# ---------------------------------------------------------------------------
# Routes: public pages
# ---------------------------------------------------------------------------

@app.route('/index')
def index():
    if 'user_id' not in session:
        return redirect(url_for('login'))

    with get_db() as conn:
        conn.row_factory = sqlite3.Row
        latest = conn.execute('''
            SELECT id, display_name, headline, field, years_experience, image_path
            FROM experts ORDER BY created_at DESC, id DESC LIMIT 4
        ''').fetchall()
        field_counts = dict(conn.execute("SELECT field, COUNT(*) FROM experts GROUP BY field").fetchall())
        total_experts = conn.execute("SELECT COUNT(*) FROM experts").fetchone()[0]
        total_years = conn.execute("SELECT COALESCE(SUM(years_experience), 0) FROM experts").fetchone()[0]

    return render_template('index/index.html', latest=latest, field_counts=field_counts,
                           total_experts=total_experts, total_years=total_years)


@app.route('/about')
def about():
    return render_template('about/about.html')


@app.route('/experts')
def experts():
    if 'user_id' not in session:
        flash('سجّل دخولك لتصفّح الخبراء.', 'error')
        return redirect(url_for('login'))

    selected_field = request.args.get('field', '')
    if selected_field not in FIELDS:
        selected_field = ''

    with get_db() as conn:
        conn.row_factory = sqlite3.Row
        expert_rows = conn.execute('''
            SELECT id, display_name, headline, field, years_experience, bio, topics, image_path
            FROM experts ORDER BY created_at DESC, id DESC
        ''').fetchall()

    return render_template('experts/experts.html', experts=expert_rows, selected_field=selected_field)


@app.route('/experts/<int:expert_id>')
def expert(expert_id):
    if 'user_id' not in session:
        flash('سجّل دخولك لعرض صفحة الخبير.', 'error')
        return redirect(url_for('login'))

    with get_db() as conn:
        conn.row_factory = sqlite3.Row
        row = conn.execute("SELECT * FROM experts WHERE id = ?", (expert_id,)).fetchone()
        if row is None:
            abort(404)
        related = conn.execute('''
            SELECT id, display_name, headline, field, years_experience, image_path
            FROM experts WHERE field = ? AND id != ? ORDER BY created_at DESC LIMIT 3
        ''', (row['field'], expert_id)).fetchall()

    return render_template('expert/expert.html', expert=row, related=related)


# ---------------------------------------------------------------------------
# Routes: members apply to become experts
# ---------------------------------------------------------------------------

@app.route('/become-expert', methods=['GET', 'POST'])
def become_expert():
    if 'user_id' not in session:
        flash('سجّل دخولك أولاً.', 'error')
        return redirect(url_for('login'))
    if session.get('is_admin'):
        # The admin is not a row in users, so a request could not belong to them.
        flash('حساب المشرف يضيف الخبراء مباشرة من لوحة الإدارة.', 'error')
        return redirect(url_for('add_expert'))

    with get_db() as conn:
        user = conn.execute("SELECT id, name, email FROM users WHERE id = ?", (session['user_id'],)).fetchone()
        has_pending = conn.execute(
            "SELECT 1 FROM expert_requests WHERE user_id = ? AND status = 'pending'", (session['user_id'],)
        ).fetchone() is not None
    if user is None:
        session.clear()
        flash('لم يعد هذا الحساب موجودًا. سجّل دخولك مرة أخرى.', 'error')
        return redirect(url_for('login'))

    form = dict(EMPTY_EXPERT_FORM, display_name=user[1])

    if request.method == 'POST':
        if has_pending:
            flash('لديك طلب قيد المراجعة بالفعل. انتظر رد المشرف قبل إرسال طلب جديد.', 'error')
            return redirect(url_for('my_requests'))

        form, years, errors = read_expert_form()
        image_path = video_url = video_path = None
        if not errors:
            try:
                image_path = save_image(request.files.get('image'))
                video_url, video_path, _, _ = read_video_input('expert')
            except ValueError as error:
                errors.append(str(error))
                delete_uploaded_file(image_path)
                image_path = None

        if not errors:
            try:
                with get_db() as conn:
                    conn.execute('''
                        INSERT INTO expert_requests (user_id, applicant_name, applicant_email, display_name, headline,
                                                     field, years_experience, bio, topics, contact_link, image_path,
                                                     video_url, video_path, status, created_at)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    ''', (user[0], user[1], user[2], form['display_name'], form['headline'], form['field'], years,
                          form['bio'], form['topics'], form['contact_link'] or None, image_path,
                          video_url, video_path, now_text()))
            except sqlite3.Error as error:
                print('Error saving request:', error)
                delete_uploaded_file(image_path)
                delete_uploaded_file(video_path)
                errors.append('حدث خطأ أثناء حفظ الطلب. حاول مرة أخرى.')

        if errors:
            for message in errors:
                flash(message, 'error')
            return render_template('become_expert/become_expert.html', form=form, has_pending=has_pending)

        flash('وصل طلبك! سيراجعه المشرف وتظهر النتيجة هنا.', 'success')
        return redirect(url_for('my_requests'))

    return render_template('become_expert/become_expert.html', form=form, has_pending=has_pending)


@app.route('/my-requests')
def my_requests():
    if 'user_id' not in session:
        flash('سجّل دخولك أولاً.', 'error')
        return redirect(url_for('login'))
    if session.get('is_admin'):
        return redirect(url_for('admin_dashboard') + '#requests')

    with get_db() as conn:
        conn.row_factory = sqlite3.Row
        requests_rows = conn.execute('''
            SELECT expert_requests.id, expert_requests.display_name, expert_requests.headline,
                   expert_requests.field, expert_requests.years_experience, expert_requests.image_path,
                   CASE WHEN expert_requests.deleted_at IS NULL THEN expert_requests.status ELSE 'deleted' END AS status,
                   expert_requests.rejection_reason, expert_requests.created_at, expert_requests.reviewed_at,
                   expert_requests.deleted_at, experts.id AS expert_id
            FROM expert_requests
            LEFT JOIN experts ON experts.request_id = expert_requests.id
            WHERE expert_requests.user_id = ?
            ORDER BY expert_requests.created_at DESC, expert_requests.id DESC
        ''', (session['user_id'],)).fetchall()

    return render_template('my_requests/my_requests.html', requests=requests_rows)


# ---------------------------------------------------------------------------
# Routes: member profiles (every member sees the others to connect and swap skills)
# ---------------------------------------------------------------------------

def normalize_skill(text):
    """Lower-case and ignore Arabic letter variants so «برمجه» matches «برمجة»."""
    text = (text or '').strip().lower()
    for variants, letter in (('أإآ', 'ا'), ('ة', 'ه'), ('ى', 'ي')):
        for variant in variants:
            text = text.replace(variant, letter)
    return text


def skill_matches(wanted, offered):
    """Skills from `offered` that answer something in `wanted` (same word, or one inside the other)."""
    wanted_keys = [normalize_skill(skill) for skill in topic_list(wanted)]
    matches = []
    for skill in topic_list(offered):
        key = normalize_skill(skill)
        if any(key == w or (len(w) > 2 and w in key) or (len(key) > 2 and key in w) for w in wanted_keys):
            matches.append(skill)
    return matches


@app.template_filter('whatsapp')
def whatsapp_number(phone):
    """A phone number for wa.me links: digits only, Egyptian «01…» numbers get the 20 country code."""
    digits = re.sub(r'\D', '', phone or '')
    if digits.startswith('00'):
        digits = digits[2:]
    elif digits.startswith('0'):
        digits = '20' + digits[1:]
    return digits


def login_redirect(message):
    flash(message, 'error')
    return redirect(url_for('login'))


def current_member(conn):
    """The logged-in member's row (sqlite3.Row), or None for the admin and visitors."""
    if 'user_id' not in session or session.get('is_admin'):
        return None
    conn.row_factory = sqlite3.Row
    return conn.execute("SELECT * FROM users WHERE id = ?", (session['user_id'],)).fetchone()


@app.route('/profile', methods=['GET', 'POST'])
def profile():
    if 'user_id' not in session:
        return login_redirect('سجّل دخولك أولاً.')
    if session.get('is_admin'):
        flash('حساب المشرف ملوش ملف شخصي. تقدر تشوف ملفات الأعضاء من صفحة الأعضاء.', 'error')
        return redirect(url_for('members'))

    with get_db() as conn:
        me = current_member(conn)
    if me is None:
        session.clear()
        return login_redirect('لم يعد هذا الحساب موجودًا. سجّل دخولك مرة أخرى.')

    form = {key: (me[key] or '') for key in ('name', 'phone', 'city', 'bio', 'skills_offered', 'skills_wanted', 'video_url')}
    form['show_phone'] = me['show_phone']

    if request.method == 'POST':
        form = {key: request.form.get(key, '').strip()
                for key in ('name', 'phone', 'city', 'bio', 'skills_offered', 'skills_wanted', 'video_url')}
        form['show_phone'] = 1 if request.form.get('show_phone') else 0
        errors = []
        if not form['name'] or len(form['name']) > MAX_NAME_LENGTH:
            errors.append(f'الاسم مطلوب، وبحد أقصى {MAX_NAME_LENGTH} حرفًا.')
        if not re.fullmatch(r'\+?[0-9][0-9 ]{6,19}', form['phone']):
            errors.append('رقم التليفون غير صحيح (أرقام فقط، مثال: 01012345678).')
        if len(form['city']) > MAX_CITY_LENGTH:
            errors.append(f'المدينة بحد أقصى {MAX_CITY_LENGTH} حرفًا.')
        if len(form['bio']) > MAX_PROFILE_BIO_LENGTH:
            errors.append(f'النبذة بحد أقصى {MAX_PROFILE_BIO_LENGTH} حرف.')
        if len(form['skills_offered']) > MAX_SKILLS_LENGTH or len(form['skills_wanted']) > MAX_SKILLS_LENGTH:
            errors.append(f'المهارات بحد أقصى {MAX_SKILLS_LENGTH} حرف لكل خانة.')

        avatar_path, new_avatar, new_video, old_files = me['avatar_path'], None, None, []
        video_url, video_path = me['video_url'], me['video_path']
        if not errors:
            try:
                new_avatar = save_image(request.files.get('avatar'), prefix='member')
                if new_avatar:
                    old_files.append(me['avatar_path'])
                    avatar_path = new_avatar
                elif request.form.get('remove_avatar'):
                    old_files.append(me['avatar_path'])
                    avatar_path = None
                video_url, video_path, new_video, old_video = read_video_input('member', me['video_url'], me['video_path'])
                old_files.append(old_video)
            except ValueError as error:
                errors.append(str(error))
                delete_uploaded_file(new_avatar)

        if errors:
            for message in errors:
                flash(message, 'error')
            return render_template('profile/profile.html', me=me, form=form)

        with get_db() as conn:
            conn.execute('''
                UPDATE users SET name = ?, phone = ?, city = ?, bio = ?, skills_offered = ?, skills_wanted = ?,
                                 show_phone = ?, avatar_path = ?, video_url = ?, video_path = ?
                WHERE id = ?
            ''', (form['name'], form['phone'], form['city'] or None, form['bio'] or None, form['skills_offered'] or None,
                  form['skills_wanted'] or None, form['show_phone'], avatar_path, video_url, video_path, me['id']))
        for path in old_files:
            if path and path not in (avatar_path, video_path):
                delete_uploaded_file(path)
        session['user_name'] = form['name']
        flash('اتحفظ ملفك. كده الأعضاء يقدروا يشوفوه ويتواصلوا معاك.', 'success')
        return redirect(url_for('member', user_id=me['id']))

    return render_template('profile/profile.html', me=me, form=form)


@app.route('/members')
def members():
    if 'user_id' not in session:
        return login_redirect('سجّل دخولك علشان تشوف الأعضاء.')

    with get_db() as conn:
        me = current_member(conn)
        conn.row_factory = sqlite3.Row
        rows = conn.execute('''
            SELECT id, name, city, bio, skills_offered, skills_wanted, avatar_path,
                   video_url IS NOT NULL OR video_path IS NOT NULL AS has_video
            FROM users WHERE id != ? ORDER BY id DESC
        ''', (me['id'] if me else 0,)).fetchall()

    people = []
    for row in rows:
        teaches_me = skill_matches(me['skills_wanted'], row['skills_offered']) if me else []
        learns_from_me = skill_matches(row['skills_wanted'], me['skills_offered']) if me else []
        people.append({'row': row, 'teaches_me': teaches_me, 'learns_from_me': learns_from_me,
                       'swap': bool(teaches_me and learns_from_me)})
    # best matches first: a full swap, then people who can teach me
    people.sort(key=lambda p: (not p['swap'], not p['teaches_me'], not p['learns_from_me']))
    profile_missing = me is not None and not (me['skills_offered'] or me['skills_wanted'])
    return render_template('members/members.html', people=people, me=me, profile_missing=profile_missing)


@app.route('/members/<int:user_id>')
def member(user_id):
    if 'user_id' not in session:
        return login_redirect('سجّل دخولك علشان تشوف ملفات الأعضاء.')

    with get_db() as conn:
        me = current_member(conn)
        conn.row_factory = sqlite3.Row
        person = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if person is None:
            abort(404)
        # if this member is also a published expert, link to the expert page
        expert_row = conn.execute('''
            SELECT experts.id FROM experts JOIN expert_requests ON expert_requests.id = experts.request_id
            WHERE expert_requests.user_id = ? ORDER BY experts.id DESC LIMIT 1
        ''', (user_id,)).fetchone()

    is_me = me is not None and me['id'] == person['id']
    teaches_me = skill_matches(me['skills_wanted'], person['skills_offered']) if me and not is_me else []
    learns_from_me = skill_matches(person['skills_wanted'], me['skills_offered']) if me and not is_me else []
    return render_template('member/member.html', person=person, is_me=is_me, teaches_me=teaches_me,
                           learns_from_me=learns_from_me, expert_id=expert_row['id'] if expert_row else None)


# ---------------------------------------------------------------------------
# Routes: admin
# ---------------------------------------------------------------------------

def admin_required_redirect():
    """Return a redirect for non-admins, or None when the admin is logged in."""
    if 'user_id' in session and session.get('is_admin'):
        return None
    flash('هذه الصفحة للمشرف فقط.', 'error')
    return redirect(url_for('login'))


@app.route('/admin_dashboard')
def admin_dashboard():
    denied = admin_required_redirect()
    if denied:
        return denied

    with get_db() as conn:
        conn.row_factory = sqlite3.Row
        users = conn.execute("SELECT id, name, email, phone, avatar_path FROM users ORDER BY id DESC").fetchall()
        expert_rows = conn.execute('''
            SELECT experts.id, experts.display_name, experts.headline, experts.field, experts.years_experience,
                   experts.image_path, experts.created_at, expert_requests.applicant_name
            FROM experts LEFT JOIN expert_requests ON expert_requests.id = experts.request_id
            ORDER BY experts.created_at DESC, experts.id DESC
        ''').fetchall()
        requests_rows = conn.execute('''
            SELECT * FROM expert_requests
            WHERE deleted_at IS NULL
            ORDER BY CASE status WHEN 'pending' THEN 0 ELSE 1 END, created_at DESC, id DESC
        ''').fetchall()

    status_counts = {status: 0 for status in REQUEST_STATUSES}
    for row in requests_rows:
        status_counts[row['status']] += 1

    return render_template('admin_dashboard/admin_dashboard.html', users=users, experts=expert_rows,
                           requests=requests_rows, status_counts=status_counts)


@app.route('/admin/experts/new', methods=['GET', 'POST'])
def add_expert():
    denied = admin_required_redirect()
    if denied:
        return denied

    form = dict(EMPTY_EXPERT_FORM)
    if request.method == 'POST':
        form, years, errors = read_expert_form()
        image_path = video_url = video_path = None
        if not errors:
            try:
                image_path = save_image(request.files.get('image'))
                video_url, video_path, _, _ = read_video_input('expert')
            except ValueError as error:
                errors.append(str(error))
                delete_uploaded_file(image_path)
                image_path = None
        if not errors:
            with get_db() as conn:
                conn.execute('''
                    INSERT INTO experts (display_name, headline, field, years_experience, bio, topics,
                                         contact_link, image_path, video_url, video_path, created_at)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ''', (form['display_name'], form['headline'], form['field'], years, form['bio'],
                      form['topics'], form['contact_link'] or None, image_path, video_url, video_path, now_text()))
            flash('تمت إضافة الخبير ونشره.', 'success')
            return redirect(url_for('admin_dashboard') + '#experts')
        for message in errors:
            flash(message, 'error')

    return render_template('add_expert/add_expert.html', form=form)


# قبول طلب: التحقق من الحالة، تغييرها، ونشر الخبير في معاملة واحدة
@app.route('/admin/requests/<int:request_id>/approve', methods=['POST'])
def approve_request(request_id):
    denied = admin_required_redirect()
    if denied:
        return denied

    conn = get_db()
    conn.isolation_level = None  # manage the transaction explicitly
    try:
        # BEGIN IMMEDIATE takes the write lock first, so two approvals cannot run at once.
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute('''
            SELECT display_name, headline, field, years_experience, bio, topics, contact_link, image_path,
                   video_url, video_path, status
            FROM expert_requests WHERE id = ?
        ''', (request_id,)).fetchone()

        if row is None:
            conn.execute('ROLLBACK')
            flash('الطلب غير موجود.', 'error')
        elif row[10] != 'pending':
            conn.execute('ROLLBACK')
            flash('تمت مراجعة هذا الطلب مسبقًا.', 'info')
        else:
            conn.execute('''
                UPDATE expert_requests SET status = 'approved', reviewed_at = ?, reviewed_by = ?
                WHERE id = ? AND status = 'pending'
            ''', (now_text(), ADMIN_EMAIL, request_id))
            conn.execute('''
                INSERT INTO experts (display_name, headline, field, years_experience, bio, topics,
                                     contact_link, image_path, video_url, video_path, request_id, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            ''', (*row[:10], request_id, now_text()))
            conn.execute('COMMIT')
            flash('تم قبول الطلب ونشر الخبير.', 'success')
    except sqlite3.Error as error:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        print('Error approving request:', error)
        flash('حدث خطأ أثناء القبول، ولم يتم حفظ أي تغيير.', 'error')
    finally:
        conn.close()

    return redirect(url_for('admin_dashboard') + '#requests')


# رفض طلب: يبقى السجل في قاعدة البيانات ولا يُنشر شيء
@app.route('/admin/requests/<int:request_id>/reject', methods=['POST'])
def reject_request(request_id):
    denied = admin_required_redirect()
    if denied:
        return denied

    reason = request.form.get('rejection_reason', '').strip()[:MAX_REJECTION_REASON_LENGTH] or None
    removed_image = removed_video = None

    conn = get_db()
    conn.isolation_level = None
    try:
        conn.execute('BEGIN IMMEDIATE')
        row = conn.execute("SELECT status, image_path, video_path FROM expert_requests WHERE id = ?",
                           (request_id,)).fetchone()
        if row is None:
            conn.execute('ROLLBACK')
            flash('الطلب غير موجود.', 'error')
        elif row[0] != 'pending':
            conn.execute('ROLLBACK')
            flash('تمت مراجعة هذا الطلب مسبقًا.', 'info')
        else:
            # The photo and video of a rejected request are removed so they are no longer reachable.
            conn.execute('''
                UPDATE expert_requests
                SET status = 'rejected', rejection_reason = ?, reviewed_at = ?, reviewed_by = ?,
                    image_path = NULL, video_path = NULL
                WHERE id = ? AND status = 'pending'
            ''', (reason, now_text(), ADMIN_EMAIL, request_id))
            conn.execute('COMMIT')
            removed_image, removed_video = row[1], row[2]
            flash('تم رفض الطلب.', 'success')
    except sqlite3.Error as error:
        if conn.in_transaction:
            conn.execute('ROLLBACK')
        print('Error rejecting request:', error)
        flash('حدث خطأ أثناء الرفض، ولم يتم حفظ أي تغيير.', 'error')
    finally:
        conn.close()

    delete_uploaded_file(removed_image)
    delete_uploaded_file(removed_video)
    return redirect(url_for('admin_dashboard') + '#requests')


# حذف مستخدم (طلباته تبقى: user_id يصبح NULL). صورة ملفه والفيديو المرفوع بيتمسحوا.
@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
def delete_user(user_id):
    denied = admin_required_redirect()
    if denied:
        return denied
    with get_db() as conn:
        files = conn.execute("SELECT avatar_path, video_path FROM users WHERE id = ?", (user_id,)).fetchone()
        conn.execute("DELETE FROM users WHERE id = ?", (user_id,))
    for path in files or ():
        delete_uploaded_file(path)
    flash('تم حذف المستخدم.', 'success')
    return redirect(url_for('admin_dashboard') + '#users')


# حذف خبير منشور: لو كان جاي من طلب، الطلب بيتشال من طلبات الانضمام عند المشرف
# ويظهر لصاحبه في «طلباتي» إنه «تم الحذف». صورته والفيديو المرفوع بيتمسحوا كمان.
@app.route('/admin/experts/<int:expert_id>/delete', methods=['POST'])
def delete_expert(expert_id):
    denied = admin_required_redirect()
    if denied:
        return denied
    with get_db() as conn:
        row = conn.execute("SELECT request_id, image_path, video_path FROM experts WHERE id = ?",
                           (expert_id,)).fetchone()
        conn.execute("DELETE FROM experts WHERE id = ?", (expert_id,))
        if row and row[0]:
            conn.execute("UPDATE expert_requests SET deleted_at = ?, image_path = NULL, video_path = NULL WHERE id = ?",
                         (now_text(), row[0]))
    if row:
        delete_uploaded_file(row[1])
        delete_uploaded_file(row[2])
    flash('تم حذف الخبير من المنصة.', 'success')
    return redirect(url_for('admin_dashboard') + '#experts')


@app.errorhandler(413)
def too_large(error):
    flash('الملفات المرفوعة أكبر من المسموح: الفيديو حتى 50 ميجابايت والصورة حتى 5 ميجابايت.', 'error')
    back = request.referrer or ''
    return redirect(back if back.startswith(request.host_url) else url_for('index'))


@app.errorhandler(404)
def not_found(error):
    return render_template('not_found/not_found.html'), 404


# Create the schema whenever the app is loaded (works for `python app.py` and `flask run`).
init_db()

if __name__ == '__main__':
    app.run(debug=True)
