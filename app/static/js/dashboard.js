const bookingsTable = document.getElementById("bookingsTable");
const errorMessage = document.getElementById("errorMessage");
const refreshBtn = document.getElementById("refreshBtn");

function getField(record, possibleNames) {
    for (const name of possibleNames) {
        if (record[name] !== undefined && record[name] !== null) {
            return record[name];
        }
    }

    return "—";
}

function formatDate(value) {
    if (!value || value === "—") return "—";

    const date = new Date(value);

    if (Number.isNaN(date.getTime())) {
        return String(value);
    }

    return date.toLocaleDateString("en-UG", {
        day: "2-digit",
        month: "short",
        year: "numeric"
    });
}

function createCell(value) {
    const cell = document.createElement("td");
    cell.textContent = String(value);
    return cell;
}

function createStatusCell(statusValue) {
    const cell = document.createElement("td");
    const badge = document.createElement("span");

    const status = String(statusValue || "unknown").toLowerCase();

    badge.className = "status status-" + status;
    badge.textContent = status;

    cell.appendChild(badge);
    return cell;
}

function displayBookings(bookings) {
    bookingsTable.replaceChildren();

    if (!bookings.length) {
        const row = document.createElement("tr");
        const cell = document.createElement("td");

        cell.colSpan = 6;
        cell.className = "empty-state";
        cell.textContent = "No bookings have been recorded yet.";

        row.appendChild(cell);
        bookingsTable.appendChild(row);
        return;
    }

    bookings.forEach(booking => {
        const row = document.createElement("tr");

        row.appendChild(createCell("#" + getField(booking, ["id"])));

        row.appendChild(createCell(getField(booking, [
            "visitor_name", "full_name", "name", "contact_name"
        ])));

        row.appendChild(createCell(getField(booking, [
            "phone", "phone_number", "email", "contact"
        ])));

        row.appendChild(createCell(formatDate(getField(booking, [
            "booking_date", "visit_date", "preferred_date"
        ]))));

        row.appendChild(createCell(getField(booking, [
            "number_of_people", "people_count", "guests",
            "number_of_guests"
        ])));

        row.appendChild(createStatusCell(
            getField(booking, ["status"])
        ));

        bookingsTable.appendChild(row);
    });
}

function displayPopularPages(pages) {
    const container = document.getElementById("overviewTopPages");
    container.replaceChildren();

    if (!pages || !pages.length) {
        container.textContent = "No page views recorded yet.";
        return;
    }

    pages.slice(0, 5).forEach(page => {
        const item = document.createElement("div");
        item.className = "simple-list-item";

        const url = document.createElement("span");
        url.textContent = page.page_url;

        const count = document.createElement("strong");
        count.textContent = Number(page.page_views).toLocaleString();

        item.append(url, count);
        container.appendChild(item);
    });
}

async function loadVisitorOverview() {
    const response = await fetch("/api/visitors/analytics");

    if (!response.ok) {
        throw new Error("Unable to load visitor analytics.");
    }

    const data = await response.json();
    const summary = data.summary;

    document.getElementById("totalVisitors").textContent =
        Number(summary.total_visitors || 0).toLocaleString();

    document.getElementById("weeklyVisitors").textContent =
        Number(summary.visitors_last_7_days || 0).toLocaleString();

    document.getElementById("returningVisitors").textContent =
        Number(summary.returning_visitors || 0).toLocaleString();

    document.getElementById("totalPageViews").textContent =
        Number(summary.total_page_views || 0).toLocaleString();

    displayPopularPages(data.top_pages);
}

async function loadBookingOverview() {
    const [summaryResponse, bookingsResponse] = await Promise.all([
        fetch("/api/dashboard/summary"),
        fetch("/api/bookings")
    ]);

    if (!summaryResponse.ok || !bookingsResponse.ok) {
        throw new Error("Unable to load booking data.");
    }

    const summary = await summaryResponse.json();
    const bookingData = await bookingsResponse.json();

    document.getElementById("totalBookings").textContent =
        summary.total_bookings;

    document.getElementById("pendingBookings").textContent =
        summary.pending_bookings;

    document.getElementById("confirmedBookings").textContent =
        summary.confirmed_bookings;

    document.getElementById("recordCount").textContent =
        bookingData.total_returned + " records";

    displayBookings(bookingData.bookings);
}

async function loadDashboard() {
    errorMessage.hidden = true;
    refreshBtn.disabled = true;
    refreshBtn.textContent = "Loading...";

    const results = await Promise.allSettled([
        loadVisitorOverview(),
        loadBookingOverview()
    ]);

    const failures = results.filter(result =>
        result.status === "rejected"
    );

    if (failures.length) {
        errorMessage.textContent =
            "Some dashboard information could not be loaded. Check your API permissions and database connection.";

        errorMessage.hidden = false;
        console.error(failures);
    }

    refreshBtn.disabled = false;
    refreshBtn.textContent = "↻ Refresh data";
}

refreshBtn.addEventListener("click", loadDashboard);

loadDashboard();