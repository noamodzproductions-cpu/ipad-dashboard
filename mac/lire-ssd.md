LECTURE SSD, lancée depuis le bouton « SSD » de l'écran Avancée de l'iPad, ou toutes les 30 min par le Mac quand des exports ont changé. Pas de Trello, pas de WhatsApp, pas de Chrome. But : dire, pour chaque projet, quelles vidéos existent et à quelle version elles sont, pour que Noam n'ait plus qu'à valider sur l'iPad.

1. `git -C /Users/noamoudiz/ipad-dashboard pull --no-rebase`, puis lis :
   - mac/.ssd-inventaire.json : pour chaque dossier projet du SSD, la liste des fichiers vidéo de son « 99 - Exports » (chemin relatif + date). Les dossiers « bordel » sont déjà retirés : ne les cherche pas.
   - data/production.json : les cartes Trello (carte_id, nom « Client > Projet - prix€ », liste, videos).
   - data/ssd.json s'il existe (la lecture précédente : garde les mêmes noms de vidéos d'une fois sur l'autre).
   Ne lis RIEN d'autre sur le SSD (pas de ls, pas d'ouverture de vidéos) : l'inventaire suffit.

2. RÉFLÉCHIS projet par projet (Noam range ses exports dans « 99 - Exports/V1, V2, V3… » et « VDEF ») :
   - Une vidéo = un livrable. Regroupe ses fichiers à travers les versions (« La Voile V1 » et « La voile V3 » = la même vidéo ; « Miye » = « MiYé »).
   - "v" = sa DERNIÈRE version envoyée : le plus grand numéro entre le dossier (V2, « Interview V2 ») et le nom du fichier (« … V3.mp4 »). "def": true si elle est dans VDEF ou si son nom dit VDEF.
   - V0 = brouillons / tests : ne compte un fichier de V0 que si son nom donne clairement une version ≥ 1 d'un vrai livrable du projet.
   - Ignore ce qui n'est pas un livrable : rushs, brut, timeline, test, vtest, sons (IN/OUT), Voff si c'est une simple variante sans voix d'une vidéo déjà comptée, et les exports qui appartiennent visiblement à un AUTRE projet (ex. « LGC Deco et Design » dans Beauté et bien-être).
   - "nom" = nom court et clair, comme Noam le dirait : sans version, sans date, sans « Pt1 », sans préfixe du projet (« LGC Beauté et bien-être - Miye V5 » → « MiYé ») ; la vidéo récap du projet (nom = nom du projet) → « Récap » s'il y a d'autres vidéos, sinon le nom du projet. Garde l'orthographe des marques (ORAYA, KJ Locks).
   - Projet Trello : "carte_id" de la carte de data/production.json qui correspond (même client ou marque, même mois / même édition ; ex. « Ladurée Pavilllion Gravelle Decembre » = « Ladurée Gravelle · Décembre », « Michalak Novembre (19 novembre 2026) » = « Michalak > Tournage 19 novembre »). Pas sûr = "" (n'invente pas).
   - "client" et "titre" : comme Noam l'écrirait (« Ensemble » / « Central Chapel », « Ladurée » / « Gravelle · Décembre »).

3. Écris data/ssd.json (JSON valide, UTF-8) :
   {"lu":"AAAA-MM-JJ HH:MM" (heure de Paris), "projets":[{"dossier":"<dossier de l'inventaire>", "nom":"<dossier sans la date>", "date":"<date entre parenthèses du dossier ou vide>", "carte_id":"…", "client":"…", "titre":"…", "videos":[{"nom":"Girls at Gravelle", "v":2, "def":false, "le":"<date du fichier le plus récent>"}]}]}
   Un projet sans aucun livrable garde "videos": [].

4. `git -C /Users/noamoudiz/ipad-dashboard add data/ssd.json`, `commit -m "SSD : versions des vidéos"`, `push` (si refusé : pull --no-rebase puis push). N'ajoute aucun autre fichier.

5. Réponds en une seule ligne, la toute dernière : « OK : <N projets, N vidéos ; ce qui a bougé, très court (ex. Girls at Gravelle V2)> ». Si une étape a échoué, ne fais rien de plus et réponds « ERREUR : <raison très courte, en français simple> ».
