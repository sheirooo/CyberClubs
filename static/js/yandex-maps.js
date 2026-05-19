/**
 * Интеграция с Яндекс.Картами
 * Упрощенная рабочая версия
 */

(function() {
    'use strict';

    const YANDEX_API_KEY = '65f59abd-f397-4c83-84ae-2fb48f313896';
    const YANDEX_MAPS_URL = `https://api-maps.yandex.ru/2.1/?apikey=${YANDEX_API_KEY}&lang=ru_RU&load=package.standard`;

    // Инициализация автодополнения адресов
    function initAddressAutocomplete() {
        const addressInput = document.getElementById('address');
        const latitudeInput = document.getElementById('latitude');
        const longitudeInput = document.getElementById('longitude');

        if (!addressInput || !latitudeInput || !longitudeInput) {
            console.log('Поля адреса не найдены на странице');
            return;
        }

        console.log('Инициализация автодополнения адресов');

        // Создаем контейнер для подсказок, если его нет
        let suggestContainer = document.getElementById('address-suggest');
        if (!suggestContainer) {
            suggestContainer = document.createElement('div');
            suggestContainer.id = 'address-suggest';
            suggestContainer.className = 'address-suggest';
            addressInput.parentNode.appendChild(suggestContainer);
        }

        let suggestTimeout;
        let suggestions = [];

        // Геокодирование адреса
        function geocodeAddress(address) {
            if (typeof ymaps === 'undefined') {
                console.error('ymaps не определен');
                return;
            }

            if (!address || address.trim().length < 2) {
                console.log('Адрес слишком короткий');
                return;
            }

            const addressToGeocode = address.trim();
            console.log('Геокодирование:', addressToGeocode);

            ymaps.geocode(addressToGeocode, {
                results: 10
            }).then(function(res) {
                console.log('Ответ от геокодера получен');
                const geoObjects = res.geoObjects;
                
                // Правильная проверка количества результатов
                let count = 0;
                geoObjects.each(function() { count++; });
                console.log('Количество результатов:', count);

                if (count > 0) {
                    // Пробуем найти наиболее подходящий результат
                    let bestResult = null;
                    let bestPriority = 999;
                    
                    // Приоритеты: дом > улица > район > город
                    const kindPriority = {
                        'house': 1,
                        'street': 2,
                        'district': 3,
                        'locality': 4,
                        'area': 5
                    };
                    
                    // Ищем наиболее подходящий результат
                    geoObjects.each(function(obj) {
                        const kind = obj.properties.get('metaDataProperty.GeocoderMetaData.kind') || '';
                        const name = obj.properties.get('name') || '';
                        const description = obj.properties.get('description') || '';
                        const fullText = (name + ' ' + description).toLowerCase();
                        const queryLower = addressToGeocode.toLowerCase();
                        
                        console.log('Объект:', name, 'Тип:', kind);
                        
                        // Вычисляем приоритет
                        let priority = kindPriority[kind] || 99;
                        
                        // Бонус за совпадение ключевых слов из запроса
                        const queryWords = queryLower.split(/[,\s]+/).filter(w => w.length > 2);
                        let matchScore = 0;
                        queryWords.forEach(word => {
                            if (fullText.includes(word)) {
                                matchScore++;
                            }
                        });
                        
                        // Учитываем совпадение при приоритете
                        priority = priority - (matchScore * 0.1);
                        
                        // Если это дом и запрос содержит "д." или "дом", это точно то что нужно
                        if (kind === 'house' && (queryLower.includes('д.') || queryLower.includes('дом'))) {
                            priority = 0; // Максимальный приоритет
                        }
                        
                        // Если это улица и запрос содержит "ул." или "улица", повышаем приоритет
                        if (kind === 'street' && (queryLower.includes('ул.') || queryLower.includes('улица'))) {
                            priority = Math.min(priority, 1.5);
                        }
                        
                        if (priority < bestPriority) {
                            bestPriority = priority;
                            bestResult = obj;
                        }
                    });
                    
                    if (bestResult) {
                        const coordinates = bestResult.geometry.getCoordinates();
                        const latitude = coordinates[0];
                        const longitude = coordinates[1];
                        
                        // Пробуем разные способы получения адреса
                        const metaData = bestResult.properties.get('metaDataProperty.GeocoderMetaData');
                        let fullAddress = null;
                        
                        // Пробуем getAddressLine если доступен
                        if (typeof bestResult.getAddressLine === 'function') {
                            fullAddress = bestResult.getAddressLine();
                        }
                        
                        // Если не получилось, используем другие методы
                        if (!fullAddress) {
                            fullAddress = bestResult.properties.get('name') || 
                                        bestResult.properties.get('description') ||
                                        addressToGeocode;
                        }
                        
                        // Если есть форматированный адрес в метаданных, используем его
                        if (metaData && metaData.Address && metaData.Address.formatted) {
                            fullAddress = metaData.Address.formatted;
                        }

                        console.log('Найден адрес:', fullAddress);
                        console.log('Координаты:', latitude, longitude);
                        const foundKind = bestResult.properties.get('metaDataProperty.GeocoderMetaData.kind');
                        console.log('Тип объекта:', foundKind);
                        
                        // Если нашли только город, а искали дом, предупреждаем
                        if (foundKind === 'locality' && (addressToGeocode.includes('д.') || addressToGeocode.includes('дом'))) {
                            console.warn('Внимание: найден только город, а не конкретный дом. Попробуйте выбрать адрес из подсказок.');
                        }

                        latitudeInput.value = latitude;
                        longitudeInput.value = longitude;

                        if (fullAddress && fullAddress !== addressToGeocode) {
                            addressInput.value = fullAddress;
                        }

                        console.log('Координаты сохранены');
                    } else {
                        console.warn('Не удалось выбрать лучший результат');
                    }
                } else {
                    console.warn('Геокодер не вернул результатов для:', addressToGeocode);
                    console.warn('Попробуйте использовать адрес из подсказок');
                }
            }).catch(function(error) {
                console.error('Ошибка геокодирования:', error);
            });
        }

        // Поиск подсказок
        function fetchSuggestions(query) {
            if (!query || query.trim().length < 2) {
                suggestContainer.classList.remove('active');
                return;
            }

            if (typeof ymaps === 'undefined') {
                console.error('ymaps не определен');
                return;
            }

            const searchQuery = query.trim();
            console.log('Поиск подсказок для:', searchQuery);

            clearTimeout(suggestTimeout);
            suggestTimeout = setTimeout(() => {
                // Используем больше результатов для лучшего поиска
                ymaps.geocode(searchQuery, {
                    results: 10
                }).then(function(res) {
                    console.log('Подсказки получены');
                    const geoObjects = res.geoObjects;
                    const results = [];
                    const seen = new Set();

                    geoObjects.each(function(obj) {
                        // Получаем полный адрес
                        const name = obj.properties.get('name') || '';
                        const description = obj.properties.get('description') || '';
                        
                        // Формируем полный адрес - используем description если он более полный
                        let fullAddress = name;
                        if (description) {
                            // Если description содержит больше информации, используем его
                            if (description.length > name.length || description.includes(',')) {
                                fullAddress = description;
                            } else if (name.length < 10 && description.length > name.length) {
                                fullAddress = description;
                            }
                        }
                        
                        // Если адрес пустой, пропускаем
                        if (!fullAddress || fullAddress.trim().length === 0) {
                            return;
                        }
                        
                        // Проверяем, не дубликат ли это
                        if (seen.has(fullAddress)) {
                            return;
                        }
                        
                        const coords = obj.geometry.getCoordinates();
                        const kind = obj.properties.get('metaDataProperty.GeocoderMetaData.kind') || '';
                        const metaData = obj.properties.get('metaDataProperty.GeocoderMetaData');
                        
                        // Получаем компоненты адреса для лучшего отображения
                        let displayAddress = fullAddress;
                        if (metaData && metaData.Address && metaData.Address.formatted) {
                            displayAddress = metaData.Address.formatted;
                        }
                        
                        seen.add(fullAddress);
                        results.push({
                            title: displayAddress,
                            address: displayAddress,
                            coordinates: coords,
                            kind: kind
                        });
                    });

                    if (results.length > 0) {
                        // Сортируем результаты: сначала дома, потом улицы, потом города
                        results.sort(function(a, b) {
                            const kindOrder = { 
                                'house': 0, 
                                'street': 1, 
                                'locality': 2, 
                                'district': 3,
                                'area': 4
                            };
                            const aOrder = kindOrder[a.kind] !== undefined ? kindOrder[a.kind] : 99;
                            const bOrder = kindOrder[b.kind] !== undefined ? kindOrder[b.kind] : 99;
                            return aOrder - bOrder;
                        });
                        
                        suggestions = results;
                        renderSuggestions(results);
                        console.log('Показано подсказок:', results.length);
                        console.log('Типы результатов:', results.map(r => r.kind + ': ' + r.title.substring(0, 50)));
                    } else {
                        console.log('Подсказки не найдены для запроса:', searchQuery);
                        suggestContainer.classList.remove('active');
                    }
                }).catch(function(error) {
                    console.error('Ошибка поиска подсказок:', error);
                    suggestContainer.classList.remove('active');
                });
            }, 300);
        }

        // Отображение подсказок
        function renderSuggestions(items) {
            suggestContainer.innerHTML = '';

            items.forEach((item, index) => {
                const div = document.createElement('div');
                div.className = 'address-suggest-item';
                div.textContent = item.title;

                div.addEventListener('click', function() {
                    const selectedTitle = item.title;
                    addressInput.value = selectedTitle;
                    suggestContainer.classList.remove('active');

                    // Всегда используем координаты из подсказки, если они есть
                    if (item.coordinates && item.coordinates.length >= 2) {
                        const lat = item.coordinates[0];
                        const lon = item.coordinates[1];
                        latitudeInput.value = lat;
                        longitudeInput.value = lon;
                        console.log('Координаты из подсказки:', lat, lon);
                        console.log('Адрес выбран из подсказок:', selectedTitle);
                    } else {
                        // Если координат нет, делаем геокодирование
                        console.log('Координат нет в подсказке, делаем геокодирование');
                        geocodeAddress(selectedTitle);
                    }
                });

                suggestContainer.appendChild(div);
            });

            suggestContainer.classList.add('active');
        }

        // Обработка ввода
        addressInput.addEventListener('input', function() {
            const query = this.value;
            if (query.length >= 2) {
                fetchSuggestions(query);
            } else {
                suggestContainer.classList.remove('active');
            }
        });

        // Геокодирование при потере фокуса
        addressInput.addEventListener('blur', function() {
            const address = this.value.trim();
            if (address.length > 3 && (!latitudeInput.value || !longitudeInput.value)) {
                setTimeout(() => {
                    if (!latitudeInput.value || !longitudeInput.value) {
                        geocodeAddress(address);
                    }
                }, 300);
            }
        });

        // Закрытие подсказок при клике вне
        document.addEventListener('click', function(e) {
            if (!addressInput.contains(e.target) && !suggestContainer.contains(e.target)) {
                suggestContainer.classList.remove('active');
            }
        });
    }

    // Инициализация карты
    function initMap() {
        const mapElement = document.getElementById('yandex-map');
        if (!mapElement) {
            return;
        }

        const latitude = parseFloat(mapElement.getAttribute('data-latitude'));
        const longitude = parseFloat(mapElement.getAttribute('data-longitude'));
        const address = mapElement.getAttribute('data-address') || '';

        if (!latitude || !longitude || isNaN(latitude) || isNaN(longitude)) {
            mapElement.innerHTML = '<p style="padding: 2rem; text-align: center;">Координаты не указаны</p>';
            return;
        }

        const mapContainer = document.getElementById('map-container');
        const toggleMapBtn = document.getElementById('toggle-map-btn');

        function createMap() {
            if (mapElement.dataset.initialized === 'true') {
                return;
            }

            if (typeof ymaps === 'undefined') {
                console.error('ymaps не определен для карты');
                return;
            }

            console.log('Создание карты:', latitude, longitude);

            const map = new ymaps.Map('yandex-map', {
                center: [latitude, longitude],
                zoom: 15,
                controls: ['zoomControl', 'fullscreenControl']
            });

            mapElement.dataset.initialized = 'true';

            const placemark = new ymaps.Placemark([latitude, longitude], {
                balloonContent: address,
                iconCaption: address
            }, {
                preset: 'islands#redIcon'
            });

            map.geoObjects.add(placemark);

            setTimeout(() => {
                map.balloon.open([latitude, longitude], {
                    contentHeader: 'Компьютерный клуб',
                    contentBody: address
                });
            }, 500);
        }

        if (toggleMapBtn && mapContainer) {
            toggleMapBtn.addEventListener('click', function() {
                const isVisible = mapContainer.style.display !== 'none';
                if (isVisible) {
                    mapContainer.style.display = 'none';
                    const btnText = toggleMapBtn.querySelector('.map-btn-text');
                    if (btnText) btnText.textContent = 'Показать карту';
                } else {
                    mapContainer.style.display = 'block';
                    const btnText = toggleMapBtn.querySelector('.map-btn-text');
                    if (btnText) btnText.textContent = 'Скрыть карту';
                    if (mapElement.dataset.initialized !== 'true') {
                        createMap();
                    }
                }
            });
        } else {
            createMap();
        }
    }

    // Инициализация
    function init() {
        console.log('Инициализация Яндекс.Карт');

        // Проверяем, загружен ли API
        if (typeof ymaps === 'undefined') {
            console.log('API не загружен, ждем...');
            
            // Пробуем загрузить
            const script = document.createElement('script');
            script.src = YANDEX_MAPS_URL;
            script.async = true;
            script.onload = function() {
                console.log('Скрипт API загружен');
                if (typeof ymaps !== 'undefined') {
                    ymaps.ready(function() {
                        console.log('ymaps.ready вызван');
                        initAddressAutocomplete();
                        initMap();
                    });
                } else {
                    console.error('ymaps все еще не определен после загрузки скрипта');
                }
            };
            script.onerror = function() {
                console.error('Ошибка загрузки скрипта API');
            };
            document.head.appendChild(script);
        } else {
            console.log('API уже загружен');
            ymaps.ready(function() {
                console.log('ymaps.ready вызван (API уже был)');
                initAddressAutocomplete();
                initMap();
            });
        }
    }

    // Запуск
    if (document.readyState === 'loading') {
        document.addEventListener('DOMContentLoaded', init);
    } else {
        init();
    }
})();
