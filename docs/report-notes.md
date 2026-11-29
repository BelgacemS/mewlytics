# Notes pour le rapport

Journal tenu à chaque palier, avant le tag. Il sert de base à la rédaction du rapport (étape 43 du plan). Les captures sont dans `captures/`, qui n'est pas versionné.

Pour chaque palier : ce qui est atteint, les preuves (commande et capture), les choix à justifier, les mesures, et ce qui reste à reprendre pour le rapport.

## Palier 10 : un service conteneurisé et déployé

Tag `v0.10.0`, 16/10/2026.

Atteint : le service `catalog` (FastAPI, lecture des tournois, SQLite en mémoire) est conteneurisé, publié sur Docker Hub en amd64 et arm64 par la CI, et déployé dans minikube avec un pod durci.

| Preuve | Commande | Capture |
|---|---|---|
| Image publiée, deux architectures | `docker buildx imagetools inspect belgacems/mewlytics-catalog:0.10.0` | `etape-07-dockerhub.png` (tags `0.10.0` et `0.12.0`), `etape-05-dockerhub.png` (premier tag publié, `0.10.0-rc.1`) |
| Deployment, pod Running avec l'image `0.10.0`, Service | `kubectl -n mewlytics get deploy,pods,svc -o wide` | `etape-06-pods.png` |
| Le pod respecte la PSA `restricted` | `kubectl label --dry-run=server --overwrite ns mewlytics pod-security.kubernetes.io/enforce=restricted` | `etape-06-pods.png` |
| Le service répond | `kubectl -n mewlytics port-forward svc/catalog 8000:8000`, puis `curl` sur `/healthz`, `/api/catalog/tournaments` et `/api/catalog/tournaments/1` | `etape-06-curl.png` |
| Documentation OpenAPI | `/api/catalog/docs` dans le navigateur, via le port-forward | `etape-06-docs.png` |

Choix à justifier :
- FastAPI : validation des entrées et OpenAPI intégrées, peu de code.
- Base « en mémoire d'abord », comme le demande l'énoncé : SQLite en mémoire via SQLAlchemy, avec `StaticPool` et un verrou global. Le même code passera sur MySQL en changeant `DATABASE_URL`.
- Image : Dockerfile multi-stage avec uv, utilisateur non root, lancement direct du Python du venv. Le conteneur démarre avec le système de fichiers en lecture seule.
- Pod durci : seccomp `RuntimeDefault` au niveau du pod (il couvre aussi les conteneurs injectés par Istio), `runAsNonRoot`, `readOnlyRootFilesystem` avec un `emptyDir` sur `/tmp`, `capabilities: drop [ALL]`, requests, limits et probes.
- PSA `restricted` d'abord en `warn` et `audit`. Le mode `enforce` arrive à l'étape 25, une fois tous les workloads vérifiés.
- Chaîne d'approvisionnement : actions GitHub épinglées par SHA, images de base épinglées par digest et tenues à jour par Dependabot, permissions minimales. Le token Docker Hub est dans un environnement GitHub réservé aux tags `v*`.
- Tags d'image immuables, jamais `latest`.
- Cluster : minikube à 4 Go, Istio en mode sidecar plutôt qu'ambient, d'après les mesures de l'étape 2 (voir le README, section Memory).

Mesures : `catalog` utilisait 75 Mi à l'étape 6.

À reprendre pour le rapport : les captures de l'étape 6 datent d'avant Istio (pod en 1/1, sans sidecar). C'est l'état du palier 10, à préciser dans la légende.

## Palier 12 : gateway

Tag `v0.12.0`, 17/10/2026.

Atteint : chaque pod du namespace reçoit un sidecar Istio. Une `Gateway` (Gateway API, classe `istio`) écoute en HTTP sur le port 80, et une `HTTPRoute` envoie `/api/catalog` vers `catalog`. En local, on y accède par `minikube tunnel` à l'adresse `127.0.0.1`.

| Preuve | Commande | Capture |
|---|---|---|
| Requête à travers la gateway : 200 et `server: istio-envoy` | `curl -i http://127.0.0.1/api/catalog/tournaments` | `etape-07-curl.png` |
| `catalog` en 2/2 (application et sidecar), Service `gateway-istio` en LoadBalancer, Gateway `PROGRAMMED True` | `kubectl -n mewlytics get pods,svc,gateway,httproute` | `etape-07-ressources.png` |
| Configuration Istio valide | `istioctl analyze -n mewlytics` | `etape-07-analyze.png` |
| Gateway et sidecars respectent la PSA `restricted` | `kubectl label --dry-run=server --overwrite ns mewlytics pod-security.kubernetes.io/enforce=restricted` | `etape-07-psa.png` |
| Image `0.12.0` publiée, deux architectures | `docker buildx imagetools inspect belgacems/mewlytics-catalog:0.12.0`, run CI 39031694728 | `etape-07-dockerhub.png` |

Choix à justifier :
- Gateway API plutôt que `VirtualService` et `Gateway` d'Istio : c'est l'API standard de Kubernetes, qui succède à Ingress (Ingress NGINX est retiré), et Istio compte en faire son API de trafic par défaut.
- Istio déploie lui-même le proxy de la gateway à partir de l'objet `Gateway`. Son seccomp `RuntimeDefault`, réglé à l'installation, lui permet de passer la PSA `restricted`.
- Sidecars natifs et CNI d'Istio : pas de conteneur `istio-init` privilégié (`NET_ADMIN`), donc des pods compatibles avec la PSA `restricted`, et des Jobs qui se terminent.
- La gateway n'accepte que les routes de son namespace (`from: Same`).
- `PathPrefix /api/catalog` sans réécriture, car `catalog` sert déjà ses routes sous ce préfixe. Une `HTTPRoute` par service.

Audit du diff `v0.10.0..v0.12.0` :
- Aucun bug trouvé.
- Envoy normalise les chemins avant le routage : `/api/catalog/../healthz` et `/api/catalog/%2e%2e/healthz` renvoient 404 sans atteindre `catalog`, et `/api/catalogx` n'est pas routé.
- Les points de durcissement trouvés sont reportés dans le plan : en-têtes Envoy et doc Swagger publique à l'étape 24, port 15021 exposé à l'étape 29.
- `scripts/deploy.sh` attend désormais la création de `gateway-istio` par istiod. Sans ce correctif, le script pouvait réussir sans gateway.

Mesures (17/10/2026, Docker Desktop à 4,5 Go) :

| Composant | Mémoire |
|---|---|
| Proxy de la gateway | 137 Mi |
| Sidecar de `catalog` | 34 Mi |
| istiod juste après un redémarrage | 43 Mi |
| istiod après plusieurs jours de fonctionnement | 165 Mi |
| Conteneur minikube | 2,46 GiB sur 4, cache de fichiers compris |

À reprendre pour le rapport :
- `etape-07-curl.png` contient du texte parasite à droite de la ligne `[]%` : recadrer l'image.
- `kubectl port-forward` contourne le mesh : le préciser quand on l'utilise comme preuve.

## Palier 14 : deux services reliés

Tag `v0.14.0`, 29/11/2026.

Atteint : un deuxième service, `auth`, gère les comptes (inscription, connexion) et émet des jetons JWT signés en RS256. `catalog` vérifie ces jetons avec la clé publique qu'il récupère chez `auth` en REST interne (JWKS), à travers le mesh. Un utilisateur connecté peut saisir ses tournois locaux (`POST` et `GET /api/catalog/me/tournaments`), marqués `source=user` et `verified=false`.

| Preuve | Commande | Capture |
|---|---|---|
| Graphe gateway -> catalog -> auth, avec mTLS, après un redémarrage de `catalog` pour vider le cache du JWKS | Kiali, namespace `mewlytics`, `Last 5m`, affichage `Security` | `etape-10-kiali-graph.png` |
| Inscription puis connexion via la gateway | `curl -d '{"username":...,"password":...}' http://127.0.0.1/api/auth/register`, puis `.../login` : 201, puis un jeton | à prendre |
| Saisie protégée via la gateway | `POST /api/catalog/me/tournaments` : 401 sans jeton ou avec un jeton altéré, 201 avec un jeton valide | à prendre |
| Un seul appel catalog -> auth pour 40 requêtes authentifiées (cache du JWKS) | stats Envoy du sidecar de `catalog` : `pilot-agent request GET stats`, compteur `istio_requests_total` vers `auth` | |
| La clé de signature survit au redémarrage du pod et à une deuxième exécution de `create-secrets.sh` | `kid` du JWKS identique avant et après, et un jeton émis avant le redémarrage reste valide | |
| `auth` respecte la PSA `restricted`, configuration Istio valide | dry-run du label `enforce`, `istioctl analyze -n mewlytics` | |
| Images `0.14.0` publiées, deux architectures | `docker buildx imagetools inspect belgacems/mewlytics-auth:0.14.0` | à prendre |

Choix à justifier :
- Jetons JWT en RS256 plutôt qu'en HS256 : seul `auth` détient la clé privée, les autres services ne reçoivent que la clé publique. Le `kid` est l'empreinte RFC 7638 de la clé : il change avec elle, ce qui prépare une rotation.
- La clé privée vit seulement dans le Secret `auth-jwt`. `create-secrets.sh` la génère dans un dossier temporaire et ne remplace jamais un Secret existant, car une nouvelle clé invaliderait tous les jetons émis. Seul `private.pem` est monté, en lecture pour l'utilisateur de l'application uniquement (`0400` et `fsGroup`).
- argon2id (argon2-cffi) avec les paramètres minimaux de l'OWASP (19 MiB, 2 passes), plutôt que le profil par défaut à 64 MiB par hash, trop lourd pour une limite de 256 Mi.
- Les hashs tournent sur un pool dédié de deux threads. Une première version ne limitait que le nombre de hashs simultanés : chaque thread du serveur gardait les 19 MiB dans son arène malloc (glibc), et le pod a été tué par l'OOM à 12 connexions simultanées. Mesure à l'appui dans « Mesures ».
- `catalog` met le JWKS en cache cinq minutes (`PyJWKClient`) et le recharge plus tôt si un jeton porte un `kid` inconnu. Jeton absent ou invalide : 401. `auth` injoignable : 503, puisque le jeton est peut-être valide.
- Les participations d'un tournoi saisi n'ont pas de joueur rattaché, seulement un nom : un nom tapé à la main ne doit pas être fusionné avec un compte Limitless, dont le modèle estime le niveau. Le vainqueur doit avoir une équipe complète de six, les autres une équipe complète ou aucune. Ces tournois apparaissent dans la liste publique avec leur `source`, et alimenteront les statistiques mais pas le modèle.
- Liens entre services en REST à ce palier. gRPC arrive à l'étape 11 pour l'ingestion et `analytics`.

Audit du diff `v0.12.0..v0.14.0` :
- Aucun bug bloquant.
- `gen-jwt-keys.sh` fonctionne avec l'OpenSSL de Homebrew (3.6) et avec le LibreSSL de macOS (3.3.6).
- Limite connue jusqu'à l'étape 18 : les bases sont en mémoire. Un redémarrage d'`auth` efface les comptes et remet les identifiants à 1, alors que `catalog` garde ses tournois. Un nouvel utilisateur peut alors reprendre l'identifiant (`sub`) d'un ancien, et voir ses tournois. Les jetons émis avant le redémarrage restent valides jusqu'à leur expiration, puisque la clé est conservée.
- Pas de limite de débit sur l'inscription, la connexion et la saisie. Hors périmètre ; la connexion révèle aussi par son temps de réponse si un compte existe, ce que l'inscription révèle déjà (409).
- La doc Swagger d'`auth` est publique via la gateway, comme celle de `catalog` : la décision est prévue à l'étape 24.
- Les deux services tournent sous le ServiceAccount `default` (principal SPIFFE `sa/default`) : prévu à l'étape 20.
- Incident relevé pendant les tests : après une longue veille du Mac, les certificats mTLS des sidecars d'`auth` et de la gateway avaient expiré sans être renouvelés (durée de vie de 24 h). Les nouveaux appels entre services échouaient en 503, alors que les connexions déjà ouvertes passaient encore. Cause supposée, non vérifiée : la suspension de la VM de Docker Desktop pendant la veille. Parade, notée dans le README : redémarrer les pods.

Mesures (28 et 29/11/2026) :

| Composant | Mémoire |
|---|---|
| `auth` au démarrage | 64 Mi |
| `auth` après des hashs, stable jusqu'à 60 connexions simultanées | 103 à 107 Mi (limite 256 Mi) |
| `auth` avec la première version (sémaphore), à 4, 8 puis 12 connexions simultanées | 141 Mi, 216 Mi, puis OOM |
| `catalog` | 84 Mi (limite 192 Mi) |
| Sidecars de `auth` et `catalog`, proxy de la gateway | 39, 48 et 37 Mi |
| Nœud minikube, sans Kiali ni Prometheus | 2077 Mi |

À reprendre pour le rapport :
- Prendre les captures marquées « à prendre » : `curl` d'inscription et de connexion, saisie en 401 puis 201, et la page Docker Hub avec les tags `0.14.0`.
- Le graphe Kiali montre aussi une flèche gateway -> auth : ce sont l'inscription et la connexion, pas un lien entre services.
