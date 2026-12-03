// Shared by the two expert forms (become_expert, add_expert):
// bio character counter and an early image type/size check (the server checks again).
document.addEventListener('DOMContentLoaded', function () {
    const MAX_BYTES = 5 * 1024 * 1024;
    const ALLOWED_TYPES = ['image/png', 'image/jpeg', 'image/gif', 'image/webp'];

    const bio = document.getElementById('bio');
    const bioCount = document.getElementById('bioCount');
    const image = document.getElementById('image');
    const uploadLabel = document.getElementById('uploadLabel');
    const imageError = document.getElementById('imageError');

    if (bio && bioCount) {
        const update = function () { bioCount.textContent = bio.value.length; };
        bio.addEventListener('input', update);
        update();
    }

    if (image) {
        image.addEventListener('change', function () {
            const file = image.files[0];
            imageError.hidden = true;
            uploadLabel.textContent = 'اختر صورة';
            if (!file) {
                image.dispatchEvent(new CustomEvent('image:cleared'));
                return;
            }
            let problem = '';
            if (!ALLOWED_TYPES.includes(file.type)) {
                problem = 'نوع الصورة غير مدعوم. الأنواع المسموح بها: PNG, JPG, GIF, WEBP.';
            } else if (file.size > MAX_BYTES) {
                problem = 'حجم الصورة يجب ألا يتجاوز 5 ميجابايت.';
            }
            if (problem) {
                image.value = '';
                imageError.textContent = problem;
                imageError.hidden = false;
                image.dispatchEvent(new CustomEvent('image:cleared'));
                return;
            }
            uploadLabel.textContent = file.name;
            image.dispatchEvent(new CustomEvent('image:chosen', { detail: URL.createObjectURL(file) }));
        });
    }
});
