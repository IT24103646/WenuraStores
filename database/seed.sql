USE wenura_stores;

INSERT INTO users (username, full_name, email, role, password_hash, active)
VALUES
('admin', 'System Administrator', 'admin@wenura.com', 'ADMIN', 'scrypt:32768:8:1$yZhWmp6XY0LUlCNB$028fc2f068edebcd70ebb770dd9a625e398851068c321ca9fb1a66be2ea90989ef229bb35070cc3f012bb64814f2d4e4aadc7d177b91a5710d859297dca8d65a', 1),
('cashier', 'Cashier User', 'cashier@wenura.com', 'CASHIER', 'scrypt:32768:8:1$vlrw9T19CS6TP7MN$a9c899e0044ff56bd21e14e41e8362676ead29b6a13d912f0082f09702299f9154c21bb3ad3da4890c35512fea5782e36399b3474bfa1737511ba99ac686f294', 1)
ON DUPLICATE KEY UPDATE username = VALUES(username);

INSERT INTO categories (name, discount_percent, active) VALUES
('Biscuits', 10.00, 1),
('Beverages', 0.00, 1),
('Rice & Grains', 0.00, 1),
('Dairy', 0.00, 1),
('Snacks', 0.00, 1),
('Household', 0.00, 1),
('Personal Care', 0.00, 1)
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO products (product_name, barcode, category_id, buying_price, selling_price, current_stock, minimum_stock_level, unit, product_discount, expiry_date, active) VALUES
('Munchee Cream Cracker', '4791234567890', 1, 180.00, 300.00, 50, 10, 'packet', 15.00, NULL, 1),
('Milk 1L', '4799876543210', 4, 120.00, 210.00, 35, 8, 'bottle', 0.00, '2027-12-31', 1),
('Rice 5kg', '4791112223334', 3, 650.00, 980.00, 30, 10, 'bag', 0.00, NULL, 1),
('Sugar 1kg', '4793334445556', 3, 180.00, 260.00, 20, 5, 'kg', 0.00, NULL, 1),
('Tea 400g', '4795556667778', 3, 220.00, 380.00, 25, 8, 'packet', 0.00, NULL, 1),
('Soft Drink', '4798889990001', 2, 110.00, 210.00, 40, 10, 'bottle', 0.00, '2026-12-31', 1),
('Water Bottle', '4791231231234', 2, 40.00, 90.00, 60, 15, 'bottle', 0.00, NULL, 1),
('Soap', '4793213213213', 6, 110.00, 180.00, 18, 5, 'piece', 0.00, NULL, 1)
ON DUPLICATE KEY UPDATE product_name = VALUES(product_name);

INSERT INTO customers (name, phone, special_discount) VALUES
('Nimal', '0711111111', 5.00),
('Kasun', '0712222222', 3.00),
('Anusha', '0713333333', 2.00)
ON DUPLICATE KEY UPDATE name = VALUES(name);

INSERT INTO suppliers (supplier_name, phone, email, address) VALUES
('Ceylon Grocery PVT', '0112345678', 'sales@ceylongrocery.com', 'Colombo 03'),
('Fresh Stock Ltd', '0119876543', 'support@freshstock.lk', 'Kandy')
ON DUPLICATE KEY UPDATE supplier_name = VALUES(supplier_name);

INSERT INTO system_settings (key_name, value_text) VALUES
('shop_name', 'WENURA STORES'),
('shop_address', '123 Main Street, Colombo 03'),
('shop_phone', '+94 11 234 5678')
ON DUPLICATE KEY UPDATE value_text = VALUES(value_text);
