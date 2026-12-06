-- Migration 027: Projects and project-derived facts (Brief v18a)
-- Additive only: stores detailed project write-ups and links to approved facts.

CREATE TABLE IF NOT EXISTS projects (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    profile_id   TEXT    NOT NULL DEFAULT 'default',
    slug         TEXT    NOT NULL,
    title        TEXT    NOT NULL,
    status       TEXT    NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'archived')),
    role         TEXT    NOT NULL DEFAULT '',
    start        TEXT    NOT NULL DEFAULT '',
    end          TEXT    NOT NULL DEFAULT '',
    links        TEXT    NOT NULL DEFAULT '[]',
    stack        TEXT    NOT NULL DEFAULT '[]',
    one_liner    TEXT    NOT NULL DEFAULT '',
    detail_text  TEXT    NOT NULL DEFAULT '',
    priority     INTEGER NOT NULL DEFAULT 0 CHECK (priority BETWEEN 0 AND 3),
    flagship     INTEGER NOT NULL DEFAULT 0 CHECK (flagship IN (0, 1)),
    created_at   TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL,
    content_hash TEXT    NOT NULL,
    UNIQUE (profile_id, slug)
);

CREATE INDEX IF NOT EXISTS idx_projects_profile_status ON projects (profile_id, status);
CREATE INDEX IF NOT EXISTS idx_projects_slug ON projects (slug);

CREATE TABLE IF NOT EXISTS project_facts (
    project_id   INTEGER NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    fact_id      TEXT    NOT NULL,
    source_quote TEXT    NOT NULL,
    stale        INTEGER NOT NULL DEFAULT 0 CHECK (stale IN (0, 1)),
    created_at   TEXT    NOT NULL,
    updated_at   TEXT    NOT NULL,
    PRIMARY KEY (project_id, fact_id)
);

CREATE INDEX IF NOT EXISTS idx_project_facts_fact ON project_facts (fact_id);
CREATE INDEX IF NOT EXISTS idx_project_facts_project ON project_facts (project_id);
