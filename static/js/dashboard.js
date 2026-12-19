
// ==========================================
// MAIL INTELLIGENCE DASHBOARD
// ==========================================

const $ = id => document.getElementById(id);

const timezone = "Africa/Lagos";

let current = "overview";
let version = 0;
let searchTimer;


// ==========================================
// SIDEBAR NAVIGATION
// ==========================================

const nav = [
    ["overview", "Overview"],
    ["emails", "All emails"],
    ["urgent", "Urgent emails"],
    ["important", "Important emails"],
    ["routine", "Routine emails"],
    ["reports", "Automated reports"],
    ["response", "Pending responses"],
    ["drafts", "Gmail drafts"],
    ["assistant", "AI assistant"],
    ["settings", "Settings"]
];


// ==========================================
// SECURITY: ESCAPE HTML CONTENT
// ==========================================

const esc = value => String(value ?? "").replace(
    /[&<>"']/g,
    c => ({
        "&": "&amp;",
        "<": "&lt;",
        ">": "&gt;",
        '"': "&quot;",
        "'": "&#39;"
    }[c])
);


// ==========================================
// DATE AND TIME
// ==========================================

function today() {

    const parts = Object.fromEntries(
        new Intl.DateTimeFormat("en-GB", {
            timeZone: timezone,
            year: "numeric",
            month: "2-digit",
            day: "2-digit"
        })
        .formatToParts(new Date())
        .map(x => [x.type, x.value])
    );

    return `${parts.year}-${parts.month}-${parts.day}`;
}


function dateTime(value) {

    return value
        ? new Date(value).toLocaleString("en-GB", {
            timeZone: timezone
        })
        : "Not specified";
}


// ==========================================
// FASTAPI REQUEST FUNCTION
// ==========================================

async function api(path, options = {}) {

    const response = await fetch(path, {
        credentials: "same-origin",
        cache: "no-store",
        ...options
    });

    // Redirect to login if session has expired
    if (response.status === 401) {

        location.assign("/login");

        throw new Error("Login required");
    }

    if (!response.ok) {

        throw new Error(
            `Request failed (${response.status})`
        );
    }

    return response.json();
}


// ==========================================
// DASHBOARD NOTIFICATION
// ==========================================

function notice(message, error = false) {

    $("notice").textContent = message;

    $("notice").className =
        `alert alert-${error ? "danger" : "info"} py-2 small`;
}


// ==========================================
// EMAIL PRIORITY
// ==========================================

function priority(value) {

    return ["urgent", "important", "routine"].includes(value)
        ? value
        : "unclassified";
}


// ==========================================
// GENERATE EMAIL TABLE
// ==========================================

function table(rows) {

    if (!rows.length) {

        return `
            <p class="muted py-4">
                No emails found.
            </p>
        `;
    }

    return `
        <div class="table-responsive">

            <table class="table mb-0">

                <thead>
                    <tr>
                        <th>Sender / Subject</th>
                        <th>Priority</th>
                        <th>Required action</th>
                        <th></th>
                    </tr>
                </thead>

                <tbody>

                    ${rows.map(e => `

                        <tr>

                            <td>

                                <strong>
                                    ${esc(e.subject)}
                                </strong>

                                <div class="muted">
                                    ${esc(e.sender_name || e.sender_email)}
                                </div>

                            </td>

                            <td>

                                <span class="pill ${priority(e.priority)}">
                                    ${priority(e.priority)}
                                </span>

                            </td>

                            <td>

                                ${esc(
                                    e.required_action ||
                                    e.summary ||
                                    "Not analysed"
                                )}

                                <div class="muted">
                                    ${esc(dateTime(e.deadline))}
                                </div>

                            </td>

                            <td>

                                <button
                                    class="btn btn-sm btn-outline-primary"
                                    data-email="${esc(e.email_id ?? e.id)}">

                                    View

                                </button>

                            </td>

                        </tr>

                    `).join("")}

                </tbody>

            </table>

        </div>
    `;
}


// ==========================================
// GENERATE AUTOMATED REPORTS
// ==========================================

function reportHTML(rows) {

    if (!rows.length) {

        return `
            <p class="muted py-3">
                No reports for this date.
            </p>
        `;
    }

    return rows.map(r => {

        const counts = [
            r.urgent_emails,
            r.important_emails,
            r.routine_emails
        ].map(n => Number(n) || 0);

        const total = counts.reduce(
            (a, b) => a + b, 0
        );

        const colors = [
            "#ef4444",
            "#f59e0b",
            "#60a5fa"
        ];

        return `

            <div class="border-bottom py-3">

                <div class="d-flex justify-content-between">

                    <strong>
                        ${esc(r.report_type)}
                        ·
                        ${esc(dateTime(r.period_end))}
                    </strong>

                    <span class="pill">
                        ${esc(r.status)}
                    </span>

                </div>

                <div class="muted my-2">

                    ${esc(dateTime(r.period_start))}
                    –
                    ${esc(dateTime(r.period_end))}

                    · ${esc(r.total_emails ?? 0)} emails

                </div>

                <div class="bar">

                    ${counts.map((n, i) => `

                        <span style="
                            width:${total ? n / total * 100 : 0}%;
                            background:${colors[i]};
                        "></span>

                    `).join("")}

                </div>

                <p class="muted mt-2">

                    ${counts[0]} urgent ·
                    ${counts[1]} important ·
                    ${counts[2]} routine

                </p>

                <p>
                    ${esc(r.summary || "")}
                </p>

                <button
                    class="btn btn-sm btn-outline-primary"
                    data-report="${esc(r.id)}">

                    View report

                </button>

            </div>

        `;

    }).join("");
}


// ==========================================
// DASHBOARD STATISTICS
// ==========================================

function metrics(data) {

    const values = [
        data.total_emails,
        data.urgent_emails,
        data.important_emails,
        data.routine_emails
    ].map(n => Number(n) || 0);

    const labels = [
        "Total emails",
        "Urgent",
        "Important",
        "Routine"
    ];

    const colors = [
        "#2563eb",
        "#dc2626",
        "#b7791f",
        "#16834b"
    ];

    $("metrics").innerHTML = labels.map((label, i) => `

        <div class="col-6 col-xl-3">

            <div class="panel">

                <div class="muted">
                    ${label}
                </div>

                <div class="metric" style="color:${colors[i]}">
                    ${values[i]}
                </div>

                <div class="muted">
                    Selected reporting day
                </div>

            </div>

        </div>

    `).join("");


    // Update priority distribution chart

    const donut = document.querySelector(".donut");

    const total = values.slice(1).reduce(
        (a, b) => a + b, 0
    );

    const urgentPercent = total
        ? values[1] / total * 100
        : 0;

    const importantPercent = total
        ? (values[1] + values[2]) / total * 100
        : 0;

    donut.style.background = total

        ? `conic-gradient(
            #ef4444 0 ${urgentPercent}%,
            #f59e0b ${urgentPercent}% ${importantPercent}%,
            #60a5fa ${importantPercent}% 100%
        )`

        : "#e2e8f0";


    donut.setAttribute(
        "aria-label",
        `${values[1]} urgent,
         ${values[2]} important,
         ${values[3]} routine`
    );


    // Update chart legend

    ["urgent", "important", "routine"].forEach((p, i) => {

        const element = donut.parentElement
            .nextElementSibling
            .querySelector("." + p);

        if (element) {

            element.textContent =
                `${p[0].toUpperCase() + p.slice(1)} ${values[i + 1]}`;
        }

    });
}


// ==========================================
// RENDER DASHBOARD PAGES
// ==========================================

async function render() {

    const token = ++version;

    const page = current;

    const day = encodeURIComponent(
        $("date").value || today()
    );

    try {

        // OVERVIEW PAGE

        if (page === "overview") {

            const data = await api(
                `/api/dashboard?report_date=${day}`
            );

            if (token !== version) return;

            metrics(data);

            $("reportPreview").innerHTML =
                reportHTML(data.reports || []);

            $("urgentPreview").innerHTML =
                table(data.urgent_preview || []);
        }


        // AUTOMATED REPORTS PAGE

        else if (page === "reports") {

            const data = await api(
                `/api/reports?report_date=${day}`
            );

            if (token !== version) return;

            $("reportList").innerHTML =
                reportHTML(data);
        }


        // EMAIL PAGES

     else if (["emails", "urgent", "important", "routine", "response"].includes(page)) {

    const p = $("priority").value;

    const q = $("search").value.toLowerCase();

    // Filter emails by selected date and priority

    const params = new URLSearchParams({

        priority: p,

        search: q,

        report_date: $("date").value || today(),

        response_required: page === "response",

        unresolved_only:
            page === "urgent" || page === "response",

        limit: 100,

        offset: 0

    });

    const path = `/api/emails?${params.toString()}`;

    // Retrieve emails from FastAPI

    const data = await api(path);

    if (token !== version) return;

    // Display emails on the dashboard

    $("emailList").innerHTML = table(data);

} 


        // GMAIL DRAFTS PAGE

        else if (page === "drafts") {

            const data = await api("/api/drafts");

            if (token !== version) return;

            $("draftList").innerHTML = data.length

                ? data.map(d => `

                    <div class="chat mb-3">

                        <strong>
                            ${esc(d.subject)}
                        </strong>

                        <p>
                            To: ${esc(d.recipient_email)}
                        </p>

                        <p style="white-space:pre-wrap">
                            ${esc(d.body)}
                        </p>

                    </div>

                `).join("")

                : `
                    <p class="muted">
                        No pending drafts.
                    </p>
                `;
        }


        // SETTINGS PAGE

        else if (page === "settings") {

            const data = await api("/api/settings");

            if (token !== version) return;

            const section = $("settings");

            section.querySelectorAll(".schedule")
                .forEach(e => e.remove());

            const schedule = document.createElement("div");

            schedule.className = "schedule my-3";

            schedule.textContent =
                `Configured API schedule: ${data.schedule.join(" · ")}
                 (${data.timezone})`;

            section.append(schedule);
        }


        if (token === version) {

            notice(
                "Connected to FastAPI. Report date filters " +
                "statistics and reports; email lists show mailbox history."
            );
        }

    } catch (error) {

        if (token === version) {

            notice(error.message, true);
        }
    }
}


// ==========================================
// DISPLAY SELECTED PAGE
// ==========================================

function show(page) {

    current = page;

    document.querySelectorAll(".view")
        .forEach(e => e.hidden = true);

    const filtered = [
        "urgent",
        "important",
        "routine",
        "response"
    ].includes(page);

    $(filtered ? "emails" : page).hidden = false;

    $("heading").textContent =
        nav.find(n => n[0] === page)[1];


    // Highlight active navigation

    document.querySelectorAll("#nav button")
        .forEach(button => {

            button.classList.toggle(
                "active",
                button.dataset.page === page
            );

        });


    // Set priority filter

    $("priority").value = [
        "urgent",
        "important",
        "routine"
    ].includes(page) ? page : "all";

    render();
}


// ==========================================
// VIEW INDIVIDUAL EMAIL DETAILS
// ==========================================

async function details(id) {

    try {

        const email = await api(
            `/api/emails/${encodeURIComponent(id)}`
        );

        $("detailTitle").textContent =
            email.subject || "(No subject)";

        $("detailBody").innerHTML = `

            <p>
                <strong>Sender:</strong>
                ${esc(email.sender_email)}
            </p>

            <p>
                <strong>Summary:</strong>
                ${esc(email.summary)}
            </p>

            <p>
                <strong>Required action:</strong>
                ${esc(email.required_action)}
            </p>

            <p>
                <strong>Deadline:</strong>
                ${esc(dateTime(email.deadline))}
            </p>

            <p>
                <strong>Reply required:</strong>
                ${email.requires_response ? "Yes" : "No"}
            </p>

            <hr>

            <p style="white-space:pre-wrap">
                ${esc(email.body || email.snippet)}
            </p>

            <div class="d-flex gap-2">

                <button
                    class="btn btn-outline-primary"
                    data-reply="${esc(id)}">

                    Create Gmail draft

                </button>

                ${email.is_resolved ? "" : `

                    <button
                        class="btn btn-outline-success"
                        data-resolve="${esc(id)}">

                        Mark resolved

                    </button>

                `}

            </div>

            <p id="detailStatus" class="mt-2"></p>

        `;

        bootstrap.Modal
            .getOrCreateInstance($("detail"))
            .show();

    } catch (error) {

        notice(error.message, true);
    }
}


// ==========================================
// VIEW INDIVIDUAL AUTOMATED REPORT
// ==========================================

async function reportDetails(id) {

    try {

        const report = await api(
            `/api/reports/${encodeURIComponent(id)}`
        );

        $("detailTitle").textContent =
            `${report.report_type} report`;

        $("detailBody").innerHTML = `

            <p>
                ${esc(report.summary)}
            </p>

            ${table(report.emails || [])}

        `;

        bootstrap.Modal
            .getOrCreateInstance($("detail"))
            .show();

    } catch (error) {

        notice(error.message, true);
    }
}


// ==========================================
// EMAIL ACTIONS
// ==========================================

document.addEventListener("click", async event => {

    const button = event.target.closest("button");

    if (!button) return;


    // View email

    if (button.dataset.email) {

        details(button.dataset.email);
    }


    // View report

    if (button.dataset.report) {

        reportDetails(button.dataset.report);
    }


    // Create draft or resolve email

    if (button.dataset.reply || button.dataset.resolve) {

        const reply = !!button.dataset.reply;

        const id =
            button.dataset.reply ||
            button.dataset.resolve;

        const confirmed = confirm(

            reply

                ? "Create a Gmail draft for manual review?"

                : "Mark this email resolved?"

        );

        if (!confirmed) return;

        button.disabled = true;

        try {

            const path =
                `/api/emails/${encodeURIComponent(id)}/` +
                `${reply ? "reply" : "resolve"}`;

            const options = reply

                ? {

                    method: "POST",

                    headers: {
                        "Content-Type": "application/json"
                    },

                    body: JSON.stringify({
                        instructions:
                            "Write a concise professional reply."
                    })

                }

                : {

                    method: "PATCH"

                };

            await api(path, options);

            $("detailStatus").textContent = reply

                ? "Draft created. Review and send manually in Gmail."

                : "Email resolved.";

            render();

        } catch (error) {

            $("detailStatus").textContent =
                error.message;

            button.disabled = false;
        }
    }

});


// ==========================================
// GENERATE SIDEBAR NAVIGATION
// ==========================================

$("nav").innerHTML = nav.map(([id, label]) => `

    <button class="nav-link" data-page="${id}">

        ${label}

    </button>

`).join("");


$("nav").addEventListener("click", event => {

    if (event.target.dataset.page) {

        show(event.target.dataset.page);
    }

});


// ==========================================
// AUTOMATIC DATE FILTER
// ==========================================

$("date").value = today();

$("date").addEventListener("change", render);

$("priority").addEventListener("change", render);


// ==========================================
// EMAIL SEARCH
// ==========================================

$("search").addEventListener("input", () => {

    clearTimeout(searchTimer);

    searchTimer = setTimeout(render, 300);

});


// ==========================================
// AI EMAIL ASSISTANT
// ==========================================

$("chatForm").addEventListener("submit", async event => {

    event.preventDefault();

    const button = event.target.querySelector("button");

    button.disabled = true;

    $("chatResult").textContent = "Working...";

    try {

        const data = await api("/api/chat", {

            method: "POST",

            headers: {
                "Content-Type": "application/json"
            },

            body: JSON.stringify({
                message: $("chatInput").value
            })

        });

        $("chatResult").textContent =

            typeof data.response === "string"

                ? data.response

                : JSON.stringify(data.response);

        $("chatResult").style.whiteSpace = "pre-wrap";

    } catch (error) {

        $("chatResult").textContent = error.message;

    } finally {

        button.disabled = false;
    }

});


// ==========================================
// UPDATE DASHBOARD LABELS
// ==========================================

const badge = document.querySelector("header .pill.blue");

if (badge) {

    badge.textContent = "Live data";
}


const chatIntro = document.querySelector("#assistant .chat");

if (chatIntro) {

    chatIntro.textContent =
        "Ask about emails, summaries or draft replies. " +
        "Replies are saved for manual review.";
}


const demoNote = document.querySelector(".desktop-note small");

if (demoNote) {

    demoNote.textContent = "Africa/Lagos";
}


// ==========================================
// AUTOMATIC DASHBOARD REFRESH
// ==========================================

let previousToday = today();

setInterval(() => {

    const nextToday = today();

    // Update date automatically at midnight
    // Preserve manually selected historical dates

    if (
        nextToday !== previousToday
        && $("date").value === previousToday
    ) {

        $("date").value = nextToday;
    }

    previousToday = nextToday;


    // Refresh dashboard every 60 seconds

    if (
        current !== "assistant"
        && current !== "settings"
    ) {

        render();
    }

}, 60000);

// ==========================================
// ANALYSE EMAILS FOR SELECTED DATE
// ==========================================

$("date").max = today();

$("analyseBtn").addEventListener("click", async function () {

    const selectedDate = $("date").value;

    const button = $("analyseBtn");

    const status = $("analysisStatus");


    // Validate selected date

    if (!selectedDate) {

        alert("Please select a date.");

        return;
    }

    if (selectedDate > today()) {

        alert("You cannot analyse a future date.");

        return;
    }


    // Disable controls during analysis

    button.disabled = true;

    $("date").disabled = true;

    button.innerHTML = `
        <span
            class="spinner-border spinner-border-sm"
            role="status">
        </span>

        Analysing...
    `;


    // Display progress

    status.hidden = false;

    status.className = "alert alert-info mt-3";

    status.textContent =
        `Extracting and analysing emails for ${selectedDate}. ` +
        "Please wait...";


    try {

        // Call FastAPI endpoint

        const data = await api(
            `/api/emails/analyse?selected_date=${
                encodeURIComponent(selectedDate)
            }`,
            {
                method: "POST"
            }
        );


        // Display successful result

        status.className = "alert alert-success mt-3";

        status.textContent =
            data.message +
            ` Total emails: ${data.report.total_emails}.`;


        // Refresh dashboard with latest results

        show("overview");


    } catch (error) {

        status.className = "alert alert-danger mt-3";

        status.textContent =
            `Analysis failed: ${error.message}`;

    } finally {

        button.disabled = false;

        $("date").disabled = false;

        button.textContent = "Analyse emails";

    }

});

// ==========================================
// INITIALISE DASHBOARD
// ==========================================

show("overview");
