(function(){
  // Ajusta si tu admin vive con otro path
  var POLL_URL = '/tienda/alertas/poll/?limit=8';
  var MARK_URL = '/tienda/alertas/marcar/';

  // Utilidad: POST JSON simple
  async function postJSON(url, data) {
    try {
      const resp = await fetch(url, {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json'
          // Si deseas CSRF: agrega 'X-CSRFToken': (leer cookie)
        },
        body: JSON.stringify(data || {})
      });
      return await resp.json();
    } catch (e) {
      return { ok:false, error: String(e) };
    }
  }

  // Crea el botón flotante (campanita) y el panel
  function ensureBell() {
    if (document.getElementById('tiendaBell')) return;

    var wrap = document.createElement('div');
    wrap.id = 'tiendaBellWrap';
    wrap.style.cssText =
      'position:fixed;right:18px;bottom:18px;z-index:99999;font-family:system-ui,Segoe UI,Roboto,Arial,sans-serif;';

    var btn = document.createElement('button');
    btn.id = 'tiendaBell';
    btn.type = 'button';
    btn.title = 'Alertas de pedidos';
    btn.style.cssText =
      'position:relative;width:52px;height:52px;border-radius:26px;border:0;box-shadow:0 6px 18px rgba(0,0,0,.15);background:#0d6efd;color:#fff;cursor:pointer;';
    btn.innerHTML = '<span style="font-size:22px;line-height:52px;display:inline-block;">🔔</span>';

    var badge = document.createElement('span');
    badge.id = 'tiendaBellBadge';
    badge.style.cssText =
      'position:absolute;top:-6px;right:-6px;background:#dc3545;color:#fff;border-radius:14px;padding:1px 6px;font-size:12px;display:none;';
    badge.textContent = '0';
    btn.appendChild(badge);

    var panel = document.createElement('div');
    panel.id = 'tiendaBellPanel';
    panel.style.cssText =
      'position:absolute;right:0;bottom:62px;width:340px;max-height:60vh;overflow:auto;background:#fff;border:1px solid #ddd;border-radius:10px;box-shadow:0 10px 24px rgba(0,0,0,.2);display:none;';
    panel.innerHTML =
      '<div style="padding:10px 12px;border-bottom:1px solid #eee;font-weight:600;">Alertas recientes</div>' +
      '<div id="tiendaBellList" style="padding:6px 6px 10px 6px;"></div>' +
      '<div id="tiendaBellEmpty" style="padding:10px 12px;color:#666;display:none;">Sin alertas pendientes.</div>';

    wrap.appendChild(btn);
    wrap.appendChild(panel);
    document.body.appendChild(wrap);

    btn.addEventListener('click', function(){
      panel.style.display = (panel.style.display === 'none' || panel.style.display === '') ? 'block' : 'none';
    });

    // cierra si haces click fuera
    document.addEventListener('click', function(ev){
      var inside = wrap.contains(ev.target);
      if (!inside) panel.style.display = 'none';
    });
  }

  function setBadge(n) {
    var b = document.getElementById('tiendaBellBadge');
    if (!b) return;
    var v = parseInt(n || 0, 10);
    if (isNaN(v) || v <= 0) {
      b.style.display = 'none';
      b.textContent = '0';
    } else {
      b.style.display = 'inline-block';
      b.textContent = String(v);
    }
  }

  function renderList(items) {
    var list = document.getElementById('tiendaBellList');
    var empty = document.getElementById('tiendaBellEmpty');
    if (!list || !empty) return;

    list.innerHTML = '';
    if (!items || !items.length) {
      empty.style.display = 'block';
      return;
    }
    empty.style.display = 'none';

    items.forEach(function(it){
      var row = document.createElement('div');
      row.style.cssText = 'border:1px solid #eee;border-radius:8px;padding:8px 10px;margin:8px;';

      var t = document.createElement('div');
      t.style.cssText = 'font-weight:600;margin-bottom:4px;';
      t.textContent = it.resumen || ('Pedido #' + it.pedido_id);
      row.appendChild(t);

      var meta = document.createElement('div');
      meta.style.cssText = 'font-size:12px;color:#666;margin-bottom:6px;';
      meta.textContent = (it.creado_en || '') + ' · ' + (it.evento || '');
      row.appendChild(meta);

      var actions = document.createElement('div');
      actions.style.cssText = 'display:flex;gap:8px;';

      if (it.url_admin_pedido) {
        var a1 = document.createElement('a');
        a1.href = it.url_admin_pedido;
        a1.textContent = 'Abrir Pedido';
        a1.className = 'button';
        a1.style.cssText = 'display:inline-block;padding:6px 10px;background:#0d6efd;color:#fff;border-radius:6px;text-decoration:none;';
        actions.appendChild(a1);
      }

      if (it.url_timeline) {
        var a2 = document.createElement('a');
        a2.href = it.url_timeline;
        a2.target = '_blank';
        a2.textContent = 'Historial';
        a2.className = 'button';
        a2.style.cssText = 'display:inline-block;padding:6px 10px;background:#6c757d;color:#fff;border-radius:6px;text-decoration:none;';
        actions.appendChild(a2);
      }

      var done = document.createElement('button');
      done.type = 'button';
      done.textContent = 'Marcar atendida';
      done.style.cssText = 'padding:6px 10px;border:0;border-radius:6px;background:#20c997;color:#fff;cursor:pointer;';
      done.addEventListener('click', async function(){
        try {
          var resp = await postJSON(MARK_URL, { id: it.id });
          // Actualiza inmediatamente UI: quita la tarjeta
          row.remove();
          // Reduce badge en 1
          var b = document.getElementById('tiendaBellBadge');
          var old = parseInt((b && b.textContent) || '0', 10) || 0;
          var nv = Math.max(0, old - 1);
          setBadge(nv);
          if (!list.children.length) {
            document.getElementById('tiendaBellEmpty').style.display = 'block';
          }
        } catch(e){}
      });
      actions.appendChild(done);

      row.appendChild(actions);
      list.appendChild(row);
    });
  }

  async function tick() {
    try {
      const r = await fetch(POLL_URL, { headers: { 'X-Requested-With': 'XMLHttpRequest' }, cache: 'no-store' });
      if (!r.ok) throw new Error(r.status);
      const data = await r.json();
      if (data && data.ok) {
        ensureBell();
        setBadge(data.count || 0);
        renderList(data.items || []);
      }
    } catch(e) {
      // silencioso
    } finally {
      setTimeout(tick, 12000); // 12s
    }
  }

  // Init
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', tick);
  } else {
    tick();
  }
})();
