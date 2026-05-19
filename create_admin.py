"""
Скрипт для создания администратора
Использование: python create_admin.py
"""
from app import app
from models import db, Admin

def create_admin():
    with app.app_context():
        print("=" * 60)
        print("СОЗДАНИЕ АДМИНИСТРАТОРА")
        print("=" * 60)
        
        email = input("Введите email администратора: ").strip()
        
        if not email or '@' not in email:
            print("Ошибка: Некорректный email")
            return
        
        # Проверяем, существует ли уже администратор с таким email
        existing_admin = Admin.query.filter_by(email=email).first()
        if existing_admin:
            print(f"Администратор с email {email} уже существует!")
            change = input("Хотите изменить пароль? (y/n): ").strip().lower()
            if change == 'y':
                password = input("Введите новый пароль: ").strip()
                if len(password) < 6:
                    print("Ошибка: Пароль должен содержать минимум 6 символов")
                    return
                existing_admin.set_password(password)
                db.session.commit()
                print(f"Пароль для администратора {email} успешно изменен!")
            return
        
        first_name = input("Введите имя: ").strip()
        last_name = input("Введите фамилию: ").strip()
        password = input("Введите пароль: ").strip()
        
        if not first_name or not last_name:
            print("Ошибка: Имя и фамилия обязательны")
            return
        
        if len(password) < 6:
            print("Ошибка: Пароль должен содержать минимум 6 символов")
            return
        
        # Создаем администратора
        admin = Admin(
            email=email,
            first_name=first_name,
            last_name=last_name,
            is_active=True
        )
        admin.set_password(password)
        
        try:
            db.session.add(admin)
            db.session.commit()
            print("\n" + "=" * 60)
            print("✓ Администратор успешно создан!")
            print("=" * 60)
            print(f"Email: {email}")
            print(f"Имя: {first_name} {last_name}")
            print("\nТеперь вы можете войти в систему с этими данными.")
            print("После входа вы будете перенаправлены в админ-панель.")
        except Exception as e:
            db.session.rollback()
            print(f"Ошибка при создании администратора: {e}")

if __name__ == '__main__':
    create_admin()
