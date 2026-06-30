const inputNfc = document.getElementById('input-nfc');
const modal = document.getElementById('modal-nfc');
const modalTitulo = document.getElementById('modal-titulo');
const modalSubtitulo = document.getElementById('modal-subtitulo');
const inputAutorizado = document.getElementById('input-autorizado');
const btnCancelar = document.getElementById('btn-cancelar');
const btnConfirmar = document.getElementById('btn-confirmar');
let llaveActiva = "";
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
            
            if (data.action === 'retiro_pendiente') {
                modalTitulo.textContent = 'Retiro de Llave';
                inputAutorizado.style.display = 'block';
                inputAutorizado.placeholder = "Ingrese Legajo o DNI...";
            } else if (data.action === 'devolucion_completada') {
                modalTitulo.textContent = 'Devolución de Llave';
                inputAutorizado.style.display = 'none'; 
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

// 4. Cerrar el modal
btnCancelar.addEventListener('click', () => {
    modal.classList.add('oculto');
    inputAutorizado.value = ""; 
    inputNfc.focus(); 
});

// 5. Confirmar el retiro y mandarlo a Django
btnConfirmar.addEventListener('click', () => {
    const identificador = inputAutorizado.value.trim();
    
    if (inputAutorizado.style.display !== 'none' && identificador === "") {
        alert("Por favor, ingrese un legajo o DNI.");
        inputAutorizado.focus();
        return;
    }

    if (inputAutorizado.style.display === 'none') {
        location.reload(); 
        return;
    }

    // Ejecutamos el retiro
    fetch('/api/confirmar-retiro/', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ 
            codigo_nfc: llaveActiva,
            identificador: identificador
        })
    })
    .then(response => response.json())
    .then(data => {
        if (data.status === 'success') {
            // --- AQUÍ ESTÁ LA LÓGICA DE MAESTRANZA ---
            if (data.es_maestranza) {
                // Mantenemos el modal abierto
                inputAutorizado.value = ""; // Limpiamos el legajo para la próxima
                alert("Llave registrada. Puede escanear la siguiente...");
                inputNfc.focus(); // Volvemos a esperar el escaneo de la siguiente llave
            } else {
                // Comportamiento normal para otros roles
                modal.classList.add('oculto');
                location.reload(); 
            }
        } else {
            alert("Error: " + data.mensaje);
        }
    })
    .catch(error => console.error('Error de conexión:', error));
});