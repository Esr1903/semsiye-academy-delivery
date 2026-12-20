ALTER TABLE UsageDecisions RENAME TO PreviousDecisions;
CREATE TABLE UsageDecisions (
    id INTEGER PRIMARY KEY NOT NULL,
    version INTEGER NOT NULL REFERENCES SourceVersions(id),
    action TEXT NOT NULL CHECK (action IN ('acquire', 'store', 'index', 'send', 'display', 'rag')),
    state TEXT NOT NULL CHECK (state IN ('pending', 'allowed', 'denied')),
    license TEXT,
    terms_url TEXT,
    decided_at TEXT NOT NULL CHECK (julianday(decided_at) IS NOT NULL),
    attribution TEXT,
    expires_at TEXT CHECK (expires_at IS NULL OR
        (julianday(expires_at) IS NOT NULL AND julianday(expires_at) >= julianday(decided_at))),
    UNIQUE (version, action, decided_at)
);
INSERT INTO UsageDecisions
SELECT id, version, action, state, license, terms_url, decided_at, attribution, expires_at
FROM PreviousDecisions;
DROP TABLE PreviousDecisions;

CREATE TRIGGER immutable_source
BEFORE UPDATE ON Sources
BEGIN
    SELECT RAISE(ABORT, 'Kaynak kimliği değiştirilemez. Yeni kaynak ekleyin.');
END;

CREATE TRIGGER preserve_source
BEFORE DELETE ON Sources
BEGIN
    SELECT RAISE(ABORT, 'Kaynak geçmişi silinemez.');
END;

CREATE TRIGGER preserve_version
BEFORE DELETE ON SourceVersions
BEGIN
    SELECT RAISE(ABORT, 'Kaynak sürümü silinemez.');
END;

CREATE TRIGGER immutable_decision
BEFORE UPDATE ON UsageDecisions
BEGIN
    SELECT RAISE(ABORT, 'İzin değişikliği için yeni karar ekleyin.');
END;

CREATE TRIGGER preserve_decision
BEFORE DELETE ON UsageDecisions
BEGIN
    SELECT RAISE(ABORT, 'İzin geçmişi silinemez.');
END;

PRAGMA user_version = 2;
