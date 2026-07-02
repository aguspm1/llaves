(function(){
    'use strict';

    // Grab elements only when present
    const inputNfc = document.getElementById('input-nfc');
    const modal = document.getElementById('modal-nfc');
    const modalTitulo = document.getElementById('modal-titulo');
    const modalSubtitulo = document.getElementById('modal-subtitulo');
    const inputAutorizado = document.getElementById('input-autorizado');
    const modalError = document.getElementById('modal-error');
    const datosAutorizado = document.getElementById('datos-autorizado');
    const nombreAutorizado = document.getElementById('nombre-autorizado');
    const tipoAutorizado = document.getElementById('tipo-autorizado');
    const btnCancelar = document.getElementById('btn-cancelar');
    const btnConfirmar = document.getElementById('btn-confirmar');
    const modalMensaje = document.getElementById('modal-mensaje');
    const switchMultiples = document.getElementById('modo-multiples');

    let llaveActiva = "";
    let autorizadoValidado = null;
    let maestranzaActiva = null;
    let modoMaestranza = false;
    let modoMultiples = false;

    // Helper to get CSRF token (uses main.js getCookie if available)
    function getCsrf() {
        if (window.getCookie) return window.getCookie('csrftoken');
        // fallback
        const m = document.cookie.match(/(^|; )csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[2]) : null;
    }

    if (switchMultiples) {
        switchMultiples.addEventListener('change', function() {
            modoMultiples = this.checked;
            if (modoMultiples && modal && !modal.classList.contains('oculto')) {
                if (modalMensaje) {
                    modalMensaje.textContent = 'Modo múltiples llaves activado. Escanee las llaves que necesite.';
                }
            }
        });
    }

    // Focus inputNfc when clicking outside modal
    document.addEventListener('click', (e) => {
        try {
            if (modal && modal.classList.contains('oculto') && e.target.id !== 'btn-cancelar' && inputNfc) {
                inputNfc.focus();
            }
        } catch (err) {
            console.warn('escaner.js click handler error', err);
        }
    });

    if (inputNfc) {
        inputNfc.addEventListener('keydown', function(e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                const codigo = this.value.trim();
                if (codigo === "") return;

                procesarEscaneoNFC(codigo);
                this.value = "";
                llaveActiva = codigo;
            }
        });
    }

function procesarEscaneoNFC(codigo) {
    fetch('/api/procesar-nfc/', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'X-CSRFToken': getCsrf() || ''
        },
        body: JSON.stringify({ codigo_nfc: codigo })
    })
    .then(response => response.json())
    .then(data => {
        if (data.status === 'success') {
            if (modalSubtitulo) modalSubtitulo.textContent = data.sector || '';
            limpiarValidacion();

            // Configuramos los textos según la acción
            if (data.action === 'retiro_pendiente') {
                if (modalTitulo) modalTitulo.textContent = 'Retiro de Llave';
                if (modalMensaje) modalMensaje.textContent = 'Ingrese el Legajo o DNI del autorizado y presione Enter.';
            } else if (data.action === 'devolucion_pendiente') {
                if (modalTitulo) modalTitulo.textContent = 'Devolución de Llave';
                if (modalMensaje) modalMensaje.textContent = 'A cargo de: ' + (data.autorizado_previo || '') + '. Ingrese el legajo para confirmar la devolución.';
            }

            // Exigimos el legajo en ambos casos
            if (inputAutorizado) {
                inputAutorizado.style.display = 'block';
                inputAutorizado.placeholder = "Ingrese Legajo o DNI y presione Enter...";
            }

            // Si ya está activa la sesión de maestranza, se reutiliza el autorizado
            if (maestranzaActiva && inputAutorizado) {
                inputAutorizado.value = maestranzaActiva.identificador;
                mostrarAutorizadoValidado(maestranzaActiva, maestranzaActiva.identificador);
                modoMaestranza = true;
            }

            if (modal) modal.classList.remove('oculto');

            setTimeout(() => {
                if (btnConfirmar && btnConfirmar.disabled && inputAutorizado) {
                    inputAutorizado.focus();
                } else if (btnConfirmar) {
                    btnConfirmar.focus();
                }
            }, 100);

        } else {
            alert("Error: " + (data.mensaje || 'Respuesta inválida'));
        }
    })
    .catch(error => console.error('Error de conexión:', error));
}

    if (inputAutorizado) {
        inputAutorizado.addEventListener('keydown', function(e) {
            if (e.key === 'Enter') {
                e.preventDefault();
                const identificador = this.value.trim();
                if (identificador === "") return;
                buscarAutorizado(identificador);
            }
        });
    }

function buscarAutorizado(identificador) {
    ocultarError();
    fetch('/api/buscar-autorizado/?identificador=' + encodeURIComponent(identificador))
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                mostrarAutorizadoValidado(data, identificador);
            } else {
                limpiarValidacion();
                mostrarError(data.mensaje || 'No encontrado');
            }
        })
        .catch(error => {
            console.error('Error de conexión:', error);
            mostrarError('Error de conexión');
        });
}

function mostrarAutorizadoValidado(data, identificador) {
    autorizadoValidado = {
        id: data.id,
        nombre_completo: data.nombre_completo,
        tipo: data.tipo,
        tipo_codigo: data.tipo_codigo,
        identificador: identificador,
    };
    if (nombreAutorizado) nombreAutorizado.textContent = data.nombre_completo || '';
    if (tipoAutorizado) tipoAutorizado.textContent = data.tipo || '';
    if (datosAutorizado) datosAutorizado.classList.remove('oculto');
    if (btnConfirmar) {
        btnConfirmar.disabled = false;
        btnConfirmar.focus();
    }
}

function limpiarValidacion() {
    autorizadoValidado = null;
    if (datosAutorizado) datosAutorizado.classList.add('oculto');
    if (nombreAutorizado) nombreAutorizado.textContent = "";
    if (tipoAutorizado) tipoAutorizado.textContent = "";
    if (btnConfirmar) btnConfirmar.disabled = true;
    ocultarError();
}

function mostrarError(mensaje) {
    if (modalError) {
        modalError.textContent = mensaje;
        modalError.classList.remove('oculto');
    } else {
        alert(mensaje);
    }
}

function ocultarError() {
    if (modalError) modalError.classList.add('oculto');
}

    if (btnCancelar) {
        btnCancelar.addEventListener('click', () => {
            if (modal) modal.classList.add('oculto');
            if (inputAutorizado) inputAutorizado.value = "";
            limpiarValidacion();
            maestranzaActiva = null;
            modoMaestranza = false;
            if (switchMultiples) switchMultiples.checked = false;
            modoMultiples = false;
            if (inputNfc) inputNfc.focus();
        });
    }

    if (btnConfirmar) {
        btnConfirmar.addEventListener('click', () => {
            // Ambos casos (retiro o devolución) requieren validación ahora
            if (!autorizadoValidado) {
                alert("Primero ingrese el legajo o DNI y presione Enter para buscar al autorizado.");
                if (inputAutorizado) inputAutorizado.focus();
                return;
            }

            fetch('/api/confirmar-retiro/', {
                method: 'POST',
                headers: { 'Content-Type': 'application/json', 'X-CSRFToken': getCsrf() || '' },
                body: JSON.stringify({ 
                    codigo_nfc: llaveActiva,
                    autorizado_id: autorizadoValidado.id
                })
            })
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success') {
                    if (data.es_maestranza || modoMaestranza) {
                        maestranzaActiva = {
                            id: autorizadoValidado.id,
                            nombre_completo: autorizadoValidado.nombre_completo,
                            tipo: autorizadoValidado.tipo,
                            tipo_codigo: autorizadoValidado.tipo_codigo,
                            identificador: autorizadoValidado.identificador,
                        };
                        modoMaestranza = true;
                        limpiarValidacion();
                        if (inputAutorizado) inputAutorizado.value = "";
                        if (modoMultiples && modalMensaje) {
                            modalMensaje.textContent = 'Modo múltiples llaves activado. Escanee la siguiente llave.';
                        }
                        alert((data.mensaje || 'OK') + ". Puede escanear la siguiente llave...");
                        if (inputNfc) inputNfc.focus();
                    } else {
                        maestranzaActiva = null;
                        if (modal) modal.classList.add('oculto');
                        location.reload(); 
                    }
                } else {
                    alert(data.mensaje || 'Operación no permitida');
                    if (inputAutorizado) inputAutorizado.value = "";
                    limpiarValidacion();
                    if (inputAutorizado) inputAutorizado.focus();
                }
            })
            .catch(error => {
                console.error('Error de conexión:', error);
                alert('Error de conexión');
            });
        });
    }

})();