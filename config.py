import os

class Config:
    """Конфигурация приложения"""
    SECRET_KEY = os.environ.get('SECRET_KEY') or 'dev-secret-key-change-in-production'
    
    # База данных
    # Для продакшена: установите DATABASE_URL (PostgreSQL)
    # Для локальной разработки: используется SQLite в instance/database.db
    database_url = os.environ.get('DATABASE_URL')
    if database_url:
        # Heroku и другие платформы используют postgres://, нужно заменить на postgresql://
        if database_url.startswith('postgres://'):
            database_url = database_url.replace('postgres://', 'postgresql://', 1)
        SQLALCHEMY_DATABASE_URI = database_url
    else:
        # Локальная разработка - используем SQLite
        # Создаем папку instance, если её нет
        base_dir = os.path.dirname(os.path.abspath(__file__))
        instance_path = os.path.join(base_dir, 'instance')
        if not os.path.exists(instance_path):
            os.makedirs(instance_path, exist_ok=True)
        # Используем абсолютный путь для SQLite
        db_path = os.path.join(instance_path, 'database.db')
        SQLALCHEMY_DATABASE_URI = f'sqlite:///{db_path}'
    
    SQLALCHEMY_TRACK_MODIFICATIONS = False
    YANDEX_API_KEY = os.environ.get('YANDEX_API_KEY') or '65f59abd-f397-4c83-84ae-2fb48f313896'


