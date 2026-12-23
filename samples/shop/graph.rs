// The ontology: one SQLite file with the tables of Logos/ontology (namespace, node, edge), so either side can open it.
use crate::Fact;
use rusqlite::{params, Connection};

const TABLES: &str = "
CREATE TABLE IF NOT EXISTS namespace (
    namespace TEXT PRIMARY KEY, updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')));
CREATE TABLE IF NOT EXISTS node (
    namespace TEXT NOT NULL REFERENCES namespace(namespace) ON DELETE CASCADE, node_id TEXT NOT NULL,
    type TEXT NOT NULL DEFAULT 'unknown', name TEXT, trust TEXT NOT NULL DEFAULT 'unset',
    properties TEXT NOT NULL DEFAULT '{}', content_hash TEXT,
    updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')), PRIMARY KEY (namespace, node_id));
CREATE INDEX IF NOT EXISTS node_ns_type ON node(namespace, type);
CREATE INDEX IF NOT EXISTS node_ns_name ON node(namespace, name);
CREATE TABLE IF NOT EXISTS edge (
    namespace TEXT NOT NULL REFERENCES namespace(namespace) ON DELETE CASCADE, source_id TEXT NOT NULL,
    predicate TEXT NOT NULL, target_id TEXT NOT NULL, weight REAL NOT NULL DEFAULT 1.0,
    properties TEXT NOT NULL DEFAULT '{}', content_hash TEXT,
    PRIMARY KEY (namespace, source_id, predicate, target_id));
CREATE INDEX IF NOT EXISTS edge_out ON edge(namespace, source_id);
CREATE INDEX IF NOT EXISTS edge_in ON edge(namespace, target_id);
CREATE INDEX IF NOT EXISTS edge_pred ON edge(namespace, predicate);
PRAGMA user_version = 1;";

fn open(path: &str) -> rusqlite::Result<Connection> {
    let db = Connection::open(path)?;
    db.execute_batch("PRAGMA foreign_keys = ON; PRAGMA busy_timeout = 5000;")?;
    Ok(db)
}

pub fn learn(path: &str, space: &str, facts: &[Fact]) -> Result<(), String> {
    let work = || -> rusqlite::Result<()> {
        let mut db = open(path)?;
        db.execute_batch(TABLES)?;
        let tx = db.transaction()?;
        tx.execute("INSERT OR IGNORE INTO namespace(namespace) VALUES (?1)", [space])?;
        for f in facts {
            for name in [&f.subject, &f.object] {
                tx.execute(
                    "INSERT OR IGNORE INTO node(namespace, node_id, type, name) VALUES (?1, ?2, 'concept', ?2)",
                    [space, name],
                )?;
            }
            tx.execute(
                "INSERT INTO edge(namespace, source_id, predicate, target_id, properties)
                 VALUES (?1, ?2, ?3, ?4, json_object('evidence', ?5))
                 ON CONFLICT DO UPDATE SET properties = excluded.properties",
                params![space, f.subject, f.relation, f.object, f.source],
            )?;
        }
        tx.commit()
    };
    work().map_err(|e| e.to_string())
}

pub fn facts_about(path: &str, space: &str, subject: &str) -> Result<Vec<Fact>, String> {
    let work = || -> rusqlite::Result<Vec<Fact>> {
        let db = open(path)?;
        let mut q = db.prepare(
            "SELECT source_id, predicate, target_id, coalesce(json_extract(properties, '$.evidence'), '')
             FROM edge WHERE namespace = ?1 AND source_id = ?2 ORDER BY predicate, target_id",
        )?;
        let rows = q.query_map([space, subject], |r| {
            Ok(Fact { subject: r.get(0)?, relation: r.get(1)?, object: r.get(2)?, source: r.get(3)? })
        })?;
        rows.collect()
    };
    work().map_err(|e| e.to_string())
}
