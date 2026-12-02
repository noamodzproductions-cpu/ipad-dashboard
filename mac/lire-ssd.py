#!/usr/bin/env python3
"""Lecture du SSD (bouton « SSD » de l'écran Avancée de l'iPad, et toutes les 30 min par mac/musique.py).

Lit les dossiers « 99 - Exports » des projets de « Noam SSD 2T/Noam/Projets en cours/Clients » (et de son sous-dossier
« Semaine »), en déduit chaque vidéo et sa dernière version (V1, V2…, VDEF = validée), écrit data/ssd.json et l'envoie
sur GitHub (seulement si quelque chose a changé). Lecture seule sur le SSD : ne déplace, ne renomme, ne supprime rien.
Pas de Claude : quelques secondes, gratuit.

Format de data/ssd.json :
{"lu": "2026-12-02 18:30", "projets": [{"dossier": "...", "nom": "Ladurée Pavilllion Gravelle Decembre", "date": "19 novembre 2026",
  "videos": [{"nom": "Girls at Gravelle", "v": 2, "def": false, "le": "2026-12-01"}]}]}
Dernière ligne affichée : « OK : … » ou « ERREUR : … » (lue par musique.py pour l'iPad).
"""
import json
import os
import re
import subprocess
import sys
import time
import unicodedata

RACINE = "/Volumes/Noam SSD 2T/Noam/Projets en cours/Clients"
DOSSIER = "/Users/noamoudiz/ipad-dashboard"
SORTIE = os.path.join(DOSSIER, "data", "ssd.json")
IGNORES = {"00 - model architecture"}          # pas des projets
GROUPES = {"semaine"}                          # dossiers qui contiennent des projets
EXPORTS = "99 - exports"
VIDEO = re.compile(r"\.(mp4|mov|m4v|mxf)$", re.I)
# dossiers d'exports qui ne sont pas des versions envoyées
HORS = re.compile(r"^(v0|voff|brut|in|out|_.*|zz.*|tmp|test)$", re.I)
# fichiers qui ne sont pas des vidéos à suivre
FICHIER_HORS = re.compile(r"\b(brut|rush|rushs|timeline|vtest|test)\b", re.I)


def norm(s):
    s = unicodedata.normalize("NFD", s or "")
    s = "".join(c for c in s if unicodedata.category(c) != "Mn")
    return re.sub(r"\s+", " ", s.lower()).strip()


def version_dossier(nom):
    """« V3 » / « Interview V2 » → 3 ; « VDEF » → 'def' ; sinon None."""
    n = norm(nom)
    if re.search(r"\bv\s?def\b", n):
        return "def"
    m = re.search(r"\bv(\d{1,2})\b", n)
    return int(m.group(1)) if m else None


def nettoie(fichier, projet):
    """« LGC Beauté et bien-être - Miye V5.mp4 » → (« Miye », 5, False)."""
    base = unicodedata.normalize("NFC", VIDEO.sub("", fichier))
    v, d = None, False
    if re.search(r"\bvdef\b", base, re.I):
        d = True
    m = re.findall(r"\bV\s?0*(\d{1,2})\b", base, re.I)
    if m:
        v = int(m[-1])
    nom = re.sub(r"\((?:[^)]*\d{4}[^)]*)\)", "", base)          # « (22 septembre 2026) »
    nom = re.sub(r"\bV\s?(\d{1,2}|DEF)\b", "", nom, flags=re.I)
    nom = re.sub(r"\bpt\s?\d+\b", "", nom, flags=re.I)              # « Pt1 »
    nom = re.sub(r"\s+", " ", nom).strip(" -_·")
    # « LGC Beauté et bien-être - Miye » : on enlève le préfixe commun au projet
    if " - " in nom:
        avant, apres = nom.split(" - ", 1)
        if apres.strip():
            nom = apres.strip()
    return nom, v, d


def lit_projet(chemin, nom_dossier):
    exp = None
    for e in os.listdir(chemin):
        if norm(e) == EXPORTS and os.path.isdir(os.path.join(chemin, e)):
            exp = os.path.join(chemin, e)
    m = re.search(r"\(([^)]*\d{4})\)\s*$", nom_dossier)
    nom_dossier = unicodedata.normalize("NFC", nom_dossier)
    projet = {"dossier": nom_dossier, "nom": re.sub(r"\s*\([^)]*\d{4}\)\s*$", "", nom_dossier).strip(),
              "date": m.group(1) if m else "", "videos": []}
    if not exp:
        return projet
    vids = {}
    for dp, dirs, files in os.walk(exp):
        rel = os.path.relpath(dp, exp)
        parts = [] if rel == "." else rel.split(os.sep)
        dirs[:] = [x for x in dirs if not x.startswith(".")]
        if parts and HORS.match(parts[0]) and parts[0].lower() not in ("v0",):
            continue
        # version donnée par le dossier le plus proche (« V2 », « Interview V2 », « VDEF »)
        vd = None
        for p in parts:
            x = version_dossier(p)
            if x is not None:
                vd = x
        for f in files:
            if f.startswith(".") or not VIDEO.search(f) or FICHIER_HORS.search(VIDEO.sub("", f)):
                continue
            nom, vf, df = nettoie(f, projet["nom"])
            if not nom:
                continue
            defi = df or vd == "def"
            v = vf if vf is not None else (vd if isinstance(vd, int) else None)
            # sous V0 (brouillons) : seulement les fichiers qui disent eux-mêmes leur version
            if parts and parts[0].lower() == "v0" and vf is None:
                continue
            if isinstance(vd, int) and vd > 0 and vf is not None:
                v = max(v, vd)
            if not defi and not v:
                continue
            k = norm(nom)
            le = time.strftime("%Y-%m-%d", time.localtime(os.path.getmtime(os.path.join(dp, f))))
            o = vids.get(k)
            if not o:
                o = vids[k] = {"nom": nom, "v": 0, "def": False, "le": le}
            o["v"] = max(o["v"], v or 0)
            o["def"] = o["def"] or defi
            o["le"] = max(o["le"], le)
    projet["videos"] = sorted(vids.values(), key=lambda x: norm(x["nom"]))
    return projet


def main():
    if not os.path.isdir(RACINE):
        print("ERREUR : SSD pas branché")
        return 1
    projets = []
    for e in sorted(os.listdir(RACINE)):
        c = os.path.join(RACINE, e)
        if e.startswith(".") or not os.path.isdir(c) or norm(e) in IGNORES:
            continue
        if norm(e) in GROUPES:
            for s in sorted(os.listdir(c)):
                cs = os.path.join(c, s)
                if not s.startswith(".") and os.path.isdir(cs):
                    projets.append(lit_projet(cs, s))
        else:
            projets.append(lit_projet(c, e))
    nouveau = {"projets": projets}
    ancien = {}
    try:
        ancien = json.load(open(SORTIE, encoding="utf-8"))
    except Exception:
        pass
    nv = sum(len(p["videos"]) for p in projets)
    if ancien.get("projets") == projets:
        print("OK : rien de nouveau (%d projets, %d vidéos)" % (len(projets), nv))
        return 0
    nouveau = {"lu": time.strftime("%Y-%m-%d %H:%M"), "projets": projets}
    subprocess.run(["git", "-C", DOSSIER, "pull", "--no-rebase", "-q"], capture_output=True)
    with open(SORTIE, "w", encoding="utf-8") as f:
        json.dump(nouveau, f, ensure_ascii=False, indent=1)
        f.write("\n")
    subprocess.run(["git", "-C", DOSSIER, "add", "data/ssd.json"], capture_output=True)
    subprocess.run(["git", "-C", DOSSIER, "commit", "-q", "-m", "SSD : versions des vidéos"], capture_output=True)
    r = subprocess.run(["git", "-C", DOSSIER, "push", "-q"], capture_output=True, text=True)
    if r.returncode != 0:
        subprocess.run(["git", "-C", DOSSIER, "pull", "--no-rebase", "-q"], capture_output=True)
        r = subprocess.run(["git", "-C", DOSSIER, "push", "-q"], capture_output=True, text=True)
        if r.returncode != 0:
            print("ERREUR : envoi sur GitHub refusé")
            return 1
    print("OK : %d projets, %d vidéos" % (len(projets), nv))
    return 0


if __name__ == "__main__":
    sys.exit(main())
