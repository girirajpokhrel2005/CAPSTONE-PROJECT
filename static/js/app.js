
/* NAPS Student Accommodation - frontend application */

const $ = id => document.getElementById(id);

const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;',
    '<':'&lt;',
    '>':'&gt;',
    '"':'&quot;',
    "'":'&#39;'
}[c]));

let state = {
    rooms: [],
    rules: [],
    bookings: [],
    notes: [],
    audit: []
};

let services = {};
let page = document.body.dataset.page;

function message(text, error = false) {
    const el = $('message');
    if (!el) return;

    el.className = 'alert ' +
        (error ? 'alert-danger' : 'alert-success');

    el.textContent = text;
}

async function api(action, data) {
    const r = await fetch('/api/' + action, {
        method: 'POST',
        headers: {'Content-Type': 'application/json'},
        body: JSON.stringify(data)
    });

    const j = await r.json();

    if (!r.ok) throw Error(j.error || 'Request failed');

    return j;
}

async function act(action, data) {
    try {
        await api(action, data);
        await refresh();

        message(
            ({
                hold: 'Your place is held for 15 minutes. Complete test payment from your dashboard.',
                cancel: 'Booking cancelled.'
            })[action] || 'Changes saved.'
        );

    } catch (e) {
        message(e.message, true);
    }
}

async function refresh() {
    const r = await fetch('/api/state');

    if (!r.ok) throw Error('Cannot load accommodation');

    state = await r.json();

    services = state.user
        ? await (await fetch('/api/services')).json()
        : {};

    const link = $('student-link');

    if (link && state.user) {
        link.href = state.user.role === 'student'
            ? '/student/dashboard'
            : '/admin/dashboard';
    }

    if (page === 'home') renderRooms();
    else if (page.endsWith('dashboard')) renderPortal();
}


// ==========================================
// ROOM PHOTOGRAPHS
// ==========================================

function fallback(type) {
    return {
        'Private room': '/static/images/private-room.jpg',
        'Shared room': '/static/images/shared-room.jpg',
        'Studio': '/static/images/studio-room.jpg'
    }[type] || '/static/images/residence.svg';
}

function getRoomImage(room) {
    return room.image
        ? '/static/uploads/rooms/' + encodeURIComponent(room.image)
        : fallback(room.type);
}


// ==========================================
// DISPLAY ROOMS
// ==========================================

function renderRooms() {
    const term = $('term').value;
    const rule = state.rules.find(r => r.term === term);
    const q = $('search').value.toLowerCase();
    const type = $('type').value;

    const rooms = state.rooms.filter(r =>
        (r.name + ' ' + r.location).toLowerCase().includes(q) &&
        (!type || r.type === type)
    );

    $('rooms').innerHTML = rooms.map(r => {
        const available = rule?.enabled
            ? Math.max(
                0,
                Math.min(
                    r.capacity - r.used[term],
                    rule.capacity - rule.used
                )
            )
            : 0;

        const img = getRoomImage(r);

        return `
        <div class="col-md-6 col-lg-4">
            <article class="room-card">

                <img
                    class="room-image"
                    src="${esc(img)}"
                    alt="${esc(r.type)} accommodation"
                    loading="lazy"
                    onerror="this.onerror=null;this.src='/static/images/residence.svg'"
                >

                <div class="room-body">

                    <span class="badge text-bg-light">
                        ${esc(r.type)}
                    </span>

                    <h3 class="mt-3">${esc(r.name)}</h3>

                    <p>${esc(r.location)}</p>

                    <p>
                        <strong>A$${Number(r.price).toFixed(2)}</strong>
                        / booking test amount
                    </p>

                    <p>
                        ${available} places available · ${esc(term)}
                    </p>

                    <button
                        class="btn btn-primary"
                        ${available ? '' : 'disabled'}
                        onclick="reserve(${Number(r.id)})">

                        ${state.user?.role === 'student'
                            ? 'Reserve a place'
                            : 'Student sign in to apply'}

                    </button>

                    <button
                        class="btn btn-link"
                        onclick="locationInfo(${Number(r.id)})">

                        Location

                    </button>

                    <div id="map-${Number(r.id)}"></div>

                </div>
            </article>
        </div>`;
    }).join('') || `
        <div class="empty-state">
            <h3>No rooms listed for this search</h3>
            <p>Try another room type or check again after staff publish accommodation.</p>
            <a href="/admin/login">Staff: manage accommodation →</a>
        </div>`;
}


// ==========================================
// STUDENT RESERVATION
// ==========================================

function reserve(id) {
    if (!state.user || state.user.role !== 'student') {
        location.assign('/student/login');
        return;
    }

    act('hold', {
        room: id,
        term: $('term').value
    });
}


// ==========================================
// GOOGLE MAPS
// ==========================================

function locationInfo(id) {
    const room = state.rooms.find(r => r.id === id);
    const el = $('map-' + id);

    if (!room || !el) return;

    el.replaceChildren();

    if (services.maps_key) {
        const f = document.createElement('iframe');

        f.title = 'Accommodation location';
        f.loading = 'lazy';
        f.referrerPolicy = 'strict-origin-when-cross-origin';

        f.src =
            'https://www.google.com/maps/embed/v1/place?key=' +
            encodeURIComponent(services.maps_key) +
            '&q=' + encodeURIComponent(room.location);

        el.append(f);

    } else {
        const a = document.createElement('a');

        a.href =
            'https://www.google.com/maps/search/?api=1&query=' +
            encodeURIComponent(room.location);

        a.textContent = 'Open location in Google Maps';
        a.target = '_blank';
        a.rel = 'noopener';

        el.append(a);
    }
}


// ==========================================
// FORM SUBMISSION
// ==========================================

function submitForm(e, action) {
    e.preventDefault();

    act(
        action,
        Object.fromEntries(new FormData(e.currentTarget))
    );
}


// ==========================================
// ADMIN ROOM MANAGEMENT
// ==========================================

function management(admin) {

    const rows = state.rooms.map(r => `
        <article class="admin-room">

            <div class="admin-room-preview">
                <img
                    src="${r.image
                        ? '/static/uploads/rooms/' + encodeURIComponent(r.image)
                        : fallback(r.type)}"
                    alt="${esc(r.name)}"
                    onerror="this.onerror=null;this.src='/static/images/residence.svg'"
                >
            </div>

            <div class="admin-room-fields">

                <h3>${esc(r.name)}</h3>

                <form onsubmit="saveRoom(event,${Number(r.id)})">

                    <div class="room-edit-grid">

                        <label>
                            Room name
                            <input class="form-control"
                                name="name"
                                required
                                value="${esc(r.name)}">
                        </label>

                        <label>
                            Location
                            <input class="form-control"
                                name="location"
                                required
                                value="${esc(r.location)}">
                        </label>

                        <label>
                            Room type
                            <select class="form-select" name="type">
                                <option ${r.type === 'Private room' ? 'selected' : ''}>Private room</option>
                                <option ${r.type === 'Shared room' ? 'selected' : ''}>Shared room</option>
                                <option ${r.type === 'Studio' ? 'selected' : ''}>Studio</option>
                            </select>
                        </label>

                        <label>
                            Price (AUD)
                            <input class="form-control"
                                type="number"
                                name="price"
                                min="1"
                                required
                                value="${Number(r.price)}">
                        </label>

                        <label>
                            Capacity
                            <input class="form-control"
                                type="number"
                                name="capacity"
                                min="1"
                                required
                                value="${Number(r.capacity)}">
                        </label>

                    </div>

                    <div class="room-admin-actions">

                        <button class="btn btn-primary btn-sm">
                            Save room details
                        </button>

                        <button
                            class="btn btn-outline-danger btn-sm"
                            type="button"
                            onclick="deleteRoom(${Number(r.id)})">

                            Delete room

                        </button>

                    </div>

                </form>

                <form
                    class="room-image-form"
                    onsubmit="uploadRoomImage(event,${Number(r.id)})">

                    <label>
                        Change room photograph

                        <input
                            class="form-control"
                            type="file"
                            name="image"
                            accept=".jpg,.jpeg,.png,.webp,image/jpeg,image/png,image/webp"
                            required>
                    </label>

                    <button class="btn btn-outline-primary btn-sm">
                        Upload photograph
                    </button>

                    <small>JPG, PNG or WEBP. Maximum 8 MB.</small>

                </form>

            </div>
        </article>
    `).join('');


    return `
    <section class="dash-card" id="manage-rooms">

        <h2>Manage accommodation</h2>

        <p class="muted">
            Add rooms, edit details and upload a separate photograph for each room.
        </p>

        <form
            class="add-room-form"
            onsubmit="submitForm(event,'add-room')">

            <div class="room-edit-grid">

                <label>
                    Room name
                    <input class="form-control"
                        name="name"
                        required
                        placeholder="Private Student Room">
                </label>

                <label>
                    Location
                    <input class="form-control"
                        name="location"
                        required
                        placeholder="Harris Park, NSW">
                </label>

                <label>
                    Room type
                    <select class="form-select" name="type">
                        <option>Private room</option>
                        <option>Shared room</option>
                        <option>Studio</option>
                    </select>
                </label>

                <label>
                    Price (AUD)
                    <input class="form-control"
                        type="number"
                        name="price"
                        min="1"
                        required>
                </label>

                <label>
                    Capacity
                    <input class="form-control"
                        type="number"
                        name="capacity"
                        min="1"
                        required>
                </label>

            </div>

            <button class="btn btn-primary mt-3">
                Add new room
            </button>

        </form>

        <div class="admin-room-list">
            ${rows || '<p>No rooms have been added yet.</p>'}
        </div>

    </section>

    ${admin ? `
        <section class="dash-card" id="rules">

            <h2>Trimester rules</h2>

            <p>Set maximum places and open bookings for each trimester.</p>

            ${state.rules.map(r => `
                <div class="rule-row">

                    <strong>${esc(r.term)}</strong>

                    <label for="rule-${r.term}">Limit</label>

                    <input
                        class="form-control"
                        id="rule-${r.term}"
                        type="number"
                        min="0"
                        value="${r.capacity}">

                    <span>${r.used} allocated</span>

                    <label>
                        <input
                            id="open-${r.term}"
                            type="checkbox"
                            ${r.enabled ? 'checked' : ''}>
                        Open
                    </label>

                    <button
                        class="btn btn-primary btn-sm"
                        onclick="act('rule',{
                            term:'${esc(r.term)}',
                            capacity:Number($('rule-${r.term}').value),
                            enabled:$('open-${r.term}').checked
                        })">

                        Save

                    </button>

                </div>
            `).join('')}

        </section>

        <section class="dash-card" id="audit">

            <h2>Activity log</h2>

            ${state.audit.map(a => `
                <div class="audit-line">
                    <small>
                        ${new Date(a.created * 1000).toLocaleString()}
                    </small>
                    <br>
                    ${esc(a.message)}
                </div>
            `).join('') || '<p>No activity recorded.</p>'}

        </section>
    ` : ''}
    `;
}


// ==========================================
// SAVE ROOM DETAILS
// ==========================================

async function saveRoom(e, id) {
    e.preventDefault();

    const d = Object.fromEntries(
        new FormData(e.currentTarget)
    );

    d.id = id;
    d.price = Number(d.price);
    d.capacity = Number(d.capacity);

    try {
        await api('edit-room', d);
        await refresh();
        message('Room details updated.');

    } catch (err) {
        message(err.message, true);
    }
}


// ==========================================
// DELETE ROOM
// ==========================================

async function deleteRoom(id) {

    if (!confirm('Delete this room? Rooms with booking history cannot be deleted.')) {
        return;
    }

    try {
        await api('delete-room', {id});
        await refresh();
        message('Room deleted.');

    } catch (e) {
        message(e.message, true);
    }
}


// ==========================================
// UPLOAD ROOM PHOTOGRAPH
// ==========================================

async function uploadRoomImage(e, id) {
    e.preventDefault();

    const input = e.currentTarget.querySelector('input[type=file]');

    if (!input.files.length) {
        return message('Choose an image first.', true);
    }

    const file = input.files[0];

    if (file.size > 8 * 1024 * 1024) {
        return message('Image must be smaller than 8 MB.', true);
    }

    const data = new FormData();
    data.append('image', file);

    try {
        const r = await fetch(`/api/rooms/${id}/image`, {
            method: 'POST',
            body: data
        });

        const j = await r.json();

        if (!r.ok) {
            throw Error(j.error || 'Upload failed');
        }

        await refresh();
        message('Room photograph uploaded successfully.');

    } catch (err) {
        message(err.message, true);
    }
}


// ==========================================
// DASHBOARD
// ==========================================

function renderPortal() {

    const u = state.user;

    if (!u) {
        location.assign(
            page === 'admin-dashboard'
                ? '/admin/login'
                : '/student/login'
        );
        return;
    }

    const admin = u.role === 'admin';
    const staff = admin || u.role === 'staff';

    const confirmed = state.bookings.filter(
        b => b.status === 'confirmed'
    ).length;

    const held = state.bookings.filter(
        b => b.status === 'held'
    ).length;

    const metrics = staff
        ? [
            ['Rooms', state.rooms.length],
            ['Confirmed reservations', confirmed],
            ['Active holds', held]
        ]
        : [
            ['My reservations', state.bookings.length],
            ['Confirmed bookings', confirmed],
            ['Active holds', held]
        ];

    $('dashboard').innerHTML = `
        <div class="metrics">
            ${metrics.map(([l,n]) => `
                <div class="metric">
                    <span>${l}</span>
                    <strong>${n}</strong>
                </div>
            `).join('')}
        </div>

        ${staff ? '' : `
            <a class="btn btn-primary" href="/#accommodation">
                Find accommodation →
            </a>
        `}

        <section class="dash-card" id="reservations">

            <h2>${staff ? 'All reservations' : 'My reservations'}</h2>

            <div class="table-responsive">

                <table class="table align-middle">

                    <thead>
                        <tr>
                            <th>Reference</th>
                            <th>Room</th>
                            <th>Trimester</th>
                            <th>Status</th>
                            <th>Actions</th>
                        </tr>
                    </thead>

                    <tbody>

                        ${state.bookings.map(b => `
                            <tr>

                                <td>
                                    ${esc(b.ref)}
                                    ${staff ? '<br>' + esc(b.student) : ''}
                                </td>

                                <td>${esc(b.room)}</td>
                                <td>${esc(b.term)}</td>

                                <td>
                                    <span class="status-tag status-${esc(b.status)}">
                                        ${esc(b.status)}
                                    </span>
                                </td>

                                <td>
                                    ${!staff && b.status === 'held'
                                        ? `<button class="btn btn-primary btn-sm"
                                            onclick="checkout(${Number(b.id)})">
                                            Test payment
                                           </button>`
                                        : ''
                                    }

                                    ${['held','confirmed'].includes(b.status)
                                        ? `<button class="btn btn-outline-danger btn-sm"
                                            onclick="if(confirm('Cancel this reservation?'))act('cancel',{id:${Number(b.id)}})">
                                            Cancel
                                           </button>`
                                        : ''
                                    }
                                </td>

                            </tr>
                        `).join('') || `
                            <tr>
                                <td colspan="5">No reservations yet.</td>
                            </tr>
                        `}

                    </tbody>

                </table>

            </div>

        </section>

        ${staff
            ? management(admin)
            : `
                <section class="dash-card" id="notifications">
                    <h2>Notifications</h2>

                    ${state.notes.map(n => `<p>${esc(n.message)}</p>`).join('') || '<p>No notifications.</p>'}

                    <button class="btn btn-outline-secondary"
                        onclick="act('email-test',{})">
                        Send test confirmation email
                    </button>
                </section>
            `
        }

        <section class="dash-card">

            <h2>Connected services</h2>

            <p>
                Maps: ${services.maps_key ? 'Configured' : 'Map link only'}
                · Email: ${services.email_enabled ? 'Configured' : 'Not configured'}
                · Test payments: ${services.payment_enabled ? 'Configured' : 'Not configured'}
            </p>

            <button class="btn btn-outline-secondary"
                onclick="weather()">
                Check Sydney weather
            </button>

            <p id="weather" class="mt-2"></p>

        </section>
    `;
}


// ==========================================
// PAYMENT
// ==========================================

async function checkout(id) {
    try {
        const j = await api('checkout', {id});
        location.assign(j.url);

    } catch (e) {
        message(e.message, true);
    }
}


// ==========================================
// WEATHER
// ==========================================

async function weather() {
    try {
        const r = await fetch('/api/weather');
        const j = await r.json();

        $('weather').textContent = r.ok
            ? `${j.temp} °C · ${j.description}`
            : j.error;

    } catch (e) {
        message(e.message, true);
    }
}


// ==========================================
// PAGE INITIALISATION
// ==========================================

if (page === 'home') {

    ['search','term','type'].forEach(id => {
        $(id).addEventListener('input', renderRooms);
    });

    document.querySelectorAll('[data-filter]').forEach(a => {
        a.addEventListener('click', () => {
            $('type').value = a.dataset.filter;
            renderRooms();
        });
    });

    refresh().catch(e => message(e.message, true));

}

else if (page.endsWith('dashboard')) {

    $('logout').addEventListener('click', async () => {
        try {
            await api('logout', {});
            location.assign('/');

        } catch (e) {
            message(e.message, true);
        }
    });

    refresh().catch(e => message(e.message, true));

}

else if ($('auth-form')) {

    $('auth-form').addEventListener('submit', async e => {

        e.preventDefault();

        const form = e.currentTarget;
        const button = form.querySelector('button');

        button.disabled = true;

        try {
            const d = Object.fromEntries(new FormData(form));

            if (page === 'student-register') {
                await api('register', d);
                location.assign('/student/login?registered=1');

            } else {
                d.portal = page === 'admin-login'
                    ? 'admin'
                    : 'student';

                const j = await api('login', d);

                location.assign(
                    j.role === 'student'
                        ? '/student/dashboard'
                        : '/admin/dashboard'
                );
            }

        } catch (err) {
            message(err.message, true);
            button.disabled = false;
        }
    });

    if (new URLSearchParams(location.search).has('registered')) {
        message('Account created. Sign in to continue.');
    }
}
