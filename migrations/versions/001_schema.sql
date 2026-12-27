CREATE TABLE users (
	id UUID NOT NULL,
	full_name VARCHAR(100) NOT NULL,
	email VARCHAR(254) NOT NULL,
	password_hash VARCHAR NOT NULL,
	role VARCHAR NOT NULL,
	is_active BOOLEAN NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	PRIMARY KEY (id),
	CHECK (role IN ('user','admin')),
	UNIQUE (email)
)

;

CREATE TABLE accounts (
	id UUID NOT NULL,
	code VARCHAR NOT NULL,
	name VARCHAR NOT NULL,
	type VARCHAR NOT NULL,
	currency VARCHAR NOT NULL,
	PRIMARY KEY (id),
	CHECK (type IN ('asset','liability')),
	CHECK (currency='INR'),
	UNIQUE (code)
)

;

CREATE TABLE wallets (
	id UUID NOT NULL,
	user_id UUID NOT NULL,
	account_id UUID NOT NULL,
	status VARCHAR NOT NULL,
	balance BIGINT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	PRIMARY KEY (id),
	CHECK (balance>=0),
	CHECK (status IN ('active','frozen')),
	UNIQUE (user_id),
	FOREIGN KEY(user_id) REFERENCES users (id),
	UNIQUE (account_id),
	FOREIGN KEY(account_id) REFERENCES accounts (id)
)

;

CREATE TABLE audit (
	id BIGSERIAL NOT NULL,
	actor_id UUID NOT NULL,
	action VARCHAR NOT NULL,
	entity_id UUID,
	details JSON NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	PRIMARY KEY (id),
	FOREIGN KEY(actor_id) REFERENCES users (id)
)

;

CREATE TABLE transactions (
	id UUID NOT NULL,
	actor_id UUID NOT NULL,
	sender_id UUID,
	receiver_id UUID,
	kind VARCHAR NOT NULL,
	amount BIGINT NOT NULL,
	currency VARCHAR NOT NULL,
	status VARCHAR NOT NULL,
	reference VARCHAR(200) NOT NULL,
	failure_reason VARCHAR,
	reversal_of UUID,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	completed_at TIMESTAMP WITH TIME ZONE,
	PRIMARY KEY (id),
	CHECK (amount>0),
	CHECK (currency='INR'),
	CHECK (kind IN ('deposit','withdraw','transfer','reversal')),
	CHECK (status IN ('pending','completed','failed','reversed')),
	CHECK (sender_id IS NULL OR receiver_id IS NULL OR sender_id<>receiver_id),
	FOREIGN KEY(actor_id) REFERENCES users (id),
	FOREIGN KEY(sender_id) REFERENCES wallets (id),
	FOREIGN KEY(receiver_id) REFERENCES wallets (id),
	UNIQUE (reversal_of),
	FOREIGN KEY(reversal_of) REFERENCES transactions (id)
)

;
CREATE INDEX ix_transactions_sender_id ON transactions (sender_id);
CREATE INDEX ix_transactions_receiver_id ON transactions (receiver_id);

CREATE TABLE journals (
	id UUID NOT NULL,
	transaction_id UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE DEFAULT clock_timestamp() NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (transaction_id),
	FOREIGN KEY(transaction_id) REFERENCES transactions (id)
)

;

CREATE TABLE idempotency (
	id UUID NOT NULL,
	actor_id UUID NOT NULL,
	key VARCHAR(100) NOT NULL,
	fingerprint VARCHAR(64) NOT NULL,
	transaction_id UUID NOT NULL,
	status_code BIGINT NOT NULL,
	response JSON NOT NULL,
	PRIMARY KEY (id),
	UNIQUE (actor_id, key),
	FOREIGN KEY(actor_id) REFERENCES users (id),
	FOREIGN KEY(transaction_id) REFERENCES transactions (id)
)

;

CREATE TABLE entries (
	id BIGSERIAL NOT NULL,
	journal_id UUID NOT NULL,
	account_id UUID NOT NULL,
	side VARCHAR NOT NULL,
	amount BIGINT NOT NULL,
	PRIMARY KEY (id),
	CHECK (side IN ('debit','credit')),
	CHECK (amount>0),
	FOREIGN KEY(journal_id) REFERENCES journals (id),
	FOREIGN KEY(account_id) REFERENCES accounts (id)
)

;
CREATE INDEX ix_entries_account_id ON entries (account_id);
CREATE INDEX ix_entries_journal_id ON entries (journal_id);
