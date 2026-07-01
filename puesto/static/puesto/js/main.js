// Main common JS for modals, tabs, CSRF helpers and small utilities
(function(){
    'use strict';

    // CSRF cookie helper (Django)
    function getCookie(name) {
        if (!document.cookie) return null;
        const cookies = document.cookie.split(';').map(c=>c.trim());
        for (const c of cookies) {
            if (c.startsWith(name + '=')) return decodeURIComponent(c.split('=')[1]);
        }
        return null;
    }

    // Modal helpers
    function abrirModal(id) {
        const el = document.getElementById(id);
        if (!el) return;
        el.classList.remove('oculto');
    }
    function cerrarModal(id) {
        const el = document.getElementById(id);
        if (!el) return;
        el.classList.add('oculto');
    }

    // Close modals by clicking overlay
    function setupModalOverlays() {
        document.querySelectorAll('.modal-overlay').forEach(overlay => {
            overlay.addEventListener('click', (e) => {
                if (e.target === overlay) overlay.classList.add('oculto');
            });
        });
        // wire up close buttons as well
        document.querySelectorAll('.btn-cerrar-modal').forEach(btn => {
            btn.addEventListener('click', (e) => {
                const modal = btn.closest('.modal-overlay');
                if (modal) modal.classList.add('oculto');
            });
        });
    }

    // Tabs logic (configuración)
    function setupTabs() {
        const tabBtns = document.querySelectorAll('.tab-btn');
        const tabPanels = document.querySelectorAll('.tab-panel');
        if (!tabBtns.length) return;
        tabBtns.forEach(btn => {
            btn.addEventListener('click', () => {
                tabBtns.forEach(b => b.classList.remove('activo'));
                tabPanels.forEach(p => p.classList.remove('activo'));
                btn.classList.add('activo');
                const panel = document.getElementById(btn.dataset.tab);
                if (panel) panel.classList.add('activo');
                localStorage.setItem('tabActiva', btn.dataset.tab);
            });
        });
        const savedTab = localStorage.getItem('tabActiva');
        if (savedTab) {
            const btn = document.querySelector(`[data-tab="${savedTab}"]`);
            if (btn) btn.click();
        }
    }

    // Role-dependent fields (forms)
    function setupRoleLogic() {
        const rolSelect = document.getElementById('id_rol');
        const cajaLegajo = document.getElementById('caja-legajo');
        const cajaTurno = document.getElementById('caja-turno');
        if (!rolSelect) return;
        function ajustarCampos() {
            if (rolSelect && cajaLegajo && cajaTurno) {
                if (rolSelect.value === 'ADMIN') {
                    cajaLegajo.style.display = 'none';
                    cajaTurno.style.display = 'none';
                } else {
                    cajaLegajo.style.display = 'block';
                    cajaTurno.style.display = 'block';
                }
            }
        }
        rolSelect.addEventListener('change', ajustarCampos);
        ajustarCampos();
    }

    // Process queued open-modal markers present as elements with id open-modal-marker
    function processOpenModalMarkers() {
        document.querySelectorAll('#open-modal-marker').forEach(marker => {
            const modalId = marker.dataset.openModal;
            const tab = marker.dataset.tab;
            if (tab) {
                const btn = document.querySelector(`[data-tab="${tab}"]`);
                if (btn) btn.click();
            }
            if (modalId) abrirModal(modalId);
            marker.remove();
        });
    }

    // Expose helpers globally for inline onclick attributes that remain
    window.abrirModal = abrirModal;
    window.cerrarModal = cerrarModal;
    window.getCookie = getCookie;

    // Initialize on DOMContentLoaded
    document.addEventListener('DOMContentLoaded', () => {
        setupModalOverlays();
        setupTabs();
        setupRoleLogic();
        processOpenModalMarkers();
    });

})();
