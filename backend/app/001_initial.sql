CREATE TABLE Sources (
    id INTEGER PRIMARY KEY NOT NULL,
    url TEXT NOT NULL UNIQUE CHECK (trim(url) <> ''),
    title TEXT NOT NULL CHECK (trim(title) <> ''),
    publisher TEXT NOT NULL CHECK (trim(publisher) <> ''),
    kind TEXT NOT NULL CHECK (trim(kind) <> ''),
    authority TEXT NOT NULL CHECK (authority IN ('official', 'directory', 'secondary', 'synthetic'))
);

CREATE TABLE SourceVersions (
    id INTEGER PRIMARY KEY NOT NULL,
    source INTEGER NOT NULL REFERENCES Sources(id),
    revision TEXT NOT NULL CHECK (trim(revision) <> ''),
    checked_at TEXT NOT NULL CHECK (julianday(checked_at) IS NOT NULL),
    published_on TEXT CHECK (published_on IS NULL OR date(published_on) IS NOT NULL),
    term TEXT,
    hash TEXT,
    language TEXT,
    format TEXT NOT NULL CHECK (trim(format) <> ''),
    UNIQUE (source, revision)
);

CREATE TRIGGER immutable_source_version
BEFORE UPDATE ON SourceVersions
BEGIN
    SELECT RAISE(ABORT, 'Kaynak değişikliği için yeni sürüm ekleyin.');
END;

CREATE TABLE UsageDecisions (
    id INTEGER PRIMARY KEY NOT NULL,
    version INTEGER NOT NULL REFERENCES SourceVersions(id),
    action TEXT NOT NULL CHECK (action IN ('acquire', 'store', 'index', 'send', 'display')),
    state TEXT NOT NULL CHECK (state IN ('pending', 'allowed', 'denied')),
    license TEXT,
    terms_url TEXT,
    decided_at TEXT NOT NULL CHECK (julianday(decided_at) IS NOT NULL),
    attribution TEXT,
    expires_at TEXT CHECK (expires_at IS NULL OR
        (julianday(expires_at) IS NOT NULL AND julianday(expires_at) >= julianday(decided_at))),
    UNIQUE (version, action, decided_at)
);

CREATE TABLE Records (
    id INTEGER PRIMARY KEY NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('country', 'city', 'university', 'domain')),
    stable_key TEXT NOT NULL CHECK (trim(stable_key) <> ''),
    origin TEXT NOT NULL CHECK (origin IN ('real', 'archive', 'synthetic')),
    state TEXT NOT NULL CHECK (state IN ('pending', 'verified', 'conflict', 'outdated')),
    UNIQUE (kind, stable_key, origin)
);

CREATE TABLE Evidence (
    id INTEGER PRIMARY KEY NOT NULL,
    record INTEGER NOT NULL REFERENCES Records(id),
    field TEXT NOT NULL CHECK (trim(field) <> ''),
    version INTEGER NOT NULL REFERENCES SourceVersions(id),
    locator TEXT NOT NULL CHECK (trim(locator) <> ''),
    scope TEXT NOT NULL CHECK (trim(scope) <> ''),
    term TEXT,
    status TEXT NOT NULL CHECK (status IN ('pending', 'verified', 'conflict', 'outdated')),
    reviewed_at TEXT CHECK (reviewed_at IS NULL OR julianday(reviewed_at) IS NOT NULL),
    reviewer_ref TEXT,
    review_reason TEXT,
    valid_until TEXT CHECK (valid_until IS NULL OR julianday(valid_until) IS NOT NULL),
    CHECK (status <> 'verified' OR (reviewed_at IS NOT NULL
        AND trim(coalesce(reviewer_ref, '')) <> ''
        AND trim(coalesce(review_reason, '')) <> '')),
    UNIQUE (record, field, version, locator, scope)
);

CREATE TABLE ExternalIds (
    id INTEGER PRIMARY KEY NOT NULL,
    record INTEGER NOT NULL REFERENCES Records(id),
    provider TEXT NOT NULL CHECK (trim(provider) <> ''),
    external_key TEXT NOT NULL CHECK (trim(external_key) <> ''),
    version INTEGER NOT NULL REFERENCES SourceVersions(id),
    UNIQUE (provider, external_key)
);

CREATE TABLE Countries (
    id INTEGER PRIMARY KEY NOT NULL REFERENCES Records(id),
    code TEXT NOT NULL UNIQUE CHECK (code GLOB '[A-Z][A-Z]'),
    name TEXT NOT NULL CHECK (trim(name) <> '')
);

CREATE TABLE Cities (
    id INTEGER PRIMARY KEY NOT NULL REFERENCES Records(id),
    country INTEGER NOT NULL REFERENCES Countries(id),
    name TEXT NOT NULL CHECK (trim(name) <> ''),
    region TEXT,
    place_key TEXT NOT NULL CHECK (trim(place_key) <> ''),
    UNIQUE (country, place_key)
);

CREATE TABLE Universities (
    id INTEGER PRIMARY KEY NOT NULL REFERENCES Records(id),
    country INTEGER NOT NULL REFERENCES Countries(id),
    name TEXT NOT NULL CHECK (trim(name) <> ''),
    homepage TEXT,
    tier TEXT NOT NULL DEFAULT 'basic' CHECK (tier = 'basic')
);

CREATE TABLE UniversityDomains (
    id INTEGER PRIMARY KEY NOT NULL REFERENCES Records(id),
    university INTEGER NOT NULL REFERENCES Universities(id),
    domain TEXT NOT NULL COLLATE NOCASE CHECK (trim(domain) <> ''),
    UNIQUE (university, domain)
);

CREATE INDEX evidence_version ON Evidence(version);
CREATE INDEX external_ids_record ON ExternalIds(record);
CREATE INDEX external_ids_version ON ExternalIds(version);
CREATE INDEX universities_country_name ON Universities(country, name);

PRAGMA user_version = 1;
