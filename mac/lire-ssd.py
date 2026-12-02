#!/usr/bin/env python3
"""Inventaire du SSD pour la lecture « SSD » (bouton de l'écran Avancée de l'iPad, et toutes les 30 min par mac/musique.py).

Liste les fichiers vidéo des dossiers « 99 - Exports » de chaque projet de « Noam SSD 2T/Noam/Projets en cours/Clients »
(et des sous-dossiers de « Semaine ») dans mac/.ssd-inventaire.json. C'est ensuite Claude (consigne mac/lire-ssd.md) qui
réfléchit : noms des vidéos, versions, projet Trello, et écrit data/ssd.json. Lecture seule sur le SSD.
Ignorés ici : « 00 - Model Architecture », tout dossier « bordel » (règle de Noam), fichiers cachés, fichiers qui ne sont pas des vidéos.

Dernière ligne affichée : « CHANGE » (il faut lancer Claude), « PAREIL » (rien de nouveau depuis la dernière lecture réussie)
ou « ERREUR : … ». Avec --force : toujours « CHANGE ». Avec --ok : note l'inventaire actuel comme lu (après une lecture réussie).
"""
import json
import os
import re
import sys
import time
import unicodedata

RACINE = "/Volumes/Noam SSD 2T/Noam/Projets en cours/Clients"
ICI = os.path.dirname(os.path.abspath(__file__))
INVENTAIRE = os.path.join(ICI, ".ssd-inventaire.json")
DEJA_LU = os.path.join(ICI, ".ssd-deja-lu.json")
VIDEO = re.compile(r"\.(mp4|mov|m4v|mxf)$", re.I)


def nfc(s):
    return unicodedata.normalize("NFC", s)


def bas(s):
    return nfc(s).strip().lower()


def projet(chemin, nom):
    exp = None
    for e in os.listdir(chemin):
        if bas(e) == "99 - exports" and os.path.isdir(os.path.join(chemin, e)):
            exp = os.path.join(chemin, e)
    fichiers = []
    if exp:
        for dp, dirs, files in os.walk(exp):
            dirs[:] = sorted(d for d in dirs if not d.startswith(".") and "bordel" not in bas(d))
            for f in sorted(files):
                if f.startswith(".") or not VIDEO.search(f):
                    continue
                p = os.path.join(dp, f)
                fichiers.append({"chemin": nfc(os.path.relpath(p, exp)),
                                 "date": time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(p)))})
    return {"dossier": nfc(nom), "fichiers": fichiers}


def main():
    if not os.path.isdir(RACINE):
        print("ERREUR : SSD pas branché")
        return 1
    projets = []
    for e in sorted(os.listdir(RACINE)):
        c = os.path.join(RACINE, e)
        if e.startswith(".") or not os.path.isdir(c) or bas(e) == "00 - model architecture":
            continue
        if bas(e) == "semaine":
            for s in sorted(os.listdir(c)):
                cs = os.path.join(c, s)
                if not s.startswith(".") and os.path.isdir(cs):
                    projets.append(projet(cs, "Semaine/" + s))
        else:
            projets.append(projet(c, e))
    inv = {"projets": projets}
    with open(INVENTAIRE, "w", encoding="utf-8") as f:
        json.dump(inv, f, ensure_ascii=False, indent=1)
    if "--ok" in sys.argv:
        with open(DEJA_LU, "w", encoding="utf-8") as f:
            json.dump(inv, f, ensure_ascii=False)
        print("PAREIL")
        return 0
    try:
        ancien = json.load(open(DEJA_LU, encoding="utf-8"))
    except Exception:
        ancien = None
    print("CHANGE" if "--force" in sys.argv or ancien != inv else "PAREIL")
    return 0


if __name__ == "__main__":
    sys.exit(main())
