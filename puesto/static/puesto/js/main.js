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

    function leerPestanaGuardada() {
        try {
            return localStorage.getItem('tabActiva');
        } catch (error) {
            console.warn('No se pudo leer la pestaña guardada:', error);
            return null;
        }
    }

    function guardarPestana(tab) {
        try {
            localStorage.setItem('tabActiva', tab);
        } catch (error) {
            console.warn('No se pudo guardar la pestaña activa:', error);
        }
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
                guardarPestana(btn.dataset.tab);
            });
        });
        const savedTab = leerPestanaGuardada();
        if (savedTab) {
            const btn = document.querySelector(`[data-tab="${savedTab}"]`);
            if (btn) btn.click();
        }
    }

    // Role-dependent fields (forms)
// Role-dependent fields (forms)
    function setupRoleLogic() {
        const rolSelect = document.getElementById('id_rol');
        // Buscamos los inputs directamente
        const inputLegajo = document.getElementById('id_legajo');
        const inputTurno = document.getElementById('id_turno');
        const nivelSelect = document.getElementById('id_nivel_jerarquico');
        const departamentoSelect = document.getElementById('id_departamento');
        const divisionSelect = document.getElementById('id_division');
        
        if (!rolSelect) return;
        
        function ajustarCampos() {
            // Buscamos el div "padre" que envuelve al input y su etiqueta
            const cajaLegajo = inputLegajo ? inputLegajo.closest('.campo-form') : null;
            const cajaTurno = inputTurno ? inputTurno.closest('.campo-form') : null;
            const cajaNivel = nivelSelect ? nivelSelect.closest('.campo-form') : null;
            const cajaDepartamento = departamentoSelect ? departamentoSelect.closest('.campo-form') : null;
            const cajaDivision = divisionSelect ? divisionSelect.closest('.campo-form') : null;
            const esAdmin = rolSelect.value === 'ADMIN';

            if (esAdmin) {
                if (cajaLegajo) cajaLegajo.style.display = 'none';
                if (cajaTurno) cajaTurno.style.display = 'none';
                if (cajaNivel) cajaNivel.style.display = 'none';
                if (cajaDepartamento) cajaDepartamento.style.display = 'none';
                if (cajaDivision) cajaDivision.style.display = 'none';
            } else if (rolSelect.value === 'AGENTE_CONTRATADO') {
                if (cajaLegajo) cajaLegajo.style.display = 'none';
                if (cajaTurno) cajaTurno.style.display = 'block';
                if (cajaNivel) cajaNivel.style.display = 'block';
            } else {
                // AGENTE de Planta
                if (cajaLegajo) cajaLegajo.style.display = 'block';
                if (cajaTurno) cajaTurno.style.display = 'block';
                if (cajaNivel) cajaNivel.style.display = 'block';
            }

            const nivel = nivelSelect ? nivelSelect.value : '';
            const requiereTurno = !esAdmin && ['JEFE_DIVISION', 'AGENTE'].includes(nivel);
            if (cajaTurno) {
                cajaTurno.style.display = requiereTurno ? 'block' : 'none';
            }
            if (inputTurno) {
                inputTurno.required = requiereTurno;
                if (!requiereTurno) inputTurno.value = '';
            }
            if (!esAdmin && cajaDepartamento) {
                cajaDepartamento.style.display = nivel === 'JEFE_DEPARTAMENTO' ? 'block' : 'none';
            }
            if (!esAdmin && cajaDivision) {
                cajaDivision.style.display = ['JEFE_DIVISION', 'AGENTE'].includes(nivel) ? 'block' : 'none';
            }
        }
        rolSelect.addEventListener('change', ajustarCampos);
        if (nivelSelect) nivelSelect.addEventListener('change', ajustarCampos);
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
