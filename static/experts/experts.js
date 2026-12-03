// Experts listing: filter cards by field chip and by free text.
// Starts from ?field=… and ?q=… so links from the home page land pre-filtered.
document.addEventListener('DOMContentLoaded', function () {
    const bar = document.querySelector('.filter-bar');
    const chips = document.querySelectorAll('.filter-chip');
    const search = document.getElementById('expertSearch');
    const columns = document.querySelectorAll('.expert-col');
    const noResults = document.getElementById('noResults');
    const resultsLine = document.getElementById('resultsLine');

    const params = new URLSearchParams(window.location.search);
    let field = bar.dataset.selected || 'all';
    search.value = params.get('q') || '';

    function normalize(text) {
        // Ignore Arabic letter variants so "أحمد" matches "احمد".
        return text.toLowerCase().replace(/[أإآ]/g, 'ا').replace(/ة/g, 'ه').replace(/ى/g, 'ي').trim();
    }

    function apply() {
        const query = normalize(search.value);
        let visible = 0;

        chips.forEach(function (chip) {
            chip.classList.toggle('active', chip.dataset.field === field);
        });
        columns.forEach(function (column) {
            const card = column.querySelector('.expert-card');
            const matchesField = field === 'all' || card.dataset.field === field;
            const matchesText = !query || normalize(card.dataset.search).includes(query);
            column.hidden = !(matchesField && matchesText);
            if (!column.hidden) {
                visible += 1;
            }
        });

        if (noResults) {
            noResults.hidden = visible > 0 || columns.length === 0;
        }
        if (resultsLine) {
            resultsLine.textContent = 'عرض ' + visible + ' من ' + columns.length + ' خبير';
        }
    }

    chips.forEach(function (chip) {
        chip.addEventListener('click', function () {
            field = chip.dataset.field;
            apply();
        });
    });
    search.addEventListener('input', apply);
    apply();
});
