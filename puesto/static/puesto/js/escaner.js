(function(){
    'use strict';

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

    let llaveActiva = "";
    let autorizadoValidado = null;
    let maestranzaActiva = null;
    let modoMaestranza = false;

    function getCsrf() {
        if (window.getCookie) return window.getCookie('csrftoken');
        const m = document.cookie.match(/(^|; )csrftoken=([^;]+)/);
        return m ? decodeURIComponent(m[2]) : null;
    }

    // --- NUEVO: Interfaz flotante para Múltiples Llaves ---
    function crearUiMaestranza() {
        if (!document.getElementById('banner-maestranza')) {
            const banner = document.createElement('div');
            banner.id = 'banner-maestranza';
            banner.style.cssText = 'position: fixed; bottom: 32px; right: 32px; background: #10b981; color: white; padding: 16px 24px; border-radius: 12px; z-index: 9999; box-shadow: 0 10px 15px -3px rgba(0,0,0,0.1); display: none; align-items: center; gap: 20px; font-size: 15px; border: 2px solid #059669;';
            
            const texto = document.createElement('div');
            texto.id = 'banner-texto-maestranza';
            
            const btnFin = document.createElement('button');
            btnFin.textContent = 'Terminar y Actualizar';
            btnFin.style.cssText = 'background: white; color: #10b981; border: none; padding: 8px 16px; border-radius: 6px; font-weight: bold; cursor: pointer; transition: 0.2s;';
            btnFin.onmouseover = () => btnFin.style.background = '#f1f5f9';
            btnFin.onmouseout = () => btnFin.style.background = 'white';
            btnFin.onclick = () => location.reload(); // Recarga la página al terminar

            banner.appendChild(texto);
            banner.appendChild(btnFin);
            document.body.appendChild(banner);
        }
    }

    crearUiMaestranza();

    function mostrarBannerMaestranza(nombre) {
        const banner = document.getElementById('banner-maestranza');
        const texto = document.getElementById('banner-texto-maestranza');
        if (banner && texto) {
            texto.textContent = '';
            const titulo = document.createElement('strong');
            titulo.textContent = `Modo Maestranza: ${nombre}`;
            texto.appendChild(titulo);
            texto.appendChild(document.createElement('br'));
            texto.appendChild(document.createTextNode('Continúe escaneando llaves...'));
            banner.style.display = 'flex';
        }
    }
    // --------------------------------------------------------

    document.addEventListener('click', (e) => {
        if (modal && modal.classList.contains('oculto') && e.target.id !== 'btn-cancelar' && inputNfc) {
            setTimeout(() => {
                if (!document.querySelector('.modal-overlay:not(.oculto)')) {
                    inputNfc.focus();
                }
            });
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

                if (data.action === 'retiro_pendiente') {
                    if (modalTitulo) modalTitulo.textContent = 'Retiro de Llave';
                } else if (data.action === 'devolucion_pendiente') {
                    if (modalTitulo) modalTitulo.textContent = 'Devolución de Llave';
                }

                if (inputAutorizado) {
                    inputAutorizado.style.display = 'block';
                    inputAutorizado.placeholder = "Ingrese Legajo o DNI y presione Enter...";
                }

                if (modal) modal.classList.remove('oculto');

                // AUTO-CLICK PARA MAESTRANZA
                if (maestranzaActiva && inputAutorizado) {
                    inputAutorizado.value = maestranzaActiva.identificador;
                    mostrarAutorizadoValidado(maestranzaActiva, maestranzaActiva.identificador);
                    modoMaestranza = true;
                    
                    setTimeout(() => { 
                        if(btnConfirmar && !btnConfirmar.disabled) {
                            btnConfirmar.click(); 
                        }
                    }, 150);
                }

                setTimeout(() => {
                    if (btnConfirmar && btnConfirmar.disabled && inputAutorizado && !maestranzaActiva) {
                        inputAutorizado.focus();
                    } else if (btnConfirmar && !maestranzaActiva) {
                        btnConfirmar.focus();
                    }
                }, 100);

            } else {
                alert("Error: " + (data.mensaje || 'Respuesta inválida'));
                if(inputNfc) inputNfc.focus();
            }
        })
        .catch(error => {
            console.error('Error de conexión:', error);
            if (inputNfc) {
                inputNfc.value = codigo;
                inputNfc.focus();
            }
            alert('No se pudo procesar el escaneo. Revise la conexión e intente nuevamente.');
        });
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
        // NUEVO: Ahora mandamos el legajo Y TAMBIÉN la llave que está activa en ese momento
        const url = '/api/buscar-autorizado/?identificador=' + encodeURIComponent(identificador) + '&llave=' + encodeURIComponent(llaveActiva);
        
        fetch(url)
            .then(response => response.json())
            .then(data => {
                if (data.status === 'success') {
                    mostrarAutorizadoValidado(data, identificador);
                } else {
                    limpiarValidacion();
                    // Si es de otra oficina, muestra el error rojo directo en el modal
                    mostrarError(data.mensaje || 'No encontrado');
                }
            })
            .catch(error => {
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
            const banner = document.getElementById('banner-maestranza');
            if(banner) banner.style.display = 'none';
            if (inputNfc) inputNfc.focus();
        });
    }

    if (btnConfirmar) {
        btnConfirmar.addEventListener('click', () => {
            if (!autorizadoValidado) {
                alert("Primero ingrese el legajo o DNI y presione Enter.");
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
                        // MODO MAESTRANZA: Guardar datos, ocultar modal y mostrar banner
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
                        
                        // Cerramos el modal de inmediato para dejar libre el teclado
                        if (modal) modal.classList.add('oculto'); 
                        
                        // Mostramos el cartel flotante verde
                        mostrarBannerMaestranza(maestranzaActiva.nombre_completo);
                        
                        // Devolvemos el foco al escáner para que siga leyendo
                        if (inputNfc) {
                            inputNfc.value = "";
                            inputNfc.focus();
                        }
                    } else {
                        // MODO NORMAL: Refrescar la pantalla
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
                alert('Error de conexión');
            });
        });
    }

})();