const visitorError = document.getElementById("visitorError");
const refreshVisitorsBtn =
    document.getElementById("refreshVisitorsBtn");

function formatNumber(value) {
    return Number(value || 0).toLocaleString();
}

function addListItem(container, label, value) {
    const item = document.createElement("div");
    item.className = "simple-list-item";

    const name = document.createElement("span");
    name.textContent = label || "Unknown";

    const count = document.createElement("strong");
    count.textContent = formatNumber(value);

    item.append(name, count);
    container.appendChild(item);
}

function displayTopPages(pages) {
    const container = document.getElementById("topPages");
    container.replaceChildren();

    if (!pages.length) {
        container.textContent = "No page views recorded yet.";
        return;
    }

    pages.forEach(page => {
        addListItem(
            container,
            page.page_url,
            page.page_views
        );
    });
}

function displayDevices(devices) {
    const container = document.getElementById("deviceBreakdown");
    container.replaceChildren();

    if (!devices.length) {
        container.textContent = "No device information available.";
        return;
    }

    devices.forEach(device => {
        addListItem(
            container,
            device.device,
            device.sessions
        );
    });
}

function displaySources(sources) {
    const container = document.getElementById("trafficSources");
    container.replaceChildren();

    if (!sources.length) {
        container.textContent = "No traffic sources recorded yet.";
        return;
    }

    sources.forEach(source => {
        addListItem(
            container,
            source.source,
            source.sessions
        );
    });
}

function displayDailyActivity(daily) {
    const container = document.getElementById("dailyActivity");
    container.replaceChildren();

    if (!daily.length) {
        container.textContent =
            "No visitor activity recorded yet.";
        return;
    }

    const maximum = Math.max(
        ...daily.map(item => Number(item.visitors)),
        1
    );

    daily.forEach(item => {
        const row = document.createElement("div");
        row.className = "activity-row";

        const label = document.createElement("span");
        label.className = "activity-date";
        label.textContent = item.date;

        const track = document.createElement("div");
        track.className = "activity-track";

        const bar = document.createElement("div");
        bar.className = "activity-bar";

        const visitors = Number(item.visitors);
        const sessions = Number(item.sessions);

        bar.style.width =
            Math.max((visitors / maximum) * 100, visitors > 0 ? 2 : 0)
            + "%";

        track.appendChild(bar);

        const figures = document.createElement("div");
        figures.className = "activity-figures";

        const visitorCount = document.createElement("strong");
        visitorCount.textContent =
            formatNumber(visitors) + " visitors";

        const sessionCount = document.createElement("small");
        sessionCount.textContent =
            formatNumber(sessions) + " sessions";

        figures.append(visitorCount, sessionCount);
        row.append(label, track, figures);

        container.appendChild(row);
    });
}

async function loadVisitorsDashboard() {
    visitorError.hidden = true;
    refreshVisitorsBtn.disabled = true;
    refreshVisitorsBtn.textContent = "Loading...";

    try {
        const response = await fetch("/api/visitors/analytics");

        if (!response.ok) {
            throw new Error("Unable to retrieve visitor analytics.");
        }

        const data = await response.json();
        const summary = data.summary;

        document.getElementById("totalVisitors").textContent =
            formatNumber(summary.total_visitors);

        document.getElementById("weeklyVisitors").textContent =
            formatNumber(summary.visitors_last_7_days);
		const weeklyVisitors = Number(
			summary.visitors_last_7_days || 0
		);

		const weeklyReturning = Number(
			summary.weekly_returning_visitors || 0
		);

		const returnRate = weeklyVisitors > 0
			? (weeklyReturning / weeklyVisitors) * 100
			: 0;

		document.getElementById("returnRate").textContent =
			returnRate.toFixed(1) + "%";
        document.getElementById("returningVisitors").textContent =
            formatNumber(summary.returning_visitors);

        document.getElementById("totalPageViews").textContent =
            formatNumber(summary.total_page_views);

        document.getElementById("totalSessions").textContent =
            formatNumber(summary.total_sessions);

        displayDailyActivity(data.daily);
        displayTopPages(data.top_pages);
        displayDevices(data.devices);
        displaySources(data.sources);

    } catch (error) {
        visitorError.textContent =
            "Visitor analytics could not be loaded. Check the API and database connection.";

        visitorError.hidden = false;
        console.error(error);

    } finally {
        refreshVisitorsBtn.disabled = false;
        refreshVisitorsBtn.textContent = "↻ Refresh data";
    }
}

refreshVisitorsBtn.addEventListener(
    "click",
    loadVisitorsDashboard
);

loadVisitorsDashboard();