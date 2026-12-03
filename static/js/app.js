// =====================================================
// BayBay - Application JavaScript
// =====================================================

// Intercepteur global fetch & formulaires pour injecter le jeton CSRF sur toutes les requêtes POST/PUT/DELETE
(function() {
    const originalFetch = window.fetch;
    window.fetch = function(url, options = {}) {
        const method = (options.method || 'GET').toUpperCase();
        if (['POST', 'PUT', 'DELETE', 'PATCH'].includes(method)) {
            options.headers = options.headers || {};
            const csrfMeta = document.querySelector('meta[name="csrf-token"]');
            const token = csrfMeta ? csrfMeta.getAttribute('content') : '';
            if (token) {
                if (options.headers instanceof Headers) {
                    if (!options.headers.has('X-CSRFToken')) options.headers.set('X-CSRFToken', token);
                } else if (Array.isArray(options.headers)) {
                    options.headers.push(['X-CSRFToken', token]);
                } else {
                    options.headers['X-CSRFToken'] = token;
                }
            }
        }
        return originalFetch(url, options);
    };

    // Injection automatique dans tout formulaire POST HTML standard
    document.addEventListener('submit', function(e) {
        const form = e.target;
        if (form && form.tagName === 'FORM' && (form.method || '').toUpperCase() === 'POST') {
            if (!form.querySelector('input[name="csrf_token"]')) {
                const csrfMeta = document.querySelector('meta[name="csrf-token"]');
                const token = csrfMeta ? csrfMeta.getAttribute('content') : '';
                if (token) {
                    const hidden = document.createElement('input');
                    hidden.type = 'hidden';
                    hidden.name = 'csrf_token';
                    hidden.value = token;
                    form.appendChild(hidden);
                }
            }
        }
    }, true);
})();

// Modal teleportation registry: original parent per modal id
const _modalParents = {};

// Modal functions with silky pure-fade open & close
const MODAL_FADE_MS = 220;

function _finishHideModal(modal) {
    if (!modal) return;
    if (modal._closeTimer) {
        clearTimeout(modal._closeTimer);
        modal._closeTimer = null;
    }
    modal.classList.remove('modal-visible', 'modal-animating', 'active-modal', 'flex');
    modal.classList.add('hidden');
    modal.style.cssText = 'display: none !important; visibility: hidden !important; pointer-events: none !important;';
}

function openModal(modalId) {
    const modal = typeof modalId === 'string' ? document.getElementById(modalId) : modalId;
    if (!modal) return;

    // Cancel any pending fade-out on this modal
    if (modal._closeTimer) {
        clearTimeout(modal._closeTimer);
        modal._closeTimer = null;
    }

    // Immediately clear any other open modals so stacked switches feel crisp
    document.querySelectorAll('.active-modal, .modal-animating').forEach(other => {
        if (other !== modal) _finishHideModal(other);
    });

    // Clear legacy inline display:none so CSS transition classes drive opacity smoothly
    modal.style.cssText = '';

    // Center the inner card cleanly (do NOT override max-width or CSS fade transform)
    const inner = modal.firstElementChild;
    if (inner) {
        inner.style.margin = 'auto';
        inner.style.maxHeight = '85vh';
        inner.style.overflowY = 'auto';
        inner.style.position = 'relative';
        inner.style.zIndex = '100000';
        inner.style.flexShrink = '0';
    }

    modal.classList.remove('hidden', 'modal-visible');
    modal.classList.add('active-modal', 'modal-animating');
    document.body.style.overflow = 'hidden';

    // Let browser paint initial opacity: 0 on frame 1, then smoothly fade to 1 on frame 2 (with 40ms safety fallback)
    void modal.offsetWidth;
    let shown = false;
    const reveal = () => {
        if (shown) return;
        shown = true;
        if (modal.classList.contains('modal-animating')) {
            modal.classList.add('modal-visible');
        }
    };
    requestAnimationFrame(reveal);
    setTimeout(reveal, 40);

    // Close when clicking backdrop
    modal.onclick = function(e) {
        if (e.target === modal) closeModal(modal.id || modalId);
    };
}

function closeModal(modalId, immediate = false) {
    let modal = null;
    if (typeof modalId === 'string') {
        modal = document.getElementById(modalId);
    } else if (modalId && modalId.nodeType === 1) { // DOM Element
        modal = modalId.closest('[id$="Modal"], [id$="modal"], .active-modal, .modal-animating');
    } else if (modalId && modalId.target) { // Event object
        if (modalId.preventDefault) modalId.preventDefault();
        modal = modalId.target.closest('[id$="Modal"], [id$="modal"], .active-modal, .modal-animating');
    }

    const targets = new Set();
    if (modal) targets.add(modal);
    document.querySelectorAll('.active-modal, .modal-animating').forEach(m => targets.add(m));

    targets.forEach(m => {
        if (immediate) {
            _finishHideModal(m);
            return;
        }
        if (m._closeTimer) clearTimeout(m._closeTimer);
        m.classList.remove('modal-visible');
        m._closeTimer = setTimeout(() => {
            _finishHideModal(m);
        }, MODAL_FADE_MS);
    });

    // Restore body scroll immediately so the page feels responsive right away
    document.body.style.overflow = '';
}

function closeAllModals(immediate = false) {
    const modals = document.querySelectorAll('.active-modal, .modal-animating, [id$="Modal"], [id$="modal"]');
    modals.forEach(modal => {
        const isShown = modal.classList.contains('modal-visible') || modal.classList.contains('active-modal');
        if (immediate || !isShown) {
            _finishHideModal(modal);
        } else {
            if (modal._closeTimer) clearTimeout(modal._closeTimer);
            modal.classList.remove('modal-visible');
            modal._closeTimer = setTimeout(() => {
                _finishHideModal(modal);
            }, MODAL_FADE_MS);
        }
    });
    document.body.style.overflow = '';
}

function closeEmailPreviewModal() {
    closeModal('emailPreviewModal');
}

function openEmailPreviewModal(title, subject, bodyHtml) {
    const modalTitle = document.getElementById('emailPreviewTitle');
    const modalSubject = document.getElementById('emailPreviewSubject');
    const previewFrame = document.getElementById('emailPreviewFrame');

    if (modalTitle) modalTitle.textContent = title || 'Aperçu du mail';
    if (modalSubject) modalSubject.textContent = subject || '';
    if (previewFrame) previewFrame.srcdoc = bodyHtml || '<html><body style="font-family:Arial,sans-serif;padding:24px;">Aucun contenu à afficher.</body></html>';

    openModal('emailPreviewModal');
}

// Fonction pour ouvrir le modal d'édition de SCI
async function openEditSciModal(sciId) {
    try {
        const response = await fetch(`/api/sci/${sciId}`);
        if (!response.ok) throw new Error('Erreur lors du chargement');

        const sci = await response.json();

        // Remplir le formulaire
        document.getElementById('sciId').value = sci.id;
        document.getElementById('sciNom').value = sci.nom || '';
        document.getElementById('sciAdresse').value = sci.adresse || '';
        document.getElementById('sciCodePostal').value = sci.code_postal || '';
        document.getElementById('sciVille').value = sci.ville || '';
        document.getElementById('sciSiret').value = sci.siret || '';
        document.getElementById('sciEmail').value = sci.email || '';
        document.getElementById('sciType').value = sci.type_sci || 'Immeuble';

        // Changer le titre et le bouton
        document.getElementById('sciModalTitle').innerHTML = '<i class="fas fa-building text-primary mr-2"></i>Modifier la SCI';
        document.getElementById('sciSubmitBtn').innerHTML = '<i class="fas fa-check mr-2"></i>Enregistrer les modifications';

        openModal('sciModal');
    } catch (error) {
        showNotification('Erreur lors du chargement de la SCI', 'error');
    }
}

// Notification system
function showNotification(message, type = 'info') {
    // Remove existing notifications
    const existing = document.getElementById('notification');
    if (existing) existing.remove();

    const notification = document.createElement('div');
    notification.id = 'notification';

    const colors = {
        'success': 'bg-green-500',
        'error': 'bg-red-500',
        'warning': 'bg-orange-500',
        'info': 'bg-blue-500'
    };

    const icons = {
        'success': 'fa-check',
        'error': 'fa-times',
        'warning': 'fa-exclamation',
        'info': 'fa-info'
    };

    notification.className = `fixed top-4 right-4 z-[100005] ${colors[type] || colors['info']} text-white px-5 py-3 rounded-xl shadow-lg flex items-center gap-3 opacity-0 -translate-y-2`;

    notification.innerHTML = `
        <div class="w-6 h-6 rounded-full bg-white/20 flex items-center justify-center">
            <i class="fas ${icons[type] || icons['info']} text-sm"></i>
        </div>
        <span class="font-medium"></span>
    `;
    const msgSpan = notification.querySelector('span');
    if (msgSpan) msgSpan.textContent = String(message ?? '');

    document.body.appendChild(notification);

    // Commit initial opacity: 0 frame, then smoothly fade in
    void notification.offsetWidth;
    notification.classList.remove('opacity-0', '-translate-y-2');
    notification.classList.add('opacity-100', 'translate-y-0');

    // Smooth fade-out after 3 seconds
    setTimeout(() => {
        notification.classList.remove('opacity-100', 'translate-y-0');
        notification.classList.add('opacity-0', '-translate-y-2');
        setTimeout(() => notification.remove(), 260);
    }, 3000);
}

// Bien modal
function resetBienTypeOptions() {
    const typeSelect = document.getElementById('bienType');
    if (!typeSelect) return;
    Array.from(typeSelect.options).forEach((opt) => {
        opt.disabled = false;
    });
}

async function openBienModal(sciId) {
    const title = document.getElementById('bienModalTitle');
    const form = document.getElementById('bienForm');
    const editId = document.getElementById('bienEditId');
    const sciIdField = document.getElementById('bienSciId');

    if (title) title.innerHTML = '<i class="fas fa-home text-green-500 mr-2"></i>Nouveau Bien';
    if (form) form.reset();
    if (editId) editId.value = '';
    if (sciIdField) sciIdField.value = sciId || '';
    resetBienTypeOptions();
    setBienCharges([]);
    if (sciId) {
        await syncBienTypeWithSci(sciId);
    } else {
        const typeSelect = document.getElementById('bienType');
        if (typeSelect) typeSelect.value = 'Immeuble';
    }

    openModal('bienModal');
}

function openSciChoiceModal() {
    openModal('choixSciModal');
}

function selectSciForNewBien(sciId) {
    closeModal('choixSciModal');
    openBienModal(sciId);
}

// Appartement modal
function openAppartModal(bienId) {
    const title = document.getElementById('appartModalTitle');
    const form = document.getElementById('appartForm');
    const editId = document.getElementById('appartEditId');
    const bienIdField = document.getElementById('appartBienId');

    if (title) title.innerHTML = '<i class="fas fa-door-open text-purple-500 mr-2"></i>Nouveau Lot';
    if (form) form.reset();
    if (editId) editId.value = '';
    if (bienIdField) bienIdField.value = bienId;
    setAppartCharges([]);
    toggleAppartFields();

    openModal('appartModal');
}

// Delete modal
function showDeleteModal(type, id, name) {
    const typeField = document.getElementById('deleteType');
    const idField = document.getElementById('deleteId');
    const message = document.getElementById('deleteMessage');

    if (typeField) typeField.value = type;
    if (idField) idField.value = id;
    if (message) message.textContent = `Êtes-vous sûr de vouloir supprimer "${name}" ?`;

    openModal('deleteModal');
}

async function confirmDelete() {
    const type = document.getElementById('deleteType')?.value;
    const id = document.getElementById('deleteId')?.value;

    const endpoints = {
        'sci': `/api/sci/${id}`,
        'bien': `/api/bien/${id}`,
        'appartement': `/api/appartement/${id}`,
        'locataire': `/api/locataire/${id}`,
        'appel': `/api/appel-loyer/${id}`,
        'quittance': `/api/quittance/${id}`,
        'programmation': `/api/programmation/${id}`,
        'paiement': `/api/paiement/${id}`
    };

    try {
        const response = await fetch(endpoints[type], { method: 'DELETE' });
        if (response.ok) {
            closeModal('deleteModal');
            showNotification('Supprimé avec succès', 'success');
            setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
        } else {
            showNotification('Erreur lors de la suppression', 'error');
        }
    } catch (err) {
        showNotification('Erreur lors de la suppression', 'error');
    }
}

// Close modal when clicking outside (backdrop containers only, never modal titles/children)
function initModalListeners() {
    closeAllModals(true);
    document.querySelectorAll('[id$="Modal"]').forEach(modal => {
        modal.addEventListener('click', (e) => {
            if (e.target === modal) {
                closeModal(modal.id);
            }
        });
    });
}

if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', initModalListeners);
} else {
    initModalListeners();
}

document.addEventListener('DOMContentLoaded', function() {

    const sciType = document.getElementById('sciType');
    if (sciType && !sciType.value) {
        sciType.value = 'Immeuble';
    }

    const addChargeBtn = document.getElementById('addBienChargeBtn');
    if (addChargeBtn) {
        addChargeBtn.addEventListener('click', () => {
            const container = document.getElementById('bienChargesContainer');
            if (!container) return;
            container.appendChild(renderBienChargeRow());
        });
    }
    setBienCharges([]);

    const addAppartChargeBtn = document.getElementById('addAppartChargeBtn');
    if (addAppartChargeBtn) {
        addAppartChargeBtn.addEventListener('click', () => {
            const container = document.getElementById('appartChargesContainer');
            if (!container) return;
            container.appendChild(renderAppartChargeRow());
        });
    }
    setAppartCharges([]);

    const appartType = document.getElementById('appartType');
    if (appartType) {
        appartType.addEventListener('change', toggleAppartFields);
        toggleAppartFields();
    }

    // Schedule destinataires change
    const scheduleDestinataires = document.getElementById('scheduleDestinataires');
    if (scheduleDestinataires) {
        scheduleDestinataires.addEventListener('change', function() {
            const div = document.getElementById('locatairesSelectionDiv');
            if (div) {
                if (this.value === 'selection') {
                    div.classList.remove('hidden');
                } else {
                    div.classList.add('hidden');
                }
            }
        });
    }
});

// Form submissions
document.getElementById('sciForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    const sciId = data.sci_id;
    delete data.sci_id;

    const url = sciId ? `/api/sci/${sciId}` : '/api/sci';
    const method = sciId ? 'PUT' : 'POST';

    const response = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });

    if (response.ok) {
        const payload = await response.json().catch(() => ({}));
        const newSciId = payload.id;

        closeModal('sciModal');
        if (!sciId && newSciId) {
            showNotification('SCI créée. Ajoutez maintenant un bien dans cette SCI.', 'success');
            setTimeout(() => openBienModal(newSciId), 250);
            return;
        }

        showNotification(sciId ? 'SCI modifiée' : 'SCI créée', 'success');
        setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
    } else {
        showNotification('Erreur', 'error');
    }
});

document.getElementById('bienForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    const bienId = data.bien_id;
    delete data.bien_id;

    data.charges = collectBienCharges();

    const url = bienId ? `/api/bien/${bienId}` : '/api/bien';
    const method = bienId ? 'PUT' : 'POST';

    const response = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });

    if (response.ok) {
        closeModal('bienModal');
        showNotification(bienId ? 'Bien modifié' : 'Bien créé', 'success');
        setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
    } else {
        const payload = await response.json().catch(() => ({}));
        showNotification(payload.error || 'Erreur', 'error');
    }
});

document.getElementById('appartForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    const appartId = data.appart_id;
    delete data.appart_id;

    const type = data.type_appartement;

    if (type !== 'Appartement') {
        data.etage = '';
        data.numero_porte = '';
    }
    if (type !== 'Box') {
        data.numero_box = '';
    }
    if (type !== 'Local Commerciale') {
        data.nom_entreprise = '';
    }

    if (type === 'Appartement' || type === 'Local Commerciale') {
        data.charges_json = collectAppartCharges();
    } else {
        data.charges_json = [];
    }

    const url = appartId ? `/api/appartement/${appartId}` : '/api/appartement';
    const method = appartId ? 'PUT' : 'POST';

    const response = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });

    if (response.ok) {
        closeModal('appartModal');
        showNotification(appartId ? 'Lot modifié' : 'Lot créé', 'success');
        setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
    } else {
        const payload = await response.json().catch(() => ({}));
        showNotification(payload.error || 'Erreur', 'error');
    }
});

document.getElementById('locataireForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());
    const locataireId = data.locataire_id;
    delete data.locataire_id;

    if (!data.appartement_id) data.appartement_id = null;

    const url = locataireId ? `/api/locataire/${locataireId}` : '/api/locataire';
    const method = locataireId ? 'PUT' : 'POST';

    const response = await fetch(url, {
        method: method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });

    if (response.ok) {
        closeModal('locataireModal');
        showNotification(locataireId ? 'Locataire modifié' : 'Locataire créé', 'success');
        setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
    } else {
        showNotification('Erreur', 'error');
    }
});

document.getElementById('paiementForm')?.addEventListener('submit', async (e) => {
    e.preventDefault();
    const formData = new FormData(e.target);
    const data = Object.fromEntries(formData.entries());

    const response = await fetch('/api/paiement', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data)
    });

    if (response.ok) {
        closeModal('paiementModal');
        showNotification('Paiement enregistré', 'success');
        setTimeout(() => { if (window.refreshPage) window.refreshPage(); else window.location.reload(); }, 500);
    } else {
        showNotification('Erreur', 'error');
    }
});

// Note: appelLoyerForm et quittanceForm sont deja geres par onsubmit dans leurs modales respectives (evite double POST)


// Fonction pour ouvrir le modal de paiement (utilisée depuis comptes_locatifs.html)
function openPaiementModal(locataireId) {
    const locataireIdField = document.getElementById('paiementLocataireId');
    const moisField = document.getElementById('paiementMois');
    const anneeField = document.getElementById('paiementAnnee');
    const dateField = document.getElementById('paiementDate');

    if (!locataireIdField || !moisField || !anneeField || !dateField) {
        console.error('Éléments du modal paiement non trouvés');
        showNotification('Erreur: modal de paiement non disponible', 'error');
        return;
    }

    locataireIdField.value = locataireId;
    const today = new Date();
    moisField.value = today.getMonth() + 1;
    anneeField.value = today.getFullYear();
    dateField.value = today.toISOString().split('T')[0];
    openModal('paiementModal');
}

// Charges functions
function renderBienChargeRow(charge = { libelle: '', montant: '' }) {
    const row = document.createElement('div');
    row.className = 'grid grid-cols-[1fr_140px_auto] gap-2 items-center';
    row.innerHTML = `
        <input type="text" class="bien-charge-libelle w-full px-3 py-2 border border-slate-300 rounded-lg" placeholder="Libelle" value="${charge.libelle || ''}">
        <input type="number" min="0" step="0.01" class="bien-charge-montant w-full px-3 py-2 border border-slate-300 rounded-lg" placeholder="0.00" value="${charge.montant || ''}">
        <button type="button" class="bien-charge-remove w-9 h-9 rounded-lg bg-red-50 text-red-500 hover:bg-red-100"><i class="fas fa-trash"></i></button>
    `;
    row.querySelector('.bien-charge-remove')?.addEventListener('click', () => row.remove());
    return row;
}

function setBienCharges(charges = []) {
    const container = document.getElementById('bienChargesContainer');
    if (!container) return;
    container.innerHTML = '';
    (charges || []).forEach((charge) => container.appendChild(renderBienChargeRow(charge)));
    if (!container.children.length) {
        container.appendChild(renderBienChargeRow());
    }
}

function collectBienCharges() {
    const rows = document.querySelectorAll('#bienChargesContainer > div');
    const charges = [];
    rows.forEach((row) => {
        const libelle = row.querySelector('.bien-charge-libelle')?.value?.trim();
        const montant = row.querySelector('.bien-charge-montant')?.value;
        if (libelle) {
            charges.push({ libelle, montant: montant || 0 });
        }
    });
    return charges;
}

async function syncBienTypeWithSci(sciId) {
    const typeSelect = document.getElementById('bienType');
    if (!typeSelect || !sciId) return;

    try {
        const response = await fetch(`/api/sci/${sciId}`);
        if (!response.ok) return;
        const sci = await response.json();
        const isEntrepotSci = (sci.type_sci || '') === 'Entrepot';

        Array.from(typeSelect.options).forEach((opt) => {
            opt.disabled = isEntrepotSci && opt.value !== 'Entrepot';
        });

        if (isEntrepotSci) {
            typeSelect.value = 'Entrepot';
        }
    } catch (_) {
        // Ne bloque pas l'ouverture du modal si le chargement echoue.
    }
}

function renderAppartChargeRow(charge = { libelle: '', montant: '' }) {
    const row = document.createElement('div');
    row.className = 'grid grid-cols-[1fr_140px_auto] gap-2 items-center';
    row.innerHTML = `
        <input type="text" class="appart-charge-libelle w-full px-3 py-2 border border-slate-300 rounded-lg" placeholder="Libellé" value="${charge.libelle || ''}">
        <input type="number" min="0" step="0.01" class="appart-charge-montant w-full px-3 py-2 border border-slate-300 rounded-lg" placeholder="0.00" value="${charge.montant || ''}">
        <button type="button" class="appart-charge-remove w-9 h-9 rounded-lg bg-red-50 text-red-500 hover:bg-red-100"><i class="fas fa-trash"></i></button>
    `;
    row.querySelector('.appart-charge-remove')?.addEventListener('click', () => row.remove());
    return row;
}

function setAppartCharges(charges = []) {
    const container = document.getElementById('appartChargesContainer');
    if (!container) return;
    container.innerHTML = '';
    (charges || []).forEach((charge) => container.appendChild(renderAppartChargeRow(charge)));
    if (!container.children.length) {
        container.appendChild(renderAppartChargeRow());
    }
}

function collectAppartCharges() {
    const rows = document.querySelectorAll('#appartChargesContainer > div');
    const charges = [];
    rows.forEach((row) => {
        const libelle = row.querySelector('.appart-charge-libelle')?.value?.trim();
        const montant = row.querySelector('.appart-charge-montant')?.value;
        if (libelle) {
            charges.push({ libelle, montant: montant || 0 });
        }
    });
    return charges;
}

function toggleAppartFields() {
    const type = document.getElementById('appartType')?.value;
    const porteGroup = document.getElementById('appartNumeroPorteGroup');
    const boxGroup = document.getElementById('appartNumeroBoxGroup');
    const nomEntrepriseGroup = document.getElementById('appartNomEntrepriseGroup');
    const chargesGroup = document.getElementById('appartChargesGroup');
    const porteInput = document.getElementById('appartNumero');
    const etageInput = document.getElementById('appartEtage');
    const boxInput = document.getElementById('appartNumeroBox');

    // Masquer tous les groupes
    [porteGroup, boxGroup, nomEntrepriseGroup, chargesGroup].forEach(g => g?.classList.add('hidden'));
    if (porteInput) porteInput.required = false;
    if (boxInput) boxInput.required = false;

    if (!type) return;

    if (type === 'Appartement') {
        porteGroup?.classList.remove('hidden');
        chargesGroup?.classList.remove('hidden');
        if (porteInput) porteInput.required = true;
        if (etageInput) etageInput.value = etageInput.value || '';
    } else if (type === 'Box') {
        boxGroup?.classList.remove('hidden');
        if (boxInput) boxInput.required = true;
        if (etageInput) etageInput.value = '';
        if (porteInput) porteInput.value = '';
    } else if (type === 'Local Commerciale') {
        nomEntrepriseGroup?.classList.remove('hidden');
        chargesGroup?.classList.remove('hidden');
    } else {
        // Entrepôt
        if (porteInput) porteInput.value = '';
        if (etageInput) etageInput.value = '';
        if (boxInput) boxInput.value = '';
    }
}


