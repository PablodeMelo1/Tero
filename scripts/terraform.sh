#!/usr/bin/env bash
set -Eeuo pipefail

environment=${1:-}
action=${2:-}
case "$environment" in dev|test|prod) ;; *) echo 'Uso: bash scripts/terraform.sh dev|test|prod init|plan|apply|output' >&2; exit 2 ;; esac
case "$action" in init|plan|apply|output) ;; *) echo 'Acción inválida; no se ofrece destroy en este comando.' >&2; exit 2 ;; esac
[[ $# == 2 ]] || { echo 'No se aceptan argumentos adicionales.' >&2; exit 2; }
[[ ${TF_WORKSPACE:-default} == default ]] || { echo 'Usar el workspace default; los ambientes tienen backends separados.' >&2; exit 2; }

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
export TF_DATA_DIR="$root/infra/.terraform/$environment"
export TF_WORKSPACE=default
backend="backends/$environment.hcl"
plan="plans/$environment.tfplan"
mkdir -p "$root/infra/plans"

case "$action" in
  init)
    [[ -f "$root/infra/$backend" ]] || { echo "Crear infra/$backend a partir de su .example." >&2; exit 2; }
    [[ -d "$root/infra/.terraform/providers" && -f "$root/infra/.terraform.lock.hcl" ]] || {
      echo 'Ejecutar primero bash scripts/validate-infra.sh para instalar y validar una única copia del provider.' >&2; exit 2;
    }
    exec terraform -chdir="$root/infra" init -input=false -reconfigure "-backend-config=$backend" \
      "-plugin-dir=$root/infra/.terraform/providers"
    ;;
  plan)
    # Un fallo nunca deja disponible el plan viejo para un apply posterior.
    rm -f -- "$root/infra/$plan"
    app_config=()
    if [[ -f "$root/infra/environments/$environment.app.tfvars.json" ]]; then
      app_config=("-var-file=environments/$environment.app.tfvars.json")
    fi
    exec terraform -chdir="$root/infra" plan -input=false -lock-timeout=60s \
      "-var-file=environments/$environment.tfvars" "${app_config[@]}" "-out=$plan"
    ;;
  apply)
    [[ -f "$root/infra/$plan" ]] || { echo 'Generar y revisar primero el plan del ambiente.' >&2; exit 2; }
    printf 'Se aplicará infra/%s. Escribí %s para continuar: ' "$plan" "$environment"
    read -r answer
    [[ "$answer" == "$environment" ]] || { echo 'Aplicación cancelada.' >&2; exit 2; }
    terraform -chdir="$root/infra" apply -input=false -lock-timeout=60s "$plan"
    rm -f -- "$root/infra/$plan"
    ;;
  output)
    exec terraform -chdir="$root/infra" output -json
    ;;
esac
