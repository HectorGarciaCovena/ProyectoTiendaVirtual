(function () {
  // =================================
  // Utils
  // =================================
  function getCookie(name) {
    const m = document.cookie.match('(^|;)\\s*' + name + '\\s*=\\s*([^;]+)');
    return m ? m.pop() : '';
  }

  function updateCartBadge(n) {
    const b = document.getElementById('cartCountBadge');
    if (!b) return;
    const val = parseInt(n || 0, 10);
    b.textContent = isNaN(val) ? 0 : val;
    b.classList.toggle('d-none', val <= 0);
  }

  function fmtUSD(num) {
    try { return '$' + Number(num ?? 0).toFixed(2); } catch { return '$0.00'; }
  }

  // ===== Toaster unificado (arriba-derecha) =====
  function ensureToastContainer() {
    if (document.getElementById('toastStack')) return;
    const c = document.createElement('div');
    c.id = 'toastStack';
    c.className = 'position-fixed top-0 end-0 p-3';
    c.style.zIndex = 1080;
    document.body.appendChild(c);
  }

  function showToast(text, type = 'success', timeoutMs = 5000) {
    if (!text) return;
    ensureToastContainer();
    const stack = document.getElementById('toastStack');
    const box = document.createElement('div');
    box.className = `alert alert-${type} app-toast shadow`;
    box.setAttribute('role', 'alert');
    box.textContent = text;
    stack.appendChild(box);
    setTimeout(() => {
      try { bootstrap.Alert.getOrCreateInstance(box).close(); } catch { box.remove(); }
    }, timeoutMs);
  }

  // Mantén compatibilidad con el código existente
  const showTempAlert = showToast;

  // Lee mensajes Django embebidos en base.html y muéstralos como toasts
  function handleServerMessages() {
    const script = document.getElementById('serverMessages');
    if (!script) return;
    let arr = [];
    try { arr = JSON.parse(script.textContent || '[]'); } catch {}
    const seen = new Set();
    arr.forEach(m => {
      const key = (m.level || 'info') + '|' + (m.text || '');
      if (seen.has(key)) return; // dedupe
      seen.add(key);
      const level = (m.level || 'info')
        .replace('error', 'danger')
        .replace('debug', 'secondary');
      showToast(m.text, level);
    });
  }

  // =================================
  // Sincronización inicial del badge
  // =================================
  function initialCartSync() {
    const body = document.body;

    if (body.hasAttribute('data-cart-cleared')) {
      updateCartBadge(0);
      localStorage.setItem('cart:count', '0');
      localStorage.setItem('cart:cleared', String(Date.now()));
      return;
    }

    const serverAttr = body.getAttribute('data-cart-count');
    const serverCount = serverAttr !== null && serverAttr !== '' ? parseInt(serverAttr, 10) : NaN;
    if (!isNaN(serverCount)) {
      updateCartBadge(serverCount);
      localStorage.setItem('cart:count', String(serverCount));
      return;
    }

    const cached = localStorage.getItem('cart:count');
    if (cached !== null) updateCartBadge(cached);
  }

  // =================================
  // Navbar: dropdown hover (desktop)
  // =================================
  function setupDropdownHover() {
    const isDesktop = () => window.matchMedia('(min-width: 992px)').matches;
    document.querySelectorAll('.dropdown-hover').forEach((dd) => {
      const toggle = dd.querySelector('[data-bs-toggle="dropdown"]');
      const menu   = dd.querySelector('.dropdown-menu');
      if (!toggle || !menu || typeof bootstrap === 'undefined') return;

      const bsDropdown = new bootstrap.Dropdown(toggle, { autoClose: true });
      let hideTimer;

      dd.addEventListener('mouseenter', () => {
        if (!isDesktop()) return;
        clearTimeout(hideTimer);
        bsDropdown.show();
      });
      dd.addEventListener('mouseleave', () => {
        if (!isDesktop()) return;
        hideTimer = setTimeout(() => bsDropdown.hide(), 120);
      });
      menu.addEventListener('mouseenter', () => clearTimeout(hideTimer));
      menu.addEventListener('mouseleave', () => {
        if (!isDesktop()) return;
        hideTimer = setTimeout(() => bsDropdown.hide(), 120);
      });
    });
  }

  // =================================
  // Carrito: AJAX helpers
  // =================================
  async function postForm(url, data, contentType = 'application/x-www-form-urlencoded') {
    const fetchOpts = {
      method: 'POST',
      headers: {
        'X-Requested-With': 'XMLHttpRequest',
        'X-CSRFToken': getCookie('csrftoken')
      }
    };
    if (contentType) fetchOpts.headers['Content-Type'] = contentType;
    fetchOpts.body = contentType === 'application/x-www-form-urlencoded'
      ? new URLSearchParams(data)
      : data;

    const resp = await fetch(url, fetchOpts);
    return resp.json();
  }

  function afterCartResponse(data, opts = {}) {
    const count = ('cart_count' in data) ? parseInt(data.cart_count, 10)
                 : ('count' in data) ? parseInt(data.count, 10)
                 : null;

    if (count !== null && !isNaN(count)) {
      updateCartBadge(count);
      localStorage.setItem('cart:count', String(count));
      if (count <= 0) {
        localStorage.setItem('cart:cleared', String(Date.now()));
      }
    }

    const totalEl = document.getElementById('cartTotal');
    if (totalEl) {
      const total = (data.cart_total ?? data.total);
      if (total !== undefined) totalEl.textContent = total;
    }

    if (opts.lineSel && data.line_subtotal !== undefined) {
      const line = document.querySelector(opts.lineSel);
      if (line) line.textContent = data.line_subtotal;
    }

    if (opts.rowSel && (data.removed === true || parseInt(data.cantidad, 10) <= 0)) {
      const row = document.querySelector(opts.rowSel);
      if (row) row.remove();
    }
  }

  function setupCartActions() {
    // Agregar
    document.querySelectorAll('[data-add-to-cart]').forEach(btn => {
      btn.addEventListener('click', async (ev) => {
        ev.preventDefault();
        const url  = btn.getAttribute('data-url');
        const body = btn.getAttribute('data-body') || 'cantidad=1';
        if (!url) return;
        try {
          const data = await postForm(url, body);
          if (data && data.ok) {
            afterCartResponse(data);
            showTempAlert(data.message || 'Producto agregado.');
          } else {
            showTempAlert((data && data.message) || 'No se pudo agregar ¡PRODUCTO AGOTADO!... Recargar Página', 'danger');
          }
        } catch { showTempAlert('Error de red al agregar.', 'danger'); }
      });
    });

    // Quitar
    document.querySelectorAll('[data-remove-from-cart]').forEach(btn => {
      btn.addEventListener('click', async (ev) => {
        ev.preventDefault();
        const url    = btn.getAttribute('data-url');
        const rowSel = btn.getAttribute('data-row');
        if (!url) return;

        try {
          const data = await postForm(url, {});
          if (data && data.ok) {
            afterCartResponse(data, { rowSel });
            showTempAlert(data.message || 'Producto eliminado.');
          } else {
            showTempAlert((data && data.message) || 'No se pudo eliminar.', 'danger');
          }
        } catch { showTempAlert('Error de red al eliminar.', 'danger'); }
      });
    });

    // Actualizar cantidad
    document.querySelectorAll('[data-update-cart]').forEach(btn => {
      btn.addEventListener('click', async (ev) => {
        ev.preventDefault();
        const url      = btn.getAttribute('data-url');
        const inputSel = btn.getAttribute('data-input');
        const rowSel   = btn.getAttribute('data-row');
        const lineSel  = btn.getAttribute('data-line');

        const input    = inputSel ? document.querySelector(inputSel) : null;
        const cantidad = input ? input.value : 1;
        if (!url) return;

        try {
          const data = await postForm(url, { cantidad });
          if (data && data.ok) {
            afterCartResponse(data, { rowSel, lineSel });
            showTempAlert(data.message || 'Cantidad actualizada.');
          } else {
            showTempAlert((data && data.message) || 'No se pudo actualizar.', 'danger');
          }
        } catch { showTempAlert('Error de red al actualizar.', 'danger'); }
      });
    });

    // Sincroniza entre pestañas
    window.addEventListener('storage', (e) => {
      if (e.key === 'cart:count')   updateCartBadge(e.newValue);
      if (e.key === 'cart:cleared') updateCartBadge(0);
    });
  }

  // =================================
  // Hero / Carousel
  // =================================
  function setupHeroCarousel() {
    const el = document.getElementById('heroCarousel');
    if (el && window.bootstrap && bootstrap.Carousel) {
      bootstrap.Carousel.getOrCreateInstance(el, { interval: 4000, ride: 'carousel' });
    }
  }

  // =================================
  // Tawk (solo si autenticado)
  // =================================
  function maybeLoadTawk() {
    const isAuth = (document.body.getAttribute('data-authenticated') === 'true');
    if (!isAuth) return;
    if (document.getElementById('tawk-script')) return;
    const s1 = document.createElement('script');
    s1.async = true; s1.id = 'tawk-script';
    s1.src = 'https://embed.tawk.to/68843e74ec9db219126f6a7c/1j1297tmr';
    s1.charset = 'UTF-8'; s1.setAttribute('crossorigin', '*');
    const s0 = document.getElementsByTagName('script')[0];
    s0.parentNode.insertBefore(s1, s0);
  }

  // =================================
  // Registro (validación con requisitos que desaparecen)
  // =================================
  function setupRegistroValidation() {
    const fields = {
      nombre:   document.getElementById('id_nombre_completo'),
      email:    document.getElementById('id_email'),
      telefono: document.getElementById('id_telefono'),
      direccion:document.getElementById('id_direccion'),
      password: document.getElementById('id_password1'),
      confirm:  document.getElementById('id_password2'),
      acepta:   document.getElementById('id_acepta_politicas'),
      boton:    document.getElementById('btn_registrar')
    };
    if (!fields.password || !fields.confirm || !fields.boton) return;

    // Contenedores de mensajes
    const reqBox  = document.getElementById('password_requirements'); // NUEVO
    const errBox1 = document.getElementById('password1_errors');      // opcional (server-side)
    const errBox2 = document.getElementById('confirm_password_error');

    // Requisitos
    const REQUIREMENTS = [
      { id: 'len',   msg: 'Al menos 8 caracteres',                         test: p => p.length >= 8 },
      { id: 'upper', msg: 'Al menos 1 letra mayúscula (A–Z)',              test: p => /[A-Z]/.test(p) },
      { id: 'lower', msg: 'Al menos 1 letra minúscula (a–z)',              test: p => /[a-z]/.test(p) },
      { id: 'num',   msg: 'Al menos 1 número (0–9)',                       test: p => /[0-9]/.test(p) },
      { id: 'sym',   msg: 'Al menos 1 símbolo (!@#$%^&*(),.?":{}|<>)',     test: p => /[!@#$%^&*(),.?":{}|<>]/.test(p) },
    ];
    let pending = new Map(REQUIREMENTS.map(r => [r.id, r.msg]));
    let shown = false;

    function renderRequirements() {
      if (!reqBox) return;
      if (pending.size === 0) {
        reqBox.innerHTML = '<span class="text-success">✓ Requisitos completos</span>';
        return;
      }
      const items = Array.from(pending.values()).map(m => `<li>${m}</li>`).join('');
      reqBox.innerHTML = `
        <div class="small">
          <div class="mb-1"><strong>La contraseña debe incluir:</strong></div>
          <ul class="mb-0 ps-3">${items}</ul>
        </div>`;
    }

    function updatePending(pwd) {
      pending = new Map(
        REQUIREMENTS.filter(r => !r.test(pwd)).map(r => [r.id, r.msg])
      );
      renderRequirements();
      // feedback visual al campo
      if (pwd.length === 0) {
        fields.password.classList.remove('is-valid', 'is-invalid');
      } else {
        fields.password.classList.toggle('is-valid', pending.size === 0);
        fields.password.classList.toggle('is-invalid', pending.size > 0);
      }
    }

    function campoLleno(el) {
      if (!el) return true;
      if (el.type === 'checkbox') return el.checked;
      return String(el.value || '').trim().length > 0;
    }

    function validarCoincidencia() {
      const p1 = fields.password.value || '';
      const p2 = fields.confirm.value || '';
      if (p2.length > 0 && p1 !== p2) {
        if (errBox2) errBox2.innerHTML = '<div class="text-danger mt-1">Las contraseñas no coinciden.</div>';
        fields.confirm.classList.add('is-invalid');
        fields.confirm.classList.remove('is-valid');
        return false;
      }
      if (errBox2) errBox2.innerHTML = '';
      if (p2.length > 0) {
        fields.confirm.classList.remove('is-invalid');
        fields.confirm.classList.add('is-valid');
      } else {
        fields.confirm.classList.remove('is-invalid', 'is-valid');
      }
      return p2.length > 0 ? true : false;
    }

    function refreshButton() {
      const allFilled =
        campoLleno(fields.nombre) &&
        campoLleno(fields.email) &&
        campoLleno(fields.telefono) &&
        campoLleno(fields.direccion) &&
        campoLleno(fields.password) &&
        campoLleno(fields.confirm) &&
        campoLleno(fields.acepta);

      const pwdOk = pending.size === 0;
      const match = fields.password.value === fields.confirm.value && fields.confirm.value.length > 0;

      fields.boton.disabled = !(allFilled && pwdOk && match);
    }

    // Eventos
    fields.password.addEventListener('focus', () => {
      if (reqBox && !shown) {
        updatePending(fields.password.value || '');
        reqBox.style.display = 'block';
        shown = true;
      }
    });

    fields.password.addEventListener('input', () => {
      updatePending(fields.password.value || '');
      validarCoincidencia();
      refreshButton();
    });

    fields.password.addEventListener('blur', () => {
      // Si quieres ocultarlo al salir y está vacío:
      if ((fields.password.value || '').length === 0 && reqBox) {
        reqBox.innerHTML = '';
        reqBox.style.display = 'none';
        shown = false;
      }
    });

    fields.confirm.addEventListener('input', () => {
      validarCoincidencia();
      refreshButton();
    });

    [fields.nombre, fields.email, fields.telefono, fields.direccion, fields.acepta].forEach(el => {
      if (!el) return;
      el.addEventListener(el.type === 'checkbox' ? 'change' : 'input', refreshButton);
    });

    // Estado inicial
    if (reqBox) reqBox.style.display = 'none';
    if (errBox1) errBox1.innerHTML = '';
    if (errBox2) errBox2.innerHTML = '';
    fields.boton.disabled = true;
  }

  // =================================
  // Reportes admin (Chart.js) - ROBUSTO y GLOBAL
  // =================================
  function setupAdminReports(retry = 0) {
    // 0) Chart.js listo?
    if (typeof Chart === 'undefined') {
      if (retry === 0) window.addEventListener('load', () => setupAdminReports(99), { once: true });
      if (retry < 8) return setTimeout(() => setupAdminReports(retry + 1), 150);
      console.warn('[Reportes] Chart.js no disponible.');
      return;
    }

    // 1) Canvases presentes?
    const pedidosCanvas   = document.getElementById('graficoPedidos');
    const productosCanvas = document.getElementById('graficoProductos');
    const metodosCanvas   = document.getElementById('graficoMetodosPago');
    if (!pedidosCanvas && !productosCanvas && !metodosCanvas) {
      // Nada que hacer en esta página
      return;
    }

    // 2) Datos: usa window.REPORTES_DATA si existe; si no, lee el tag JSON
    let data = (typeof window !== 'undefined' && window.REPORTES_DATA) || null;
    if (!data) {
      const tag = document.getElementById('reportes-data');
      if (!tag || !tag.textContent.trim()) {
        if (retry < 8) return setTimeout(() => setupAdminReports(retry + 1), 150);
        console.warn('[Reportes] Sin datos para gráficos.');
        data = { pedidosPorDia: [], productosVendidos: [], metodosPago: [] };
      } else {
        try { data = JSON.parse(tag.textContent); }
        catch (e) {
          console.error('[Reportes] JSON inválido en reportes-data:', e);
          data = { pedidosPorDia: [], productosVendidos: [], metodosPago: [] };
        }
      }
    }
    // Traza útil
    try { console.debug('[Reportes] DATA', data); } catch {}

    // Helpers
    const show = (el, on) => { if (el) el.style.display = on ? '' : 'none'; };
    const toInt = (v) => { const n = parseInt(v, 10); return isNaN(n) ? 0 : n; };
    const palette = (n) => Array.from({ length: n }, () => {
      const r = Math.floor(Math.random()*255), g = Math.floor(Math.random()*255), b = Math.floor(Math.random()*255);
      return `rgba(${r}, ${g}, ${b}, 0.6)`;
    });
    const labelPago = (k) => ({ online: 'PayPal', 'contra_entrega': 'Contra entrega', transferencia: 'Transferencia' }[k] || k || 'Desconocido');

    // 3) Gráfico: Pedidos por día
    if (pedidosCanvas) {
      const labels = (data.pedidosPorDia || []).map(x => x.fecha);
      const values = (data.pedidosPorDia || []).map(x => toInt(x.cantidad));
      const hasData = values.some(v => v > 0);
      try { console.debug('[Reportes] PedidosPorDia', labels, values); } catch {}

      if (!hasData) {
        show(pedidosCanvas, false);
        show(document.getElementById('noPedidos'), true);
      } else {
        new Chart(pedidosCanvas, {
          type: 'line',
          data: { labels, datasets: [{ label: 'Pedidos pagados', data: values, tension: 0.3, fill: false }] },
          options: { responsive: true, plugins: { legend: { display: true } }, scales: { y: { beginAtZero: true, precision: 0 } } }
        });
      }
    }

    // 4) Gráfico: Productos más vendidos
    if (productosCanvas) {
      const labels = (data.productosVendidos || []).map(x => x['producto__nombre']);
      const values = (data.productosVendidos || []).map(x => toInt(x.total));
      const hasData = values.some(v => v > 0);
      try { console.debug('[Reportes] TopProductos', labels, values); } catch {}

      if (!hasData) {
        show(productosCanvas, false);
        show(document.getElementById('noProductos'), true);
      } else {
        new Chart(productosCanvas, {
          type: 'bar',
          data: { labels, datasets: [{ label: 'Unidades vendidas', data: values, backgroundColor: palette(values.length) }] },
          options: { responsive: true, plugins: { legend: { display: true } }, scales: { y: { beginAtZero: true, precision: 0 } } }
        });
      }
    }

    // 5) Gráfico: Métodos de pago
    if (metodosCanvas) {
      const labels = (data.metodosPago || []).map(x => labelPago(x.metodo_pago));
      const values = (data.metodosPago || []).map(x => toInt(x.total));
      const hasData = values.some(v => v > 0);
      try { console.debug('[Reportes] MétodosPago', labels, values); } catch {}

      if (!hasData) {
        show(metodosCanvas, false);
        show(document.getElementById('noMetodos'), true);
      } else {
        new Chart(metodosCanvas, {
          type: 'doughnut',
          data: { labels, datasets: [{ label: 'Pedidos', data: values, backgroundColor: palette(values.length) }] },
          options: { responsive: true, plugins: { legend: { position: 'bottom' } } }
        });
      }
    }
  }

  /* Asegura visibilidad global aunque este archivo esté dentro de una IIFE */
  try { window.setupAdminReports = setupAdminReports; } catch {}
  // Si tu archivo ya hace init en DOMContentLoaded, esto no molesta;
  // si no, este init dispara el pintado cuando todo esté listo.
  document.addEventListener('DOMContentLoaded', () => {
    // si ya existen datos, pinta; si no, reintenta un poco
    let tries = 0;
    (function tick() {
      if (window.REPORTES_DATA && typeof Chart !== 'undefined') { setupAdminReports(); return; }
      if (tries++ > 8) { setupAdminReports(); return; }
      setTimeout(tick, 120);
    })();
  });

  // =================================
  // Modal: Detalles del Pedido (AJAX)
  // =================================
  function ensureOrderModal() {
    if (document.getElementById('orderDetailsModal')) return;
    if (!document.querySelector('[data-order-details]')) return; // <-- clave

    const html = `
<div class="modal fade" id="orderDetailsModal" tabindex="-1" aria-hidden="true" style="display:none">
  <div class="modal-dialog modal-dialog-scrollable modal-lg">
    <div class="modal-content">
      <div class="modal-header">
        <h5 class="modal-title">Detalle del Pedido</h5>
        <button type="button" class="btn-close" data-bs-dismiss="modal" aria-label="Cerrar"></button>
      </div>
      <div class="modal-body">
        <div id="orderDetailsBody" class="small text-muted">Cargando…</div>
      </div>
      <div class="modal-footer">
        <button type="button" class="btn btn-secondary" data-bs-dismiss="modal">Cerrar</button>
      </div>
    </div>
  </div>
</div>`;
    document.body.insertAdjacentHTML('beforeend', html);
  }

  function setupOrderDetailsModal() {
    // Si no hay triggers, no inyectes ni listeners
    if (!document.querySelector('[data-order-details]')) return;

    ensureOrderModal();
    const modalEl = document.getElementById('orderDetailsModal');
    const bodyEl  = document.getElementById('orderDetailsBody');

    async function fetchOrderDetails(url) {
      const resp = await fetch(url, { headers: { 'X-Requested-With': 'XMLHttpRequest' } });
      if (!resp.ok) throw new Error('HTTP ' + resp.status);
      return resp.json();
    }

    function renderOrderDetails(data) {
      const p = data.pedido || {};
      const rows = (p.items || []).map(it => `
      <tr>
        <td>${it.producto}</td>
        <td class="text-center">${it.cantidad}</td>
        <td class="text-end">$${it.precio}</td>
        <td class="text-end">$${it.subtotal}</td>
      </tr>
    `).join('');
      return `
      <div class="mb-2">
        <div><strong>Pedido #${p.id}</strong></div>
        <div class="text-muted">Fecha: ${p.fecha || '-'}</div>
        <div class="text-muted">Método: ${p.metodo_pago || '-'} — Estado: ${p.estado || '-'} (${p.estado_pago || '-'})</div>
      </div>
      <div class="table-responsive">
        <table class="table table-sm align-middle">
          <thead class="table-light">
            <tr>
              <th>Producto</th>
              <th class="text-center" style="width:120px;">Cantidad</th>
              <th class="text-end" style="width:120px;">P. Unit</th>
              <th class="text-end" style="width:120px;">Subtotal</th>
            </tr>
          </thead>
          <tbody>${rows || `<tr><td colspan="4" class="text-center text-muted">Sin items</td></tr>`}</tbody>
          <tfoot>
            <tr>
              <th colspan="3" class="text-end">Total</th>
              <th class="text-end">$${p.total || '0.00'}</th>
            </tr>
          </tfoot>
        </table>
      </div>`;
    }

    document.body.addEventListener('click', async (e) => {
      const btn = e.target.closest('[data-order-details]');
      if (!btn) return;

      const url = btn.getAttribute('data-url');
      if (!url) return;

      bodyEl.innerHTML = 'Cargando…';

      try {
        const data = await fetchOrderDetails(url);
        if (!data.ok) throw new Error(data.error || 'Error');
        bodyEl.innerHTML = renderOrderDetails(data);
      } catch (err) {
        console.error(err);
        bodyEl.innerHTML = `<div class="alert alert-danger">No se pudo cargar el detalle del pedido.</div>`;
      }

      const modal = bootstrap.Modal.getOrCreateInstance(modalEl);
      modal.show();
    });
  }

  // ========= INIT GLOBAL =========
  document.addEventListener('DOMContentLoaded', function () {
    // UI / navbar
    try { setupDropdownHover(); } catch(e){}

    // 🛒 Carrito
    try { setupCartActions(); } catch(e){ console.error('setupCartActions', e); }

    // Cosas del home / badge / chat
    try { setupHeroCarousel(); } catch(e){}
    try { initialCartSync(); } catch(e){}
    try { maybeLoadTawk(); } catch(e){}

    // Formularios
    try { setupRegistroValidation(); } catch(e){}

    // Reportes (por si no alcanzó el autoinit del template)
    try { if (typeof setupAdminReports === 'function') setupAdminReports(); } catch(e){}

    // Modal de pedidos (solo si hay triggers en la página)
    try { setupOrderDetailsModal(); } catch(e){}

    // Mensajes del backend como toasts
    try { handleServerMessages(); } catch(e){}
  });
})();
