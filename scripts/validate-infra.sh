#!/usr/bin/env bash
set -Eeuo pipefail
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
cd -- "$root"
unset TF_DATA_DIR
export TF_WORKSPACE=default
terraform fmt -check -diff -recursive infra
terraform -chdir=infra init -backend=false -input=false
terraform -chdir=infra validate
terraform -chdir=infra test

# CloudShell tiene poco espacio persistente. Reutilizar el provider verificado
# de la raíz como mirror local desempaquetado, sin descargar otro binario.
for module in ecs-host ecs-app observability; do
  cp -- infra/.terraform.lock.hcl "infra/modules/$module/.terraform.lock.hcl"
  terraform "-chdir=infra/modules/$module" init -backend=false -input=false \
    "-plugin-dir=$root/infra/.terraform/providers"
  terraform "-chdir=infra/modules/$module" validate
  terraform "-chdir=infra/modules/$module" test
done
