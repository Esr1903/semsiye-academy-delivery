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
    scope TEXT NOT NULL CHECK (scope IN ('legacy','version','record','field','content')),
    record INTEGER REFERENCES Records(id),
    field TEXT,
    content_key TEXT,
    reviewer_ref TEXT,
    basis TEXT,
    CHECK (scope = 'legacy' OR
        (length(trim(coalesce(reviewer_ref,''))) > 0 AND length(trim(coalesce(basis,''))) > 0)),
    CHECK (
        (scope IN ('legacy','version') AND record IS NULL AND field IS NULL AND content_key IS NULL)
        OR (scope = 'record' AND record IS NOT NULL AND field IS NULL AND content_key IS NULL)
        OR (scope = 'field' AND record IS NOT NULL AND length(trim(coalesce(field,''))) > 0
            AND content_key IS NULL)
        OR (scope = 'content' AND record IS NULL AND field IS NULL
            AND length(trim(coalesce(content_key,''))) > 0)
    )
);

INSERT INTO UsageDecisions
SELECT id, version, action, state, license, terms_url, decided_at, attribution, expires_at,
       'legacy', NULL, NULL, NULL, NULL, NULL
FROM PreviousDecisions;
DROP TABLE PreviousDecisions;

CREATE UNIQUE INDEX decision_scope ON UsageDecisions(
    version, action, scope, coalesce(record,0), coalesce(field,''), coalesce(content_key,''), decided_at
);

CREATE TRIGGER reject_new_legacy
BEFORE INSERT ON UsageDecisions WHEN NEW.scope = 'legacy'
BEGIN
    SELECT RAISE(ABORT, 'Yeni karar açık kapsam gerektirir.');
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

ALTER TABLE Evidence ADD COLUMN valid_from TEXT
    CHECK (valid_from IS NULL OR julianday(valid_from) IS NOT NULL);
ALTER TABLE Evidence ADD COLUMN identity_version INTEGER REFERENCES SourceVersions(id)
    CHECK (identity_version IS NULL OR identity_version <> version);
ALTER TABLE Evidence ADD COLUMN institution_active INTEGER CHECK (institution_active IN (0,1));
ALTER TABLE Evidence ADD COLUMN access_ok INTEGER CHECK (access_ok IN (0,1));
ALTER TABLE Evidence ADD COLUMN observed_value TEXT;

PRAGMA user_version = 3;
