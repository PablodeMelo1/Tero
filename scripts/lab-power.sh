#!/usr/bin/env bash
set -Eeuo pipefail

environment=${1:-}
action=${2:-}
case "$environment" in dev|test|prod) ;; *) echo 'Uso: bash scripts/lab-power.sh dev|test|prod status|start|stop' >&2; exit 2 ;; esac
case "$action" in status|start|stop) ;; *) echo 'Acción inválida; no se permite terminar instancias.' >&2; exit 2 ;; esac
[[ $# == 2 ]] || { echo 'No se aceptan argumentos adicionales.' >&2; exit 2; }
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
outputs=$(bash "$root/scripts/terraform.sh" "$environment" output)
account=$(jq -er '.account_id.value | select(test("^[0-9]{12}$"))' <<< "$outputs")
region=$(jq -er '.region.value | select(. == "us-east-1" or . == "us-west-2")' <<< "$outputs")
actual_environment=$(jq -er '.environment.value' <<< "$outputs")
instance=$(jq -er '.instance_id.value | select(type == "string") | select(test("^i-[0-9a-f]{17}$"))' <<< "$outputs") || {
  echo 'Este estado no tiene un host habilitado. No se creará una instancia.' >&2; exit 2;
}
[[ "$actual_environment" == "$environment" ]] || { echo 'El estado pertenece a otro ambiente.' >&2; exit 2; }

actual_account=$(aws sts get-caller-identity --query Account --output text --no-cli-pager)
[[ "$actual_account" == "$account" ]] || { echo 'La sesión AWS pertenece a otra cuenta.' >&2; exit 2; }
aws_args=(--region "$region" --no-cli-pager)
description=$(aws ec2 describe-instances --instance-ids "$instance" "${aws_args[@]}" --output json)
jq -e --arg instance "$instance" --arg env "$environment" '
  [.Reservations[].Instances[]] as $hosts |
  ($hosts | length) == 1 and
  $hosts[0].InstanceId == $instance and
  ($hosts[0].Tags | any(.Key == "Project" and .Value == "Tero")) and
  ($hosts[0].Tags | any(.Key == "Environment" and .Value == $env))
' <<< "$description" > /dev/null || { echo 'El host no tiene la identidad y etiquetas esperadas.' >&2; exit 2; }
state=$(jq -er '.Reservations[0].Instances[0].State.Name' <<< "$description")

case "$action" in
  status)
    printf '%s: %s (%s, %s)\n' "$environment" "$instance" "$state" "$region"
    ;;
  start)
    case "$state" in
      stopped) aws ec2 start-instances --instance-ids "$instance" "${aws_args[@]}" > /dev/null ;;
      running|pending) ;;
      *) echo "No se puede iniciar desde el estado $state." >&2; exit 2 ;;
    esac
    aws ec2 wait instance-running --instance-ids "$instance" "${aws_args[@]}"
    aws ec2 wait instance-status-ok --instance-ids "$instance" "${aws_args[@]}"
    aws ec2 describe-instances --instance-ids "$instance" "${aws_args[@]}" \
      --query 'Reservations[0].Instances[0].{Estado:State.Name,IP:PublicIpAddress}' --output table
    echo 'EC2 está disponible. Aún debe comprobarse el agente ECS, el montaje y la aplicación.'
    ;;
  stop)
    case "$state" in
      running) aws ec2 stop-instances --instance-ids "$instance" "${aws_args[@]}" > /dev/null ;;
      stopped|stopping) ;;
      *) echo "No se puede detener desde el estado $state." >&2; exit 2 ;;
    esac
    aws ec2 wait instance-stopped --instance-ids "$instance" "${aws_args[@]}"
    echo 'EC2 detenida; los discos y otros recursos persistentes siguen facturándose.'
    ;;
esac
