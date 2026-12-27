CREATE INDEX transactions_created_idx ON transactions(created_at);
CREATE FUNCTION immutable_record() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN RAISE EXCEPTION 'Financial history is immutable'; END $$;
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON journals
FOR EACH STATEMENT EXECUTE FUNCTION immutable_record();
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON entries
FOR EACH STATEMENT EXECUTE FUNCTION immutable_record();
CREATE TRIGGER immutable BEFORE UPDATE OR DELETE OR TRUNCATE ON audit
FOR EACH STATEMENT EXECUTE FUNCTION immutable_record();

CREATE FUNCTION journal_balanced() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE target uuid; n bigint; total numeric; tx transactions%ROWTYPE;
BEGIN
  IF TG_TABLE_NAME='journals' THEN target := NEW.id; ELSE target := NEW.journal_id; END IF;
  SELECT count(*), sum(CASE WHEN side='debit' THEN amount ELSE -amount END)
    INTO n,total FROM entries WHERE journal_id=target;
  IF n<>2 OR total<>0 THEN RAISE EXCEPTION 'Unbalanced journal'; END IF;
  SELECT t.* INTO tx FROM transactions t JOIN journals j ON j.transaction_id=t.id WHERE j.id=target;
  IF tx.status NOT IN ('completed','reversed') THEN RAISE EXCEPTION 'Unposted transaction journal'; END IF;
  IF EXISTS(SELECT 1 FROM entries WHERE journal_id=target AND amount<>tx.amount) THEN
    RAISE EXCEPTION 'Journal amount mismatch';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM entries e JOIN accounts a ON a.id=e.account_id
      WHERE e.journal_id=target AND e.side='debit' AND
      ((tx.sender_id IS NULL AND a.code='SIMULATION_CASH') OR
       (a.id=(SELECT account_id FROM wallets WHERE id=tx.sender_id)))) THEN
    RAISE EXCEPTION 'Invalid debit account';
  END IF;
  IF NOT EXISTS(SELECT 1 FROM entries e JOIN accounts a ON a.id=e.account_id
      WHERE e.journal_id=target AND e.side='credit' AND
      ((tx.receiver_id IS NULL AND a.code='SIMULATION_CASH') OR
       (a.id=(SELECT account_id FROM wallets WHERE id=tx.receiver_id)))) THEN
    RAISE EXCEPTION 'Invalid credit account';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER balanced AFTER INSERT ON entries DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION journal_balanced();
CREATE CONSTRAINT TRIGGER balanced AFTER INSERT ON journals DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION journal_balanced();

CREATE FUNCTION transaction_valid() RETURNS trigger LANGUAGE plpgsql AS $$
DECLARE t transactions%ROWTYPE; n bigint;
BEGIN
  SELECT * INTO t FROM transactions WHERE id=NEW.id;
  SELECT count(*) INTO n FROM journals WHERE transaction_id=t.id;
  IF t.status='pending' THEN RAISE EXCEPTION 'Pending transaction cannot commit'; END IF;
  IF (t.status='failed' AND n<>0) OR (t.status IN ('completed','reversed') AND n<>1) THEN
    RAISE EXCEPTION 'Invalid transaction posting';
  END IF;
  IF t.status='reversed' AND NOT EXISTS(SELECT 1 FROM transactions WHERE reversal_of=t.id AND status='completed') THEN
    RAISE EXCEPTION 'Missing compensating transaction';
  END IF;
  RETURN NULL;
END $$;
CREATE CONSTRAINT TRIGGER valid_transaction AFTER INSERT OR UPDATE ON transactions
DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION transaction_valid();

CREATE FUNCTION transaction_transition() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF TG_OP='DELETE' THEN RAISE EXCEPTION 'Transactions cannot be deleted'; END IF;
  IF OLD.status='pending' THEN RETURN NEW; END IF;
  IF OLD.status='completed' AND NEW.status='reversed'
     AND (to_jsonb(OLD)-'status')=(to_jsonb(NEW)-'status') THEN RETURN NEW; END IF;
  RAISE EXCEPTION 'Invalid transaction mutation';
END $$;
CREATE TRIGGER transition BEFORE UPDATE OR DELETE ON transactions
FOR EACH ROW EXECUTE FUNCTION transaction_transition();
