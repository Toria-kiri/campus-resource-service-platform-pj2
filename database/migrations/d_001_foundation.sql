-- Owner: D resources (implemented by M1). INIT-003; D-02, D-R07.
-- SQLite only. No M1/M2/M3 business tables; forward-fix shared migrations.
CREATE TABLE d_rooms (
    room_id TEXT PRIMARY KEY NOT NULL,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    building TEXT NOT NULL,
    capacity INTEGER NOT NULL CHECK(capacity > 0),
    supports_personal INTEGER NOT NULL CHECK(supports_personal IN (0, 1)),
    supports_whole_room INTEGER NOT NULL CHECK(supports_whole_room IN (0, 1)),
    disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0, 1)),
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0, 1)),
    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1)
);
CREATE TABLE d_seats (
    seat_id TEXT PRIMARY KEY NOT NULL,
    room_id TEXT NOT NULL REFERENCES d_rooms(room_id),
    code TEXT NOT NULL,
    has_socket INTEGER NOT NULL CHECK(has_socket IN (0, 1)),
    disabled INTEGER NOT NULL DEFAULT 0 CHECK(disabled IN (0, 1)),
    archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0, 1)),
    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1),
    UNIQUE(room_id, code)
);
CREATE TABLE d_room_opening_windows (
    room_id TEXT PRIMARY KEY NOT NULL REFERENCES d_rooms(room_id),
    start_time TEXT NOT NULL,
    end_time TEXT NOT NULL,
    CHECK(start_time GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(start_time,1,2) <= '23'),
    CHECK(end_time GLOB '[0-2][0-9]:[0-5][0-9]' AND substr(end_time,1,2) <= '23'),
    CHECK(start_time < end_time)
);
CREATE TABLE d_reservation_policy (
    policy_id TEXT PRIMARY KEY NOT NULL CHECK(policy_id = 'M1'),
    max_hours INTEGER NOT NULL CHECK(max_hours >= 1),
    version INTEGER NOT NULL DEFAULT 1 CHECK(version >= 1)
);
