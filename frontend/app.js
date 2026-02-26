/* ================================================
   TitleGuard — Frontend Application Logic
   Multi-Input Tag System with Individual Results
   ================================================ */

const API_BASE = window.location.origin;

// ---- DOM References ----
const form = document.getElementById('verify-form');
const titleInput = document.getElementById('title-input');
const tagInputArea = document.getElementById('tag-input-area');
const verifyBtn = document.getElementById('verify-btn');
const btnText = verifyBtn.querySelector('.btn-text');
const btnLoader = verifyBtn.querySelector('.btn-loader');

const multiResultsSection = document.getElementById('multi-results');
const multiResultsSummary = document.getElementById('multi-results-summary');
const multiResultsContainer = document.getElementById('multi-results-container');
const multiProgressBar = document.getElementById('multi-progress-bar');
const multiProgressFill = document.getElementById('multi-progress-fill');
const multiProgressText = document.getElementById('multi-progress-text');

const toastContainer = document.getElementById('toast-container');

// Title manager
const managerList = document.getElementById('manager-list');
const managerCount = document.getElementById('manager-count');
const managerPagination = document.getElementById('manager-pagination');
const managerSearchInput = document.getElementById('manager-search-input');
const managerPrevBtn = document.getElementById('manager-prev-btn');
const managerNextBtn = document.getElementById('manager-next-btn');
let currentManagerPage = 0;
let managerTotalPages = 1;
const MANAGER_PAGE_SIZE = 30;
let managerSearchQuery = '';

// ---- Tag System State ----
let inputTags = []; // Array of title strings currently as chips

// ---- Toast Notification ----
function showToast(message, type = 'error') {
    const toast = document.createElement('div');
    toast.className = `toast ${type}`;
    const icon = type === 'error' ? '❌' : '✅';
    toast.innerHTML = `<span class="toast-icon">${icon}</span><span>${message}</span>`;
    toastContainer.appendChild(toast);
    setTimeout(() => {
        toast.style.animation = 'toastOut 0.3s ease-in forwards';
        toast.addEventListener('animationend', () => toast.remove());
    }, 4000);
}

// ---- Loading State ----
function setLoading(loading) {
    verifyBtn.disabled = loading;
    btnText.hidden = loading;
    btnLoader.hidden = !loading;
    titleInput.disabled = loading;
}

// ---- HTML Escape ----
function escapeHtml(str) {
    const div = document.createElement('div');
    div.appendChild(document.createTextNode(str));
    return div.innerHTML;
}

// ================================================
//   TAG INPUT SYSTEM
// ================================================

function addTag(text) {
    const clean = text.trim();
    if (!clean) return;
    // Avoid duplicates
    if (inputTags.some(t => t.toLowerCase() === clean.toLowerCase())) {
        showToast(`"${clean}" is already added.`, 'error');
        return;
    }
    inputTags.push(clean);
    renderTags();
    titleInput.value = '';
    titleInput.placeholder = 'Add another title…';
}

function removeTag(index) {
    inputTags.splice(index, 1);
    renderTags();
    if (inputTags.length === 0) {
        titleInput.placeholder = 'Type title and press comma or Enter to add…';
    }
}

function renderTags() {
    // Remove existing tag chips
    tagInputArea.querySelectorAll('.input-tag').forEach(el => el.remove());

    inputTags.forEach((tag, i) => {
        const chip = document.createElement('span');
        chip.className = 'input-tag';
        chip.innerHTML = `
            <span class="input-tag-text">${escapeHtml(tag)}</span>
            <button type="button" class="input-tag-remove" data-index="${i}" title="Remove">
                <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"
                    stroke-linecap="round" stroke-linejoin="round">
                    <line x1="18" y1="6" x2="6" y2="18" />
                    <line x1="6" y1="6" x2="18" y2="18" />
                </svg>
            </button>
        `;
        // Insert before the text input
        tagInputArea.insertBefore(chip, titleInput);
    });

    // Update button text
    btnText.textContent = inputTags.length > 1 ? `Verify All (${inputTags.length})` : 'Verify';
}

// Clicking anywhere in the tag area focuses the input
tagInputArea.addEventListener('click', (e) => {
    if (e.target === tagInputArea || e.target.closest('.tag-input-area')) {
        titleInput.focus();
    }
});

// Remove tag via × button (event delegation)
tagInputArea.addEventListener('click', (e) => {
    const removeBtn = e.target.closest('.input-tag-remove');
    if (!removeBtn) return;
    e.preventDefault();
    e.stopPropagation();
    const idx = parseInt(removeBtn.dataset.index);
    removeTag(idx);
});

// Handle comma, Enter, Tab for tag creation
titleInput.addEventListener('keydown', (e) => {
    if (e.key === ',' || e.key === 'Enter') {
        e.preventDefault();
        const val = titleInput.value.trim();
        if (val) {
            addTag(val);
        } else if (e.key === 'Enter' && inputTags.length > 0) {
            // Submit the form if Enter with no text but tags exist
            form.dispatchEvent(new Event('submit', { cancelable: true }));
        }
    }

    // Backspace on empty input removes last tag
    if (e.key === 'Backspace' && titleInput.value === '' && inputTags.length > 0) {
        removeTag(inputTags.length - 1);
    }
});

// Handle paste with multiple comma-separated titles
titleInput.addEventListener('paste', (e) => {
    e.preventDefault();
    const pasted = (e.clipboardData || window.clipboardData).getData('text');
    const titles = pasted.split(',').map(t => t.trim()).filter(Boolean);
    titles.forEach(t => addTag(t));
});

// ================================================
//   RESULT CARD BUILDER (generates HTML for one title result)
// ================================================

function buildResultCard(data, index, originalTitle) {
    const isAccepted = data.status === 'Accepted';
    const statusClass = isAccepted ? 'accepted' : 'rejected';
    const summary = data.summary || {};
    const simScore = summary.similarity_score || 0;
    const displayTitle = originalTitle || '';
    const probability = data.probability || 0;
    const normalizedTitle = data.explanation?.normalized_title || '';
    const titleForAction = normalizedTitle || displayTitle;

    // Summary label
    const labelClass = isAccepted ? 'label-green' : 'label-red';

    // Reasons
    let reasonsHtml = '';
    if (summary.reasons && summary.reasons.length > 0) {
        reasonsHtml = summary.reasons.map(r => `<li>${escapeHtml(r)}</li>`).join('');
    }

    // Violations
    let violationsHtml = '';
    if (data.violations && data.violations.length > 0) {
        violationsHtml = `
            <div class="rc-violations">
                <div class="rc-violations-title">⚠ Violations & Flags</div>
                <ul class="rc-violations-list">
                    ${data.violations.map(v => `<li>${escapeHtml(v)}</li>`).join('')}
                </ul>
            </div>
        `;
    }

    // Similar titles (top 3)
    let similarHtml = '';
    if (data.similar_titles && data.similar_titles.length > 0) {
        const top = data.similar_titles.slice(0, 3);
        similarHtml = `
            <div class="rc-similar">
                <div class="rc-similar-title">Similar Titles</div>
                ${top.map(st => {
            const pct = (st.final_score * 100).toFixed(1);
            const crossLangTag = st.cross_language_flag ?
                '<span class="cross-lang-badge">Cross-Language</span>' : '';
            return `
                        <div class="rc-similar-item">
                            <span class="rc-similar-name">${escapeHtml(st.title)} ${crossLangTag}</span>
                            <span class="rc-similar-score">${pct}%</span>
                        </div>
                    `;
        }).join('')}
            </div>
        `;
    } else if (isAccepted) {
        similarHtml = `
            <div class="rc-similar">
                <div class="rc-similar-title" style="color: var(--success-green, #16a34a);">✓ No similar titles found — this title is unique</div>
            </div>
        `;
    }

    // Action buttons
    let actionHtml = '';
    if (isAccepted) {
        actionHtml = `
            <div class="rc-actions-row">
                <button type="button" class="rc-btn rc-btn-confirm" data-title="${escapeHtml(titleForAction)}">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.5"
                        stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="20 6 9 17 4 12" />
                    </svg>
                    Confirm & Register
                </button>
                <button type="button" class="rc-btn rc-btn-reject" data-title="${escapeHtml(displayTitle)}">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                        stroke-linecap="round" stroke-linejoin="round">
                        <line x1="18" y1="6" x2="6" y2="18" />
                        <line x1="6" y1="6" x2="18" y2="18" />
                    </svg>
                    Reject
                </button>
            </div>
        `;
    } else {
        actionHtml = `
            <button type="button" class="rc-btn rc-btn-resubmit" data-title="${escapeHtml(displayTitle)}">
                <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                    stroke-linecap="round" stroke-linejoin="round">
                    <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
                    <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
                </svg>
                Edit & Resubmit
            </button>
        `;
    }

    return `
        <div class="result-card glass-card ${statusClass}" data-result-index="${index}">
            <div class="rc-header" data-toggle="rc-body-${index}">
                <div class="rc-header-left">
                    <span class="rc-status-dot ${statusClass}"></span>
                    <span class="rc-title">${escapeHtml(displayTitle)}</span>
                </div>
                <div class="rc-header-right">
                    <span class="rc-badge ${statusClass}">${data.status}</span>
                    <span class="rc-probability">${probability}%</span>
                    <svg class="rc-chevron" width="18" height="18" viewBox="0 0 24 24" fill="none"
                        stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="6 9 12 15 18 9" />
                    </svg>
                </div>
            </div>
            <div class="rc-body" id="rc-body-${index}">
                <div class="rc-summary">
                    <div class="rc-summary-label ${labelClass}">${escapeHtml(summary.status_label || data.status)}</div>
                    ${reasonsHtml ? `<ul class="rc-reasons">${reasonsHtml}</ul>` : ''}
                    <div class="rc-meters">
                        <div class="rc-meter">
                            <span class="rc-meter-label">Similarity</span>
                            <div class="rc-meter-bar-bg"><div class="rc-meter-bar-fill" style="width:${simScore}%"></div></div>
                            <span class="rc-meter-val">${simScore}%</span>
                        </div>
                        <div class="rc-meter">
                            <span class="rc-meter-label">Probability</span>
                            <div class="rc-meter-bar-bg rc-meter-bar-green-bg"><div class="rc-meter-bar-fill rc-meter-bar-green" style="width:${probability}%"></div></div>
                            <span class="rc-meter-val">${probability}%</span>
                        </div>
                    </div>
                </div>
                ${violationsHtml}
                ${similarHtml}
                <div class="rc-actions">
                    ${actionHtml}
                </div>
            </div>
        </div>
    `;
}

function buildErrorCard(title, error, index) {
    return `
        <div class="result-card glass-card error" data-result-index="${index}">
            <div class="rc-header" data-toggle="rc-body-${index}">
                <div class="rc-header-left">
                    <span class="rc-status-dot error"></span>
                    <span class="rc-title">${escapeHtml(title)}</span>
                </div>
                <div class="rc-header-right">
                    <span class="rc-badge error">Error</span>
                    <svg class="rc-chevron" width="18" height="18" viewBox="0 0 24 24" fill="none"
                        stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">
                        <polyline points="6 9 12 15 18 9" />
                    </svg>
                </div>
            </div>
            <div class="rc-body" id="rc-body-${index}">
                <div class="rc-error-msg">❌ ${escapeHtml(error)}</div>
            </div>
        </div>
    `;
}

// ================================================
//   MULTI-RESULT ACTIONS (event delegation)
// ================================================

multiResultsContainer.addEventListener('click', async (e) => {
    // Toggle expand/collapse
    const header = e.target.closest('.rc-header');
    if (header) {
        const targetId = header.dataset.toggle;
        const body = document.getElementById(targetId);
        if (body) {
            body.classList.toggle('collapsed');
            header.querySelector('.rc-chevron')?.classList.toggle('open');
        }
        return;
    }

    // Confirm & Register
    const confirmBtn = e.target.closest('.rc-btn-confirm');
    if (confirmBtn) {
        const title = confirmBtn.dataset.title;
        confirmBtn.disabled = true;
        confirmBtn.innerHTML = '<span class="spinner-small"></span> Registering…';
        try {
            const res = await fetch(`${API_BASE}/confirm-title`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title }),
            });
            const data = await res.json();
            if (!res.ok) throw new Error(data.detail || 'Failed');
            showToast(data.message || 'Title registered!', 'success');
            confirmBtn.innerHTML = '✅ Registered';
            confirmBtn.classList.add('rc-btn-done');
            loadTitleManager();
        } catch (err) {
            showToast(err.message, 'error');
            confirmBtn.disabled = false;
            confirmBtn.innerHTML = 'Confirm & Register';
        }
        return;
    }

    // Edit & Resubmit
    const resubmitBtn = e.target.closest('.rc-btn-resubmit');
    if (resubmitBtn) {
        const title = resubmitBtn.dataset.title;
        titleInput.value = title;
        window.scrollTo({ top: 0, behavior: 'smooth' });
        titleInput.focus();
        titleInput.select();
        return;
    }

    // Manual Reject (override accepted decision)
    const rejectBtn = e.target.closest('.rc-btn-reject');
    if (rejectBtn) {
        const title = rejectBtn.dataset.title;
        const card = rejectBtn.closest('.result-card');
        if (card) {
            // Switch the card from accepted to rejected appearance
            card.classList.remove('accepted');
            card.classList.add('rejected');
            card.querySelector('.rc-status-dot')?.classList.replace('accepted', 'rejected');
            card.querySelector('.rc-badge')?.classList.replace('accepted', 'rejected');
            const badge = card.querySelector('.rc-badge');
            if (badge) badge.textContent = 'REJECTED';
            const label = card.querySelector('.rc-summary-label');
            if (label) {
                label.classList.replace('label-green', 'label-red');
                label.textContent = 'Manually Rejected';
            }
            // Replace action buttons with Edit & Resubmit
            const actionsRow = rejectBtn.closest('.rc-actions-row') || rejectBtn.parentElement;
            actionsRow.innerHTML = `
                <button type="button" class="rc-btn rc-btn-resubmit" data-title="${escapeHtml(title)}">
                    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"
                        stroke-linecap="round" stroke-linejoin="round">
                        <path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7" />
                        <path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z" />
                    </svg>
                    Edit & Resubmit
                </button>
            `;
            showToast(`"${title}" manually rejected.`, 'info');
        }
        return;
    }
});

// ================================================
//   FORM SUBMIT — MULTI TITLE VERIFICATION
// ================================================

form.addEventListener('submit', async (e) => {
    e.preventDefault();

    // Collect titles: all chips + any text in input
    const currentValue = titleInput.value.trim();
    if (currentValue) {
        addTag(currentValue);
    }

    if (inputTags.length === 0) {
        showToast('Please enter at least one title to verify.', 'error');
        return;
    }

    const titlesToVerify = [...inputTags];
    const total = titlesToVerify.length;

    setLoading(true);
    multiResultsSection.hidden = false;
    multiResultsContainer.innerHTML = '';
    multiResultsSummary.textContent = '';

    // Show progress bar
    multiProgressBar.hidden = false;
    multiProgressFill.style.width = '0%';
    multiProgressText.textContent = `Verifying 0 / ${total}…`;

    // Scroll to results
    multiResultsSection.scrollIntoView({ behavior: 'smooth', block: 'start' });

    let completed = 0;
    let accepted = 0;
    let rejected = 0;
    let errors = 0;

    // Verify titles sequentially (to be kind to the server)
    for (let i = 0; i < total; i++) {
        const title = titlesToVerify[i];
        try {
            const res = await fetch(`${API_BASE}/verify-title`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ title }),
            });

            if (!res.ok) {
                const err = await res.json().catch(() => ({}));
                throw new Error(err.detail || `Server returned ${res.status}`);
            }

            const data = await res.json();
            const cardHtml = buildResultCard(data, i, title);
            multiResultsContainer.insertAdjacentHTML('beforeend', cardHtml);

            if (data.status === 'Accepted') accepted++;
            else rejected++;

        } catch (err) {
            const cardHtml = buildErrorCard(title, err.message || 'Unknown error', i);
            multiResultsContainer.insertAdjacentHTML('beforeend', cardHtml);
            errors++;
        }

        completed++;
        const pct = Math.round((completed / total) * 100);
        multiProgressFill.style.width = `${pct}%`;
        multiProgressText.textContent = `Verified ${completed} / ${total}…`;
    }

    // Hide progress, show summary
    multiProgressBar.hidden = true;
    multiResultsSummary.innerHTML = `
        <span class="mrs-total">${total} title${total > 1 ? 's' : ''} verified</span>
        ${accepted > 0 ? `<span class="mrs-tag mrs-accepted">✅ ${accepted} Accepted</span>` : ''}
        ${rejected > 0 ? `<span class="mrs-tag mrs-rejected">❌ ${rejected} Rejected</span>` : ''}
        ${errors > 0 ? `<span class="mrs-tag mrs-error">⚠ ${errors} Error${errors > 1 ? 's' : ''}</span>` : ''}
    `;

    // Clear tags
    inputTags = [];
    renderTags();
    titleInput.placeholder = 'Type title and press comma or Enter to add…';

    setLoading(false);
});

// ---- Focus input on load ----
titleInput.focus();

// ================================================
//   TITLE MANAGER
// ================================================

async function loadTitleManager() {
    try {
        let url = `${API_BASE}/titles?skip=${currentManagerPage * MANAGER_PAGE_SIZE}&limit=${MANAGER_PAGE_SIZE}`;
        if (managerSearchQuery) url += `&q=${encodeURIComponent(managerSearchQuery)}`;
        const res = await fetch(url);
        const data = await res.json();
        managerCount.textContent = `${data.total} titles`;
        managerTotalPages = Math.max(1, Math.ceil(data.total / MANAGER_PAGE_SIZE));
        renderTitleManager(data.titles);
    } catch {
        console.error('Failed to load title manager');
    }
}

function renderTitleManager(titles) {
    managerList.innerHTML = '';
    if (!titles || titles.length === 0) {
        managerList.innerHTML = '<span class="manager-empty">No titles found.</span>';
        managerPagination.textContent = '';
        return;
    }

    titles.forEach(t => {
        const chip = document.createElement('span');
        chip.className = 'manager-chip';
        chip.innerHTML = `
            <span class="chip-text">${escapeHtml(t.title)}</span>
            <button class="chip-remove" data-title="${escapeHtml(t.title)}" title="Remove">×</button>
        `;
        managerList.appendChild(chip);
    });

    // Delete buttons — inline confirmation (no popup)
    managerList.onclick = async (e) => {
        // Handle inline confirm "Yes" click
        const yesBtn = e.target.closest('.chip-confirm-yes');
        if (yesBtn) {
            e.stopPropagation();
            e.preventDefault();
            const titleToRemove = yesBtn.dataset.title;
            const chip = yesBtn.closest('.manager-chip');
            if (!chip) return;
            chip.style.opacity = '0.4';
            chip.style.pointerEvents = 'none';
            try {
                const res = await fetch(`${API_BASE}/remove-title`, {
                    method: 'DELETE',
                    headers: { 'Content-Type': 'application/json' },
                    body: JSON.stringify({ title: titleToRemove }),
                });
                const data = await res.json();
                if (!res.ok) throw new Error(data.detail || 'Failed to remove title');
                showToast(data.message || 'Title removed!', 'success');
                loadTitleManager();
            } catch (err) {
                showToast(err.message || 'Failed to remove title.', 'error');
                chip.style.opacity = '1';
                chip.style.pointerEvents = '';
                // Restore the chip to normal state
                chip.classList.remove('confirming');
                const chipText = chip.querySelector('.chip-text');
                if (chipText) chipText.style.display = '';
                const confirmArea = chip.querySelector('.chip-confirm-area');
                if (confirmArea) confirmArea.remove();
                const removeBtn = chip.querySelector('.chip-remove');
                if (removeBtn) removeBtn.style.display = '';
            }
            return;
        }

        // Handle inline confirm "No" click — restore chip
        const noBtn = e.target.closest('.chip-confirm-no');
        if (noBtn) {
            e.stopPropagation();
            e.preventDefault();
            const chip = noBtn.closest('.manager-chip');
            if (!chip) return;
            chip.classList.remove('confirming');
            const chipText = chip.querySelector('.chip-text');
            if (chipText) chipText.style.display = '';
            const confirmArea = chip.querySelector('.chip-confirm-area');
            if (confirmArea) confirmArea.remove();
            const removeBtn = chip.querySelector('.chip-remove');
            if (removeBtn) removeBtn.style.display = '';
            return;
        }

        // Handle initial × click — show inline confirmation
        const btn = e.target.closest('.chip-remove');
        if (!btn) return;
        e.stopPropagation();
        e.preventDefault();
        const titleToRemove = btn.dataset.title;
        if (!titleToRemove) return;

        const chip = btn.parentElement;
        chip.classList.add('confirming');

        // Hide the text and × button, show inline confirm UI
        const chipText = chip.querySelector('.chip-text');
        if (chipText) chipText.style.display = 'none';
        btn.style.display = 'none';

        const confirmArea = document.createElement('span');
        confirmArea.className = 'chip-confirm-area';
        confirmArea.innerHTML = `
            <span class="chip-confirm-label">Remove?</span>
            <button class="chip-confirm-yes" data-title="${escapeHtml(titleToRemove)}" title="Yes, remove">✓</button>
            <button class="chip-confirm-no" title="Cancel">✗</button>
        `;
        chip.appendChild(confirmArea);
    };

    // Page info
    managerPagination.textContent = managerTotalPages > 1
        ? `Page ${currentManagerPage + 1} of ${managerTotalPages}`
        : '';
}

// Manager pagination
managerPrevBtn.addEventListener('click', () => {
    if (currentManagerPage > 0) { currentManagerPage--; loadTitleManager(); }
});
managerNextBtn.addEventListener('click', () => {
    if (currentManagerPage < managerTotalPages - 1) { currentManagerPage++; loadTitleManager(); }
});

// Manager search
let managerSearchTimer = null;
managerSearchInput.addEventListener('input', () => {
    clearTimeout(managerSearchTimer);
    managerSearchTimer = setTimeout(() => {
        managerSearchQuery = managerSearchInput.value.trim();
        currentManagerPage = 0;
        loadTitleManager();
    }, 300);
});

// Load on startup
loadTitleManager();
