ALTER TABLE pick_stock ADD COLUMN IF NOT EXISTS quarantined boolean NOT NULL DEFAULT false;
