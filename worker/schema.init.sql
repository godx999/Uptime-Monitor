-- ============================================================
-- Uptime-Monitor 表结构（D1 控制台版）
-- 幂等设计：可重复执行，不会清库
-- 逐条粘贴到 D1 Console 执行，或用 --file 一次性跑
-- ============================================================

-- 【第 1 条】监控主表
CREATE TABLE IF NOT EXISTS monitors (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  name TEXT NOT NULL,
  url TEXT NOT NULL,
  method TEXT DEFAULT 'GET',
  request_headers TEXT,
  request_body TEXT,
  interval INTEGER DEFAULT 300,
  status TEXT DEFAULT 'UP',
  retry_count INTEGER DEFAULT 0,
  last_check DATETIME,
  keyword TEXT,
  user_agent TEXT,
  tags TEXT,
  domain_expiry TEXT,
  cert_expiry TEXT,
  check_info_status TEXT,
  paused INTEGER DEFAULT 0,
  check_ssl INTEGER DEFAULT 1,
  check_domain INTEGER DEFAULT 1,
  alert_silence_uptime INTEGER DEFAULT 24,
  alert_silence_ssl INTEGER DEFAULT 24,
  alert_silence_domain INTEGER DEFAULT 24,
  alert_error_rate INTEGER DEFAULT 0,
  last_alert_uptime TEXT,
  last_alert_ssl TEXT,
  last_alert_domain TEXT,
  expected_codes TEXT DEFAULT '200-299',
  channel_ids TEXT,
  sort_order INTEGER DEFAULT 0,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 【第 2 条】检测日志表
CREATE TABLE IF NOT EXISTS logs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  monitor_id INTEGER,
  status_code INTEGER,
  latency INTEGER,
  is_fail INTEGER DEFAULT 0,
  reason TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 【第 3 条】日志索引（三条一起执行）
CREATE INDEX IF NOT EXISTS idx_logs_monitor_created ON logs(monitor_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_logs_created ON logs(created_at);
CREATE INDEX IF NOT EXISTS idx_logs_fail_created ON logs(is_fail, created_at DESC);

-- 【第 4 条】通知渠道表
CREATE TABLE IF NOT EXISTS notification_channels (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  type TEXT NOT NULL,
  name TEXT NOT NULL,
  enabled INTEGER DEFAULT 1,
  config TEXT NOT NULL DEFAULT '{}',
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 【第 5 条】事件公告 / 计划维护表
CREATE TABLE IF NOT EXISTS incidents (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  title TEXT NOT NULL,
  description TEXT,
  severity TEXT DEFAULT 'info',
  status TEXT DEFAULT 'active',
  type TEXT DEFAULT 'incident',
  scheduled_start DATETIME,
  scheduled_end DATETIME,
  affected_monitors TEXT,
  created_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP,
  resolved_at DATETIME
);

-- 【第 6 条】系统配置表
CREATE TABLE IF NOT EXISTS settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL,
  updated_at DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- 【第 7 条】每日可用率汇总表
CREATE TABLE IF NOT EXISTS daily_uptime (
  monitor_id INTEGER NOT NULL,
  date TEXT NOT NULL,
  total_checks INTEGER DEFAULT 0,
  successful_checks INTEGER DEFAULT 0,
  avg_latency INTEGER DEFAULT 0,
  PRIMARY KEY (monitor_id, date)
);

-- 【第 8 条】其余索引
CREATE INDEX IF NOT EXISTS idx_monitors_paused ON monitors(paused, id);
CREATE INDEX IF NOT EXISTS idx_incidents_active ON incidents(type, status, scheduled_start, scheduled_end);

-- 【第 9 条】预置配置（四行一起执行）
INSERT OR IGNORE INTO settings (key, value) VALUES ('site_title', 'Uptime Monitor');
INSERT OR IGNORE INTO settings (key, value) VALUES ('site_description', '实时监控服务运行状态');
INSERT OR IGNORE INTO settings (key, value) VALUES ('site_logo_url', '');
INSERT OR IGNORE INTO settings (key, value) VALUES ('alert_template_down', '错误原因: {reason}');
INSERT OR IGNORE INTO settings (key, value) VALUES ('alert_template_up', '响应耗时: {latency}ms');
INSERT OR IGNORE INTO settings (key, value) VALUES ('alert_template_error_rate', '错误率告警：过去 5 分钟内错误率 {error_rate}%，超过阈值 {threshold}%');
INSERT OR IGNORE INTO settings (key, value) VALUES ('hide_public_url', '1');
