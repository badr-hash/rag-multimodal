"""Test de fumée du serveur MCP GMAO (nécessite PostgreSQL démarré et seed_cmms.py exécuté).

Usage :  python mcp_smoke_test.py
Vérifie que : les outils attendus sont exposés, AUCUN outil de validation n'existe,
un brouillon se crée sans être validé, et les erreurs sont gérées proprement.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

SERVER = str(Path(__file__).parent / "mcp_servers" / "cmms_server.py")
EXPECTED = {"list_equipements", "get_intervention_history", "search_similar_incidents", "draft_ticket"}


async def call(s, name, **args):
    r = await s.call_tool(name, args)
    return json.loads(r.content[0].text)


async def main():
    params = StdioServerParameters(command=sys.executable, args=[SERVER], env=dict(os.environ))
    async with stdio_client(params) as (r, w):
        async with ClientSession(r, w) as s:
            await s.initialize()
            names = {t.name for t in (await s.list_tools()).tools}
            assert names == EXPECTED, f"Outils inattendus : {names ^ EXPECTED}"
            assert not any(k in n for n in names for k in ("submit", "valid", "approve", "decide")), \
                "Un outil de validation ne doit pas être exposé à l'agent"
            print("✔ outils exposés :", sorted(names))

            eq = await call(s, "list_equipements")
            assert len(eq) >= 1
            print("✔ list_equipements :", len(eq), "équipements")

            h = await call(s, "get_intervention_history", equipement_id="POMPE-01")
            assert h and h[0]["equipement_id"] == "POMPE-01"
            print("✔ get_intervention_history :", len(h), "interventions")

            bad = await call(s, "get_intervention_history", equipement_id="XXX")
            assert "erreur" in bad
            print("✔ équipement inconnu → erreur propre")

            sim = await call(s, "search_similar_incidents", symptome="vibrations roulement bruit")
            assert sim
            print("✔ search_similar_incidents :", len(sim), "résultats, 1er =", sim[0]["equipement_id"])

            nosrc = await call(s, "draft_ticket", equipement_id="POMPE-01", titre="t", description="d", sources=[])
            assert "erreur" in nosrc
            print("✔ brouillon sans source → refusé")

            ok = await call(s, "draft_ticket", equipement_id="POMPE-01", titre="Test smoke",
                            description="Ticket de test", sources=["manuel.pdf p.3"], priorite="haute")
            assert ok["statut"] == "brouillon"
            print("✔ draft_ticket : brouillon #", ok["ticket_id"], "(non validé)")
    print("\nTous les tests sont passés.")


asyncio.run(main())
