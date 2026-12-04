# Monitoring

Réalisé avec Prometheus, kube-state-metrics et Grafana : manifests dans `k8s/monitoring/`,
mode d'emploi dans `docs/supervision.md`.

Indicateurs attendus :
- disponibilité et santé du backend ;
- nombre de requêtes HTTP ;
- latence des requêtes ;
- taux d'erreurs ;
- état du pipeline et date de dernière ingestion ;
- état des services déployés.

Le monitoring de l'application et le dashboard métier React sont deux éléments distincts et tous deux attendus.
