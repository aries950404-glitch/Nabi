document.querySelectorAll(".progress-fill").forEach(function(bar) {
    const progress = Number(bar.dataset.progress);
    const safeProgress = Number.isFinite(progress)
        ? Math.max(0, Math.min(100, progress))
        : 0;

    bar.style.width = safeProgress + "%";
});

const clearVisitForm = document.querySelector("[data-clear-visit]");

clearVisitForm?.addEventListener("submit", (event) => {
    if (!window.confirm("確定要取消下次回診提醒嗎？")) {
        event.preventDefault();
    }
});
