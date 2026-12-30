CREATE TABLE IF NOT EXISTS product_catalog (
    product_id VARCHAR(64) PRIMARY KEY,
    name VARCHAR(255) NOT NULL,
    sku VARCHAR(128) NULL,
    slug VARCHAR(255) NULL,
    price DECIMAL(12,2) NOT NULL DEFAULT 0,
    status VARCHAR(32) NOT NULL DEFAULT 'ACTIVE',
    category_id VARCHAR(64) NULL,
    image_url TEXT NULL,
    updated_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS order_history (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    order_id VARCHAR(64) NOT NULL,
    user_id VARCHAR(64) NULL,
    product_id VARCHAR(64) NOT NULL,
    quantity INT NOT NULL DEFAULT 1,
    unit_price DECIMAL(12,2) NOT NULL DEFAULT 0,
    purchased_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_order_product (order_id, product_id),
    INDEX idx_order_history_user (user_id, purchased_at),
    INDEX idx_order_history_product (product_id, purchased_at),
    INDEX idx_order_history_order (order_id)
);

CREATE TABLE IF NOT EXISTS product_views (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(64) NULL,
    anonymous_id VARCHAR(128) NULL,
    product_id VARCHAR(64) NOT NULL,
    viewed_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_product_views_user (user_id, viewed_at),
    INDEX idx_product_views_anon (anonymous_id, viewed_at),
    INDEX idx_product_views_product (product_id, viewed_at)
);

CREATE TABLE IF NOT EXISTS recommendation_feedback (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    user_id VARCHAR(64) NULL,
    anonymous_id VARCHAR(128) NULL,
    product_id VARCHAR(64) NOT NULL,
    source VARCHAR(64) NOT NULL,
    action VARCHAR(32) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_reco_feedback_product (product_id, created_at),
    INDEX idx_reco_feedback_source (source, created_at)
);
