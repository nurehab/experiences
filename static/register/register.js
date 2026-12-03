// Register page: friendly inline validation (the server validates again) and show/hide password.
document.addEventListener('DOMContentLoaded', function () {
    const form = document.querySelector('[data-validate]');
    const MESSAGES = {
        valueMissing: 'هذا الحقل مطلوب.',
        typeMismatch: 'اكتب بريدًا إلكترونيًا صحيحًا.'
    };

    function showError(input, message) {
        const field = input.closest('.two-cols > div, .auth-form > div');
        let box = field.querySelector('.field-error');
        if (!box) {
            box = document.createElement('div');
            box.className = 'field-error';
            box.setAttribute('role', 'alert');
            field.appendChild(box);
        }
        box.textContent = message;
        box.hidden = !message;
        input.classList.toggle('is-invalid', !!message);
    }

    function check(input) {
        const state = input.validity;
        const message = state.valueMissing ? MESSAGES.valueMissing : (state.typeMismatch ? MESSAGES.typeMismatch : '');
        showError(input, message);
        return !message;
    }

    if (form) {
        const inputs = form.querySelectorAll('input[required]');
        form.addEventListener('submit', function (event) {
            let ok = true;
            inputs.forEach(function (input) { ok = check(input) && ok; });
            if (!ok) {
                event.preventDefault();
                form.querySelector('.is-invalid').focus();
            }
        });
        inputs.forEach(function (input) {
            input.addEventListener('input', function () {
                if (input.classList.contains('is-invalid')) {
                    check(input);
                }
            });
        });
    }

    document.querySelectorAll('[data-toggle-password]').forEach(function (button) {
        const field = document.getElementById(button.dataset.togglePassword);
        button.addEventListener('click', function () {
            const show = field.type === 'password';
            field.type = show ? 'text' : 'password';
            button.querySelector('i').className = show ? 'far fa-eye-slash' : 'far fa-eye';
            button.setAttribute('aria-label', show ? 'إخفاء كلمة المرور' : 'إظهار كلمة المرور');
        });
    });
});
