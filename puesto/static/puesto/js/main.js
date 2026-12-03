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
        const departamentoLabel = document.querySelector('label[for="id_departamento"]');
        
        if (!rolSelect) return;

        const turnosPorDepartamento = inputTurno
            ? JSON.parse(inputTurno.dataset.turnosPorDepartamento || '{}')
            : {};
        const opcionesTurno = inputTurno
            ? Array.from(inputTurno.options).map((opcion) => ({
                value: opcion.value,
                text: opcion.text,
            }))
            : [];

        function actualizarOpcionesTurno() {
            if (!inputTurno || !departamentoSelect) return;

            const opcionesPermitidas = turnosPorDepartamento[departamentoSelect.value] || [];
            const turnoActual = inputTurno.value;
            inputTurno.innerHTML = '';
            inputTurno.add(new Option('---------', ''));
            opcionesTurno
                .filter((opcion) => opcionesPermitidas.includes(opcion.value))
                .forEach((opcion) => inputTurno.add(new Option(opcion.text, opcion.value)));
            inputTurno.value = opcionesPermitidas.includes(turnoActual) ? turnoActual : '';
            inputTurno.disabled = opcionesPermitidas.length === 0;
        }
        
        function ajustarCampos() {
            // Buscamos el div "padre" que envuelve al input y su etiqueta
            const cajaLegajo = inputLegajo ? inputLegajo.closest('.campo-form') : null;
            const cajaTurno = inputTurno ? inputTurno.closest('.campo-form') : null;
            const cajaNivel = nivelSelect ? nivelSelect.closest('.campo-form') : null;
            const cajaDepartamento = departamentoSelect ? departamentoSelect.closest('.campo-form') : null;
            const esAdmin = rolSelect.value === 'ADMIN';

            if (esAdmin) {
                if (cajaLegajo) cajaLegajo.style.display = 'none';
                if (cajaTurno) cajaTurno.style.display = 'none';
                if (cajaNivel) cajaNivel.style.display = 'none';
                if (cajaDepartamento) cajaDepartamento.style.display = 'none';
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
            if (departamentoLabel) {
                departamentoLabel.textContent = nivel === 'JEFE_DEPARTAMENTO'
                    ? 'Departamento a cargo'
                    : 'Departamento al que pertenece';
            }
            const requiereTurno = !esAdmin && ['JEFE_DIVISION', 'AGENTE'].includes(nivel);
            actualizarOpcionesTurno();
            if (cajaTurno) {
                cajaTurno.style.display = requiereTurno ? 'block' : 'none';
            }
            if (inputTurno) {
                inputTurno.required = requiereTurno;
                if (!requiereTurno) inputTurno.value = '';
            }
            if (!esAdmin && cajaDepartamento) {
                cajaDepartamento.style.display = [
                    'JEFE_DEPARTAMENTO',
                    'JEFE_DIVISION',
                    'AGENTE',
                ].includes(nivel) ? 'block' : 'none';
            }
        }
        rolSelect.addEventListener('change', ajustarCampos);
        if (nivelSelect) nivelSelect.addEventListener('change', ajustarCampos);
        if (departamentoSelect) departamentoSelect.addEventListener('change', ajustarCampos);
        ajustarCampos();
    }

    function setupOfficeSearch() {
        const searchInput = document.getElementById('buscar-oficina');
        const officeSelect = document.getElementById('id_oficina');
        const searchContainer = searchInput ? searchInput.closest('.buscador-oficina') : null;
        const resultsList = document.getElementById('resultados-busqueda-oficina');
        const selectedOffice = document.getElementById('oficina-seleccionada');
        const clearButton = document.getElementById('limpiar-oficina');
        const resultMessage = document.getElementById('resultado-busqueda-oficina');
        if (
            !searchInput || !officeSelect || !searchContainer || !resultsList
            || !selectedOffice || !clearButton || !resultMessage
        ) return;

        const options = Array.from(officeSelect.options)
            .filter(option => option.value)
            .map(option => ({
                value: option.value,
                label: option.textContent.trim(),
            }));
        const normalize = value => value
            .normalize('NFD')
            .replace(/[\u0300-\u036f]/g, '')
            .toLocaleLowerCase('es');
        let activeIndex = -1;

        function closeResults() {
            resultsList.hidden = true;
            activeIndex = -1;
            searchInput.setAttribute('aria-expanded', 'false');
            searchInput.removeAttribute('aria-activedescendant');
        }

        function updateSelection() {
            const selected = options.find(option => option.value === officeSelect.value);
            selectedOffice.textContent = selected
                ? `Oficina asignada: ${selected.label}`
                : 'Sin oficina asignada.';
            clearButton.hidden = !selected;
        }

        function selectOffice(option) {
            officeSelect.value = option.value;
            officeSelect.dispatchEvent(new Event('change', { bubbles: true }));
            searchInput.value = '';
            updateSelection();
            resultMessage.textContent = `Oficina seleccionada: ${option.label}.`;
            closeResults();
            searchInput.focus();
        }

        function showResults() {
            const query = normalize(searchInput.value.trim());
            const matches = options.filter(option =>
                normalize(option.label).includes(query)
            );
            const visibleMatches = matches.slice(0, 30);
            resultsList.replaceChildren();
            activeIndex = -1;
            searchInput.removeAttribute('aria-activedescendant');

            visibleMatches.forEach((option, index) => {
                const result = document.createElement('button');
                result.type = 'button';
                result.id = `resultado-oficina-${index}`;
                result.className = 'opcion-oficina';
                result.setAttribute('role', 'option');
                result.setAttribute(
                    'aria-selected',
                    String(option.value === officeSelect.value)
                );
                result.tabIndex = -1;
                result.textContent = option.label;
                result.addEventListener('pointerdown', event => {
                    event.preventDefault();
                });
                result.addEventListener('click', () => selectOffice(option));
                resultsList.appendChild(result);
            });

            if (!visibleMatches.length) {
                closeResults();
                resultMessage.textContent = 'No se encontraron oficinas.';
                return;
            }

            resultsList.hidden = false;
            searchInput.setAttribute('aria-expanded', 'true');
            resultMessage.textContent = matches.length > visibleMatches.length
                ? `Mostrando ${visibleMatches.length} de ${matches.length} oficinas; escribí para acotar la búsqueda.`
                : `${matches.length} oficina${matches.length === 1 ? '' : 's'} encontrada${matches.length === 1 ? '' : 's'}.`;
        }

        function activateResult(index) {
            const results = resultsList.querySelectorAll('[role="option"]');
            if (!results.length) return;
            activeIndex = Math.max(0, Math.min(index, results.length - 1));
            results.forEach((result, resultIndex) => {
                result.classList.toggle('is-activa', resultIndex === activeIndex);
            });
            searchInput.setAttribute(
                'aria-activedescendant',
                results[activeIndex].id
            );
        }

        officeSelect.closest('.selector-oficina-original').hidden = true;
        updateSelection();

        searchInput.addEventListener('input', showResults);
        searchInput.addEventListener('keydown', event => {
            const resultCount = resultsList.querySelectorAll('[role="option"]').length;
            if (event.key === 'ArrowDown' && resultCount) {
                event.preventDefault();
                activateResult(activeIndex + 1);
            } else if (event.key === 'ArrowUp' && resultCount) {
                event.preventDefault();
                activateResult(activeIndex < 0 ? resultCount - 1 : activeIndex - 1);
            } else if (event.key === 'Enter' && activeIndex >= 0) {
                event.preventDefault();
                resultsList.querySelectorAll('[role="option"]')[activeIndex].click();
            } else if (event.key === 'Escape') {
                closeResults();
                searchInput.value = '';
            }
        });
        clearButton.addEventListener('click', () => {
            officeSelect.value = '';
            officeSelect.dispatchEvent(new Event('change', { bubbles: true }));
            searchInput.value = '';
            updateSelection();
            closeResults();
            resultMessage.textContent = 'La oficina quedó sin asignar.';
            searchInput.focus();
        });
        searchContainer.closest('form').addEventListener('submit', event => {
            if (searchInput.value.trim()) {
                event.preventDefault();
                resultMessage.textContent = 'Elegí una oficina de los resultados o borrá la búsqueda antes de guardar.';
                searchInput.focus();
            }
        });
        document.addEventListener('pointerdown', event => {
            if (!searchContainer.contains(event.target)) closeResults();
        });
    }

    function setupReportActionPanels() {
        document.querySelectorAll('.acciones-reporte-llave').forEach(group => {
            const panels = group.querySelectorAll('.panel-accion-reporte');
            panels.forEach(panel => {
                panel.addEventListener('toggle', () => {
                    if (!panel.open) return;
                    panels.forEach(otherPanel => {
                        if (otherPanel !== panel) otherPanel.open = false;
                    });
                });
            });
        });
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
        setupOfficeSearch();
        setupReportActionPanels();
        processOpenModalMarkers();
    });

})();
