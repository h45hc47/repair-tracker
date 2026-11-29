// Тема, меню и мелкие переключатели. Без зависимостей; состояние хранится в браузере (на каждом устройстве своё).
(function () {
  var root = document.documentElement;
  var store = function (k, v) { try { localStorage.setItem(k, v); } catch (e) {} };
  var read = function (k) { try { return localStorage.getItem(k); } catch (e) { return null; } };
  var mobile = function () { return window.matchMedia('(max-width: 767px)').matches; };

  document.addEventListener('click', function (e) {
    var t = e.target.closest('[data-nav-open],[data-nav-close],[data-nav-collapse],[data-toggle],.nav-link');
    if (!t) return;
    if (t.hasAttribute('data-nav-open')) root.dataset.menu = 'open';
    else if (t.hasAttribute('data-nav-close')) delete root.dataset.menu;
    else if (t.hasAttribute('data-nav-collapse')) {
      var collapsed = root.dataset.nav === 'collapsed';
      if (collapsed) delete root.dataset.nav; else root.dataset.nav = 'collapsed';
      store('nav', collapsed ? 'expanded' : 'collapsed');
    } else if (t.hasAttribute('data-toggle')) {
      var box = document.querySelector(t.dataset.toggle);
      if (box) { box.hidden = !box.hidden; var f = !box.hidden && box.querySelector('input,select'); if (f) f.focus(); }
    } else if (mobile()) delete root.dataset.menu;  // выбор пункта закрывает меню на телефоне
  });
  document.addEventListener('keydown', function (e) { if (e.key === 'Escape') delete root.dataset.menu; });

  document.querySelectorAll('input[name=theme]').forEach(function (r) {
    r.checked = r.value === (root.dataset.theme || 'auto');
    r.addEventListener('change', function () { store('theme', r.value); root.dataset.theme = r.value; });
  });

  // генератор пароля для администратора: подставляет случайный пароль в поле и показывает его, чтобы передать пользователю
  document.querySelectorAll('[data-gen-password]').forEach(function (b) {
    b.addEventListener('click', function () {
      var input = document.querySelector(b.dataset.genPassword);
      if (!input) return;
      var chars = 'abcdefghjkmnpqrstuvwxyzABCDEFGHJKLMNPQRSTUVWXYZ23456789', out = '';
      var rnd = new Uint32Array(16);
      crypto.getRandomValues(rnd);
      for (var i = 0; i < rnd.length; i++) out += chars[rnd[i] % chars.length];
      input.value = out; input.focus(); input.select();
    });
  });

  // «сегодня» берётся из браузера, а не с сервера: у контейнера свой часовой пояс
  document.querySelectorAll('input[data-today]').forEach(function (i) {
    if (!i.value) i.value = new Date().toLocaleDateString('sv');
  });
})();
