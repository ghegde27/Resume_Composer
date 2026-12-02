#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'HELP'
Usage: ./deploy/deploy.sh

Build and deploy Resume Composer to Docker Desktop Kubernetes.
Set KUBE_CONTEXT and REGISTRY to deploy to another cluster using a registry.
REGISTRY is the registry and repository prefix, such as registry.example.com/team.
Set IMAGE_PLATFORM (e.g. linux/amd64) when the target differs from the build host.
Set RESUME_PREMIUM_ENV_FILE to load billing and AI settings into a backend Secret.
Set ROLLOUT_TIMEOUT to override the default wait of 300s per workload.
HELP
}

if (( $# > 1 )); then usage >&2; exit 2; fi
case "${1:-}" in
  -h|--help) usage; exit 0 ;;
  "") ;;
  *) usage >&2; exit 2 ;;
esac

repo_root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
context="${KUBE_CONTEXT:-docker-desktop}"
registry="${REGISTRY:-}"
timeout="${ROLLOUT_TIMEOUT:-300s}"
premium_env_file="${RESUME_PREMIUM_ENV_FILE:-}"
namespace=resume-composer
secret=resume-composer

fail() {
  printf '%s\n' "$*" >&2
  exit 1
}

for executable in docker kubectl openssl; do
  command -v "$executable" >/dev/null || fail "Install $executable before running this script."
done
if [[ -n "$registry" ]]; then
  registry="${registry%/}"
  [[ "$registry" != *://* && "$registry" =~ ^[a-z0-9][a-z0-9./:-]*$ ]] || fail "Set REGISTRY to an image repository prefix without a URL scheme."
elif [[ "$context" != docker-desktop ]]; then
  fail "Set REGISTRY when deploying to a context other than docker-desktop."
fi
if [[ -n "$premium_env_file" && ! -r "$premium_env_file" ]]; then
  fail "Cannot read RESUME_PREMIUM_ENV_FILE."
fi
docker info >/dev/null || fail "Start Docker before deploying."
kube=(kubectl --context "$context")
"${kube[@]}" cluster-info >/dev/null || fail "Kubernetes context '$context' is unreachable."

if [[ -z "$registry" ]]; then
  node="$("${kube[@]}" get nodes -o jsonpath='{.items[0].metadata.name}')"
  [[ -n "$node" ]] && docker exec "$node" ctr --namespace k8s.io version >/dev/null 2>&1 ||
    fail "Cannot access the Docker Desktop Kubernetes node from Docker. Select the Docker Desktop Docker context or set REGISTRY."
fi

workdir="$(mktemp -d)"
trap 'rm -rf "$workdir"' EXIT
tag="$(date -u +%Y%m%d%H%M%S)-$(openssl rand -hex 4)"
image_prefix="${registry:+$registry/}resume-composer"
platform_args=()
if [[ -n "${IMAGE_PLATFORM:-}" ]]; then
  platform_args=(--platform "$IMAGE_PLATFORM")
fi

docker build ${platform_args[@]+"${platform_args[@]}"} -f "$repo_root/frontend/Dockerfile" \
  -t "$image_prefix-frontend:$tag" "$repo_root"
docker build ${platform_args[@]+"${platform_args[@]}"} -f "$repo_root/flask_impl/Dockerfile" \
  -t "$image_prefix-backend:$tag" "$repo_root"
for service in frontend backend; do
  image="$image_prefix-$service:$tag"
  if [[ -n "$registry" ]]; then
    docker push "$image"
  else
    docker save "$image" | docker exec -i "$node" ctr --namespace k8s.io images import -
  fi
done

cp "$repo_root"/deploy/kubernetes/*.yaml "$workdir/"
sed -e "s|newName: resume-composer-|newName: $image_prefix-|" \
    -e "s|newTag: production-scale|newTag: $tag|" \
    "$repo_root/deploy/kubernetes/kustomization.yaml" > "$workdir/kustomization.yaml"

"${kube[@]}" apply -f "$workdir/namespace.yaml"
existing_secret="$("${kube[@]}" -n "$namespace" get secret "$secret" --ignore-not-found -o name)"
if [[ -z "$existing_secret" ]]; then
  password="$(openssl rand -hex 24)"
  flask_secret="$(openssl rand -hex 32)"
  printf 'POSTGRES_PASSWORD=%s\nRESUME_FLASK_SECRET=%s\nDATABASE_URL=postgresql://resume:%s@postgres:5432/resume\n' \
    "$password" "$flask_secret" "$password" |
    "${kube[@]}" -n "$namespace" create secret generic "$secret" --from-env-file=/dev/stdin
  unset password flask_secret
fi

if [[ -n "$premium_env_file" ]]; then
  "${kube[@]}" -n "$namespace" create secret generic resume-composer-premium \
    --from-env-file="$premium_env_file" --dry-run=client -o yaml |
    "${kube[@]}" -n "$namespace" apply --server-side -f -
fi
"${kube[@]}" apply -k "$workdir"
for workload in statefulset/resume-postgres deployment/resume-backend deployment/resume-frontend; do
  "${kube[@]}" -n "$namespace" rollout status "$workload" --timeout="$timeout"
done

kubectl --context docker-desktop -n resume-composer port-forward service/frontend 8000:8000
printf '\nDeployed to %s. To open the application locally, run:\n' "$context"
printf '  kubectl --context %q -n %q port-forward service/frontend 8000:8000\n' "$context" "$namespace"
printf '  http://localhost:8000\n'
