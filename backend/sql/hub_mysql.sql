CREATE TABLE IF NOT EXISTS `__PREFIX__people` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `email` VARCHAR(255) NOT NULL,
  `name` VARCHAR(255) NOT NULL DEFAULT '',
  `is_admin` BIGINT NOT NULL DEFAULT 0,
  `disabled` BIGINT NOT NULL DEFAULT 0,
  `phone` VARCHAR(255) NOT NULL DEFAULT '',
  `profile_completed` BIGINT NOT NULL DEFAULT 0,
  PRIMARY KEY (`id`),
  UNIQUE KEY `idx_0` (`email`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__sessions` (
  `id` VARCHAR(255) NOT NULL,
  `csrf` VARCHAR(255) NOT NULL,
  `user_id` BIGINT,
  `expires` DOUBLE NOT NULL,
  `mode` VARCHAR(255) NOT NULL,
  PRIMARY KEY (`id`),
  FOREIGN KEY (`user_id`) REFERENCES `__PREFIX__people` (`id`),
  KEY `lookup_0` (`expires`),
  KEY `lookup_1` (`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__challenges` (
  `id` VARCHAR(255) NOT NULL,
  `sid` VARCHAR(255) NOT NULL,
  `email` VARCHAR(255) NOT NULL,
  `purpose` VARCHAR(255) NOT NULL,
  `code_hash` VARCHAR(255) NOT NULL,
  `expires` DOUBLE NOT NULL,
  `attempts` BIGINT DEFAULT 0,
  `used` BIGINT DEFAULT 0,
  `created` DOUBLE NOT NULL,
  PRIMARY KEY (`id`),
  KEY `lookup_0` (`expires`),
  KEY `lookup_1` (`sid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__rate_events` (
  `_rowid` BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  `bucket` VARCHAR(512) NOT NULL,
  `created` DOUBLE NOT NULL,
  KEY `idx_0` (`bucket`,`created`),
  KEY `lookup_0` (`created`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__grants` (
  `sid` VARCHAR(255) NOT NULL,
  `slug` VARCHAR(255) NOT NULL,
  `expires` DOUBLE NOT NULL,
  PRIMARY KEY (`sid`,`slug`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__projects` (
  `slug` VARCHAR(255) NOT NULL,
  `title` VARCHAR(255) NOT NULL,
  `description` LONGTEXT NOT NULL,
  `category` VARCHAR(255) NOT NULL,
  `completion_date` VARCHAR(255),
  `contributors` LONGTEXT NOT NULL DEFAULT ('[]'),
  `source_url` LONGTEXT,
  `source_public` BIGINT NOT NULL DEFAULT 0,
  `state` VARCHAR(255) NOT NULL DEFAULT 'active',
  PRIMARY KEY (`slug`),
  `_rowid` BIGINT NOT NULL AUTO_INCREMENT,
  UNIQUE KEY `sort_order` (`_rowid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__assignments` (
  `user_id` BIGINT NOT NULL,
  `slug` VARCHAR(255) NOT NULL,
  PRIMARY KEY (`user_id`,`slug`),
  FOREIGN KEY (`user_id`) REFERENCES `__PREFIX__people` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__settings` (
  `key` VARCHAR(255) NOT NULL,
  `value` LONGTEXT NOT NULL,
  PRIMARY KEY (`key`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__audit` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `at` DOUBLE NOT NULL,
  `actor` BIGINT,
  `action` VARCHAR(255) NOT NULL,
  `details` LONGTEXT NOT NULL,
  PRIMARY KEY (`id`),
  KEY `lookup_0` (`at`),
  KEY `lookup_1` (`actor`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__reports` (
  `id` VARCHAR(255) NOT NULL,
  `user_id` BIGINT NOT NULL,
  `slug` VARCHAR(255) NOT NULL,
  `title` VARCHAR(255) NOT NULL,
  `data` LONGTEXT NOT NULL,
  `created` DOUBLE NOT NULL,
  PRIMARY KEY (`id`),
  KEY `lookup_0` (`user_id`,`slug`,`created`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__captcha_tokens` (
  `hash` VARCHAR(255) NOT NULL,
  `created` DOUBLE NOT NULL,
  PRIMARY KEY (`hash`),
  KEY `lookup_0` (`created`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__collaborator_library` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `data` LONGTEXT NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__login_states` (
  `hash` VARCHAR(255) NOT NULL,
  `sid` VARCHAR(255) NOT NULL,
  `provider` VARCHAR(255) NOT NULL,
  `verifier` VARCHAR(255) NOT NULL,
  `expires` DOUBLE NOT NULL,
  PRIMARY KEY (`hash`),
  KEY `lookup_0` (`expires`),
  KEY `lookup_1` (`sid`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__social_identities` (
  `provider` VARCHAR(255) NOT NULL,
  `subject` VARCHAR(255) NOT NULL,
  `user_id` BIGINT NOT NULL,
  PRIMARY KEY (`provider`,`subject`),
  FOREIGN KEY (`user_id`) REFERENCES `__PREFIX__people` (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__github_frontends` (
  `slug` VARCHAR(255) NOT NULL,
  `repo` VARCHAR(255) NOT NULL,
  `sha` VARCHAR(255) NOT NULL,
  `html` LONGTEXT NOT NULL,
  `updated` DOUBLE NOT NULL,
  PRIMARY KEY (`slug`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__project_documents` (
  `slug` VARCHAR(255) NOT NULL,
  `user_id` BIGINT NOT NULL,
  `data` LONGTEXT NOT NULL,
  `updated` DOUBLE NOT NULL,
  PRIMARY KEY (`slug`,`user_id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__import_drafts` (
  `id` VARCHAR(255) NOT NULL,
  `owner` BIGINT NOT NULL,
  `expires` DOUBLE NOT NULL,
  `data` LONGTEXT NOT NULL,
  PRIMARY KEY (`id`),
  KEY `lookup_0` (`expires`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__import_versions` (
  `id` BIGINT NOT NULL AUTO_INCREMENT,
  `slug` VARCHAR(255) NOT NULL,
  `repo` VARCHAR(255) NOT NULL,
  `sha` VARCHAR(255) NOT NULL,
  `html` LONGTEXT NOT NULL,
  `title` VARCHAR(255) NOT NULL,
  `description` LONGTEXT NOT NULL,
  `created` DOUBLE NOT NULL,
  PRIMARY KEY (`id`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__import_ai_usage` (
  `_rowid` BIGINT NOT NULL AUTO_INCREMENT PRIMARY KEY,
  `owner` BIGINT NOT NULL,
  `at` DOUBLE NOT NULL,
  KEY `lookup_0` (`owner`,`at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__rate_buckets` (`bucket` VARCHAR(512) PRIMARY KEY) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;

CREATE TABLE IF NOT EXISTS `__PREFIX__meta` (`name` VARCHAR(100) PRIMARY KEY, `value` TEXT NOT NULL) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_bin;
