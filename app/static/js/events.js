const searchInput = document.querySelector("#event-search");
const eventCards = document.querySelectorAll(".event-card");
const noSearchResults = document.querySelector("#search-empty");

if (searchInput && eventCards.length && noSearchResults) {
    searchInput.addEventListener("input", () => {
        const searchTerm = searchInput.value.trim().toLowerCase();
        let visibleCount = 0;

        eventCards.forEach((card) => {
            const matches = card.dataset.search.toLowerCase().includes(searchTerm);
            card.hidden = !matches;
            if (matches) {
                visibleCount += 1;
            }
        });

        noSearchResults.hidden = visibleCount > 0;
    });
}

document.querySelectorAll(".event-card__image, .event-details__image").forEach((image) => {
    image.addEventListener("error", () => {
        const fallbackImage = image.dataset.fallback;
        if (fallbackImage && image.src !== new URL(fallbackImage, window.location.href).href) {
            image.src = fallbackImage;
        }
    }, { once: true });
});
