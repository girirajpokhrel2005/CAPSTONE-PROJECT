-- Database tables for accommodation, booking and user management.

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY,
    email TEXT UNIQUE,
    name TEXT,
    hash TEXT,
    role TEXT
);

CREATE TABLE IF NOT EXISTS rooms (
    id INTEGER PRIMARY KEY,
    name TEXT,
    location TEXT,
    type TEXT,
    price INTEGER,
    capacity INTEGER
);

CREATE TABLE IF NOT EXISTS rules (
    term TEXT PRIMARY KEY,
    capacity INTEGER,
    enabled INTEGER
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    user_id INTEGER REFERENCES users(id),
    room_id INTEGER REFERENCES rooms(id),
    term TEXT REFERENCES rules(term),
    status TEXT,
    expires REAL,
    ref TEXT UNIQUE
);

CREATE TABLE IF NOT EXISTS payments (
    id INTEGER PRIMARY KEY,
    booking_id INTEGER REFERENCES bookings(id),
    amount INTEGER,
    status TEXT
);

CREATE TABLE IF NOT EXISTS audit (
    id INTEGER PRIMARY KEY,
    message TEXT,
    created REAL
);

CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY,
    user_id INTEGER,
    message TEXT,
    created REAL
);