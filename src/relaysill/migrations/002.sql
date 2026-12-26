ALTER TABLE sources ADD COLUMN adapter TEXT;
ALTER TABLE sources ADD COLUMN complete INTEGER NOT NULL DEFAULT 0;
ALTER TABLE sources ADD COLUMN anchor TEXT;
ALTER TABLE sources ADD COLUMN observed_at TEXT;
UPDATE sources SET observed_at=(SELECT MAX(effective) FROM observations WHERE source=sources.name);

CREATE TABLE case_evidence (
    case_id INTEGER NOT NULL,
    version INTEGER NOT NULL,
    receipt INTEGER NOT NULL REFERENCES observations(receipt),
    PRIMARY KEY (case_id, version),
    FOREIGN KEY (case_id,version) REFERENCES decisions(case_id,version)
) STRICT;
CREATE TABLE proposals (
    case_id INTEGER NOT NULL,
    version INTEGER NOT NULL,
    snapshot TEXT NOT NULL,
    PRIMARY KEY (case_id, version),
    FOREIGN KEY (case_id,version) REFERENCES decisions(case_id,version)
) STRICT;
CREATE INDEX case_register ON cases(status,id DESC);
