// Become an expert: live preview of the card while the member fills the form.
document.addEventListener('DOMContentLoaded', function () {
    const form = document.getElementById('applyForm');
    if (!form) {
        return; // a request is already pending, no form on the page
    }

    const fieldNames = {};
    form.querySelectorAll('#field option[value]').forEach(function (option) {
        if (option.value) {
            fieldNames[option.value] = option.textContent;
        }
    });

    const inputs = {
        name: document.getElementById('display_name'),
        headline: document.getElementById('headline'),
        field: document.getElementById('field'),
        years: document.getElementById('years_experience'),
        image: document.getElementById('image')
    };
    const preview = {
        name: document.getElementById('previewName'),
        initials: document.getElementById('previewInitials'),
        headline: document.getElementById('previewHeadline'),
        field: document.getElementById('previewField'),
        years: document.getElementById('previewYears'),
        image: document.getElementById('previewImage')
    };

    function initialsOf(name) {
        return name.trim().split(/\s+/).slice(0, 2).map(function (part) { return part.charAt(0); }).join('') || '؟';
    }

    function update() {
        const name = inputs.name.value.trim();
        preview.name.textContent = name || 'اسمك';
        preview.initials.textContent = initialsOf(name);
        preview.headline.textContent = inputs.headline.value.trim() || 'مسمّاك المهني';
        preview.field.textContent = fieldNames[inputs.field.value] || 'المجال';
        preview.years.textContent = inputs.years.value || '0';
    }

    ['input', 'change'].forEach(function (eventName) {
        form.addEventListener(eventName, update);
    });

    inputs.image.addEventListener('image:chosen', function (event) {
        preview.image.src = event.detail;
        preview.image.hidden = false;
        preview.initials.hidden = true;
    });
    inputs.image.addEventListener('image:cleared', function () {
        preview.image.hidden = true;
        preview.image.removeAttribute('src');
        preview.initials.hidden = false;
    });

    update();
});
