#!/usr/bin/env bash
# Installe K3s (Kubernetes léger) dans l'Ubuntu de WSL et prépare le kubeconfig de Jenkins.
# À lancer dans Ubuntu, depuis le dossier du dépôt :  bash scripts/install-k3s.sh
# Le script ne montre jamais le contenu du kubeconfig : il l'écrit dans un fichier lisible par
# vous seul, que vous donnez ensuite à Jenkins (docs/installation-poste.md, étape 3).
set -euo pipefail

K3S_VERSION="${K3S_VERSION:-v1.31.4+k3s1}"
JENKINS_KUBECONFIG="${HOME}/kubeconfig-jenkins.yaml"

if [ "$(ps -p 1 -o comm=)" != "systemd" ]; then
  echo "systemd n'est pas actif dans cette Ubuntu. Voir docs/installation-poste.md, étape 1." >&2
  exit 1
fi

echo "==> Compatibilité avec Docker Desktop"
# L'intégration WSL de Docker Desktop monte /Docker/host avec « C:\Program Files » dans ses
# options : l'espace non échappée donne 7 champs dans /proc/mounts au lieu de 6, et le kubelet
# refuse de démarrer (« wrong number of fields (expected 6, got 7) »). On démonte ce point avant
# chaque démarrage de K3s ; le « - » ignore l'échec s'il n'est pas monté.
sudo mkdir -p /etc/systemd/system/k3s.service.d
printf '[Service]\nExecStartPre=-/bin/umount /Docker/host\n' \
  | sudo tee /etc/systemd/system/k3s.service.d/docker-desktop.conf >/dev/null
sudo systemctl daemon-reload

echo "==> Installation de K3s ${K3S_VERSION}"
# traefik et servicelb désactivés : l'app est exposée par des NodePort, ça économise la mémoire.
curl -sfL https://get.k3s.io | INSTALL_K3S_VERSION="${K3S_VERSION}" sh -s - \
  --write-kubeconfig-mode 600 \
  --tls-san k3s.local \
  --disable traefik \
  --disable servicelb

echo "==> kubeconfig de l'utilisateur ($HOME/.kube/config)"
mkdir -p "${HOME}/.kube"
sudo cat /etc/rancher/k3s/k3s.yaml > "${HOME}/.kube/config"
chmod 600 "${HOME}/.kube/config"
export KUBECONFIG="${HOME}/.kube/config"
grep -q "KUBECONFIG=" "${HOME}/.bashrc" || echo 'export KUBECONFIG="$HOME/.kube/config"' >> "${HOME}/.bashrc"

echo "==> Attente du nœud"
for _ in $(seq 1 60); do
  if kubectl get nodes 2>/dev/null | grep -q " Ready "; then break; fi
  sleep 5
done
kubectl get nodes

echo "==> kubeconfig pour Jenkins (${JENKINS_KUBECONFIG})"
# Jenkins tourne dans Docker Desktop : il joint K3s par le nom k3s.local (voir jenkins/.env).
sed 's#https://127.0.0.1:6443#https://k3s.local:6443#' "${HOME}/.kube/config" > "${JENKINS_KUBECONFIG}"
chmod 600 "${JENKINS_KUBECONFIG}"

IP="$(hostname -I | awk '{print $1}')"
cat <<MSG

K3s est installé.
  IP de cette Ubuntu : ${IP}
  -> à mettre dans jenkins/.env :  K3S_IP=${IP}
  -> dashboard, une fois déployé : http://${IP}:30851
  Fichier à donner à Jenkins : ${JENKINS_KUBECONFIG}
     (depuis Windows : \\\\wsl\$\\Ubuntu${JENKINS_KUBECONFIG//\//\\})
  Effacez-le une fois la credential créée :  rm ${JENKINS_KUBECONFIG}
MSG
