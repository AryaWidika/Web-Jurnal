import pandas as pd
from flask import Flask, render_template, request, redirect, url_for, flash, Blueprint, jsonify
from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin, login_user, LoginManager, login_required, logout_user, current_user
from flask_wtf import CSRFProtect
from flask_wtf.csrf import generate_csrf
from flask_migrate import Migrate
from datetime import datetime
from werkzeug.security import generate_password_hash, check_password_hash
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
import os
import glob
import re
import json
import logging
from sqlalchemy import text
# Optional: Pillow for thumbnail generation
try:
    from PIL import Image
    HAVE_PIL = True
except Exception:
    HAVE_PIL = False

# --- 1. INISIALISASI APLIKASI DAN EKSTENSI ---
app = Flask(__name__)

# Import konfigurasi
try:
    from config import GOOGLE_MAPS_API_KEY
    if not GOOGLE_MAPS_API_KEY or len(GOOGLE_MAPS_API_KEY.strip()) < 20:
        print("WARNING: Invalid or missing Google Maps API key")
        GOOGLE_MAPS_API_KEY = None
except ImportError:
    print("WARNING: config.py not found or missing Google Maps API key")
    GOOGLE_MAPS_API_KEY = None

# Konfigurasi
app.config['SECRET_KEY'] = 'kunci-rahasia-super-aman-anda'  # Ganti dengan kunci yang kuat
app.config['SQLALCHEMY_DATABASE_URI'] = 'sqlite:///users.db'
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False
app.config['GOOGLE_MAPS_API_KEY'] = GOOGLE_MAPS_API_KEY

db = SQLAlchemy(app)
login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'auth.login'  # Halaman yang dituju jika perlu login

# CSRF protection
csrf = CSRFProtect()
csrf.init_app(app)

# Database migrations (Flask-Migrate)
migrate = Migrate()
migrate.init_app(app, db)

# Pastikan folder instance dan static/images ada
if not os.path.exists('instance'):
    os.makedirs('instance')
if not os.path.exists(os.path.join(app.static_folder, 'images')):
    os.makedirs(os.path.join(app.static_folder, 'images'))

# Setup simple logging
logging.basicConfig(level=logging.INFO)

# Path for image overrides (persist uploaded image assignments here)
IMAGE_OVERRIDES_PATH = os.path.join('instance', 'image_overrides.json')

def load_image_overrides():
    """Load the JSON file that maps Place_Id -> image_path (relative to static/).
    Returns a dict with string keys (place ids) and string values (image paths).
    """
    try:
        if not os.path.exists(IMAGE_OVERRIDES_PATH):
            # create an empty overrides file
            with open(IMAGE_OVERRIDES_PATH, 'w', encoding='utf-8') as f:
                json.dump({}, f)
            return {}
        with open(IMAGE_OVERRIDES_PATH, 'r', encoding='utf-8') as f:
            data = json.load(f)
            if isinstance(data, dict):
                return data
            return {}
    except Exception as e:
        logging.exception('Failed to load image overrides: %s', e)
        return {}

def save_image_overrides(overrides: dict):
    """Persist the overrides dict to disk."""
    try:
        with open(IMAGE_OVERRIDES_PATH, 'w', encoding='utf-8') as f:
            json.dump(overrides, f, ensure_ascii=False, indent=2)
        logging.info('Saved image overrides to %s', IMAGE_OVERRIDES_PATH)
        return True
    except Exception as e:
        logging.exception('Failed to save image overrides: %s', e)
        return False

# --- 2. MODEL PENGGUNA (DATABASE) ---
class User(UserMixin, db.Model):
    id = db.Column(db.Integer, primary_key=True)
    username = db.Column(db.String(100), unique=True, nullable=False)
    password = db.Column(db.String(100), nullable=False)
    # Profil tambahan
    location = db.Column(db.String(200), nullable=True)
    dob = db.Column(db.Date, nullable=True)
    phone = db.Column(db.String(30), nullable=True)
    # Foto profil (path relatif ke static/)
    profile_image = db.Column(db.String(200), nullable=True)
    # Simpan rekomendasi yang disimpan user sebagai string berisi Place_Id dipisah koma
    saved_recommendations = db.Column(db.String(1000), nullable=True)
    # Simpan preferensi kategori sebagai string yang dipisah koma
    preferred_categories = db.Column(db.String(500), nullable=True)
    # Flag admin
    is_admin = db.Column(db.Boolean, default=False, nullable=False)


# Model untuk menyimpan komentar/user feedback pada tempat wisata
class Comment(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    place_id = db.Column(db.Integer, nullable=False)
    comment_text = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, nullable=False)

    # relasi singkat ke user
    user = db.relationship('User', backref=db.backref('comments', lazy='dynamic'))
    # Note: do not create a relationship to Rating here — Rating is linked to User, not Comment

# --- MODEL RATING ---
class Rating(db.Model):
    id = db.Column(db.Integer, primary_key=True)
    place_id = db.Column(db.Integer, nullable=False)
    user_id = db.Column(db.Integer, db.ForeignKey('user.id'), nullable=False)
    rating = db.Column(db.Integer, nullable=False)  # 1-5 stars
    comment = db.Column(db.Text, nullable=True)
    created_at = db.Column(db.DateTime, nullable=False, default=datetime.utcnow)
    
    def to_dict(self):
        return {
            'id': self.id,
            'place_id': self.place_id,
            'user_id': self.user_id,
            'rating': self.rating,
            'comment': self.comment,
            'created_at': self.created_at.strftime('%Y-%m-%d %H:%M:%S'),
            'username': getattr(self, 'user').username if getattr(self, 'user', None) else None
        }
    # relationship to user for convenient access
    user = db.relationship('User', backref=db.backref('ratings', lazy=True))

@login_manager.user_loader
def load_user(user_id):
    # Use session.get to avoid SQLAlchemy 2.0 deprecation warning
    try:
        return db.session.get(User, int(user_id))
    except Exception:
        return None

# Buat database dan tabel (Dijalankan sekali)
with app.app_context():
    db.create_all()

    # provide csrf_token() as helper in templates for raw HTML forms
    @app.context_processor
    def inject_csrf_token():
        return dict(csrf_token=generate_csrf)

    # Pastikan kolom-kolom baru tersedia pada tabel user (migration ringan untuk SQLite)
    try:
        conn = db.engine.connect()
        res = conn.execute(text("PRAGMA table_info('user')"))
        existing_cols = {row[1] for row in res.fetchall()}
        print('Existing user table columns:', existing_cols)
        migrations = []
        
        # Check if rating table exists, create if not
        res = conn.execute(text("SELECT name FROM sqlite_master WHERE type='table' AND name='rating'"))
        if not res.fetchone():
            conn.execute(text("""
                CREATE TABLE rating (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    place_id INTEGER NOT NULL,
                    user_id INTEGER NOT NULL,
                    rating INTEGER NOT NULL,
                    comment TEXT,
                    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY (user_id) REFERENCES user (id)
                )
            """))
            print('Created rating table')

        # definisi kolom yang ingin ditambahkan jika belum ada
        needed = {
            'location': 'TEXT',
            'dob': 'DATE',
            'phone': 'TEXT',
            'preferred_categories': 'TEXT',
            'is_admin': 'BOOLEAN DEFAULT 0',
            'profile_image': 'TEXT',
            'saved_recommendations': 'TEXT'
        }

        for col, coltype in needed.items():
            if col not in existing_cols:
                sql = f"ALTER TABLE user ADD COLUMN {col} {coltype};"
                try:
                    conn.execute(text(sql))
                    migrations.append(col)
                except Exception:
                    # ignore individual failures but continue
                    pass

        if migrations:
            print(f"Applied lightweight migrations (added columns): {', '.join(migrations)}")
        conn.close()
    except Exception as e:
        # Jika terjadi masalah saat migration, lanjutkan dan biarkan operasi berikutnya
        print('Warning: migration check failed:', e)

    # Seed akun admin default jika belum ada
    try:
        admin_user = User.query.filter_by(username='admin').first()
        if not admin_user:
            admin = User(
                username='admin',
                password=generate_password_hash('admin123'),
                is_admin=True
            )
            db.session.add(admin)
            db.session.commit()
            print('Admin user created: username=admin password=admin123')
    except Exception:
        # Jika skema DB masih tidak cocok, print pesan dan lanjut
        print('Warning: could not seed admin user automatically (DB schema mismatch)')

# Ensure tables for any newly added models (e.g., Comment) are present
with app.app_context():
    try:
        db.create_all()
    except Exception:
        logging.exception('Error creating database tables for new models')

# --- 3. MODEL REKOMENDASI (CONTENT-BASED) ---
try:
    # Muat Data dan Persiapan
    df = pd.read_csv('data.csv')
    # Sertakan kolom 'partner' dari CSV agar rekomendasi berdasarkan partner bisa digunakan
    places_df = df.drop_duplicates(subset=['Place_Id'])[['Place_Id', 'Place_Name', 'Description', 'Category', 'City', 'Rating', 'partner']].reset_index(drop=True)
    places_df.fillna('', inplace=True) 
    
    # Tambahkan image path: cek apakah ada file lokal di static/images (manual via Explorer)
    img_dir = os.path.join(app.static_folder, 'images')

    def slugify(name: str) -> str:
        s = name.lower()
        s = re.sub(r"[^a-z0-9]+", "-", s)
        s = s.strip('-')
        return s

    def find_local_image(place_id, place_name):
        # Prioritaskan file dengan pola place_<id>.* lalu nama tempat
        patterns = [f'place_{place_id}.*', f"{slugify(place_name)}.*"]
        for p in patterns:
            matches = glob.glob(os.path.join(img_dir, p))
            if matches:
                return os.path.join('images', os.path.basename(matches[0]))
        return None

    image_paths = []
    for i, row in places_df.iterrows():
        local = find_local_image(row['Place_Id'], row['Place_Name'])
        if local:
            image_paths.append(local)
        else:
            # fallback ke Unsplash berdasarkan kategori (random)
            cat = row['Category'] if row['Category'] else 'landscape'
            image_paths.append(f'https://source.unsplash.com/800x600/?{cat.replace(" ", "-")},landscape')

    places_df['image_path'] = image_paths
    # Detect existing thumbnails (created by admin uploads). Use thumb file if present.
    for i, row in places_df.iterrows():
        pid = row['Place_Id']
        thumb_file = os.path.join(img_dir, f"thumb_place_{pid}.jpg")
        if os.path.exists(thumb_file):
            places_df.at[i, 'thumb_path'] = os.path.join('images', os.path.basename(thumb_file))
        else:
            places_df.at[i, 'thumb_path'] = ''
    # Apply any persisted overrides (set by admin uploads) so uploaded images survive restarts
    try:
        overrides = load_image_overrides()
        if overrides:
            for key, path in overrides.items():
                try:
                    pid = int(key)
                    idxs = places_df[places_df['Place_Id'] == pid].index
                    if not idxs.empty:
                        # normalize stored path: use forward slashes and remove any leading '/static/' or leading '/'
                        p = path.replace('\\', '/') if isinstance(path, str) else path
                        if isinstance(p, str):
                            if p.startswith('/static/'):
                                p = p[len('/static/'):]
                            p = p.lstrip('/')
                        places_df.at[idxs[0], 'image_path'] = p
                        logging.info('Applied image override for Place_Id %s -> %s', pid, path)
                    else:
                        logging.warning('Image override for unknown Place_Id: %s', pid)
                except Exception:
                    logging.exception('Invalid override key in image overrides: %s', key)
    except Exception:
        logging.exception('Error while applying image overrides')
    
    # Fitur untuk Coba: Ambil 10 tempat terpopuler (Rating tertinggi)
    TOP_PLACES = places_df.sort_values(by='Rating', ascending=False).head(10).to_dict('records')
    PLACE_CATEGORIES = sorted(places_df['Category'].unique().tolist())
    PLACE_NAMES = sorted(places_df['Place_Name'].unique().tolist())

    # Content-Based Logic
    places_df['combined_features'] = places_df['Description'] + " " + places_df['Category'] + " " + places_df['City']
    tfidf = TfidfVectorizer(stop_words='english')
    tfidf_matrix = tfidf.fit_transform(places_df['combined_features'])
    cosine_sim = cosine_similarity(tfidf_matrix, tfidf_matrix)
    indices = pd.Series(places_df.index, index=places_df['Place_Name']).drop_duplicates()
    MODEL_LOADED = True
    
except Exception as e:
    print(f"ERROR: Gagal memuat data atau model rekomendasi: {e}")
    MODEL_LOADED = False
    TOP_PLACES = []
    PLACE_CATEGORIES = []
    PLACE_NAMES = []

def get_recommendations(place_name, cosine_sim=cosine_sim, df=places_df, indices=indices):
    """Fungsi Content-Based Filtering dengan rekomendasi partner dari data CSV"""
    if not MODEL_LOADED or place_name not in indices:
        return []

    idx = indices[place_name]
    sim_scores = list(enumerate(cosine_sim[idx]))
    sim_scores = sorted(sim_scores, key=lambda x: x[1], reverse=True)
    sim_scores = sim_scores[1:11]  # 10 teratas (kecuali dirinya sendiri)
    place_indices = [i[0] for i in sim_scores]
    
    recommendations = []
    selected_place = df[df['Place_Name'] == place_name].iloc[0]
    
    for idx in place_indices:
        place = df.iloc[idx].copy()
        # Gunakan partner dari data CSV jika tersedia
            
            # sertakan juga partner dan description dari CSV supaya filter partner dapat dilakukan
        place_dict = place[['Place_Id', 'Place_Name', 'Category', 'City', 'Rating', 'Description', 'partner', 'image_path']].to_dict()
        # Gunakan partner dari CSV atau nilai default jika tidak ada
        place_dict['recommended_partner'] = place_dict.get('partner', 'Tour Guide Umum')
        recommendations.append(place_dict)
    return recommendations

# --- 4. BLUEPRINT OTENTIKASI (AUTH) ---
auth = Blueprint('auth', __name__)

@auth.route('/login', methods=['GET', 'POST'])
def login():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))
        
    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        
        user = User.query.filter_by(username=username).first()
        
        if not user or not check_password_hash(user.password, password):
            flash('Login Gagal. Periksa Username dan Password Anda.', 'danger')
            return redirect(url_for('auth.login'))
            
        login_user(user)
        return redirect(url_for('main.index'))
        
    return render_template('login.html')

@auth.route('/register', methods=['GET', 'POST'])
def register():
    if current_user.is_authenticated:
        return redirect(url_for('main.index'))

    if request.method == 'POST':
        username = request.form.get('username')
        password = request.form.get('password')
        location = request.form.get('location')
        dob_str = request.form.get('dob')
        phone = request.form.get('phone')
        preferred = request.form.getlist('preferred_categories')  # list dari checkbox

        user = User.query.filter_by(username=username).first()

        if user:
            flash('Username sudah terdaftar. Silakan gunakan username lain.', 'warning')
            return redirect(url_for('auth.register'))

        # Parse tanggal lahir jika diberikan
        dob = None
        if dob_str:
            try:
                dob = datetime.strptime(dob_str, '%Y-%m-%d').date()
            except ValueError:
                dob = None

        pref_str = ','.join(preferred) if preferred else None

        new_user = User(
            username=username,
            password=generate_password_hash(password),
            location=location or None,
            dob=dob,
            phone=phone or None,
            preferred_categories=pref_str,
        )
        db.session.add(new_user)
        db.session.commit()

        flash('Registrasi berhasil! Silakan login.', 'success')
        return redirect(url_for('auth.login'))
        
    # Kirim daftar kategori agar bisa dipilih di form (jika tersedia)
    return render_template('register.html', categories=PLACE_CATEGORIES)

@auth.route('/logout', methods=['GET', 'POST'])
@login_required
def logout():
    logout_user()
    flash('Anda telah berhasil logout.', 'success')
    return redirect(url_for('auth.login'))

# --- 5. BLUEPRINT UTAMA (MAIN) ---
main = Blueprint('main', __name__)

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in {'png', 'jpg', 'jpeg', 'gif'}

@main.route('/')
@login_required # Hanya bisa diakses setelah login
def index():
    # Daftar pilihan partner wisata
    partner_choices = [
        'sendiri',     # Solo traveler
        'teman',       # With friends
        'keluarga'     # With family
    ]
    
    # Tampilkan 10 tempat terpopuler atau hasil pencarian
    selected_category = request.args.get('category', None)
    q = request.args.get('q', '').strip()

    if q:
        # simple case-insensitive substring search on Place_Name, Category, City
        mask = (
            places_df['Place_Name'].str.contains(q, case=False, na=False) |
            places_df['Category'].str.contains(q, case=False, na=False) |
            places_df['City'].str.contains(q, case=False, na=False)
        )
        places = places_df[mask].sort_values(by='Rating', ascending=False)
    else:
        if selected_category and selected_category in PLACE_CATEGORIES:
            places = places_df[places_df['Category'] == selected_category].sort_values(
                by='Rating', ascending=False
            ).head(10)
        else:
            # Jika user telah menyimpan preferensi kategori, gunakan itu untuk rekomendasi awal
            if current_user.is_authenticated and getattr(current_user, 'preferred_categories', None):
                prefs = [p for p in (current_user.preferred_categories or '').split(',') if p]
                if prefs:
                    places = places_df[places_df['Category'].isin(prefs)].sort_values(by='Rating', ascending=False).head(10)
                else:
                    places = places_df.sort_values(by='Rating', ascending=False).head(10)
            else:
                places = places_df.sort_values(by='Rating', ascending=False).head(10)
    
    # Prepare each place with proper image path
    filtered_places = []
    for _, place in places.iterrows():
        place_dict = place.to_dict()
        # Prefer thumbnail if available, otherwise use the image_path from places_df.
        # Fallback to a constructed filename using place id to preserve previous behavior.
        img = place.get('thumb_path') or place.get('image_path') or f'images/place_{place["Place_Id"]}.jpg'
        # normalize non-http image paths so templates calling url_for('static', filename=...) get correct filenames
        if isinstance(img, str) and not img.startswith('http'):
            img = img.replace('\\', '/')
            if img.startswith('/static/'):
                img = img[len('/static/'):]
            img = img.lstrip('/')
        place_dict['image_path'] = img
        filtered_places.append(place_dict)
        
    return render_template('index.html', 
                         top_places=filtered_places,
                         categories=PLACE_CATEGORIES,
                         place_names=PLACE_NAMES,
                         error_model=not MODEL_LOADED,
                         selected_category=selected_category,
                         partner=partner_choices)

@main.route('/recommend', methods=['POST'])
@login_required
def recommend():
    # New flow: user selects a category and a partner (who they'll travel with)
    selected_partner = request.form.get('partner')
    selected_category = request.form.get('category')

    if not selected_partner:
        flash('Harap pilih dengan siapa Anda akan berwisata.', 'danger')
        return redirect(url_for('main.index'))

    if not selected_category:
        flash('Harap pilih kategori wisata.', 'danger')
        return redirect(url_for('main.index'))

    sel = selected_partner.strip().lower()

    # Ambil tempat berdasarkan kategori dan urutkan berdasarkan rating
    base_df = places_df[places_df['Category'] == selected_category].sort_values(by='Rating', ascending=False)

    filtered_recommendations = []
    
    # Iterate through places and prioritize those with matching partner from CSV
    for _, row in base_df.iterrows():
        rec = row[['Place_Id', 'Place_Name', 'Category', 'City', 'Rating', 'Description', 'partner', 'image_path']].to_dict()
        
        # Directly use partner from CSV data
        csv_partner = str(rec.get('partner', '')).strip().lower()
        rec['recommended_partner'] = rec.get('partner', 'Tour Guide Umum')
        
        # If partner matches exactly what user wants or no specific partner in CSV
        if csv_partner == sel or not csv_partner:
            filtered_recommendations.append(rec)

    # If none matched exactly, include places with high ratings as fallback
    if not filtered_recommendations:
        # Filter by rating threshold and limit results
        high_rated = base_df[base_df['Rating'] >= 4.0].head(10)
        for _, row in high_rated.iterrows():
            rec = row[['Place_Id', 'Place_Name', 'Category', 'City', 'Rating', 'Description', 'partner', 'image_path']].to_dict()
            # Use partner from CSV or fallback to general recommendation
            rec['recommended_partner'] = rec.get('partner', 'Tour Guide Umum')
            filtered_recommendations.append(rec)

    # Limit to top 10 recommendations
    filtered_recommendations = filtered_recommendations[:10]

    return render_template('recommendations.html',
                           category=selected_category,
                           partner=selected_partner,
                           recommendations=filtered_recommendations)


@main.route('/profile', methods=['GET', 'POST'])
@login_required
def profile():
    # Halaman profil pengguna: tampilkan dan bisa update preferensi dasar
    if request.method == 'POST':
        # support file upload for profile image
        location = request.form.get('location')
        dob_str = request.form.get('dob')
        phone = request.form.get('phone')
        preferred = request.form.getlist('preferred_categories')

        # parse dob
        dob = None
        if dob_str:
            try:
                dob = datetime.strptime(dob_str, '%Y-%m-%d').date()
            except ValueError:
                dob = None

        # handle profile image upload
        if 'profile_image' in request.files:
            file = request.files['profile_image']
            if file and file.filename:
                if allowed_file(file.filename):
                    # ensure profile images folder exists
                    profile_dir = os.path.join(app.static_folder, 'images', 'profiles')
                    os.makedirs(profile_dir, exist_ok=True)
                    ext = file.filename.rsplit('.', 1)[1].lower()
                    filename = f'profile_{current_user.id}.{ext}'
                    save_path = os.path.join(profile_dir, filename)
                    file.save(save_path)
                    # store relative path used by templates
                    current_user.profile_image = f'images/profiles/{filename}'
                else:
                    flash('Format foto tidak diizinkan. Gunakan png/jpg/jpeg/gif.', 'danger')

        current_user.location = location or None
        current_user.dob = dob
        current_user.phone = phone or None
        current_user.preferred_categories = ','.join(preferred) if preferred else None
        db.session.commit()
        flash('Profil berhasil diperbarui.', 'success')
        return redirect(url_for('main.profile'))

    # Untuk GET, kirim data user dan daftar kategori serta rekomendasi yang disimpan
    user_prefs = (current_user.preferred_categories or '').split(',') if current_user.preferred_categories else []

    # Prepare saved recommendations (list of place dicts) from saved_recommendations column
    saved_places = []
    saved_str = (current_user.saved_recommendations or '').strip()
    if saved_str:
        try:
            ids = [int(x) for x in saved_str.split(',') if x.strip()]
            for pid in ids:
                m = places_df[places_df['Place_Id'] == pid]
                if not m.empty:
                    rec = m.iloc[0][['Place_Id', 'Place_Name', 'Category', 'City', 'Rating', 'image_path']].to_dict()
                    saved_places.append(rec)
        except Exception:
            saved_places = []

    # Load user's comment history to show on profile
    user_comments = []
    try:
        comments = Comment.query.filter_by(user_id=current_user.id).order_by(Comment.created_at.desc()).all()
        for c in comments:
            try:
                m = places_df[places_df['Place_Id'] == c.place_id]
                if not m.empty:
                    place_name = m.iloc[0]['Place_Name']
                    image_path = m.iloc[0]['image_path']
                else:
                    place_name = 'Unknown'
                    image_path = None
            except Exception:
                place_name = 'Unknown'
                image_path = None

            user_comments.append({
                'id': c.id,
                'place_id': c.place_id,
                'place_name': place_name,
                'image_path': image_path,
                'comment_text': c.comment_text,
                'created_at': c.created_at
            })
    except Exception:
        logging.exception('Failed to load user comments')
        user_comments = []

    return render_template('profile.html', user=current_user, categories=PLACE_CATEGORIES, user_prefs=user_prefs, saved_places=saved_places, user_comments=user_comments)


@main.route('/admin', methods=['GET'])
@login_required
def admin():
    if not getattr(current_user, 'is_admin', False):
        flash('Akses ditolak: halaman admin hanya untuk admin.', 'danger')
        return redirect(url_for('main.index'))

    # Ambil daftar tempat wisata dan pengguna
    places = places_df.to_dict('records')
    users = User.query.all()
    return render_template('admin.html', places=places, users=users)


# Halaman detail tempat wisata
@main.route('/place/<int:place_id>', methods=['GET'])
@login_required
def place_detail(place_id):
    # Pass API key ke template
    maps_api_key = app.config.get('GOOGLE_MAPS_API_KEY')
    
    # Cari place berdasarkan Place_Id di DataFrame original (df) untuk mendapatkan semua informasi
    match_full = df[df['Place_Id'] == place_id]
    if match_full.empty:
        flash('Tempat wisata tidak ditemukan.', 'danger')
        return redirect(url_for('main.index'))

    # Ambil data lengkap dari CSV
    place = {
        'Place_Id': int(match_full.iloc[0]['Place_Id']),
        'Place_Name': match_full.iloc[0]['Place_Name'],
        'Description': match_full.iloc[0]['Description'],
        'Category': match_full.iloc[0]['Category'],
        'City': match_full.iloc[0]['City'],
        'Price': float(match_full.iloc[0]['Price']) if not pd.isna(match_full.iloc[0]['Price']) else 0,
        'Rating': float(match_full.iloc[0]['Rating']) if not pd.isna(match_full.iloc[0]['Rating']) else 0,
        'Time_Minutes': float(match_full.iloc[0]['Time_Minutes']) if not pd.isna(match_full.iloc[0]['Time_Minutes']) else None,
        'Lat': float(match_full.iloc[0]['Lat']) if not pd.isna(match_full.iloc[0]['Lat']) else None,
        'Long': float(match_full.iloc[0]['Long']) if not pd.isna(match_full.iloc[0]['Long']) else None,
        'temperatur': match_full.iloc[0]['temperatur'],
        'partner': match_full.iloc[0]['partner'],
        'image_path': places_df[places_df['Place_Id'] == place_id].iloc[0]['image_path']
    }

    # Dapatkan rekomendasi serupa berdasarkan nama tempat (jika model tersedia)
    similar = []
    try:
        similar = get_recommendations(place['Place_Name'])
    except Exception:
        similar = []

    # Tambahkan Place_Id ke setiap rekomendasi agar bisa dilink ke halaman detail
    for r in similar:
        m = places_df[places_df['Place_Name'] == r.get('Place_Name')]
        if not m.empty:
            r['Place_Id'] = int(m.iloc[0]['Place_Id'])
        else:
            r['Place_Id'] = None


    # Get existing ratings for this place
    ratings = Rating.query.filter_by(place_id=place_id)\
        .order_by(Rating.created_at.desc())\
        .all()
    
    # Convert to dict for template
    ratings = [r.to_dict() for r in ratings]
    
    # Calculate average rating
    if ratings:
        avg_rating = sum(r['rating'] for r in ratings) / len(ratings)
    else:
        avg_rating = place['Rating']  # use existing rating from CSV

    return render_template('place_detail.html', 
                           place=place, 
                           recommendations=similar,
                           maps_api_key=maps_api_key,
                           ratings=ratings,
                           avg_rating=avg_rating)

@main.route('/place/<int:place_id>/rate', methods=['POST'])
@login_required
def rate_place(place_id):
    """Handle rating submission for a place."""
    rating_value = request.form.get('rating', type=int)
    comment = request.form.get('comment', '').strip()
    
    if not rating_value or rating_value < 1 or rating_value > 5:
        flash('Rating harus antara 1-5 bintang.', 'danger')
        return redirect(url_for('main.place_detail', place_id=place_id))
        
    # Check if user already rated this place
    existing = Rating.query.filter_by(
        user_id=current_user.id,
        place_id=place_id
    ).first()
    
    if existing:
        # Update existing rating
        existing.rating = rating_value
        existing.comment = comment
        existing.created_at = datetime.utcnow()
        flash('Rating Anda telah diperbarui.', 'success')
    else:
        # Create new rating
        rating = Rating(
            place_id=place_id,
            user_id=current_user.id,
            rating=rating_value,
            comment=comment
        )
        db.session.add(rating)
        flash('Terima kasih atas rating Anda!', 'success')
    
    try:
        db.session.commit()
        
        # Update average rating in places_df
        ratings = Rating.query.filter_by(place_id=place_id).all()
        if ratings:
            new_avg = sum(r.rating for r in ratings) / len(ratings)
            idx = places_df[places_df['Place_Id'] == place_id].index
            if not idx.empty:
                places_df.at[idx[0], 'Rating'] = new_avg
                logging.info('Updated average rating for Place_Id %s to %.1f', place_id, new_avg)
        # If the user submitted a non-empty comment, create or update a Comment record
        try:
            if comment:
                existing_comment = Comment.query.filter_by(user_id=current_user.id, place_id=place_id).first()
                if existing_comment:
                    existing_comment.comment_text = comment
                    existing_comment.created_at = datetime.utcnow()
                    logging.info('Updated Comment for user %s place %s', current_user.id, place_id)
                else:
                    new_comment = Comment(user_id=current_user.id, place_id=place_id, comment_text=comment, created_at=datetime.utcnow())
                    db.session.add(new_comment)
                    logging.info('Created Comment for user %s place %s', current_user.id, place_id)
                db.session.commit()
        except Exception:
            logging.exception('Failed to create/update comment for rating')
    except Exception as e:
        logging.exception('Error saving rating: %s', e)
        flash('Terjadi kesalahan saat menyimpan rating.', 'danger')
    
    return redirect(url_for('main.place_detail', place_id=place_id))

@main.route('/admin/toggle_admin/<int:user_id>', methods=['POST'])
@login_required
def toggle_admin(user_id):
    if not current_user.is_admin:
        flash('Akses ditolak: hanya admin yang dapat mengubah status admin pengguna.', 'danger')
        return redirect(url_for('main.index'))
    
    user = db.session.get(User, user_id)
    if not user:
        flash('Pengguna tidak ditemukan.', 'danger')
    elif user.id == current_user.id:
        flash('Anda tidak dapat mengubah status admin Anda sendiri.', 'warning')
    else:
        user.is_admin = not user.is_admin
        db.session.commit()
        flash(f'Status admin untuk {user.username} telah {"diaktifkan" if user.is_admin else "dinonaktifkan"}.', 'success')
    
    return redirect(url_for('main.admin'))

@main.route('/admin/delete_user/<int:user_id>', methods=['POST'])
@login_required
def delete_user(user_id):
    if not current_user.is_admin:
        flash('Akses ditolak: hanya admin yang dapat menghapus pengguna.', 'danger')
        return redirect(url_for('main.index'))
    
    user = db.session.get(User, user_id)
    if not user:
        flash('Pengguna tidak ditemukan.', 'danger')
    elif user.id == current_user.id:
        flash('Anda tidak dapat menghapus akun Anda sendiri.', 'warning')
    else:
        db.session.delete(user)
        db.session.commit()
        flash(f'Pengguna {user.username} telah dihapus.', 'success')
    
    return redirect(url_for('main.admin'))


@main.route('/save_recommendation/<int:place_id>', methods=['POST'])
@login_required
def save_recommendation(place_id):
    """Toggle save/unsave a recommended place for the current user."""
    # load existing saved ids
    saved = set()
    if current_user.saved_recommendations:
        try:
            saved = {int(x) for x in (current_user.saved_recommendations or '').split(',') if x.strip()}
        except Exception:
            saved = set()

    if place_id in saved:
        saved.remove(place_id)
        flash('Destinasi dihapus dari daftar tersimpan.', 'success')
    else:
        saved.add(place_id)
        flash('Destinasi disimpan ke daftar Anda.', 'success')

    current_user.saved_recommendations = ','.join(str(x) for x in sorted(saved)) if saved else None
    db.session.commit()

    # If the request was made via AJAX (fetch/X-Requested-With), return JSON with the new saved state.
    is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest' or request.headers.get('Accept') == 'application/json'
    if is_ajax:
        try:
            return jsonify({
                'success': True,
                'saved': place_id in saved,
                'saved_ids': sorted(list(saved))
            })
        except Exception:
            return jsonify({'success': False}), 500

    # Avoid redirecting back to POST-only endpoints (like /recommend) which will cause Method Not Allowed.
    # Use referrer when safe (a GET-capable URL), otherwise redirect to index.
    ref = request.referrer
    try:
        if ref:
            # parse path portion
            from urllib.parse import urlparse
            p = urlparse(ref).path or ''
            # if path is the POST-only recommend endpoint, redirect to index instead
            if p.rstrip('/') == url_for('main.recommend'):
                return redirect(url_for('main.index'))
            return redirect(ref)
    except Exception:
        pass
    return redirect(url_for('main.index'))

@main.route('/upload_image/<int:place_id>', methods=['POST'])
@login_required
def upload_image(place_id):
    # Hanya admin yang boleh mengupload gambar via endpoint ini
    if not getattr(current_user, 'is_admin', False):
        flash('Akses ditolak: hanya admin yang dapat mengupload gambar.', 'danger')
        return redirect(url_for('main.index'))

    if 'image' not in request.files:
        flash('Tidak ada file yang dipilih', 'danger')
        return redirect(url_for('main.admin'))

    file = request.files['image']
    if file.filename == '':
        flash('Tidak ada file yang dipilih', 'danger')
        return redirect(url_for('main.admin'))

    if file and allowed_file(file.filename):
        # Membuat nama file yang aman: place_<id>.<ext>
        ext = file.filename.rsplit('.', 1)[1].lower()
        filename = f"place_{place_id}.{ext}"
        # Simpan file
        save_to = os.path.join(app.static_folder, 'images', filename)
        try:
            file.save(save_to)
        except Exception as e:
            logging.exception('Failed to save uploaded image to %s: %s', save_to, e)
            flash('Gagal menyimpan file ke server.', 'danger')
            return redirect(url_for('main.admin'))

        # Verify file exists after save
        if not os.path.exists(save_to):
            logging.error('Uploaded file does not exist after save: %s', save_to)
            flash('Terjadi masalah saat menyimpan file.', 'danger')
            return redirect(url_for('main.admin'))

        # Update path gambar di DataFrame (in-memory) and persist override
        new_rel_path = f'images/{filename}'
        updated = False
        try:
            idxs = places_df[places_df['Place_Id'] == place_id].index
            if not idxs.empty:
                places_df.at[idxs[0], 'image_path'] = new_rel_path
                updated = True
                logging.info('Updated in-memory image_path for Place_Id %s -> %s', place_id, new_rel_path)
            else:
                logging.warning('Could not find Place_Id %s in places_df to update image_path', place_id)
        except Exception as e:
            logging.exception('Error updating places_df for Place_Id %s: %s', place_id, e)

        # Try to generate a thumbnail (square) for consistent thumbnails in lists
        try:
            if HAVE_PIL:
                with Image.open(save_to) as im:
                    # convert to RGB to ensure JPEG compatibility
                    if im.mode not in ('RGB', 'RGBA'):
                        im = im.convert('RGB')
                    # center-crop to square then resize to 300x300
                    w, h = im.size
                    side = min(w, h)
                    left = (w - side) // 2
                    top = (h - side) // 2
                    right = left + side
                    bottom = top + side
                    im_cropped = im.crop((left, top, right, bottom))
                    im_cropped = im_cropped.resize((300, 300), Image.LANCZOS)
                    thumb_filename = f'thumb_place_{place_id}.jpg'
                    thumb_path = os.path.join(app.static_folder, 'images', thumb_filename)
                    im_cropped.save(thumb_path, format='JPEG', quality=85, optimize=True)
                    thumb_rel = f'images/{thumb_filename}'
                    if not idxs.empty:
                        places_df.at[idxs[0], 'thumb_path'] = thumb_rel
                    logging.info('Generated thumbnail for Place_Id %s -> %s', place_id, thumb_rel)
            else:
                logging.info('Pillow not available; skipping thumbnail generation')
        except Exception:
            logging.exception('Failed to generate thumbnail for uploaded image')

        # Persist to overrides so it survives restarts
        try:
            overrides = load_image_overrides() or {}
            overrides[str(place_id)] = new_rel_path
            ok = save_image_overrides(overrides)
            if not ok:
                flash('Gambar disimpan di server tetapi gagal menyimpan metadata. Hubungi admin.', 'warning')
            else:
                flash('Gambar berhasil diunggah', 'success')
        except Exception as e:
            logging.exception('Failed to persist image override for Place_Id %s: %s', place_id, e)
            flash('Gambar disimpan tetapi terjadi kesalahan saat menyimpan metadata.', 'warning')
    else:
        flash('Format file tidak diizinkan', 'danger')

    return redirect(url_for('main.admin'))

# --- 6. REGISTRASI BLUEPRINT ---
app.register_blueprint(auth)
app.register_blueprint(main)

# Arahkan root URL ke index di blueprint 'main'
@app.route('/home')
def home():
    return redirect(url_for('main.index'))

if __name__ == '__main__':
    app.run(debug=True)