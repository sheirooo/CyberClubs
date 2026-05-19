from flask_sqlalchemy import SQLAlchemy
from flask_login import UserMixin
from werkzeug.security import generate_password_hash, check_password_hash
from datetime import datetime, timedelta, time

HOURLY_TARIFF_NAME = 'Почасовой тариф'

db = SQLAlchemy()


class User(UserMixin, db.Model):
    """Модель пользователя (клиента)"""
    __tablename__ = 'users'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', backref='user', lazy=True, cascade='all, delete-orphan')
    reviews = db.relationship('Review', backref='user', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def get_id(self):
        return f"user:{self.id}"

    def __repr__(self):
        return f'<User {self.email}>'


class Owner(UserMixin, db.Model):
    """Владелец компьютерных клубов на платформе"""
    __tablename__ = 'owners'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    company_name = db.Column(db.String(200))
    balance = db.Column(db.Numeric(10, 2), default=0.00, nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    clubs = db.relationship('Club', backref='owner', lazy=True, cascade='all, delete-orphan')
    payments = db.relationship('Payment', backref='owner', lazy=True, cascade='all, delete-orphan')
    subscriptions = db.relationship('OwnerSubscription', backref='owner', lazy=True, cascade='all, delete-orphan')
    notifications = db.relationship('Notification', backref='owner', lazy=True, cascade='all, delete-orphan')

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def get_id(self):
        return f"owner:{self.id}"

    def get_active_subscription(self):
        now = datetime.utcnow()
        return OwnerSubscription.query.filter(
            OwnerSubscription.owner_id == self.id,
            OwnerSubscription.is_active == True,
            OwnerSubscription.end_date > now
        ).order_by(OwnerSubscription.end_date.desc()).first()

    def has_active_subscription(self):
        return self.get_active_subscription() is not None

    def __repr__(self):
        return f'<Owner {self.email}>'


class Club(db.Model):
    """Компьютерный клуб (карточка заведения, точка на карте)."""
    __tablename__ = 'clubs'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('owners.id'), nullable=False)
    name = db.Column(db.String(200), nullable=False)
    phone = db.Column(db.String(20), nullable=False)
    address = db.Column(db.String(500), nullable=False)
    latitude = db.Column(db.Float)
    longitude = db.Column(db.Float)
    description = db.Column(db.Text)
    working_hours_start = db.Column(db.Time, nullable=False, default=time(0, 0))
    working_hours_end = db.Column(db.Time, nullable=False, default=time(23, 59))
    logo_url = db.Column(db.String(500))
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    is_verified = db.Column(db.Boolean, default=False)
    is_active = db.Column(db.Boolean, default=True)

    tariffs = db.relationship('Tariff', backref='club', lazy=True, cascade='all, delete-orphan')
    masters = db.relationship('Master', backref='club', lazy=True, cascade='all, delete-orphan')
    bookings = db.relationship('Booking', backref='club', lazy=True, cascade='all, delete-orphan')
    reviews = db.relationship('Review', backref='club', lazy=True, cascade='all, delete-orphan')

    def get_average_rating(self):
        try:
            if not self.reviews:
                return 0.0
            reviews_to_count = self.reviews
            try:
                reviews_to_count = [r for r in self.reviews if getattr(r, 'is_approved', True)]
            except Exception:
                pass
            if not reviews_to_count:
                return 0.0
            total = sum(review.overall_rating for review in reviews_to_count)
            return round(total / len(reviews_to_count), 1)
        except Exception:
            return 0.0

    def __repr__(self):
        return f'<Club {self.name}>'


class TariffCategory(db.Model):
    """Категории тарифов (таблица в БД — service_categories)."""
    __tablename__ = 'service_categories'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False, unique=True)
    description = db.Column(db.Text)

    tariffs = db.relationship('Tariff', backref='category', lazy=True)

    def __repr__(self):
        return f'<TariffCategory {self.name}>'


class Tariff(db.Model):
    """Тариф клуба для бронирования (таблица в БД — services)."""
    __tablename__ = 'services'

    id = db.Column(db.Integer, primary_key=True)
    club_id = db.Column(db.Integer, db.ForeignKey('clubs.id'), nullable=False)
    category_id = db.Column(db.Integer, db.ForeignKey('service_categories.id'))
    name = db.Column(db.String(200), nullable=False)
    description = db.Column(db.Text)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    duration_minutes = db.Column(db.Integer, nullable=False, default=60)
    is_active = db.Column(db.Boolean, default=True)
    status = db.Column(db.String(20), nullable=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    bookings = db.relationship('Booking', backref='tariff', lazy=True)

    def get_status(self):
        if hasattr(self, '__dict__') and 'status' in self.__dict__ and self.__dict__['status'] is not None:
            return self.__dict__['status']
        return 'active' if self.is_active else 'inactive'

    def get_status_display(self):
        status = self.get_status()
        status_map = {
            'active': 'Активна',
            'inactive': 'Неактивна',
            'temporarily_unavailable': 'Временно недоступна'
        }
        return status_map.get(status, status)

    def is_hourly_tariff(self):
        return self.name == HOURLY_TARIFF_NAME

    def __repr__(self):
        return f'<Tariff {self.name}>'


class Master(db.Model):
    """Сотрудник клуба."""
    __tablename__ = 'masters'

    id = db.Column(db.Integer, primary_key=True)
    club_id = db.Column(db.Integer, db.ForeignKey('clubs.id'), nullable=False)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    specialization = db.Column(db.String(200))
    experience_years = db.Column(db.Integer)
    photo_url = db.Column(db.String(500))
    is_active = db.Column(db.Boolean, default=True)

    bookings = db.relationship('Booking', backref='master', lazy=True)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def __repr__(self):
        return f'<Master {self.get_full_name()}>'


class Booking(db.Model):
    """Бронирование места в клубе."""
    __tablename__ = 'bookings'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    club_id = db.Column(db.Integer, db.ForeignKey('clubs.id'), nullable=False)
    tariff_id = db.Column('service_id', db.Integer, db.ForeignKey('services.id'), nullable=False)
    master_id = db.Column(db.Integer, db.ForeignKey('masters.id'))
    booking_date = db.Column(db.Date, nullable=False)
    booking_time = db.Column(db.Time, nullable=False)
    booking_end_time = db.Column(db.Time, nullable=True)
    status = db.Column(db.String(20), default='pending')
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    review = db.relationship('Review', backref='booking', uselist=False)

    def start_datetime(self):
        return datetime.combine(self.booking_date, self.booking_time)

    def duration_minutes_effective(self):
        if self.booking_end_time is not None:
            start = datetime.combine(self.booking_date, self.booking_time)
            end = datetime.combine(self.booking_date, self.booking_end_time)
            return max(0, int((end - start).total_seconds() // 60))
        if self.tariff and self.tariff.duration_minutes:
            return int(self.tariff.duration_minutes)
        return 60

    def end_datetime(self):
        if self.booking_end_time is not None:
            return datetime.combine(self.booking_date, self.booking_end_time)
        return self.start_datetime() + timedelta(minutes=self.duration_minutes_effective())

    def get_booking_total_price(self):
        if not self.tariff:
            return 0.0
        if self.booking_end_time is not None:
            hours = self.duration_minutes_effective() / 60.0
            return round(float(self.tariff.price) * hours, 2)
        return float(self.tariff.price)

    def is_upcoming(self):
        now = datetime.now()
        return self.status in ('pending', 'confirmed') and self.start_datetime() > now

    def is_active(self):
        now = datetime.now()
        return self.status == 'confirmed' and self.start_datetime() <= now <= self.end_datetime()

    def can_cancel(self):
        now = datetime.now()
        return self.status in ('pending', 'confirmed') and now < (self.start_datetime() - timedelta(hours=1))

    def __repr__(self):
        return f'<Booking {self.id} - {self.booking_date}>'


class Review(db.Model):
    """Отзыв о посещении клуба."""
    __tablename__ = 'reviews'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=False)
    club_id = db.Column(db.Integer, db.ForeignKey('clubs.id'), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), unique=True, nullable=False)

    quality_rating = db.Column(db.Integer, nullable=False)
    speed_rating = db.Column(db.Integer, nullable=False)
    price_rating = db.Column(db.Integer, nullable=False)
    staff_rating = db.Column('service_rating', db.Integer, nullable=False)
    overall_rating = db.Column(db.Numeric(3, 2), nullable=False)

    comment = db.Column(db.Text)
    is_verified = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    is_moderated = db.Column(db.Boolean, default=False, nullable=True)
    is_approved = db.Column(db.Boolean, default=True, nullable=True)
    moderation_comment = db.Column(db.Text, nullable=True)
    moderated_at = db.Column(db.DateTime, nullable=True)
    moderated_by = db.Column(db.Integer, db.ForeignKey('admins.id'), nullable=True)

    def get_is_moderated(self):
        return getattr(self, 'is_moderated', False)

    def get_is_approved(self):
        return getattr(self, 'is_approved', True)

    def calculate_overall_rating(self):
        avg = (
            self.quality_rating + self.speed_rating + self.price_rating + self.staff_rating
        ) / 4.0
        self.overall_rating = round(avg, 2)

    def __repr__(self):
        return f'<Review {self.id} - Rating: {self.overall_rating}>'


class Admin(UserMixin, db.Model):
    __tablename__ = 'admins'

    id = db.Column(db.Integer, primary_key=True)
    email = db.Column(db.String(120), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    first_name = db.Column(db.String(100), nullable=False)
    last_name = db.Column(db.String(100), nullable=False)
    phone = db.Column(db.String(20))
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    last_login = db.Column(db.DateTime)

    moderated_reviews = db.relationship('Review', foreign_keys='Review.moderated_by', backref='moderator', lazy=True)

    def set_password(self, password):
        self.password_hash = generate_password_hash(password)

    def check_password(self, password):
        return check_password_hash(self.password_hash, password)

    def get_full_name(self):
        return f"{self.first_name} {self.last_name}"

    def get_id(self):
        return f"admin:{self.id}"

    def __repr__(self):
        return f'<Admin {self.email}>'


class Payment(db.Model):
    __tablename__ = 'payments'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('owners.id'), nullable=False)
    amount = db.Column(db.Numeric(10, 2), nullable=False)
    payment_method = db.Column(db.String(50))
    status = db.Column(db.String(20), default='completed')
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    description = db.Column(db.Text)

    def __repr__(self):
        return f'<Payment {self.id} - {self.amount} руб.>'


class SubscriptionPlan(db.Model):
    __tablename__ = 'subscription_plans'

    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(100), nullable=False)
    price = db.Column(db.Numeric(10, 2), nullable=False)
    duration_days = db.Column(db.Integer, nullable=False, default=30)
    max_clubs = db.Column('max_clubs', db.Integer, nullable=False, default=1)
    description = db.Column(db.Text)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    owner_subscriptions = db.relationship('OwnerSubscription', backref='plan', lazy=True)

    def __repr__(self):
        return f'<SubscriptionPlan {self.name}>'


class OwnerSubscription(db.Model):
    __tablename__ = 'owner_subscriptions'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('owners.id'), nullable=False)
    plan_id = db.Column(db.Integer, db.ForeignKey('subscription_plans.id'), nullable=False)
    start_date = db.Column(db.DateTime, default=datetime.utcnow)
    end_date = db.Column(db.DateTime, nullable=False)
    is_active = db.Column(db.Boolean, default=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def is_valid(self):
        now = datetime.utcnow()
        return self.is_active and self.end_date > now

    def __repr__(self):
        return f'<OwnerSubscription owner={self.owner_id} plan={self.plan_id}>'


class Notification(db.Model):
    __tablename__ = 'notifications'

    id = db.Column(db.Integer, primary_key=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('owners.id'), nullable=False)
    booking_id = db.Column(db.Integer, db.ForeignKey('bookings.id'), nullable=False)
    club_id = db.Column(db.Integer, db.ForeignKey('clubs.id'), nullable=False)
    message = db.Column(db.Text, nullable=False)
    is_read = db.Column(db.Boolean, default=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    booking = db.relationship('Booking', backref='notifications')
    club = db.relationship('Club', backref='notifications')

    def __repr__(self):
        return f'<Notification {self.id} owner={self.owner_id}>'


class SupportThread(db.Model):
    __tablename__ = 'support_threads'

    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey('users.id'), nullable=True, unique=True)
    owner_id = db.Column(db.Integer, db.ForeignKey('owners.id'), nullable=True, unique=True)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    updated_at = db.Column(db.DateTime, default=datetime.utcnow)

    user = db.relationship('User', backref=db.backref('support_thread', uselist=False))
    owner = db.relationship('Owner', backref=db.backref('support_thread', uselist=False))
    messages = db.relationship(
        'SupportMessage',
        backref='thread',
        lazy='dynamic',
        order_by='SupportMessage.created_at',
        cascade='all, delete-orphan'
    )

    def __repr__(self):
        return f'<SupportThread {self.id}>'


class SupportMessage(db.Model):
    __tablename__ = 'support_messages'

    id = db.Column(db.Integer, primary_key=True)
    thread_id = db.Column(db.Integer, db.ForeignKey('support_threads.id'), nullable=False, index=True)
    is_from_admin = db.Column(db.Boolean, default=False, nullable=False)
    admin_id = db.Column(db.Integer, db.ForeignKey('admins.id'), nullable=True)
    body = db.Column(db.Text, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow, index=True)
    read_by_admin = db.Column(db.Boolean, default=True, nullable=False)
    read_by_user = db.Column(db.Boolean, default=True, nullable=False)

    admin = db.relationship('Admin', backref='support_messages_sent')

    def __repr__(self):
        return f'<SupportMessage {self.id} thread={self.thread_id}>'
