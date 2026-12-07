CREATE TABLE IF NOT EXISTS demo_snapshots (
    id uuid PRIMARY KEY,
    created_at timestamptz NOT NULL DEFAULT now(),
    stage smallint NOT NULL CHECK (stage BETWEEN 0 AND 2),
    answers jsonb NOT NULL,
    conclusion jsonb NOT NULL
);
