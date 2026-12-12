#!/bin/bash
# Guarda el "Signing secret" del webhook de Stripe (empieza con whsec_) sin
# mostrarlo en pantalla ni dejarlo en el historial.
set -e
ENV=/opt/subwave/.env
read -sp "Signing secret de Stripe (empieza con whsec_, no se ve al escribir): " SEC; echo
case "$SEC" in whsec_*) ;; *) echo "Debe empezar con whsec_"; exit 1;; esac
grep -v "^STRIPE_WEBHOOK_SECRET=" "$ENV" > "$ENV.tmp" && echo "STRIPE_WEBHOOK_SECRET=$SEC" >> "$ENV.tmp"
mv "$ENV.tmp" "$ENV"; chmod 600 "$ENV"
systemctl restart kultura-dedi
echo "Listo: secreto guardado y servicio reiniciado. Avisale a Claude."
