-- Коли бот надіслав гравцеві вітання в Telegram (identity/application/welcome.py).
-- NULL — не надсилав: старі акаунти вітання не отримують, бо воно йде лише при створенні акаунта.
ALTER TABLE users ADD COLUMN welcomed_at timestamptz;
