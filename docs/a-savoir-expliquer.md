# Ce que tu dois savoir expliquer

Les questions qu'un formateur peut poser sur ce projet, avec une réponse courte et l'endroit où
creuser. Chaque réponse tient en deux ou trois phrases à l'oral. Si tu sais dire « pourquoi »
pour chaque ligne du tableau de la section 1, tu sais défendre le projet.

## 1. Le projet en 30 secondes

> Une plateforme qui collecte toutes les 5 minutes l'état des ~5 000 vélos Dott de Paris et la
> météo. Elle nettoie les données, garde l'état courant dans PostgreSQL et l'historique dans
> Cassandra, et expose le tout par une API FastAPI lue par un dashboard Streamlit. Chaque commit
> sur `dev` passe dans Jenkins : tests, SonarQube avec Quality Gate, images sur Docker Hub,
> déploiement sur un cluster K3s, vérification. Cassandra tourne sur 3 nœuds en RF = 3, et
> Prometheus et Grafana surveillent l'application.

| Brique | Choix | Pourquoi, en une phrase |
|---|---|---|
| Langage | Python 3.12 partout | un seul langage, une seule chaîne de tests et de couverture |
| ETL | Pandas | demandé, et parfait pour nettoyer un tableau de 5 000 lignes |
| État courant | PostgreSQL | le dashboard fait des filtres et des agrégats sur l'état présent : c'est le métier d'une base relationnelle |
| Historique | Cassandra | beaucoup d'écritures en ajout (≈ 1,4 million de lignes par jour), une lecture par clé connue, réplication native |
| API | FastAPI | rapide à écrire, documentation OpenAPI automatique sur `/docs` |
| Dashboard | Streamlit + Plotly + PyDeck | tout en Python, plus rapide à écrire que React |
| CI | Jenkins + SonarQube en conteneurs | demandé ; aucun service payant |
| Cluster | K3s dans l'Ubuntu de WSL2 | un vrai Kubernetes, léger, gratuit, accepté par le formateur |
| Supervision | Prometheus + Grafana | demandé ; distinct du dashboard métier |

## 2. Données et ETL

**D'où viennent les données ?**
- Le flux public GBFS de Dott pour Paris (`free_bike_status`) et l'API Open-Meteo.
- Les clients HTTP sont ceux du starter. Ils lèvent une erreur claire en cas de souci réseau, de
  code HTTP en erreur ou de JSON invalide.
→ [donnees.md](donnees.md) § 1

**Quelles transformations ?**
- Batterie : fraction × 100. Autonomie : mètres / 1000.
- Dates en UTC, doublons de `bike_id` retirés (on garde le plus récent).
- Coordonnées hors de Paris écartées.
- Statut « disponible » = ni désactivé ni réservé ; niveau critique sous 20 %.
→ [donnees.md](donnees.md) § 3

**« Disponible », c'est fiable ?**
- C'est une estimation. Un vélo peut être hors service sans que le flux le dise.
- Le flux public semble masquer les vélos indisponibles : les KPI « désactivés » et « réservés »
  sont souvent à 0. Cela reflète la source, pas un bug.

**Que se passe-t-il si une source tombe ?**
- La collecte ne plante jamais. Elle écrit un statut dans `ingestion_runs` :
  - `ok` : tout est passé ;
  - `partiel` : la météo ou Cassandra a échoué, mais les véhicules sont à jour ;
  - `erreur` : Dott est injoignable, l'état précédent reste affiché.
- Le dashboard montre la date de la dernière collecte.

**Pourquoi deux bases, et comment restent-elles cohérentes ?**
- Il n'y a pas de réplication entre elles : **l'ETL écrit dans les deux**, à partir du même
  tableau nettoyé.
- Ordre d'écriture : PostgreSQL d'abord (ce que voit le dashboard), Cassandra ensuite, le statut
  de la collecte en dernier.
- Si Cassandra est absente, seul l'historique d'un véhicule devient indisponible.
→ [donnees.md](donnees.md) § 4

## 3. Cassandra : la partie la plus questionnée

**Pourquoi la clé de partition est `(bike_id, day)` ?**
- L'historique d'un vélo sur une journée tient dans une partition de taille bornée : 288 lignes
  par jour, à une collecte toutes les 5 minutes.
- Avec `bike_id` seul, la partition grossirait sans fin.
- Le clustering `ingested_at DESC` rend les dernières remontées dans l'ordre, sans tri.

**RF et niveau de cohérence, quelle différence ?**
- RF = **combien de copies** de chaque ligne. Il est réglé une fois, sur le keyspace. Ici 3 :
  une copie par nœud.
- CL = **combien de copies doivent répondre** pour qu'une requête réussisse. Il est choisi à
  chaque requête : `ONE` = 1, `QUORUM` = 2, `ALL` = 3.
- Une écriture part toujours vers les 3 réplicas. Le CL fixe seulement combien d'accusés de
  réception on attend.
→ [cassandra.md](cassandra.md) § 4

**Les deux règles à réciter**
1. **Disponibilité** : une requête passe si au moins CL réplicas sont vivants. `ONE` tolère 2
   pannes, `QUORUM` 1, `ALL` aucune.
2. **Fraîcheur** : une lecture voit toujours la dernière écriture si **CL écriture + CL lecture
   > RF**. `QUORUM` + `QUORUM` = 4 > 3 : toujours à jour. `ONE` + `QUORUM` = 3 : pas garanti.

**Raconte les 5 scénarios**

| # | Situation | Ce qu'on a vu | La leçon |
|---|---|---|---|
| 1 | 3 nœuds | tout réussit | tous les niveaux sont atteignables |
| 2 | 1 nœud arrêté | `ONE` et `QUORUM` réussissent, `ALL` échoue tout de suite (`Unavailable`, 2 vivants sur 3) | `QUORUM` survit à une panne ; le refus est immédiat, sans attente |
| 3 | retour du nœud | les lignes écrites pendant son absence sont sur lui | rattrapage automatique (hinted handoff, read repair) : cohérence à terme |
| 4 | 2 nœuds arrêtés | seul `ONE` réussit | disponibilité maximale, mais une seule copie tant que les autres sont absents |
| 5 | seul nœud à jour isolé | `ONE` et même `QUORUM` lisent l'ancienne valeur ; `ALL` échoue ; au retour, `ALL` lit la bonne valeur et corrige les copies | écrire en `ONE` puis lire en `QUORUM` ne garantit rien (1 + 2 = 3) |

→ [cassandra-scenarios.md](cassandra-scenarios.md)

**Au scénario 5, la première lecture en `ONE` a renvoyé la bonne valeur. Pourquoi ?**
- Le coordinateur ne lit pas forcément sa propre copie. Il interroge le réplica qu'il juge le
  plus rapide (*dynamic snitch*), ici celui qui était à jour.
- Une lecture `ONE` *peut* être périmée, sans l'être à chaque fois. Pour le montrer à coup sûr,
  on a isolé le nœud à jour avec `nodetool disablegossip`.

**Hinted handoff, read repair, repair : c'est quoi ?**
- **Hinted handoff** : le coordinateur garde une note pour un réplica absent et la lui rejoue à
  son retour.
- **Read repair** : quand une lecture voit des copies différentes, la plus récente gagne
  (horodatage, *last write wins*) et les autres sont réécrites.
- **Repair** (`nodetool repair -full`) : comparaison complète des copies. Utilisé une fois après
  le passage de 1 à 3 nœuds, pour recopier l'historique : 31 secondes.

**Comment le keyspace est passé de RF = 1 à RF = 3 ?**
- `CREATE KEYSPACE IF NOT EXISTS` ne modifie pas un keyspace qui existe déjà.
- L'ETL lit donc le RF actuel dans `system_schema.keyspaces` et lance un `ALTER KEYSPACE` s'il
  diffère. Le code est testé.
- Puis un `nodetool repair -full` recopie l'historique.

**L'ETL écrit en quel niveau, et pourquoi ?**
- `LOCAL_ONE`, le défaut du driver.
- La collecte continue même avec 2 nœuds en panne. Une valeur périmée quelques minutes ne gêne
  pas un tableau de bord de vélos.
- Une banque choisirait `QUORUM` + `QUORUM`.

**Pourquoi un StatefulSet pour Cassandra ?**
- Chaque nœud garde son nom (`cassandra-0`, `-1`, `-2`), son volume et son DNS stable
  (`cassandra-0.cassandra`, service headless).
- Un nœud qui redémarre revient avec ses données et la même identité : même Host ID, même si
  l'IP change.
- `OrderedReady` : un nœud ne démarre que quand le précédent est `UN`.

## 4. Tests et qualité

**Que testez-vous, et quelle couverture ?**
- 137 tests pytest, 99 % de couverture : ETL, règles métier, stockage PostgreSQL et Cassandra,
  API, client du dashboard.
- Les bases sont simulées : SQLite pour PostgreSQL, faux driver pour Cassandra. Les tests
  tournent en 6 secondes, sans Docker.
→ [ci-cd.md](ci-cd.md) § 2

**Qu'est-ce qui est exclu de la couverture, et pourquoi ?**
- L'écran Streamlit `frontend/app.py`, vérifié par la recette.
- Sa logique est dans `frontend/api_client.py`, qui est testé.
- L'exclusion est écrite dans `sonar-project.properties` et `.coveragerc`, comme le sujet l'autorise.

**C'est quoi le Quality Gate ?**
- Un ensemble de conditions que SonarQube vérifie à chaque analyse : couverture ≥ 80 %,
  duplication ≤ 3 %, 0 problème bloquant, fiabilité et sécurité notées A.
- Le scanner attend le verdict (`sonar.qualitygate.wait=true`). S'il est rouge, le pipeline
  s'arrête **avant** de construire les images.

**Un exemple où le gate a servi ?**
- Au premier essai, il a trouvé 7 « bugs » : le test `v != v` utilisé pour détecter un NaN.
- Il a été remplacé par `rules.is_nan()`, plus lisible.

## 5. La chaîne CI/CD

**Décris le pipeline**
- Checkout (calcul du tag) → Préparation (venv) → Tests → Analyse SonarQube (gate) → Build Docker
  (3 images) → Publication Docker Hub → Déploiement K3s → Vérification (`/api/health` et santé du
  dashboard).
- Une étape en échec arrête tout : la version en ligne reste la précédente.
→ [ci-cd.md](ci-cd.md) § 1

**Comment Jenkins sait qu'il y a un push ?**
- Il tourne en local, sans adresse publique : GitHub ne peut pas l'appeler (pas de webhook).
- Il regarde donc la branche `dev` toutes les 2 minutes (`pollSCM`).
- *Build Now* le lance tout de suite pour une démo.

**Comment sont taguées les images ?**
- `<version>-<commit court>`, par exemple `1.0.0-7f14062`. La version vient du fichier `VERSION`.
- On sait toujours quel commit tourne, et revenir en arrière = redéployer un ancien tag.

**Où sont les secrets ?**
- Jamais dans le dépôt, les images ou les logs.
- Dans Jenkins, 3 credentials :
  - `sonar-token` (Secret text) ;
  - `dockerhub` (identifiant + jeton) ;
  - `kubeconfig-k3s` (Secret file).
- Dans Kubernetes, le Secret `urban-secrets` (mot de passe PostgreSQL), créé par un script à
  saisie masquée.
- Jenkins masque les valeurs dans les logs (`****`).
- Le jeton Docker Hub passe par l'entrée standard (`--password-stdin`), jamais en argument.
→ [ci-cd.md](ci-cd.md) § 4

## 6. Kubernetes

**Qu'est-ce qui tourne dans le cluster ?**
- PostgreSQL (StatefulSet, 1 pod), Cassandra (StatefulSet, 3 pods).
- API (Deployment, 2 pods), dashboard (Deployment, 1 pod).
- Collecte (CronJob, toutes les 5 minutes).
- Prometheus, kube-state-metrics, Grafana.
- Le tout dans le namespace `urban-mobility`.
→ [kubernetes.md](kubernetes.md) § 1

**StatefulSet ou Deployment, comment tu choisis ?**
- Ça dépend de l'état. Une base a besoin d'un nom et d'un disque stables : StatefulSet.
- L'API et le dashboard sont sans état, n'importe quel pod en remplace un autre : Deployment.

**Pourquoi un CronJob pour la collecte ?**
- Une collecte est une tâche qui finit : un CronJob en lance une toutes les 5 minutes.
- `concurrencyPolicy: Forbid` empêche deux collectes en même temps.
- `activeDeadlineSeconds: 280` coupe une collecte bloquée avant la suivante.

**Readiness et liveness, quelle différence ?**
- Readiness = « je peux recevoir du trafic ? ». L'API répond 503 sur `/api/health` si
  PostgreSQL est perdu : elle sort du Service, sans redémarrer.
- Liveness = « faut-il me redémarrer ? ». Pour l'API, seul le port est testé : une panne de base
  ne doit pas la faire redémarrer en boucle.

**Comment se passe une mise à jour, et le retour arrière ?**
- Mise à jour progressive (`maxUnavailable: 0`, `maxSurge: 1`) : l'ancien pod ne s'arrête que
  quand le nouveau est prêt, donc pas de coupure.
- Retour arrière : `bash scripts/rollback-k8s.sh` (`kubectl rollout undo`).
- Essai réel : 35 secondes, puis retour à la version courante avec
  `bash scripts/deploy-k8s.sh liambatisse 1.0.0-7f14062` en 26 secondes.
→ [kubernetes.md](kubernetes.md) § 4

**Un déploiement redémarre-t-il les bases ?**
- Non. La version était d'abord écrite dans le modèle des pods, ce qui recréait PostgreSQL et
  Cassandra à chaque build : un repair Cassandra a échoué à cause de ça.
- Elle est maintenant notée en annotation sur l'objet. Kubernetes ne recrée que ce qui a
  vraiment changé.

**Pourquoi NodePort et pas Ingress ?**
- Traefik et le load balancer de K3s sont désactivés pour économiser la mémoire.
- Windows atteint directement l'IP de l'Ubuntu de WSL sur les ports 30800, 30851, 30900 et 30300.

**Le problème le plus dur rencontré ?**
- K3s plantait au démarrage dans WSL avec Docker Desktop : le montage `/Docker/host` de Docker
  Desktop casse la lecture de `/proc/mounts` par le kubelet.
- Correctif : un drop-in systemd démonte ce point avant le lancement de K3s. Il est documenté et
  automatisé dans `scripts/install-k3s.sh`.

## 7. Supervision

**Quelle différence entre Grafana et le dashboard Streamlit ?**
- Streamlit montre **les vélos**, pour l'opérateur.
- Grafana montre **la santé de l'application**, pour l'exploitant : API, bases, collecte, pods.

**Comment Prometheus trouve ses cibles ?**
- Prometheus *tire* les métriques toutes les 15 s (modèle pull).
- Il découvre lui-même les pods de l'API via l'API Kubernetes (`kubernetes_sd`, label `app=api`)
  et lit leur `/metrics`.
- kube-state-metrics traduit l'état des objets Kubernetes en métriques : pod prêt, réplicas,
  dernier succès du CronJob.
- Ses droits sont en lecture seule et limités au namespace.

**Quelles métriques, et pourquoi ?**
- Les « signaux d'or » de l'API : trafic (requêtes/s), latence (p50 et p95), erreurs (taux de
  5xx).
- Plus ce qui est propre au projet : âge de la dernière collecte, bases joignables, nœuds
  Cassandra prêts, échecs du CronJob.
→ [supervision.md](supervision.md)

**Montre une panne**
- `kubectl -n urban-mobility scale statefulset/cassandra --replicas=2` : en moins d'une minute,
  le panneau « Cassandra : nœuds prêts » passe à 2, en orange.

## 8. Les limites, à dire avant qu'on te les fasse remarquer

- **Un seul nœud K3s** :
  - les 3 pods Cassandra sont sur la même machine. La réplication est démontrée, mais une panne
    du PC arrête tout ;
  - en production, il faudrait 3 machines et une stratégie `NetworkTopologyStrategy`.
- **Jenkins local** : scrutation toutes les 2 minutes au lieu d'un webhook.
- **Pas de HTTPS ni d'authentification sur l'API et le dashboard** : hors périmètre pour une démo
  locale.
- **« Disponible » est une estimation**, et le flux public masque les vélos indisponibles.
- **Historique Cassandra limité à 14 jours** (TTL), pour ne pas remplir le disque du poste.

## 9. La démo en 2 minutes (dans Ubuntu)

```bash
kubectl -n urban-mobility get pods                              # tout est Running
kubectl -n urban-mobility exec cassandra-0 -- nodetool status urban_mobility   # 3 × UN, 100 %
kubectl -n urban-mobility rollout history deployment/api        # une révision par version
bash scripts/rollback-k8s.sh                                    # retour arrière
bash scripts/deploy-k8s.sh liambatisse <tag courant>            # puis retour à la version courante
```

Puis, dans le navigateur :
- le dashboard `:30851` ;
- l'API `:30800/docs` ;
- Grafana `:30300` ;
- Jenkins `localhost:8080`, avec la Stage View ;
- SonarQube `localhost:9000`, avec le Quality Gate.
