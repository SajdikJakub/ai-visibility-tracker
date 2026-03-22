import argparse
import json
import re
import sqlite3
import time
from datetime import datetime, timezone
from urllib.parse import urlparse

import pandas as pd
from openai import OpenAI

from config import (
    CLIENT_BRAND_TERMS,
    CLIENT_DOMAIN,
    COMPETITORS,
    DB_PATH,
    MODEL,
    OPENAI_API_KEY,
    PROMPTS_CSV_PATH,
)


URL_REGEX = re.compile(r"https?://[^\s)>\],]+", re.IGNORECASE)
DOMAIN_REGEX = re.compile(
    r"\b(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,}\b", re.IGNORECASE
)


def normalize_domain(value: str) -> str:
    text = value.strip().lower().rstrip(".,);:!?]>\"'")
    if not text:
        return ""
    if "://" not in text:
        text = "http://" + text
    parsed = urlparse(text)
    domain = parsed.netloc or parsed.path
    domain = domain.lower().strip()
    if domain.startswith("www."):
        domain = domain[4:]
    domain = domain.split("/")[0]
    domain = domain.split(":")[0]
    return domain


def extract_urls(text: str) -> list[str]:
    return sorted(set(URL_REGEX.findall(text or "")))


def extract_domains_from_text(text: str) -> list[str]:
    return sorted(set(DOMAIN_REGEX.findall(text or "")))


def contains_term(text_lower: str, term: str) -> bool:
    clean = term.strip().lower()
    if not clean:
        return False
    return clean in text_lower


def detect_mentions_and_citations(response_text: str) -> dict:
    response_text = response_text or ""
    response_lower = response_text.lower()

    urls = extract_urls(response_text)
    domains_in_text = extract_domains_from_text(response_text)

    cited_domains = {normalize_domain(x) for x in urls + domains_in_text if x.strip()}
    cited_domains = {x for x in cited_domains if x}

    client_domain_norm = normalize_domain(CLIENT_DOMAIN)
    client_terms = [client_domain_norm] + [x.lower() for x in CLIENT_BRAND_TERMS]
    client_terms = [x for x in client_terms if x]
    client_terms_matched = sorted([term for term in client_terms if contains_term(response_lower, term)])

    client_cited = int(client_domain_norm in cited_domains)
    client_mentioned = int(len(client_terms_matched) > 0)

    competitor_cited_domains = []
    competitor_mentioned_brands = []
    competitor_term_matches = {}

    for comp in COMPETITORS:
        comp_domain_norm = normalize_domain(comp.get("domain", ""))
        comp_name = comp.get("name", comp_domain_norm)
        comp_terms = [comp_domain_norm] + [x.lower() for x in comp.get("brand_terms", [])]
        comp_terms = [x for x in comp_terms if x]
        matched_terms = sorted([term for term in comp_terms if contains_term(response_lower, term)])

        if comp_domain_norm and comp_domain_norm in cited_domains:
            competitor_cited_domains.append(comp_domain_norm)

        if matched_terms:
            competitor_mentioned_brands.append(comp_name)
            competitor_term_matches[comp_name] = matched_terms

    competitor_cited_domains = sorted(set(competitor_cited_domains))
    competitor_mentioned_brands = sorted(set(competitor_mentioned_brands))

    mention_reason = "No client brand/domain term detected in plain text."
    if client_mentioned:
        mention_reason = f"Matched client terms in text: {', '.join(client_terms_matched)}."

    citation_reason = f"Client domain '{client_domain_norm}' not found in detected domains."
    if client_cited:
        citation_reason = f"Client domain '{client_domain_norm}' found in detected domains."

    mention_confidence = 0.95 if client_cited else (0.75 if client_mentioned else 0.0)
    citation_confidence = 1.0 if client_cited else 0.0
    mention_denom = client_mentioned + len(competitor_mentioned_brands)
    citation_denom = client_cited + len(competitor_cited_domains)
    share_of_voice_score = client_mentioned / mention_denom if mention_denom else 0.0
    citation_share_score = client_cited / citation_denom if citation_denom else 0.0

    parser_output = {
        "mention_reason": mention_reason,
        "citation_reason": citation_reason,
        "mention_confidence": mention_confidence,
        "citation_confidence": citation_confidence,
    }
    extracted_entities = {
        "client_terms_matched": client_terms_matched,
        "competitor_term_matches": competitor_term_matches,
        "competitor_mentioned_brands": competitor_mentioned_brands,
    }

    return {
        "urls": urls,
        "cited_domains": sorted(cited_domains),
        "normalized_cited_domains": sorted(cited_domains),
        "client_cited": client_cited,
        "client_mentioned": client_mentioned,
        "competitor_cited_count": len(competitor_cited_domains),
        "competitor_mentioned_count": len(competitor_mentioned_brands),
        "competitor_cited_domains": competitor_cited_domains,
        "competitor_mentioned_brands": competitor_mentioned_brands,
        "extracted_entities": extracted_entities,
        "parser_output": parser_output,
        "mention_reason": mention_reason,
        "citation_reason": citation_reason,
        "mention_confidence": mention_confidence,
        "citation_confidence": citation_confidence,
        "visibility_score": float(client_mentioned),
        "citation_score": float(client_cited),
        "share_of_voice_score": share_of_voice_score,
        "citation_share_score": citation_share_score,
    }


def ensure_column(conn: sqlite3.Connection, table_name: str, column_name: str, column_sql: str) -> None:
    rows = conn.execute(f"PRAGMA table_info({table_name})").fetchall()
    existing_columns = {row[1] for row in rows}
    if column_name not in existing_columns:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql}")


def init_db(conn: sqlite3.Connection) -> None:
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS responses (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            run_ts TEXT NOT NULL,
            model TEXT NOT NULL,
            prompt_id TEXT NOT NULL,
            category TEXT NOT NULL,
            prompt TEXT NOT NULL,
            response_text TEXT NOT NULL,
            response_json TEXT NOT NULL,
            urls TEXT NOT NULL,
            cited_domains TEXT NOT NULL,
            normalized_cited_domains TEXT NOT NULL DEFAULT '[]',
            client_cited INTEGER NOT NULL,
            client_mentioned INTEGER NOT NULL,
            competitor_cited_count INTEGER NOT NULL,
            competitor_mentioned_count INTEGER NOT NULL,
            competitor_cited_domains TEXT NOT NULL,
            competitor_mentioned_brands TEXT NOT NULL,
            extracted_entities TEXT NOT NULL DEFAULT '{}',
            parser_output TEXT NOT NULL DEFAULT '{}',
            mention_reason TEXT NOT NULL DEFAULT '',
            citation_reason TEXT NOT NULL DEFAULT '',
            mention_confidence REAL NOT NULL DEFAULT 0,
            citation_confidence REAL NOT NULL DEFAULT 0,
            visibility_score REAL NOT NULL DEFAULT 0,
            citation_score REAL NOT NULL DEFAULT 0,
            share_of_voice_score REAL NOT NULL DEFAULT 0,
            citation_share_score REAL NOT NULL DEFAULT 0
        )
        """
    )
    # Lightweight migration for existing local databases.
    ensure_column(conn, "responses", "normalized_cited_domains", "TEXT NOT NULL DEFAULT '[]'")
    ensure_column(conn, "responses", "extracted_entities", "TEXT NOT NULL DEFAULT '{}'")
    ensure_column(conn, "responses", "parser_output", "TEXT NOT NULL DEFAULT '{}'")
    ensure_column(conn, "responses", "mention_reason", "TEXT NOT NULL DEFAULT ''")
    ensure_column(conn, "responses", "citation_reason", "TEXT NOT NULL DEFAULT ''")
    ensure_column(conn, "responses", "mention_confidence", "REAL NOT NULL DEFAULT 0")
    ensure_column(conn, "responses", "citation_confidence", "REAL NOT NULL DEFAULT 0")
    ensure_column(conn, "responses", "visibility_score", "REAL NOT NULL DEFAULT 0")
    ensure_column(conn, "responses", "citation_score", "REAL NOT NULL DEFAULT 0")
    ensure_column(conn, "responses", "share_of_voice_score", "REAL NOT NULL DEFAULT 0")
    ensure_column(conn, "responses", "citation_share_score", "REAL NOT NULL DEFAULT 0")
    conn.commit()


def save_row(conn: sqlite3.Connection, row: dict) -> None:
    conn.execute(
        """
        INSERT INTO responses (
            run_ts, model, prompt_id, category, prompt, response_text, response_json,
            urls, cited_domains, normalized_cited_domains, client_cited, client_mentioned,
            competitor_cited_count, competitor_mentioned_count, competitor_cited_domains,
            competitor_mentioned_brands, extracted_entities, parser_output, mention_reason,
            citation_reason, mention_confidence, citation_confidence, visibility_score,
            citation_score, share_of_voice_score, citation_share_score
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            row["run_ts"],
            row["model"],
            row["prompt_id"],
            row["category"],
            row["prompt"],
            row["response_text"],
            row["response_json"],
            json.dumps(row["urls"]),
            json.dumps(row["cited_domains"]),
            json.dumps(row["normalized_cited_domains"]),
            row["client_cited"],
            row["client_mentioned"],
            row["competitor_cited_count"],
            row["competitor_mentioned_count"],
            json.dumps(row["competitor_cited_domains"]),
            json.dumps(row["competitor_mentioned_brands"]),
            json.dumps(row["extracted_entities"]),
            json.dumps(row["parser_output"]),
            row["mention_reason"],
            row["citation_reason"],
            row["mention_confidence"],
            row["citation_confidence"],
            row["visibility_score"],
            row["citation_score"],
            row["share_of_voice_score"],
            row["citation_share_score"],
        ),
    )
    conn.commit()


def response_to_json(response) -> str:
    if hasattr(response, "model_dump_json"):
        return response.model_dump_json(indent=2)
    if hasattr(response, "model_dump"):
        return json.dumps(response.model_dump(), indent=2, default=str)
    return json.dumps(response, indent=2, default=str)


def run_once(client: OpenAI, conn: sqlite3.Connection, run_ts: str) -> tuple[int, int]:
    prompts_df = pd.read_csv(PROMPTS_CSV_PATH, dtype=str).fillna("")
    required_columns = {"id", "category", "prompt"}
    missing = required_columns - set(prompts_df.columns)
    if missing:
        raise ValueError(f"Missing required columns in prompts.csv: {sorted(missing)}")

    total = 0
    success = 0
    print(f"Running {len(prompts_df)} prompts with model={MODEL} | run_ts={run_ts}")

    for _, prompt_row in prompts_df.iterrows():
        prompt_id = prompt_row["id"]
        category = prompt_row["category"]
        prompt_text = prompt_row["prompt"]
        total += 1

        try:
            response = client.responses.create(
                model=MODEL,
                input=prompt_text,
            )
            response_text = response.output_text or ""
            response_json = response_to_json(response)
            success += 1
        except Exception as exc:
            response_text = f"[ERROR] {type(exc).__name__}: {exc}"
            response_json = json.dumps({"error": str(exc)}, indent=2)

        parsed = detect_mentions_and_citations(response_text)
        row = {
            "run_ts": run_ts,
            "model": MODEL,
            "prompt_id": prompt_id,
            "category": category,
            "prompt": prompt_text,
            "response_text": response_text,
            "response_json": response_json,
            **parsed,
        }
        save_row(conn, row)
        print(
            f"- {prompt_id} ({category}) | "
            f"client_mention={parsed['client_mentioned']} "
            f"client_cite={parsed['client_cited']} "
            f"competitor_mentions={parsed['competitor_mentioned_count']} "
            f"competitor_cites={parsed['competitor_cited_count']}"
        )
    return total, success


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Run local AI visibility tracker.")
    parser.add_argument(
        "--repeat-runs",
        type=int,
        default=1,
        help="How many full runs to execute back-to-back (real API calls each run).",
    )
    parser.add_argument(
        "--sleep-seconds",
        type=float,
        default=0.0,
        help="Pause between repeated runs (seconds).",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.repeat_runs < 1:
        raise ValueError("--repeat-runs must be >= 1")
    if args.sleep_seconds < 0:
        raise ValueError("--sleep-seconds must be >= 0")
    if not OPENAI_API_KEY:
        raise EnvironmentError(
            "OPENAI_API_KEY is not set. Add it to your environment or a local .env file."
        )

    client = OpenAI(api_key=OPENAI_API_KEY)
    conn = sqlite3.connect(DB_PATH)
    init_db(conn)

    total_saved = 0
    total_success = 0

    for i in range(args.repeat_runs):
        run_ts = datetime.now(timezone.utc).isoformat()
        saved, success = run_once(client=client, conn=conn, run_ts=run_ts)
        total_saved += saved
        total_success += success

        if i < args.repeat_runs - 1 and args.sleep_seconds > 0:
            print(f"Waiting {args.sleep_seconds}s before next run...")
            time.sleep(args.sleep_seconds)

    conn.close()
    print(
        f"Done. saved_rows={total_saved}, successful_calls={total_success}, total_runs={args.repeat_runs}"
    )


if __name__ == "__main__":
    main()
