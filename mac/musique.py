#!/usr/bin/env python3
# Petit serveur sur le Mac : l'iPad (accueil /test, carte « Musique ») appelle
# http://MacBook-Pro-de-Noam.local:8765/lofi.gif et le Mac lance le live Lofi Girl
# dans Google Chrome (sans ouvrir un 2e onglet s'il tourne déjà).
# Lancé automatiquement par ~/Library/LaunchAgents/com.noam.musique.plist
# Depuis le Dashboard (page https), Safari bloque l'appel direct au Mac (http) : l'iPad envoie donc
# « lofi » sur le relais https ntfy.sh (canal NTFY_TOPIC) et ce script écoute ce canal en continu.
import json
import re
import subprocess
import threading
import time
import urllib.request
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8765
NTFY_TOPIC = "noam-musique-2ccbb2035061ec467497"
VIDEO = "rFZHOHl-L8A"
URL = "https://www.youtube.com/watch?v=" + VIDEO
GIF = b"GIF89a\x01\x00\x01\x00\x80\x00\x00\x00\x00\x00\xff\xff\xff!\xf9\x04\x01\x00\x00\x00\x00,\x00\x00\x00\x00\x01\x00\x01\x00\x00\x02\x02D\x01\x00;"

SCRIPT = '''
tell application "Google Chrome"
  activate
  repeat with w in (get id of windows)
    set f to window id w
    repeat with ti from 1 to (count of tabs of f)
      if (URL of tab ti of f) contains "%s" then
        set o to tab ti of f
        set active tab index of f to ti
        reload o -- onglet en pause : le recharger relance la lecture
        set index of f to 1
        return "relance"
      end if
    end repeat
  end repeat
  if (count of windows) = 0 then make new window
  tell front window to make new tab with properties {URL:"%s"}
  return "ouvert"
end tell
'''
# liens acceptés depuis l'iPad (le canal du relais est public : on n'ouvre que des sites de musique)
AUTORISES = re.compile(r"^https://([a-z0-9-]+\.)*(youtube\.com|youtu\.be)/[^\s\"\\]*$", re.I)


# Boutons « Lire Trello » / « Lire WhatsApp » de l'iPad : lance une lecture courte avec Claude (Sonnet)
DOSSIER = "/Users/noamoudiz/ipad-dashboard"
CLAUDE = "/Users/noamoudiz/.local/bin/claude"
LECTURES = {
    "lire-trello": ("lire-trello.md", "Read,Edit,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*),"
                    "mcp__claude_ai_Trello__trelloReadBoard,mcp__claude_ai_Trello__trelloReadCard,mcp__claude_ai_Trello__trelloReadList,"
                    "mcp__claude_ai_Trello__trelloReadChecklist,mcp__claude_ai_Trello__trelloSearch", False),
    # WhatsApp : base locale de l'app, lue en lecture seule par wa.sh (plus de Chrome)
    "lire-whatsapp": ("lire-whatsapp.md", "Read,Edit,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*)", False),
    # Gmail : lecture seule via le connecteur claude.ai Gmail (aucun outil d'envoi / de modification)
    "lire-gmail": ("lire-gmail.md", "Read,Edit,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*),"
                   "mcp__claude_ai_Gmail__search_threads,mcp__claude_ai_Gmail__get_thread,mcp__claude_ai_Gmail__get_message", False),
    "lire-frameio": ("lire-frameio.md", "Read,Edit,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*),"
                     "mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_create_mcp,mcp__claude-in-chrome__tabs_close_mcp,"
                     "mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__read_page,"
                     "mcp__claude-in-chrome__find,mcp__claude-in-chrome__computer,mcp__claude-in-chrome__javascript_tool", True),
    # bouton ⟳ de l'écran Factures : facture.net est la seule source des factures (lecture seule)
    "lire-ssd": ("lire-ssd.md", "Read,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*)", False),
    "lire-facturenet": ("lire-facturenet.md", "Read,Write,Bash(git -C /Users/noamoudiz/ipad-dashboard:*),Bash(date:*),Bash(TZ=*),"
                        "mcp__claude-in-chrome__tabs_context_mcp,mcp__claude-in-chrome__tabs_close_mcp,"
                        "mcp__claude-in-chrome__navigate,mcp__claude-in-chrome__get_page_text,mcp__claude-in-chrome__find,"
                        "mcp__claude-in-chrome__read_page,mcp__claude-in-chrome__computer", True),
}
# bouton « SSD » de l'écran Avancée : inventaire Python (mac/lire-ssd.py) puis Claude réfléchit (mac/lire-ssd.md),
# seulement si les exports ont changé. PAS de lecture automatique : Noam appuie, ça lance.
SSD_SCRIPT = DOSSIER + "/mac/lire-ssd.py"


def ssd_inventaire(*args):
    r = subprocess.run(["/usr/bin/python3", SSD_SCRIPT] + list(args), capture_output=True, text=True, timeout=120)
    lignes = [l for l in (r.stdout or "").strip().splitlines() if l.strip()]
    if not lignes:
        err = [l for l in (r.stderr or "").strip().splitlines() if l.strip()]
        print("SSD inventaire -> erreur :", (r.stderr or "")[-600:], flush=True)
        if any("Operation not permitted" in l or "PermissionError" in l for l in err):
            return "ERREUR : le Mac n'a pas le droit de lire le SSD (Réglages › Confidentialité › Volumes amovibles)"
        return "ERREUR : inventaire du SSD impossible" + (" (" + err[-1][:80] + ")" if err else "")
    return lignes[-1]


en_cours = threading.Lock()
procs = {}        # lecture en cours -> processus claude (pour « stop-… » depuis l'iPad)
annulees = set()  # lectures arrêtées depuis l'iPad
ETAT_TOPIC = NTFY_TOPIC + "-etat"   # le Mac y écrit l'état des lectures, l'iPad le lit


def etat(nom, st, msg=""):
    """Envoie « trello|en cours », « trello|ok|… » ou « trello|erreur|… » à l'iPad."""
    court = nom.replace("lire-", "")
    if nom in demandes_gh:   # demande arrivée par GitHub : la réponse repart par GitHub
        try:
            gh_etat(court, st, msg)
        except Exception as e:
            print("état GitHub non envoyé :", e, flush=True)
    try:
        req = urllib.request.Request("https://ntfy.sh/" + ETAT_TOPIC,
                                     data=("%s|%s|%s" % (court, st, msg[:120])).encode("utf-8"), method="POST")
        urllib.request.urlopen(req, timeout=15).close()
    except Exception as e:
        print("état non envoyé :", e, flush=True)


# Clé longue durée (claude setup-token) : HORS du dépôt (il est public), lue à chaque lecture.
# Si la connexion normale de Claude a expiré, la lecture est relancée une fois avec cette clé.
CLE_FICHIER = "/Users/noamoudiz/.config/claude-dashboard/token"


def connexion_expiree(texte):
    bas = texte.lower()
    return any(m in bas for m in ("not logged in", "please run /login", "failed to authenticate", "authentication",
                                  "invalid api key", "claude auth login", "cannot be renewed", "oauth token has expired"))


def cle_longue():
    try:
        return open(CLE_FICHIER, encoding="utf-8").read().strip() or None
    except OSError:
        return None


def raison(texte, code, erreurs=""):
    """Traduit la fin de la réponse de Claude en une raison courte pour l'iPad."""
    lignes = [l.strip() for l in texte.strip().splitlines() if l.strip()]
    fin = lignes[-1] if lignes else ""
    m = re.search(r"ERREUR\s*:?\s*(.+)", texte)
    if m:
        return "erreur", m.group(1).strip()
    if connexion_expiree(texte + "\n" + erreurs):
        return "erreur", "Connexion Claude expirée sur le Mac : tape « claude setup-token » dans le Terminal"
    bas = (texte + "\n" + erreurs).lower()
    if "usage limit" in bas or "rate limit" in bas:
        return "erreur", "Limite d'utilisation de Claude atteinte"
    if code != 0:
        return "erreur", "Claude s'est arrêté (code %d)" % code
    if not fin:
        return "erreur", "Pas de réponse de Claude"
    return "ok", re.sub(r"^OK\s*:?\s*", "", fin)


WA = "/Users/noamoudiz/.claude/scripts/wa.sh"

def whatsapp_messages():
    """Lit les nouveaux messages WhatsApp ICI (Python a l'Accès complet au disque, pas claude -p).
    Lecture seule. Renvoie (depuis, texte) ou lève RuntimeError avec le message d'erreur."""
    import datetime as dt
    try:
        depuis = open(DOSSIER + "/derniere-lecture-whatsapp.txt", encoding="utf-8").read().strip()
        d = dt.datetime.strptime(depuis, "%Y-%m-%d %H:%M")
    except Exception:
        d = dt.datetime.now() - dt.timedelta(hours=24)
    now = dt.datetime.now()
    if now.weekday() in (5, 6, 0):   # samedi, dimanche, lundi : repartir au plus tard du vendredi 00:00
        vendredi = (now - dt.timedelta(days=(now.weekday() - 4) % 7)).replace(hour=0, minute=0, second=0, microsecond=0)
        d = min(d, vendredi)
    depuis = d.strftime("%Y-%m-%d %H:%M")
    r = subprocess.run([WA, "recent", depuis, "-x", "Ensemble Team", "-n", "3000"], capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout).strip().replace("ERREUR : ", "")
        if msg:
            raise RuntimeError(msg)
        # Bug du 04/12/2026 : sans nouveau message, wa.sh sort en erreur SANS rien écrire
        # (l'iPad affichait « Erreur » vide). On vérifie juste que la base WhatsApp est lisible :
        # si oui, c'est qu'il n'y a rien de nouveau.
        import glob
        bases = glob.glob("/Users/noamoudiz/Library/Group Containers/*WhatsApp*/ChatStorage.sqlite")
        for b in bases:
            try:
                open(b, "rb").close()
            except PermissionError:
                raise RuntimeError("le Mac n'a pas le droit de lire WhatsApp (Accès complet au disque)")
            except OSError:
                pass
        return depuis, ""
    return depuis, r.stdout.strip()

def gmail_requete():
    """Requête Gmail « depuis la dernière lecture » (24 h par défaut), calculée ici pour que Claude n'ait rien à deviner."""
    import datetime as dt
    try:
        d = dt.datetime.strptime(open(DOSSIER + "/derniere-lecture-gmail.txt", encoding="utf-8").read().strip(), "%Y-%m-%d %H:%M")
    except Exception:
        d = dt.datetime.now() - dt.timedelta(hours=24)
    q = "after:%d -in:spam -in:trash -category:promotions -category:social -category:forums -category:updates" % int(d.timestamp())
    return d.strftime("%Y-%m-%d %H:%M"), q

def lecture(nom, auto=False):
    """Une seule lecture à la fois ; 15 min max ; journal dans /tmp/lecture.log."""
    if not en_cours.acquire(blocking=False):
        print("relais ->", nom, "-> déjà une lecture en cours", flush=True)
        etat(nom, "erreur", "Une autre lecture est déjà en cours, réessaie dans 2 min")
        return
    try:
        if nom == "lire-ssd" and not auto:
            inv = ssd_inventaire()
            if inv.startswith("ERREUR"):
                etat(nom, "erreur", re.sub(r"^ERREUR\s*:?\s*", "", inv))
                return
            if inv == "PAREIL":
                etat(nom, "ok", "Rien de nouveau sur le SSD")
                print("relais ->", nom, "-> rien de nouveau", flush=True)
                return
        fichier, outils, chrome = LECTURES[nom]
        consigne = open("%s/mac/%s" % (DOSSIER, fichier), encoding="utf-8").read()
        if nom == "lire-gmail":
            depuis, q = gmail_requete()
            consigne += "\n\nGMAIL — mails depuis %s (heure de Paris). Requête search_threads à utiliser : %s\n" % (depuis, q)
        if nom == "lire-whatsapp":
            try:
                depuis, msgs = whatsapp_messages()
            except Exception as e:
                etat(nom, "erreur", "WhatsApp non lu : %s" % e)
                print("relais ->", nom, "-> erreur WhatsApp", e, flush=True)
                return
            if not msgs:
                # rien de nouveau : on ne lance pas Claude (pas de tokens dépensés)
                etat(nom, "ok", "Rien de nouveau sur WhatsApp")
                print("relais ->", nom, "-> rien de nouveau", flush=True)
                return
            consigne += ("\n\nMESSAGES WHATSAPP depuis %s (déjà extraits de l'app, sans « Ensemble Team ») — "
                         "date heure | discussion | auteur | message :\n%s\n" % (depuis, msgs or "(aucun nouveau message)"))
        cmd = [CLAUDE, "-p", consigne, "--model", "sonnet", "--allowedTools", outils, "--output-format", "json"]
        if chrome:
            cmd.append("--chrome")
        debut = time.time()
        etat(nom, "en cours")
        annulees.discard(nom)
        def lancer_claude(env=None):
            p = subprocess.Popen(cmd, cwd=DOSSIER, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, env=env)
            procs[nom] = p
            try:
                out, err = p.communicate(timeout=900)
            except subprocess.TimeoutExpired:
                p.kill(); p.communicate()
                raise
            finally:
                procs.pop(nom, None)
            return p, out, err
        p, out, err = lancer_claude()
        cle = cle_longue()
        if p.returncode != 0 and nom not in annulees and cle and connexion_expiree((out or "") + (err or "")):
            print("relais ->", nom, "-> connexion expirée, nouvel essai avec la clé longue durée", flush=True)
            import os
            p, out, err = lancer_claude(dict(os.environ, CLAUDE_CODE_OAUTH_TOKEN=cle))
        if nom in annulees:
            annulees.discard(nom)
            # fichiers peut-être à moitié écrits : on revient à la version du dépôt
            if nom == "lire-facturenet":
                subprocess.run(["git", "-C", DOSSIER, "checkout", "--", "data/factures.json"])
            elif nom == "lire-gmail":
                subprocess.run(["git", "-C", DOSSIER, "checkout", "--", "semaine.json", "derniere-lecture-gmail.txt"])
            elif nom == "lire-trello":
                subprocess.run(["git", "-C", DOSSIER, "checkout", "--", "semaine.json", "data/production.json"])
            elif nom == "lire-ssd":
                subprocess.run(["git", "-C", DOSSIER, "checkout", "--", "data/ssd.json"])
            print("relais ->", nom, "-> annulée depuis l'iPad", flush=True)
            return
        r = subprocess.CompletedProcess(cmd, p.returncode, out, err)
        texte, conso = r.stdout or "", ""
        try:
            j = json.loads(texte)
            texte = j.get("result") or ""
            u = j.get("usage") or {}
            conso = "tokens : %d lus (dont %d en cache), %d écrits, %d tours, coût API ~%.2f $" % (
                (u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0) + (u.get("cache_creation_input_tokens") or 0),
                u.get("cache_read_input_tokens") or 0, u.get("output_tokens") or 0, j.get("num_turns") or 0, j.get("total_cost_usd") or 0)
        except ValueError:
            pass
        sortie = texte + "\n" + conso + "\n" + (r.stderr or "")
        with open("/tmp/lecture.log", "a") as log:
            log.write("\n=== %s %s ===\n%s\n" % (time.strftime("%Y-%m-%d %H:%M"), nom, sortie))
        st, msg = raison(texte, r.returncode, r.stderr or "")
        if nom == "lire-ssd" and st == "ok":
            ssd_inventaire("--ok")
        etat(nom, st, msg)
        print("relais ->", nom, "-> %s en %d s : %s" % (st, time.time() - debut, msg), flush=True)
    except subprocess.TimeoutExpired:
        etat(nom, "erreur", "Trop long (plus de 15 min), arrêté")
        print("relais ->", nom, "-> trop long", flush=True)
    except Exception as e:
        etat(nom, "erreur", "Problème sur le Mac : %s" % e)
        print("relais ->", nom, "-> erreur :", e, flush=True)
    finally:
        en_cours.release()


def lancer(url=URL):
    cle = VIDEO if url == URL else url
    r = subprocess.run(["osascript", "-e", SCRIPT % (cle, url)], capture_output=True, text=True, timeout=20)
    if r.returncode != 0:
        print("script Chrome en erreur :", (r.stderr or "").strip()[:200], flush=True)
        # pas de droit d'automatisation : on ouvre simplement le lien
        subprocess.run(["open", "-a", "Google Chrome", url])
        return "ouvert (open)"
    return r.stdout.strip()


# Page ouverte par l'iPad en direct (Wi-Fi) quand internet ne passe pas
PAGE = """<!DOCTYPE html><html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">
<title>Musique</title><style>body{margin:0;background:#0b0b0d;color:#fff;font-family:-apple-system,sans-serif;text-align:center;padding-top:28vh}
h1{font-size:44px;margin:0 0 16px}p{font-size:24px;color:#aaa}</style></head><body><h1>%s</h1><p>%s</p></body></html>"""


class H(BaseHTTPRequestHandler):
    def do_GET(self):
        chemin, _, q = self.path.partition("?")
        if chemin == "/musique":
            url = (urllib.parse.parse_qs(q).get("u") or [URL])[0]
            code = 200
            try:
                if url != URL and not AUTORISES.match(url):
                    code, titre, texte = 400, "Lien refusé", "Seuls les liens YouTube sont acceptés."
                else:
                    print("wifi -> musique ->", lancer(url), flush=True)
                    titre, texte = "Musique lancée ✓", "Tu peux revenir au dashboard."
            except Exception as e:
                print("wifi -> erreur :", e, flush=True)
                code, titre, texte = 500, "Le Mac n'a pas réussi", "Chrome ne répond pas sur le Mac."
            corps = (PAGE % (titre, texte)).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(corps)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(corps)
        elif self.path.startswith("/lofi"):
            try:
                etat = lancer()
                code = 200
            except Exception as e:
                etat, code = "erreur : %s" % e, 500
            print("lofi ->", etat, flush=True)
            self.send_response(code)
            self.send_header("Content-Type", "image/gif")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(GIF)
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, *a):
        pass


def traiter(msg, gh_id=None):
    """Exécute une demande de l'iPad (reçue par ntfy.sh, ou par GitHub avec gh_id)."""
    if msg.startswith("stop-") and ("lire-" + msg[5:]) in LECTURES:
        nom = "lire-" + msg[5:]
        p = procs.get(nom)
        if p:
            annulees.add(nom)
            p.kill()
            etat(nom, "erreur", "Lecture annulée")
        print("relais ->", msg, "->", "arrêtée" if p else "rien à arrêter", flush=True)
    elif msg in LECTURES:
        if msg not in procs:
            if gh_id:
                demandes_gh[msg] = gh_id
            else:
                demandes_gh.pop(msg, None)
        print("relais ->", msg, "-> lancée" + (" (par GitHub)" if gh_id else ""), flush=True)
        threading.Thread(target=lecture, args=(msg,), daemon=True).start()
    elif msg == "lofi":
        print("relais -> lofi ->", lancer(), flush=True)
    elif AUTORISES.match(msg):
        print("relais -> lien ->", lancer(msg), flush=True)
    else:
        print("relais -> ignoré (lien non autorisé)", flush=True)


VIEUX = 300   # une demande de plus de 5 min (Mac en veille) n'est plus exécutée


def ecouter_relais():
    """Écoute ntfy.sh en continu ; reconnecte tout seul et rattrape les demandes arrivées pendant la coupure."""
    base = "https://ntfy.sh/%s/json" % NTFY_TOPIC
    attente, dernier = 2, None
    while True:
        try:
            with urllib.request.urlopen(base + ("?since=" + dernier if dernier else ""), timeout=90) as flux:
                attente = 2
                for ligne in flux:
                    try:
                        ev = json.loads(ligne.decode("utf-8"))
                    except ValueError:
                        continue
                    if ev.get("event") != "message":
                        continue
                    dernier = ev.get("id") or dernier
                    if time.time() - (ev.get("time") or 0) > VIEUX:
                        continue
                    try:
                        traiter(ev.get("message", "").strip())
                    except Exception as e:
                        print("demande en erreur :", e, flush=True)
        except Exception as e:
            print("relais coupé :", e, flush=True)
            time.sleep(attente)
            attente = min(attente * 2, 60)


# ---------- Relais de secours : branche « relais » du dépôt GitHub ----------
# 21/12/2026 : l'iPad (iOS 12) n'arrivait plus à joindre ntfy.sh. Il écrit alors commande.json sur cette branche
# (il faut sa clé GitHub, donc personne d'autre ne peut le faire) ; le Mac répond dans etat.json.
# Tout passe par des objets git : le dossier de travail et la branche main ne sont jamais touchés.
BRANCHE = "relais"
REF = "refs/relais/tip"
demandes_gh = {}   # lecture -> numéro de la demande GitHub en cours
gh_verrou = threading.Lock()


def git(*args, **kw):
    kw.setdefault("timeout", 40)
    r = subprocess.run(["git", "-C", DOSSIER] + list(args), capture_output=True, text=True, **kw)
    if r.returncode != 0:
        raise RuntimeError((r.stderr or "git").strip()[-200:])
    return r.stdout.strip()


def gh_fetch():
    git("fetch", "-q", "--no-write-fetch-head", "origin", "+refs/heads/%s:%s" % (BRANCHE, REF))
    return git("rev-parse", REF)


def gh_lire(tip, fichier):
    try:
        return json.loads(git("show", "%s:%s" % (tip, fichier)))
    except (RuntimeError, ValueError):
        return {}


def gh_etat(court, st, msg):
    with gh_verrou:
        for essai in range(4):
            tip = gh_fetch()
            e = gh_lire(tip, "etat.json")
            e[court] = {"id": demandes_gh.get("lire-" + court), "st": st, "msg": msg[:120]}
            blob = git("hash-object", "-w", "--stdin", input=json.dumps(e, ensure_ascii=False, indent=1) + "\n")
            lignes = [l for l in git("ls-tree", tip).splitlines() if not l.endswith("\tetat.json")]
            arbre = git("mktree", input="\n".join(lignes + ["100644 blob %s\tetat.json" % blob]) + "\n")
            c = git("commit-tree", arbre, "-p", tip, "-m", "Mac : %s %s" % (court, st))
            try:
                git("push", "-q", "origin", "%s:refs/heads/%s" % (c, BRANCHE))
                return
            except RuntimeError:
                if essai == 3:
                    raise
                time.sleep(1)


def ecouter_github():
    vu, fait, premier = None, None, True
    while True:
        try:
            sha = git("ls-remote", "origin", "refs/heads/" + BRANCHE, timeout=8).split("\t")[0]
            if sha and sha != vu:
                with gh_verrou:
                    tip = gh_fetch()
                    c = gh_lire(tip, "commande.json")
                    quand = git("log", "-1", "--format=%ct", tip, "--", "commande.json")
                vu = tip
                if c.get("id") and c["id"] != fait:
                    fait = c["id"]
                    if not premier and time.time() - int(quand or 0) < VIEUX:
                        traiter(str(c.get("cmd", "")).strip(), str(c["id"]))
            premier = False
        except Exception as e:
            print("relais GitHub :", e, flush=True)
            time.sleep(3)
        time.sleep(2)


if __name__ == "__main__":
    threading.Thread(target=ecouter_relais, daemon=True).start()
    threading.Thread(target=ecouter_github, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()
