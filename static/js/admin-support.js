(function () {
    var root = document.getElementById('adminSupportApp');
    if (!root) return;

    var threadsUrl = root.dataset.threadsUrl;
    var unreadUrl = root.dataset.unreadUrl;
    var threadListEl = document.getElementById('adminSupportThreadList');
    var messagesEl = document.getElementById('adminSupportMessages');
    var threadTitleEl = document.getElementById('adminSupportThreadTitle');
    var form = document.getElementById('adminSupportForm');
    var input = document.getElementById('adminSupportInput');
    var navBadge = document.getElementById('adminSupportNavBadge');

    var selectedId = null;
    var lastMessageId = 0;
    var listPoll = null;
    var chatPoll = null;

    function esc(s) {
        if (!s) return '';
        var d = document.createElement('div');
        d.textContent = s;
        return d.innerHTML;
    }

    function formatTime(iso) {
        if (!iso) return '';
        try {
            var d = new Date(iso.replace('Z', ''));
            return d.toLocaleString('ru-RU', {
                day: '2-digit',
                month: '2-digit',
                hour: '2-digit',
                minute: '2-digit',
            });
        } catch (e) {
            return '';
        }
    }

    function fetchJson(url, opts) {
        opts = opts || {};
        opts.credentials = 'same-origin';
        opts.headers = opts.headers || {};
        if (opts.body && typeof opts.body === 'object') {
            opts.headers['Content-Type'] = 'application/json';
            opts.body = JSON.stringify(opts.body);
        }
        return fetch(url, opts).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    }

    function messagesUrl(id) {
        return '/api/admin/support/threads/' + id + '/messages';
    }

    function pollUrl(id) {
        return '/api/admin/support/threads/' + id + '/poll';
    }

    function updateNavUnread() {
        fetchJson(unreadUrl)
            .then(function (data) {
                var n = data.count || 0;
                if (navBadge) {
                    if (n > 0) {
                        navBadge.textContent = n > 99 ? '99+' : String(n);
                        navBadge.style.display = 'inline-flex';
                    } else {
                        navBadge.style.display = 'none';
                    }
                }
            })
            .catch(function () {});
    }

    function renderThreadList(threads) {
        threadListEl.innerHTML = '';
        if (!threads.length) {
            threadListEl.innerHTML =
                '<p class="admin-support-empty">Пока нет обращений. Сообщения появятся, когда клиент или владелец напишет в чат с сайта.</p>';
            return;
        }
        threads.forEach(function (t) {
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'admin-support-thread-item' + (t.id === selectedId ? ' is-active' : '');
            if (t.unread_count > 0) btn.classList.add('has-unread');
            btn.dataset.id = t.id;
            var preview = t.last_message_preview || 'Нет сообщений';
            btn.innerHTML =
                '<span class="admin-support-thread-name">' +
                esc(t.participant_name) +
                '</span>' +
                '<span class="admin-support-thread-preview">' +
                esc(preview) +
                '</span>' +
                (t.unread_count > 0 ? '<span class="admin-support-thread-unread">' + t.unread_count + '</span>' : '');
            btn.addEventListener('click', function () {
                selectThread(t.id);
            });
            threadListEl.appendChild(btn);
        });
    }

    function loadThreads() {
        return fetchJson(threadsUrl).then(function (data) {
            renderThreadList(data.threads || []);
            updateNavUnread();
        });
    }

    function appendMessage(m, scroll) {
        var div = document.createElement('div');
        div.className = 'support-widget-msg ' + (m.is_from_admin ? 'support-widget-msg-admin' : 'support-widget-msg-user');
        div.dataset.id = m.id;
        div.innerHTML =
            '<div class="support-widget-msg-meta">' +
            esc(m.sender) +
            ' · ' +
            esc(formatTime(m.created_at)) +
            '</div><div class="support-widget-msg-body">' +
            esc(m.body).replace(/\n/g, '<br>') +
            '</div>';
        messagesEl.appendChild(div);
        if (m.id > lastMessageId) lastMessageId = m.id;
        if (scroll) messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function renderMessages(list) {
        messagesEl.innerHTML = '';
        lastMessageId = 0;
        list.forEach(function (m) {
            appendMessage(m, false);
        });
        messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function stopChatPoll() {
        if (chatPoll) {
            clearInterval(chatPoll);
            chatPoll = null;
        }
    }

    function startChatPoll() {
        stopChatPoll();
        if (!selectedId) return;
        chatPoll = setInterval(function () {
            var url = pollUrl(selectedId) + '?after=' + lastMessageId;
            fetchJson(url)
                .then(function (data) {
                    var list = data.messages || [];
                    if (list.length) {
                        list.forEach(function (m) {
                            appendMessage(m, true);
                        });
                        loadThreads();
                    }
                })
                .catch(function () {});
        }, 2500);
    }

    function selectThread(id) {
        selectedId = id;
        form.hidden = false;
        input.disabled = false;
        stopChatPoll();
        fetchJson(messagesUrl(id))
            .then(function (data) {
                threadTitleEl.textContent = data.participant_name + ' · ' + (data.participant_email || '');
                renderMessages(data.messages || []);
                startChatPoll();
                loadThreads();
            })
            .catch(function () {
                threadTitleEl.textContent = 'Не удалось загрузить диалог';
            });
    }

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        if (!selectedId) return;
        var text = (input.value || '').trim();
        if (!text) return;
        input.disabled = true;
        fetchJson(messagesUrl(selectedId), { method: 'POST', body: { body: text } })
            .then(function (data) {
                input.value = '';
                if (data.message) appendMessage(data.message, true);
                loadThreads();
            })
            .catch(function () {})
            .then(function () {
                input.disabled = false;
                input.focus();
            });
    });

    listPoll = setInterval(function () {
        loadThreads().catch(function () {});
    }, 5000);

    loadThreads().catch(function () {});
    updateNavUnread();
    setInterval(updateNavUnread, 15000);
})();
