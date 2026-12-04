# Installer la chaîne CI/CD sur le poste

Ce guide monte, sur le PC Windows, tout ce dont le pipeline a besoin : WSL préparé, K3s (le
cluster Kubernetes), Jenkins et SonarQube. Il se fait une fois, dans l'ordre. Compter une heure.

Règle pour tout le guide : les mots de passe et les jetons se tapent dans l'interface de Jenkins ou
de SonarQube, ou dans une invite qui ne les affiche pas. Ils ne vont jamais dans un fichier du
dépôt, une capture d'écran ou un message.

| Où | Quoi |
|---|---|
| Windows (PowerShell) | `.wslconfig`, Docker Desktop |
| Ubuntu (WSL) | K3s, `kubectl`, le Secret Kubernetes |
| Docker Desktop | Jenkins (http://localhost:8080) et SonarQube (http://localhost:9000) |

## Étape 1 — Préparer le PC

1. Créer `C:\Users\<vous>\.wslconfig` (Bloc-notes, sans extension `.txt`) :

   ```ini
   [wsl2]
   memory=10GB
   processors=8
   swap=4GB
   ```

   Docker Desktop et Ubuntu partagent cette mémoire. 10 Go laissent 5 Go à Windows.

2. Activer systemd dans Ubuntu (K3s en a besoin). Vérifier d'abord : si `ps -p 1 -o comm=`
   répond déjà `systemd`, passer au point 4. Sinon, ajouter la section à la fin du fichier
   (`tee -a` : les autres réglages de `/etc/wsl.conf`, comme `[user]`, sont conservés) :

   ```bash
   printf '\n[boot]\nsystemd=true\n' | sudo tee -a /etc/wsl.conf
   ```

3. Redémarrer WSL depuis PowerShell : `wsl --shutdown`, puis rouvrir Ubuntu.
   `ps -p 1 -o comm=` doit répondre `systemd`.
4. Docker Desktop : *Settings → Resources → WSL integration*, activer « Ubuntu ». Dans
   *Settings → Kubernetes*, laisser Kubernetes **désactivé** (il entrerait en conflit avec K3s).

## Étape 2 — Installer K3s dans Ubuntu

Dans Ubuntu, cloner le dépôt puis lancer le script :

```bash
git clone https://github.com/Guylvain/efrei-real-time-urban-mobility-starter.git
cd efrei-real-time-urban-mobility-starter
bash scripts/install-k3s.sh
```

Le script installe K3s v1.31, vérifie que le nœud est `Ready`, et affiche :

- **l'IP de l'Ubuntu** (par exemple `172.27.64.5`), à noter pour l'étape 3 ;
- le chemin de **`kubeconfig-jenkins.yaml`**, le fichier qui donnera à Jenkins l'accès au cluster.

Vérifier : `kubectl get nodes` montre un nœud `Ready`.

Créer ensuite le Secret de l'application (le mot de passe PostgreSQL du cluster, tapé sans écho) :

```bash
bash scripts/creer-secret-k8s.sh
```

## Étape 3 — Lancer Jenkins et SonarQube

Dans PowerShell, à la racine du dépôt (le clone Windows, ou `\\wsl$\Ubuntu\home\<vous>\...`) :

```bash
cd jenkins
copy .env.example .env
notepad .env
```

Mettre l'IP notée à l'étape 2 : `K3S_IP=172.27.64.5`. Puis :

```bash
docker compose up -d --build
```

La première construction prend 5 à 10 minutes (Jenkins, ses plugins, kubectl, sonar-scanner).

Vérifier que Jenkins joint K3s (une réponse JSON `401 Unauthorized` est la bonne réponse : le
serveur répond, il demande juste des identifiants) :

```bash
docker compose exec jenkins curl -sk https://k3s.local:6443/version
```

> L'IP de l'Ubuntu peut changer après un redémarrage du PC. Si Jenkins n'atteint plus K3s :
> `hostname -I` dans Ubuntu, corriger `jenkins/.env`, puis `docker compose up -d`.

### 3a — SonarQube

1. Ouvrir http://localhost:9000 (2 minutes de démarrage). Se connecter avec `admin` / `admin`, puis
   choisir un nouveau mot de passe.
2. *My Account → Security* : générer un jeton de type **User Token** (pour le script ci-dessous).
3. Créer le Quality Gate du projet. Dans Ubuntu, à la racine du dépôt (Docker Desktop y rend
   SonarQube joignable sur `localhost:9000`) :

   ```bash
   bash scripts/sonar-quality-gate.sh
   ```

   Coller le jeton quand il est demandé (rien ne s'affiche, c'est normal). Le script crée le gate
   « Urban Mobility » (couverture ≥ 80 %, duplication ≤ 3 %, aucun problème bloquant, fiabilité et
   sécurité notées A) et en fait le gate par défaut. Ce jeton peut ensuite être révoqué.
4. Générer un second jeton, de type **Global Analysis Token** : c'est celui de Jenkins.

### 3b — Docker Hub

Sur https://hub.docker.com : *Account settings → Personal access tokens → Generate new token*,
droits **Read & Write**. Les trois dépôts d'images (`urban-mobility-api`, `-dashboard`, `-etl`) se
créent au premier envoi, en public, ce qui permet à K3s de les télécharger sans identifiants.

### 3c — Jenkins

1. Ouvrir http://localhost:8080. Le mot de passe de déverrouillage s'affiche avec :

   ```bash
   docker compose exec jenkins cat /var/jenkins_home/secrets/initialAdminPassword
   ```

2. Écran des plugins : choisir *Select plugins to install*, puis *None* (ceux du projet sont déjà
   dans l'image). Créer le compte administrateur.
3. *Manage Jenkins → Credentials → System → Global credentials → Add Credentials*, trois fois :

   | ID (exactement) | Type | Contenu |
   |---|---|---|
   | `sonar-token` | Secret text | le Global Analysis Token de SonarQube |
   | `dockerhub` | Username with password | identifiant Docker Hub + le jeton d'accès |
   | `kubeconfig-k3s` | Secret file | le fichier `kubeconfig-jenkins.yaml` de l'étape 2 (depuis Windows : `\\wsl$\Ubuntu\home\<vous>\kubeconfig-jenkins.yaml`) |

   Une fois `kubeconfig-k3s` créé, effacer le fichier dans Ubuntu : `rm ~/kubeconfig-jenkins.yaml`.
4. *New Item* → nom `urban-mobility` → *Pipeline* :
   - *Definition* : Pipeline script from SCM ; *SCM* : Git ;
   - *Repository URL* : `https://github.com/Guylvain/efrei-real-time-urban-mobility-starter.git`
     (dépôt public, pas d'identifiants) ;
   - *Branch Specifier* : `*/dev` ; *Script Path* : `Jenkinsfile`.
5. *Build Now* une première fois. Ensuite, Jenkins regarde `dev` toutes les 2 minutes et relance
   le pipeline à chaque nouveau commit.

## Étape 4 — Vérifier

- Le build est vert dans Jenkins, les 8 étapes affichées dans *Stage View*.
- SonarQube montre le projet « Real-Time Urban Mobility Intelligence », Quality Gate *Passed*, avec
  la version du build (par exemple `1.0.0-a1b2c3d`).
- Docker Hub montre les trois images avec ce tag.
- Le dashboard du cluster s'ouvre depuis Windows : `http://<IP de l'Ubuntu>:30851`
  (API : `http://<IP de l'Ubuntu>:30800/docs`).

## En cas de problème

| Symptôme | À faire |
|---|---|
| `install-k3s.sh` dit que systemd n'est pas actif | refaire l'étape 1, points 2 et 3 |
| `k3s.service failed`, journal : `wrong number of fields (expected 6, got 7)` | montage `/Docker/host` de Docker Desktop (espace dans `C:\Program Files`) : relancer `bash scripts/install-k3s.sh`, qui le démonte avant chaque démarrage de K3s |
| Stage *Préparation* : `python3: not found` | l'image Jenkins n'a pas été reconstruite : `docker compose up -d --build` |
| Stage *Analyse SonarQube* : `Not authorized` | le credential `sonar-token` est faux ou révoqué |
| Stage *Analyse SonarQube* : `QUALITY GATE STATUS: FAILED` | normal si le code ne respecte pas les seuils : le lien affiché mène au détail dans SonarQube |
| Stage *Déploiement K3s* : `Secret urban-secrets absent` | lancer `bash scripts/creer-secret-k8s.sh` dans Ubuntu |
| Stage *Déploiement K3s* : `Unable to connect to the server` | l'IP de l'Ubuntu a changé : voir l'encadré de l'étape 3 |
| Pods en `ImagePullBackOff` | les dépôts Docker Hub sont privés : les passer en public |
