// Основной JavaScript файл

// Инициализация анимаций при скролле
function initScrollAnimations() {
    const observerOptions = {
        threshold: 0.1,
        rootMargin: '0px 0px -50px 0px'
    };

    const observer = new IntersectionObserver(function(entries) {
        entries.forEach(function(entry) {
            if (entry.isIntersecting) {
                const element = entry.target;
                const delay = element.getAttribute('data-delay') || 0;
                
                setTimeout(function() {
                    element.classList.add('visible');
                }, delay);
                
                observer.unobserve(element);
            }
        });
    }, observerOptions);

    // Наблюдаем за всеми элементами с классом fade-in-up (кроме hero-content, который уже виден)
    const animatedElements = document.querySelectorAll('.fade-in-up:not(.hero-content)');
    animatedElements.forEach(function(element) {
        observer.observe(element);
    });

    // Статистические элементы
    const statItems = document.querySelectorAll('.stat-item');
    statItems.forEach(function(item) {
        observer.observe(item);
    });
}

// Анимация счетчиков
function initCounterAnimations() {
    const counters = document.querySelectorAll('.stat-number[data-target]');
    
    const counterObserver = new IntersectionObserver(function(entries) {
        entries.forEach(function(entry) {
            if (entry.isIntersecting && !entry.target.classList.contains('animated')) {
                entry.target.classList.add('animated');
                animateCounter(entry.target);
                counterObserver.unobserve(entry.target);
            }
        });
    }, {
        threshold: 0.5
    });

    counters.forEach(function(counter) {
        counterObserver.observe(counter);
    });
}

function animateCounter(element) {
    const target = parseFloat(element.getAttribute('data-target'));
    const duration = 2000; // 2 секунды
    const increment = target / (duration / 16); // 60 FPS
    let current = 0;
    
    // Определяем формат из исходного текста или target
    const originalText = element.textContent.trim();
    const isPercent = originalText.includes('%') || target === 100;
    const hasPlus = originalText.includes('+') || (target >= 10 && !originalText.includes('.'));
    const isDecimal = target % 1 !== 0;
    
    const updateCounter = function() {
        current += increment;
        
        if (current < target) {
            if (isPercent) {
                element.textContent = Math.floor(current) + '%';
            } else if (hasPlus) {
                element.textContent = Math.floor(current) + '+';
            } else if (isDecimal) {
                const value = current.toFixed(1);
                element.textContent = parseFloat(value) >= target ? target.toFixed(1) : value;
            } else {
                element.textContent = Math.floor(current);
            }
            requestAnimationFrame(updateCounter);
        } else {
            // Финальное значение
            if (isPercent) {
                element.textContent = target + '%';
            } else if (hasPlus) {
                element.textContent = target + '+';
            } else if (isDecimal) {
                element.textContent = target.toFixed(1);
            } else {
                element.textContent = target;
            }
        }
    };
    
    updateCounter();
}

// Автоматическое скрытие flash сообщений через 5 секунд
document.addEventListener('DOMContentLoaded', function() {
    const flashMessages = document.querySelectorAll('.flash-message');
    flashMessages.forEach(function(message) {
        setTimeout(function() {
            message.style.transition = 'opacity 0.5s';
            message.style.opacity = '0';
            setTimeout(function() {
                message.remove();
            }, 500);
        }, 5000);
    });

    // Добавление класса при скролле для навигации
    const navbar = document.querySelector('.navbar');
    if (navbar) {
        let lastScroll = 0;
        window.addEventListener('scroll', function() {
            const currentScroll = window.pageYOffset;
            if (currentScroll > 50) {
                navbar.classList.add('scrolled');
            } else {
                navbar.classList.remove('scrolled');
            }
            lastScroll = currentScroll;
        });
    }

    // Инициализация анимаций при загрузке (только для главной страницы)
    initScrollAnimations();
    initCounterAnimations();
    
    // Определение активной страницы в навигации
    setActiveNavItem();
    
    // Инициализация мобильного меню
    initMobileMenu();
});

// Инициализация мобильного меню
function initMobileMenu() {
    const mobileMenuToggle = document.getElementById('mobileMenuToggle');
    const navMenu = document.getElementById('navMenu');
    
    // Создаем overlay для затемнения
    let navOverlay = document.querySelector('.nav-overlay');
    if (!navOverlay) {
        navOverlay = document.createElement('div');
        navOverlay.className = 'nav-overlay';
        document.body.appendChild(navOverlay);
    }
    
    if (mobileMenuToggle && navMenu) {
        // Функция для открытия/закрытия меню
        function toggleMenu(isOpen) {
            if (isOpen) {
                mobileMenuToggle.classList.add('active');
                navMenu.classList.add('active');
                navOverlay.classList.add('active');
                document.body.style.overflow = 'hidden';
            } else {
                mobileMenuToggle.classList.remove('active');
                navMenu.classList.remove('active');
                navOverlay.classList.remove('active');
                document.body.style.overflow = '';
            }
        }
        
        // Переключение меню
        mobileMenuToggle.addEventListener('click', function() {
            const isOpen = !navMenu.classList.contains('active');
            toggleMenu(isOpen);
        });
        
        // Закрытие меню при клике на overlay
        navOverlay.addEventListener('click', function() {
            toggleMenu(false);
        });
        
        // Закрытие меню при клике на ссылку
        const navLinks = navMenu.querySelectorAll('a');
        navLinks.forEach(function(link) {
            link.addEventListener('click', function() {
                toggleMenu(false);
            });
        });
        
        // Закрытие меню при нажатии Escape
        document.addEventListener('keydown', function(event) {
            if (event.key === 'Escape' && navMenu.classList.contains('active')) {
                toggleMenu(false);
            }
        });
    }
}

// Установка активного пункта меню
function setActiveNavItem() {
    const currentPath = window.location.pathname;
    const navLinks = document.querySelectorAll('.nav-menu a');
    
    navLinks.forEach(function(link) {
        link.classList.remove('active');
        const linkPath = new URL(link.href).pathname;
        
        // Проверяем точное совпадение или начало пути
        if (linkPath === currentPath || 
            (currentPath !== '/' && currentPath.startsWith(linkPath) && linkPath !== '/')) {
            link.classList.add('active');
        }
    });
    
    // Специальная проверка для главной страницы
    if (currentPath === '/') {
        const homeLink = document.querySelector('.nav-menu a[href*="index"]');
        if (homeLink) {
            homeLink.classList.add('active');
        }
    }
}

// Валидация форм
function validateForm(form) {
    const requiredFields = form.querySelectorAll('[required]');
    let isValid = true;
    
    requiredFields.forEach(function(field) {
        if (!field.value.trim()) {
            isValid = false;
            field.style.borderColor = '#ef4444';
        } else {
            field.style.borderColor = '';
        }
    });
    
    return isValid;
}

// Установка минимальной даты для полей даты
document.addEventListener('DOMContentLoaded', function() {
    const dateInputs = document.querySelectorAll('input[type="date"]');
    const today = new Date().toISOString().split('T')[0];
    
    dateInputs.forEach(function(input) {
        if (!input.min) {
            input.min = today;
        }
    });
});

// Подтверждение действий
function confirmAction(message) {
    return confirm(message || 'Вы уверены?');
}



