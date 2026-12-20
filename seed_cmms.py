"""Crée le schéma GMAO et insère des données fictives (idempotent).

Usage :  python seed_cmms.py
"""
import cmms_db as db

EQUIPEMENTS = [
    ("POMPE-01", "Pompe centrifuge circuit de refroidissement", "Atelier A", "KSB Etanorm 50-200"),
    ("COMP-02", "Compresseur d'air à vis", "Local utilités", "Atlas Copco GA37"),
    ("CONV-03", "Convoyeur à bande ligne de conditionnement", "Atelier B", "Interroll 2200"),
    ("MOT-04", "Moteur d'entraînement ventilateur d'extraction", "Toiture nord", "ABB M3BP 160"),
]

# (équipement, date, type, symptôme, cause, action, technicien, durée h)
INTERVENTIONS = [
    ("POMPE-01", "2025-03-12", "corrective", "Vibrations anormales et bruit de roulement côté accouplement",
     "Roulement côté entraînement usé", "Remplacement des deux roulements, contrôle d'alignement", "M. Haddad", 4.5),
    ("POMPE-01", "2025-09-02", "préventive", "RAS", "-", "Graissage, contrôle garniture mécanique, relevé vibratoire", "S. Idrissi", 1.5),
    ("POMPE-01", "2026-02-18", "corrective", "Fuite au niveau de la garniture mécanique",
     "Garniture mécanique usée (fonctionnement à sec ponctuel)", "Remplacement de la garniture, purge du circuit", "M. Haddad", 3.0),
    ("COMP-02", "2025-05-20", "corrective", "Surchauffe et déclenchement du thermostat de sécurité",
     "Refroidisseur d'huile encrassé", "Nettoyage du refroidisseur, remplacement du filtre à huile", "K. Benali", 3.5),
    ("COMP-02", "2025-11-07", "préventive", "RAS", "-", "Remplacement séparateur d'huile et filtre à air", "K. Benali", 2.5),
    ("COMP-02", "2026-04-09", "corrective", "Pression de refoulement instable, cycles à vide fréquents",
     "Vanne d'aspiration (régulateur) encrassée", "Démontage et nettoyage de la vanne d'aspiration", "S. Idrissi", 2.0),
    ("CONV-03", "2025-06-30", "corrective", "Bande qui dérive latéralement et frotte sur le châssis",
     "Rouleau de rappel mal aligné après nettoyage", "Réalignement des rouleaux, retension de la bande", "M. Haddad", 2.0),
    ("CONV-03", "2026-01-14", "corrective", "Arrêts intempestifs du moteur, défaut surcharge",
     "Roulement de tambour grippé augmentant le couple résistant", "Remplacement du roulement de tambour", "K. Benali", 5.0),
    ("MOT-04", "2025-08-25", "corrective", "Vibrations élevées et échauffement du palier",
     "Défaut d'alignement moteur-ventilateur et graissage excessif", "Réalignement laser, purge du graissage", "S. Idrissi", 3.0),
    ("MOT-04", "2026-05-12", "corrective", "Bruit de roulement aigu au démarrage",
     "Roulement côté ventilateur en fin de vie", "Remplacement du roulement, mesure vibratoire de contrôle", "M. Haddad", 4.0),
]


def main():
    db.init_schema()
    with db.cursor() as cur:
        cur.execute("SELECT count(*) AS n FROM equipements")
        if cur.fetchone()["n"]:
            print("Données déjà présentes : rien à faire.")
            return
        for e in EQUIPEMENTS:
            cur.execute("INSERT INTO equipements (id, nom, site, modele) VALUES (%s,%s,%s,%s)", e)
        for i in INTERVENTIONS:
            cur.execute(
                """INSERT INTO interventions
                   (equipement_id, date, type, symptome, cause, action, technicien, duree_h)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,%s)""", i)
    print(f"GMAO initialisée : {len(EQUIPEMENTS)} équipements, {len(INTERVENTIONS)} interventions.")


if __name__ == "__main__":
    main()

