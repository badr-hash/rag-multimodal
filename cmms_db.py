"""GMAO simulée (PostgreSQL) : équipements, historique d'interventions, tickets, journal d'audit.

Ce module est utilisé par :
- le serveur MCP (mcp_servers/cmms_server.py) : lecture + création de BROUILLONS uniquement ;
- l'interface Streamlit (app.py) : validation / rejet humain des brouillons.

La validation (decide) n'est volontairement exposée par aucun outil MCP.
"""
import json
import re
from contextlib import contextmanager

import psycopg2
import psycopg2.extras

import config as C

PRIORITES = ("basse", "normale", "haute", "critique")

SCHEMA = """
CREATE TABLE IF NOT EXISTS equipements (
    id      TEXT PRIMARY KEY,
    nom     TEXT NOT NULL,
    site    TEXT,
    modele  TEXT
);
CREATE TABLE IF NOT EXISTS interventions (
    id            SERIAL PRIMARY KEY,
    equipement_id TEXT NOT NULL REFERENCES equipements(id),
    date          DATE NOT NULL,
    type          TEXT,
    symptome      TEXT,
    cause         TEXT,
    action        TEXT,
    technicien    TEXT,
    duree_h       NUMERIC
);
CREATE TABLE IF NOT EXISTS tickets (
    id            SERIAL PRIMARY KEY,
    equipement_id TEXT NOT NULL REFERENCES equipements(id),
    titre         TEXT NOT NULL,
    description   TEXT NOT NULL,
    priorite      TEXT NOT NULL DEFAULT 'normale',
    sources       JSONB NOT NULL DEFAULT '[]',
    statut        TEXT NOT NULL DEFAULT 'brouillon'
                  CHECK (statut IN ('brouillon', 'valide', 'rejete')),
    cree_le       TIMESTAMPTZ NOT NULL DEFAULT now(),
    decide_par    TEXT,
    decide_le     TIMESTAMPTZ,
    motif_rejet   TEXT
);
CREATE TABLE IF NOT EXISTS audit_log (
    id      SERIAL PRIMARY KEY,
    ts      TIMESTAMPTZ NOT NULL DEFAULT now(),
    acteur  TEXT NOT NULL,
    action  TEXT NOT NULL,
    details JSONB NOT NULL DEFAULT '{}'
);
"""


@contextmanager
def cursor():
    """Curseur dict dans une transaction (commit à la sortie, rollback sur erreur)."""
    c = psycopg2.connect(**C.PG)
    try:
        with c:
            with c.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
                yield cur
    finally:
        c.close()


def init_schema() -> None:
    with cursor() as cur:
        cur.execute(SCHEMA)


def audit(acteur: str, action: str, details: dict | None = None) -> None:
    with cursor() as cur:
        cur.execute(
            "INSERT INTO audit_log (acteur, action, details) VALUES (%s, %s, %s)",
            (acteur, action, json.dumps(details or {}, default=str, ensure_ascii=False)),
        )


# ---------------------------------------------------------------- lecture

def list_equipements() -> list[dict]:
    with cursor() as cur:
        cur.execute("SELECT id, nom, site, modele FROM equipements ORDER BY id")
        return [dict(r) for r in cur.fetchall()]


def equipement_exists(equipement_id: str) -> bool:
    with cursor() as cur:
        cur.execute("SELECT 1 FROM equipements WHERE id = %s", (equipement_id,))
        return cur.fetchone() is not None


def history(equipement_id: str, depuis: str | None = None, limit: int = 10) -> list[dict]:
    """Interventions d'un équipement, les plus récentes d'abord. `depuis` : date ISO AAAA-MM-JJ."""
    with cursor() as cur:
        cur.execute(
            """SELECT id, equipement_id, date, type, symptome, cause, action, technicien, duree_h
               FROM interventions
               WHERE equipement_id = %s AND (%s::date IS NULL OR date >= %s::date)
               ORDER BY date DESC LIMIT %s""",
            (equipement_id, depuis, depuis, limit),
        )
        return [dict(r) for r in cur.fetchall()]


def search_incidents(symptome: str, limit: int = 5) -> list[dict]:
    """Incidents passés dont le symptôme / la cause / l'action partagent des mots-clés avec la requête."""
    words = sorted(set(re.findall(r"\w{4,}", symptome.lower())))
    if not words:
        return []
    pats = [f"%{w}%" for w in words]
    with cursor() as cur:
        cur.execute(
            """SELECT i.id, i.equipement_id, e.nom AS equipement, i.date, i.type,
                      i.symptome, i.cause, i.action, i.duree_h
               FROM interventions i JOIN equipements e ON e.id = i.equipement_id
               WHERE i.symptome ILIKE ANY(%s) OR i.cause ILIKE ANY(%s) OR i.action ILIKE ANY(%s)
               ORDER BY i.date DESC LIMIT 50""",
            (pats, pats, pats),
        )
        rows = [dict(r) for r in cur.fetchall()]

    def score(r: dict) -> int:
        blob = " ".join(str(r.get(k) or "") for k in ("symptome", "cause", "action")).lower()
        return sum(w in blob for w in words)

    rows.sort(key=lambda r: (score(r), r["date"]), reverse=True)
    return rows[:limit]


# ---------------------------------------------------------------- tickets

def create_draft(equipement_id: str, titre: str, description: str, sources: list[str],
                 priorite: str = "normale", acteur: str = "agent") -> int:
    """Crée un ticket au statut 'brouillon'. Ne l'envoie nulle part."""
    with cursor() as cur:
        cur.execute(
            """INSERT INTO tickets (equipement_id, titre, description, priorite, sources)
               VALUES (%s, %s, %s, %s, %s) RETURNING id""",
            (equipement_id, titre, description, priorite, json.dumps(sources, ensure_ascii=False)),
        )
        return cur.fetchone()["id"]


def list_tickets(statut: str = "brouillon") -> list[dict]:
    with cursor() as cur:
        cur.execute(
            """SELECT t.*, e.nom AS equipement FROM tickets t
               JOIN equipements e ON e.id = t.equipement_id
               WHERE t.statut = %s ORDER BY t.cree_le DESC""",
            (statut,),
        )
        return [dict(r) for r in cur.fetchall()]


def update_draft(ticket_id: int, titre: str, description: str, priorite: str, par: str) -> bool:
    """Modification humaine d'un brouillon (uniquement tant qu'il est au statut 'brouillon')."""
    if priorite not in PRIORITES:
        raise ValueError("priorité invalide")
    with cursor() as cur:
        cur.execute(
            """UPDATE tickets SET titre = %s, description = %s, priorite = %s
               WHERE id = %s AND statut = 'brouillon' RETURNING id""",
            (titre, description, priorite, ticket_id),
        )
        ok = cur.fetchone() is not None
    if ok:
        audit(par, "update_draft", {"ticket_id": ticket_id})
    return ok


def decide(ticket_id: int, decision: str, par: str, motif: str | None = None) -> bool:
    """Décision humaine : 'valide' ou 'rejete'. Renvoie False si le ticket n'est plus un brouillon."""
    if decision not in ("valide", "rejete"):
        raise ValueError("décision invalide")
    if not par.strip():
        raise ValueError("le nom du décideur est obligatoire")
    with cursor() as cur:
        cur.execute(
            """UPDATE tickets SET statut = %s, decide_par = %s, decide_le = now(), motif_rejet = %s
               WHERE id = %s AND statut = 'brouillon' RETURNING id""",
            (decision, par.strip(), motif, ticket_id),
        )
        ok = cur.fetchone() is not None
    if ok:
        audit(par.strip(), f"ticket_{decision}", {"ticket_id": ticket_id, "motif": motif})
    return ok
