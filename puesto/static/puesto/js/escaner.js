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
let autorizadoValidado = null;   // {id, nombre_completo, tipo, tipo_codigo} ya confirmado por buscar_autorizado
let maestranzaActiva = null;     // Recuerda al autorizado de Maestranza para encadenar varias llaves

// 1. Mantenemos el foco en el escáner principal
document.addEventListener('click', (e) => {
    if (modal.classList.contains('oculto') && e.target.id !== 'btn-cancelar') {
        inputNfc.focus();
    }
});

// 2. Escuchamos el escaneo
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

// 3. Comunicación con Django usando Fetch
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

            if (data.action === 'retiro_pendiente') {
                modalTitulo.textContent = 'Retiro de Llave';
                inputAutorizado.style.display = 'block';
                inputAutorizado.placeholder = "Ingrese Legajo o DNI y presione Enter...";

                if (maestranzaActiva) {
                    // Encadenamos: ya sabemos quién es, no hace falta volver a tipear ni buscar
                    inputAutorizado.value = maestranzaActiva.identificador;
                    mostrarAutorizadoValidado(maestranzaActiva, maestranzaActiva.identificador);
                }
            } else if (data.action === 'devolucion_completada') {
                modalTitulo.textContent = 'Devolución de Llave';
                inputAutorizado.style.display = 'none'; 
                btnConfirmar.disabled = false; // En devolución no se requiere autorizado
            }

            modal.classList.remove('oculto');
            
            setTimeout(() => {
                if (data.action === 'retiro_pendiente') {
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

// 4. Buscar al autorizado por legajo/DNI y mostrar su nombre antes de confirmar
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

// 5. Cerrar el modal (también termina cualquier cadena de Maestranza)
btnCancelar.addEventListener('click', () => {
    modal.classList.add('oculto');
    inputAutorizado.value = ""; 
    limpiarValidacion();
    maestranzaActiva = null;
    inputNfc.focus(); 
});

// 6. Confirmar el retiro / devolución
btnConfirmar.addEventListener('click', () => {
    // Caso devolución: no requiere autorizado, solo cierra y refresca
    if (inputAutorizado.style.display === 'none') {
        modal.classList.add('oculto');
        maestranzaActiva = null;
        location.reload(); 
        return;
    }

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
                // Mantenemos la cadena activa: mismo autorizado, próxima llave
                maestranzaActiva = {
                    id: autorizadoValidado.id,
                    nombre_completo: autorizadoValidado.nombre_completo,
                    tipo: autorizadoValidado.tipo,
                    tipo_codigo: autorizadoValidado.tipo_codigo,
                    identificador: autorizadoValidado.identificador,
                };
                limpiarValidacion();
                inputAutorizado.value = "";
                alert(data.autorizado_nombre + " - Llave registrada. Puede escanear la siguiente...");
                inputNfc.focus();
            } else {
                maestranzaActiva = null;
                modal.classList.add('oculto');
                location.reload(); 
            }
        } else {
            alert("Error: " + data.mensaje);
        }
    })
    .catch(error => console.error('Error de conexión:', error));
});
