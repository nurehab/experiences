// Admin dashboard: request filter, details dialog, confirmation before actions,
// and sidebar highlight of the section on screen. Flask re-checks every permission.
document.addEventListener('DOMContentLoaded', function () {
    setupFilter();
    setupDetails();
    setupConfirm();
    setupSectionHighlight();
});

function setupFilter() {
    const bar = document.querySelector('#requests .filter-bar');
    if (!bar) {
        return;
    }
    const chips = bar.querySelectorAll('.filter-chip');
    const rows = document.querySelectorAll('#requestRows tr[data-status]');
    const empty = document.getElementById('requestsEmpty');

    function apply(filter) {
        let visible = 0;
        chips.forEach(function (chip) { chip.classList.toggle('active', chip.dataset.filter === filter); });
        rows.forEach(function (row) {
            row.hidden = !(filter === 'all' || row.dataset.status === filter);
            if (!row.hidden) {
                visible += 1;
            }
        });
        if (empty) {
            empty.hidden = visible > 0;
        }
    }

    chips.forEach(function (chip) {
        chip.addEventListener('click', function () { apply(chip.dataset.filter); });
    });
    apply(bar.dataset.default || 'all');
}

function setupDetails() {
    const modal = new bootstrap.Modal(document.getElementById('detailsModal'));
    const body = document.getElementById('detailsBody');
    document.querySelectorAll('[data-details]').forEach(function (button) {
        button.addEventListener('click', function () {
            body.replaceChildren(document.getElementById(button.dataset.details).content.cloneNode(true));
            modal.show();
        });
    });
}

function setupConfirm() {
    const element = document.getElementById('confirmModal');
    const modal = new bootstrap.Modal(element);
    const title = document.getElementById('confirmTitle');
    const message = document.getElementById('confirmMessage');
    const reasonGroup = document.getElementById('reasonGroup');
    const reason = document.getElementById('confirmReason');
    const button = document.getElementById('confirmButton');
    const variants = {
        approve: { label: 'نعم، اقبل وانشر', className: 'btn btn-approve' },
        reject: { label: 'رفض الطلب', className: 'btn btn-danger-solid' },
        delete: { label: 'نعم، احذف', className: 'btn btn-danger-solid' }
    };
    let pending = null;

    document.querySelectorAll('form[data-confirm]').forEach(function (form) {
        form.addEventListener('submit', function (event) {
            event.preventDefault();
            pending = form;
            const variant = variants[form.dataset.confirm];
            title.textContent = form.dataset.title;
            message.textContent = form.dataset.message;
            button.textContent = variant.label;
            button.className = variant.className;
            button.disabled = false;
            reasonGroup.hidden = form.dataset.confirm !== 'reject';
            reason.value = '';
            modal.show();
        });
    });

    element.addEventListener('shown.bs.modal', function () {
        (reasonGroup.hidden ? button : reason).focus();
    });

    button.addEventListener('click', function () {
        if (!pending) {
            return;
        }
        const field = pending.querySelector('input[name="rejection_reason"]');
        if (field) {
            field.value = reason.value.trim();
        }
        button.disabled = true;
        pending.submit();
    });
}

function setupSectionHighlight() {
    const links = document.querySelectorAll('.admin-sidebar [data-section]');
    const sections = ['requests', 'experts', 'users'].map(function (id) { return document.getElementById(id); });

    function update() {
        let current = 'top';
        sections.forEach(function (section) {
            if (section && section.getBoundingClientRect().top <= 130) {
                current = section.id;
            }
        });
        const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 2;
        const hashTarget = document.getElementById(window.location.hash.slice(1));
        if (atBottom && hashTarget && sections.includes(hashTarget)) {
            current = hashTarget.id;
        }
        links.forEach(function (link) {
            const active = link.dataset.section === current;
            link.classList.toggle('active', active);
            if (active) {
                link.setAttribute('aria-current', current === 'top' ? 'page' : 'location');
            } else {
                link.removeAttribute('aria-current');
            }
        });
    }

    window.addEventListener('scroll', update, { passive: true });
    window.addEventListener('hashchange', update);
    update();

    const menu = document.getElementById('adminNav');
    links.forEach(function (link) {
        link.addEventListener('click', function () {
            if (menu.classList.contains('show')) {
                (bootstrap.Collapse.getInstance(menu) || new bootstrap.Collapse(menu, { toggle: false })).hide();
            }
        });
    });
}
