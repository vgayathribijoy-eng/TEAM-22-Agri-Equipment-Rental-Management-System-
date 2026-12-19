function toggleIncomingCalls(event) {
    if (event) {
        event.stopPropagation();
    }

    const submenu = document.getElementById("incomingSubmenu");
    const arrow = document.getElementById("incomingArrow");

    if (!submenu || !arrow) {
        return;
    }

    submenu.classList.toggle("show");
    arrow.textContent = submenu.classList.contains("show") ? "⌃" : "⌄";
}
