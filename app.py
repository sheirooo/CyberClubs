from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, session, current_app
import requests
import os
from flask_login import LoginManager, login_user, logout_user, login_required, current_user
from sqlalchemy import or_, func
from config import Config
from models import (
    db,
    User,
    Owner,
    Admin,
    Club,
    Tariff,
    TariffCategory,
    Master,
    Booking,
    Review,
    Payment,
    SubscriptionPlan,
    OwnerSubscription,
    Notification,
    SupportThread,
    SupportMessage,
    HOURLY_TARIFF_NAME,
)
from datetime import datetime, date, time, timedelta
from werkzeug.security import generate_password_hash
import re

app = Flask(__name__)
app.config.from_object(Config)

# Инициализация расширений
db.init_app(app)


@app.template_filter('ru_clubs_word')
def ru_clubs_word(n):
    """Склонение: 1 клуб, 2 клуба, 5 клубов."""
    try:
        n = int(n)
    except (TypeError, ValueError):
        return 'клубов'
    if n % 10 == 1 and n % 100 != 11:
        return 'клуб'
    if n % 10 in (2, 3, 4) and n % 100 not in (12, 13, 14):
        return 'клуба'
    return 'клубов'


login_manager = LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'
login_manager.login_message = 'Пожалуйста, войдите в систему для доступа к этой странице.'

@login_manager.user_loader
def load_user(user_id):
    """Загрузка пользователя для Flask-Login"""
    try:
        # Парсим user_id с префиксом типа (user:1, owner:1, admin:1)
        if ':' in str(user_id):
            user_type, user_id_int = str(user_id).split(':', 1)
            user_id_int = int(user_id_int)
            
            if user_type == 'admin':
                return Admin.query.get(user_id_int)
            elif user_type == 'user':
                return User.query.get(user_id_int)
            elif user_type == 'owner':
                return Owner.query.get(user_id_int)
        else:
            # Обратная совместимость: если нет префикса, пробуем все типы
            # ВАЖНО: при конфликтах ID проверяем все типы и возвращаем того, кто существует
            user_id_int = int(user_id)
            
            # Проверяем все типы одновременно
            admin = Admin.query.get(user_id_int)
            user = User.query.get(user_id_int)
            owner = Owner.query.get(user_id_int)
            
            # Если найден только один тип - возвращаем его
            found = []
            if admin:
                found.append(('admin', admin))
            if user:
                found.append(('user', user))
            if owner:
                found.append(('owner', owner))
            
            if len(found) == 1:
                return found[0][1]
            elif len(found) > 1:
                # Конфликт ID - возвращаем первого (это временное решение)
                # В идеале нужно использовать email из сессии для определения типа
                # Но для обратной совместимости возвращаем первого найденного
                return found[0][1]
            else:
                return None
    except (ValueError, TypeError):
        pass
    return None

# Функции валидации
def validate_russian_name(name):
    """Проверка, что имя содержит только русские буквы (кириллица)"""
    if not name or not name.strip():
        return False
    # Убираем лишние пробелы
    name = name.strip()
    # Проверяем, что все символы - это кириллица, пробелы, дефисы или апострофы
    # Используем явный диапазон Unicode для кириллицы
    # А-Я: U+0410-U+042F, а-я: U+0430-U+044F, Ё: U+0401, ё: U+0451
    for char in name:
        code = ord(char)
        # Кириллица: А-Я (1040-1071), а-я (1072-1103), Ё (1025), ё (1105)
        # Пробелы, дефис, апостроф
        if not ((1040 <= code <= 1071) or  # А-Я
                (1072 <= code <= 1103) or  # а-я
                code == 1025 or            # Ё
                code == 1105 or            # ё
                char in [' ', '-', "'"]):  # пробел, дефис, апостроф
            return False
    return True

def validate_email(email):
    """Проверка, что email содержит символ @"""
    if not email or not email.strip():
        return False
    return '@' in email

def validate_phone(phone):
    """Проверка, что телефон начинается с +7 и имеет длину 12 символов"""
    if not phone or not phone.strip():
        return False
    phone = phone.strip()
    phone_clean = re.sub(r'[\s\(\)\-]', '', phone)
    return phone_clean.startswith('+7') and len(phone_clean) == 12 and phone_clean[2:].isdigit()


def ensure_hourly_tariff(club_id):
    """Гарантирует услугу «Почасовой тариф» и категорию для клуба (для бронирования по времени)."""
    cat = TariffCategory.query.filter_by(name=HOURLY_TARIFF_NAME).first()
    if not cat:
        cat = TariffCategory(
            name=HOURLY_TARIFF_NAME,
            description='Почасовая оплата игрового времени'
        )
        db.session.add(cat)
        db.session.commit()
    svc = Tariff.query.filter_by(club_id=club_id, name=HOURLY_TARIFF_NAME).first()
    if svc:
        return svc
    svc = Tariff(
        club_id=club_id,
        category_id=cat.id,
        name=HOURLY_TARIFF_NAME,
        description='Стоимость указана за 1 час; итог считается по выбранному интервалу',
        price=100.00,
        duration_minutes=60,
        is_active=True,
        status='active',
    )
    db.session.add(svc)
    db.session.commit()
    return svc


LEGACY_CAR_SERVICE_CATEGORY_NAMES = frozenset({
    'Диагностика', 'Ремонт двигателя', 'Ремонт подвески', 'Кузовной ремонт',
    'Шиномонтаж', 'Автоэлектрика', 'ТО',
})


def club_tariff_categories():
    """Категории тарифов для компьютерных клубов (без посторонних категорий)."""
    hourly = TariffCategory.query.filter_by(name=HOURLY_TARIFF_NAME).first()
    if not hourly:
        hourly = TariffCategory(
            name=HOURLY_TARIFF_NAME,
            description='Почасовая оплата игрового времени',
        )
        db.session.add(hourly)
        db.session.commit()
    result = []
    for c in TariffCategory.query.order_by(TariffCategory.name).all():
        if c.name in LEGACY_CAR_SERVICE_CATEGORY_NAMES:
            continue
        nl = (c.name or '').lower()
        if 'автомобил' in nl:
            continue
        result.append(c)
    return result


def allowed_tariff_category_ids():
    return {c.id for c in club_tariff_categories()}


def update_booking_statuses():
    """Автоматически завершает прошедшие подтвержденные бронирования."""
    now = datetime.now()
    to_complete = []
    confirmed = Booking.query.filter_by(status='confirmed').all()
    for booking in confirmed:
        if booking.end_datetime() < now:
            to_complete.append(booking)
    for booking in to_complete:
        booking.status = 'completed'
    if to_complete:
        db.session.commit()

with app.app_context():
    # ВАЖНО: Сначала выполняем миграции, потом создаем таблицы
    # Это гарантирует, что колонки будут добавлены до того, как SQLAlchemy закэширует структуру
    try:
        import sqlite3
        db_uri = app.config['SQLALCHEMY_DATABASE_URI']
        if db_uri.startswith('sqlite:///'):
            db_path = db_uri.replace('sqlite:///', '')
            if not os.path.isabs(db_path):
                db_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), db_path)
            
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                
                # Добавляем balance в owners ПЕРЕД созданием таблиц
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='owners'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(owners)")
                    owner_cols = [row[1] for row in cursor.fetchall()]
                    if 'balance' not in owner_cols:
                        cursor.execute("ALTER TABLE owners ADD COLUMN balance NUMERIC(10, 2) DEFAULT 0.00")
                        conn.commit()
                        cursor.execute("UPDATE owners SET balance = 0.00 WHERE balance IS NULL")
                        conn.commit()
                
                # Добавляем колонки модерации в reviews
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='reviews'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(reviews)")
                    existing_cols = [row[1] for row in cursor.fetchall()]
                    cols_to_add = [
                        ('is_moderated', 'INTEGER DEFAULT 0'),
                        ('is_approved', 'INTEGER DEFAULT 1'),
                        ('moderation_comment', 'TEXT'),
                        ('moderated_at', 'TEXT'),
                        ('moderated_by', 'INTEGER')
                    ]
                    for col_name, col_def in cols_to_add:
                        if col_name not in existing_cols:
                            try:
                                cursor.execute(f"ALTER TABLE reviews ADD COLUMN {col_name} {col_def}")
                            except Exception:
                                pass
                    conn.commit()
                
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bookings'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(bookings)")
                    booking_cols = [row[1] for row in cursor.fetchall()]
                    if 'booking_end_time' not in booking_cols:
                        try:
                            cursor.execute("ALTER TABLE bookings ADD COLUMN booking_end_time TEXT")
                            conn.commit()
                        except Exception:
                            pass
                
                conn.close()
    except Exception:
        pass

    # SQLite: переименование устаревших имён таблицы и колонок -> clubs / club_id
    try:
        import sqlite3
        db_uri = app.config['SQLALCHEMY_DATABASE_URI']
        if db_uri.startswith('sqlite:///'):
            db_path = db_uri.replace('sqlite:///', '')
            if not os.path.isabs(db_path):
                base_dir = os.path.dirname(os.path.abspath(__file__))
                instance_path = os.path.join(base_dir, 'instance', db_path)
                root_path = os.path.join(base_dir, db_path)
                if os.path.exists(instance_path):
                    db_path = instance_path
                elif os.path.exists(root_path):
                    db_path = root_path
                else:
                    db_path = instance_path
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='autoservices'")
                has_old = cursor.fetchone()
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='clubs'")
                has_new = cursor.fetchone()
                if has_old and not has_new:
                    try:
                        cursor.execute('ALTER TABLE autoservices RENAME TO clubs')
                        conn.commit()
                    except Exception:
                        pass
                for tbl in ('services', 'masters', 'bookings', 'reviews', 'notifications'):
                    cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name=?", (tbl,))
                    if not cursor.fetchone():
                        continue
                    cursor.execute('PRAGMA table_info(%s)' % tbl)
                    cols = [row[1] for row in cursor.fetchall()]
                    if 'autoservice_id' in cols and 'club_id' not in cols:
                        try:
                            cursor.execute('ALTER TABLE %s RENAME COLUMN autoservice_id TO club_id' % tbl)
                            conn.commit()
                        except Exception:
                            pass
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscription_plans'")
                if cursor.fetchone():
                    cursor.execute('PRAGMA table_info(subscription_plans)')
                    sp_cols = [row[1] for row in cursor.fetchall()]
                    if 'max_autoservices' in sp_cols and 'max_clubs' not in sp_cols:
                        try:
                            cursor.execute(
                                'ALTER TABLE subscription_plans RENAME COLUMN max_autoservices TO max_clubs'
                            )
                            conn.commit()
                        except Exception:
                            pass
                conn.close()
    except Exception:
        pass

    # Теперь создаем все таблицы (если их нет)
    db.create_all()
    
    # Повторно проверяем и добавляем колонки после создания таблиц
    try:
        import sqlite3
        db_uri = app.config['SQLALCHEMY_DATABASE_URI']
        if db_uri.startswith('sqlite:///'):
            db_path = db_uri.replace('sqlite:///', '')
            if not os.path.isabs(db_path):
                # Проверяем сначала в instance/, затем в корне
                base_dir = os.path.dirname(os.path.abspath(__file__))
                instance_path = os.path.join(base_dir, 'instance', db_path)
                root_path = os.path.join(base_dir, db_path)
                
                if os.path.exists(instance_path):
                    db_path = instance_path
                elif os.path.exists(root_path):
                    db_path = root_path
                else:
                    db_path = instance_path  # По умолчанию используем instance/
            
            if os.path.exists(db_path):
                conn = sqlite3.connect(db_path)
                cursor = conn.cursor()
                
                # Добавляем balance в owners если его все еще нет
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='owners'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(owners)")
                    owner_cols = [row[1] for row in cursor.fetchall()]
                    if 'balance' not in owner_cols:
                        cursor.execute("ALTER TABLE owners ADD COLUMN balance NUMERIC(10, 2) DEFAULT 0.00")
                        conn.commit()
                        cursor.execute("UPDATE owners SET balance = 0.00 WHERE balance IS NULL")
                        conn.commit()
                
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='bookings'")
                if cursor.fetchone():
                    cursor.execute("PRAGMA table_info(bookings)")
                    booking_cols = [row[1] for row in cursor.fetchall()]
                    if 'booking_end_time' not in booking_cols:
                        try:
                            cursor.execute("ALTER TABLE bookings ADD COLUMN booking_end_time TEXT")
                            conn.commit()
                        except Exception:
                            pass
                
                cursor.execute("SELECT name FROM sqlite_master WHERE type='table' AND name='subscription_plans'")
                if cursor.fetchone():
                    cursor.execute('PRAGMA table_info(subscription_plans)')
                    sp_cols = [row[1] for row in cursor.fetchall()]
                    if 'max_autoservices' in sp_cols and 'max_clubs' not in sp_cols:
                        try:
                            cursor.execute(
                                'ALTER TABLE subscription_plans RENAME COLUMN max_autoservices TO max_clubs'
                            )
                            conn.commit()
                        except Exception:
                            pass
                
                conn.close()
    except Exception:
        pass
    
    # Принудительно обновляем подключение к БД, чтобы SQLAlchemy увидел новую колонку balance
    # Закрываем все существующие подключения и переподключаемся
    try:
        db.engine.dispose()
        # Пересоздаем подключение
        db.engine.connect()
    except Exception:
        pass
    
    if TariffCategory.query.count() == 0:
        db.session.add(TariffCategory(
            name=HOURLY_TARIFF_NAME,
            description='Почасовая оплата игрового времени'
        ))
        db.session.commit()

    if SubscriptionPlan.query.count() == 0:
        plans = [
            SubscriptionPlan(
                name='Базовый',
                price=1490,
                duration_days=30,
                max_clubs=1,
                description='1 компьютерный клуб, базовые функции',
                is_active=True
            ),
            SubscriptionPlan(
                name='Стандарт',
                price=2990,
                duration_days=30,
                max_clubs=3,
                description='До 3 компьютерных клубов и расширенные возможности',
                is_active=True
            ),
            SubscriptionPlan(
                name='Премиум',
                price=5990,
                duration_days=30,
                max_clubs=10,
                description='До 10 компьютерных клубов, для сети площадок',
                is_active=True
            ),
        ]
        for plan in plans:
            db.session.add(plan)
        db.session.commit()

    try:
        t_open = time(0, 0)
        t_close = time(23, 59)
        changed = False
        for club in Club.query.all():
            if club.working_hours_start != t_open or club.working_hours_end != t_close:
                club.working_hours_start = t_open
                club.working_hours_end = t_close
                changed = True
        if changed:
            db.session.commit()
    except Exception:
        db.session.rollback()

    try:
        subs_changed = False
        for p in SubscriptionPlan.query.all():
            if not p.description:
                continue
            orig = p.description
            d = orig
            # Замена устаревших формулировок в описаниях планов (старые БД)
            for a, b in (
                ('\u0430\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u043e\u0432', '\u043a\u043b\u0443\u0431\u043e\u0432'),
                ('\u0410\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u043e\u0432', '\u041a\u043b\u0443\u0431\u043e\u0432'),
                ('\u0430\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u0430', '\u043a\u043b\u0443\u0431\u0430'),
                ('\u0410\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u0430', '\u041a\u043b\u0443\u0431\u0430'),
                ('\u0430\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u044b', '\u043a\u043b\u0443\u0431\u044b'),
                ('\u0410\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441\u044b', '\u041a\u043b\u0443\u0431\u044b'),
                ('\u0430\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441', '\u043a\u043b\u0443\u0431'),
                ('\u0410\u0432\u0442\u043e\u0441\u0435\u0440\u0432\u0438\u0441', '\u041a\u043b\u0443\u0431'),
            ):
                d = d.replace(a, b)
            if d != orig:
                p.description = d
                subs_changed = True
        if subs_changed:
            db.session.commit()
    except Exception:
        db.session.rollback()

# Маршруты
@app.route('/')
def index():
    """Главная страница"""
    # Топ компьютерных клубов по рейтингу (верифицированные и активные)
    clubs = Club.query.filter_by(is_verified=True, is_active=True).all()
    clubs_with_rating = []
    for club in clubs:
        rating = club.get_average_rating()
        clubs_with_rating.append({
            'club': club,
            'rating': rating,
            'reviews_count': len(club.reviews)
        })
    
    # Сортируем по рейтингу
    clubs_with_rating.sort(key=lambda x: x['rating'], reverse=True)
    top_clubs = clubs_with_rating[:6]
    
    return render_template('index.html', top_clubs=top_clubs)

@app.route('/clubs')
def clubs_list():
    """Список компьютерных клубов"""
    search = request.args.get('search', '')
    # Только верифицированные и активные клубы
    clubs = Club.query.filter_by(is_verified=True, is_active=True).all()
    
    if search:
        clubs = [a for a in clubs if search.lower() in a.name.lower() or 
                       (a.address and search.lower() in a.address.lower())]
    
    clubs_data = []
    for club in clubs:
        rating = club.get_average_rating()
        clubs_data.append({
            'club': club,
            'rating': rating,
            'reviews_count': len(club.reviews)
        })
    
    return render_template('clubs_list.html',
                         clubs=clubs_data,
                         search=search)

@app.route('/club/<int:club_id>')
def club_detail(club_id):
    """Страница компьютерного клуба"""
    club = Club.query.get_or_404(club_id)
    try:
        ensure_hourly_tariff(club_id)
    except Exception:
        pass
    try:
        tariffs = Tariff.query.filter_by(club_id=club_id).filter(
            or_(
                Tariff.status == 'active',
                Tariff.status == 'temporarily_unavailable',
                Tariff.status.is_(None)
            )
        ).filter(Tariff.is_active == True).all()
    except Exception:
        tariffs = Tariff.query.filter_by(club_id=club_id, is_active=True).all()
    
    has_active_tariff = False
    for t in tariffs:
        status = t.get_status() if hasattr(t, 'get_status') else None
        if status == 'active' or (status is None and t.is_active):
            has_active_tariff = True
            break
    
    masters = Master.query.filter_by(club_id=club_id, is_active=True).all()
    reviews = Review.query.filter_by(club_id=club_id).order_by(Review.created_at.desc()).limit(10).all()
    
    rating = club.get_average_rating()
    
    if reviews:
        avg_quality = sum(r.quality_rating for r in reviews) / len(reviews)
        avg_speed = sum(r.speed_rating for r in reviews) / len(reviews)
        avg_price = sum(r.price_rating for r in reviews) / len(reviews)
        avg_staff = sum(r.staff_rating for r in reviews) / len(reviews)
    else:
        avg_quality = avg_speed = avg_price = avg_staff = 0
    
    return render_template('club_detail.html',
                         club=club,
                         tariffs=tariffs,
                         masters=masters,
                         reviews=reviews,
                         rating=rating,
                         has_active_tariff=has_active_tariff,
                         avg_quality=round(avg_quality, 1),
                         avg_speed=round(avg_speed, 1),
                         avg_price=round(avg_price, 1),
                         avg_staff=round(avg_staff, 1))

@app.route('/register', methods=['GET', 'POST'])
def register():
    """Регистрация пользователя"""
    if request.method == 'POST':
        email = request.form.get('email', '').strip()
        password = request.form.get('password')
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        phone = request.form.get('phone', '').strip()
        user_type = request.form.get('user_type', 'client')
        
        # Отладочная информация (можно убрать после исправления)
        # print(f"DEBUG: user_type={user_type}, first_name='{first_name}', last_name='{last_name}'")
        # print(f"DEBUG: form data: {dict(request.form)}")
        
        # Валидация общих полей
        if not validate_email(email):
            flash('Email должен содержать символ @', 'error')
            return redirect(url_for('register'))
        
        if phone and not validate_phone(phone):
            flash('Телефон должен начинаться с +7 и содержать 12 символов (например: +79991234567)', 'error')
            return redirect(url_for('register'))
        
        # Валидация имени и фамилии
        if not validate_russian_name(first_name):
            flash(f'Имя должно содержать только русские буквы. Введено: "{first_name}"', 'error')
            return redirect(url_for('register'))
        
        if not validate_russian_name(last_name):
            flash(f'Фамилия должна содержать только русские буквы. Введено: "{last_name}"', 'error')
            return redirect(url_for('register'))
        
        if user_type == 'client':
            # Регистрация клиента
            if User.query.filter_by(email=email).first():
                flash('Пользователь с таким email уже существует', 'error')
                return redirect(url_for('register'))
            
            user = User(email=email, first_name=first_name, last_name=last_name, phone=phone if phone else None)
            user.set_password(password)
            db.session.add(user)
            db.session.commit()
            flash('Регистрация успешна! Теперь вы можете войти.', 'success')
            return redirect(url_for('login'))
        
        else:
            # Регистрация владельца клуба
            if Owner.query.filter_by(email=email).first():
                flash('Владелец с таким email уже существует', 'error')
                return redirect(url_for('register'))
            
            owner = Owner(
                email=email,
                first_name=first_name,
                last_name=last_name,
                phone=phone if phone else None,
                company_name=request.form.get('company_name', '').strip(),
                balance=0.00
            )
            owner.set_password(password)
            db.session.add(owner)
            db.session.commit()
            flash('Регистрация успешна! Для создания клуба оформите подписку в кабинете владельца.', 'info')
            return redirect(url_for('login'))
    
    return render_template('register.html')

@app.route('/login', methods=['GET', 'POST'])
def login():
    """Авторизация"""
    if request.method == 'POST':
        session.clear()
        
        email = request.form.get('email')
        password = request.form.get('password')
        

        admin = Admin.query.filter_by(email=email).first()
        if admin and admin.check_password(password):
            if not admin.is_active:
                flash('Ваш аккаунт администратора деактивирован', 'error')
                return redirect(url_for('login'))
            login_user(admin)
            admin.last_login = datetime.utcnow()
            db.session.commit()
            return redirect(url_for('admin_dashboard'))
        
        user = User.query.filter_by(email=email).first()
        if user and user.check_password(password):
            login_user(user)
            return redirect(url_for('index'))
        
        owner = Owner.query.filter_by(email=email).first()
        if owner and owner.check_password(password):
            login_user(owner)
            if owner.clubs:
                return redirect(url_for('owner_dashboard'))
            else:
                return redirect(url_for('create_club'))
        
        flash('Неверный email или пароль', 'error')
    
    return render_template('login.html')

@app.route('/logout')
@login_required
def logout():
    """Выход из системы"""
    # Очищаем сессию полностью
    session.clear()
    logout_user()
    return redirect(url_for('index'))

def is_user():
    """Проверка, является ли текущий пользователь клиентом"""
    return current_user.is_authenticated and current_user.__class__.__name__ == 'User'

def is_owner():
    """Проверка, является ли текущий пользователь владельцем"""
    return current_user.__class__.__name__ == 'Owner'

def is_admin():
    """Проверка, является ли текущий пользователь администратором"""
    return current_user.__class__.__name__ == 'Admin'

def admin_required(f):
    """Декоратор для проверки прав администратора"""
    from functools import wraps
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated:
            flash('Необходима авторизация', 'error')
            return redirect(url_for('login'))
        if not is_admin():
            flash('Доступ запрещен. Требуются права администратора', 'error')
            return redirect(url_for('index'))
        return f(*args, **kwargs)
    return decorated_function


def support_participant_thread():
    """Текущий поток техподдержки для клиента или владельца (или None)."""
    if is_user():
        return SupportThread.query.filter_by(user_id=current_user.id).first()
    if is_owner():
        return SupportThread.query.filter_by(owner_id=current_user.id).first()
    return None


def get_or_create_support_thread():
    """Создаёт поток техподдержки для авторизованного User/Owner."""
    if is_user():
        t = SupportThread.query.filter_by(user_id=current_user.id).first()
        if not t:
            t = SupportThread(user_id=current_user.id)
            db.session.add(t)
            db.session.commit()
        return t
    if is_owner():
        t = SupportThread.query.filter_by(owner_id=current_user.id).first()
        if not t:
            t = SupportThread(owner_id=current_user.id)
            db.session.add(t)
            db.session.commit()
        return t
    return None


def _support_thread_participant_label(thread):
    if thread.user_id and thread.user:
        return f"{thread.user.get_full_name()} (клиент)"
    if thread.owner_id and thread.owner:
        o = thread.owner
        extra = f", {o.company_name}" if o.company_name else ""
        return f"{o.get_full_name()} (владелец{extra})"
    return "Участник"


def _serialize_support_message(m):
    sender = "Администрация"
    if not m.is_from_admin:
        sender = "Вы"
    elif m.admin:
        sender = m.admin.get_full_name()
    return {
        "id": m.id,
        "body": m.body,
        "is_from_admin": m.is_from_admin,
        "sender": sender,
        "created_at": m.created_at.isoformat() + "Z" if m.created_at else None,
    }


def mark_user_thread_messages_read(thread):
    """Клиент прочитал ответы администратора."""
    SupportMessage.query.filter_by(thread_id=thread.id, is_from_admin=True, read_by_user=False).update(
        {"read_by_user": True}, synchronize_session=False
    )
    db.session.commit()


def mark_admin_thread_messages_read(thread):
    """Администратор прочитал сообщения пользователя."""
    SupportMessage.query.filter_by(thread_id=thread.id, is_from_admin=False, read_by_admin=False).update(
        {"read_by_admin": True}, synchronize_session=False
    )
    db.session.commit()

@app.route('/profile')
@login_required
def profile():
    """Профиль пользователя"""
    update_booking_statuses()
    if is_user():
        bookings = Booking.query.filter_by(user_id=current_user.id).order_by(Booking.created_at.desc()).all()
        reviews = Review.query.filter_by(user_id=current_user.id).order_by(Review.created_at.desc()).limit(5).all()
        
        # Статистика
        total_bookings = len(bookings)
        pending_bookings = len([b for b in bookings if b.status == 'pending'])
        confirmed_bookings = len([b for b in bookings if b.status == 'confirmed'])
        completed_bookings = len([b for b in bookings if b.status == 'completed'])
        cancelled_bookings = len([b for b in bookings if b.status == 'cancelled'])
        
        # Общая сумма потраченная (только завершенные бронирования)
        total_spent = sum([b.tariff.price for b in bookings if b.status == 'completed'])
        
        stats = {
            'total': total_bookings,
            'pending': pending_bookings,
            'confirmed': confirmed_bookings,
            'completed': completed_bookings,
            'cancelled': cancelled_bookings,
            'total_spent': total_spent,
            'total_reviews': len(Review.query.filter_by(user_id=current_user.id).all())
        }
        
        return render_template('user_profile.html', 
                             bookings=bookings, 
                             reviews=reviews,
                             stats=stats)
    else:
        return redirect(url_for('club_dashboard'))

@app.route('/profile/edit', methods=['GET', 'POST'])
@login_required
def edit_profile():
    """Редактирование профиля пользователя"""
    if not is_user():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    if request.method == 'POST':
        first_name = request.form.get('first_name', '').strip()
        last_name = request.form.get('last_name', '').strip()
        email = request.form.get('email', '').strip()
        phone = request.form.get('phone', '').strip()
        
        # Валидация имени и фамилии
        if not first_name or not last_name:
            flash('Имя и фамилия обязательны для заполнения', 'error')
            return redirect(url_for('profile'))
        
        if not validate_russian_name(first_name):
            flash(f'Имя должно содержать только русские буквы. Введено: "{first_name}"', 'error')
            return redirect(url_for('profile'))
        
        if not validate_russian_name(last_name):
            flash(f'Фамилия должна содержать только русские буквы. Введено: "{last_name}"', 'error')
            return redirect(url_for('profile'))
        
        # Валидация email
        if not email:
            flash('Email обязателен для заполнения', 'error')
            return redirect(url_for('profile'))
        
        if not validate_email(email):
            flash('Email должен содержать символ @', 'error')
            return redirect(url_for('profile'))
        
        # Валидация телефона (если указан)
        if phone and not validate_phone(phone):
            flash('Телефон должен начинаться с +7 и содержать 12 символов (например: +79991234567)', 'error')
            return redirect(url_for('profile'))
        
        # Проверка email на уникальность (если email изменился)
        if email != current_user.email:
            existing_user = User.query.filter_by(email=email).first()
            if existing_user and existing_user.id != current_user.id:
                flash('Пользователь с таким email уже существует', 'error')
                return redirect(url_for('profile'))
        
        # Обновление данных
        try:
            current_user.first_name = first_name
            current_user.last_name = last_name
            current_user.email = email
            current_user.phone = phone if phone else None
            
            db.session.commit()
            flash('Профиль успешно обновлен!', 'success')
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при обновлении профиля: {str(e)}', 'error')
        
        return redirect(url_for('profile'))
    
    return redirect(url_for('profile'))

@app.route('/book/<int:club_id>', methods=['GET', 'POST'])
@login_required
def book_tariff(club_id):
    """Бронирование почасового тарифа (интервал начала и окончания)."""
    if not is_user():
        flash('Только клиенты могут бронировать места', 'error')
        return redirect(url_for('index'))
    
    club = Club.query.get_or_404(club_id)
    hourly_tariff = ensure_hourly_tariff(club_id)
    
    if request.method == 'POST':
        booking_date = datetime.strptime(request.form.get('booking_date'), '%Y-%m-%d').date()
        booking_time = datetime.strptime(request.form.get('booking_time'), '%H:%M').time()
        booking_end_time = datetime.strptime(request.form.get('booking_end_time'), '%H:%M').time()
        notes = request.form.get('notes', '')

        tariff = hourly_tariff
        if not tariff or tariff.club_id != club_id:
            flash('Тариф недоступен для бронирования', 'error')
            return redirect(url_for('book_tariff', club_id=club_id))
        if not tariff.is_active or tariff.get_status() == 'inactive':
            flash('Тариф недоступен для бронирования', 'error')
            return redirect(url_for('book_tariff', club_id=club_id))

        start_dt = datetime.combine(booking_date, booking_time)
        end_dt = datetime.combine(booking_date, booking_end_time)
        if end_dt <= start_dt:
            flash('Время окончания должно быть позже времени начала', 'error')
            return redirect(url_for('book_tariff', club_id=club_id))

        duration_min = int((end_dt - start_dt).total_seconds() // 60)
        if duration_min < 60:
            flash('Минимальная длительность бронирования — 1 час', 'error')
            return redirect(url_for('book_tariff', club_id=club_id))

        if start_dt < datetime.now():
            flash('Нельзя забронировать время в прошлом', 'error')
            return redirect(url_for('book_tariff', club_id=club_id))

        same_day_bookings = Booking.query.filter_by(
            club_id=club_id,
            booking_date=booking_date
        ).filter(Booking.status.in_(['pending', 'confirmed'])).all()

        for existing in same_day_bookings:
            existing_start = existing.start_datetime()
            existing_end = existing.end_datetime()
            has_overlap = existing_start < end_dt and existing_end > start_dt
            if has_overlap:
                flash('Этот интервал пересекается с другой записью, выберите другое время', 'error')
                return redirect(url_for('book_tariff', club_id=club_id))

        booking = Booking(
            user_id=current_user.id,
            club_id=club_id,
            tariff_id=tariff.id,
            master_id=None,
            booking_date=booking_date,
            booking_time=booking_time,
            booking_end_time=booking_end_time,
            notes=notes,
            status='pending'
        )
        db.session.add(booking)
        db.session.flush()

        if club.owner_id:
            total = booking.get_booking_total_price()
            msg = (
                f"Новая запись: {current_user.get_full_name()}, {HOURLY_TARIFF_NAME}, "
                f"{booking_date.strftime('%d.%m.%Y')} {booking_time.strftime('%H:%M')}—{booking_end_time.strftime('%H:%M')}, "
                f"~{total:.2f} руб."
            )
            db.session.add(Notification(
                owner_id=club.owner_id,
                booking_id=booking.id,
                club_id=club.id,
                message=msg
            ))
        db.session.commit()
        flash('Бронирование создано успешно!', 'success')
        return redirect(url_for('profile'))

    return render_template('book_tariff.html',
                         club=club,
                         hourly_tariff=hourly_tariff)


@app.route('/booking/<int:booking_id>/cancel', methods=['POST'])
@login_required
def cancel_booking(booking_id):
    """Отмена бронирования клиентом (не позднее чем за 1 час до начала)."""
    if not is_user():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))

    booking = Booking.query.get_or_404(booking_id)
    if booking.user_id != current_user.id:
        flash('Вы не можете отменить это бронирование', 'error')
        return redirect(url_for('profile'))

    if not booking.can_cancel():
        flash('Бронирование можно отменить минимум за 1 час до начала', 'error')
        return redirect(url_for('profile'))

    if booking.status == 'cancelled':
        flash('Бронирование уже отменено', 'info')
        return redirect(url_for('profile'))

    booking.status = 'cancelled'
    msg = (
        f"Отмена записи: {current_user.get_full_name()} отменил запись на "
        f"{booking.booking_date.strftime('%d.%m.%Y')} в {booking.booking_time.strftime('%H:%M')}"
    )
    db.session.add(Notification(
        owner_id=booking.club.owner_id,
        booking_id=booking.id,
        club_id=booking.club_id,
        message=msg
    ))
    db.session.commit()
    flash('Бронирование отменено', 'success')
    return redirect(url_for('profile'))

@app.route('/review/<int:booking_id>', methods=['GET', 'POST'])
@login_required
def create_review(booking_id):
    """Создание отзыва"""
    if not is_user():
        flash('Только клиенты могут оставлять отзывы', 'error')
        return redirect(url_for('index'))
    
    booking = Booking.query.get_or_404(booking_id)
    
    if booking.user_id != current_user.id:
        flash('Вы можете оставить отзыв только на свое бронирование', 'error')
        return redirect(url_for('profile'))
    
    if booking.status != 'completed':
        flash('Отзыв можно оставить только после завершения услуги', 'error')
        return redirect(url_for('profile'))
    
    if Review.query.filter_by(booking_id=booking_id).first():
        flash('Вы уже оставили отзыв на это бронирование', 'error')
        return redirect(url_for('profile'))
    
    if request.method == 'POST':
        quality = int(request.form.get('quality_rating'))
        speed = int(request.form.get('speed_rating'))
        price = int(request.form.get('price_rating'))
        staff = int(request.form.get('staff_rating') or request.form.get('service_rating'))
        comment = request.form.get('comment', '')
        
        review = Review(
            user_id=current_user.id,
            club_id=booking.club_id,
            booking_id=booking_id,
            quality_rating=quality,
            speed_rating=speed,
            price_rating=price,
            staff_rating=staff,
            comment=comment
        )
        review.calculate_overall_rating()
        db.session.add(review)
        db.session.commit()
        
        flash('Отзыв успешно добавлен!', 'success')
        return redirect(url_for('profile'))
    
    return render_template('create_review.html', booking=booking)

def is_club_owner_session():
    """Проверка, является ли текущий пользователь клубом (устаревшая логика совместимости)"""
    return current_user.__class__.__name__ == 'Owner'

def get_current_club():
    """Текущий выбранный клуб владельца"""
    if not is_owner():
        return None
    
    # ID клуба из сессии или query
    club_id = request.args.get('club_id') or session.get('current_club_id')
    
    if club_id:
        try:
            club = Club.query.get(int(club_id))
            if club and club.owner_id == current_user.id:
                session['current_club_id'] = club.id
                return club
        except (ValueError, TypeError):
            pass
    
    # Иначе — первый клуб владельца
    if current_user.clubs:
        club = current_user.clubs[0]
        session['current_club_id'] = club.id
        return club
    
    return None

@app.route('/owner/dashboard')
@login_required
def owner_dashboard():
    """Панель владельца — список клубов"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))

    update_booking_statuses()
    owner = current_user
    clubs = Club.query.filter_by(owner_id=owner.id).all()
    notifications = Notification.query.filter_by(owner_id=owner.id).order_by(Notification.created_at.desc()).limit(20).all()
    unread_count = len([n for n in notifications if not n.is_read])

    return render_template('owner_dashboard.html',
                         owner=owner,
                         clubs=clubs,
                         notifications=notifications,
                         unread_count=unread_count)


@app.route('/owner/subscriptions')
@login_required
def owner_subscriptions():
    """Страница тарифов владельца."""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))

    plans = SubscriptionPlan.query.filter_by(is_active=True).order_by(SubscriptionPlan.price.asc()).all()
    active_subscription = current_user.get_active_subscription()
    return render_template(
        'subscription.html',
        plans=plans,
        active_subscription=active_subscription
    )


@app.route('/owner/subscriptions/activate/<int:plan_id>', methods=['POST'])
@login_required
def activate_owner_subscription(plan_id):
    """Активация тарифа (тестовый режим без платежного шлюза)."""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))

    plan = SubscriptionPlan.query.get_or_404(plan_id)
    if not plan.is_active:
        flash('Тариф недоступен', 'error')
        return redirect(url_for('owner_subscriptions'))

    owner = current_user
    price = float(plan.price)
    balance = float(owner.balance or 0)
    if balance < price:
        flash(
            f'Недостаточно средств на балансе. Тариф «{plan.name}» стоит {price:.2f} руб., '
            f'у вас {balance:.2f} руб. Пополните баланс.',
            'error'
        )
        return redirect(url_for('owner_subscriptions'))

    now = datetime.utcnow()
    # Деактивируем старые активные
    old_active = OwnerSubscription.query.filter_by(owner_id=owner.id, is_active=True).all()
    for sub in old_active:
        sub.is_active = False

    new_sub = OwnerSubscription(
        owner_id=owner.id,
        plan_id=plan.id,
        start_date=now,
        end_date=now + timedelta(days=int(plan.duration_days)),
        is_active=True
    )
    db.session.add(new_sub)

    owner.balance = balance - price

    # Фиксация платежа для истории
    db.session.add(Payment(
        owner_id=owner.id,
        amount=-price,
        payment_method='subscription',
        status='completed',
        description=f'Покупка подписки "{plan.name}" на {plan.duration_days} дней'
    ))
    db.session.commit()

    flash(
        f'Подписка «{plan.name}» активирована. С баланса списано {price:.2f} руб., '
        f'остаток: {float(owner.balance):.2f} руб.',
        'success'
    )
    return redirect(url_for('owner_subscriptions'))


@app.route('/owner/notifications/read/<int:notification_id>', methods=['POST'])
@login_required
def owner_mark_notification_read(notification_id):
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    notification = Notification.query.get_or_404(notification_id)
    if notification.owner_id != current_user.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('owner_dashboard'))
    notification.is_read = True
    db.session.commit()
    return redirect(url_for('owner_dashboard'))


@app.route('/owner/notifications/read-all', methods=['POST'])
@login_required
def owner_mark_notifications_read_all():
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    Notification.query.filter_by(owner_id=current_user.id, is_read=False).update({'is_read': True})
    db.session.commit()
    return redirect(url_for('owner_dashboard'))

@app.route('/owner/club/create', methods=['GET', 'POST'])
@login_required
def create_club():
    """Создание нового компьютерного клуба"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    owner = current_user
    active_subscription = owner.get_active_subscription()

    if not active_subscription:
        flash('Для создания клуба нужна активная подписка', 'error')
        return redirect(url_for('owner_subscriptions'))

    max_allowed = int(active_subscription.plan.max_clubs)
    current_count = Club.query.filter_by(owner_id=owner.id).count()
    if current_count >= max_allowed:
        flash(f'Лимит по текущей подписке: {max_allowed} клуб(ов). Выберите тариф выше.', 'error')
        return redirect(url_for('owner_subscriptions'))
    
    if request.method == 'POST':
        name = request.form.get('name')
        phone = request.form.get('phone')
        address = request.form.get('address')
        latitude = request.form.get('latitude')
        longitude = request.form.get('longitude')
        description = request.form.get('description', '')
        
        if not name or not phone or not address:
            flash('Заполните все обязательные поля', 'error')
            return redirect(url_for('create_club'))
        
        try:
            club = Club(
                owner_id=owner.id,
                name=name,
                phone=phone,
                address=address,
                latitude=float(latitude) if latitude else None,
                longitude=float(longitude) if longitude else None,
                description=description,
                working_hours_start=time(0, 0),
                working_hours_end=time(23, 59)
            )
            db.session.add(club)
            db.session.commit()
            
            session['current_club_id'] = club.id
            
            flash(f'Клуб «{name}» успешно создан!', 'success')
            return redirect(url_for('club_dashboard'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при создании клуба: {str(e)}', 'error')
    
    return render_template('create_club.html', 
                         owner=owner,
                         balance=float(owner.balance or 0))

@app.route('/owner/balance/topup', methods=['GET', 'POST'])
@login_required
def topup_balance():
    """Пополнение баланса владельца"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    owner = current_user
    
    if request.method == 'POST':
        try:
            amount = float(request.form.get('amount', 0))
            payment_method = request.form.get('payment_method', 'card')
            description = request.form.get('description', '').strip()
            
            if amount < 100:
                flash('Минимальная сумма пополнения: 100 руб.', 'error')
                return redirect(url_for('topup_balance'))
            
            # Пополняем баланс
            owner.balance = float(owner.balance or 0) + amount
            
            # Создаем запись о платеже
            payment = Payment(
                owner_id=owner.id,
                amount=amount,
                payment_method=payment_method,
                status='completed',
                description=description or f'Пополнение баланса через {payment_method}'
            )
            db.session.add(payment)
            db.session.commit()
            
            flash(f'Баланс успешно пополнен на {amount:.2f} руб. Текущий баланс: {float(owner.balance):.2f} руб.', 'success')
            return redirect(url_for('create_club'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при пополнении баланса: {str(e)}', 'error')
    
    return render_template('topup_balance.html')

@app.route('/owner/club/select/<int:club_id>')
@login_required
def select_club(club_id):
    """Выбор клуба для управления"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = Club.query.get_or_404(club_id)
    
    if club.owner_id != current_user.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('owner_dashboard'))
    
    session['current_club_id'] = club.id
    return redirect(url_for('club_dashboard'))

@app.route('/club/profile')
@login_required
def club_profile():
    """Профиль владельца"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    owner = current_user
    
    # Все клубы владельца
    clubs = Club.query.filter_by(owner_id=owner.id).all()
    
    if not clubs:
        return redirect(url_for('create_club'))
    
    # Статистика по всем клубам владельца
    all_bookings = []
    all_tariffs = []
    all_masters = []
    all_reviews = []
    
    for club in clubs:
        all_bookings.extend(Booking.query.filter_by(club_id=club.id).all())
        all_tariffs.extend(Tariff.query.filter_by(club_id=club.id).all())
        all_masters.extend(Master.query.filter_by(club_id=club.id, is_active=True).all())
        all_reviews.extend(Review.query.filter_by(club_id=club.id).all())
    
    # Последние 5 отзывов по всем клубам
    reviews = sorted(all_reviews, key=lambda x: x.created_at, reverse=True)[:5]
    
    # Средний рейтинг по клубам
    if all_reviews:
        total_rating = sum(r.overall_rating for r in all_reviews)
        avg_rating = round(total_rating / len(all_reviews), 1)
    else:
        avg_rating = 0.0
    
    # Общая статистика по клубам
    stats = {
        'total_bookings': len(all_bookings),
        'pending_bookings': len([b for b in all_bookings if b.status == 'pending']),
        'confirmed_bookings': len([b for b in all_bookings if b.status == 'confirmed']),
        'completed_bookings': len([b for b in all_bookings if b.status == 'completed']),
        'cancelled_bookings': len([b for b in all_bookings if b.status == 'cancelled']),
        'average_rating': avg_rating,
        'total_reviews': len(all_reviews),
        'total_tariffs': len(all_tariffs),
        'active_tariffs': len([t for t in all_tariffs if t.is_active and (not hasattr(t, 'status') or t.status == 'active')]),
        'total_masters': len(all_masters),
        'total_clubs': len(clubs)
    }
    
    return render_template('club_profile.html',
                         owner=owner,
                         clubs=clubs,
                         reviews=reviews,
                         stats=stats,
                         rating=avg_rating)

@app.route('/club/dashboard')
@login_required
def club_dashboard():
    """Панель управления компьютерным клубом"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        # Нет клубов — на создание
        if not current_user.clubs:
            return redirect(url_for('create_club'))
        # Иначе на панель владельца
        return redirect(url_for('owner_dashboard'))
    bookings = Booking.query.filter_by(club_id=club.id).order_by(Booking.created_at.desc()).limit(20).all()
    tariffs = Tariff.query.filter_by(club_id=club.id).all()
    masters = Master.query.filter_by(club_id=club.id).all()
    reviews = Review.query.filter_by(club_id=club.id).order_by(Review.created_at.desc()).limit(10).all()
    
    # Статистика
    stats = {
        'total_bookings': len(Booking.query.filter_by(club_id=club.id).all()),
        'pending_bookings': len(Booking.query.filter_by(club_id=club.id, status='pending').all()),
        'completed_bookings': len(Booking.query.filter_by(club_id=club.id, status='completed').all()),
        'average_rating': club.get_average_rating(),
        'total_reviews': len(club.reviews)
    }
    
    return render_template('club_dashboard.html',
                         club=club,
                         owner=current_user,
                         bookings=bookings,
                         tariffs=tariffs,
                         masters=masters,
                         reviews=reviews,
                         stats=stats)

@app.route('/club/booking/<int:booking_id>/update', methods=['POST'])
@login_required
def update_booking_status(booking_id):
    """Обновление статуса бронирования"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    booking = Booking.query.get_or_404(booking_id)
    if booking.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('club_dashboard'))
    
    new_status = request.form.get('status')
    if new_status in ['pending', 'confirmed', 'completed', 'cancelled']:
        booking.status = new_status
        db.session.commit()
        flash('Статус бронирования обновлен', 'success')
    
    return redirect(url_for('club_dashboard'))

@app.route('/club/tariffs')
@login_required
def manage_tariffs():
    """Управление тарифами клуба"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    tariffs = Tariff.query.filter_by(club_id=club.id).all()
    
    return render_template('manage_tariffs.html',
                         club=club,
                         tariffs=tariffs)

@app.route('/club/tariffs/add', methods=['GET', 'POST'])
@login_required
def add_tariff():
    """Добавление нового тарифа"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    categories = club_tariff_categories()
    allowed_cat = allowed_tariff_category_ids()
    
    if request.method == 'POST':
        name = request.form.get('name')
        raw_cat = request.form.get('category_id') or None
        category_id = None
        if raw_cat:
            try:
                cid = int(raw_cat)
                if cid in allowed_cat:
                    category_id = cid
            except ValueError:
                pass
        description = request.form.get('description', '')
        price = request.form.get('price')
        duration_minutes = request.form.get('duration_minutes', 60)
        
        if not name or not price:
            flash('Заполните все обязательные поля', 'error')
            return redirect(url_for('add_tariff'))
        
        try:
            tariff = Tariff(
                club_id=club.id,
                category_id=category_id if category_id else None,
                name=name,
                description=description,
                price=float(price),
                duration_minutes=int(duration_minutes),
                is_active=True,
                status='active'
            )
            db.session.add(tariff)
            db.session.commit()
            flash('Тариф успешно добавлен!', 'success')
            return redirect(url_for('manage_tariffs'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при добавлении тарифа: {str(e)}', 'error')
    
    return render_template('add_tariff.html', 
                         club=club,
                         categories=categories)

@app.route('/club/tariffs/<int:tariff_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_tariff(tariff_id):
    """Редактирование тарифа"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    tariff = Tariff.query.get_or_404(tariff_id)
    
    if tariff.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('manage_tariffs'))
    
    categories = club_tariff_categories()
    allowed_cat = allowed_tariff_category_ids()
    
    if request.method == 'POST':
        tariff.name = request.form.get('name')
        raw_cat = request.form.get('category_id') or None
        if raw_cat:
            try:
                cid = int(raw_cat)
                tariff.category_id = cid if cid in allowed_cat else None
            except ValueError:
                tariff.category_id = None
        else:
            tariff.category_id = None
        tariff.description = request.form.get('description', '')
        tariff.price = float(request.form.get('price'))
        tariff.duration_minutes = int(request.form.get('duration_minutes', 60))
        new_status = request.form.get('status', 'active')
        # Пробуем установить status, если колонка существует
        try:
            tariff.status = new_status
            tariff.is_active = (new_status == 'active')
        except Exception:
            # Если колонки status нет, используем только is_active
            tariff.is_active = (new_status == 'active')
        
        try:
            db.session.commit()
            flash('Тариф успешно обновлён!', 'success')
            return redirect(url_for('manage_tariffs'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при обновлении тарифа: {str(e)}', 'error')
    
    return render_template('edit_tariff.html', 
                         club=club,
                         tariff=tariff,
                         categories=categories)

@app.route('/club/tariffs/<int:tariff_id>/delete', methods=['POST'])
@login_required
def delete_tariff(tariff_id):
    """Удаление тарифа"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    tariff = Tariff.query.get_or_404(tariff_id)
    
    if tariff.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('manage_tariffs'))
    
    try:
        db.session.delete(tariff)
        db.session.commit()
        flash('Тариф успешно удалён!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Ошибка при удалении тарифа: {str(e)}', 'error')
    
    return redirect(url_for('manage_tariffs'))

@app.route('/club/masters')
@login_required
def manage_masters():
    """Управление мастерами"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    masters = Master.query.filter_by(club_id=club.id).all()
    
    return render_template('manage_masters.html', 
                         club=club,
                         masters=masters)

@app.route('/club/masters/add', methods=['GET', 'POST'])
@login_required
def add_master():
    """Добавление нового мастера"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    if request.method == 'POST':
        first_name = request.form.get('first_name')
        last_name = request.form.get('last_name')
        specialization = request.form.get('specialization', '')
        experience_years = request.form.get('experience_years') or None
        
        if not first_name or not last_name:
            flash('Заполните все обязательные поля', 'error')
            return redirect(url_for('add_master'))
        
        try:
            master = Master(
                club_id=club.id,
                first_name=first_name,
                last_name=last_name,
                specialization=specialization,
                experience_years=int(experience_years) if experience_years else None,
                is_active=True
            )
            db.session.add(master)
            db.session.commit()
            flash('Мастер успешно добавлен!', 'success')
            return redirect(url_for('manage_masters'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при добавлении мастера: {str(e)}', 'error')
    
    return render_template('add_master.html', club=club)

@app.route('/club/masters/<int:master_id>/edit', methods=['GET', 'POST'])
@login_required
def edit_master(master_id):
    """Редактирование мастера"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    master = Master.query.get_or_404(master_id)
    
    if master.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('manage_masters'))
    
    if request.method == 'POST':
        master.first_name = request.form.get('first_name')
        master.last_name = request.form.get('last_name')
        master.specialization = request.form.get('specialization', '')
        experience_years = request.form.get('experience_years') or None
        master.experience_years = int(experience_years) if experience_years else None
        master.is_active = 'is_active' in request.form
        
        try:
            db.session.commit()
            flash('Мастер успешно обновлен!', 'success')
            return redirect(url_for('manage_masters'))
        except Exception as e:
            db.session.rollback()
            flash(f'Ошибка при обновлении мастера: {str(e)}', 'error')
    
    return render_template('edit_master.html', 
                         club=club,
                         master=master)

@app.route('/club/masters/<int:master_id>/delete', methods=['POST'])
@login_required
def delete_master(master_id):
    """Удаление мастера"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    master = Master.query.get_or_404(master_id)
    
    if master.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('manage_masters'))
    
    try:
        db.session.delete(master)
        db.session.commit()
        flash('Мастер успешно удален!', 'success')
    except Exception as e:
        db.session.rollback()
        flash(f'Ошибка при удалении мастера: {str(e)}', 'error')
    
    return redirect(url_for('manage_masters'))

@app.route('/club/tariffs/<int:tariff_id>/update-status', methods=['POST'])
@login_required
def update_tariff_status(tariff_id):
    """Быстрое изменение статуса тарифа"""
    if not is_owner():
        flash('Доступ запрещен', 'error')
        return redirect(url_for('index'))
    
    club = get_current_club()
    if not club:
        return redirect(url_for('owner_dashboard'))
    
    tariff = Tariff.query.get_or_404(tariff_id)
    
    if tariff.club_id != club.id:
        flash('Доступ запрещен', 'error')
        return redirect(url_for('manage_tariffs'))
    
    new_status = request.form.get('status')
    if new_status in ['active', 'inactive', 'temporarily_unavailable']:
        try:
            tariff.status = new_status
            # Обновляем is_active для обратной совместимости
            tariff.is_active = (new_status == 'active')
            db.session.commit()
            flash('Статус тарифа обновлён', 'success')
        except Exception as e:
            # Если колонки status нет, используем только is_active
            try:
                tariff.is_active = (new_status == 'active')
                db.session.commit()
                flash('Статус тарифа обновлён (используется is_active)', 'success')
            except Exception as e2:
                db.session.rollback()
                flash(f'Ошибка при обновлении статуса: {str(e2)}', 'error')
    
    return redirect(url_for('manage_tariffs'))


# ==================== АДМИН-ПАНЕЛЬ ====================

@app.route('/admin/cashbox')
@admin_required
def admin_cashbox():
    """Касса - просмотр всех платежей"""
    search = request.args.get('search', '')
    payment_method = request.args.get('payment_method', '')
    
    query = Payment.query
    
    if search:
        query = query.join(Owner).filter(
            or_(
                Owner.email.ilike(f'%{search}%'),
                Owner.first_name.ilike(f'%{search}%'),
                Owner.last_name.ilike(f'%{search}%'),
                Payment.description.ilike(f'%{search}%')
            )
        )
    
    if payment_method:
        query = query.filter_by(payment_method=payment_method)
    
    payments = query.order_by(Payment.created_at.desc()).all()
    
    # Статистика
    total_income = sum(float(p.amount) for p in payments if float(p.amount) > 0)
    total_expenses = abs(sum(float(p.amount) for p in payments if float(p.amount) < 0))
    total_balance = total_income - total_expenses
    
    # Статистика по способам оплаты
    payment_methods_stats = {}
    for payment in payments:
        method = payment.payment_method or 'unknown'
        if method not in payment_methods_stats:
            payment_methods_stats[method] = {'count': 0, 'amount': 0}
        payment_methods_stats[method]['count'] += 1
        payment_methods_stats[method]['amount'] += float(payment.amount) if float(payment.amount) > 0 else 0
    
    return render_template('admin/cashbox.html',
                         payments=payments,
                         search=search,
                         payment_method=payment_method,
                         total_income=total_income,
                         total_expenses=total_expenses,
                         total_balance=total_balance,
                         payment_methods_stats=payment_methods_stats)

@app.route('/admin')
@admin_required
def admin_dashboard():
    """Главная страница админ-панели"""
    # Статистика
    stats = {
        'total_users': User.query.count(),
        'total_owners': Owner.query.count(),
        'total_clubs': Club.query.count(),
        'total_reviews': Review.query.count(),
        'pending_reviews': Review.query.filter_by(is_moderated=False).count(),
        'total_bookings': Booking.query.count(),
        'pending_bookings': Booking.query.filter_by(status='pending').count(),
        'total_payments': Payment.query.count(),
        'total_income': sum(float(p.amount) for p in Payment.query.filter(Payment.amount > 0).all() if float(p.amount) > 0),
        'support_unread': SupportMessage.query.filter_by(is_from_admin=False, read_by_admin=False).count(),
    }
    
    # Последние отзывы на модерации
    pending_reviews = Review.query.filter_by(is_moderated=False).order_by(Review.created_at.desc()).limit(10).all()
    
    # Последние клубы
    recent_clubs = Club.query.order_by(Club.created_at.desc()).limit(5).all()
    
    return render_template('admin/dashboard.html',
                         stats=stats,
                         pending_reviews=pending_reviews,
                         recent_clubs=recent_clubs)

@app.route('/admin/reviews')
@admin_required
def admin_reviews():
    """Управление отзывами"""
    status_filter = request.args.get('status', 'all')  # all, pending, approved, rejected
    
    query = Review.query
    
    if status_filter == 'pending':
        query = query.filter_by(is_moderated=False)
    elif status_filter == 'approved':
        query = query.filter_by(is_moderated=True, is_approved=True)
    elif status_filter == 'rejected':
        query = query.filter_by(is_moderated=True, is_approved=False)
    
    reviews = query.order_by(Review.created_at.desc()).all()
    
    return render_template('admin/reviews.html',
                         reviews=reviews,
                         status_filter=status_filter)

@app.route('/admin/reviews/<int:review_id>/approve', methods=['POST'])
@admin_required
def admin_approve_review(review_id):
    """Одобрение отзыва"""
    review = Review.query.get_or_404(review_id)
    review.is_moderated = True
    review.is_approved = True
    review.moderated_by = current_user.id
    review.moderated_at = datetime.utcnow()
    review.moderation_comment = request.form.get('comment', '')
    db.session.commit()
    flash('Отзыв одобрен', 'success')
    return redirect(url_for('admin_reviews'))

@app.route('/admin/reviews/<int:review_id>/reject', methods=['POST'])
@admin_required
def admin_reject_review(review_id):
    """Отклонение отзыва"""
    review = Review.query.get_or_404(review_id)
    review.is_moderated = True
    review.is_approved = False
    review.moderated_by = current_user.id
    review.moderated_at = datetime.utcnow()
    review.moderation_comment = request.form.get('comment', '')
    db.session.commit()
    flash('Отзыв отклонен', 'success')
    return redirect(url_for('admin_reviews'))

@app.route('/admin/reviews/<int:review_id>/delete', methods=['POST'])
@admin_required
def admin_delete_review(review_id):
    """Удаление отзыва"""
    review = Review.query.get_or_404(review_id)
    db.session.delete(review)
    db.session.commit()
    flash('Отзыв удален', 'success')
    return redirect(url_for('admin_reviews'))

@app.route('/admin/clubs')
@admin_required
def admin_clubs():
    """Управление компьютерными клубами"""
    search = request.args.get('search', '')
    status_filter = request.args.get('status', 'all')  # all, active, inactive, unverified
    
    query = Club.query
    
    if search:
        query = query.filter(
            or_(
                Club.name.ilike(f'%{search}%'),
                Club.address.ilike(f'%{search}%')
            )
        )
    
    if status_filter == 'active':
        query = query.filter_by(is_active=True)
    elif status_filter == 'inactive':
        query = query.filter_by(is_active=False)
    elif status_filter == 'unverified':
        query = query.filter_by(is_verified=False)
    
    clubs = query.order_by(Club.created_at.desc()).all()
    
    return render_template('admin/clubs.html',
                         clubs=clubs,
                         search=search,
                         status_filter=status_filter)

@app.route('/admin/clubs/<int:club_id>/verify', methods=['POST'])
@admin_required
def admin_verify_club(club_id):
    """Верификация клуба"""
    club = Club.query.get_or_404(club_id)
    club.is_verified = True
    db.session.commit()
    flash('Клуб верифицирован', 'success')
    return redirect(url_for('admin_clubs'))

@app.route('/admin/clubs/<int:club_id>/toggle-active', methods=['POST'])
@admin_required
def admin_toggle_club_active(club_id):
    """Активация/деактивация клуба"""
    club = Club.query.get_or_404(club_id)
    club.is_active = not club.is_active
    db.session.commit()
    status = 'активирован' if club.is_active else 'деактивирован'
    flash(f'Клуб {status}', 'success')
    return redirect(url_for('admin_clubs'))

@app.route('/admin/clubs/<int:club_id>/delete', methods=['POST'])
@admin_required
def admin_delete_club(club_id):
    """Удаление клуба"""
    club = Club.query.get_or_404(club_id)
    db.session.delete(club)
    db.session.commit()
    flash('Клуб удалён', 'success')
    return redirect(url_for('admin_clubs'))

@app.route('/admin/users')
@admin_required
def admin_users():
    """Управление пользователями (клиентами)"""
    search = request.args.get('search', '')
    
    query = User.query
    
    if search:
        query = query.filter(
            or_(
                User.email.ilike(f'%{search}%'),
                User.first_name.ilike(f'%{search}%'),
                User.last_name.ilike(f'%{search}%')
            )
        )
    
    users = query.order_by(User.created_at.desc()).all()
    
    return render_template('admin/users.html', users=users, search=search)

@app.route('/admin/users/<int:user_id>/delete', methods=['POST'])
@admin_required
def admin_delete_user(user_id):
    """Удаление пользователя"""
    user = User.query.get_or_404(user_id)
    db.session.delete(user)
    db.session.commit()
    flash('Пользователь удален', 'success')
    return redirect(url_for('admin_users'))

@app.route('/admin/owners')
@admin_required
def admin_owners():
    """Управление владельцами"""
    search = request.args.get('search', '')
    
    query = Owner.query
    
    if search:
        query = query.filter(
            or_(
                Owner.email.ilike(f'%{search}%'),
                Owner.first_name.ilike(f'%{search}%'),
                Owner.last_name.ilike(f'%{search}%'),
                Owner.company_name.ilike(f'%{search}%')
            )
        )
    
    owners = query.order_by(Owner.created_at.desc()).all()
    
    return render_template('admin/owners.html', owners=owners, search=search)

@app.route('/admin/owners/<int:owner_id>/delete', methods=['POST'])
@admin_required
def admin_delete_owner(owner_id):
    """Удаление владельца"""
    owner = Owner.query.get_or_404(owner_id)
    db.session.delete(owner)
    db.session.commit()
    flash('Владелец удален', 'success')
    return redirect(url_for('admin_owners'))


# --- Техподдержка (чат с администрацией платформы) ---

@app.route('/admin/support')
@admin_required
def admin_support():
    """Страница ответов на обращения пользователей и владельцев."""
    return render_template('admin/support.html')


@app.route('/api/support/thread', methods=['GET'])
@login_required
def api_support_thread():
    if not (is_user() or is_owner()):
        return jsonify({'error': 'Чат доступен клиентам и владельцам клубов'}), 403
    thread = get_or_create_support_thread()
    msgs = thread.messages.order_by(SupportMessage.created_at.asc()).all()
    mark_user_thread_messages_read(thread)
    return jsonify({
        'thread_id': thread.id,
        'participant_label': _support_thread_participant_label(thread),
        'messages': [_serialize_support_message(m) for m in msgs],
    })


@app.route('/api/support/messages', methods=['GET', 'POST'])
@login_required
def api_support_messages():
    if not (is_user() or is_owner()):
        return jsonify({'error': 'Чат доступен клиентам и владельцам клубов'}), 403
    if request.method == 'GET':
        thread = support_participant_thread()
        if not thread:
            return jsonify({'messages': []})
        after_id = request.args.get('after', type=int) or 0
        msgs = (
            SupportMessage.query.filter(
                SupportMessage.thread_id == thread.id,
                SupportMessage.id > after_id,
            )
            .order_by(SupportMessage.created_at.asc())
            .all()
        )
        if any(m.is_from_admin for m in msgs):
            mark_user_thread_messages_read(thread)
        return jsonify({'messages': [_serialize_support_message(m) for m in msgs]})

    data = request.get_json(silent=True) or {}
    body = (data.get('body') or '').strip()
    if not body or len(body) > 4000:
        return jsonify({'error': 'Введите сообщение до 4000 символов'}), 400
    thread = get_or_create_support_thread()
    msg = SupportMessage(
        thread_id=thread.id,
        is_from_admin=False,
        body=body,
        read_by_admin=False,
        read_by_user=True,
    )
    thread.updated_at = datetime.utcnow()
    db.session.add(msg)
    db.session.commit()
    return jsonify({'message': _serialize_support_message(msg)})


@app.route('/api/support/unread-count', methods=['GET'])
@login_required
def api_support_unread_count():
    if not (is_user() or is_owner()):
        return jsonify({'count': 0})
    thread = support_participant_thread()
    if not thread:
        return jsonify({'count': 0})
    n = SupportMessage.query.filter_by(
        thread_id=thread.id, is_from_admin=True, read_by_user=False
    ).count()
    return jsonify({'count': n})


@app.route('/api/admin/support/unread-total', methods=['GET'])
@admin_required
def api_admin_support_unread_total():
    n = SupportMessage.query.filter_by(is_from_admin=False, read_by_admin=False).count()
    return jsonify({'count': n})


@app.route('/api/admin/support/threads', methods=['GET'])
@admin_required
def api_admin_support_threads():
    threads = (
        SupportThread.query.order_by(
            func.coalesce(SupportThread.updated_at, SupportThread.created_at).desc()
        )
        .all()
    )
    out = []
    for t in threads:
        last = t.messages.order_by(SupportMessage.created_at.desc()).first()
        unread = SupportMessage.query.filter_by(
            thread_id=t.id, is_from_admin=False, read_by_admin=False
        ).count()
        preview = ''
        if last:
            preview = (last.body[:120] + '…') if len(last.body) > 120 else last.body
        email = ''
        if t.user:
            email = t.user.email
        elif t.owner:
            email = t.owner.email
        last_at = None
        if last and last.created_at:
            last_at = last.created_at.isoformat() + 'Z'
        out.append({
            'id': t.id,
            'participant_name': _support_thread_participant_label(t),
            'participant_email': email,
            'last_message_preview': preview,
            'last_at': last_at,
            'unread_count': unread,
        })
    return jsonify({'threads': out})


@app.route('/api/admin/support/threads/<int:thread_id>/messages', methods=['GET', 'POST'])
@admin_required
def api_admin_support_thread_messages(thread_id):
    thread = SupportThread.query.get_or_404(thread_id)
    if request.method == 'GET':
        mark_admin_thread_messages_read(thread)
        msgs = thread.messages.order_by(SupportMessage.created_at.asc()).all()
        email = ''
        if thread.user:
            email = thread.user.email
        elif thread.owner:
            email = thread.owner.email
        return jsonify({
            'thread_id': thread.id,
            'participant_name': _support_thread_participant_label(thread),
            'participant_email': email,
            'messages': [_serialize_support_message(m) for m in msgs],
        })

    data = request.get_json(silent=True) or {}
    body = (data.get('body') or '').strip()
    if not body or len(body) > 4000:
        return jsonify({'error': 'Введите сообщение до 4000 символов'}), 400
    msg = SupportMessage(
        thread_id=thread.id,
        is_from_admin=True,
        admin_id=current_user.id,
        body=body,
        read_by_admin=True,
        read_by_user=False,
    )
    thread.updated_at = datetime.utcnow()
    db.session.add(msg)
    db.session.commit()
    return jsonify({'message': _serialize_support_message(msg)})


@app.route('/api/admin/support/threads/<int:thread_id>/poll', methods=['GET'])
@admin_required
def api_admin_support_thread_poll(thread_id):
    """Новые сообщения от пользователя, пока открыт диалог (без сброса read)."""
    thread = SupportThread.query.get_or_404(thread_id)
    after_id = request.args.get('after', type=int) or 0
    msgs = (
        SupportMessage.query.filter(
            SupportMessage.thread_id == thread.id,
            SupportMessage.id > after_id,
        )
        .order_by(SupportMessage.created_at.asc())
        .all()
    )
    if any(not m.is_from_admin for m in msgs):
        mark_admin_thread_messages_read(thread)
    return jsonify({'messages': [_serialize_support_message(m) for m in msgs]})


if __name__ == '__main__':
    # Для локальной разработки используем debug=True
    # В продакшене установите FLASK_DEBUG=False через переменные окружения
    debug_mode = os.environ.get('FLASK_DEBUG', 'True').lower() == 'true'
    app.run(host='0.0.0.0', debug=debug_mode)