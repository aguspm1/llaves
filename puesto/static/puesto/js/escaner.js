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

let llaveActiva = "";
let autorizadoValidado = null;   
let maestranzaActiva = null;     

document.addEventListener('click', (e) => {
    if (modal.classList.contains('oculto') && e.target.id !== 'btn-cancelar') {
        inputNfc.focus();
    }
});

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

function procesarEscaneoNFC(codigo) {
    fetch('/api/procesar-nfc/', {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
        },
        body: JSON.stringify({ codigo_nfc: codigo })
    })
    .then(response => response.json())
    .then(data => {
        if (data.status === 'success') {
            modalSubtitulo.textContent = data.sector;
            limpiarValidacion();

            // Configuramos los textos según la acción
            if (data.action === 'retiro_pendiente') {
                modalTitulo.textContent = 'Retiro de Llave';
                modalMensaje.textContent = 'Ingrese el Legajo o DNI del autorizado y presione Enter.';
            } else if (data.action === 'devolucion_pendiente') {
                modalTitulo.textContent = 'Devolución de Llave';
                modalMensaje.textContent = 'A cargo de: ' + data.autorizado_previo + '. Ingrese el legajo para confirmar la devolución.';
            }

            // Exigimos el legajo en ambos casos
            inputAutorizado.style.display = 'block';
            inputAutorizado.placeholder = "Ingrese Legajo o DNI y presione Enter...";

            // Si es maestranza y ya sabemos quién es, autocompletamos
            if (maestranzaActiva) {
                inputAutorizado.value = maestranzaActiva.identificador;
                mostrarAutorizadoValidado(maestranzaActiva, maestranzaActiva.identificador);
            }

            modal.classList.remove('oculto');
            
            setTimeout(() => {
                if (btnConfirmar.disabled) {
                    inputAutorizado.focus();
                } else {
                    btnConfirmar.focus();
                }
            }, 100);

        } else {
            alert("Error: " + data.mensaje);
        }
    })
    .catch(error => console.error('Error de conexión:', error));
}

inputAutorizado.addEventListener('keydown', function(e) {
    if (e.key === 'Enter') {
        e.preventDefault();
        const identificador = this.value.trim();
        if (identificador === "") return;
        buscarAutorizado(identificador);
    }
});

function buscarAutorizado(identificador) {
    ocultarError();
    fetch('/api/buscar-autorizado/?identificador=' + encodeURIComponent(identificador))
        .then(response => response.json())
        .then(data => {
            if (data.status === 'success') {
                mostrarAutorizadoValidado(data, identificador);
            } else {
                limpiarValidacion();
                mostrarError(data.mensaje);
            }
        })
        .catch(error => console.error('Error de conexión:', error));
}

function mostrarAutorizadoValidado(data, identificador) {
    autorizadoValidado = {
        id: data.id,
        nombre_completo: data.nombre_completo,
        tipo: data.tipo,
        tipo_codigo: data.tipo_codigo,
        identificador: identificador,
    };
    nombreAutorizado.textContent = data.nombre_completo;
    tipoAutorizado.textContent = data.tipo;
    datosAutorizado.classList.remove('oculto');
    btnConfirmar.disabled = false;
    btnConfirmar.focus();
}

function limpiarValidacion() {
    autorizadoValidado = null;
    datosAutorizado.classList.add('oculto');
    nombreAutorizado.textContent = "";
    tipoAutorizado.textContent = "";
    btnConfirmar.disabled = true;
    ocultarError();
}

function mostrarError(mensaje) {
    modalError.textContent = mensaje;
    modalError.classList.remove('oculto');
}

function ocultarError() {
    modalError.classList.add('oculto');
}

btnCancelar.addEventListener('click', () => {
    modal.classList.add('oculto');
    inputAutorizado.value = ""; 
    limpiarValidacion();
    maestranzaActiva = null;
    inputNfc.focus(); 
});

btnConfirmar.addEventListener('click', () => {
    // Ambos casos (retiro o devolución) requieren validación ahora
    if (!autorizadoValidado) {
        alert("Primero ingrese el legajo o DNI y presione Enter para buscar al autorizado.");
        inputAutorizado.focus();
        return;
    }

    fetch('/api/confirmar-retiro/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
            codigo_nfc: llaveActiva,
            autorizado_id: autorizadoValidado.id
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.status === 'success') {
            if (data.es_maestranza) {
                // Mantenemos la cadena activa para maestranza
                maestranzaActiva = {
                    id: autorizadoValidado.id,
                    nombre_completo: autorizadoValidado.nombre_completo,
                    tipo: autorizadoValidado.tipo,
                    tipo_codigo: autorizadoValidado.tipo_codigo,
                    identificador: autorizadoValidado.identificador,
                };
                limpiarValidacion();
                inputAutorizado.value = "";
                alert(data.mensaje + ". Puede escanear la siguiente llave...");
                inputNfc.focus();
            } else {
                maestranzaActiva = null;
                modal.classList.add('oculto');
                location.reload(); 
            }
        } else {
            alert(data.mensaje); // Mostrará si alguien intenta devolver la llave de otro
            inputAutorizado.value = "";
            limpiarValidacion();
            inputAutorizado.focus();
        }
    })
    .catch(error => console.error('Error de conexión:', error));
});