
document.addEventListener("DOMContentLoaded", () => {

    let incoming = false;
    let active = false;
    let currentPhone = "";

    const pages = document.querySelectorAll(".page");
    const navItems = document.querySelectorAll(".nav-item");

    // NAVIGATION

    function showPage(name) {
        pages.forEach(page => {
            page.classList.toggle("hidden", page.id !== name);
        });

        navItems.forEach(item => {
            item.classList.toggle(
                "active",
                item.dataset.page === name
            );
        });

        const titles = {
            overview: "Executive Overview",
            calls: "Incoming Calls",
            booking: "New Booking",
            bookings: "Bookings",
            history: "Call History",
            sms: "SMS Confirmation"
        };

        document.getElementById("page-title").textContent =
            titles[name] || "Executive Console";
    }

    navItems.forEach(item => {
        item.addEventListener("click", () => {
            showPage(item.dataset.page);
        });
    });

    document.querySelectorAll("[data-go]").forEach(button => {
        button.addEventListener("click", () => {
            showPage(button.dataset.go);
        });
    });


    // SIMULATED INCOMING CALL

    document.getElementById("simulate-call")
        .addEventListener("click", () => {

            if (incoming || active) return;

            incoming = true;
            currentPhone = "9876543210";

            document.getElementById("caller-number").textContent =
                currentPhone;

            document.getElementById("incoming-call")
                .classList.remove("hidden");
        });


    // ANSWER CALL

    document.getElementById("answer-call")
        .addEventListener("click", async () => {

            incoming = false;
            active = true;

            document.getElementById("incoming-call")
                .classList.add("hidden");

            document.getElementById("active-call")
                .classList.remove("hidden");

            document.getElementById("active-number")
                .textContent = currentPhone;

            document.querySelector('[name="phone"]').value =
                currentPhone;

            try {
                await fetch("/api/calls", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify({
                        phone: currentPhone,
                        name: "Unknown Farmer",
                        status: "In Progress"
                    })
                });

                loadStats();
                loadCalls();

            } catch (error) {
                console.error(error);
            }
        });


    // REJECT CALL

    document.getElementById("reject-call")
        .addEventListener("click", async () => {

            incoming = false;

            document.getElementById("incoming-call")
                .classList.add("hidden");

            await fetch("/api/calls", {
                method: "POST",
                headers: {
                    "Content-Type": "application/json"
                },
                body: JSON.stringify({
                    phone: currentPhone,
                    status: "Missed",
                    name: "Unknown Farmer"
                })
            });

            loadStats();
            loadCalls();
        });


    // END CALL

    document.getElementById("end-call")
        .addEventListener("click", () => {

            active = false;

            document.getElementById("active-call")
                .classList.add("hidden");

            loadCalls();
            loadStats();
        });


    // SAVE BOOKING

    document.getElementById("booking-form")
        .addEventListener("submit", async (event) => {

            event.preventDefault();

            const form = event.target;
            const data = Object.fromEntries(
                new FormData(form).entries()
            );

            data.acres = Number(data.acres);

            if (!/^[0-9]{10}$/.test(data.phone)) {
                alert("Enter a valid 10-digit mobile number.");
                return;
            }

            try {
                const response = await fetch("/api/bookings", {
                    method: "POST",
                    headers: {
                        "Content-Type": "application/json"
                    },
                    body: JSON.stringify(data)
                });

                const result = await response.json();

                if (!response.ok) {
                    throw new Error(result.error || "Booking failed");
                }

                alert("Booking saved successfully!");

                const sms =
                    `നമസ്കാരം ${data.name}, നിങ്ങളുടെ ${data.equipment} ബുക്കിംഗ് അഭ്യർത്ഥന ലഭിച്ചു. സ്ഥലം: ${data.village}. DhartiFlow.`;

                document.getElementById("sms-preview")
                    .textContent = sms;

                form.reset();

                showPage("bookings");
                loadBookings();
                loadStats();

            } catch (error) {
                alert(error.message);
            }
        });


    // LOAD BOOKINGS

    async function loadBookings() {
        const response = await fetch("/api/bookings");
        const bookings = await response.json();

        const tbody = document.getElementById("booking-table");
        const recent = document.getElementById("recent-bookings");

        tbody.innerHTML = "";

        bookings.forEach(booking => {
            const row = document.createElement("tr");

            [
                booking.name,
                booking.phone,
                booking.equipment,
                booking.village,
                booking.acres,
                booking.date,
                booking.status
            ].forEach(value => {
                const cell = document.createElement("td");
                cell.textContent = value;
                row.appendChild(cell);
            });

            tbody.appendChild(row);
        });

        recent.innerHTML = "";

        bookings.slice(0, 4).forEach(booking => {
            const item = document.createElement("p");
            item.textContent =
                `${booking.name} — ${booking.equipment} — ${booking.status}`;
            item.style.padding = "10px 0";
            recent.appendChild(item);
        });

        if (bookings.length === 0) {
            recent.textContent = "No bookings available yet.";
        }
    }


    // LOAD CALL HISTORY

    async function loadCalls() {
        const response = await fetch("/api/calls");
        const calls = await response.json();

        const container = document.getElementById("call-history");
        container.innerHTML = "";

        calls.forEach(call => {
            const item = document.createElement("div");
            item.style.padding = "15px";
            item.style.borderBottom = "1px solid #eee";

            item.textContent =
                `${call.name || "Unknown"} | ${call.phone} | ${call.status}`;

            container.appendChild(item);
        });
    }


    // SEARCH CALLS

    document.getElementById("call-search")
        .addEventListener("input", async event => {

            const response = await fetch("/api/calls");
            const calls = await response.json();

            const query = event.target.value.toLowerCase();

            const container = document.getElementById("call-history");
            container.innerHTML = "";

            calls.filter(call =>
                (call.name || "").toLowerCase().includes(query) ||
                (call.phone || "").includes(query)
            ).forEach(call => {
                const item = document.createElement("p");
                item.style.padding = "12px";
                item.textContent =
                    `${call.name} | ${call.phone} | ${call.status}`;
                container.appendChild(item);
            });
        });


    // LOAD STATISTICS

    async function loadStats() {
        const response = await fetch("/api/stats");
        const stats = await response.json();

        document.getElementById("total-calls").textContent =
            stats.total_calls;

        document.getElementById("missed-calls").textContent =
            stats.missed_calls;

        document.getElementById("total-bookings").textContent =
            stats.total_bookings;
    }


    // INITIAL DATA

    loadStats();
    loadBookings();
    loadCalls();

    showPage("overview");

});
