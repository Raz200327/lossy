-- Executed transactionally at startup, including on existing installations.
CREATE TABLE IF NOT EXISTS users (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    email text UNIQUE NOT NULL,
    password text NOT NULL,
    recovery text UNIQUE NOT NULL,
    topic text,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE TABLE IF NOT EXISTS credentials (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    digest text NOT NULL UNIQUE,
    name text NOT NULL,
    prefix text,
    created_at timestamptz DEFAULT now(),
    expires timestamptz,
    CHECK ((prefix IS NULL) = (expires IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS credentials_owner ON credentials(owner);
CREATE TABLE IF NOT EXISTS projects (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    owner uuid NOT NULL REFERENCES users ON DELETE CASCADE,
    name text NOT NULL,
    description text NOT NULL DEFAULT '',
    config jsonb NOT NULL DEFAULT '{}',
    alert jsonb,
    created_at timestamptz DEFAULT now(),
    UNIQUE(owner, name)
);
CREATE TABLE IF NOT EXISTS runs (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
    name text NOT NULL,
    status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','finished','failed','stopped')),
    config jsonb NOT NULL,
    summary jsonb NOT NULL DEFAULT '{"train":{},"test":{}}',
    created_at timestamptz DEFAULT now(),
    updated_at timestamptz DEFAULT now(),
    ended_at timestamptz,
    UNIQUE(project_id, id)
);
CREATE INDEX IF NOT EXISTS by_project ON runs(project_id,created_at DESC);
CREATE TABLE IF NOT EXISTS points (
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    phase text NOT NULL CHECK (phase IN ('train','test')),
    metric text NOT NULL,
    step bigint NOT NULL CHECK (step>=0),
    value double precision NOT NULL,
    logged_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    PRIMARY KEY(run_id,phase,metric,step)
);
CREATE TABLE IF NOT EXISTS alerts (
    id bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    run_id uuid NOT NULL REFERENCES runs ON DELETE CASCADE,
    phase text NOT NULL, metric text NOT NULL, mode text NOT NULL,
    step bigint NOT NULL, value double precision NOT NULL,
    created_at timestamptz DEFAULT now(),
    seen boolean NOT NULL DEFAULT false,
    delivery text NOT NULL DEFAULT 'in-app',
    attempts int NOT NULL DEFAULT 0,
    due timestamptz DEFAULT now()
);
CREATE INDEX IF NOT EXISTS alerts_run ON alerts(run_id,id DESC);
CREATE INDEX IF NOT EXISTS alerts_due ON alerts(due) WHERE delivery='pending';
CREATE TABLE IF NOT EXISTS weights (
    id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id uuid NOT NULL REFERENCES projects ON DELETE CASCADE,
    run_id uuid,
    name text NOT NULL, size bigint NOT NULL CHECK (size>0),
    sha256 text NOT NULL, received bigint NOT NULL DEFAULT 0,
    status text NOT NULL DEFAULT 'uploading' CHECK (status IN ('uploading','verifying','ready','failed')),
    created_at timestamptz DEFAULT now(), updated_at timestamptz DEFAULT now(),
    FOREIGN KEY(project_id,run_id) REFERENCES runs(project_id,id) ON DELETE CASCADE,
    UNIQUE NULLS NOT DISTINCT(project_id,run_id,name,sha256,size),
    CHECK (received BETWEEN 0 AND size)
);
-- The durable queue survives crashes between a committed cascade and unlink.
CREATE TABLE IF NOT EXISTS discarded (id uuid PRIMARY KEY);
CREATE OR REPLACE FUNCTION queue_unlink() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    INSERT INTO discarded VALUES (OLD.id) ON CONFLICT DO NOTHING;
    RETURN OLD;
END $$;
CREATE OR REPLACE TRIGGER discard_file AFTER DELETE ON weights
FOR EACH ROW EXECUTE FUNCTION queue_unlink();
