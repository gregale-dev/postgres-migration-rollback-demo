-- Expand-only migration: safe while the previous code release continues serving during canary/rollout.
ALTER TABLE orders
    ADD COLUMN IF NOT EXISTS fulfillment_note TEXT;
