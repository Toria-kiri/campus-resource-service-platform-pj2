-- D-03 / A08 / D18-D19. Follows d_007_room_codes. Keep no mail body or address.
CREATE TABLE d_notifications (
    notification_id TEXT PRIMARY KEY,
    module TEXT NOT NULL CHECK (module IN ('M1', 'M2', 'M3')),
    event_key TEXT NOT NULL,
    payload_digest TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('ACCEPTED', 'FAILED', 'DELIVERY_UNKNOWN')),
    attempts INTEGER NOT NULL CHECK (attempts IN (0, 1)),
    updated_at TEXT NOT NULL,
    UNIQUE (module, event_key)
);
CREATE TABLE d_notification_requests (
    module TEXT NOT NULL,
    request_key TEXT NOT NULL,
    event_key TEXT NOT NULL,
    PRIMARY KEY (module, request_key),
    FOREIGN KEY (module, event_key) REFERENCES d_notifications(module, event_key)
);
