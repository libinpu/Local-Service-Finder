-- Generated from app/models/models.py. Safe to re-generate with python scripts/export_schema.py.
CREATE DATABASE IF NOT EXISTS local_service_finder CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
USE local_service_finder;


CREATE TABLE categories (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	name VARCHAR(80) NOT NULL, 
	slug VARCHAR(90) NOT NULL, 
	description VARCHAR(300), 
	icon VARCHAR(60), 
	name_ml VARCHAR(120), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (name), 
	UNIQUE (slug)
)

;

CREATE INDEX ix_categories_created_at ON categories (created_at);

CREATE INDEX ix_categories_is_active ON categories (is_active);


CREATE TABLE users (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	full_name VARCHAR(120) NOT NULL, 
	email VARCHAR(255) NOT NULL, 
	phone VARCHAR(20), 
	password_hash VARCHAR(255) NOT NULL, 
	`role` ENUM('customer','provider','admin') NOT NULL, 
	is_active BOOL NOT NULL, 
	email_verified BOOL NOT NULL, 
	otp_hash VARCHAR(255), 
	otp_expires_at DATETIME, 
	otp_attempts SMALLINT NOT NULL, 
	otp_last_sent_at DATETIME, 
	locality VARCHAR(120), 
	city VARCHAR(120), 
	district VARCHAR(120), 
	latitude NUMERIC(10, 7), 
	longitude NUMERIC(10, 7), 
	location_accuracy FLOAT, 
	photo_path VARCHAR(255), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id)
)

;

CREATE INDEX ix_users_phone ON users (phone);

CREATE INDEX ix_users_role ON users (`role`);

CREATE INDEX ix_users_created_at ON users (created_at);

CREATE INDEX ix_users_email_verified ON users (email_verified);

CREATE INDEX ix_users_district ON users (district);

CREATE INDEX ix_users_is_active ON users (is_active);

CREATE INDEX ix_users_locality ON users (locality);

CREATE UNIQUE INDEX ix_users_email ON users (email);


CREATE TABLE audit_logs (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	admin_id INTEGER, 
	action VARCHAR(100) NOT NULL, 
	target_type VARCHAR(60) NOT NULL, 
	target_id INTEGER, 
	details VARCHAR(500), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(admin_id) REFERENCES users (id) ON DELETE SET NULL
)

;

CREATE INDEX ix_audit_logs_admin_id ON audit_logs (admin_id);

CREATE INDEX ix_audit_logs_created_at ON audit_logs (created_at);


CREATE TABLE customer_addresses (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	label VARCHAR(60) NOT NULL, 
	address VARCHAR(255) NOT NULL, 
	locality VARCHAR(120) NOT NULL, 
	latitude NUMERIC(10, 7), 
	longitude NUMERIC(10, 7), 
	location_accuracy FLOAT, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_customer_addresses_created_at ON customer_addresses (created_at);

CREATE INDEX ix_customer_addresses_user_id ON customer_addresses (user_id);


CREATE TABLE notifications (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	kind VARCHAR(50) NOT NULL, 
	title VARCHAR(160) NOT NULL, 
	message VARCHAR(500) NOT NULL, 
	target_url VARCHAR(255), 
	is_read BOOL NOT NULL, 
	read_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_notifications_user_id ON notifications (user_id);

CREATE INDEX ix_notifications_kind ON notifications (kind);

CREATE INDEX ix_notifications_is_read ON notifications (is_read);

CREATE INDEX ix_notifications_created_at ON notifications (created_at);


CREATE TABLE provider_profiles (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	user_id INTEGER NOT NULL, 
	category_id INTEGER NOT NULL, 
	headline VARCHAR(160) NOT NULL, 
	description TEXT NOT NULL, 
	photo_path VARCHAR(255), 
	experience_years SMALLINT NOT NULL, 
	price_min NUMERIC(10, 2), 
	price_max NUMERIC(10, 2), 
	address VARCHAR(255), 
	service_area VARCHAR(255) NOT NULL, 
	latitude NUMERIC(10, 7), 
	longitude NUMERIC(10, 7), 
	approval_status ENUM('pending','approved','rejected') NOT NULL, 
	approval_reason VARCHAR(500), 
	approved_at DATETIME, 
	is_available BOOL NOT NULL, 
	online_opt_in BOOL NOT NULL, 
	live_latitude NUMERIC(10, 7), 
	live_longitude NUMERIC(10, 7), 
	last_seen_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	UNIQUE (user_id), 
	FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE RESTRICT
)

;

CREATE INDEX ix_provider_profiles_category_id ON provider_profiles (category_id);

CREATE INDEX ix_provider_profiles_last_seen_at ON provider_profiles (last_seen_at);

CREATE INDEX ix_provider_profiles_is_available ON provider_profiles (is_available);

CREATE INDEX ix_provider_profiles_online_opt_in ON provider_profiles (online_opt_in);

CREATE INDEX ix_provider_profiles_created_at ON provider_profiles (created_at);

CREATE INDEX ix_provider_profiles_approval_status ON provider_profiles (approval_status);


CREATE TABLE availability (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	provider_id INTEGER NOT NULL, 
	weekday SMALLINT NOT NULL, 
	start_time TIME NOT NULL, 
	end_time TIME NOT NULL, 
	slot_minutes SMALLINT NOT NULL, 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_availability_provider_day_start UNIQUE (provider_id, weekday, start_time), 
	CONSTRAINT ck_availability_weekday CHECK (weekday >= 0 AND weekday <= 6), 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_availability_provider_id ON availability (provider_id);

CREATE INDEX ix_availability_created_at ON availability (created_at);


CREATE TABLE blocked_dates (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	provider_id INTEGER NOT NULL, 
	blocked_date DATE NOT NULL, 
	reason VARCHAR(180), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_blocked_provider_date UNIQUE (provider_id, blocked_date), 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_blocked_dates_created_at ON blocked_dates (created_at);

CREATE INDEX ix_blocked_dates_provider_id ON blocked_dates (provider_id);

CREATE INDEX ix_blocked_dates_is_active ON blocked_dates (is_active);

CREATE INDEX ix_blocked_dates_blocked_date ON blocked_dates (blocked_date);


CREATE TABLE enquiries (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	customer_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	subject VARCHAR(160) NOT NULL, 
	message TEXT NOT NULL, 
	provider_reply TEXT, 
	replied_at DATETIME, 
	status ENUM('open','replied','closed') NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE RESTRICT, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE RESTRICT
)

;

CREATE INDEX ix_enquiries_provider_id ON enquiries (provider_id);

CREATE INDEX ix_enquiries_customer_id ON enquiries (customer_id);

CREATE INDEX ix_enquiries_created_at ON enquiries (created_at);

CREATE INDEX ix_enquiries_status ON enquiries (status);


CREATE TABLE favorite_providers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	customer_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_favorite_customer_provider UNIQUE (customer_id, provider_id), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE CASCADE, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_favorite_providers_provider_id ON favorite_providers (provider_id);

CREATE INDEX ix_favorite_providers_customer_id ON favorite_providers (customer_id);

CREATE INDEX ix_favorite_providers_created_at ON favorite_providers (created_at);


CREATE TABLE provider_gallery_photos (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	provider_id INTEGER NOT NULL, 
	photo_path VARCHAR(255) NOT NULL, 
	caption VARCHAR(160), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_provider_gallery_photos_is_active ON provider_gallery_photos (is_active);

CREATE INDEX ix_provider_gallery_photos_provider_id ON provider_gallery_photos (provider_id);

CREATE INDEX ix_provider_gallery_photos_created_at ON provider_gallery_photos (created_at);


CREATE TABLE service_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	customer_id INTEGER NOT NULL, 
	category_id INTEGER NOT NULL, 
	description VARCHAR(2000) NOT NULL, 
	photo_path VARCHAR(255), 
	budget NUMERIC(10, 2), 
	locality VARCHAR(120) NOT NULL, 
	district VARCHAR(120), 
	latitude NUMERIC(10, 7) NOT NULL, 
	longitude NUMERIC(10, 7) NOT NULL, 
	service_address VARCHAR(500) NOT NULL, 
	radius_km SMALLINT NOT NULL, 
	status ENUM('open','confirmed','expired','cancelled') NOT NULL, 
	chosen_provider_id INTEGER, 
	expires_at DATETIME NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE RESTRICT, 
	FOREIGN KEY(category_id) REFERENCES categories (id) ON DELETE RESTRICT, 
	FOREIGN KEY(chosen_provider_id) REFERENCES provider_profiles (id) ON DELETE SET NULL
)

;

CREATE INDEX ix_service_requests_category_id ON service_requests (category_id);

CREATE INDEX ix_service_requests_district ON service_requests (district);

CREATE INDEX ix_service_requests_expires_at ON service_requests (expires_at);

CREATE INDEX ix_service_requests_created_at ON service_requests (created_at);

CREATE INDEX ix_service_requests_status ON service_requests (status);

CREATE INDEX ix_service_requests_customer_id ON service_requests (customer_id);

CREATE INDEX ix_service_requests_locality ON service_requests (locality);


CREATE TABLE services (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	provider_id INTEGER NOT NULL, 
	name VARCHAR(120) NOT NULL, 
	description VARCHAR(300), 
	price NUMERIC(10, 2), 
	price_unit VARCHAR(40), 
	is_active BOOL NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE CASCADE
)

;

CREATE INDEX ix_services_provider_id ON services (provider_id);

CREATE INDEX ix_services_created_at ON services (created_at);


CREATE TABLE bookings (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	customer_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	service_id INTEGER, 
	scheduled_start DATETIME NOT NULL, 
	scheduled_end DATETIME NOT NULL, 
	status ENUM('pending','accepted','rejected','completed','cancelled') NOT NULL, 
	customer_note TEXT, 
	service_address VARCHAR(500), 
	quoted_price NUMERIC(10, 2), 
	job_otp_hash VARCHAR(255), 
	job_otp_expires_at DATETIME, 
	job_otp_attempts SMALLINT NOT NULL, 
	job_started_at DATETIME, 
	job_verified_by INTEGER, 
	provider_sharing BOOL NOT NULL, 
	provider_live_latitude NUMERIC(10, 7), 
	provider_live_longitude NUMERIC(10, 7), 
	provider_live_updated_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_booking_positive_duration CHECK (scheduled_end > scheduled_start), 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE RESTRICT, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE RESTRICT, 
	FOREIGN KEY(service_id) REFERENCES services (id) ON DELETE SET NULL, 
	FOREIGN KEY(job_verified_by) REFERENCES users (id) ON DELETE SET NULL
)

;

CREATE INDEX ix_bookings_service_id ON bookings (service_id);

CREATE INDEX ix_bookings_status ON bookings (status);

CREATE INDEX ix_booking_provider_slot_status ON bookings (provider_id, scheduled_start, scheduled_end, status);

CREATE INDEX ix_bookings_customer_id ON bookings (customer_id);

CREATE INDEX ix_bookings_provider_id ON bookings (provider_id);

CREATE INDEX ix_bookings_scheduled_start ON bookings (scheduled_start);

CREATE INDEX ix_bookings_created_at ON bookings (created_at);


CREATE TABLE request_offers (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	request_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	distance_km NUMERIC(7, 3) NOT NULL, 
	status ENUM('pending','accepted','declined','chosen','not_chosen','expired') NOT NULL, 
	quote NUMERIC(10, 2), 
	arrival_minutes SMALLINT, 
	responded_at DATETIME, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT uq_request_offer_provider UNIQUE (request_id, provider_id), 
	FOREIGN KEY(request_id) REFERENCES service_requests (id) ON DELETE CASCADE, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE RESTRICT
)

;

CREATE INDEX ix_request_offers_provider_id ON request_offers (provider_id);

CREATE INDEX ix_request_offers_created_at ON request_offers (created_at);

CREATE INDEX ix_request_offers_status ON request_offers (status);

CREATE INDEX ix_request_offers_request_id ON request_offers (request_id);


CREATE TABLE reschedule_requests (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	booking_id INTEGER NOT NULL, 
	requested_by INTEGER NOT NULL, 
	scheduled_start DATETIME NOT NULL, 
	scheduled_end DATETIME NOT NULL, 
	status ENUM('pending','accepted','rejected','cancelled') NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(booking_id) REFERENCES bookings (id) ON DELETE CASCADE, 
	FOREIGN KEY(requested_by) REFERENCES users (id) ON DELETE RESTRICT
)

;

CREATE INDEX ix_reschedule_requests_created_at ON reschedule_requests (created_at);

CREATE INDEX ix_reschedule_requests_booking_id ON reschedule_requests (booking_id);


CREATE TABLE reviews (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	booking_id INTEGER NOT NULL, 
	customer_id INTEGER NOT NULL, 
	provider_id INTEGER NOT NULL, 
	rating SMALLINT NOT NULL, 
	body TEXT NOT NULL, 
	moderation_status ENUM('pending','approved','flagged','removed') NOT NULL, 
	flag_reason VARCHAR(500), 
	classifier_score NUMERIC(5, 4), 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	CONSTRAINT ck_review_rating CHECK (rating >= 1 AND rating <= 5), 
	FOREIGN KEY(booking_id) REFERENCES bookings (id) ON DELETE RESTRICT, 
	FOREIGN KEY(customer_id) REFERENCES users (id) ON DELETE RESTRICT, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE RESTRICT
)

;

CREATE INDEX ix_reviews_moderation_status ON reviews (moderation_status);

CREATE INDEX ix_reviews_provider_id ON reviews (provider_id);

CREATE INDEX ix_review_provider_moderation ON reviews (provider_id, moderation_status);

CREATE INDEX ix_reviews_created_at ON reviews (created_at);

CREATE UNIQUE INDEX ix_reviews_booking_id ON reviews (booking_id);

CREATE INDEX ix_reviews_customer_id ON reviews (customer_id);


CREATE TABLE reports (
	id INTEGER NOT NULL AUTO_INCREMENT, 
	reporter_id INTEGER NOT NULL, 
	provider_id INTEGER, 
	review_id INTEGER, 
	reason VARCHAR(500) NOT NULL, 
	status ENUM('open','reviewed','dismissed') NOT NULL, 
	created_at DATETIME NOT NULL, 
	updated_at DATETIME NOT NULL, 
	PRIMARY KEY (id), 
	FOREIGN KEY(reporter_id) REFERENCES users (id) ON DELETE RESTRICT, 
	FOREIGN KEY(provider_id) REFERENCES provider_profiles (id) ON DELETE SET NULL, 
	FOREIGN KEY(review_id) REFERENCES reviews (id) ON DELETE SET NULL
)

;

CREATE INDEX ix_reports_status ON reports (status);

CREATE INDEX ix_reports_created_at ON reports (created_at);

CREATE INDEX ix_reports_review_id ON reports (review_id);

CREATE INDEX ix_reports_reporter_id ON reports (reporter_id);

CREATE INDEX ix_reports_provider_id ON reports (provider_id);
