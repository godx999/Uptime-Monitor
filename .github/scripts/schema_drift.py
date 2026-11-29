#!/usr/bin/env python3
"""对比三方 schema：上游仓库 / 本地初始化脚本 / 线上 D1 实际结构"""
import json
import os
import re
import subprocess
import sys

TYPE_WORDS = {
    "TEXT", "INTEGER", "REAL", "BLOB", "NUMERIC", "DATETIME", "DATE",
    "BOOLEAN", "VARCHAR", "CHAR", "DECIMAL", "TIMESTAMP", "FLOAT", "DOUBLE",
}
SKIP_WORDS = {
    "PRIMARY", "UNIQUE", "CONSTRAINT", "FOREIGN", "CHECK", "INDEX",
    "DROP", "CREATE", "INSERT", "ALTER", "SELECT", "UPDATE", "DELETE", "--",
}
# 注意：不要放 "KEY"。settings 表的列名就叫 key，放进去会被误判成约束行。


def parse_schema(sql_text):
    """从 SQL 文本里抽出 {表名: [列名...]}"""
    tables = {}
    # 抓 CREATE TABLE xxx ( ... );
    for m in re.finditer(
        r"CREATE\s+TABLE\s+(?:IF\s+NOT\s+EXISTS\s+)?[`\"]?(\w+)[`\"]?\s*\((.*?)\)\s*;",
        sql_text,
        re.S | re.I,
    ):
        tname = m.group(1).lower()
        body = m.group(2)
        cols = []
        for raw_line in body.splitlines():
            line = raw_line.strip()
            if not line or line.startswith("--"):
                continue
            parts = line.split()
            if not parts:
                continue
            first = parts[0].strip('`"')
            if first.upper() in SKIP_WORDS:
                continue
            # 第二个 token 必须是类型关键字，否则不是列定义
            if len(parts) >= 2:
                second = parts[1].strip("(,").upper()
                if second not in TYPE_WORDS:
                    continue
            cols.append(first.lower())
        if cols:
            tables.setdefault(tname, [])
            for c in cols:
                if c not in tables[tname]:
                    tables[tname].append(c)
    return tables


def fetch_upstream(url):
    out = subprocess.run(
        ["curl", "-sSL", "--max-time", "30", url], capture_output=True, text=True
    )
    if out.returncode != 0 or "CREATE" not in out.stdout.upper():
        return None, f"下载失败: {out.stderr.strip()[:200]}"
    return out.stdout, None


def d1_query(sql, acct, tok, dbid):
    payload = json.dumps({"sql": sql})
    out = subprocess.run(
        [
            "curl", "-sS", "-X", "POST",
            f"https://api.cloudflare.com/client/v4/accounts/{acct}/d1/database/{dbid}/query",
            "-H", f"Authorization: Bearer {tok}",
            "-H", "Content-Type: application/json",
            "--data-binary", payload,
        ],
        capture_output=True, text=True,
    )
    try:
        data = json.loads(out.stdout)
    except Exception:
        return None, f"响应解析失败: {out.stdout[:200]}"
    if not data.get("success"):
        return None, f"D1 API 错误: {data.get('errors')}"
    res = data.get("result") or []
    if not res:
        return None, "空结果"
    return res[0].get("results", []), None


def main():
    acct = os.environ.get("CF_ACCOUNT", "")
    tok = os.environ.get("CF_TOKEN", "")
    dbid = os.environ.get("CF_DB", "")
    upstream_url = os.environ.get(
        "UPSTREAM_SCHEMA_URL",
        "https://raw.githubusercontent.com/nianshu2022/Uptime-Monitor/main/worker/schema.sql",
    )
    local_path = os.environ.get("LOCAL_SCHEMA", "worker/schema.init.sql")

    lines = []
    def p(s=""):
        print(s)
        lines.append(s)

    p("## Schema 漂移检查")
    p()

    # 1) 上游
    up_text, up_err = fetch_upstream(upstream_url)
    up = parse_schema(up_text) if up_text else {}
    if up_err:
        p(f"- 上游 schema：**获取失败** — {up_err}")
    else:
        p(f"- 上游 schema：{len(up)} 张表 `{sorted(up)}`")

    # 2) 本地
    try:
        with open(local_path, encoding="utf-8") as f:
            mine = parse_schema(f.read())
        p(f"- 本地 `{local_path}`：{len(mine)} 张表 `{sorted(mine)}`")
    except FileNotFoundError:
        mine = {}
        p(f"- 本地 `{local_path}`：**文件不存在**")

    # 3) 线上
    online = {}
    if acct and tok and dbid:
        rows, err = d1_query(
            "SELECT name, sql FROM sqlite_master WHERE type='table' "
            "AND name NOT LIKE 'sqlite_%' AND name NOT LIKE '_cf_%'",
            acct, tok, dbid,
        )
        if err:
            p(f"- 线上 D1：**查询失败** — {err}")
        else:
            for r in rows or []:
                if r.get("sql"):
                    parsed = parse_schema(r["sql"] + ";")
                    for t, c in parsed.items():
                        online[t] = c
            p(f"- 线上 D1：{len(online)} 张表 `{sorted(online)}`")
    else:
        p("- 线上 D1：未配置凭据，跳过")

    p()

    # 差异
    all_tables = sorted(set(up) | set(mine) | set(online))
    has_drift = False
    p("| 表 | 上游 | 本地脚本 | 线上 | 差异 |")
    p("|---|---|---|---|---|")
    for t in all_tables:
        u, m, o = up.get(t, []), mine.get(t, []), online.get(t, [])
        notes = []
        if up and not mine:
            notes.append("本地脚本缺该表")
        if up and online and not o:
            notes.append("线上缺该表")
        if u and m:
            miss_script = [c for c in u if c not in m]
            if miss_script:
                notes.append(f"脚本缺列: `{', '.join(miss_script)}`")
        if u and o:
            miss_online = [c for c in u if c not in o]
            if miss_online:
                notes.append(f"线上缺列: `{', '.join(miss_online)}`")
        if o and m:
            extra = [c for c in m if c not in o]
            if extra:
                notes.append(f"线上多出: `{', '.join(extra)}`")
        if notes:
            has_drift = True
        p(f"| {t} | {len(u) or '-'} | {len(m) or '-'} | {len(o) or '-'} | {'；'.join(notes) or '✓'} |")

    p()
    if has_drift:
        p("### 需要处理")
        p()
        p("有差异。把上游新增的列补进 `worker/schema.init.sql`，")
        p("然后手动触发 **CF Setup** workflow（幂等，不会清库）。")
        p("如果只是「线上缺列」，多等一会——`ensureMonitorsSchema()` 会自动补 `expected_codes` 和 `channel_ids`。")
    else:
        p("### 结果：三方一致 ✓")
        p()
        p("上游没有 schema 变更，不需要处理。")

    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")

    return 0


if __name__ == "__main__":
    sys.exit(main())
