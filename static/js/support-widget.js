(function () {
    var root = document.getElementById('supportWidget');
    if (!root) return;

    var threadUrl = root.dataset.threadUrl;
    var messagesUrl = root.dataset.messagesUrl;
    var unreadUrl = root.dataset.unreadUrl;
    var toggle = document.getElementById('supportWidgetToggle');
    var panel = document.getElementById('supportWidgetPanel');
    var closeBtn = document.getElementById('supportWidgetClose');
    var messagesEl = document.getElementById('supportWidgetMessages');
    var form = document.getElementById('supportWidgetForm');
    var input = document.getElementById('supportWidgetInput');
    var badge = document.getElementById('supportWidgetBadge');

    var open = false;
    var pollTimer = null;
    var unreadTimer = null;
    var lastMessageId = 0;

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

    function renderMessages(list, scroll) {
        messagesEl.innerHTML = '';
        lastMessageId = 0;
        list.forEach(function (m) {
            appendMessage(m, false);
        });
        if (scroll) messagesEl.scrollTop = messagesEl.scrollHeight;
    }

    function fetchJson(url, opts) {
        opts = opts || {};
        opts.credentials = 'same-origin';
        opts.headers = opts.headers || {};
        if (opts.body && typeof opts.body === 'object' && !(opts.body instanceof FormData)) {
            opts.headers['Content-Type'] = 'application/json';
            opts.body = JSON.stringify(opts.body);
        }
        return fetch(url, opts).then(function (r) {
            if (!r.ok) throw new Error('HTTP ' + r.status);
            return r.json();
        });
    }

    function loadThread() {
        return fetchJson(threadUrl).then(function (data) {
            renderMessages(data.messages || [], true);
        });
    }

    function pollNew() {
        if (!open) return;
        var url = messagesUrl + (messagesUrl.indexOf('?') >= 0 ? '&' : '?') + 'after=' + lastMessageId;
        fetchJson(url)
            .then(function (data) {
                var list = data.messages || [];
                if (list.length) {
                    list.forEach(function (m) {
                        appendMessage(m, true);
                    });
                    messagesEl.scrollTop = messagesEl.scrollHeight;
                }
            })
            .catch(function () {});
    }

    function updateUnreadBadge() {
        fetchJson(unreadUrl)
            .then(function (data) {
                var n = data.count || 0;
                if (n > 0) {
                    badge.textContent = n > 99 ? '99+' : String(n);
                    badge.hidden = false;
                } else {
                    badge.hidden = true;
                }
            })
            .catch(function () {});
    }

    function startPoll() {
        stopPoll();
        pollTimer = setInterval(pollNew, 2500);
    }

    function stopPoll() {
        if (pollTimer) {
            clearInterval(pollTimer);
            pollTimer = null;
        }
    }

    function setOpen(v) {
        open = v;
        if (v) {
            panel.classList.add('support-widget-panel--open');
            panel.setAttribute('aria-hidden', 'false');
        } else {
            panel.classList.remove('support-widget-panel--open');
            panel.setAttribute('aria-hidden', 'true');
        }
        toggle.setAttribute('aria-expanded', v ? 'true' : 'false');
        if (v) {
            stopPoll();
            loadThread()
                .then(function () {
                    startPoll();
                    updateUnreadBadge();
                })
                .catch(function () {});
        } else {
            stopPoll();
            updateUnreadBadge();
        }
    }

    toggle.addEventListener('click', function () {
        if (open) {
            setOpen(false);
        } else {
            setOpen(true);
        }
    });
    closeBtn.addEventListener('click', function () {
        setOpen(false);
    });

    form.addEventListener('submit', function (e) {
        e.preventDefault();
        var text = (input.value || '').trim();
        if (!text) return;
        input.disabled = true;
        fetchJson(messagesUrl, { method: 'POST', body: { body: text } })
            .then(function (data) {
                input.value = '';
                if (data.message) appendMessage(data.message, true);
                messagesEl.scrollTop = messagesEl.scrollHeight;
            })
            .catch(function () {})
            .then(function () {
                input.disabled = false;
                input.focus();
            });
    });

    unreadTimer = setInterval(updateUnreadBadge, 15000);
    updateUnreadBadge();
})();
